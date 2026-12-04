"""Live Seismicity & Early Warning Engine.

Integrates real-time / live seismic feeds (Official T.C. AFAD API v2, EMSC SeismicPortal,
and USGS Regional FDSN GeoJSON, with fallback to cached AFAD snapshot and verified
Anatolian earthquakes) and computes instant basin impact:
- Epicentral distance via Haversine
- Theoretical P-wave and S-wave arrival travel times
- Estimated Peak Ground Acceleration (PGA) via Akkar, Sandıkkaya & Bommer (2014) GMPE
- Early Warning Alert Classification (CRITICAL, WARNING, ADVISORY, INFO)
"""

from __future__ import annotations

import contextlib
import json
import math
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ANTAKYA_BASIN_LAT = 36.202
ANTAKYA_BASIN_LON = 36.160
ISTANBUL_BASIN_LAT = 41.008
ISTANBUL_BASIN_LON = 28.978
ANTAKYA_VS30_MS = 220.0  # Average soft alluvium shear wave velocity
REAL_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "real"
USER_AGENT = "ZeminRisk-SeismicDigitalTwin/2.0"

_LIVE_CACHE_TTL_SEC = 60.0
_LIVE_CACHE: dict[tuple[float, float, float], tuple[float, list[dict[str, Any]]]] = {}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two geographic coordinates in km."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    a = max(0.0, min(1.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return r * c


def estimate_antakya_pga_akkar14(mw: float, r_epi_km: float, depth_km: float = 10.0) -> float:
    """Akkar, Sandıkkaya & Bommer (2014) GMPE for Antakya soft soil site (Vs30=220m/s).

    Computes reference rock PGA (Vs30=750 m/s) first and applies nonlinear soil
    amplification so results align with calibrated rock attenuation physics.
    """
    mw_clamped = max(4.0, min(8.5, mw))
    r_jb = max(0.1, r_epi_km)
    _ = depth_km  # Rjb formulation absorbs shallow crustal focal depth in a6
    c1 = 6.75
    a1 = 2.4563
    a2 = 0.4050 if mw_clamped <= c1 else 0.0520
    a3 = -0.0580
    a4 = -1.1440
    a5 = 0.1650
    a6 = 7.50
    b1 = -0.4200
    b2 = -0.1500

    f_mag = a1 + a2 * (mw_clamped - c1) + a3 * ((8.5 - mw_clamped) ** 2)
    f_dist = (a4 + a5 * (mw_clamped - c1)) * math.log(math.sqrt(r_jb**2 + a6**2))
    v_ref = 750.0
    pga_rock = math.exp(f_mag + f_dist)
    site_ratio = (pga_rock + 0.1) / 0.1
    f_site = b1 * math.log(ANTAKYA_VS30_MS / v_ref) + b2 * math.log(site_ratio)

    ln_val = f_mag + f_dist + f_site
    raw_pga_g = math.exp(ln_val)
    return max(0.001, min(3.0, round(raw_pga_g, 4)))


def classify_alert_level(expected_pga_g: float) -> tuple[str, str, str]:
    """Classify alert severity based on expected Antakya PGA."""
    if expected_pga_g >= 0.35:
        return "CRITICAL", "Ağır Şiddette Sarsıntı / Çökme Tehlikesi", "#ef4444"
    if expected_pga_g >= 0.15:
        return "WARNING", "Şiddetli Sarsıntı / Hasar Riski", "#f97316"
    if expected_pga_g >= 0.04:
        return "ADVISORY", "Hissedilebilir Sarsıntı / Panik Önleme", "#eab308"
    return "INFO", "Hafif / Hissedilmez Seviye", "#38bdf8"


def get_verified_anatolian_events() -> list[dict[str, Any]]:
    """Verified seismic events along the East Anatolian, Dead Sea, and Hellenic fault zones."""
    return [
        {
            "id": "trk-2023-0206-pazarcik",
            "title": "Mw 7.7 - Pazarcık, Kahramanmaraş",
            "magnitude": 7.7,
            "depth_km": 8.6,
            "latitude": 37.288,
            "longitude": 37.043,
            "time_iso": "2023-02-06T01:17:34Z",
            "source": "AFAD / KOERI / USGS",
            "region": "Doğu Anadolu Fay Zonu (DAFZ)",
        },
        {
            "id": "trk-2023-0206-elbistan",
            "title": "Mw 7.6 - Elbistan, Kahramanmaraş",
            "magnitude": 7.6,
            "depth_km": 7.0,
            "latitude": 38.089,
            "longitude": 37.239,
            "time_iso": "2023-02-06T10:24:49Z",
            "source": "AFAD / KOERI / USGS",
            "region": "Çardak Fayı / Sürgü",
        },
        {
            "id": "trk-2023-0220-defne",
            "title": "Mw 6.4 - Defne, Hatay",
            "magnitude": 6.4,
            "depth_km": 16.0,
            "latitude": 36.126,
            "longitude": 36.065,
            "time_iso": "2023-02-20T17:04:29Z",
            "source": "AFAD / KOERI / USGS",
            "region": "Antakya Fayı / Defne Graben",
        },
        {
            "id": "trk-2023-0220-samandag",
            "title": "Mw 5.8 - Samandağ, Hatay",
            "magnitude": 5.8,
            "depth_km": 7.0,
            "latitude": 36.095,
            "longitude": 35.945,
            "time_iso": "2023-02-20T17:07:34Z",
            "source": "AFAD / KOERI",
            "region": "Samandağ Açıkları / Akdeniz",
        },
        {
            "id": "trk-2024-1016-malatya",
            "title": "Mw 5.9 - Kale, Malatya",
            "magnitude": 5.9,
            "depth_km": 10.0,
            "latitude": 38.375,
            "longitude": 38.788,
            "time_iso": "2024-10-16T07:46:31Z",
            "source": "AFAD / KOERI",
            "region": "Pütürge Segmenti (DAFZ)",
        },
        {
            "id": "trk-2024-0418-tokat",
            "title": "Mw 5.6 - Sulusaray, Tokat",
            "magnitude": 5.6,
            "depth_km": 6.0,
            "latitude": 40.060,
            "longitude": 35.987,
            "time_iso": "2024-04-18T15:11:40Z",
            "source": "AFAD / KOERI",
            "region": "Buğdaylı Fayı",
        },
    ]


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str) and val.strip().lower() in ("", "null", "nan", "none"):
        return None
    try:
        out = float(val)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _parse_iso_epoch(ts: str) -> float | None:
    if not ts:
        return None
    try:
        norm = ts.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(norm)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.timestamp()
    except Exception:
        return None


def enrich_event_with_antakya_impact(
    event: dict[str, Any],
    target_lat: float = ANTAKYA_BASIN_LAT,
    target_lon: float = ANTAKYA_BASIN_LON,
) -> dict[str, Any]:
    """Calculate distance, wave travel times, and target basin PGA impact."""
    raw_r_km = haversine_km(
        target_lat,
        target_lon,
        float(event["latitude"]),
        float(event["longitude"]),
    )
    r_km = max(0.1, raw_r_km)
    depth_km = float(event.get("depth_km", 10.0))
    mw = float(event.get("magnitude", 5.0))

    # P-wave velocity ~6.0 km/s, S-wave velocity ~3.5 km/s
    t_p_sec = round(r_km / 6.0, 1)
    t_s_sec = round(r_km / 3.5, 1)
    warning_lead_time_sec = max(0.0, round(t_s_sec - 3.0, 1))  # 3s processing window

    pga_g = estimate_antakya_pga_akkar14(mw, r_km, depth_km)
    alert_level, alert_desc, alert_color = classify_alert_level(pga_g)

    # Approximate Modified Mercalli Intensity (Wald et al. 1999)
    if pga_g < 0.01:
        mmi = "II - III"
    elif pga_g < 0.04:
        mmi = "IV - V"
    elif pga_g < 0.15:
        mmi = "VI - VII"
    elif pga_g < 0.35:
        mmi = "VIII"
    elif pga_g < 0.70:
        mmi = "IX"
    else:
        mmi = "X+"

    return {
        "id": event["id"],
        "title": event["title"],
        "magnitude": mw,
        "depth_km": depth_km,
        "latitude": float(event["latitude"]),
        "longitude": float(event["longitude"]),
        "time_iso": event["time_iso"],
        "source": event.get("source", "Seismic Catalog"),
        "region": event.get("region", "Türkiye / Doğu Akdeniz"),
        "distance_to_antakya_km": max(0.1, round(r_km, 1)),
        "travel_time_p_sec": t_p_sec,
        "travel_time_s_sec": t_s_sec,
        "early_warning_lead_time_sec": warning_lead_time_sec,
        "expected_antakya_pga_g": pga_g,
        "expected_mmi": mmi,
        "alert_level": alert_level,
        "alert_description": alert_desc,
        "alert_color": alert_color,
    }


def _http_json(url: str, timeout: float) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        if response.status != 200:
            return None
        return json.loads(response.read().decode("utf-8"))


def _fetch_afad_events(timeout_seconds: float, min_magnitude: float) -> list[dict[str, Any]]:
    now = datetime.now(tz=UTC)
    start = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S")
    end = (now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S")
    url = (
        "https://deprem.afad.gov.tr/apiv2/event/filter?"
        f"start={urllib.parse.quote(start)}&end={urllib.parse.quote(end)}"
        f"&minmag={min_magnitude:.1f}&limit=35&format=json"
    )
    out: list[dict[str, Any]] = []
    try:
        raw_rows = _http_json(url, timeout=timeout_seconds)
        if not isinstance(raw_rows, list):
            return out
        for row in raw_rows:
            mag = _safe_float(row.get("magnitude"))
            lat = _safe_float(row.get("latitude"))
            lon = _safe_float(row.get("longitude"))
            if mag is None or lat is None or lon is None:
                continue
            depth = abs(_safe_float(row.get("depth")) or 10.0)
            loc = str(row.get("location") or "Türkiye")
            ev_date = str(row.get("date") or now.isoformat())
            if not ev_date.endswith("Z") and "+" not in ev_date:
                ev_date = f"{ev_date}Z"
            out.append(
                {
                    "id": f"afad-{row.get('eventID', len(out))}",
                    "title": f"M {mag:.1f} - {loc}",
                    "magnitude": mag,
                    "depth_km": round(depth, 1),
                    "latitude": lat,
                    "longitude": lon,
                    "time_iso": ev_date,
                    "source": "T.C. AFAD Canlı Deprem Ağı",
                    "region": f"{row.get('province', '')} {row.get('district', '')}".strip() or loc,
                    "_priority": 0,
                }
            )
    except Exception:
        pass
    return out


def _fetch_emsc_events(timeout_seconds: float, min_magnitude: float) -> list[dict[str, Any]]:
    url = (
        "https://www.seismicportal.eu/fdsnws/event/1/query?"
        f"limit=25&minlat=34.0&maxlat=43.0&minlon=25.0&maxlon=46.0"
        f"&minmag={min_magnitude:.1f}&format=json"
    )
    out: list[dict[str, Any]] = []
    try:
        raw_data = _http_json(url, timeout=timeout_seconds)
        if not isinstance(raw_data, dict):
            return out
        for feat in raw_data.get("features", []):
            props = feat.get("properties", {})
            coords = (feat.get("geometry") or {}).get("coordinates", [])
            mag = _safe_float(props.get("mag"))
            if mag is None or len(coords) < 2:
                continue
            lon = _safe_float(coords[0])
            lat = _safe_float(coords[1])
            if lon is None or lat is None:
                continue
            depth = abs((_safe_float(coords[2]) if len(coords) > 2 else 10.0) or 10.0)
            region = str(props.get("flynn_region") or "Doğu Akdeniz / Anadolu").title()
            time_iso = str(props.get("time") or datetime.now(tz=UTC).isoformat())
            out.append(
                {
                    "id": f"emsc-{feat.get('id', len(out))}",
                    "title": f"M {mag:.1f} - {region}",
                    "magnitude": mag,
                    "depth_km": round(depth, 1),
                    "latitude": lat,
                    "longitude": lon,
                    "time_iso": time_iso,
                    "source": "EMSC / Euro-Med Sismoloji",
                    "region": region,
                    "_priority": 1,
                }
            )
    except Exception:
        pass
    return out


def _fetch_usgs_regional_events(
    timeout_seconds: float,
    min_magnitude: float,
) -> list[dict[str, Any]]:
    mag_q = max(3.5, min_magnitude)
    url = (
        "https://earthquake.usgs.gov/fdsnws/event/1/query?"
        f"format=geojson&minlatitude=34.0&maxlatitude=43.0&minlongitude=25.0&maxlongitude=46.0"
        f"&minmagnitude={mag_q:.1f}&limit=20&orderby=time"
    )
    out: list[dict[str, Any]] = []
    try:
        raw_data = _http_json(url, timeout=timeout_seconds)
        if not isinstance(raw_data, dict):
            return out
        for feat in raw_data.get("features", []):
            props = feat.get("properties", {})
            coords = (feat.get("geometry") or {}).get("coordinates", [])
            mag = _safe_float(props.get("mag"))
            if mag is None or len(coords) < 2:
                continue
            lon = _safe_float(coords[0])
            lat = _safe_float(coords[1])
            if lon is None or lat is None:
                continue
            depth = abs((_safe_float(coords[2]) if len(coords) > 2 else 10.0) or 10.0)
            epoch_ms = props.get("time", 0)
            iso_time = datetime.fromtimestamp(float(epoch_ms) / 1000.0, tz=UTC).isoformat()
            out.append(
                {
                    "id": str(feat.get("id", f"usgs-{epoch_ms}")),
                    "title": str(props.get("title") or f"M {mag:.1f} - Türkiye Bölgesi"),
                    "magnitude": mag,
                    "depth_km": round(depth, 1),
                    "latitude": lat,
                    "longitude": lon,
                    "time_iso": iso_time,
                    "source": "USGS Regional Feed",
                    "region": str(props.get("place") or "Anadolu / Doğu Akdeniz"),
                    "_priority": 2,
                }
            )
    except Exception:
        pass
    return out


def _deduplicate_events(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge duplicate earthquakes detected by AFAD/EMSC/USGS within 90s and 35 km."""
    ordered = sorted(
        candidates,
        key=lambda e: (int(e.get("_priority", 9)), -float(e.get("magnitude", 0.0))),
    )
    kept: list[dict[str, Any]] = []
    for cand in ordered:
        t_cand = _parse_iso_epoch(str(cand.get("time_iso", "")))
        is_dup = False
        for existing in kept:
            t_ex = _parse_iso_epoch(str(existing.get("time_iso", "")))
            if t_cand is not None and t_ex is not None and abs(t_cand - t_ex) > 90.0:
                continue
            dist_km = haversine_km(
                float(cand["latitude"]),
                float(cand["longitude"]),
                float(existing["latitude"]),
                float(existing["longitude"]),
            )
            if dist_km <= 35.0:
                is_dup = True
                break
        if not is_dup:
            cleaned = {k: v for k, v in cand.items() if k != "_priority"}
            kept.append(cleaned)
    return kept


def _load_afad_snapshot_cache(min_magnitude: float) -> list[dict[str, Any]]:
    cache_path = REAL_DATA_DIR / "afad_live_cache.json"
    if not cache_path.exists():
        return []
    try:
        with open(cache_path, encoding="utf-8") as f:
            payload = json.load(f)
        out: list[dict[str, Any]] = []
        for ev in payload.get("events", []):
            if float(ev.get("magnitude", 0.0)) >= min_magnitude:
                out.append(ev)
        return out
    except Exception:
        return []


def fetch_live_or_catalog_events(
    timeout_seconds: float = 3.5,
    min_magnitude: float = 3.0,
    target_lat: float = ANTAKYA_BASIN_LAT,
    target_lon: float = ANTAKYA_BASIN_LON,
    region: str = "antakya",
) -> list[dict[str, Any]]:
    """Fetch regional live M3.0+ Turkish earthquakes from AFAD v2, EMSC, and USGS feeds."""
    if (
        region.strip().lower() == "istanbul"
        and target_lat == ANTAKYA_BASIN_LAT
        and target_lon == ANTAKYA_BASIN_LON
    ):
        target_lat, target_lon = ISTANBUL_BASIN_LAT, ISTANBUL_BASIN_LON
    cache_key = (round(min_magnitude, 1), round(target_lat, 2), round(target_lon, 2))
    now_mono = time.monotonic()
    cached = _LIVE_CACHE.get(cache_key)
    if cached is not None and (now_mono - cached[0]) <= _LIVE_CACHE_TTL_SEC:
        return cached[1]

    raw_candidates: list[dict[str, Any]] = []
    if timeout_seconds >= 0.2:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_afad = pool.submit(_fetch_afad_events, timeout_seconds, min_magnitude)
            f_emsc = pool.submit(_fetch_emsc_events, timeout_seconds, min_magnitude)
            f_usgs = pool.submit(_fetch_usgs_regional_events, timeout_seconds, min_magnitude)
            for fut in (f_afad, f_emsc, f_usgs):
                with contextlib.suppress(Exception):
                    raw_candidates.extend(fut.result(timeout=timeout_seconds + 0.5))

    unique_raw = _deduplicate_events(raw_candidates) if raw_candidates else []
    if not unique_raw:
        unique_raw = _load_afad_snapshot_cache(min_magnitude)
    if not unique_raw:
        unique_raw = [
            ev
            for ev in get_verified_anatolian_events()
            if float(ev.get("magnitude", 0.0)) >= min_magnitude
        ] or get_verified_anatolian_events()

    events = [
        enrich_event_with_antakya_impact(ev, target_lat=target_lat, target_lon=target_lon)
        for ev in unique_raw
    ]
    events.sort(
        key=lambda x: (x["time_iso"], x["magnitude"], x["expected_antakya_pga_g"]),
        reverse=True,
    )
    _LIVE_CACHE[cache_key] = (now_mono, events)
    return events
