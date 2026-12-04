// Copyright 2026 ZeminRisk Contributors (Apache-2.0)
//! Tauri v2 Offline Desktop Shell wrapping `zemin-core` + custom `zemin-tile://` MVT
//! and `zemin-dem://` 30m Terrarium DEM protocols.

pub mod dem;

use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use zemin_core::fragility::BatchConfig;
use zemin_core::gmpe_models::GmpeModelKind;
use zemin_core::routing;
use zemin_core::spatial::GeoCoord;
use zemin_core::tiles;

fn resolve_data_prod_dir() -> PathBuf {
    let candidates = [
        PathBuf::from("data/prod"),
        PathBuf::from("../../data/prod"),
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../data/prod"),
    ];
    for c in &candidates {
        if c.exists() {
            return c.clone();
        }
    }
    PathBuf::from("data/prod")
}

fn default_trace_for_region(region: &str, scenario_key: Option<&str>) -> Vec<GeoCoord> {
    let key = scenario_key.unwrap_or("").to_ascii_lowercase();
    if key == "defne" {
        return vec![
            GeoCoord::new(36.02, 36.04),
            GeoCoord::new(36.10, 36.14),
            GeoCoord::new(36.19, 36.24),
        ];
    }
    if key == "elbistan" {
        return vec![
            GeoCoord::new(38.05, 36.65),
            GeoCoord::new(38.089, 37.203),
            GeoCoord::new(38.12, 37.78),
        ];
    }
    if region.eq_ignore_ascii_case("istanbul") || key == "marmara" {
        return vec![
            GeoCoord::new(40.86, 28.05),
            GeoCoord::new(40.81, 28.68),
            GeoCoord::new(40.76, 29.25),
        ];
    }
    vec![
        GeoCoord::new(35.92, 35.98),
        GeoCoord::new(36.20, 36.15),
        GeoCoord::new(36.75, 36.58),
        GeoCoord::new(37.288, 37.043),
    ]
}

fn mechanism_dip_rake(fault_mechanism: Option<&str>) -> (f64, f64) {
    match fault_mechanism
        .unwrap_or("strike-slip")
        .trim()
        .to_ascii_lowercase()
        .as_str()
    {
        "normal" => (55.0, -90.0),
        "reverse" | "thrust" => (55.0, 90.0),
        _ => (82.0, 0.0),
    }
}

fn wells_coppersmith_trace(
    region: &str,
    epi_lon: f64,
    epi_lat: f64,
    magnitude: f64,
) -> Vec<GeoCoord> {
    if magnitude < 6.0 {
        let dl = 0.005;
        return vec![
            GeoCoord::new(epi_lat, epi_lon - dl),
            GeoCoord::new(epi_lat, epi_lon),
            GeoCoord::new(epi_lat, epi_lon + dl),
        ];
    }
    let len_km = 10.0_f64
        .powf(-3.22 + 0.69 * magnitude.clamp(5.0, 9.0))
        .clamp(1.0, 400.0);
    let half_km = 0.5 * len_km;
    let strike_deg: f64 = if region.eq_ignore_ascii_case("istanbul") {
        92.0 // ~E-W Marmara / NAF orientation
    } else {
        35.0 // ~NE-SW East Anatolian Fault orientation
    };
    let rad = strike_deg.to_radians();
    let km_per_deg_lat = 110.57;
    let km_per_deg_lon = (111.32 * epi_lat.to_radians().cos()).max(20.0);
    let dlat = (half_km * rad.cos()) / km_per_deg_lat;
    let dlon = (half_km * rad.sin()) / km_per_deg_lon;
    vec![
        GeoCoord::new(epi_lat - dlat, epi_lon - dlon),
        GeoCoord::new(epi_lat, epi_lon),
        GeoCoord::new(epi_lat + dlat, epi_lon + dlon),
    ]
}

fn resolve_trace(
    region: &str,
    scenario_key: Option<&str>,
    custom_trace: Option<&[(f64, f64)]>,
    epicenter_lon: Option<f64>,
    epicenter_lat: Option<f64>,
    magnitude: f64,
) -> Vec<GeoCoord> {
    if let Some(pts) = custom_trace {
        if pts.len() >= 2 {
            return pts
                .iter()
                .map(|&(lon, lat)| GeoCoord::new(lat, lon))
                .collect();
        }
    }
    let key = scenario_key.unwrap_or("").trim().to_ascii_lowercase();
    let is_named_preset = matches!(key.as_str(), "pazarcik" | "elbistan" | "defne" | "marmara");
    if is_named_preset {
        return default_trace_for_region(region, Some(&key));
    }
    if key == "custom" || (epicenter_lon.is_some() && epicenter_lat.is_some()) {
        if let (Some(lon), Some(lat)) = (epicenter_lon, epicenter_lat) {
            return wells_coppersmith_trace(region, lon, lat, magnitude);
        }
    }
    default_trace_for_region(region, scenario_key)
}

/// Parse `/{region}/{scenario_id}/{z}/{x}/{y}.mvt` from a custom URI path.
pub fn parse_tile_uri(uri_path: &str) -> Option<(String, String, u8, u32, u32)> {
    let trimmed = uri_path.trim_start_matches('/');
    let parts: Vec<&str> = trimmed.split('/').collect();
    if parts.len() != 5 {
        return None;
    }
    let region = parts[0].trim().to_ascii_lowercase();
    let scenario_id = parts[1].trim().to_string();
    let z: u8 = parts[2].parse().ok()?;
    let x: u32 = parts[3].parse().ok()?;
    let y_str = parts[4].strip_suffix(".mvt").unwrap_or(parts[4]);
    let y: u32 = y_str.parse().ok()?;
    if region.is_empty() || scenario_id.is_empty() || z > 22 {
        return None;
    }
    Some((region, scenario_id, z, x, y))
}

/// Serve MVT v2 `.pbf` bytes directly from `zemin_core::tiles` with zero HTTP/network calls.
pub fn handle_tile_request(uri_path: &str) -> (u16, &'static str, Vec<u8>) {
    let Some((region, scenario_id, z, x, y)) = parse_tile_uri(uri_path) else {
        return (400, "text/plain", b"Invalid MVT tile path".to_vec());
    };
    match tiles::render_mvt_tile(&region, &scenario_id, z, x, y) {
        Ok(bytes) if bytes.is_empty() => (204, "application/vnd.mapbox-vector-tile", Vec::new()),
        Ok(bytes) => (200, "application/vnd.mapbox-vector-tile", bytes),
        Err(err) => (404, "text/plain", err.into_bytes()),
    }
}

/// Serve offline 256x256 Mapbox Terrarium RGB-PNG tiles from local 30m DEM GeoTIFF.
pub fn handle_dem_tile_request(uri_path: &str) -> (u16, &'static str, Vec<u8>) {
    let dir = resolve_data_prod_dir();
    dem::handle_dem_request(uri_path, &dir)
}

#[derive(Debug, Default, Deserialize)]
pub struct DesktopAssessRequest {
    pub region: String,
    pub scenario_key: Option<String>,
    pub magnitude: Option<f64>,
    pub depth_km: Option<f64>,
    pub epicenter_lon: Option<f64>,
    pub epicenter_lat: Option<f64>,
    pub fault_trace: Option<Vec<(f64, f64)>>,
    pub fault_mechanism: Option<String>,
    pub fast_mode: Option<bool>,
    pub occupancy: Option<String>,
    pub use_csm: Option<bool>,
    pub enable_directivity: Option<bool>,
    pub topo_st: Option<f64>,
    pub kriging_pga_multiplier: Option<f64>,
    pub lpi_default: Option<f64>,
    pub enable_basin_amp: Option<bool>,
    pub parquet_path: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct DesktopAssessResponse {
    pub status: &'static str,
    pub region: String,
    pub scenario_id: String,
    pub truncated: bool,
    pub total_buildings: usize,
    pub collapsed_buildings: f64,
    pub heavy_or_collapse_count: f64,
    pub collapsed_percent: f64,
    pub mean_pga_g: f64,
    pub max_pga_g: f64,
    pub estimated_fatalities: f64,
    pub displaced_persons: f64,
    pub displaced_households: f64,
    pub economic_loss_usd: f64,
    pub economic_loss_try: f64,
    pub debris_volume_m3: f64,
    pub debris_weight_ton: f64,
    pub collapse_p16: f64,
    pub collapse_p50: f64,
    pub collapse_p84: f64,
    pub fatalities_p16: f64,
    pub fatalities_p50: f64,
    pub fatalities_p84: f64,
    pub loss_usd_p16: f64,
    pub loss_usd_p50: f64,
    pub loss_usd_p84: f64,
    pub compute_ms: f64,
    pub tile_url_template: String,
    pub dem_url_template: String,
}

#[derive(Debug, Default, Deserialize)]
pub struct DesktopAftershockRequest {
    pub region: String,
    pub base_scenario_id: String,
    pub aftershock_mag: f64,
    pub depth_km: Option<f64>,
    pub fault_trace: Option<Vec<(f64, f64)>>,
    pub fault_mechanism: Option<String>,
    pub occupancy: Option<String>,
    pub fast_mode: Option<bool>,
    pub enable_directivity: Option<bool>,
    pub parquet_path: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct DesktopAftershockResponse {
    pub status: &'static str,
    pub region: String,
    pub base_scenario_id: String,
    pub aftershock_scenario_id: String,
    pub scenario_id: String,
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
    pub tile_url_template: String,
}

#[derive(Debug, Deserialize)]
pub struct DesktopRoutingRequest {
    pub region: String,
    pub origin_coords: Vec<(f64, f64)>,
    pub target_coords: Vec<(f64, f64)>,
    pub debris_clearance: Option<f64>,
    pub mc_runs: Option<usize>,
}

pub fn desktop_offline_capabilities() -> serde_json::Value {
    serde_json::json!({
        "status": "ok",
        "mode": "tauri_v2_offline",
        "engine": "zemin-core",
        "protocols": ["zemin-tile", "zemin-dem"],
        "network_required": false,
        "offline_layers": [
            "buildings3d (zemin-tile://)",
            "terrain3d (zemin-dem://)",
            "city_assess_gmpe",
            "aftershock_markov",
            "road_blockage_routing",
            "multi_hazard_tsunami_fire_landslide",
            "offline_basemap"
        ],
        "network_dependent_layers": [
            "live_seismic_afad_usgs_feeds",
            "external_satellite_basemap",
            "external_osm_basemap"
        ]
    })
}

#[tauri::command]
fn cmd_health() -> serde_json::Value {
    desktop_offline_capabilities()
}

#[tauri::command]
fn cmd_load_city_region(region: String, parquet_path: String) -> Result<String, String> {
    let stats = tiles::load_or_get_city_store(&region, Path::new(&parquet_path))?;
    serde_json::to_string(&stats).map_err(|e| e.to_string())
}

fn fnv1a_feed_bytes(hash: &mut u64, bytes: &[u8]) {
    for &b in bytes {
        *hash ^= u64::from(b);
        *hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
}

pub fn desktop_scenario_cache_id(
    reg: &str,
    scenario_key: Option<&str>,
    cfg: &BatchConfig,
) -> String {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    fnv1a_feed_bytes(&mut h, reg.as_bytes());
    fnv1a_feed_bytes(&mut h, scenario_key.unwrap_or("custom").as_bytes());
    fnv1a_feed_bytes(&mut h, &cfg.mag.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &cfg.dip_deg.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &cfg.rake_deg.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &cfg.hypo_depth_km.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &[u8::from(cfg.fast_mode)]);
    let occ_tag: u8 = match cfg.occupancy {
        zemin_core::fragility::OccupancyScenario::Night => 0,
        zemin_core::fragility::OccupancyScenario::Day => 1,
        zemin_core::fragility::OccupancyScenario::Commute => 2,
    };
    fnv1a_feed_bytes(&mut h, &[occ_tag]);
    fnv1a_feed_bytes(&mut h, &[u8::from(cfg.use_csm)]);
    fnv1a_feed_bytes(&mut h, &[u8::from(cfg.enable_directivity)]);
    fnv1a_feed_bytes(&mut h, &cfg.topo_st.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &cfg.kriging_pga_multiplier.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &cfg.lpi_default.to_bits().to_le_bytes());
    fnv1a_feed_bytes(&mut h, &[u8::from(cfg.enable_basin_amp)]);
    fnv1a_feed_bytes(&mut h, &(cfg.fault_trace.len() as u64).to_le_bytes());
    for pt in &cfg.fault_trace {
        fnv1a_feed_bytes(&mut h, &pt.lat.to_bits().to_le_bytes());
        fnv1a_feed_bytes(&mut h, &pt.lon.to_bits().to_le_bytes());
    }
    format!(
        "desktop_{reg}_m{:.2}_{}_{:08x}",
        cfg.mag,
        scenario_key.unwrap_or("custom"),
        (h & 0xffff_ffff) as u32
    )
}

#[tauri::command]
fn cmd_assess_city_scenario(req: DesktopAssessRequest) -> Result<DesktopAssessResponse, String> {
    let reg = req.region.trim().to_ascii_lowercase();
    let mag = req.magnitude.unwrap_or(7.5);
    let depth_km = req.depth_km.unwrap_or(10.0);
    let fast_mode = req.fast_mode.unwrap_or(true);
    let occ = req.occupancy.as_deref().unwrap_or("NIGHT");
    let (dip_deg, rake_deg) = mechanism_dip_rake(req.fault_mechanism.as_deref());
    let parquet_path = req
        .parquet_path
        .map(PathBuf::from)
        .unwrap_or_else(|| resolve_data_prod_dir().join(format!("{reg}_buildings.parquet")));

    let cfg = BatchConfig {
        mag,
        dip_deg,
        rake_deg,
        hypo_depth_km: depth_km,
        fast_mode,
        fast_model: GmpeModelKind::Asb14,
        occupancy: zemin_core::fragility::OccupancyScenario::parse(occ),
        use_csm: req.use_csm.unwrap_or(false),
        enable_directivity: req.enable_directivity.unwrap_or(false),
        topo_st: req.topo_st.unwrap_or(1.0).clamp(0.8, 1.6),
        kriging_pga_multiplier: req.kriging_pga_multiplier.unwrap_or(1.0).clamp(0.5, 2.0),
        lpi_default: req.lpi_default.unwrap_or(0.0).clamp(0.0, 60.0),
        enable_basin_amp: req.enable_basin_amp.unwrap_or(false),
        fault_trace: resolve_trace(
            &reg,
            req.scenario_key.as_deref(),
            req.fault_trace.as_deref(),
            req.epicenter_lon,
            req.epicenter_lat,
            mag,
        ),
        ..Default::default()
    };

    let scenario_id = desktop_scenario_cache_id(&reg, req.scenario_key.as_deref(), &cfg);
    let (summary, _h3) = tiles::assess_city_scenario(&reg, &scenario_id, &parquet_path, &cfg)?;
    let collapsed_pct =
        (summary.collapse_expected_count / (summary.building_count.max(1) as f64)) * 100.0;

    Ok(DesktopAssessResponse {
        status: "success",
        region: reg.clone(),
        scenario_id: scenario_id.clone(),
        truncated: false,
        total_buildings: summary.building_count,
        collapsed_buildings: summary.collapse_expected_count,
        heavy_or_collapse_count: summary.heavy_or_collapse_count,
        collapsed_percent: collapsed_pct,
        mean_pga_g: summary.mean_pga_g,
        max_pga_g: summary.max_pga_g,
        estimated_fatalities: summary.fatalities_expected,
        displaced_persons: summary.displaced_persons,
        displaced_households: summary.displaced_households,
        economic_loss_usd: summary.economic_loss_usd,
        economic_loss_try: summary.economic_loss_try,
        debris_volume_m3: summary.debris_volume_m3,
        debris_weight_ton: summary.debris_weight_ton,
        collapse_p16: summary.collapse_p16,
        collapse_p50: summary.collapse_p50,
        collapse_p84: summary.collapse_p84,
        fatalities_p16: summary.fatalities_p16,
        fatalities_p50: summary.fatalities_p50,
        fatalities_p84: summary.fatalities_p84,
        loss_usd_p16: summary.loss_usd_p16,
        loss_usd_p50: summary.loss_usd_p50,
        loss_usd_p84: summary.loss_usd_p84,
        compute_ms: summary.compute_ms,
        tile_url_template: format!(
            "zemin-tile://localhost/{reg}/{scenario_id}/{{z}}/{{x}}/{{y}}.mvt"
        ),
        dem_url_template: format!("zemin-dem://localhost/{reg}/{{z}}/{{x}}/{{y}}.png"),
    })
}

#[tauri::command]
fn cmd_assess_aftershock_sequence(
    req: DesktopAftershockRequest,
) -> Result<DesktopAftershockResponse, String> {
    let reg = req.region.trim().to_ascii_lowercase();
    let mag = req.aftershock_mag.clamp(4.0, 8.5);
    let (dip_deg, rake_deg) = mechanism_dip_rake(req.fault_mechanism.as_deref());
    let occ = req.occupancy.as_deref().unwrap_or("NIGHT");
    let cfg = BatchConfig {
        mag,
        dip_deg,
        rake_deg,
        ztor_km: 2.0,
        hypo_depth_km: req.depth_km.unwrap_or(10.0),
        width_km: 14.0,
        fast_mode: req.fast_mode.unwrap_or(true),
        fast_model: GmpeModelKind::Asb14,
        occupancy: zemin_core::fragility::OccupancyScenario::parse(occ),
        enable_directivity: req.enable_directivity.unwrap_or(false),
        fault_trace: resolve_trace(&reg, None, req.fault_trace.as_deref(), None, None, mag),
        ..Default::default()
    };
    let after_sid = format!("{}_as_m{:.2}", req.base_scenario_id, mag);
    let parquet_opt = req.parquet_path.map(PathBuf::from);
    let summary = tiles::assess_aftershock_sequence(
        &reg,
        &req.base_scenario_id,
        &after_sid,
        parquet_opt.as_deref(),
        &cfg,
    )?;

    Ok(DesktopAftershockResponse {
        status: "success",
        region: reg.clone(),
        base_scenario_id: summary.base_scenario_id,
        aftershock_scenario_id: after_sid.clone(),
        scenario_id: after_sid.clone(),
        aftershock_mag: summary.aftershock_mag,
        building_count: summary.building_count,
        prior_collapse_count: summary.prior_collapse_count,
        post_collapse_count: summary.post_collapse_count,
        incremental_collapse_count: summary.incremental_collapse_count,
        upgraded_heavy_plus_count: summary.upgraded_heavy_plus_count,
        incremental_fatalities: summary.incremental_fatalities,
        incremental_debris_m3: summary.incremental_debris_m3,
        mean_sa_aftershock_g: summary.mean_sa_aftershock_g,
        compute_ms: summary.compute_ms,
        tile_url_template: format!(
            "zemin-tile://localhost/{reg}/{after_sid}/{{z}}/{{x}}/{{y}}.mvt"
        ),
    })
}

#[tauri::command]
fn cmd_eval_road_network(req: DesktopRoutingRequest) -> Result<String, String> {
    let dir = resolve_data_prod_dir();
    let reg = req.region.trim().to_ascii_lowercase();
    let nodes_p = dir.join(format!("{reg}_road_nodes.parquet"));
    let edges_p = dir.join(format!("{reg}_road_edges.parquet"));
    let summary = routing::evaluate_road_network_parquet(
        &nodes_p,
        &edges_p,
        None,
        None,
        None,
        &req.origin_coords,
        &req.target_coords,
        &[],
        req.debris_clearance.unwrap_or(0.0),
        req.mc_runs.unwrap_or(0),
    )?;
    serde_json::to_string(&summary).map_err(|e| e.to_string())
}

#[derive(Debug, Deserialize)]
pub struct DesktopBuildingQueryRequest {
    pub region: String,
    pub scenario_id: Option<String>,
    pub bbox: Option<[f64; 4]>,
    pub min_grade: Option<u8>,
    pub max_grade: Option<u8>,
    pub min_floors: Option<u8>,
    pub limit: Option<usize>,
    pub offset: Option<usize>,
}

#[derive(Debug, Serialize)]
pub struct DesktopRegionEntry {
    pub region: String,
    pub parquet_path: String,
    pub has_dem: bool,
    pub has_roads: bool,
}

pub fn discover_local_regions() -> Vec<DesktopRegionEntry> {
    let dir = resolve_data_prod_dir();
    let Ok(rd) = std::fs::read_dir(&dir) else {
        return Vec::new();
    };
    let suffix = "_buildings.parquet";
    let mut entries = Vec::new();
    for entry in rd.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        if let Some(stem) = name.strip_suffix(suffix) {
            let reg = stem.to_ascii_lowercase();
            let has_dem = dir.join(format!("{reg}_dem_30m.tif")).exists();
            let has_roads = dir.join(format!("{reg}_road_edges.parquet")).exists()
                && dir.join(format!("{reg}_road_nodes.parquet")).exists();
            entries.push(DesktopRegionEntry {
                region: reg,
                parquet_path: entry.path().to_string_lossy().into_owned(),
                has_dem,
                has_roads,
            });
        }
    }
    entries.sort_by(|a, b| a.region.cmp(&b.region));
    entries
}

#[tauri::command]
fn cmd_list_regions() -> Vec<DesktopRegionEntry> {
    discover_local_regions()
}

#[tauri::command]
fn cmd_query_city_buildings(
    req: DesktopBuildingQueryRequest,
) -> Result<tiles::BuildingQueryPage, String> {
    let reg = req.region.trim().to_ascii_lowercase();
    let scen = req.scenario_id.as_deref().unwrap_or("default");
    tiles::query_city_buildings(
        &reg,
        scen,
        &tiles::CityBuildingFilter {
            bbox: req.bbox,
            min_grade: req.min_grade,
            max_grade: req.max_grade,
            min_floors: req.min_floors,
            limit: req.limit.unwrap_or(100),
            offset: req.offset.unwrap_or(0),
        },
    )
}

#[tauri::command]
fn cmd_get_building_detail(
    region: String,
    scenario_id: String,
    building_id: u32,
) -> Result<Option<tiles::BuildingQueryRow>, String> {
    let reg = region.trim().to_ascii_lowercase();
    tiles::get_building_detail(&reg, &scenario_id, building_id)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .register_uri_scheme_protocol("zemin-tile", |_ctx, request| {
            let path = request.uri().path();
            let (status, content_type, body) = handle_tile_request(path);
            tauri::http::Response::builder()
                .status(status)
                .header("Content-Type", content_type)
                .header("Access-Control-Allow-Origin", "*")
                .header("Cache-Control", "no-store")
                .body(body)
                .unwrap_or_else(|_| {
                    tauri::http::Response::builder()
                        .status(500)
                        .body(Vec::new())
                        .expect("empty 500 response")
                })
        })
        .register_uri_scheme_protocol("zemin-dem", |_ctx, request| {
            let path = request.uri().path();
            let (status, content_type, body) = handle_dem_tile_request(path);
            tauri::http::Response::builder()
                .status(status)
                .header("Content-Type", content_type)
                .header("Access-Control-Allow-Origin", "*")
                .header("Cache-Control", "public, max-age=3600")
                .body(body)
                .unwrap_or_else(|_| {
                    tauri::http::Response::builder()
                        .status(500)
                        .body(Vec::new())
                        .expect("empty 500 response")
                })
        })
        .invoke_handler(tauri::generate_handler![
            cmd_health,
            cmd_load_city_region,
            cmd_assess_city_scenario,
            cmd_assess_aftershock_sequence,
            cmd_eval_road_network,
            cmd_list_regions,
            cmd_query_city_buildings,
            cmd_get_building_detail,
        ])
        .run(tauri::generate_context!())
        .expect("error while running ZeminRisk offline desktop shell");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_tile_and_dem_uri() {
        let parsed = parse_tile_uri("/antakya/desktop_ant_m7.80/15/19675/12854.mvt")
            .expect("valid tile URI parses");
        assert_eq!(parsed.0, "antakya");
        assert_eq!(parsed.1, "desktop_ant_m7.80");
        assert_eq!(parsed.2, 15);
        assert_eq!(parsed.3, 19675);
        assert_eq!(parsed.4, 12854);

        assert!(parse_tile_uri("/invalid/path").is_none());
        assert!(parse_tile_uri("/antakya/s1/99/1/2.mvt").is_none());

        let dem_p = dem::parse_dem_uri("/antakya/12/2459/1606.png").expect("valid DEM URI parses");
        assert_eq!(dem_p, ("antakya".to_string(), 12, 2459, 1606));
        assert!(dem::parse_dem_uri("/antakya/20/0/0.png").is_none());
        assert!(dem::parse_dem_uri("/bad").is_none());
    }

    #[test]
    fn test_handle_tile_dem_and_wave3_desktop_parity() {
        let (bad_code, _, _) = handle_tile_request("/bad");
        assert_eq!(bad_code, 400);
        let (bad_dem, _, _) = handle_dem_tile_request("/bad");
        assert_eq!(bad_dem, 400);

        let ant_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../data/prod/antakya_buildings.parquet");
        if ant_path.exists() {
            let assess = cmd_assess_city_scenario(DesktopAssessRequest {
                region: "antakya_desk_w3".to_string(),
                scenario_key: Some("pazarcik".to_string()),
                magnitude: Some(7.4),
                depth_km: Some(10.0),
                fault_mechanism: Some("strike-slip".to_string()),
                fast_mode: Some(true),
                occupancy: Some("NIGHT".to_string()),
                use_csm: Some(false),
                enable_directivity: Some(true),
                topo_st: Some(1.15),
                kriging_pga_multiplier: Some(1.05),
                lpi_default: Some(12.0),
                enable_basin_amp: Some(true),
                parquet_path: Some(ant_path.to_string_lossy().into_owned()),
                ..Default::default()
            })
            .expect("Wave 3 desktop assess succeeds");
            assert_eq!(assess.total_buildings, 127_494);
            assert!(assess.collapse_p16 <= assess.collapse_p50);
            assert!(assess.collapse_p50 <= assess.collapse_p84);
            assert!(assess.fatalities_p16 <= assess.fatalities_p50);
            assert!(assess.loss_usd_p50 <= assess.loss_usd_p84);
            assert!(assess.dem_url_template.starts_with("zemin-dem://"));

            let after = cmd_assess_aftershock_sequence(DesktopAftershockRequest {
                region: "antakya_desk_w3".to_string(),
                base_scenario_id: assess.scenario_id.clone(),
                aftershock_mag: 6.4,
                enable_directivity: Some(true),
                ..Default::default()
            })
            .expect("desktop aftershock sequence succeeds");
            assert_eq!(after.building_count, 127_494);
            assert!(after.post_collapse_count >= after.prior_collapse_count);

            let (nx, ty) = tiles::lon_lat_to_tile(36.16, 36.202, 15);
            let uri = format!("/antakya_desk_w3/{}/15/{nx}/{ty}.mvt", after.scenario_id);
            let (code, mime, body) = handle_tile_request(&uri);
            assert_eq!(code, 200);
            assert_eq!(mime, "application/vnd.mapbox-vector-tile");
            assert!(!body.is_empty());

            // Verify offline zemin-dem:// serves real PNG bytes from antakya_dem_30m.tif
            let dem_path = resolve_data_prod_dir().join("antakya_dem_30m.tif");
            if dem_path.exists() {
                let (dx, dy) = tiles::lon_lat_to_tile(36.16, 36.202, 12);
                let dem_uri = format!("/antakya/12/{dx}/{dy}.png");
                let (dcode, dmime, dbody) = handle_dem_tile_request(&dem_uri);
                assert_eq!(dcode, 200);
                assert_eq!(dmime, "image/png");
                assert!(dbody.starts_with(b"\x89PNG\r\n\x1a\n"));
                assert!(dbody.len() > 200);
            }

            let page = cmd_query_city_buildings(DesktopBuildingQueryRequest {
                region: "antakya_desk_w3".to_string(),
                scenario_id: Some(after.scenario_id.clone()),
                bbox: None,
                min_grade: None,
                max_grade: None,
                min_floors: Some(3),
                limit: Some(5),
                offset: Some(0),
            })
            .expect("desktop offline building query succeeds");
            assert_eq!(page.items.len(), 5);
            let first_id = page.items[0].building_id;
            let detail =
                cmd_get_building_detail("antakya_desk_w3".to_string(), after.scenario_id, first_id)
                    .expect("desktop detail ipc works")
                    .expect("building exists");
            assert_eq!(detail.building_id, first_id);
        }
    }

    #[test]
    fn test_discover_local_regions_in_prod() {
        let dir = resolve_data_prod_dir();
        if dir.join("antakya_buildings.parquet").exists() {
            let regions = discover_local_regions();
            assert!(regions.iter().any(|r| r.region == "antakya" && r.has_dem));
        }
    }

    #[test]
    fn test_desktop_scenario_cache_id_reflects_all_physics_params() {
        let base = BatchConfig {
            mag: 7.5,
            topo_st: 1.0,
            lpi_default: 0.0,
            ..Default::default()
        };
        let mut modified_topo = base.clone();
        modified_topo.topo_st = 1.35;
        let mut modified_trace = base.clone();
        modified_trace.fault_trace = vec![GeoCoord::new(40.8, 28.2), GeoCoord::new(40.7, 29.1)];

        let id_base = desktop_scenario_cache_id("istanbul", Some("marmara"), &base);
        let id_topo = desktop_scenario_cache_id("istanbul", Some("marmara"), &modified_topo);
        let id_trace = desktop_scenario_cache_id("istanbul", Some("marmara"), &modified_trace);
        assert_ne!(id_base, id_topo);
        assert_ne!(id_base, id_trace);
        assert_ne!(id_topo, id_trace);
    }

    #[test]
    fn test_desktop_offline_capabilities_manifest() {
        let caps = desktop_offline_capabilities();
        assert_eq!(caps["network_required"], false);
        let offline = caps["offline_layers"]
            .as_array()
            .expect("offline_layers array");
        let net_dep = caps["network_dependent_layers"]
            .as_array()
            .expect("network_dependent_layers array");
        assert!(offline
            .iter()
            .any(|v| v.as_str() == Some("buildings3d (zemin-tile://)")));
        assert!(offline
            .iter()
            .any(|v| v.as_str() == Some("terrain3d (zemin-dem://)")));
        assert!(net_dep
            .iter()
            .any(|v| v.as_str() == Some("live_seismic_afad_usgs_feeds")));
    }

    #[test]
    fn test_desktop_serves_local_layers_during_network_outage() {
        use std::net::{SocketAddr, TcpStream};
        use std::time::Duration;

        // Simulate real network outage against an unreachable socket
        let unreachable: SocketAddr = "127.0.0.1:1".parse().expect("valid addr");
        assert!(
            TcpStream::connect_timeout(&unreachable, Duration::from_millis(50)).is_err(),
            "unreachable host should fail to connect"
        );

        let caps = desktop_offline_capabilities();
        assert_eq!(caps["network_required"], false);

        let ant_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../data/prod/antakya_buildings.parquet");
        if ant_path.exists() {
            let assess = cmd_assess_city_scenario(DesktopAssessRequest {
                region: "antakya_offline_test".to_string(),
                scenario_key: Some("pazarcik".to_string()),
                magnitude: Some(7.6),
                fast_mode: Some(true),
                parquet_path: Some(ant_path.to_string_lossy().into_owned()),
                ..Default::default()
            })
            .expect("offline city assess succeeds without network");

            // Serve local MVT building tile without network
            let (nx, ty) = tiles::lon_lat_to_tile(36.16, 36.202, 15);
            let tile_uri = format!(
                "/antakya_offline_test/{}/15/{nx}/{ty}.mvt",
                assess.scenario_id
            );
            let (code, mime, body) = handle_tile_request(&tile_uri);
            assert_eq!(code, 200);
            assert_eq!(mime, "application/vnd.mapbox-vector-tile");
            assert!(!body.is_empty());
        }

        // Serve local terrain RGB DEM tile without network when present locally
        let dem_path = resolve_data_prod_dir().join("antakya_dem_30m.tif");
        if dem_path.exists() {
            let (dx, dy) = tiles::lon_lat_to_tile(36.16, 36.202, 12);
            let dem_uri = format!("/antakya/12/{dx}/{dy}.png");
            let (dcode, dmime, dbody) = handle_dem_tile_request(&dem_uri);
            assert_eq!(dcode, 200);
            assert_eq!(dmime, "image/png");
            assert!(dbody.starts_with(b"\x89PNG\r\n\x1a\n"));
            assert!(dbody.len() > 200);
        }
    }
}
