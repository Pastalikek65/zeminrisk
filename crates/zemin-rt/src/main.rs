//! ZeminRisk Real-Time Event Processing Daemon (zemin-rt).
//!
//! Listens to live global/regional seismic feeds (USGS / AFAD), filters events by magnitude,
//! and immediately synthesizes finite-fault Rayon-parallel ShakeMaps with estimated damage perimeters.

mod event;
mod processor;

use chrono::Utc;
use log::{error, info};
use processor::EventProcessor;
use std::path::PathBuf;
use std::time::Duration;

const USGS_M45_FEED_URL: &str =
    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson";

fn print_help() {
    println!(
        r#"ZeminRisk Real-Time Seismic Streamer Daemon (zemin-rt)

USAGE:
    zemin-rt [OPTIONS]

OPTIONS:
    --scenario             Run historical 2023 Kahramanmaraş & Elbistan disaster benchmark (default)
    --live                 Start continuous real-time daemon polling USGS/AFAD feeds
    --feed-url <URL>       Custom GeoJSON feed URL (default: USGS M4.5+ Day feed)
    --mock-file <PATH>     Replay events from a local GeoJSON file
    --min-mag <FLOAT>      Minimum magnitude threshold to process (default: 4.5)
    --grid-size <INT>      Raster grid dimension NxN (default: 100 -> 10,000 points)
    --interval-sec <INT>   Polling interval in seconds for live mode (default: 60)
    --output-dir <PATH>    Directory to save computed ShakeMap GeoJSON files
    -h, --help             Show this help message
"#
    );
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    env_logger::Builder::from_env(env_logger::Env::default().default_filter_or("info")).init();

    info!("=======================================================");
    info!("   ZeminRisk Real-Time Engine Daemon (zemin-rt)       ");
    info!("   High-Performance Seismic Simulation & ShakeMap     ");
    info!("=======================================================");
    info!("Started at: {}", Utc::now());

    let args: Vec<String> = std::env::args().collect();

    let mut is_live = false;
    let mut feed_url = USGS_M45_FEED_URL.to_string();
    let mut mock_file: Option<PathBuf> = None;
    let mut min_mag = 4.5;
    let mut grid_size = 100;
    let mut interval_sec = 60;
    let mut output_dir: Option<PathBuf> = None;

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "-h" | "--help" => {
                print_help();
                return Ok(());
            }
            "--live" => {
                is_live = true;
            }
            "--scenario" => {
                is_live = false;
            }
            "--feed-url" if i + 1 < args.len() => {
                feed_url = args[i + 1].clone();
                i += 1;
            }
            "--mock-file" if i + 1 < args.len() => {
                mock_file = Some(PathBuf::from(&args[i + 1]));
                i += 1;
            }
            "--min-mag" if i + 1 < args.len() => {
                if let Ok(v) = args[i + 1].parse::<f64>() {
                    min_mag = v;
                }
                i += 1;
            }
            "--grid-size" if i + 1 < args.len() => {
                if let Ok(v) = args[i + 1].parse::<usize>() {
                    grid_size = v;
                }
                i += 1;
            }
            "--interval-sec" if i + 1 < args.len() => {
                if let Ok(v) = args[i + 1].parse::<u64>() {
                    interval_sec = v;
                }
                i += 1;
            }
            "--output-dir" if i + 1 < args.len() => {
                output_dir = Some(PathBuf::from(&args[i + 1]));
                i += 1;
            }
            _ => {}
        }
        i += 1;
    }

    let mut processor = EventProcessor::new(min_mag, grid_size, output_dir);

    // If local mock file specified, process it
    if let Some(ref path) = mock_file {
        info!("Processing events from local file: {:?}", path);
        let results = processor.process_local_file(path)?;
        info!("Processed {} events from mock file.", results.len());
        return Ok(());
    }

    // Live daemon streamer loop
    if is_live {
        info!(
            "Running in LIVE mode. Polling interval: {}s, Min Magnitude: M{:.1}, Grid: {}x{}",
            interval_sec, min_mag, grid_size, grid_size
        );

        loop {
            match processor.poll_usgs_feed(&feed_url).await {
                Ok(results) => {
                    if !results.is_empty() {
                        info!("Cycle complete: generated {} new ShakeMaps.", results.len());
                    }
                }
                Err(e) => {
                    error!("Feed poll error: {}", e);
                }
            }
            tokio::time::sleep(Duration::from_secs(interval_sec)).await;
        }
    }

    // Default mode: Historical Disaster Scenario Benchmark
    info!(
        "Running Scenario Mode: 2023 Kahramanmaraş M7.8 & Elbistan M7.6 (Grid: {}x{})",
        grid_size, grid_size
    );

    let m78 = event::SeismicEvent::kahramanmaras_2023();
    if let Some(res) = processor.process_event(&m78) {
        info!("-------------------------------------------------------");
        info!(
            "Event: {} (M{:.1}) - {}",
            res.event_id, res.magnitude, res.location_name
        );
        info!(
            "Computation Duration: {:.2} ms ({} nodes)",
            res.duration_ms, res.points_evaluated
        );
        info!("Peak Ground Acceleration (PGA): {:.3} g", res.max_pga_g);
        info!("Peak Ground Velocity (PGV): {:.1} cm/s", res.max_pgv_cms);
        info!("Max Instrumental MMI: {:.2}", res.max_mmi);
        info!(
            "Severe Impact Area (MMI >= VII): {:.1} km^2",
            res.severe_impact_area_km2
        );
        info!("Alert Level: {:?}", res.severity);
        if let Some(p) = res.output_geojson_path {
            info!("Saved ShakeMap GeoJSON to: {}", p);
        }
    }

    let m76 = event::SeismicEvent::elbistan_2023();
    if let Some(res) = processor.process_event(&m76) {
        info!("-------------------------------------------------------");
        info!(
            "Event: {} (M{:.1}) - {}",
            res.event_id, res.magnitude, res.location_name
        );
        info!(
            "Computation Duration: {:.2} ms ({} nodes)",
            res.duration_ms, res.points_evaluated
        );
        info!("Peak Ground Acceleration (PGA): {:.3} g", res.max_pga_g);
        info!("Max Instrumental MMI: {:.2}", res.max_mmi);
        info!("Alert Level: {:?}", res.severity);
    }

    info!("-------------------------------------------------------");
    info!("Scenario benchmarks completed successfully.");

    let m78 = event::SeismicEvent::kahramanmaras_2023();
    if let Some(res) = processor.process_event(&m78) {
        info!("-------------------------------------------------------");
        info!(
            "Event: {} (M{:.1}) - {}",
            res.event_id, res.magnitude, res.location_name
        );
        info!(
            "Computation Duration: {:.2} ms ({} nodes)",
            res.duration_ms, res.points_evaluated
        );
        info!("Peak Ground Acceleration (PGA): {:.3} g", res.max_pga_g);
        info!("Peak Ground Velocity (PGV): {:.1} cm/s", res.max_pgv_cms);
        info!("Max Instrumental MMI: {:.2}", res.max_mmi);
        info!(
            "Severe Impact Area (MMI >= VII): {:.1} km^2",
            res.severe_impact_area_km2
        );
        info!("Alert Level: {:?}", res.severity);
        if let Some(p) = res.output_geojson_path {
            info!("Saved ShakeMap GeoJSON to: {}", p);
        }
    }

    let m76 = event::SeismicEvent::elbistan_2023();
    if let Some(res) = processor.process_event(&m76) {
        info!("-------------------------------------------------------");
        info!(
            "Event: {} (M{:.1}) - {}",
            res.event_id, res.magnitude, res.location_name
        );
        info!(
            "Computation Duration: {:.2} ms ({} nodes)",
            res.duration_ms, res.points_evaluated
        );
        info!("Peak Ground Acceleration (PGA): {:.3} g", res.max_pga_g);
        info!("Max Instrumental MMI: {:.2}", res.max_mmi);
        info!("Alert Level: {:?}", res.severity);
    }

    info!("-------------------------------------------------------");
    info!("Scenario benchmarks completed successfully.");

    Ok(())
}
