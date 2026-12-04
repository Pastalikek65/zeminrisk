// Copyright 2026 ZeminRisk Contributors (Apache-2.0)
//! Geometry-Risk Decoupled Mapbox Vector Tile (MVT v2.1) Engine & Dynamic Risk Buffer.
//!
//! Static building footprints (`building_id`, `height`, `floors`, `typology`, quantized Mercator
//! exterior rings) are loaded once from GeoParquet and indexed by Z12/Z14 slippy tiles.
//! Each seismic scenario computes only a compact `RiskBuffer` (`~9 B/building`: `damage_grade`,
//! `collapse_prob`, `pga_g`), allowing instant city-wide re-coloring across 1.34M buildings at
//! `p99 <= 5 ms` per MVT tile without regenerating tiles.

use crate::fragility::{
    estimate_casualties, estimate_debris, eval_single_building, eval_single_building_with_spatial,
    evaluate_aftershock_transition, BatchAssessmentSummary, BatchConfig, BuildingClass,
    H3CellAggregate, PerBuildingSpatialParams, CLASS_TABLE_CODE_TO_ENUM,
};
use crate::kriging::assimilate_stations_kriging;
use crate::spatial::FiniteFault3D;
use arrow::array::{
    Array, BinaryArray, BooleanArray, Float32Array, Float64Array, LargeBinaryArray, StringArray,
    UInt32Array, UInt64Array, UInt8Array,
};
use arrow::record_batch::RecordBatch;
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use parquet::arrow::ProjectionMask;
use parquet::file::reader::FileReader;
use parquet::file::serialized_reader::SerializedFileReader;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, VecDeque};
use std::fs::File;
use std::path::Path;
use std::sync::{Arc, OnceLock, RwLock};
use std::time::Instant;

/// Normalized Web Mercator world extent in fixed-point units (`2^30` ≈ 3.7 cm equatorial resolution).
const MERC_SHIFT: u32 = 30;
const MERC_SCALE_F64: f64 = (1_u64 << MERC_SHIFT) as f64;
const MVT_EXTENT: u32 = 4096;
/// Maximum number of non-default dynamic `RiskBuffer` snapshots kept in RAM per city.
const MAX_RISK_BUFFERS: usize = 16;
/// Number of most-recent non-default `RiskBuffer`s that retain quantized 5-state `ds_probs_q`
/// for Markov aftershock transitions; older buffers keep only the 5 B/building tile arrays.
const MAX_DS_PROBS_BUFFERS: usize = 4;
/// Quantization scale for PGA in `u16` (`0.0001 g` resolution up to `6.5535 g`).
const PGA_Q_SCALE: f32 = 10_000.0;
const PROB_Q_SCALE: f32 = 65_535.0;

#[inline]
fn quantize_prob_u16(p: f32) -> u16 {
    (p.clamp(0.0, 1.0) * PROB_Q_SCALE).round() as u16
}

#[inline]
fn dequantize_prob_u16(q: u16) -> f32 {
    (q as f32) / PROB_Q_SCALE
}

#[inline]
fn quantize_pga_u16(pga_g: f32) -> u16 {
    (pga_g.clamp(0.0, 6.5535) * PGA_Q_SCALE).round() as u16
}

#[inline]
fn dequantize_pga_u16(q: u16) -> f32 {
    (q as f32) / PGA_Q_SCALE
}

#[inline]
fn quantize_ds_probs(probs: [f64; 5]) -> [u8; 4] {
    let mut out = [0_u8; 4];
    let mut rem: i32 = 255;
    // Quantize DS4 -> DS1 preserving upper-tail collapse fidelity
    for idx in (0..4).rev() {
        let q = ((probs[idx + 1].clamp(0.0, 1.0) * 255.0).round() as i32).clamp(0, rem);
        out[idx] = q as u8;
        rem -= q;
    }
    out
}

#[inline]
fn dequantize_ds_probs(q: [u8; 4]) -> [f64; 5] {
    let s: u16 = q[0] as u16 + q[1] as u16 + q[2] as u16 + q[3] as u16;
    let q0 = 255_u16.saturating_sub(s);
    let denom = (q0 + s).max(1) as f64;
    [
        q0 as f64 / denom,
        q[0] as f64 / denom,
        q[1] as f64 / denom,
        q[2] as f64 / denom,
        q[3] as f64 / denom,
    ]
}

#[inline]
pub fn lon_lat_to_merc_norm(lon: f64, lat: f64) -> (f64, f64) {
    let x = ((lon + 180.0) / 360.0).clamp(0.0, 0.999_999_99);
    let lat_rad = lat.clamp(-85.051_128_78, 85.051_128_78).to_radians();
    let y = ((1.0 - (lat_rad.tan() + 1.0 / lat_rad.cos()).ln() / std::f64::consts::PI) * 0.5)
        .clamp(0.0, 0.999_999_99);
    (x, y)
}

#[inline]
pub fn lon_lat_to_merc_fixed(lon: f64, lat: f64) -> (u32, u32) {
    let (nx, ny) = lon_lat_to_merc_norm(lon, lat);
    let fx = (nx * MERC_SCALE_F64)
        .round()
        .clamp(0.0, MERC_SCALE_F64 - 1.0) as u32;
    let fy = (ny * MERC_SCALE_F64)
        .round()
        .clamp(0.0, MERC_SCALE_F64 - 1.0) as u32;
    (fx, fy)
}

#[inline]
pub fn lon_lat_to_tile(lon: f64, lat: f64, z: u8) -> (u32, u32) {
    let (nx, ny) = lon_lat_to_merc_norm(lon, lat);
    let n = (1_u64 << z.min(22)) as f64;
    let tx = (nx * n).floor().clamp(0.0, n - 1.0) as u32;
    let ty = (ny * n).floor().clamp(0.0, n - 1.0) as u32;
    (tx, ty)
}

#[inline]
fn tile_key(x: u32, y: u32) -> u64 {
    ((x as u64) << 32) | (y as u64)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CityIndexStats {
    pub region: String,
    pub parquet_path: String,
    pub building_count: usize,
    pub vertex_count: usize,
    pub z14_buckets: usize,
    pub z12_buckets: usize,
    pub min_lon: f64,
    pub max_lon: f64,
    pub min_lat: f64,
    pub max_lat: f64,
    pub load_ms: f64,
}

/// Memory-optimized per-scenario risk snapshot:
/// - Base footprint: `5 bytes/building` (`damage_grade: u8`, `collapse_prob_q: u16`, `pga_g_q: u16`).
/// - Optional Markov transition state: `4 bytes/building` (`ds_probs_q: [u8; 4]`), retained only for
///   the newest `MAX_DS_PROBS_BUFFERS` scenarios so 16 cached Istanbul (1.34M) snapshots stay
///   under ~130 MB instead of ~620 MB.
#[derive(Debug, Clone)]
pub struct RiskBuffer {
    pub scenario_id: String,
    pub damage_grade: Vec<u8>,
    collapse_prob_q: Vec<u16>,
    pga_g_q: Vec<u16>,
    ds_probs_q: Option<Vec<[u8; 4]>>,
}

impl RiskBuffer {
    pub fn new_zero(scenario_id: String, n: usize) -> Self {
        Self {
            scenario_id,
            damage_grade: vec![0_u8; n],
            collapse_prob_q: vec![0_u16; n],
            pga_g_q: vec![0_u16; n],
            ds_probs_q: None,
        }
    }

    pub fn from_f32_vecs(
        scenario_id: String,
        damage_grade: Vec<u8>,
        collapse_prob: Vec<f32>,
        pga_g: Vec<f32>,
        ds_probs_q: Option<Vec<[u8; 4]>>,
    ) -> Self {
        let collapse_prob_q = collapse_prob.into_iter().map(quantize_prob_u16).collect();
        let pga_g_q = pga_g.into_iter().map(quantize_pga_u16).collect();
        Self {
            scenario_id,
            damage_grade,
            collapse_prob_q,
            pga_g_q,
            ds_probs_q,
        }
    }

    #[inline]
    pub fn collapse_prob_at(&self, i: usize) -> f32 {
        dequantize_prob_u16(self.collapse_prob_q[i])
    }

    #[inline]
    pub fn pga_g_at(&self, i: usize) -> f32 {
        dequantize_pga_u16(self.pga_g_q[i])
    }

    #[inline]
    pub fn ds_probs_at(&self, i: usize) -> [f64; 5] {
        if let Some(ref vec_q) = self.ds_probs_q {
            dequantize_ds_probs(vec_q[i])
        } else {
            let dg = (self.damage_grade[i] as usize).min(4);
            let mut one_hot = [0.0_f64; 5];
            one_hot[dg] = 1.0;
            one_hot
        }
    }

    pub fn has_ds_probs(&self) -> bool {
        self.ds_probs_q.is_some()
    }

    pub fn collapse_prob_vec(&self) -> Vec<f32> {
        self.collapse_prob_q
            .iter()
            .copied()
            .map(dequantize_prob_u16)
            .collect()
    }

    pub fn pga_g_vec(&self) -> Vec<f32> {
        self.pga_g_q
            .iter()
            .copied()
            .map(dequantize_pga_u16)
            .collect()
    }

    pub fn heap_bytes(&self) -> usize {
        self.damage_grade.len() * std::mem::size_of::<u8>()
            + self.collapse_prob_q.len() * std::mem::size_of::<u16>()
            + self.pga_g_q.len() * std::mem::size_of::<u16>()
            + self
                .ds_probs_q
                .as_ref()
                .map_or(0, |v| v.len() * std::mem::size_of::<[u8; 4]>())
    }

    fn without_ds_probs(&self) -> Self {
        Self {
            scenario_id: self.scenario_id.clone(),
            damage_grade: self.damage_grade.clone(),
            collapse_prob_q: self.collapse_prob_q.clone(),
            pga_g_q: self.pga_g_q.clone(),
            ds_probs_q: None,
        }
    }
}

struct RiskBufferCache {
    map: HashMap<String, Arc<RiskBuffer>>,
    order: VecDeque<String>,
}

impl RiskBufferCache {
    fn with_default(buf: Arc<RiskBuffer>) -> Self {
        let mut map = HashMap::new();
        map.insert("default".to_string(), buf);
        Self {
            map,
            order: VecDeque::new(),
        }
    }

    fn insert_bounded(&mut self, key: String, buf: Arc<RiskBuffer>) {
        if key == "default" {
            self.map.insert(key, buf);
            return;
        }
        if let Some(pos) = self.order.iter().position(|k| k == &key) {
            self.order.remove(pos);
        }
        self.order.push_back(key.clone());
        self.map.insert(key, buf);
        while self.order.len() > MAX_RISK_BUFFERS {
            if let Some(evicted) = self.order.pop_front() {
                self.map.remove(&evicted);
            }
        }
        // Compact older retained snapshots beyond MAX_DS_PROBS_BUFFERS by stripping ds_probs_q
        let compact_cutoff = self.order.len().saturating_sub(MAX_DS_PROBS_BUFFERS);
        for old_key in self.order.iter().take(compact_cutoff) {
            if let Some(existing) = self.map.get(old_key) {
                if existing.has_ds_probs() {
                    let compacted = Arc::new(existing.without_ds_probs());
                    self.map.insert(old_key.clone(), compacted);
                }
            }
        }
    }

    fn get(&self, key: &str) -> Option<&Arc<RiskBuffer>> {
        self.map.get(key)
    }

    fn ensure_default(&mut self, buf: Arc<RiskBuffer>) {
        self.map.entry("default".to_string()).or_insert(buf);
    }
}

pub struct CityTileStore {
    pub stats: CityIndexStats,
    pub building_id: Vec<u32>,
    pub h3_res8: Vec<u64>,
    pub lon: Vec<f64>,
    pub lat: Vec<f64>,
    pub area_m2: Vec<f32>,
    pub floors: Vec<u8>,
    pub height_m: Vec<f32>,
    pub class_codes: Vec<u8>,
    pub soft_story: Vec<bool>,
    pub vs30: Vec<f32>,
    /// Fixed-point Web Mercator vertices (`[0, 2^30)`) of exterior rings.
    ring_xy: Vec<(u32, u32)>,
    /// Start index into `ring_xy` for each building (`len == building_count + 1`).
    ring_offsets: Vec<u32>,
    /// Building centroid in fixed-point Mercator (`[0, 2^30)`).
    merc_xy: Vec<(u32, u32)>,
    /// Inverted tile index at Z14 (maps Z14 `(x, y)` -> building row indices overlapping it).
    z14_buckets: HashMap<u64, Vec<u32>>,
    /// Inverted tile index at Z12 (maps Z12 `(x, y)` -> building row indices).
    z12_buckets: HashMap<u64, Vec<u32>>,
    /// Dynamic bounded-LRU risk buffers keyed by `scenario_id`.
    risk_buffers: RwLock<RiskBufferCache>,
}

static TILE_STORES: OnceLock<RwLock<HashMap<String, Arc<CityTileStore>>>> = OnceLock::new();

fn stores_registry() -> &'static RwLock<HashMap<String, Arc<CityTileStore>>> {
    TILE_STORES.get_or_init(|| RwLock::new(HashMap::new()))
}

#[inline]
fn read_u32_endian(buf: &[u8], off: usize, le: bool) -> Option<u32> {
    let bytes: [u8; 4] = buf.get(off..off + 4)?.try_into().ok()?;
    Some(if le {
        u32::from_le_bytes(bytes)
    } else {
        u32::from_be_bytes(bytes)
    })
}

#[inline]
fn read_f64_endian(buf: &[u8], off: usize, le: bool) -> Option<f64> {
    let bytes: [u8; 8] = buf.get(off..off + 8)?.try_into().ok()?;
    Some(if le {
        f64::from_le_bytes(bytes)
    } else {
        f64::from_be_bytes(bytes)
    })
}

/// Extract the primary exterior ring from WKB / EWKB Polygon or MultiPolygon (`(lon, lat)`).
pub fn parse_wkb_exterior_ring(wkb: &[u8]) -> Option<Vec<(f64, f64)>> {
    let (ring, _) = parse_wkb_geom_at(wkb, 0)?;
    if ring.len() >= 3 {
        Some(ring)
    } else {
        None
    }
}

fn parse_wkb_ring_at(
    buf: &[u8],
    mut off: usize,
    le: bool,
    point_dims: usize,
) -> Option<(Vec<(f64, f64)>, usize)> {
    let n_pts = read_u32_endian(buf, off, le)? as usize;
    off += 4;
    let stride = point_dims * 8;
    if buf.len() < off + n_pts.saturating_mul(stride) {
        return None;
    }
    let mut pts = Vec::with_capacity(n_pts);
    for _ in 0..n_pts {
        let x = read_f64_endian(buf, off, le)?;
        let y = read_f64_endian(buf, off + 8, le)?;
        off += stride;
        if x.is_finite() && y.is_finite() {
            pts.push((x, y));
        }
    }
    if pts.len() >= 2 {
        let first = pts[0];
        let last = *pts.last()?;
        if (first.0 - last.0).abs() < 1e-11 && (first.1 - last.1).abs() < 1e-11 {
            pts.pop();
        }
    }
    Some((pts, off))
}

#[inline]
fn polygon_area_deg2(pts: &[(f64, f64)]) -> f64 {
    if pts.len() < 3 {
        return 0.0;
    }
    let mut sum = 0.0_f64;
    for i in 0..pts.len() {
        let (x1, y1) = pts[i];
        let (x2, y2) = pts[(i + 1) % pts.len()];
        sum += x1 * y2 - x2 * y1;
    }
    0.5 * sum.abs()
}

fn parse_wkb_geom_at(buf: &[u8], mut off: usize) -> Option<(Vec<(f64, f64)>, usize)> {
    let byte_order = *buf.get(off)?;
    let le = byte_order == 1;
    off += 1;
    let raw_type = read_u32_endian(buf, off, le)?;
    off += 4;

    let ewkb_z = (raw_type & 0x8000_0000) != 0;
    let ewkb_m = (raw_type & 0x4000_0000) != 0;
    let ewkb_srid = (raw_type & 0x2000_0000) != 0;
    if ewkb_srid {
        off += 4;
    }
    let clean_type = raw_type & 0x0FFF_FFFF;
    let base_type = clean_type % 1000;
    let dim_code = clean_type / 1000;
    let point_dims = 2
        + usize::from(ewkb_z || dim_code == 1 || dim_code == 3)
        + usize::from(ewkb_m || dim_code == 2 || dim_code == 3);

    match base_type {
        3 => {
            // Polygon
            let num_rings = read_u32_endian(buf, off, le)? as usize;
            off += 4;
            let mut ext_ring = Vec::new();
            for r_idx in 0..num_rings {
                let (pts, next_off) = parse_wkb_ring_at(buf, off, le, point_dims)?;
                off = next_off;
                if r_idx == 0 {
                    ext_ring = pts;
                }
            }
            Some((ext_ring, off))
        }
        6 => {
            // MultiPolygon: select child exterior ring with largest footprint area
            let num_polys = read_u32_endian(buf, off, le)? as usize;
            off += 4;
            let mut best_ring = Vec::new();
            let mut best_area = -1.0_f64;
            for _ in 0..num_polys {
                let (ring, next_off) = parse_wkb_geom_at(buf, off)?;
                off = next_off;
                let a = polygon_area_deg2(&ring);
                if a > best_area && ring.len() >= 3 {
                    best_area = a;
                    best_ring = ring;
                }
            }
            Some((best_ring, off))
        }
        _ => None,
    }
}

fn fallback_square_ring(lon: f64, lat: f64, area_m2: f64) -> [(f64, f64); 4] {
    let half_m = 0.5 * area_m2.max(16.0).sqrt();
    let dlat = half_m / 111_132.0;
    let cos_lat = lat.to_radians().cos().abs().max(0.2);
    let dlon = half_m / (111_320.0 * cos_lat);
    [
        (lon - dlon, lat - dlat),
        (lon + dlon, lat - dlat),
        (lon + dlon, lat + dlat),
        (lon - dlon, lat + dlat),
    ]
}

struct ParsedRowGroupTiles {
    building_id: Vec<u32>,
    h3_res8: Vec<u64>,
    lon: Vec<f64>,
    lat: Vec<f64>,
    area_m2: Vec<f32>,
    floors: Vec<u8>,
    height_m: Vec<f32>,
    class_codes: Vec<u8>,
    soft_story: Vec<bool>,
    vs30: Vec<f32>,
    merc_xy: Vec<(u32, u32)>,
    /// Per-building slice bounds `(ring_start_local, ring_len)` into `ring_xy`.
    ring_xy: Vec<(u32, u32)>,
    ring_lens: Vec<u32>,
    min_lon: f64,
    max_lon: f64,
    min_lat: f64,
    max_lat: f64,
}

fn read_f32_col(rb: &RecordBatch, name: &str) -> Result<Vec<f32>, String> {
    let idx = rb
        .schema()
        .index_of(name)
        .map_err(|e| format!("{name}: {e}"))?;
    let col = rb.column(idx);
    if let Some(a) = col.as_any().downcast_ref::<Float32Array>() {
        Ok((0..a.len()).map(|i| a.value(i)).collect())
    } else if let Some(a) = col.as_any().downcast_ref::<Float64Array>() {
        Ok((0..a.len()).map(|i| a.value(i) as f32).collect())
    } else {
        Err(format!("{name} must be float32 or float64"))
    }
}

fn load_tile_store_from_parquet(
    region: &str,
    parquet_path: &Path,
) -> Result<CityTileStore, String> {
    let t0 = Instant::now();
    let base_file =
        File::open(parquet_path).map_err(|e| format!("open {}: {e}", parquet_path.display()))?;
    let reader = SerializedFileReader::new(base_file)
        .map_err(|e| format!("parquet meta {}: {e}", parquet_path.display()))?;
    let meta = reader.metadata();
    let num_rg = meta.num_row_groups();
    let parquet_schema = meta.file_metadata().schema_descr_ptr();

    let needed = [
        "building_id",
        "h3_res8",
        "centroid_lon",
        "centroid_lat",
        "footprint_area_m2",
        "floors",
        "height",
        "typology",
        "has_soft_story",
        "vs30_ms",
        "geometry",
    ];
    let mut leaf_indices = Vec::with_capacity(needed.len());
    for (idx, col) in parquet_schema.columns().iter().enumerate() {
        if needed.contains(&col.name()) {
            leaf_indices.push(idx);
        }
    }
    let mask = ProjectionMask::leaves(&parquet_schema, leaf_indices);

    let rg_parsed: Result<Vec<ParsedRowGroupTiles>, String> = (0..num_rg)
        .into_par_iter()
        .map(|rg| {
            let f = File::open(parquet_path).map_err(|e| format!("open rg {rg}: {e}"))?;
            let builder = ParquetRecordBatchReaderBuilder::try_new(f)
                .map_err(|e| format!("builder rg {rg}: {e}"))?
                .with_projection(mask.clone())
                .with_row_groups(vec![rg])
                .with_batch_size(131_072);
            let mut rdr = builder.build().map_err(|e| format!("build rg {rg}: {e}"))?;
            let batches = rdr
                .by_ref()
                .collect::<Result<Vec<RecordBatch>, _>>()
                .map_err(|e| format!("read rg {rg}: {e}"))?;
            if batches.is_empty() {
                return Err(format!("empty row group {rg}"));
            }
            let rb = if batches.len() == 1 {
                batches.into_iter().next().ok_or("missing batch")?
            } else {
                arrow::compute::concat_batches(&batches[0].schema(), &batches)
                    .map_err(|e| format!("concat rg {rg}: {e}"))?
            };
            let n = rb.num_rows();
            let idx_of = |col_name: &str| {
                rb.schema()
                    .index_of(col_name)
                    .map_err(|e| format!("missing column {col_name}: {e}"))
            };

            let bid_col = rb
                .column(idx_of("building_id")?)
                .as_any()
                .downcast_ref::<UInt32Array>()
                .ok_or("building_id must be uint32")?;
            let h3_col = rb
                .column(idx_of("h3_res8")?)
                .as_any()
                .downcast_ref::<UInt64Array>()
                .ok_or("h3_res8 must be uint64")?;
            let lon_col = rb
                .column(idx_of("centroid_lon")?)
                .as_any()
                .downcast_ref::<Float64Array>()
                .ok_or("centroid_lon must be float64")?;
            let lat_col = rb
                .column(idx_of("centroid_lat")?)
                .as_any()
                .downcast_ref::<Float64Array>()
                .ok_or("centroid_lat must be float64")?;
            let floors_col = rb
                .column(idx_of("floors")?)
                .as_any()
                .downcast_ref::<UInt8Array>()
                .ok_or("floors must be uint8")?;
            let typ_col = rb
                .column(idx_of("typology")?)
                .as_any()
                .downcast_ref::<StringArray>()
                .ok_or("typology must be utf8")?;
            let soft_col = rb
                .column(idx_of("has_soft_story")?)
                .as_any()
                .downcast_ref::<BooleanArray>()
                .ok_or("has_soft_story must be bool")?;
            let geom_col = rb.column(idx_of("geometry")?);
            let geom_bin = geom_col.as_any().downcast_ref::<BinaryArray>();
            let geom_lbin = geom_col.as_any().downcast_ref::<LargeBinaryArray>();
            if geom_bin.is_none() && geom_lbin.is_none() {
                return Err("geometry must be Binary or LargeBinary WKB".to_string());
            }

            let area_m2 = read_f32_col(&rb, "footprint_area_m2")?;
            let height_m = read_f32_col(&rb, "height")?;
            let vs30 = read_f32_col(&rb, "vs30_ms")?;

            let mut building_id = Vec::with_capacity(n);
            let mut h3_res8 = Vec::with_capacity(n);
            let mut lon = Vec::with_capacity(n);
            let mut lat = Vec::with_capacity(n);
            let mut floors = Vec::with_capacity(n);
            let mut class_codes = Vec::with_capacity(n);
            let mut soft_story = Vec::with_capacity(n);
            let mut merc_xy = Vec::with_capacity(n);
            let mut ring_xy = Vec::with_capacity(n * 6);
            let mut ring_lens = Vec::with_capacity(n);

            let mut min_lon = f64::INFINITY;
            let mut max_lon = f64::NEG_INFINITY;
            let mut min_lat = f64::INFINITY;
            let mut max_lat = f64::NEG_INFINITY;

            for (i, &area_val) in area_m2.iter().enumerate().take(n) {
                let x = lon_col.value(i);
                let y = lat_col.value(i);
                min_lon = min_lon.min(x);
                max_lon = max_lon.max(x);
                min_lat = min_lat.min(y);
                max_lat = max_lat.max(y);

                building_id.push(bid_col.value(i));
                h3_res8.push(h3_col.value(i));
                lon.push(x);
                lat.push(y);
                floors.push(floors_col.value(i));
                class_codes.push(BuildingClass::parse_bytes(typ_col.value(i).as_bytes()) as u8);
                soft_story.push(soft_col.value(i));
                merc_xy.push(lon_lat_to_merc_fixed(x, y));

                let wkb_bytes: &[u8] = if let Some(b) = geom_bin {
                    b.value(i)
                } else if let Some(lb) = geom_lbin {
                    lb.value(i)
                } else {
                    &[]
                };

                if let Some(pts) = parse_wkb_exterior_ring(wkb_bytes) {
                    let ring_len = pts.len().min(u16::MAX as usize);
                    for &(px, py) in pts.iter().take(ring_len) {
                        ring_xy.push(lon_lat_to_merc_fixed(px, py));
                    }
                    ring_lens.push(ring_len as u32);
                } else {
                    let sq = fallback_square_ring(x, y, area_val as f64);
                    for &(px, py) in &sq {
                        ring_xy.push(lon_lat_to_merc_fixed(px, py));
                    }
                    ring_lens.push(4);
                }
            }

            Ok(ParsedRowGroupTiles {
                building_id,
                h3_res8,
                lon,
                lat,
                area_m2,
                floors,
                height_m,
                class_codes,
                soft_story,
                vs30,
                merc_xy,
                ring_xy,
                ring_lens,
                min_lon,
                max_lon,
                min_lat,
                max_lat,
            })
        })
        .collect();

    let parts = rg_parsed?;
    let total_rows: usize = parts.iter().map(|p| p.building_id.len()).sum();
    let total_verts: usize = parts.iter().map(|p| p.ring_xy.len()).sum();

    let mut building_id = Vec::with_capacity(total_rows);
    let mut h3_res8 = Vec::with_capacity(total_rows);
    let mut lon = Vec::with_capacity(total_rows);
    let mut lat = Vec::with_capacity(total_rows);
    let mut area_m2 = Vec::with_capacity(total_rows);
    let mut floors = Vec::with_capacity(total_rows);
    let mut height_m = Vec::with_capacity(total_rows);
    let mut class_codes = Vec::with_capacity(total_rows);
    let mut soft_story = Vec::with_capacity(total_rows);
    let mut vs30 = Vec::with_capacity(total_rows);
    let mut merc_xy = Vec::with_capacity(total_rows);
    let mut ring_xy = Vec::with_capacity(total_verts);
    let mut ring_offsets = Vec::with_capacity(total_rows + 1);
    ring_offsets.push(0);

    let mut min_lon = f64::INFINITY;
    let mut max_lon = f64::NEG_INFINITY;
    let mut min_lat = f64::INFINITY;
    let mut max_lat = f64::NEG_INFINITY;

    for mut p in parts {
        min_lon = min_lon.min(p.min_lon);
        max_lon = max_lon.max(p.max_lon);
        min_lat = min_lat.min(p.min_lat);
        max_lat = max_lat.max(p.max_lat);

        building_id.append(&mut p.building_id);
        h3_res8.append(&mut p.h3_res8);
        lon.append(&mut p.lon);
        lat.append(&mut p.lat);
        area_m2.append(&mut p.area_m2);
        floors.append(&mut p.floors);
        height_m.append(&mut p.height_m);
        class_codes.append(&mut p.class_codes);
        soft_story.append(&mut p.soft_story);
        vs30.append(&mut p.vs30);
        merc_xy.append(&mut p.merc_xy);
        for len in p.ring_lens {
            let next_off = ring_offsets.last().copied().unwrap_or(0) + len;
            ring_offsets.push(next_off);
        }
        ring_xy.append(&mut p.ring_xy);
    }

    // Build Z14 bbox-overlapped bucket index and Z12 centroid bucket index.
    let mut z14_buckets: HashMap<u64, Vec<u32>> = HashMap::with_capacity(total_rows / 48 + 64);
    let mut z12_buckets: HashMap<u64, Vec<u32>> = HashMap::with_capacity(total_rows / 256 + 32);
    let shift_z14 = MERC_SHIFT - 14;
    let shift_z12 = MERC_SHIFT - 12;

    for row_idx in 0..total_rows {
        let row_u32 = row_idx as u32;
        let (cx, cy) = merc_xy[row_idx];
        let z12_key = tile_key(cx >> shift_z12, cy >> shift_z12);
        z12_buckets.entry(z12_key).or_default().push(row_u32);

        let s = ring_offsets[row_idx] as usize;
        let e = ring_offsets[row_idx + 1] as usize;
        let mut tmin_x = cx >> shift_z14;
        let mut tmax_x = tmin_x;
        let mut tmin_y = cy >> shift_z14;
        let mut tmax_y = tmin_y;
        for &(vx, vy) in &ring_xy[s..e] {
            let tx = vx >> shift_z14;
            let ty = vy >> shift_z14;
            tmin_x = tmin_x.min(tx);
            tmax_x = tmax_x.max(tx);
            tmin_y = tmin_y.min(ty);
            tmax_y = tmax_y.max(ty);
        }
        // Guard against any pathological coordinate span by clamping per-building tile span
        if tmax_x.saturating_sub(tmin_x) <= 2 && tmax_y.saturating_sub(tmin_y) <= 2 {
            for tx in tmin_x..=tmax_x {
                for ty in tmin_y..=tmax_y {
                    z14_buckets
                        .entry(tile_key(tx, ty))
                        .or_default()
                        .push(row_u32);
                }
            }
        } else {
            z14_buckets
                .entry(tile_key(cx >> shift_z14, cy >> shift_z14))
                .or_default()
                .push(row_u32);
        }
    }

    let load_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let stats = CityIndexStats {
        region: region.to_string(),
        parquet_path: parquet_path.display().to_string(),
        building_count: total_rows,
        vertex_count: total_verts,
        z14_buckets: z14_buckets.len(),
        z12_buckets: z12_buckets.len(),
        min_lon,
        max_lon,
        min_lat,
        max_lat,
        load_ms,
    };

    let default_buf = Arc::new(RiskBuffer::new_zero("default".to_string(), total_rows));
    let risk_cache = RiskBufferCache::with_default(default_buf);

    Ok(CityTileStore {
        stats,
        building_id,
        h3_res8,
        lon,
        lat,
        area_m2,
        floors,
        height_m,
        class_codes,
        soft_story,
        vs30,
        ring_xy,
        ring_offsets,
        merc_xy,
        z14_buckets,
        z12_buckets,
        risk_buffers: RwLock::new(risk_cache),
    })
}

fn ensure_store(region: &str, parquet_path: &Path) -> Result<Arc<CityTileStore>, String> {
    let key = region.trim().to_ascii_lowercase();
    let expected_path = parquet_path.display().to_string();
    {
        let guard = stores_registry()
            .read()
            .map_err(|_| "tile store registry lock poisoned".to_string())?;
        if let Some(existing) = guard.get(&key) {
            if existing.stats.parquet_path == expected_path {
                return Ok(Arc::clone(existing));
            }
        }
    }
    let loaded = Arc::new(load_tile_store_from_parquet(&key, parquet_path)?);
    let mut guard = stores_registry()
        .write()
        .map_err(|_| "tile store registry write lock poisoned".to_string())?;
    guard.insert(key, Arc::clone(&loaded));
    Ok(loaded)
}

fn get_cached_store(region: &str) -> Result<Arc<CityTileStore>, String> {
    let key = region.trim().to_ascii_lowercase();
    let guard = stores_registry()
        .read()
        .map_err(|_| "tile store registry lock poisoned".to_string())?;
    guard
        .get(&key)
        .map(Arc::clone)
        .ok_or_else(|| format!("City tile index for region '{region}' is not loaded"))
}

/// Load (or return cached) `CityTileStore` for `region` from `parquet_path`.
pub fn load_or_get_city_store(region: &str, parquet_path: &Path) -> Result<CityIndexStats, String> {
    let store = ensure_store(region, parquet_path)?;
    Ok(store.stats.clone())
}

/// Insert a pre-built `RiskBuffer` directly into the store for unit testing or external risk feeds.
pub fn set_city_risk_buffer(
    region: &str,
    scenario_id: &str,
    damage_grade: Vec<u8>,
    collapse_prob: Vec<f32>,
    pga_g: Vec<f32>,
) -> Result<(), String> {
    let store = get_cached_store(region)?;
    let n = store.stats.building_count;
    if damage_grade.len() != n || collapse_prob.len() != n || pga_g.len() != n {
        return Err(format!(
            "RiskBuffer length mismatch for region '{region}': expected {n}"
        ));
    }
    let buf = Arc::new(RiskBuffer::from_f32_vecs(
        scenario_id.to_string(),
        damage_grade,
        collapse_prob,
        pga_g,
        None,
    ));
    let mut guard = store
        .risk_buffers
        .write()
        .map_err(|_| "risk_buffers write lock poisoned".to_string())?;
    guard.insert_bounded(scenario_id.to_string(), buf);
    Ok(())
}

pub fn get_risk_buffer(region: &str, scenario_id: &str) -> Result<Arc<RiskBuffer>, String> {
    let store = get_cached_store(region)?;
    let guard = store
        .risk_buffers
        .read()
        .map_err(|_| "risk_buffers read lock poisoned".to_string())?;
    if let Some(buf) = guard.get(scenario_id) {
        return Ok(Arc::clone(buf));
    }
    guard
        .get("default")
        .map(Arc::clone)
        .ok_or_else(|| format!("RiskBuffer '{scenario_id}' not found for region '{region}'"))
}

#[derive(Default)]
struct TileScenarioFold {
    count: usize,
    sum_pga: f64,
    max_pga: f64,
    sum_ds: [f64; 5],
    heavy_plus: f64,
    sev: [f64; 4],
    disp_pers: f64,
    disp_hh: f64,
    loss_usd: f64,
    debris_m3: f64,
    debris_ton: f64,
    max_runout: f64,
    extrap_warns: u64,
    coll_p16: f64,
    coll_p84: f64,
    fatal_p16: f64,
    fatal_p84: f64,
    loss_p16: f64,
    loss_p84: f64,
    landslide_exposed: u64,
    max_newmark_dn_cm: f64,
    h3_map: HashMap<u64, H3CellAggregate>,
}

impl TileScenarioFold {
    fn merge(&mut self, other: Self) {
        self.count += other.count;
        self.sum_pga += other.sum_pga;
        if other.max_pga > self.max_pga {
            self.max_pga = other.max_pga;
        }
        for k in 0..5 {
            self.sum_ds[k] += other.sum_ds[k];
        }
        self.heavy_plus += other.heavy_plus;
        for k in 0..4 {
            self.sev[k] += other.sev[k];
        }
        self.disp_pers += other.disp_pers;
        self.disp_hh += other.disp_hh;
        self.loss_usd += other.loss_usd;
        self.debris_m3 += other.debris_m3;
        self.debris_ton += other.debris_ton;
        if other.max_runout > self.max_runout {
            self.max_runout = other.max_runout;
        }
        self.extrap_warns += other.extrap_warns;
        self.coll_p16 += other.coll_p16;
        self.coll_p84 += other.coll_p84;
        self.fatal_p16 += other.fatal_p16;
        self.fatal_p84 += other.fatal_p84;
        self.loss_p16 += other.loss_p16;
        self.loss_p84 += other.loss_p84;
        self.landslide_exposed += other.landslide_exposed;
        if other.max_newmark_dn_cm > self.max_newmark_dn_cm {
            self.max_newmark_dn_cm = other.max_newmark_dn_cm;
        }
        for (h3, cell) in other.h3_map {
            self.h3_map
                .entry(h3)
                .and_modify(|e| {
                    e.building_count += cell.building_count;
                    e.sum_pga_g += cell.sum_pga_g;
                    e.sum_expected_damage += cell.sum_expected_damage;
                    e.sum_collapse_prob += cell.sum_collapse_prob;
                    e.sum_debris_m3 += cell.sum_debris_m3;
                    e.sum_fatalities += cell.sum_fatalities;
                    e.sum_loss_usd += cell.sum_loss_usd;
                })
                .or_insert(cell);
        }
    }
}

/// Optional spatially varying inputs for per-building Kriging, DEM topography, landslide, & InSAR.
#[derive(Debug, Clone, Default)]
pub struct CitySpatialInputs {
    /// Strong-motion station residual tuples `(lon, lat, ln(PGA_obs / PGA_gmpe))`.
    pub station_obs: Vec<(f64, f64, f64)>,
    pub kriging_corr_len_km: f64,
    /// Per-building Eurocode 8 topographic amplification `S_T in [1.0, 1.4]` derived from 30m DEM.
    pub per_building_topo_st: Option<Vec<f32>>,
    /// Per-building 30m DEM terrain slope angle (degrees) for Jibson (2007) Newmark landslide `D_n`.
    pub per_building_slope_deg: Option<Vec<f32>>,
    /// Per-building Sentinel-1A InSAR Damage Proxy Map coherence loss `[0, 1]`.
    pub per_building_insar_dpm: Option<Vec<f32>>,
    /// Bayesian fusion weight `w in [0, 1]` for `bayesian_insar_update`.
    pub insar_weight: f64,
}

/// Evaluate 100% of buildings in `region`, populate its compact dynamic `RiskBuffer` for
/// `scenario_id`, and return the full city `BatchAssessmentSummary` + H3 res-8 aggregates.
pub fn assess_city_scenario(
    region: &str,
    scenario_id: &str,
    parquet_path: &Path,
    cfg: &BatchConfig,
) -> Result<(BatchAssessmentSummary, Vec<H3CellAggregate>), String> {
    assess_city_scenario_with_spatial(region, scenario_id, parquet_path, cfg, None)
}

/// Evaluate 100% of buildings in `region` with optional per-building residual station Kriging,
/// 30m DEM slope-derived topography & Newmark landslide displacement, and Bayesian InSAR fusion.
pub fn assess_city_scenario_with_spatial(
    region: &str,
    scenario_id: &str,
    parquet_path: &Path,
    cfg: &BatchConfig,
    spatial_in: Option<&CitySpatialInputs>,
) -> Result<(BatchAssessmentSummary, Vec<H3CellAggregate>), String> {
    cfg.logic_tree.validate().map_err(|e| e.to_string())?;
    let t_total0 = Instant::now();

    let t_load0 = Instant::now();
    let store = ensure_store(region, parquet_path)?;
    let load_ms = t_load0.elapsed().as_secs_f64() * 1000.0;

    let t_comp0 = Instant::now();
    let fault = FiniteFault3D::from_trace(
        &cfg.fault_trace,
        cfg.dip_deg,
        None,
        cfg.rake_deg,
        cfg.ztor_km,
        cfg.width_km,
        cfg.mag,
    );

    let n = store.stats.building_count;

    // Optional spatial residual station Kriging multiplier field across all buildings
    let kriging_mults: Option<Vec<f64>> = spatial_in.and_then(|sp| {
        if sp.station_obs.is_empty() || n == 0 {
            return None;
        }
        let mut s_lons = Vec::with_capacity(sp.station_obs.len());
        let mut s_lats = Vec::with_capacity(sp.station_obs.len());
        let mut s_res = Vec::with_capacity(sp.station_obs.len());
        for &(slon, slat, res) in &sp.station_obs {
            if slon.is_finite() && slat.is_finite() && res.is_finite() {
                s_lons.push(slon);
                s_lats.push(slat);
                s_res.push(res.clamp(-2.0, 2.0));
            }
        }
        if s_lons.is_empty() {
            return None;
        }
        let corr_len = if sp.kriging_corr_len_km > 0.5 {
            sp.kriging_corr_len_km
        } else {
            30.0
        };
        let unit_prior = vec![1.0_f64; n];
        let krig = assimilate_stations_kriging(
            &store.lon,
            &store.lat,
            &unit_prior,
            &s_lons,
            &s_lats,
            &s_res,
            corr_len,
            25,
        );
        Some(krig.pga_conditioned_g)
    });

    let topo_vec = spatial_in
        .and_then(|sp| sp.per_building_topo_st.as_deref())
        .filter(|v| v.len() == n);
    let slope_vec = spatial_in
        .and_then(|sp| sp.per_building_slope_deg.as_deref())
        .filter(|v| v.len() == n);
    let insar_vec = spatial_in
        .and_then(|sp| sp.per_building_insar_dpm.as_deref())
        .filter(|v| v.len() == n);
    let insar_weight = spatial_in.map_or(0.0, |sp| sp.insar_weight.clamp(0.0, 1.0));
    let use_spatial = kriging_mults.is_some()
        || topo_vec.is_some()
        || slope_vec.is_some()
        || (insar_vec.is_some() && insar_weight > 1e-6);

    let mut damage_grade = vec![0_u8; n];
    let mut collapse_prob_q = vec![0_u16; n];
    let mut pga_g_q = vec![0_u16; n];
    let mut ds_probs_q = vec![[0_u8; 4]; n];

    let chunk_size = 4096_usize;
    let chunk_folds: Vec<TileScenarioFold> = damage_grade
        .par_chunks_mut(chunk_size)
        .zip(collapse_prob_q.par_chunks_mut(chunk_size))
        .zip(pga_g_q.par_chunks_mut(chunk_size))
        .zip(ds_probs_q.par_chunks_mut(chunk_size))
        .enumerate()
        .map(
            |(chunk_idx, (((dg_chunk, cp_chunk), pga_chunk), ds_chunk))| {
                let base = chunk_idx * chunk_size;
                let mut fold = TileScenarioFold::default();
                for offset in 0..dg_chunk.len() {
                    let i = base + offset;
                    let class = CLASS_TABLE_CODE_TO_ENUM(store.class_codes[i]);
                    let ev = if use_spatial {
                        let sp_b = PerBuildingSpatialParams {
                            topo_st_override: topo_vec.map(|v| v[i] as f64),
                            slope_deg: slope_vec.map(|v| v[i] as f64),
                            kriging_mult: kriging_mults.as_ref().map(|v| v[i]),
                            insar_dpm: insar_vec.map(|v| v[i] as f64),
                            insar_weight,
                        };
                        eval_single_building_with_spatial(
                            &fault,
                            cfg,
                            store.lon[i],
                            store.lat[i],
                            store.area_m2[i] as f64,
                            store.floors[i],
                            store.height_m[i] as f64,
                            class,
                            store.soft_story[i],
                            store.vs30[i] as f64,
                            Some(sp_b),
                        )
                    } else {
                        eval_single_building(
                            &fault,
                            cfg,
                            store.lon[i],
                            store.lat[i],
                            store.area_m2[i] as f64,
                            store.floors[i],
                            store.height_m[i] as f64,
                            class,
                            store.soft_story[i],
                            store.vs30[i] as f64,
                        )
                    };
                    let mut best_k = 0_u8;
                    let mut best_p = ev.probs[0];
                    for (k, &pk) in ev.probs.iter().enumerate().skip(1) {
                        if pk > best_p {
                            best_p = pk;
                            best_k = k as u8;
                        }
                    }
                    dg_chunk[offset] = best_k;
                    cp_chunk[offset] = quantize_prob_u16(ev.probs[4] as f32);
                    pga_chunk[offset] = quantize_pga_u16(ev.pga_g as f32);
                    ds_chunk[offset] = quantize_ds_probs(ev.probs);

                    let exp_dmg =
                        ev.probs[1] + 2.0 * ev.probs[2] + 3.0 * ev.probs[3] + 4.0 * ev.probs[4];
                    fold.count += 1;
                    fold.sum_pga += ev.pga_g;
                    if ev.pga_g > fold.max_pga {
                        fold.max_pga = ev.pga_g;
                    }
                    for (dst, &src) in fold.sum_ds.iter_mut().zip(&ev.probs) {
                        *dst += src;
                    }
                    fold.heavy_plus += ev.probs[3] + ev.probs[4];
                    for (dst, &src) in fold.sev.iter_mut().zip(&ev.sev) {
                        *dst += src;
                    }
                    fold.disp_pers += ev.disp_pers;
                    fold.disp_hh += ev.disp_hh;
                    fold.loss_usd += ev.loss_usd;
                    fold.debris_m3 += ev.deb_m3;
                    fold.debris_ton += ev.deb_ton;
                    if ev.runout > fold.max_runout {
                        fold.max_runout = ev.runout;
                    }
                    if ev.extrap_warn {
                        fold.extrap_warns += 1;
                    }
                    fold.coll_p16 += ev.coll_p16;
                    fold.coll_p84 += ev.coll_p84;
                    fold.fatal_p16 += ev.fatal_p16;
                    fold.fatal_p84 += ev.fatal_p84;
                    fold.loss_p16 += ev.loss_p16;
                    fold.loss_p84 += ev.loss_p84;
                    if ev.newmark_dn_cm >= 5.0 {
                        fold.landslide_exposed += 1;
                    }
                    if ev.newmark_dn_cm > fold.max_newmark_dn_cm {
                        fold.max_newmark_dn_cm = ev.newmark_dn_cm;
                    }
                    fold.h3_map
                        .entry(store.h3_res8[i])
                        .and_modify(|e| {
                            e.building_count += 1;
                            e.sum_pga_g += ev.pga_g;
                            e.sum_expected_damage += exp_dmg;
                            e.sum_collapse_prob += ev.probs[4];
                            e.sum_debris_m3 += ev.deb_m3;
                            e.sum_fatalities += ev.sev[3];
                            e.sum_loss_usd += ev.loss_usd;
                        })
                        .or_insert(H3CellAggregate {
                            h3_index: store.h3_res8[i],
                            building_count: 1,
                            sum_pga_g: ev.pga_g,
                            sum_expected_damage: exp_dmg,
                            sum_collapse_prob: ev.probs[4],
                            sum_debris_m3: ev.deb_m3,
                            sum_fatalities: ev.sev[3],
                            sum_loss_usd: ev.loss_usd,
                        });
                }
                fold
            },
        )
        .collect();

    let mut total_fold = TileScenarioFold::default();
    for f in chunk_folds {
        total_fold.merge(f);
    }
    let compute_ms = t_comp0.elapsed().as_secs_f64() * 1000.0;

    let buf = Arc::new(RiskBuffer {
        scenario_id: scenario_id.to_string(),
        damage_grade,
        collapse_prob_q,
        pga_g_q,
        ds_probs_q: Some(ds_probs_q),
    });
    {
        let mut guard = store
            .risk_buffers
            .write()
            .map_err(|_| "risk_buffers write lock poisoned".to_string())?;
        guard.insert_bounded(scenario_id.to_string(), Arc::clone(&buf));
        guard.ensure_default(buf);
    }

    let h3_aggs: Vec<H3CellAggregate> = total_fold.h3_map.into_values().collect();
    let n_f = total_fold.count.max(1) as f64;
    let total_ms = t_total0.elapsed().as_secs_f64() * 1000.0;
    let summary = BatchAssessmentSummary {
        region_label: region.to_string(),
        building_count: total_fold.count,
        fast_mode: cfg.fast_mode,
        load_ms,
        compute_ms,
        write_ms: 0.0,
        total_ms,
        mean_pga_g: total_fold.sum_pga / n_f,
        max_pga_g: total_fold.max_pga,
        expected_ds_counts: total_fold.sum_ds,
        collapse_expected_count: total_fold.sum_ds[4],
        heavy_or_collapse_count: total_fold.heavy_plus,
        sev1_casualties: total_fold.sev[0],
        sev2_casualties: total_fold.sev[1],
        sev3_casualties: total_fold.sev[2],
        fatalities_expected: total_fold.sev[3],
        displaced_persons: total_fold.disp_pers,
        displaced_households: total_fold.disp_hh,
        economic_loss_usd: total_fold.loss_usd,
        economic_loss_try: total_fold.loss_usd * cfg.try_per_usd,
        debris_volume_m3: total_fold.debris_m3,
        debris_weight_ton: total_fold.debris_ton,
        max_debris_runout_m: total_fold.max_runout,
        extrapolation_warnings: total_fold.extrap_warns,
        h3_res8_cells: h3_aggs.len(),
        collapse_p16: total_fold.coll_p16.min(total_fold.sum_ds[4]),
        collapse_p50: total_fold.sum_ds[4],
        collapse_p84: total_fold.coll_p84.max(total_fold.sum_ds[4]),
        fatalities_p16: total_fold.fatal_p16.min(total_fold.sev[3]),
        fatalities_p50: total_fold.sev[3],
        fatalities_p84: total_fold.fatal_p84.max(total_fold.sev[3]),
        loss_usd_p16: total_fold.loss_p16.min(total_fold.loss_usd),
        loss_usd_p50: total_fold.loss_usd,
        loss_usd_p84: total_fold.loss_p84.max(total_fold.loss_usd),
        landslide_exposed_buildings: total_fold.landslide_exposed,
        max_newmark_dn_cm: total_fold.max_newmark_dn_cm,
    };
    Ok((summary, h3_aggs))
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct AftershockSequenceSummary {
    pub region_label: String,
    pub base_scenario_id: String,
    pub aftershock_scenario_id: String,
    pub aftershock_mag: f64,
    pub building_count: usize,
    pub prior_collapse_count: f64,
    pub post_collapse_count: f64,
    pub incremental_collapse_count: f64,
    pub upgraded_heavy_plus_count: f64,
    pub incremental_fatalities: f64,
    pub incremental_debris_m3: f64,
    pub mean_sa_aftershock_g: f64,
    pub compute_ms: f64,
}

#[derive(Default)]
struct AftershockFold {
    prior_collapse: f64,
    post_collapse: f64,
    upgraded_heavy_plus: f64,
    inc_fatalities: f64,
    inc_debris_m3: f64,
    sum_sa: f64,
}

impl AftershockFold {
    fn merge(&mut self, other: Self) {
        self.prior_collapse += other.prior_collapse;
        self.post_collapse += other.post_collapse;
        self.upgraded_heavy_plus += other.upgraded_heavy_plus;
        self.inc_fatalities += other.inc_fatalities;
        self.inc_debris_m3 += other.inc_debris_m3;
        self.sum_sa += other.sum_sa;
    }
}

/// Evaluate state-dependent Markov aftershock damage transitions on top of `base_scenario_id`
/// and store the updated `RiskBuffer` under `aftershock_scenario_id`.
pub fn assess_aftershock_sequence(
    region: &str,
    base_scenario_id: &str,
    aftershock_scenario_id: &str,
    parquet_path: Option<&Path>,
    aftershock_cfg: &BatchConfig,
) -> Result<AftershockSequenceSummary, String> {
    aftershock_cfg
        .logic_tree
        .validate()
        .map_err(|e| e.to_string())?;
    let store = match parquet_path {
        Some(p) => ensure_store(region, p)?,
        None => get_cached_store(region)?,
    };
    let prior_buf = get_risk_buffer(region, base_scenario_id)?;

    let t0 = Instant::now();
    let fault = FiniteFault3D::from_trace(
        &aftershock_cfg.fault_trace,
        aftershock_cfg.dip_deg,
        None,
        aftershock_cfg.rake_deg,
        aftershock_cfg.ztor_km,
        aftershock_cfg.width_km,
        aftershock_cfg.mag,
    );

    let n = store.stats.building_count;
    let mut damage_grade = vec![0_u8; n];
    let mut collapse_prob_q = vec![0_u16; n];
    let mut pga_g_q = vec![0_u16; n];
    let mut ds_probs_q = vec![[0_u8; 4]; n];

    let chunk_size = 4096_usize;
    let chunk_folds: Vec<AftershockFold> = damage_grade
        .par_chunks_mut(chunk_size)
        .zip(collapse_prob_q.par_chunks_mut(chunk_size))
        .zip(pga_g_q.par_chunks_mut(chunk_size))
        .zip(ds_probs_q.par_chunks_mut(chunk_size))
        .enumerate()
        .map(
            |(chunk_idx, (((dg_chunk, cp_chunk), pga_chunk), ds_chunk))| {
                let base = chunk_idx * chunk_size;
                let mut fold = AftershockFold::default();
                for offset in 0..dg_chunk.len() {
                    let i = base + offset;
                    let class = CLASS_TABLE_CODE_TO_ENUM(store.class_codes[i]);
                    let prior_probs: [f64; 5] = prior_buf.ds_probs_at(i);
                    let area = (store.area_m2[i] as f64).max(20.0);
                    let floors = store.floors[i].max(1);
                    let height_m = store.height_m[i] as f64;
                    let ev = eval_single_building(
                        &fault,
                        aftershock_cfg,
                        store.lon[i],
                        store.lat[i],
                        area,
                        floors,
                        height_m,
                        class,
                        store.soft_story[i],
                        store.vs30[i] as f64,
                    );
                    let (post_probs, _) = evaluate_aftershock_transition(
                        class,
                        prior_probs,
                        ev.sa_t1_g,
                        store.soft_story[i],
                    );
                    let gross_area = area * (floors as f64);
                    let (prior_sev, _, _) = estimate_casualties(
                        class,
                        prior_probs,
                        gross_area,
                        aftershock_cfg.occupancy,
                    );
                    let (post_sev, _, _) = estimate_casualties(
                        class,
                        post_probs,
                        gross_area,
                        aftershock_cfg.occupancy,
                    );
                    let (prior_deb, _, _) =
                        estimate_debris(class, prior_probs, area, height_m, floors);
                    let (post_deb, _, _) =
                        estimate_debris(class, post_probs, area, height_m, floors);

                    let mut best_k = 0_u8;
                    let mut best_p = post_probs[0];
                    for (k, &pk) in post_probs.iter().enumerate().skip(1) {
                        if pk > best_p {
                            best_p = pk;
                            best_k = k as u8;
                        }
                    }
                    dg_chunk[offset] = best_k;
                    cp_chunk[offset] = quantize_prob_u16(post_probs[4] as f32);
                    pga_chunk[offset] =
                        quantize_pga_u16((ev.pga_g as f32).max(prior_buf.pga_g_at(i)));
                    ds_chunk[offset] = quantize_ds_probs(post_probs);

                    fold.prior_collapse += prior_probs[4];
                    fold.post_collapse += post_probs[4];
                    let prior_hp = prior_probs[3] + prior_probs[4];
                    let post_hp = post_probs[3] + post_probs[4];
                    fold.upgraded_heavy_plus += (post_hp - prior_hp).max(0.0);
                    fold.inc_fatalities += (post_sev[3] - prior_sev[3]).max(0.0);
                    fold.inc_debris_m3 += (post_deb - prior_deb).max(0.0);
                    fold.sum_sa += ev.sa_t1_g;
                }
                fold
            },
        )
        .collect();

    let mut total_fold = AftershockFold::default();
    for f in chunk_folds {
        total_fold.merge(f);
    }
    let compute_ms = t0.elapsed().as_secs_f64() * 1000.0;

    let buf = Arc::new(RiskBuffer {
        scenario_id: aftershock_scenario_id.to_string(),
        damage_grade,
        collapse_prob_q,
        pga_g_q,
        ds_probs_q: Some(ds_probs_q),
    });
    {
        let mut guard = store
            .risk_buffers
            .write()
            .map_err(|_| "risk_buffers write lock poisoned".to_string())?;
        guard.insert_bounded(aftershock_scenario_id.to_string(), buf);
    }

    let n_f = n.max(1) as f64;
    Ok(AftershockSequenceSummary {
        region_label: region.to_string(),
        base_scenario_id: base_scenario_id.to_string(),
        aftershock_scenario_id: aftershock_scenario_id.to_string(),
        aftershock_mag: aftershock_cfg.mag,
        building_count: n,
        prior_collapse_count: total_fold.prior_collapse,
        post_collapse_count: total_fold.post_collapse,
        incremental_collapse_count: (total_fold.post_collapse - total_fold.prior_collapse).max(0.0),
        upgraded_heavy_plus_count: total_fold.upgraded_heavy_plus,
        incremental_fatalities: total_fold.inc_fatalities,
        incremental_debris_m3: total_fold.inc_debris_m3,
        mean_sa_aftershock_g: total_fold.sum_sa / n_f,
        compute_ms,
    })
}

/// Return populated `(x, y)` slippy tile coordinates for `region` at `zoom`.
pub fn list_populated_tiles(region: &str, zoom: u8) -> Result<Vec<(u32, u32)>, String> {
    let store = get_cached_store(region)?;
    let mut set: HashMap<u64, (u32, u32)> = HashMap::new();
    if zoom <= 12 {
        let shift = 12 - zoom;
        for &k in store.z12_buckets.keys() {
            let x12 = (k >> 32) as u32;
            let y12 = (k & 0xFFFF_FFFF) as u32;
            let x = x12 >> shift;
            let y = y12 >> shift;
            set.insert(tile_key(x, y), (x, y));
        }
    } else if zoom == 13 {
        for &k in store.z14_buckets.keys() {
            let x14 = (k >> 32) as u32;
            let y14 = (k & 0xFFFF_FFFF) as u32;
            let x = x14 >> 1;
            let y = y14 >> 1;
            set.insert(tile_key(x, y), (x, y));
        }
    } else if zoom == 14 {
        for &k in store.z14_buckets.keys() {
            let x = (k >> 32) as u32;
            let y = (k & 0xFFFF_FFFF) as u32;
            set.insert(k, (x, y));
        }
    } else {
        let shift = MERC_SHIFT - (zoom.min(20) as u32);
        for &(cx, cy) in &store.merc_xy {
            let x = cx >> shift;
            let y = cy >> shift;
            set.insert(tile_key(x, y), (x, y));
        }
    }
    let mut tiles: Vec<(u32, u32)> = set.into_values().collect();
    tiles.sort_unstable();
    Ok(tiles)
}

// ---------------------------------------------------------------------------
// Minimal Zero-Dependency Mapbox Vector Tile v2.1 Protobuf Encoder
// ---------------------------------------------------------------------------

#[inline]
fn write_varint_u64(out: &mut Vec<u8>, mut v: u64) {
    loop {
        let byte = (v & 0x7F) as u8;
        v >>= 7;
        if v == 0 {
            out.push(byte);
            break;
        }
        out.push(byte | 0x80);
    }
}

#[inline]
fn write_varint_u32(out: &mut Vec<u8>, v: u32) {
    write_varint_u64(out, v as u64);
}

#[inline]
fn zigzag_i32(d: i32) -> u32 {
    ((d << 1) ^ (d >> 31)) as u32
}

#[derive(Clone, PartialEq, Eq, Hash)]
enum MvtValueKey {
    Str(String),
    F32Bits(u32),
    U64(u64),
}

struct MvtLayerBuilder {
    name: &'static str,
    keys: Vec<String>,
    key_map: HashMap<String, u32>,
    values: Vec<MvtValueKey>,
    str_map: HashMap<String, u32>,
    u64_map: HashMap<u64, u32>,
    f32_map: HashMap<u32, u32>,
    features_buf: Vec<u8>,
    feature_scratch: Vec<u8>,
    packed_tags_scratch: Vec<u8>,
    packed_geom_scratch: Vec<u8>,
    tags_scratch: Vec<u32>,
    geom_scratch: Vec<u32>,
}

impl MvtLayerBuilder {
    fn new(name: &'static str) -> Self {
        Self {
            name,
            keys: Vec::with_capacity(12),
            key_map: HashMap::with_capacity(16),
            values: Vec::with_capacity(64),
            str_map: HashMap::with_capacity(32),
            u64_map: HashMap::with_capacity(64),
            f32_map: HashMap::with_capacity(128),
            features_buf: Vec::with_capacity(32_768),
            feature_scratch: Vec::with_capacity(256),
            packed_tags_scratch: Vec::with_capacity(64),
            packed_geom_scratch: Vec::with_capacity(128),
            tags_scratch: Vec::with_capacity(24),
            geom_scratch: Vec::with_capacity(64),
        }
    }

    #[inline]
    fn intern_key(&mut self, k: &str) -> u32 {
        if let Some(&idx) = self.key_map.get(k) {
            return idx;
        }
        let idx = self.keys.len() as u32;
        self.keys.push(k.to_string());
        self.key_map.insert(k.to_string(), idx);
        idx
    }

    #[inline]
    fn intern_str(&mut self, s: &str) -> u32 {
        if let Some(&idx) = self.str_map.get(s) {
            return idx;
        }
        let idx = self.values.len() as u32;
        let owned = s.to_string();
        self.values.push(MvtValueKey::Str(owned.clone()));
        self.str_map.insert(owned, idx);
        idx
    }

    #[inline]
    fn intern_u64(&mut self, v: u64) -> u32 {
        if let Some(&idx) = self.u64_map.get(&v) {
            return idx;
        }
        let idx = self.values.len() as u32;
        self.values.push(MvtValueKey::U64(v));
        self.u64_map.insert(v, idx);
        idx
    }

    #[inline]
    fn intern_f32(&mut self, v: f32) -> u32 {
        let bits = if v == 0.0 { 0.0_f32 } else { v }.to_bits();
        if let Some(&idx) = self.f32_map.get(&bits) {
            return idx;
        }
        let idx = self.values.len() as u32;
        self.values.push(MvtValueKey::F32Bits(bits));
        self.f32_map.insert(bits, idx);
        idx
    }

    #[inline]
    fn push_tag_str(&mut self, k: &str, v: &str) {
        let ki = self.intern_key(k);
        let vi = self.intern_str(v);
        self.tags_scratch.push(ki);
        self.tags_scratch.push(vi);
    }

    #[inline]
    fn push_tag_u64(&mut self, k: &str, v: u64) {
        let ki = self.intern_key(k);
        let vi = self.intern_u64(v);
        self.tags_scratch.push(ki);
        self.tags_scratch.push(vi);
    }

    #[inline]
    fn push_tag_f32(&mut self, k: &str, v: f32) {
        let ki = self.intern_key(k);
        let vi = self.intern_f32(v);
        self.tags_scratch.push(ki);
        self.tags_scratch.push(vi);
    }

    #[inline]
    fn begin_feature(&mut self) {
        self.tags_scratch.clear();
        self.geom_scratch.clear();
    }

    /// Encode clockwise exterior ring polygon (`pts` in tile pixel coordinates) into `geom_scratch`
    /// and append Feature submessage to `features_buf` if ring has non-zero screen area.
    fn commit_polygon(&mut self, id: u64, pts: &mut Vec<(i32, i32)>) -> bool {
        // Deduplicate adjacent vertices cleanly.
        let mut w = 0_usize;
        for i in 0..pts.len() {
            if w == 0 || pts[i] != pts[w - 1] {
                pts[w] = pts[i];
                w += 1;
            }
        }
        pts.truncate(w);
        if pts.len() >= 2 && pts.first() == pts.last() {
            pts.pop();
        }
        if pts.len() < 3 {
            return false;
        }

        // Enforce clockwise winding in MVT screen coordinates (+y down -> signed area > 0).
        let mut area2 = 0_i64;
        for i in 0..pts.len() {
            let (x1, y1) = pts[i];
            let (x2, y2) = pts[(i + 1) % pts.len()];
            area2 += (x1 as i64) * (y2 as i64) - (x2 as i64) * (y1 as i64);
        }
        if area2 == 0 {
            return false;
        }
        if area2 < 0 {
            pts.reverse();
        }

        self.geom_scratch.clear();
        // MoveTo(1)
        self.geom_scratch.push((1 << 3) | 1);
        self.geom_scratch.push(zigzag_i32(pts[0].0));
        self.geom_scratch.push(zigzag_i32(pts[0].1));
        let mut cx = pts[0].0;
        let mut cy = pts[0].1;

        // LineTo(pts.len() - 1)
        let line_count = (pts.len() - 1) as u32;
        self.geom_scratch.push((line_count << 3) | 2);
        for &(px, py) in pts.iter().skip(1) {
            self.geom_scratch.push(zigzag_i32(px - cx));
            self.geom_scratch.push(zigzag_i32(py - cy));
            cx = px;
            cy = py;
        }
        // ClosePath(1)
        self.geom_scratch.push((1 << 3) | 7);

        // Encode Feature message into feature_scratch
        self.feature_scratch.clear();
        // field 1: id (uint64)
        self.feature_scratch.push(0x08);
        write_varint_u64(&mut self.feature_scratch, id);
        // field 2: packed tags
        if !self.tags_scratch.is_empty() {
            self.packed_tags_scratch.clear();
            for &t in &self.tags_scratch {
                write_varint_u32(&mut self.packed_tags_scratch, t);
            }
            self.feature_scratch.push(0x12);
            write_varint_u32(
                &mut self.feature_scratch,
                self.packed_tags_scratch.len() as u32,
            );
            self.feature_scratch
                .extend_from_slice(&self.packed_tags_scratch);
        }
        // field 3: type = 3 (POLYGON)
        self.feature_scratch.push(0x18);
        self.feature_scratch.push(3);
        // field 4: packed geometry
        self.packed_geom_scratch.clear();
        for &g in &self.geom_scratch {
            write_varint_u32(&mut self.packed_geom_scratch, g);
        }
        self.feature_scratch.push(0x22);
        write_varint_u32(
            &mut self.feature_scratch,
            self.packed_geom_scratch.len() as u32,
        );
        self.feature_scratch
            .extend_from_slice(&self.packed_geom_scratch);

        // Append as Tile.Layer.features field (tag = 2 -> 0x12)
        self.features_buf.push(0x12);
        write_varint_u32(&mut self.features_buf, self.feature_scratch.len() as u32);
        self.features_buf.extend_from_slice(&self.feature_scratch);
        true
    }

    fn is_empty(&self) -> bool {
        self.features_buf.is_empty()
    }

    /// Encode this Layer as Tile field `layers = 3` (wire tag `0x1a`) into `out`.
    fn write_into_tile(self, out: &mut Vec<u8>) {
        if self.features_buf.is_empty() {
            return;
        }
        let mut layer_buf = Vec::with_capacity(self.features_buf.len() + 512);
        // field 15: version = 2
        layer_buf.push(0x78);
        layer_buf.push(2);
        // field 1: name (string)
        layer_buf.push(0x0A);
        write_varint_u32(&mut layer_buf, self.name.len() as u32);
        layer_buf.extend_from_slice(self.name.as_bytes());
        // field 2: features (pre-encoded)
        layer_buf.extend_from_slice(&self.features_buf);
        // field 3: keys
        for k in &self.keys {
            layer_buf.push(0x1A);
            write_varint_u32(&mut layer_buf, k.len() as u32);
            layer_buf.extend_from_slice(k.as_bytes());
        }
        // field 4: values
        let mut val_buf = Vec::with_capacity(64);
        for v in &self.values {
            val_buf.clear();
            match v {
                MvtValueKey::Str(s) => {
                    val_buf.push(0x0A);
                    write_varint_u32(&mut val_buf, s.len() as u32);
                    val_buf.extend_from_slice(s.as_bytes());
                }
                MvtValueKey::F32Bits(bits) => {
                    val_buf.push(0x15);
                    val_buf.extend_from_slice(&bits.to_le_bytes());
                }
                MvtValueKey::U64(u) => {
                    val_buf.push(0x28);
                    write_varint_u64(&mut val_buf, *u);
                }
            }
            layer_buf.push(0x22);
            write_varint_u32(&mut layer_buf, val_buf.len() as u32);
            layer_buf.extend_from_slice(&val_buf);
        }
        // field 5: extent = 4096
        layer_buf.push(0x28);
        write_varint_u32(&mut layer_buf, MVT_EXTENT);

        out.push(0x1A);
        write_varint_u32(out, layer_buf.len() as u32);
        out.extend_from_slice(&layer_buf);
    }
}

#[inline]
const fn damage_grade_label(g: u8) -> &'static str {
    match g {
        4 => "D4_Collapse",
        3 => "D3_Extensive",
        2 => "D2_Moderate",
        1 => "D1_Slight",
        _ => "D0_None",
    }
}

#[inline]
fn world_to_tile_px(wx: u32, wy: u32, z: u8, tx: u32, ty: u32) -> (i32, i32) {
    let z_clamped = z.min(22);
    let scale = (MVT_EXTENT as i128) * (1_i128 << z_clamped);
    let gx = ((wx as i128) * scale) >> MERC_SHIFT;
    let gy = ((wy as i128) * scale) >> MERC_SHIFT;
    let ox = (tx as i128) * (MVT_EXTENT as i128);
    let oy = (ty as i128) * (MVT_EXTENT as i128);
    let px = (gx - ox).clamp(-256, (MVT_EXTENT as i128) + 256) as i32;
    let py = (gy - oy).clamp(-256, (MVT_EXTENT as i128) + 256) as i32;
    (px, py)
}

#[derive(Clone, Copy)]
struct TileCoord {
    z: u8,
    x: u32,
    y: u32,
}

fn push_building_feature(
    layer: &mut MvtLayerBuilder,
    store: &CityTileStore,
    risk: &RiskBuffer,
    row_idx: usize,
    tc: TileCoord,
    pts_buf: &mut Vec<(i32, i32)>,
) {
    let s = store.ring_offsets[row_idx] as usize;
    let e = store.ring_offsets[row_idx + 1] as usize;
    if e <= s + 2 {
        return;
    }

    let mut min_px = i32::MAX;
    let mut max_px = i32::MIN;
    let mut min_py = i32::MAX;
    let mut max_py = i32::MIN;

    pts_buf.clear();
    for &(wx, wy) in &store.ring_xy[s..e] {
        let (px, py) = world_to_tile_px(wx, wy, tc.z, tc.x, tc.y);
        min_px = min_px.min(px);
        max_px = max_px.max(px);
        min_py = min_py.min(py);
        max_py = max_py.max(py);
        pts_buf.push((px, py));
    }

    // Fast tile frustum cull with buffer margin [-128..4224]
    if max_px < -64
        || min_px > (MVT_EXTENT as i32 + 64)
        || max_py < -64
        || min_py > (MVT_EXTENT as i32 + 64)
    {
        return;
    }

    let dg = risk.damage_grade[row_idx];
    let cprob = (risk.collapse_prob_at(row_idx) * 1000.0).round() * 0.001;
    let pga = (risk.pga_g_at(row_idx) * 1000.0).round() * 0.001;
    let bid = store.building_id[row_idx] as u64;
    let typ = CLASS_TABLE_CODE_TO_ENUM(store.class_codes[row_idx]).as_str();

    layer.begin_feature();
    layer.push_tag_u64("building_id", bid);
    layer.push_tag_u64("damage_grade", dg as u64);
    layer.push_tag_str("damage_label", damage_grade_label(dg));
    layer.push_tag_f32("collapse_prob", cprob);
    layer.push_tag_f32("pga_g", pga);
    layer.push_tag_f32("height", (store.height_m[row_idx] * 10.0).round() * 0.1);
    layer.push_tag_u64("floors", store.floors[row_idx] as u64);
    layer.push_tag_str("typology", typ);
    layer.commit_polygon(bid, pts_buf);
}

#[derive(Default, Clone)]
struct OverviewCell {
    count: u64,
    collapsed: u64,
    sum_damage: f64,
    sum_height: f64,
}

fn emit_overview_grid_layer(
    store: &CityTileStore,
    risk: &RiskBuffer,
    row_indices: impl Iterator<Item = u32>,
    tc: TileCoord,
    grid_n: usize,
) -> Option<MvtLayerBuilder> {
    let mut cells = vec![OverviewCell::default(); grid_n * grid_n];
    let z_clamped = tc.z.min(22);
    let tile_span_x0 = (tc.x as i128) * (grid_n as i128);
    let tile_span_y0 = (tc.y as i128) * (grid_n as i128);
    let scale = (grid_n as i128) * (1_i128 << z_clamped);
    let mut any = false;

    for r_u32 in row_indices {
        let i = r_u32 as usize;
        let (cx, cy) = store.merc_xy[i];
        let gx = (((cx as i128) * scale) >> MERC_SHIFT) - tile_span_x0;
        let gy = (((cy as i128) * scale) >> MERC_SHIFT) - tile_span_y0;
        if gx < 0 || gy < 0 || gx >= grid_n as i128 || gy >= grid_n as i128 {
            continue;
        }
        let cell = &mut cells[(gy as usize) * grid_n + (gx as usize)];
        cell.count += 1;
        let dg = risk.damage_grade[i];
        if dg >= 4 {
            cell.collapsed += 1;
        }
        cell.sum_damage += dg as f64;
        cell.sum_height += store.height_m[i] as f64;
        any = true;
    }

    if !any {
        return None;
    }

    let mut layer = MvtLayerBuilder::new("buildings_overview");
    let cell_px = (MVT_EXTENT as i32) / (grid_n as i32);
    let mut pts = Vec::with_capacity(4);
    for gy in 0..grid_n {
        for gx in 0..grid_n {
            let cell = &cells[gy * grid_n + gx];
            if cell.count == 0 {
                continue;
            }
            let x0 = (gx as i32) * cell_px;
            let y0 = (gy as i32) * cell_px;
            let x1 = x0 + cell_px;
            let y1 = y0 + cell_px;
            pts.clear();
            pts.extend_from_slice(&[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]);

            let fid =
                (((tc.z as u64) << 40) | ((tc.x as u64 & 0xFFFFF) << 20) | (tc.y as u64 & 0xFFFFF))
                    .wrapping_mul(1024)
                    + ((gy * grid_n + gx) as u64);
            let n_f = cell.count as f64;
            let collapse_rate = (cell.collapsed as f64 / n_f) as f32;
            let mean_damage = (cell.sum_damage / n_f) as f32;
            let mean_height = (cell.sum_height / n_f) as f32;

            layer.begin_feature();
            layer.push_tag_u64("count", cell.count);
            layer.push_tag_u64("collapsed_count", cell.collapsed);
            layer.push_tag_f32("collapse_rate", (collapse_rate * 1000.0).round() * 0.001);
            layer.push_tag_f32("mean_damage", (mean_damage * 100.0).round() * 0.01);
            layer.push_tag_f32("mean_height", (mean_height * 10.0).round() * 0.1);
            layer.commit_polygon(fid, &mut pts);
        }
    }

    if layer.is_empty() {
        None
    } else {
        Some(layer)
    }
}

/// Render a Mapbox Vector Tile (MVT v2.1 protobuf, extent 4096) for `(region, scenario_id, z, x, y)`.
/// Returns empty `Vec<u8>` if the tile contains no buildings.
pub fn render_mvt_tile(
    region: &str,
    scenario_id: &str,
    z: u8,
    x: u32,
    y: u32,
) -> Result<Vec<u8>, String> {
    let store = get_cached_store(region)?;
    let risk = get_risk_buffer(region, scenario_id)?;
    let tc = TileCoord { z, x, y };
    let mut out = Vec::new();
    let mut pts_buf = Vec::with_capacity(16);

    if z >= 14 {
        let shift = z - 14;
        let bx = x >> shift;
        let by = y >> shift;
        let Some(rows) = store.z14_buckets.get(&tile_key(bx, by)) else {
            return Ok(out);
        };
        let mut layer = MvtLayerBuilder::new("buildings");
        if z > 14 {
            let shift_z = MERC_SHIFT - (z.min(22) as u32);
            let span = 1_u64 << shift_z;
            let pad = span >> 2;
            let min_mx = ((x as u64) << shift_z).saturating_sub(pad);
            let max_mx = (((x as u64) + 1) << shift_z).saturating_add(pad);
            let min_my = ((y as u64) << shift_z).saturating_sub(pad);
            let max_my = (((y as u64) + 1) << shift_z).saturating_add(pad);
            for &r_u32 in rows {
                let r = r_u32 as usize;
                let (cx, cy) = store.merc_xy[r];
                let cx64 = cx as u64;
                let cy64 = cy as u64;
                if cx64 < min_mx || cx64 > max_mx || cy64 < min_my || cy64 > max_my {
                    continue;
                }
                push_building_feature(&mut layer, &store, &risk, r, tc, &mut pts_buf);
            }
        } else {
            for &r_u32 in rows {
                push_building_feature(&mut layer, &store, &risk, r_u32 as usize, tc, &mut pts_buf);
            }
        }
        layer.write_into_tile(&mut out);
        return Ok(out);
    }

    if z == 13 {
        let mut candidate_rows: Vec<u32> = Vec::with_capacity(2048);
        for dx in 0..2_u32 {
            for dy in 0..2_u32 {
                if let Some(bucket) = store
                    .z14_buckets
                    .get(&tile_key((x << 1) + dx, (y << 1) + dy))
                {
                    candidate_rows.extend_from_slice(bucket);
                }
            }
        }
        if candidate_rows.is_empty() {
            return Ok(out);
        }
        candidate_rows.sort_unstable();
        candidate_rows.dedup();

        if let Some(overview) =
            emit_overview_grid_layer(&store, &risk, candidate_rows.iter().copied(), tc, 16)
        {
            overview.write_into_tile(&mut out);
        }
        let mut bld_layer = MvtLayerBuilder::new("buildings");
        let cap = 4500_usize;
        let step = (candidate_rows.len() / cap).max(1);
        for &r_u32 in candidate_rows.iter().step_by(step).take(cap) {
            push_building_feature(
                &mut bld_layer,
                &store,
                &risk,
                r_u32 as usize,
                tc,
                &mut pts_buf,
            );
        }
        bld_layer.write_into_tile(&mut out);
        return Ok(out);
    }

    // Z <= 12: aggregate Z12 buckets into a 32x32 density + collapse heat grid.
    let mut collected: Vec<u32> = Vec::new();
    if z == 12 {
        if let Some(rows) = store.z12_buckets.get(&tile_key(x, y)) {
            collected.extend_from_slice(rows);
        }
    } else {
        let shift = 12 - z;
        let x0 = x << shift;
        let x1 = (x + 1) << shift;
        let y0 = y << shift;
        let y1 = (y + 1) << shift;
        for (&k, rows) in &store.z12_buckets {
            let bx = (k >> 32) as u32;
            let by = (k & 0xFFFF_FFFF) as u32;
            if bx >= x0 && bx < x1 && by >= y0 && by < y1 {
                collected.extend_from_slice(rows);
            }
        }
    }
    if !collected.is_empty() {
        if let Some(overview) =
            emit_overview_grid_layer(&store, &risk, collected.into_iter(), tc, 32)
        {
            overview.write_into_tile(&mut out);
        }
    }

    Ok(out)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BuildingQueryRow {
    pub id: String,
    pub building_id: u32,
    pub typology: String,
    pub floors: u8,
    pub height_m: f32,
    pub area_m2: f32,
    pub vs30: f32,
    pub soft_story: bool,
    pub lon: f64,
    pub lat: f64,
    pub pga_g: f32,
    pub p_collapse: f32,
    pub damage_grade: u8,
    pub damage_label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BuildingQueryPage {
    pub region: String,
    pub scenario_id: String,
    pub total_city_buildings: usize,
    pub total_matched: usize,
    pub offset: usize,
    pub limit: usize,
    pub items: Vec<BuildingQueryRow>,
}

#[derive(Debug, Clone, Default)]
pub struct CityBuildingFilter {
    pub bbox: Option<[f64; 4]>,
    pub min_grade: Option<u8>,
    pub max_grade: Option<u8>,
    pub min_floors: Option<u8>,
    pub limit: usize,
    pub offset: usize,
}

fn build_building_query_row(
    store: &CityTileStore,
    risk: &RiskBuffer,
    i: usize,
) -> BuildingQueryRow {
    let bid = store.building_id[i];
    let dg = risk.damage_grade[i];
    BuildingQueryRow {
        id: format!("BLD_{bid}"),
        building_id: bid,
        typology: CLASS_TABLE_CODE_TO_ENUM(store.class_codes[i])
            .as_str()
            .to_string(),
        floors: store.floors[i],
        height_m: store.height_m[i],
        area_m2: store.area_m2[i],
        vs30: store.vs30[i],
        soft_story: store.soft_story[i],
        lon: store.lon[i],
        lat: store.lat[i],
        pga_g: risk.pga_g_at(i),
        p_collapse: risk.collapse_prob_at(i),
        damage_grade: dg,
        damage_label: damage_grade_label(dg).to_string(),
    }
}

/// Pure in-memory offline inventory query across loaded `CityTileStore` + `RiskBuffer`.
pub fn query_city_buildings(
    region: &str,
    scenario_id: &str,
    filter: &CityBuildingFilter,
) -> Result<BuildingQueryPage, String> {
    let reg = region.trim().to_ascii_lowercase();
    let store = get_cached_store(&reg)?;
    let risk = get_risk_buffer(&reg, scenario_id)?;
    let n = store.building_id.len();
    let mut matched: Vec<usize> = Vec::new();

    for i in 0..n {
        if let Some([min_lon, min_lat, max_lon, max_lat]) = filter.bbox {
            let x = store.lon[i];
            let y = store.lat[i];
            if x < min_lon || x > max_lon || y < min_lat || y > max_lat {
                continue;
            }
        }
        let dg = risk.damage_grade[i];
        if let Some(min_g) = filter.min_grade {
            if dg < min_g {
                continue;
            }
        }
        if let Some(max_g) = filter.max_grade {
            if dg > max_g {
                continue;
            }
        }
        if let Some(min_f) = filter.min_floors {
            if store.floors[i] < min_f {
                continue;
            }
        }
        matched.push(i);
    }

    matched.sort_unstable_by(|&a, &b| {
        risk.collapse_prob_at(b)
            .partial_cmp(&risk.collapse_prob_at(a))
            .unwrap_or(std::cmp::Ordering::Equal)
    });

    let total_matched = matched.len();
    let limit = filter.limit.clamp(1, 1000);
    let offset = filter.offset.min(total_matched);
    let end = offset.saturating_add(limit).min(total_matched);
    let items = matched[offset..end]
        .iter()
        .map(|&idx| build_building_query_row(&store, &risk, idx))
        .collect();

    Ok(BuildingQueryPage {
        region: reg,
        scenario_id: risk.scenario_id.clone(),
        total_city_buildings: n,
        total_matched,
        offset,
        limit,
        items,
    })
}

/// Pure in-memory single-building dossier lookup from `CityTileStore` + `RiskBuffer`.
pub fn get_building_detail(
    region: &str,
    scenario_id: &str,
    building_id: u32,
) -> Result<Option<BuildingQueryRow>, String> {
    let reg = region.trim().to_ascii_lowercase();
    let store = get_cached_store(&reg)?;
    let risk = get_risk_buffer(&reg, scenario_id)?;
    let found = store.building_id.iter().position(|&id| id == building_id);
    Ok(found.map(|i| build_building_query_row(&store, &risk, i)))
}

/// Return `(lon, lat)` centroid vectors in exact tile-store row order for fast spatial sampling.
pub fn get_city_coords(region: &str, parquet_path: &Path) -> Result<(Vec<f64>, Vec<f64>), String> {
    let store = ensure_store(region, parquet_path)?;
    Ok((store.lon.clone(), store.lat.clone()))
}

/// Summary of in-memory tile stores and cached RiskBuffer heap usage.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RegionMemoryStats {
    pub region: String,
    pub building_count: usize,
    pub cached_risk_buffers: usize,
    pub ds_prob_buffers: usize,
    pub risk_buffer_heap_bytes: usize,
}

pub fn list_memory_stats() -> Vec<RegionMemoryStats> {
    let Ok(guard) = stores_registry().read() else {
        return Vec::new();
    };
    let mut out = Vec::with_capacity(guard.len());
    for store in guard.values() {
        let (cached_risk_buffers, ds_prob_buffers, risk_buffer_heap_bytes) =
            if let Ok(rg) = store.risk_buffers.read() {
                let mut total_b = 0_usize;
                let mut ds_cnt = 0_usize;
                for buf in rg.map.values() {
                    total_b += buf.heap_bytes();
                    if buf.has_ds_probs() {
                        ds_cnt += 1;
                    }
                }
                (rg.map.len(), ds_cnt, total_b)
            } else {
                (0, 0, 0)
            };
        out.push(RegionMemoryStats {
            region: store.stats.region.clone(),
            building_count: store.stats.building_count,
            cached_risk_buffers,
            ds_prob_buffers,
            risk_buffer_heap_bytes,
        });
    }
    out.sort_by(|a, b| a.region.cmp(&b.region));
    out
}

/// List metadata for all city stores currently cached in RAM.
pub fn list_loaded_regions() -> Vec<CityIndexStats> {
    let Ok(guard) = stores_registry().read() else {
        return Vec::new();
    };
    let mut out: Vec<CityIndexStats> = guard.values().map(|s| s.stats.clone()).collect();
    out.sort_by(|a, b| a.region.cmp(&b.region));
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn write_test_wkb_polygon(pts: &[(f64, f64)]) -> Vec<u8> {
        let mut buf = Vec::new();
        buf.push(1_u8); // LE
        buf.extend_from_slice(&3_u32.to_le_bytes()); // Polygon
        buf.extend_from_slice(&1_u32.to_le_bytes()); // 1 ring
        buf.extend_from_slice(&(pts.len() as u32).to_le_bytes());
        for &(x, y) in pts {
            buf.extend_from_slice(&x.to_le_bytes());
            buf.extend_from_slice(&y.to_le_bytes());
        }
        buf
    }

    fn write_test_wkb_multipolygon(polys: &[Vec<(f64, f64)>]) -> Vec<u8> {
        let mut buf = Vec::new();
        buf.push(1_u8);
        buf.extend_from_slice(&6_u32.to_le_bytes());
        buf.extend_from_slice(&(polys.len() as u32).to_le_bytes());
        for pts in polys {
            buf.extend_from_slice(&write_test_wkb_polygon(pts));
        }
        buf
    }

    #[test]
    fn test_wkb_polygon_and_multipolygon_parsing() {
        let poly = write_test_wkb_polygon(&[
            (36.1600, 36.2020),
            (36.1602, 36.2020),
            (36.1602, 36.2022),
            (36.1600, 36.2022),
            (36.1600, 36.2020),
        ]);
        let parsed = parse_wkb_exterior_ring(&poly).expect("polygon parses");
        assert_eq!(parsed.len(), 4);

        let small = vec![
            (36.1600, 36.2020),
            (36.1601, 36.2020),
            (36.1601, 36.2021),
            (36.1600, 36.2020),
        ];
        let large = vec![
            (36.1610, 36.2020),
            (36.1618, 36.2020),
            (36.1618, 36.2028),
            (36.1610, 36.2028),
            (36.1610, 36.2020),
        ];
        let mp = write_test_wkb_multipolygon(&[small, large]);
        let parsed_mp = parse_wkb_exterior_ring(&mp).expect("multipolygon parses");
        assert_eq!(parsed_mp.len(), 4);
        assert!((parsed_mp[0].0 - 36.1610).abs() < 1e-9);
    }

    fn decode_varint(buf: &[u8], pos: &mut usize) -> u64 {
        let mut res = 0_u64;
        let mut shift = 0_u32;
        loop {
            let b = buf[*pos];
            *pos += 1;
            res |= ((b & 0x7F) as u64) << shift;
            if (b & 0x80) == 0 {
                return res;
            }
            shift += 7;
        }
    }

    fn verify_mvt_wire(bytes: &[u8]) -> (String, u64, u64, usize) {
        assert!(!bytes.is_empty());
        let mut pos = 0_usize;
        let tag = decode_varint(bytes, &mut pos);
        assert_eq!(tag, 0x1A, "Tile top field must be repeated Layer (field 3)");
        let layer_len = decode_varint(bytes, &mut pos) as usize;
        let layer_slice = &bytes[pos..pos + layer_len];
        let mut lp = 0_usize;
        let mut name = String::new();
        let mut version = 0_u64;
        let mut extent = 0_u64;
        let mut feature_count = 0_usize;
        while lp < layer_slice.len() {
            let ftag = decode_varint(layer_slice, &mut lp);
            let field_num = ftag >> 3;
            let wire_type = ftag & 7;
            match (field_num, wire_type) {
                (1, 2) => {
                    let slen = decode_varint(layer_slice, &mut lp) as usize;
                    name = String::from_utf8_lossy(&layer_slice[lp..lp + slen]).into_owned();
                    lp += slen;
                }
                (2, 2) => {
                    let flen = decode_varint(layer_slice, &mut lp) as usize;
                    lp += flen;
                    feature_count += 1;
                }
                (5, 0) => extent = decode_varint(layer_slice, &mut lp),
                (15, 0) => version = decode_varint(layer_slice, &mut lp),
                (_, 0) => {
                    let _ = decode_varint(layer_slice, &mut lp);
                }
                (_, 2) => {
                    let blen = decode_varint(layer_slice, &mut lp) as usize;
                    lp += blen;
                }
                _ => panic!("unexpected wire type {wire_type}"),
            }
        }
        (name, version, extent, feature_count)
    }

    fn make_synthetic_store(region: &str) -> CityTileStore {
        let lon0 = 36.1605;
        let lat0 = 36.2025;
        let poly = [
            lon_lat_to_merc_fixed(lon0 - 0.0002, lat0 - 0.0002),
            lon_lat_to_merc_fixed(lon0 + 0.0002, lat0 - 0.0002),
            lon_lat_to_merc_fixed(lon0 + 0.0002, lat0 + 0.0002),
            lon_lat_to_merc_fixed(lon0 - 0.0002, lat0 + 0.0002),
        ];
        let c_merc = lon_lat_to_merc_fixed(lon0, lat0);
        let (tx14, ty14) = lon_lat_to_tile(lon0, lat0, 14);
        let (tx12, ty12) = lon_lat_to_tile(lon0, lat0, 12);
        let mut z14_buckets = HashMap::new();
        z14_buckets.insert(tile_key(tx14, ty14), vec![0_u32]);
        let mut z12_buckets = HashMap::new();
        z12_buckets.insert(tile_key(tx12, ty12), vec![0_u32]);
        let risk_cache = RiskBufferCache::with_default(Arc::new(RiskBuffer::from_f32_vecs(
            "default".to_string(),
            vec![1],
            vec![0.05],
            vec![0.25],
            Some(vec![quantize_ds_probs([0.50, 0.30, 0.12, 0.05, 0.03])]),
        )));
        CityTileStore {
            stats: CityIndexStats {
                region: region.to_string(),
                parquet_path: "synthetic".to_string(),
                building_count: 1,
                vertex_count: 4,
                z14_buckets: 1,
                z12_buckets: 1,
                min_lon: lon0 - 0.001,
                max_lon: lon0 + 0.001,
                min_lat: lat0 - 0.001,
                max_lat: lat0 + 0.001,
                load_ms: 0.1,
            },
            building_id: vec![42],
            h3_res8: vec![0],
            lon: vec![lon0],
            lat: vec![lat0],
            area_m2: vec![240.0],
            floors: vec![6],
            height_m: vec![19.5],
            class_codes: vec![BuildingClass::CrLfinfCdlH4_7 as u8],
            soft_story: vec![false],
            vs30: vec![260.0],
            ring_xy: poly.to_vec(),
            ring_offsets: vec![0, 4],
            merc_xy: vec![c_merc],
            z14_buckets,
            z12_buckets,
            risk_buffers: RwLock::new(risk_cache),
        }
    }

    #[test]
    fn test_mvt_v2_wire_encoding_and_winding() {
        let reg = "unit_mvt_wire";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), store);

        let (tx, ty) = lon_lat_to_tile(36.1605, 36.2025, 15);
        let bytes = render_mvt_tile(reg, "default", 15, tx, ty).expect("mvt render");
        let (layer_name, ver, extent, feat_cnt) = verify_mvt_wire(&bytes);
        assert_eq!(layer_name, "buildings");
        assert_eq!(ver, 2);
        assert_eq!(extent, 4096);
        assert_eq!(feat_cnt, 1);

        // Counter-clockwise vs clockwise points both enforce positive area (> 0) in screen space
        let mut lb = MvtLayerBuilder::new("test");
        lb.begin_feature();
        lb.push_tag_u64("damage_grade", 4);
        let mut ccw = vec![(100, 100), (100, 200), (200, 200), (200, 100)];
        assert!(lb.commit_polygon(1, &mut ccw));
        let area2: i64 = (0..ccw.len())
            .map(|i| {
                let (x1, y1) = ccw[i];
                let (x2, y2) = ccw[(i + 1) % ccw.len()];
                (x1 as i64) * (y2 as i64) - (x2 as i64) * (y1 as i64)
            })
            .sum();
        assert!(
            area2 > 0,
            "MVT screen ring winding must yield positive area"
        );
    }

    #[test]
    fn test_dynamic_risk_buffer_recoloring() {
        let reg = "unit_recolor";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), store);

        let (tx, ty) = lon_lat_to_tile(36.1605, 36.2025, 15);
        let mvt_low = render_mvt_tile(reg, "default", 15, tx, ty).expect("low risk mvt");

        set_city_risk_buffer(reg, "severe_eq", vec![4], vec![0.89], vec![1.12])
            .expect("swap risk buffer");
        let mvt_high = render_mvt_tile(reg, "severe_eq", 15, tx, ty).expect("high risk mvt");

        assert_ne!(mvt_low, mvt_high);
        assert!(mvt_high
            .windows(b"D4_Collapse".len())
            .any(|w| w == b"D4_Collapse"));
        assert!(mvt_low
            .windows(b"D1_Slight".len())
            .any(|w| w == b"D1_Slight"));
    }

    #[test]
    fn test_risk_buffer_lru_eviction() {
        let reg = "unit_lru";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), Arc::clone(&store));

        for idx in 0..20 {
            set_city_risk_buffer(reg, &format!("s_{idx:02}"), vec![2], vec![0.3], vec![0.4])
                .expect("insert risk buffer");
        }
        let guard = store.risk_buffers.read().unwrap();
        assert!(
            guard.get("default").is_some(),
            "default buffer never evicted"
        );
        assert_eq!(guard.order.len(), MAX_RISK_BUFFERS);
        assert!(
            guard.get("s_00").is_none(),
            "oldest scenario must be evicted"
        );
        assert!(
            guard.get("s_03").is_none(),
            "first 4 scenarios must be evicted"
        );
        assert!(guard.get("s_04").is_some(), "5th scenario retained");
        assert!(guard.get("s_19").is_some(), "newest scenario retained");
    }

    #[test]
    fn test_offline_query_and_building_detail() {
        let reg = "unit_offline_query";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), store);

        let page = query_city_buildings(
            reg,
            "default",
            &CityBuildingFilter {
                bbox: Some([36.15, 36.19, 36.17, 36.21]),
                min_grade: Some(1),
                max_grade: Some(4),
                min_floors: Some(4),
                limit: 10,
                offset: 0,
            },
        )
        .expect("offline query executes");
        assert_eq!(page.total_city_buildings, 1);
        assert_eq!(page.total_matched, 1);
        assert_eq!(page.items[0].id, "BLD_42");
        assert_eq!(page.items[0].typology, "CR_LFINF_CDL_H4-7");

        let detail = get_building_detail(reg, "default", 42)
            .expect("detail executes")
            .expect("building 42 found");
        assert_eq!(detail.building_id, 42);
        assert_eq!(detail.floors, 6);

        let missing = get_building_detail(reg, "default", 999_999).expect("missing query ok");
        assert!(missing.is_none());

        assert!(list_loaded_regions().iter().any(|s| s.region == reg));
    }

    #[test]
    fn test_assess_aftershock_sequence_cumulative() {
        let reg = "unit_aftershock";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), Arc::clone(&store));

        let cfg = crate::fragility::BatchConfig {
            mag: 6.2,
            fault_trace: vec![
                crate::spatial::GeoCoord::new(36.19, 36.15),
                crate::spatial::GeoCoord::new(36.22, 36.18),
            ],
            fast_mode: true,
            ..Default::default()
        };

        let res = assess_aftershock_sequence(reg, "default", "aftershock_m62", None, &cfg)
            .expect("aftershock assessment succeeds");
        assert_eq!(res.building_count, 1);
        assert!(res.post_collapse_count >= res.prior_collapse_count);
        assert!(res.mean_sa_aftershock_g > 0.0);

        let updated =
            get_risk_buffer(reg, "aftershock_m62").expect("aftershock risk buffer stored");
        assert_eq!(updated.scenario_id, "aftershock_m62");
        assert!(updated.has_ds_probs());
    }

    #[test]
    fn test_risk_buffer_quantization_and_memory_compaction() {
        let reg = "unit_mem_compact";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), Arc::clone(&store));

        // Verify quantization fidelity across DS probabilities and PGA/collapse_prob
        let p = [0.22, 0.28, 0.25, 0.15, 0.10];
        let q = quantize_ds_probs(p);
        let dq = dequantize_ds_probs(q);
        assert!((dq.iter().sum::<f64>() - 1.0).abs() < 1e-9);
        for k in 0..5 {
            assert!(
                (dq[k] - p[k]).abs() <= 0.005,
                "ds[{k}] drift: {} vs {}",
                dq[k],
                p[k]
            );
        }
        assert!((dequantize_pga_u16(quantize_pga_u16(1.2345)) - 1.2345).abs() <= 2e-4);
        assert!((dequantize_prob_u16(quantize_prob_u16(0.7654)) - 0.7654).abs() <= 1e-4);

        // Insert 8 full ds_probs buffers; only the newest MAX_DS_PROBS_BUFFERS retain ds_probs_q
        {
            let mut guard = store.risk_buffers.write().unwrap();
            for idx in 0..8 {
                let b = Arc::new(RiskBuffer::from_f32_vecs(
                    format!("m_{idx:02}"),
                    vec![3],
                    vec![0.42],
                    vec![0.75],
                    Some(vec![q]),
                ));
                guard.insert_bounded(format!("m_{idx:02}"), b);
            }
            assert!(!guard.get("m_00").unwrap().has_ds_probs());
            assert!(!guard.get("m_03").unwrap().has_ds_probs());
            assert!(guard.get("m_04").unwrap().has_ds_probs());
            assert!(guard.get("m_07").unwrap().has_ds_probs());
            // Base compacted buffer is exactly 5 bytes/building vs 9 bytes/building with ds_probs_q
            assert_eq!(guard.get("m_00").unwrap().heap_bytes(), 5);
            assert_eq!(guard.get("m_07").unwrap().heap_bytes(), 9);
        }
    }

    #[test]
    fn test_spatial_kriging_insar_and_landslide_in_city_assessment() {
        let reg = "unit_spatial_city";
        let store = Arc::new(make_synthetic_store(reg));
        stores_registry()
            .write()
            .unwrap()
            .insert(reg.to_string(), Arc::clone(&store));

        let cfg = BatchConfig {
            mag: 7.4,
            fault_trace: vec![
                crate::spatial::GeoCoord::new(36.18, 36.14),
                crate::spatial::GeoCoord::new(36.24, 36.20),
            ],
            fast_mode: true,
            ..Default::default()
        };
        let (base_sum, _) =
            assess_city_scenario(reg, "sp_base", Path::new("synthetic"), &cfg).unwrap();

        let spatial = CitySpatialInputs {
            station_obs: vec![(36.1605, 36.2025, 0.35)],
            kriging_corr_len_km: 30.0,
            per_building_topo_st: Some(vec![1.25]),
            per_building_slope_deg: Some(vec![34.0]),
            per_building_insar_dpm: Some(vec![0.88]),
            insar_weight: 0.65,
        };
        let (sp_sum, _) = assess_city_scenario_with_spatial(
            reg,
            "sp_boost",
            Path::new("synthetic"),
            &cfg,
            Some(&spatial),
        )
        .unwrap();

        assert!(sp_sum.max_pga_g > base_sum.max_pga_g);
        assert!(sp_sum.collapse_expected_count > base_sum.collapse_expected_count);
        assert!(sp_sum.max_newmark_dn_cm > 0.0);
        assert_eq!(sp_sum.landslide_exposed_buildings, 1);
    }
}
