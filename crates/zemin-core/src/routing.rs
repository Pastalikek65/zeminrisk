//! High-performance CSR road network routing, spatial debris blockage, and Monte Carlo resilience.

use arrow::array::{
    Array, ArrayRef, BooleanArray, Float32Array, Float64Array, RecordBatch, UInt32Array,
    UInt64Array,
};
use arrow::datatypes::{DataType, Field, Schema};
use parquet::arrow::arrow_reader::ParquetRecordBatchReaderBuilder;
use parquet::arrow::ArrowWriter;
use parquet::arrow::ProjectionMask;
use parquet::basic::Compression;
use parquet::file::properties::WriterProperties;
use parquet::file::reader::{FileReader, SerializedFileReader};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap};
use std::fs::File;
use std::path::Path;
use std::sync::Arc;
use std::time::Instant;

const EARTH_LAT_M_PER_DEG: f64 = 111_132.954;
const EARTH_LON_EQ_M_PER_DEG: f64 = 111_319.491;

/// Static undirected/directed road edge metadata parsed from OSM GeoParquet.
#[derive(Debug, Clone)]
pub struct RoadEdge {
    pub edge_id: u32,
    pub u: u32,
    pub v: u32,
    pub length_m: f32,
    pub speed_kmh: f32,
    pub road_width_m: f32,
    pub is_bridge: bool,
    pub oneway: bool,
}

/// Directed adjacency arc inside CSR storage.
#[derive(Debug, Clone, Copy)]
pub struct CsrArc {
    pub to: u32,
    pub edge_idx: u32,
    pub is_contraflow: bool,
}

/// Compressed Sparse Row (CSR) road graph supporting one-way contraflow fallback.
#[derive(Debug, Clone)]
pub struct RoadGraphCsr {
    pub node_ids: Vec<u32>,
    pub node_lons: Vec<f64>,
    pub node_lats: Vec<f64>,
    pub edges: Vec<RoadEdge>,
    pub offsets: Vec<usize>,
    pub arcs: Vec<CsrArc>,
    node_grid: HashMap<(i32, i32), Vec<u32>>,
    cos_ref_lat: f64,
}

impl RoadGraphCsr {
    pub fn from_raw(
        node_ids: Vec<u32>,
        node_lons: Vec<f64>,
        node_lats: Vec<f64>,
        edges: Vec<RoadEdge>,
    ) -> Self {
        let n = node_ids.len();
        let mut adj_counts = vec![0_usize; n];
        for e in &edges {
            if (e.u as usize) < n && (e.v as usize) < n {
                adj_counts[e.u as usize] += 1;
                // Undirected edges get a normal reverse arc; one-way gets a penalized contraflow arc.
                adj_counts[e.v as usize] += 1;
            }
        }

        let mut offsets = vec![0_usize; n + 1];
        for i in 0..n {
            offsets[i + 1] = offsets[i] + adj_counts[i];
        }
        let mut cursor = offsets[..n].to_vec();
        let mut arcs = vec![
            CsrArc {
                to: 0,
                edge_idx: 0,
                is_contraflow: false,
            };
            offsets[n]
        ];

        for (e_idx, e) in edges.iter().enumerate() {
            let ui = e.u as usize;
            let vi = e.v as usize;
            if ui >= n || vi >= n {
                continue;
            }
            let pos_u = cursor[ui];
            arcs[pos_u] = CsrArc {
                to: e.v,
                edge_idx: e_idx as u32,
                is_contraflow: false,
            };
            cursor[ui] += 1;

            let pos_v = cursor[vi];
            arcs[pos_v] = CsrArc {
                to: e.u,
                edge_idx: e_idx as u32,
                is_contraflow: e.oneway,
            };
            cursor[vi] += 1;
        }

        let mean_lat = if node_lats.is_empty() {
            39.0
        } else {
            node_lats.iter().sum::<f64>() / (node_lats.len() as f64)
        };
        let cos_ref_lat = mean_lat.to_radians().cos().max(0.2);

        let mut node_grid: HashMap<(i32, i32), Vec<u32>> = HashMap::with_capacity((n / 4).max(64));
        for (i, (&lon, &lat)) in node_lons.iter().zip(node_lats.iter()).enumerate() {
            let key = grid_key(lon, lat, 0.005);
            node_grid.entry(key).or_default().push(i as u32);
        }

        Self {
            node_ids,
            node_lons,
            node_lats,
            edges,
            offsets,
            arcs,
            node_grid,
            cos_ref_lat,
        }
    }

    /// Snap `(lon, lat)` to nearest dense graph node index using spatial hash with expanding shell.
    pub fn snap_nearest_node(&self, lon: f64, lat: f64) -> Option<u32> {
        if self.node_lons.is_empty() {
            return None;
        }
        let (gx, gy) = grid_key(lon, lat, 0.005);
        let scale_lon = EARTH_LON_EQ_M_PER_DEG * self.cos_ref_lat;

        let mut best_idx: Option<u32> = None;
        let mut best_d2 = f64::INFINITY;

        for radius in [0_i32, 1, 3, 8] {
            for dx in -radius..=radius {
                for dy in -radius..=radius {
                    if radius > 0 && dx.abs() < radius && dy.abs() < radius {
                        continue;
                    }
                    if let Some(bucket) = self.node_grid.get(&(gx + dx, gy + dy)) {
                        for &ni in bucket {
                            let idx = ni as usize;
                            let ddx = (self.node_lons[idx] - lon) * scale_lon;
                            let ddy = (self.node_lats[idx] - lat) * EARTH_LAT_M_PER_DEG;
                            let d2 = ddx * ddx + ddy * ddy;
                            if d2 < best_d2 {
                                best_d2 = d2;
                                best_idx = Some(ni);
                            }
                        }
                    }
                }
            }
            if best_idx.is_some() {
                return best_idx;
            }
        }

        for (i, (&nx, &ny)) in self.node_lons.iter().zip(self.node_lats.iter()).enumerate() {
            let ddx = (nx - lon) * scale_lon;
            let ddy = (ny - lat) * EARTH_LAT_M_PER_DEG;
            let d2 = ddx * ddx + ddy * ddy;
            if d2 < best_d2 {
                best_d2 = d2;
                best_idx = Some(i as u32);
            }
        }
        best_idx
    }
}

#[inline]
fn grid_key(lon: f64, lat: f64, cell_deg: f64) -> (i32, i32) {
    (
        (lon / cell_deg).floor() as i32,
        (lat / cell_deg).floor() as i32,
    )
}

/// Building debris hazard point extracted from Modül A output.
#[derive(Debug, Clone, Copy)]
pub struct DebrisPoint {
    pub lon: f64,
    pub lat: f64,
    pub collapse_prob: f64,
    pub runout_m: f64,
}

/// Computed per-edge blockage probabilities and expected travel times.
#[derive(Debug, Clone)]
pub struct EdgeFailureStatus {
    pub p_debris_block: Vec<f32>,
    pub p_bridge_fail: Vec<f32>,
    pub p_liq_fail: Vec<f32>,
    pub p_fail: Vec<f32>,
    pub expected_travel_sec: Vec<f32>,
}

/// Aggregate network metrics returned across the Python/Rust boundary.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RoadNetworkEvalSummary {
    pub node_count: usize,
    pub edge_count: usize,
    pub debris_building_count: usize,
    pub blocked_edge_count: usize,
    pub blocked_length_km: f64,
    pub total_length_km: f64,
    pub reachable_target_count: usize,
    pub isolated_target_count: usize,
    pub contraflow_target_count: usize,
    pub mean_eta_sec: f64,
    pub mc_runs: usize,
    pub load_ms: f64,
    pub blockage_ms: f64,
    pub dijkstra_ms: f64,
    pub mc_ms: f64,
    pub write_ms: f64,
    pub total_ms: f64,
    pub target_eta_sec: Vec<f64>,
    pub target_reachable: Vec<bool>,
    pub target_used_contraflow: Vec<bool>,
    pub target_nearest_origin_idx: Vec<i32>,
    pub target_reachability_prob: Vec<f64>,
    pub target_eta_p50_sec: Vec<f64>,
    pub target_eta_p95_sec: Vec<f64>,
}

/// Spatial-hashed R-tree-like debris-to-road blockage and bridge/liquefaction combination.
pub fn compute_edge_blockages(
    graph: &RoadGraphCsr,
    debris: &[DebrisPoint],
    bridge_failures: &[(f64, f64, f64)],
    liq_probs: Option<&[f32]>,
    debris_clearance: f64,
) -> EdgeFailureStatus {
    let n_edges = graph.edges.len();
    let clearance = debris_clearance.clamp(0.0, 1.0);
    let cell_deg = 0.002_f64;
    let m_per_lon = EARTH_LON_EQ_M_PER_DEG * graph.cos_ref_lat;

    let mut bld_grid: HashMap<(i32, i32), Vec<usize>> =
        HashMap::with_capacity((debris.len() / 4).max(64));
    for (idx, b) in debris.iter().enumerate() {
        if b.collapse_prob > 0.01 && b.runout_m * (1.0 - clearance) > 0.25 {
            bld_grid
                .entry(grid_key(b.lon, b.lat, cell_deg))
                .or_default()
                .push(idx);
        }
    }

    // Match bridge failure probabilities from Modül E onto nearest bridge (or fallback) edges within 250 m.
    let mut p_bridge_fail = vec![0.0_f32; n_edges];
    if !bridge_failures.is_empty() && !graph.edges.is_empty() {
        let mut edge_mid_grid: HashMap<(i32, i32), Vec<usize>> =
            HashMap::with_capacity((n_edges / 4).max(64));
        for (ei, e) in graph.edges.iter().enumerate() {
            let mx = 0.5 * (graph.node_lons[e.u as usize] + graph.node_lons[e.v as usize]);
            let my = 0.5 * (graph.node_lats[e.u as usize] + graph.node_lats[e.v as usize]);
            edge_mid_grid
                .entry(grid_key(mx, my, 0.004))
                .or_default()
                .push(ei);
        }

        for &(blon, blat, bp) in bridge_failures {
            if bp <= 0.001 {
                continue;
            }
            let (gx, gy) = grid_key(blon, blat, 0.004);
            let mut best_bridge_ei: Option<usize> = None;
            let mut best_bridge_d2 = 250.0_f64 * 250.0;
            let mut best_any_ei: Option<usize> = None;
            let mut best_any_d2 = 250.0_f64 * 250.0;

            for dx in -1..=1 {
                for dy in -1..=1 {
                    if let Some(cand) = edge_mid_grid.get(&(gx + dx, gy + dy)) {
                        for &ei in cand {
                            let e = &graph.edges[ei];
                            let d2 = point_to_segment_dist2_m(
                                blon,
                                blat,
                                graph.node_lons[e.u as usize],
                                graph.node_lats[e.u as usize],
                                graph.node_lons[e.v as usize],
                                graph.node_lats[e.v as usize],
                                m_per_lon,
                            );
                            if e.is_bridge && d2 < best_bridge_d2 {
                                best_bridge_d2 = d2;
                                best_bridge_ei = Some(ei);
                            }
                            if d2 < best_any_d2 {
                                best_any_d2 = d2;
                                best_any_ei = Some(ei);
                            }
                        }
                    }
                }
            }
            if let Some(ei) = best_bridge_ei.or(best_any_ei) {
                let prev = p_bridge_fail[ei] as f64;
                p_bridge_fail[ei] = (1.0 - (1.0 - prev) * (1.0 - bp.clamp(0.0, 0.999))) as f32;
            }
        }
    }

    let p_liq_vec: Vec<f32> = match liq_probs {
        Some(lp) if lp.len() == n_edges => lp.to_vec(),
        _ => vec![0.0_f32; n_edges],
    };

    let pad_deg = 0.0012_f64;
    let per_edge: Vec<(f32, f32, f32)> = (0..n_edges)
        .into_par_iter()
        .map(|ei| {
            let e = &graph.edges[ei];
            let ux = graph.node_lons[e.u as usize];
            let uy = graph.node_lats[e.u as usize];
            let vx = graph.node_lons[e.v as usize];
            let vy = graph.node_lats[e.v as usize];

            let min_x = ux.min(vx) - pad_deg;
            let max_x = ux.max(vx) + pad_deg;
            let min_y = uy.min(vy) - pad_deg;
            let max_y = uy.max(vy) + pad_deg;
            let (cxmin, cymin) = grid_key(min_x, min_y, cell_deg);
            let (cxmax, cymax) = grid_key(max_x, max_y, cell_deg);

            let half_road_m = (e.road_width_m as f64 * 0.5).max(1.0);
            let mut surv = 1.0_f64;

            if !bld_grid.is_empty() {
                for gx in cxmin..=cxmax {
                    for gy in cymin..=cymax {
                        if let Some(bucket) = bld_grid.get(&(gx, gy)) {
                            for &bi in bucket {
                                let b = &debris[bi];
                                let eff_runout = b.runout_m * (1.0 - clearance);
                                let reach_m = eff_runout + half_road_m;
                                let d2 = point_to_segment_dist2_m(
                                    b.lon, b.lat, ux, uy, vx, vy, m_per_lon,
                                );
                                if d2 <= reach_m * reach_m {
                                    let ratio = (eff_runout / half_road_m).clamp(0.0, 1.0);
                                    let p_blk = (b.collapse_prob * ratio).clamp(0.0, 1.0);
                                    surv *= 1.0 - p_blk;
                                }
                            }
                        }
                    }
                }
            }

            let p_debris = (1.0 - surv).clamp(0.0, 0.9995);
            let p_b = p_bridge_fail[ei] as f64;
            let p_l = p_liq_vec[ei] as f64;
            let p_fail = (1.0 - (1.0 - p_debris) * (1.0 - p_b) * (1.0 - p_l)).clamp(0.0, 0.9999);

            let speed_ms = (e.speed_kmh as f64 / 3.6).max(1.0);
            let base_sec = (e.length_m as f64).max(1.0) / speed_ms;
            let exp_sec = if p_fail >= 0.90 {
                f32::INFINITY
            } else {
                (base_sec / (1.0 - 0.85 * p_fail.min(0.95))) as f32
            };

            (p_debris as f32, p_fail as f32, exp_sec)
        })
        .collect();

    let mut p_debris_block = Vec::with_capacity(n_edges);
    let mut p_fail = Vec::with_capacity(n_edges);
    let mut expected_travel_sec = Vec::with_capacity(n_edges);
    for (pd, pf, et) in per_edge {
        p_debris_block.push(pd);
        p_fail.push(pf);
        expected_travel_sec.push(et);
    }

    EdgeFailureStatus {
        p_debris_block,
        p_bridge_fail,
        p_liq_fail: p_liq_vec,
        p_fail,
        expected_travel_sec,
    }
}

#[inline]
fn point_to_segment_dist2_m(
    px: f64,
    py: f64,
    ax: f64,
    ay: f64,
    bx: f64,
    by: f64,
    m_per_lon: f64,
) -> f64 {
    let apx = (px - ax) * m_per_lon;
    let apy = (py - ay) * EARTH_LAT_M_PER_DEG;
    let abx = (bx - ax) * m_per_lon;
    let aby = (by - ay) * EARTH_LAT_M_PER_DEG;
    let ab2 = abx * abx + aby * aby;
    if ab2 <= 1e-9 {
        return apx * apx + apy * apy;
    }
    let t = ((apx * abx + apy * aby) / ab2).clamp(0.0, 1.0);
    let rx = apx - t * abx;
    let ry = apy - t * aby;
    rx * rx + ry * ry
}

#[derive(Copy, Clone, PartialEq)]
struct HeapItem {
    cost: f32,
    node: u32,
}

impl Eq for HeapItem {}

impl Ord for HeapItem {
    fn cmp(&self, other: &Self) -> Ordering {
        other.cost.total_cmp(&self.cost)
    }
}

impl PartialOrd for HeapItem {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// Output of deterministic multi-source shortest-path computation.
#[derive(Debug, Clone)]
pub struct MultiSourceResult {
    pub dist_sec: Vec<f32>,
    pub nearest_origin_idx: Vec<i32>,
    pub used_contraflow: Vec<bool>,
    pub parent_edge: Vec<i32>,
}

/// Multi-source BinaryHeap Dijkstra over CSR graph with contraflow speed factor `0.6x`.
pub fn run_multi_source_dijkstra(
    graph: &RoadGraphCsr,
    origins: &[u32],
    edge_weights_sec: &[f32],
) -> MultiSourceResult {
    let n = graph.node_ids.len();
    let mut dist_sec = vec![f32::INFINITY; n];
    let mut nearest_origin_idx = vec![-1_i32; n];
    let mut used_contraflow = vec![false; n];
    let mut parent_edge = vec![-1_i32; n];
    let mut heap = BinaryHeap::with_capacity((n / 8).max(64));

    for (orig_i, &node_idx) in origins.iter().enumerate() {
        let ni = node_idx as usize;
        if ni < n && dist_sec[ni] > 0.0 {
            dist_sec[ni] = 0.0;
            nearest_origin_idx[ni] = orig_i as i32;
            heap.push(HeapItem {
                cost: 0.0,
                node: node_idx,
            });
        }
    }

    let cf_mult = 1.0_f32 / 0.60_f32;
    while let Some(HeapItem { cost, node }) = heap.pop() {
        let u = node as usize;
        if cost > dist_sec[u] {
            continue;
        }
        let orig = nearest_origin_idx[u];
        let u_cf = used_contraflow[u];
        let start = graph.offsets[u];
        let end = graph.offsets[u + 1];
        for arc in &graph.arcs[start..end] {
            let w_base = edge_weights_sec[arc.edge_idx as usize];
            if !w_base.is_finite() {
                continue;
            }
            let w = if arc.is_contraflow {
                w_base * cf_mult
            } else {
                w_base
            };
            let nc = cost + w;
            let v = arc.to as usize;
            if nc < dist_sec[v] {
                dist_sec[v] = nc;
                nearest_origin_idx[v] = orig;
                used_contraflow[v] = u_cf || arc.is_contraflow;
                parent_edge[v] = arc.edge_idx as i32;
                heap.push(HeapItem {
                    cost: nc,
                    node: arc.to,
                });
            }
        }
    }

    MultiSourceResult {
        dist_sec,
        nearest_origin_idx,
        used_contraflow,
        parent_edge,
    }
}

#[inline]
fn edge_sample_u01(run_idx: usize, edge_idx: u32) -> f32 {
    let mut x = (run_idx as u64)
        .wrapping_add(1)
        .wrapping_mul(0x9E37_79B9_7F4A_7C15)
        ^ (edge_idx as u64).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x ^= x >> 30;
    x = x.wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x ^= x >> 27;
    x = x.wrapping_mul(0x94D0_49BB_1331_11EB);
    x ^= x >> 31;
    ((x >> 40) as f32) / 16_777_216.0
}

/// Output of Monte Carlo reliability simulation per target node.
#[derive(Debug, Clone)]
pub struct MonteCarloTargetStats {
    pub reachability_prob: Vec<f64>,
    pub eta_p50_sec: Vec<f64>,
    pub eta_p95_sec: Vec<f64>,
}

/// Parallel Rayon Monte Carlo road-reliability simulations over failure probabilities.
pub fn run_monte_carlo_accessibility(
    graph: &RoadGraphCsr,
    origins: &[u32],
    targets: &[u32],
    p_fail: &[f32],
    mc_runs: usize,
) -> MonteCarloTargetStats {
    let m = targets.len();
    if mc_runs == 0 || m == 0 {
        return MonteCarloTargetStats {
            reachability_prob: vec![0.0; m],
            eta_p50_sec: vec![f64::INFINITY; m],
            eta_p95_sec: vec![f64::INFINITY; m],
        };
    }

    let n = graph.node_ids.len();
    let base_edge_sec: Vec<f32> = graph
        .edges
        .iter()
        .map(|e| (e.length_m.max(1.0)) / (e.speed_kmh / 3.6).max(1.0))
        .collect();
    let cf_mult = 1.0_f32 / 0.60_f32;

    let per_run: Vec<Vec<f32>> = (0..mc_runs)
        .into_par_iter()
        .map(|run_i| {
            let mut dist = vec![f32::INFINITY; n];
            let mut heap = BinaryHeap::with_capacity((n / 8).max(64));
            for &o in origins {
                let oi = o as usize;
                if oi < n && dist[oi] > 0.0 {
                    dist[oi] = 0.0;
                    heap.push(HeapItem { cost: 0.0, node: o });
                }
            }
            while let Some(HeapItem { cost, node }) = heap.pop() {
                let u = node as usize;
                if cost > dist[u] {
                    continue;
                }
                let s = graph.offsets[u];
                let e = graph.offsets[u + 1];
                for arc in &graph.arcs[s..e] {
                    let pf = p_fail[arc.edge_idx as usize];
                    if pf >= 1.0 || (pf > 0.0 && edge_sample_u01(run_i, arc.edge_idx) < pf) {
                        continue;
                    }
                    let w_raw = base_edge_sec[arc.edge_idx as usize];
                    let w = if arc.is_contraflow {
                        w_raw * cf_mult
                    } else {
                        w_raw
                    };
                    let nc = cost + w;
                    let v = arc.to as usize;
                    if nc < dist[v] {
                        dist[v] = nc;
                        heap.push(HeapItem {
                            cost: nc,
                            node: arc.to,
                        });
                    }
                }
            }
            targets
                .iter()
                .map(|&ti| dist.get(ti as usize).copied().unwrap_or(f32::INFINITY))
                .collect()
        })
        .collect();

    let mut reachability_prob = Vec::with_capacity(m);
    let mut eta_p50_sec = Vec::with_capacity(m);
    let mut eta_p95_sec = Vec::with_capacity(m);
    let mut scratch = Vec::with_capacity(mc_runs);

    for t_idx in 0..m {
        scratch.clear();
        for run_vec in &per_run {
            let val = run_vec[t_idx];
            if val.is_finite() {
                scratch.push(val as f64);
            }
        }
        let k = scratch.len();
        reachability_prob.push((k as f64) / (mc_runs as f64));
        if k == 0 {
            eta_p50_sec.push(f64::INFINITY);
            eta_p95_sec.push(f64::INFINITY);
        } else {
            scratch.sort_by(f64::total_cmp);
            let p50_i = (k - 1) / 2;
            let p95_i = ((k as f64 - 1.0) * 0.95).round() as usize;
            eta_p50_sec.push(scratch[p50_i]);
            eta_p95_sec.push(scratch[p95_i.min(k - 1)]);
        }
    }

    MonteCarloTargetStats {
        reachability_prob,
        eta_p50_sec,
        eta_p95_sec,
    }
}

fn read_all_batches(path: &Path, col_names: &[&str]) -> Result<Vec<RecordBatch>, String> {
    let f_meta = File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let meta_reader = SerializedFileReader::new(f_meta)
        .map_err(|e| format!("parquet meta {}: {e}", path.display()))?;
    let parquet_schema = meta_reader.metadata().file_metadata().schema_descr_ptr();
    let mut leaf_indices = Vec::with_capacity(col_names.len());
    for (idx, col) in parquet_schema.columns().iter().enumerate() {
        if col_names.contains(&col.name()) {
            leaf_indices.push(idx);
        }
    }
    let mask = ProjectionMask::leaves(&parquet_schema, leaf_indices);
    let f = File::open(path).map_err(|e| format!("reopen {}: {e}", path.display()))?;
    let rdr = ParquetRecordBatchReaderBuilder::try_new(f)
        .map_err(|e| format!("builder {}: {e}", path.display()))?
        .with_projection(mask)
        .with_batch_size(131_072)
        .build()
        .map_err(|e| format!("build {}: {e}", path.display()))?;
    rdr.collect::<Result<Vec<RecordBatch>, _>>()
        .map_err(|e| format!("read {}: {e}", path.display()))
}

fn col_as_u32(col: &ArrayRef, name: &str) -> Result<Vec<u32>, String> {
    if let Some(a) = col.as_any().downcast_ref::<UInt32Array>() {
        Ok((0..a.len()).map(|i| a.value(i)).collect())
    } else if let Some(a) = col.as_any().downcast_ref::<UInt64Array>() {
        Ok((0..a.len()).map(|i| a.value(i) as u32).collect())
    } else {
        Err(format!("column {name} must be uint32 or uint64"))
    }
}

fn col_as_f64(col: &ArrayRef, name: &str) -> Result<Vec<f64>, String> {
    if let Some(a) = col.as_any().downcast_ref::<Float64Array>() {
        Ok((0..a.len()).map(|i| a.value(i)).collect())
    } else if let Some(a) = col.as_any().downcast_ref::<Float32Array>() {
        Ok((0..a.len()).map(|i| a.value(i) as f64).collect())
    } else {
        Err(format!("column {name} must be float32 or float64"))
    }
}

fn col_as_f32(col: &ArrayRef, name: &str) -> Result<Vec<f32>, String> {
    if let Some(a) = col.as_any().downcast_ref::<Float32Array>() {
        Ok((0..a.len()).map(|i| a.value(i)).collect())
    } else if let Some(a) = col.as_any().downcast_ref::<Float64Array>() {
        Ok((0..a.len()).map(|i| a.value(i) as f32).collect())
    } else {
        Err(format!("column {name} must be float32 or float64"))
    }
}

fn col_as_bool(col: &ArrayRef, name: &str) -> Result<Vec<bool>, String> {
    let a = col
        .as_any()
        .downcast_ref::<BooleanArray>()
        .ok_or_else(|| format!("column {name} must be bool"))?;
    Ok((0..a.len()).map(|i| !a.is_null(i) && a.value(i)).collect())
}

/// Load CSR graph from `*_road_nodes.parquet` and `*_road_edges.parquet`.
pub fn load_road_graph_from_parquet(
    nodes_parquet: &Path,
    edges_parquet: &Path,
) -> Result<RoadGraphCsr, String> {
    let node_batches = read_all_batches(nodes_parquet, &["node_id", "lon", "lat"])?;
    let total_nodes: usize = node_batches.iter().map(|b| b.num_rows()).sum();
    let mut node_ids = Vec::with_capacity(total_nodes);
    let mut node_lons = Vec::with_capacity(total_nodes);
    let mut node_lats = Vec::with_capacity(total_nodes);
    let mut id_to_dense: HashMap<u32, u32> = HashMap::with_capacity(total_nodes);

    for rb in node_batches {
        let s = rb.schema();
        let ids = col_as_u32(
            rb.column(s.index_of("node_id").map_err(|e| e.to_string())?),
            "node_id",
        )?;
        let lons = col_as_f64(
            rb.column(s.index_of("lon").map_err(|e| e.to_string())?),
            "lon",
        )?;
        let lats = col_as_f64(
            rb.column(s.index_of("lat").map_err(|e| e.to_string())?),
            "lat",
        )?;
        for ((nid, lon), lat) in ids.into_iter().zip(lons).zip(lats) {
            let dense = node_ids.len() as u32;
            id_to_dense.insert(nid, dense);
            node_ids.push(nid);
            node_lons.push(lon);
            node_lats.push(lat);
        }
    }

    let edge_batches = read_all_batches(
        edges_parquet,
        &[
            "edge_id",
            "u",
            "v",
            "length_m",
            "speed_kmh",
            "road_width_m",
            "is_bridge",
            "oneway",
        ],
    )?;
    let total_edges: usize = edge_batches.iter().map(|b| b.num_rows()).sum();
    let mut edges = Vec::with_capacity(total_edges);

    for rb in edge_batches {
        let s = rb.schema();
        let eids = col_as_u32(
            rb.column(s.index_of("edge_id").map_err(|e| e.to_string())?),
            "edge_id",
        )?;
        let us = col_as_u32(rb.column(s.index_of("u").map_err(|e| e.to_string())?), "u")?;
        let vs = col_as_u32(rb.column(s.index_of("v").map_err(|e| e.to_string())?), "v")?;
        let lens = col_as_f32(
            rb.column(s.index_of("length_m").map_err(|e| e.to_string())?),
            "length_m",
        )?;
        let spds = col_as_f32(
            rb.column(s.index_of("speed_kmh").map_err(|e| e.to_string())?),
            "speed_kmh",
        )?;
        let wids = col_as_f32(
            rb.column(s.index_of("road_width_m").map_err(|e| e.to_string())?),
            "road_width_m",
        )?;
        let brgs = col_as_bool(
            rb.column(s.index_of("is_bridge").map_err(|e| e.to_string())?),
            "is_bridge",
        )?;
        let ones = col_as_bool(
            rb.column(s.index_of("oneway").map_err(|e| e.to_string())?),
            "oneway",
        )?;

        for i in 0..rb.num_rows() {
            if let (Some(&u_dense), Some(&v_dense)) =
                (id_to_dense.get(&us[i]), id_to_dense.get(&vs[i]))
            {
                edges.push(RoadEdge {
                    edge_id: eids[i],
                    u: u_dense,
                    v: v_dense,
                    length_m: lens[i],
                    speed_kmh: spds[i],
                    road_width_m: wids[i],
                    is_bridge: brgs[i],
                    oneway: ones[i],
                });
            }
        }
    }

    Ok(RoadGraphCsr::from_raw(
        node_ids, node_lons, node_lats, edges,
    ))
}

fn load_debris_points(
    impact_parquet: Option<&Path>,
    buildings_parquet: Option<&Path>,
) -> Result<Vec<DebrisPoint>, String> {
    let Some(imp_path) = impact_parquet else {
        return Ok(Vec::new());
    };
    let f_meta = File::open(imp_path).map_err(|e| format!("open {}: {e}", imp_path.display()))?;
    let mr = SerializedFileReader::new(f_meta).map_err(|e| e.to_string())?;
    let arrow_names: Vec<String> = mr
        .metadata()
        .file_metadata()
        .schema_descr()
        .columns()
        .iter()
        .map(|c| c.name().to_string())
        .collect();
    let has_coords_inline = arrow_names.iter().any(|c| c == "centroid_lon")
        && arrow_names.iter().any(|c| c == "centroid_lat");

    let mut coord_map: HashMap<u32, (f64, f64)> = HashMap::new();
    if !has_coords_inline {
        if let Some(b_path) = buildings_parquet {
            let b_batches =
                read_all_batches(b_path, &["building_id", "centroid_lon", "centroid_lat"])?;
            for rb in b_batches {
                let s = rb.schema();
                let bids = col_as_u32(
                    rb.column(s.index_of("building_id").map_err(|e| e.to_string())?),
                    "building_id",
                )?;
                let lons = col_as_f64(
                    rb.column(s.index_of("centroid_lon").map_err(|e| e.to_string())?),
                    "centroid_lon",
                )?;
                let lats = col_as_f64(
                    rb.column(s.index_of("centroid_lat").map_err(|e| e.to_string())?),
                    "centroid_lat",
                )?;
                for ((bid, lon), lat) in bids.into_iter().zip(lons).zip(lats) {
                    coord_map.insert(bid, (lon, lat));
                }
            }
        }
    }

    let req_cols: Vec<&str> = if has_coords_inline {
        vec![
            "building_id",
            "centroid_lon",
            "centroid_lat",
            "collapse_prob",
            "debris_runout_m",
        ]
    } else {
        vec!["building_id", "collapse_prob", "debris_runout_m"]
    };
    let imp_batches = read_all_batches(imp_path, &req_cols)?;
    let mut out = Vec::new();
    for rb in imp_batches {
        let s = rb.schema();
        let bids = col_as_u32(
            rb.column(s.index_of("building_id").map_err(|e| e.to_string())?),
            "building_id",
        )?;
        let probs = col_as_f64(
            rb.column(s.index_of("collapse_prob").map_err(|e| e.to_string())?),
            "collapse_prob",
        )?;
        let runs = col_as_f64(
            rb.column(s.index_of("debris_runout_m").map_err(|e| e.to_string())?),
            "debris_runout_m",
        )?;
        if has_coords_inline {
            let lons = col_as_f64(
                rb.column(s.index_of("centroid_lon").map_err(|e| e.to_string())?),
                "centroid_lon",
            )?;
            let lats = col_as_f64(
                rb.column(s.index_of("centroid_lat").map_err(|e| e.to_string())?),
                "centroid_lat",
            )?;
            for i in 0..rb.num_rows() {
                if probs[i] > 0.01 && runs[i] > 0.5 {
                    out.push(DebrisPoint {
                        lon: lons[i],
                        lat: lats[i],
                        collapse_prob: probs[i],
                        runout_m: runs[i],
                    });
                }
            }
        } else {
            for i in 0..rb.num_rows() {
                if probs[i] > 0.01 && runs[i] > 0.5 {
                    if let Some(&(lon, lat)) = coord_map.get(&bids[i]) {
                        out.push(DebrisPoint {
                            lon,
                            lat,
                            collapse_prob: probs[i],
                            runout_m: runs[i],
                        });
                    }
                }
            }
        }
    }
    Ok(out)
}

fn write_road_edge_status_parquet(
    path: &Path,
    graph: &RoadGraphCsr,
    status: &EdgeFailureStatus,
    criticality: &[f32],
    is_cf_only: &[bool],
) -> Result<(), String> {
    let schema = Arc::new(Schema::new(vec![
        Field::new("edge_id", DataType::UInt32, false),
        Field::new("u", DataType::UInt32, false),
        Field::new("v", DataType::UInt32, false),
        Field::new("length_m", DataType::Float32, false),
        Field::new("speed_kmh", DataType::Float32, false),
        Field::new("road_width_m", DataType::Float32, false),
        Field::new("is_bridge", DataType::Boolean, false),
        Field::new("oneway", DataType::Boolean, false),
        Field::new("p_debris_block", DataType::Float32, false),
        Field::new("p_bridge_fail", DataType::Float32, false),
        Field::new("p_liq_fail", DataType::Float32, false),
        Field::new("p_fail", DataType::Float32, false),
        Field::new("expected_travel_sec", DataType::Float32, false),
        Field::new("is_contraflow_only", DataType::Boolean, false),
        Field::new("criticality_index", DataType::Float32, false),
    ]));

    let eids: Vec<u32> = graph.edges.iter().map(|e| e.edge_id).collect();
    let us: Vec<u32> = graph
        .edges
        .iter()
        .map(|e| graph.node_ids[e.u as usize])
        .collect();
    let vs: Vec<u32> = graph
        .edges
        .iter()
        .map(|e| graph.node_ids[e.v as usize])
        .collect();
    let lens: Vec<f32> = graph.edges.iter().map(|e| e.length_m).collect();
    let spds: Vec<f32> = graph.edges.iter().map(|e| e.speed_kmh).collect();
    let wids: Vec<f32> = graph.edges.iter().map(|e| e.road_width_m).collect();
    let brgs: Vec<bool> = graph.edges.iter().map(|e| e.is_bridge).collect();
    let ones: Vec<bool> = graph.edges.iter().map(|e| e.oneway).collect();

    let rb = RecordBatch::try_new(
        schema.clone(),
        vec![
            Arc::new(UInt32Array::from(eids)),
            Arc::new(UInt32Array::from(us)),
            Arc::new(UInt32Array::from(vs)),
            Arc::new(Float32Array::from(lens)),
            Arc::new(Float32Array::from(spds)),
            Arc::new(Float32Array::from(wids)),
            Arc::new(BooleanArray::from(brgs)),
            Arc::new(BooleanArray::from(ones)),
            Arc::new(Float32Array::from(status.p_debris_block.clone())),
            Arc::new(Float32Array::from(status.p_bridge_fail.clone())),
            Arc::new(Float32Array::from(status.p_liq_fail.clone())),
            Arc::new(Float32Array::from(status.p_fail.clone())),
            Arc::new(Float32Array::from(status.expected_travel_sec.clone())),
            Arc::new(BooleanArray::from(is_cf_only.to_vec())),
            Arc::new(Float32Array::from(criticality.to_vec())),
        ],
    )
    .map_err(|e| format!("road status record batch: {e}"))?;

    let f = File::create(path).map_err(|e| format!("create {}: {e}", path.display()))?;
    let props = WriterProperties::builder()
        .set_compression(Compression::ZSTD(Default::default()))
        .build();
    let mut writer = ArrowWriter::try_new(f, schema, Some(props))
        .map_err(|e| format!("road status writer: {e}"))?;
    writer
        .write(&rb)
        .map_err(|e| format!("road status write: {e}"))?;
    writer
        .close()
        .map_err(|e| format!("road status close: {e}"))?;
    Ok(())
}

/// End-to-end Rust Parquet road network blockage, shortest-path OD, & Monte Carlo assessment.
#[allow(clippy::too_many_arguments)]
pub fn evaluate_road_network_parquet(
    road_nodes_parquet: &Path,
    road_edges_parquet: &Path,
    building_impact_parquet: Option<&Path>,
    buildings_parquet: Option<&Path>,
    output_edge_parquet: Option<&Path>,
    origin_coords: &[(f64, f64)],
    target_coords: &[(f64, f64)],
    bridge_failures: &[(f64, f64, f64)],
    debris_clearance: f64,
    mc_runs: usize,
) -> Result<RoadNetworkEvalSummary, String> {
    let t_all = Instant::now();

    let t_load = Instant::now();
    let graph = load_road_graph_from_parquet(road_nodes_parquet, road_edges_parquet)?;
    let debris = load_debris_points(building_impact_parquet, buildings_parquet)?;
    let load_ms = t_load.elapsed().as_secs_f64() * 1000.0;

    let t_blk = Instant::now();
    let status = compute_edge_blockages(&graph, &debris, bridge_failures, None, debris_clearance);
    let blockage_ms = t_blk.elapsed().as_secs_f64() * 1000.0;

    let origin_nodes: Vec<u32> = origin_coords
        .iter()
        .filter_map(|&(lon, lat)| graph.snap_nearest_node(lon, lat))
        .collect();
    let target_nodes: Vec<Option<u32>> = target_coords
        .iter()
        .map(|&(lon, lat)| graph.snap_nearest_node(lon, lat))
        .collect();
    let target_dense: Vec<u32> = target_nodes
        .iter()
        .map(|opt| opt.unwrap_or(u32::MAX))
        .collect();

    let t_dijk = Instant::now();
    let det = run_multi_source_dijkstra(&graph, &origin_nodes, &status.expected_travel_sec);
    let dijkstra_ms = t_dijk.elapsed().as_secs_f64() * 1000.0;

    let t_mc = Instant::now();
    let mc_stats = if mc_runs > 0 {
        run_monte_carlo_accessibility(
            &graph,
            &origin_nodes,
            &target_dense,
            &status.p_fail,
            mc_runs,
        )
    } else {
        let mut r_prob = Vec::with_capacity(target_nodes.len());
        let mut e50 = Vec::with_capacity(target_nodes.len());
        let mut e95 = Vec::with_capacity(target_nodes.len());
        for &opt in &target_nodes {
            if let Some(ti) = opt {
                let d = det.dist_sec[ti as usize] as f64;
                r_prob.push(if d.is_finite() { 1.0 } else { 0.0 });
                e50.push(d);
                e95.push(d);
            } else {
                r_prob.push(0.0);
                e50.push(f64::INFINITY);
                e95.push(f64::INFINITY);
            }
        }
        MonteCarloTargetStats {
            reachability_prob: r_prob,
            eta_p50_sec: e50,
            eta_p95_sec: e95,
        }
    };
    let mc_ms = if mc_runs > 0 {
        t_mc.elapsed().as_secs_f64() * 1000.0
    } else {
        0.0
    };

    let n_edges = graph.edges.len();
    let mut blocked_edge_count = 0_usize;
    let mut blocked_length_km = 0.0_f64;
    let mut total_length_km = 0.0_f64;
    for (ei, e) in graph.edges.iter().enumerate() {
        let km = (e.length_m as f64) * 1e-3;
        total_length_km += km;
        if !status.expected_travel_sec[ei].is_finite() || status.p_fail[ei] >= 0.5 {
            blocked_edge_count += 1;
            blocked_length_km += km;
        }
    }

    let mut target_eta_sec = Vec::with_capacity(target_nodes.len());
    let mut target_reachable = Vec::with_capacity(target_nodes.len());
    let mut target_used_contraflow = Vec::with_capacity(target_nodes.len());
    let mut target_nearest_origin_idx = Vec::with_capacity(target_nodes.len());
    let mut reachable_count = 0_usize;
    let mut isolated_count = 0_usize;
    let mut cf_count = 0_usize;
    let mut eta_sum = 0.0_f64;

    for &opt in &target_nodes {
        if let Some(ti) = opt {
            let idx = ti as usize;
            let eta = det.dist_sec[idx] as f64;
            if eta.is_finite() {
                reachable_count += 1;
                eta_sum += eta;
                let cf = det.used_contraflow[idx];
                if cf {
                    cf_count += 1;
                }
                target_eta_sec.push(eta);
                target_reachable.push(true);
                target_used_contraflow.push(cf);
                target_nearest_origin_idx.push(det.nearest_origin_idx[idx]);
            } else {
                isolated_count += 1;
                target_eta_sec.push(-1.0);
                target_reachable.push(false);
                target_used_contraflow.push(false);
                target_nearest_origin_idx.push(-1);
            }
        } else {
            isolated_count += 1;
            target_eta_sec.push(-1.0);
            target_reachable.push(false);
            target_used_contraflow.push(false);
            target_nearest_origin_idx.push(-1);
        }
    }

    let t_write = Instant::now();
    if let Some(out_p) = output_edge_parquet {
        let mut edge_hits = vec![0_u32; n_edges];
        for &pe in &det.parent_edge {
            if pe >= 0 && (pe as usize) < n_edges {
                edge_hits[pe as usize] += 1;
            }
        }
        let max_hits = (*edge_hits.iter().max().unwrap_or(&1)).max(1) as f32;
        let mut criticality = Vec::with_capacity(n_edges);
        let mut is_cf_only = Vec::with_capacity(n_edges);
        for (ei, &hits) in edge_hits.iter().enumerate() {
            let hit_norm = (hits as f32) / max_hits;
            let crit = (0.55 * status.p_fail[ei]
                + 0.35 * hit_norm
                + if graph.edges[ei].is_bridge { 0.10 } else { 0.0 })
            .clamp(0.0, 1.0);
            criticality.push(crit);
            is_cf_only.push(
                graph.edges[ei].oneway && status.expected_travel_sec[ei].is_finite() && hits > 0,
            );
        }
        write_road_edge_status_parquet(out_p, &graph, &status, &criticality, &is_cf_only)?;
    }
    let write_ms = if output_edge_parquet.is_some() {
        t_write.elapsed().as_secs_f64() * 1000.0
    } else {
        0.0
    };
    let total_ms = t_all.elapsed().as_secs_f64() * 1000.0;

    // Sanitize infinite p50/p95 ETAs to -1.0 for valid strict JSON serialization.
    let sanitize = |vals: Vec<f64>| -> Vec<f64> {
        vals.into_iter()
            .map(|v| if v.is_finite() { v } else { -1.0 })
            .collect()
    };

    Ok(RoadNetworkEvalSummary {
        node_count: graph.node_ids.len(),
        edge_count: n_edges,
        debris_building_count: debris.len(),
        blocked_edge_count,
        blocked_length_km,
        total_length_km,
        reachable_target_count: reachable_count,
        isolated_target_count: isolated_count,
        contraflow_target_count: cf_count,
        mean_eta_sec: if reachable_count > 0 {
            eta_sum / (reachable_count as f64)
        } else {
            -1.0
        },
        mc_runs,
        load_ms,
        blockage_ms,
        dijkstra_ms,
        mc_ms,
        write_ms,
        total_ms,
        target_eta_sec,
        target_reachable,
        target_used_contraflow,
        target_nearest_origin_idx,
        target_reachability_prob: mc_stats.reachability_prob,
        target_eta_p50_sec: sanitize(mc_stats.eta_p50_sec),
        target_eta_p95_sec: sanitize(mc_stats.eta_p95_sec),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    #[test]
    fn test_debris_blockage_formula_and_monotonic_clearance() {
        let graph = RoadGraphCsr::from_raw(
            vec![10, 20],
            vec![36.1500, 36.1520],
            vec![36.2000, 36.2000],
            vec![RoadEdge {
                edge_id: 1,
                u: 0,
                v: 1,
                length_m: 180.0,
                speed_kmh: 40.0,
                road_width_m: 16.0,
                is_bridge: false,
                oneway: false,
            }],
        );
        let debris = vec![DebrisPoint {
            lon: 36.1510,
            lat: 36.20005, // ~5.5 m from street centerline
            collapse_prob: 0.85,
            runout_m: 12.0,
        }];
        let st_0 = compute_edge_blockages(&graph, &debris, &[], None, 0.0);
        let st_50 = compute_edge_blockages(&graph, &debris, &[], None, 0.5);
        let st_100 = compute_edge_blockages(&graph, &debris, &[], None, 1.0);

        assert!(st_0.p_debris_block[0] > st_50.p_debris_block[0]);
        assert!(st_50.p_debris_block[0] >= st_100.p_debris_block[0]);
        assert_eq!(st_100.p_debris_block[0], 0.0);
        assert!(st_0.p_debris_block[0] > 0.8);
    }

    #[test]
    fn test_oneway_contraflow_fallback_and_isolation() {
        // Chain: node 0 -> node 1 (oneway 0->1 blocked forward? Reverse emergency origin at node 1 reaches node 0 ONLY via contraflow!)
        let graph = RoadGraphCsr::from_raw(
            vec![100, 200, 300],
            vec![36.150, 36.152, 36.154],
            vec![36.200, 36.200, 36.200],
            vec![
                RoadEdge {
                    edge_id: 1,
                    u: 0,
                    v: 1,
                    length_m: 180.0,
                    speed_kmh: 36.0, // 10 m/s -> 18s base, 30s contraflow
                    road_width_m: 10.0,
                    is_bridge: false,
                    oneway: true,
                },
                RoadEdge {
                    edge_id: 2,
                    u: 1,
                    v: 2,
                    length_m: 180.0,
                    speed_kmh: 36.0,
                    road_width_m: 10.0,
                    is_bridge: true,
                    oneway: false,
                },
            ],
        );
        // Origin at dense idx 1 (node 200); target dense idx 0 requires contraflow on edge 1;
        // edge 2 bridge fails completely -> node 2 is isolated.
        let status = compute_edge_blockages(&graph, &[], &[(36.153, 36.200, 0.96)], None, 0.0);
        assert!(!status.expected_travel_sec[1].is_finite());

        let res = run_multi_source_dijkstra(&graph, &[1], &status.expected_travel_sec);
        assert!(res.dist_sec[0].is_finite());
        assert!(res.used_contraflow[0]);
        assert!((res.dist_sec[0] - 30.0).abs() < 1e-3);
        assert!(!res.dist_sec[2].is_finite());
    }

    #[test]
    fn test_prod_antakya_and_istanbul_csr_routing_benchmarks() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..");
        let ant_nodes = root.join("data/prod/antakya_road_nodes.parquet");
        let ant_edges = root.join("data/prod/antakya_road_edges.parquet");
        let ant_bld = root.join("data/prod/antakya_buildings.parquet");
        if ant_nodes.exists() && ant_edges.exists() {
            let t0 = Instant::now();
            let graph = load_road_graph_from_parquet(&ant_nodes, &ant_edges).unwrap();
            let status = compute_edge_blockages(&graph, &[], &[(36.16, 36.20, 0.85)], None, 0.0);
            let orig = vec![graph.snap_nearest_node(36.16, 36.21).unwrap()];
            let targs: Vec<u32> = (0..50)
                .map(|i| (i * 400).min(graph.node_ids.len() - 1) as u32)
                .collect();

            let td = Instant::now();
            let det = run_multi_source_dijkstra(&graph, &orig, &status.expected_travel_sec);
            let det_ms = td.elapsed().as_secs_f64() * 1000.0;

            let tmc = Instant::now();
            let mc = run_monte_carlo_accessibility(&graph, &orig, &targs, &status.p_fail, 100);
            let mc_ms = tmc.elapsed().as_secs_f64() * 1000.0;

            eprintln!(
                "Antakya CSR ({} nodes, {} edges): load={:.1}ms det_dijkstra={:.2}ms mc_100={:.1}ms",
                graph.node_ids.len(),
                graph.edges.len(),
                t0.elapsed().as_secs_f64() * 1000.0 - det_ms - mc_ms,
                det_ms,
                mc_ms
            );
            assert!(det.dist_sec[targs[0] as usize].is_finite());
            assert_eq!(mc.reachability_prob.len(), 50);
            assert!(
                det_ms < 80.0,
                "Antakya Dijkstra took {det_ms:.2}ms (> 80ms)"
            );
            assert!(
                mc_ms < 1500.0,
                "Antakya 100-MC took {mc_ms:.1}ms (> 1500ms)"
            );
            assert!(ant_bld.exists());
        }

        let ist_nodes = root.join("data/prod/istanbul_road_nodes.parquet");
        let ist_edges = root.join("data/prod/istanbul_road_edges.parquet");
        if ist_nodes.exists() && ist_edges.exists() {
            let graph = load_road_graph_from_parquet(&ist_nodes, &ist_edges).unwrap();
            let status = compute_edge_blockages(&graph, &[], &[(29.01, 41.02, 0.92)], None, 0.0);
            let origins = vec![
                graph.snap_nearest_node(28.97, 41.01).unwrap(),
                graph.snap_nearest_node(29.05, 41.03).unwrap(),
                graph.snap_nearest_node(28.82, 40.99).unwrap(),
            ];
            let td = Instant::now();
            let det = run_multi_source_dijkstra(&graph, &origins, &status.expected_travel_sec);
            let det_ms = td.elapsed().as_secs_f64() * 1000.0;
            eprintln!(
                "Istanbul CSR ({} nodes, {} edges): det_dijkstra={:.1}ms",
                graph.node_ids.len(),
                graph.edges.len(),
                det_ms
            );
            assert!(det.dist_sec.iter().filter(|d| d.is_finite()).count() > 100_000);
            assert!(
                det_ms < 2500.0,
                "Istanbul Dijkstra took {det_ms:.1}ms (> 2500ms)"
            );
        }
    }
}
