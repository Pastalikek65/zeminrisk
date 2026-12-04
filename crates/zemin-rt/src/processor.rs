//! Event Processor and Real-time GeoJSON ShakeMap Streamer.

use crate::event::SeismicEvent;
use log::info;
use serde::{Deserialize, Serialize};
use std::collections::{HashSet, VecDeque};
use std::path::{Path, PathBuf};
use std::time::Instant;
use zemin_core::{
    BoundingBox, EarthquakeSource, FaultMechanism, FaultRupture, GmpeModel, ShakeMapRaster,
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
    pub depth_km: f64,
    pub lat: f64,
    pub lon: f64,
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

        // Coordinate-aware finite-fault rupture for M >= 6.5 events, point source otherwise
        let rupture = FaultRupture::select_for_event(
            event.magnitude,
            event.lat,
            event.lon,
            event.magnitude >= 6.5,
        );
        let raster = ShakeMapRaster::compute_with_rupture(
            &source,
            &rupture,
            &bbox,
            self.grid_size,
            self.grid_size,
            360.0,
            GmpeModel::AkkarBommer2014,
        );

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
            depth_km: event.depth_km,
            lat: event.lat,
            lon: event.lon,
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
        Ok(self.process_events_batch(events))
    }

    /// Ingest from official T.C. AFAD Earthquake API v2 JSON array feed.
    pub async fn poll_afad_feed(&mut self, feed_url: &str) -> anyhow::Result<Vec<ProcessResult>> {
        info!("Fetching live T.C. AFAD seismic feed from: {}", feed_url);
        let resp = reqwest::get(feed_url).await?;
        if !resp.status().is_success() {
            anyhow::bail!("HTTP status error from AFAD feed: {}", resp.status());
        }
        let body = resp.text().await?;
        let events = crate::event::SeismicEvent::from_afad_json(&body)?;
        Ok(self.process_events_batch(events))
    }

    fn process_events_batch(&mut self, events: Vec<SeismicEvent>) -> Vec<ProcessResult> {
        let mut results = Vec::new();
        for ev in events {
            if let Some(res) = self.process_event(&ev) {
                info!(
                    "Processed {} (M{:.1}) in {:.2}ms: Max PGA={:.3}g, Max MMI={:.1}, Severity={:?}",
                    res.event_id,
                    res.magnitude,
                    res.duration_ms,
                    res.max_pga_g,
                    res.max_mmi,
                    res.severity
                );
                results.push(res);
            }
        }
        results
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

/// Build JSON payload matching FastAPI `POST /api/v1/realtime/ingest-event` (`RealtimeEventRequest`).
pub fn build_webhook_payload(res: &ProcessResult, event: &SeismicEvent) -> serde_json::Value {
    serde_json::json!({
        "event_id": res.event_id,
        "magnitude": res.magnitude,
        "lat": event.lat,
        "lon": event.lon,
        "depth_km": event.depth_km,
        "location_name": res.location_name,
        "max_pga_g": res.max_pga_g,
        "max_mmi": res.max_mmi,
        "severity": format!("{:?}", res.severity),
        "trigger_city_assess": res.magnitude >= 5.5,
    })
}

/// Build JSON webhook payload directly from `ProcessResult` metadata.
pub fn build_webhook_payload_from_result(res: &ProcessResult) -> serde_json::Value {
    serde_json::json!({
        "event_id": res.event_id,
        "magnitude": res.magnitude,
        "lat": res.lat,
        "lon": res.lon,
        "depth_km": res.depth_km,
        "location_name": res.location_name,
        "max_pga_g": res.max_pga_g,
        "max_mmi": res.max_mmi,
        "severity": format!("{:?}", res.severity),
        "trigger_city_assess": res.magnitude >= 5.5,
    })
}

/// Queued webhook payload tracking retry attempts across transient failures.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PendingWebhook {
    pub event_id: String,
    pub payload: serde_json::Value,
    pub attempts: usize,
    pub last_error: Option<String>,
}

/// Bounded retry queue for real-time webhook deliveries with dead-letter fallback.
#[derive(Debug, Clone)]
pub struct WebhookDeliveryQueue {
    max_attempts: usize,
    pending: VecDeque<PendingWebhook>,
    delivered_count: usize,
    dead_letters: Vec<PendingWebhook>,
}

impl WebhookDeliveryQueue {
    pub fn new(max_attempts: usize) -> Self {
        Self {
            max_attempts: max_attempts.max(1),
            pending: VecDeque::new(),
            delivered_count: 0,
            dead_letters: Vec::new(),
        }
    }

    pub fn enqueue(&mut self, event_id: impl Into<String>, payload: serde_json::Value) {
        self.pending.push_back(PendingWebhook {
            event_id: event_id.into(),
            payload,
            attempts: 0,
            last_error: None,
        });
    }

    pub fn pending_count(&self) -> usize {
        self.pending.len()
    }

    pub fn delivered_count(&self) -> usize {
        self.delivered_count
    }

    pub fn dead_letter_count(&self) -> usize {
        self.dead_letters.len()
    }

    pub fn dead_letters(&self) -> &[PendingWebhook] {
        &self.dead_letters
    }

    /// Attempt one pass over currently queued items using a synchronous sender.
    /// Failed items remain queued until `max_attempts` is exhausted, then move to `dead_letters`.
    #[cfg(test)]
    pub fn flush_with_sync<F>(&mut self, mut sender: F) -> usize
    where
        F: FnMut(&PendingWebhook) -> anyhow::Result<u16>,
    {
        let n = self.pending.len();
        let mut delivered_now = 0;
        for _ in 0..n {
            let Some(mut item) = self.pending.pop_front() else {
                break;
            };
            item.attempts += 1;
            match sender(&item) {
                Ok(_) => {
                    self.delivered_count += 1;
                    delivered_now += 1;
                }
                Err(err) => {
                    item.last_error = Some(err.to_string());
                    if item.attempts >= self.max_attempts {
                        self.dead_letters.push(item);
                    } else {
                        self.pending.push_back(item);
                    }
                }
            }
        }
        delivered_now
    }

    /// Async delivery pass matching `post_event_webhook`.
    pub async fn flush_with<F, Fut>(&mut self, mut sender: F) -> usize
    where
        F: FnMut(PendingWebhook) -> Fut,
        Fut: std::future::Future<Output = anyhow::Result<u16>>,
    {
        let n = self.pending.len();
        let mut delivered_now = 0;
        for _ in 0..n {
            let Some(mut item) = self.pending.pop_front() else {
                break;
            };
            item.attempts += 1;
            match sender(item.clone()).await {
                Ok(_) => {
                    self.delivered_count += 1;
                    delivered_now += 1;
                }
                Err(err) => {
                    item.last_error = Some(err.to_string());
                    if item.attempts >= self.max_attempts {
                        self.dead_letters.push(item);
                    } else {
                        self.pending.push_back(item);
                    }
                }
            }
        }
        delivered_now
    }
}

/// Dispatch real-time ShakeMap alert JSON via HTTP POST to ZeminRisk FastAPI webhook,
/// including `X-API-Key` when `api_key` is configured.
pub async fn post_event_webhook(
    webhook_url: &str,
    payload: &serde_json::Value,
    api_key: Option<&str>,
) -> anyhow::Result<u16> {
    let client = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(10))
        .build()?;
    let mut req = client.post(webhook_url).json(payload);
    if let Some(key) = api_key.map(str::trim).filter(|k| !k.is_empty()) {
        req = req.header("X-API-Key", key);
    }
    let resp = req.send().await?;
    let status = resp.status();
    if !status.is_success() {
        anyhow::bail!("Webhook endpoint {webhook_url} returned HTTP {status}");
    }
    Ok(status.as_u16())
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
        assert!(res.max_pga_g > 0.35);
        assert!(res.max_mmi >= 7.5);
        assert!(matches!(
            res.severity,
            AlertSeverity::Severe | AlertSeverity::Catastrophic
        ));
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

    #[test]
    fn test_build_webhook_payload_schema() {
        let ev = SeismicEvent::kahramanmaras_2023();
        let mut processor = EventProcessor::new(5.0, 30, None);
        let res = processor.process_event(&ev).expect("should process");
        let payload = build_webhook_payload(&res, &ev);
        assert_eq!(payload["event_id"], "TURKEY_20230206_M78");
        assert!(payload["max_pga_g"].as_f64().unwrap_or(0.0) > 0.35);
        assert_eq!(payload["trigger_city_assess"], true);
        let from_res = build_webhook_payload_from_result(&res);
        assert_eq!(from_res["lat"], payload["lat"]);
        assert_eq!(from_res["lon"], payload["lon"]);
    }

    #[test]
    fn test_webhook_retry_delivers_after_transient_failure() {
        let mut queue = WebhookDeliveryQueue::new(3);
        queue.enqueue(
            "ev_retry_ok",
            serde_json::json!({"event_id": "ev_retry_ok"}),
        );
        queue.enqueue("ev_dead", serde_json::json!({"event_id": "ev_dead"}));

        let mut ok_calls = 0usize;
        // Pass 1: both fail transiently
        let d1 = queue.flush_with_sync(|item| {
            if item.event_id == "ev_retry_ok" {
                ok_calls += 1;
            }
            anyhow::bail!("simulated HTTP 503 timeout")
        });
        assert_eq!(d1, 0);
        assert_eq!(queue.pending_count(), 2);
        assert_eq!(queue.dead_letter_count(), 0);

        // Pass 2: ev_retry_ok recovers and delivers; ev_dead fails again
        let d2 = queue.flush_with_sync(|item| {
            if item.event_id == "ev_retry_ok" {
                ok_calls += 1;
                Ok(200)
            } else {
                anyhow::bail!("still unreachable")
            }
        });
        assert_eq!(d2, 1);
        assert_eq!(ok_calls, 2);
        assert_eq!(queue.delivered_count(), 1);
        assert_eq!(queue.pending_count(), 1);

        // Pass 3: ev_dead exhausts max_attempts=3 and moves to dead_letters
        let d3 = queue.flush_with_sync(|_| anyhow::bail!("permanent failure"));
        assert_eq!(d3, 0);
        assert_eq!(queue.pending_count(), 0);
        assert_eq!(queue.dead_letter_count(), 1);
        assert_eq!(queue.dead_letters()[0].event_id, "ev_dead");
        assert_eq!(queue.dead_letters()[0].attempts, 3);
    }

    #[tokio::test]
    async fn test_webhook_http_wire_auth_and_retry_recovery() {
        use std::sync::{
            atomic::{AtomicUsize, Ordering},
            Arc,
        };
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        use tokio::net::TcpListener;

        let listener = TcpListener::bind("127.0.0.1:0")
            .await
            .expect("bind loopback listener");
        let addr = listener.local_addr().expect("listener addr");
        let expected_key = "zemin-rt-wire-secret";
        let authed_attempts = Arc::new(AtomicUsize::new(0));
        let authed_attempts_srv = Arc::clone(&authed_attempts);

        let server = tokio::spawn(async move {
            // Serve 3 requests:
            // 1) unauthenticated -> 401
            // 2) authenticated attempt 1 -> 503 transient failure
            // 3) authenticated attempt 2 -> 200 OK
            for _ in 0..3 {
                let (mut sock, _) = listener.accept().await.expect("accept conn");
                let mut buf = vec![0u8; 4096];
                let n = sock.read(&mut buf).await.expect("read http req");
                let raw = String::from_utf8_lossy(&buf[..n]).to_string();
                let lower = raw.to_ascii_lowercase();
                let has_key = lower.contains(&format!("x-api-key: {expected_key}"));

                let (status_line, body) = if !has_key {
                    (
                        "HTTP/1.1 401 Unauthorized",
                        r#"{"detail":"Invalid API key"}"#,
                    )
                } else {
                    let hit = authed_attempts_srv.fetch_add(1, Ordering::SeqCst) + 1;
                    if hit == 1 {
                        ("HTTP/1.1 503 Service Unavailable", r#"{"detail":"busy"}"#)
                    } else {
                        assert!(
                            raw.contains("WIRE_EVENT_001"),
                            "expected event_id in body: {raw}"
                        );
                        ("HTTP/1.1 200 OK", r#"{"status":"accepted"}"#)
                    }
                };
                let resp = format!(
                    "{status_line}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                sock.write_all(resp.as_bytes()).await.expect("write resp");
                let _ = sock.shutdown().await;
            }
        });

        let url = format!("http://{addr}/api/v1/realtime/ingest-event");
        let payload = serde_json::json!({
            "event_id": "WIRE_EVENT_001",
            "magnitude": 6.4,
            "lat": 36.20,
            "lon": 36.16,
            "depth_km": 10.0,
            "location_name": "Antakya Loopback"
        });

        // 1) Missing API key fails with HTTP 401
        let unauth_err = post_event_webhook(&url, &payload, None)
            .await
            .expect_err("unauthenticated request must fail");
        assert!(unauth_err.to_string().contains("401"));

        // 2) Authenticated queue pass 1 gets 503 -> stays pending; pass 2 gets 200 -> delivered
        let mut queue = WebhookDeliveryQueue::new(3);
        queue.enqueue("WIRE_EVENT_001", payload);

        let d1 = queue
            .flush_with(|item| {
                let target = url.clone();
                async move { post_event_webhook(&target, &item.payload, Some(expected_key)).await }
            })
            .await;
        assert_eq!(d1, 0);
        assert_eq!(queue.pending_count(), 1);
        assert_eq!(queue.dead_letter_count(), 0);

        let d2 = queue
            .flush_with(|item| {
                let target = url.clone();
                async move { post_event_webhook(&target, &item.payload, Some(expected_key)).await }
            })
            .await;
        assert_eq!(d2, 1);
        assert_eq!(queue.delivered_count(), 1);
        assert_eq!(queue.pending_count(), 0);
        assert_eq!(queue.dead_letter_count(), 0);
        assert_eq!(authed_attempts.load(Ordering::SeqCst), 2);

        server.await.expect("loopback server finished cleanly");
    }
}
