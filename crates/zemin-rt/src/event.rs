//! Seismic Event Model and USGS / AFAD Feed Parsing.

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct SeismicEvent {
    pub id: String,
    pub event_time: String,
    pub magnitude: f64,
    pub depth_km: f64,
    pub lat: f64,
    pub lon: f64,
    pub location_name: String,
    pub strike_slip: bool,
}

impl SeismicEvent {
    #[allow(dead_code, clippy::too_many_arguments)]
    pub fn new(
        id: impl Into<String>,
        event_time: impl Into<String>,
        magnitude: f64,
        depth_km: f64,
        lat: f64,
        lon: f64,
        location_name: impl Into<String>,
        strike_slip: bool,
    ) -> Self {
        Self {
            id: id.into(),
            event_time: event_time.into(),
            magnitude,
            depth_km,
            lat,
            lon,
            location_name: location_name.into(),
            strike_slip,
        }
    }

    /// Historical M7.8 Pazarcık (Kahramanmaraş) mainshock on 2023-02-06.
    pub fn kahramanmaras_2023() -> Self {
        Self {
            id: "TURKEY_20230206_M78".to_string(),
            event_time: "2023-02-06T01:17:34Z".to_string(),
            magnitude: 7.8,
            depth_km: 10.0,
            lat: 37.174,
            lon: 37.085,
            location_name: "Pazarcık, Kahramanmaraş, Türkiye".to_string(),
            strike_slip: true,
        }
    }

    /// Historical M7.6 Elbistan (Ekinözü) second major shock on 2023-02-06.
    pub fn elbistan_2023() -> Self {
        Self {
            id: "TURKEY_20230206_M76".to_string(),
            event_time: "2023-02-06T10:24:49Z".to_string(),
            magnitude: 7.6,
            depth_km: 7.0,
            lat: 38.089,
            lon: 37.239,
            location_name: "Ekinözü / Elbistan, Kahramanmaraş, Türkiye".to_string(),
            strike_slip: true,
        }
    }

    /// Wells & Coppersmith (1994) empirical subsurface rupture length (km).
    pub fn estimated_rupture_length_km(&self) -> f64 {
        // log10(RLD) = -2.57 + 0.62 * M
        let log_len = -2.57 + 0.62 * self.magnitude;
        10.0_f64.powf(log_len).max(0.5)
    }
}

// Low-level USGS GeoJSON structures
#[derive(Deserialize)]
struct UsgsFeatureCollection {
    features: Vec<UsgsFeature>,
}

#[derive(Deserialize)]
struct UsgsFeature {
    id: String,
    properties: UsgsProperties,
    geometry: UsgsGeometry,
}

#[derive(Deserialize)]
struct UsgsProperties {
    mag: Option<f64>,
    place: Option<String>,
    time: Option<i64>,
}

#[derive(Deserialize)]
struct UsgsGeometry {
    coordinates: Vec<f64>, // [lon, lat, depth]
}

/// Parse standard USGS GeoJSON feed into normalized `SeismicEvent` items.
pub fn parse_usgs_feed(json_str: &str) -> anyhow::Result<Vec<SeismicEvent>> {
    let feed: UsgsFeatureCollection = serde_json::from_str(json_str)?;
    let mut events = Vec::with_capacity(feed.features.len());

    for f in feed.features {
        let mag = match f.properties.mag {
            Some(m) if m.is_finite() => m,
            _ => continue,
        };

        if f.geometry.coordinates.len() < 2 {
            continue;
        }

        let lon = f.geometry.coordinates[0];
        let lat = f.geometry.coordinates[1];
        let depth_km = if f.geometry.coordinates.len() >= 3 {
            f.geometry.coordinates[2].abs().max(1.0)
        } else {
            10.0
        };

        let place = f
            .properties
            .place
            .unwrap_or_else(|| "Unknown Location".to_string());

        let event_time = if let Some(epoch_ms) = f.properties.time {
            chrono::DateTime::from_timestamp_millis(epoch_ms)
                .map(|dt| dt.to_rfc3339())
                .unwrap_or_else(|| chrono::Utc::now().to_rfc3339())
        } else {
            chrono::Utc::now().to_rfc3339()
        };

        // Determine strike-slip mechanism if in Anatolian fault zones
        let strike_slip = (35.0..=42.0).contains(&lat) && (26.0..=44.0).contains(&lon);

        events.push(SeismicEvent {
            id: f.id,
            event_time,
            magnitude: mag,
            depth_km,
            lat,
            lon,
            location_name: place,
            strike_slip,
        });
    }

    Ok(events)
}

#[derive(Deserialize)]
struct AfadEventRaw {
    #[serde(rename = "eventID")]
    event_id: serde_json::Value,
    magnitude: serde_json::Value,
    latitude: serde_json::Value,
    longitude: serde_json::Value,
    depth: Option<serde_json::Value>,
    location: Option<String>,
    date: Option<String>,
}

fn json_val_to_f64(v: &serde_json::Value) -> Option<f64> {
    match v {
        serde_json::Value::Number(n) => n.as_f64(),
        serde_json::Value::String(s) => s.trim().parse::<f64>().ok(),
        _ => None,
    }
}

impl SeismicEvent {
    /// Parse official T.C. AFAD Earthquake API v2 JSON array into normalized `SeismicEvent` records.
    pub fn from_afad_json(raw: &str) -> anyhow::Result<Vec<Self>> {
        let rows: Vec<AfadEventRaw> = serde_json::from_str(raw)?;
        let mut events = Vec::with_capacity(rows.len());

        for r in rows {
            let mag = match json_val_to_f64(&r.magnitude) {
                Some(m) if m.is_finite() => m,
                _ => continue,
            };
            let lat = match json_val_to_f64(&r.latitude) {
                Some(v) if v.is_finite() => v,
                _ => continue,
            };
            let lon = match json_val_to_f64(&r.longitude) {
                Some(v) if v.is_finite() => v,
                _ => continue,
            };
            let depth_km = r
                .depth
                .as_ref()
                .and_then(json_val_to_f64)
                .filter(|d| d.is_finite())
                .map(|d| d.abs().max(1.0))
                .unwrap_or(10.0);

            let id_str = match r.event_id {
                serde_json::Value::String(s) => format!("AFAD_{s}"),
                serde_json::Value::Number(n) => format!("AFAD_{n}"),
                other => format!("AFAD_{other}"),
            };

            let location_name = r.location.unwrap_or_else(|| "Türkiye / AFAD".to_string());
            let event_time = r
                .date
                .map(|d| if d.ends_with('Z') { d } else { format!("{d}Z") })
                .unwrap_or_else(|| chrono::Utc::now().to_rfc3339());

            let strike_slip = (35.0..=42.5).contains(&lat) && (25.5..=45.0).contains(&lon);

            events.push(Self {
                id: id_str,
                event_time,
                magnitude: mag,
                depth_km,
                lat,
                lon,
                location_name,
                strike_slip,
            });
        }

        Ok(events)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_usgs_feed() {
        let sample_json = r#"{
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "id": "us7000abcd",
                    "properties": {
                        "mag": 6.8,
                        "place": "28 km SE of Malatya, Turkey",
                        "time": 1675646254000
                    },
                    "geometry": {
                        "type": "Point",
                        "coordinates": [38.35, 38.25, 10.0]
                    }
                }
            ]
        }"#;

        let events = parse_usgs_feed(sample_json).expect("failed to parse USGS feed");
        assert_eq!(events.len(), 1);
        let ev = &events[0];
        assert_eq!(ev.id, "us7000abcd");
        assert_eq!(ev.magnitude, 6.8);
        assert_eq!(ev.depth_km, 10.0);
        assert_eq!(ev.lon, 38.35);
        assert_eq!(ev.lat, 38.25);
        assert!(ev.strike_slip);
    }

    #[test]
    fn test_rupture_length_scaling() {
        let ev = SeismicEvent::kahramanmaras_2023();
        let rld = ev.estimated_rupture_length_km();
        // Wells & Coppersmith M7.8 yields ~184 km rupture
        assert!(rld > 120.0 && rld < 250.0);
    }

    #[test]
    fn test_parse_afad_json() {
        let sample_afad = r#"[
            {
                "eventID": "734442",
                "location": "Van Gölü - Gevaş (Van)",
                "latitude": "38.48533",
                "longitude": "42.93383",
                "depth": "13.61",
                "type": "MW",
                "magnitude": "4.3",
                "date": "2026-11-17T15:57:45"
            }
        ]"#;
        let events = SeismicEvent::from_afad_json(sample_afad).expect("failed to parse AFAD JSON");
        assert_eq!(events.len(), 1);
        assert_eq!(events[0].id, "AFAD_734442");
        assert!((events[0].magnitude - 4.3).abs() < 1e-6);
        assert!((events[0].lat - 38.48533).abs() < 1e-5);
        assert!(events[0].strike_slip);
    }
}
