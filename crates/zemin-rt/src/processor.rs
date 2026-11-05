//! Event Processor and Real-time GeoJSON ShakeMap Streamer.

use crate::event::SeismicEvent;
use log::info;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::time::Instant;
use zemin_core::{
    BoundingBox, EarthquakeSource, FaultMechanism, FaultRupture, GeoCoord, GmpeModel,
    ShakeMapRaster,
};

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
pub enum AlertSeverity {
    Minor,        // MMI < 5.0
    Moderate,     // MMI 5.0 - 6.5 (Felt strongly, light non-structural damage)
    Severe,       // MMI 6.5 - 8.0 (Extensive structural damage)
    Catastrophic, // MMI > 8.0 (Widespread collapse)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProcessResult {
    pub event_id: String,
    pub magnitude: f64,
    pub location_name: String,
    pub duration_ms: f64,
    pub points_evaluated: usize,
    pub max_pga_g: f64,
    pub max_pgv_cms: f64,
    pub max_mmi: f64,
    pub severe_impact_area_km2: f64,
    pub severity: AlertSeverity,
    pub output_geojson_path: Option<String>,
}

pub struct EventProcessor {
    pub min_magnitude: f64,
    pub grid_size: usize,
    pub output_dir: Option<PathBuf>,
    pub processed_ids: HashSet<String>,
}

impl EventProcessor {
    pub fn new(min_magnitude: f64, grid_size: usize, output_dir: Option<PathBuf>) -> Self {
        if let Some(ref dir) = output_dir {
            let _ = std::fs::create_dir_all(dir);
        }
        Self {
            min_magnitude,
            grid_size,
            output_dir,
            processed_ids: HashSet::new(),
        }
    }

    /// Process a single seismic event, computing ShakeMap raster in parallel.
    pub fn process_event(&mut self, event: &SeismicEvent) -> Option<ProcessResult> {
        if self.processed_ids.contains(&event.id) {
            return None;
        }
        if event.magnitude < self.min_magnitude {
            return None;
        }

        self.processed_ids.insert(event.id.clone());

        let start = Instant::now();
        let est_rupture_km = event.estimated_rupture_length_km();
        info!(
            "Processing {} (M{:.1}) at ({:.3}, {:.3}) - {} [Est. rupture length: {:.1} km]",
            event.id, event.magnitude, event.lat, event.lon, event.location_name, est_rupture_km
        );

        // Calculate impact bbox dynamically scaled with magnitude
        let delta = 1.0 + (event.magnitude - 4.5).max(0.0) * 0.45; // up to ~2.5 deg (~275 km)
        let bbox = BoundingBox::new(
            event.lat - delta,
            event.lat + delta,
            event.lon - delta,
            event.lon + delta,
        );

        let mech = if event.strike_slip {
            FaultMechanism::StrikeSlip
        } else {
            FaultMechanism::Normal
        };

        let source = EarthquakeSource::new(event.magnitude, event.depth_km, mech);

        // Finite-fault geometry for large East Anatolian fault events, otherwise point source
        let raster = if event.magnitude >= 7.0
            && (event.id.contains("M78")
                || event.location_name.contains("Kahramanmaraş")
                || event.location_name.contains("Pazarcık"))
        {
            let rupture = FaultRupture::east_anatolian_fault_2023();
            ShakeMapRaster::compute_with_rupture(
                &source,
                &rupture,
                &bbox,
                self.grid_size,
                self.grid_size,
                360.0,
                GmpeModel::AkkarBommer2014,
            )
        } else {
            let epicenter = GeoCoord::new(event.lat, event.lon);
            ShakeMapRaster::compute(
                &source,
                &epicenter,
                &bbox,
                self.grid_size,
                self.grid_size,
                360.0,
                GmpeModel::AkkarBommer2014,
            )
        };

        let duration_ms = start.elapsed().as_micros() as f64 / 1000.0;

        let severity = if raster.stats.max_mmi >= 8.0 {
            AlertSeverity::Catastrophic
        } else if raster.stats.max_mmi >= 6.5 {
            AlertSeverity::Severe
        } else if raster.stats.max_mmi >= 5.0 {
            AlertSeverity::Moderate
        } else {
            AlertSeverity::Minor
        };

        // Export GeoJSON if output_dir is configured
        let mut out_path_str = None;
        if let Some(ref dir) = self.output_dir {
            let filename = format!("shakemap_{}.geojson", event.id.replace('/', "_"));
            let full_path = dir.join(&filename);
            let geojson = raster.to_geojson_features(4.5); // export points with MMI >= 4.5
            if let Ok(serialized) = serde_json::to_string_pretty(&geojson) {
                if std::fs::write(&full_path, serialized).is_ok() {
                    out_path_str = Some(full_path.to_string_lossy().to_string());
                }
            }
        }

        Some(ProcessResult {
            event_id: event.id.clone(),
            magnitude: event.magnitude,
            location_name: event.location_name.clone(),
            duration_ms,
            points_evaluated: self.grid_size * self.grid_size,
            max_pga_g: raster.stats.max_pga_g,
            max_pgv_cms: raster.stats.max_pgv_cms,
            max_mmi: raster.stats.max_mmi,
            severe_impact_area_km2: raster.stats.area_mmi_gte_7_km2,
            severity,
            output_geojson_path: out_path_str,
        })
    }

    /// Ingest from USGS GeoJSON feed URL and process any new qualifying events.
    pub async fn poll_usgs_feed(&mut self, feed_url: &str) -> anyhow::Result<Vec<ProcessResult>> {
        info!("Fetching seismic feed from: {}", feed_url);
        let resp = reqwest::get(feed_url).await?;
        if !resp.status().is_success() {
            anyhow::bail!("HTTP status error from seismic feed: {}", resp.status());
        }
        let body = resp.text().await?;
        let events = crate::event::parse_usgs_feed(&body)?;

        let mut results = Vec::new();
        for ev in events {
            if let Some(res) = self.process_event(&ev) {
                info!(
                    "Processed {} (M{:.1}) in {:.2}ms: Max PGA={:.3}g, Max MMI={:.1}, Severity={:?}",
                    res.event_id, res.magnitude, res.duration_ms, res.max_pga_g, res.max_mmi, res.severity
                );
                results.push(res);
            }
        }

        Ok(results)
    }

    /// Ingest from a local JSON file (useful for offline testing / replaying).
    pub fn process_local_file(&mut self, path: &Path) -> anyhow::Result<Vec<ProcessResult>> {
        let content = std::fs::read_to_string(path)?;
        let events = crate::event::parse_usgs_feed(&content)?;
        let mut results = Vec::new();
        for ev in events {
            if let Some(res) = self.process_event(&ev) {
                results.push(res);
            }
        }
        Ok(results)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_process_historical_event() {
        let ev = SeismicEvent::kahramanmaras_2023();
        let mut processor = EventProcessor::new(5.0, 50, None);

        let res = processor.process_event(&ev).expect("should process event");
        assert_eq!(res.event_id, "TURKEY_20230206_M78");
        assert!(res.max_pga_g > 1.0);
        assert!(res.max_mmi >= 9.0);
        assert_eq!(res.severity, AlertSeverity::Catastrophic);
        assert!(res.duration_ms < 500.0); // Sub-second high-performance execution

        // Duplicate call should be skipped
        let dup = processor.process_event(&ev);
        assert!(dup.is_none());
    }

    #[test]
    fn test_min_magnitude_filter() {
        let small_ev = SeismicEvent::new(
            "small_1",
            "2026-01-01T00:00:00Z",
            3.2,
            5.0,
            38.0,
            38.0,
            "Small Tremor",
            false,
        );
        let mut processor = EventProcessor::new(4.5, 30, None);
        assert!(processor.process_event(&small_ev).is_none());
    }
}
