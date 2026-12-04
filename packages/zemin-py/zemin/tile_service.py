"""High-scale city vector tile (MVT v2 / PMTiles v3), DuckDB SQL query, and Arrow IPC service.

Connects Python FastAPI endpoints to the geometry-risk decoupled Rust `zemin_core.tiles`
engine, serving 100% of Antakya (127,494 buildings) and Istanbul (1,336,590 buildings)
without 500/2000 GeoJSON truncation.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.ipc as pa_ipc
import zemin_core  # type: ignore[import-untyped]
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer as PMTilesWriter

from zemin.ops_pipeline import PROD_DATA_DIR

RegionName = str

_TYPOLOGY_LABELS: dict[str, str] = {
    "CR_LFINF_CDL_H1-3": "Düşük Süneklik B/A Çerçeve (1-3 Kat)",
    "CR_LFINF_CDL_H4-7": "Düşük Süneklik B/A Çerçeve (4-7 Kat)",
    "CR_LFINF_CDL_H8+": "Düşük Süneklik B/A Çerçeve (8+ Kat)",
    "CR_LFINF_CDM_H1-3": "Orta Süneklik B/A Çerçeve (1-3 Kat)",
    "CR_LFINF_CDM_H4-7": "Orta Süneklik B/A Çerçeve (4-7 Kat)",
    "CR_LDUAL_CDH_H1-3": "Yüksek Süneklik B/A Perde-Çerçeve (1-3 Kat)",
    "CR_LDUAL_CDH_H4-7": "Yüksek Süneklik B/A Perde-Çerçeve (4-7 Kat)",
    "CR_LDUAL_CDH_H8+": "Yüksek Süneklik B/A Perde-Çerçeve (8+ Kat)",
    "CR_LDUAL_CDM_H8+": "Orta Süneklik B/A Perde-Çerçeve (8+ Kat)",
    "MUR_LWAL_CDN_H1-2": "Yığma Yapı (1-2 Kat)",
    "MUR_LWAL_CDL_H3-4": "Yığma Yapı (3-4 Kat)",
    "S_LFM_CDM_H1-3": "Çelik Çerçeve (1-3 Kat)",
    "S_LFM_CDH_H4+": "Çelik Çerçeve (4+ Kat)",
    "W_LFM_CDL_H1-2": "Ahşap Çerçeve (1-2 Kat)",
    "RC_PRE_2000": "2000 Öncesi Betonarme Çerçeve",
    "RC_POST_2000": "Modern Betonarme Çerçeve",
    "URM": "Yığma Yapı",
    "STEEL": "Çelik Taşıyıcı Sistem",
}

_DAMAGE_GRADE_LABELS: tuple[str, ...] = (
    "D0_None",
    "D1_Slight",
    "D2_Moderate",
    "D3_Extensive",
    "D4_Collapse",
)

_GRADE_FROM_LABEL: dict[str, int] = {lbl: idx for idx, lbl in enumerate(_DAMAGE_GRADE_LABELS)}


@dataclass
class _RegionDuckDbState:
    lock: threading.Lock = field(default_factory=threading.Lock)
    conn: duckdb.DuckDBPyConnection | None = None
    parquet_path: str = ""
    total_buildings: int = 0
    active_scenario_id: str = ""


_REGION_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
MAX_CACHED_SCENARIOS = 32

_REGION_STATES: dict[str, _RegionDuckDbState] = {}
_SCENARIO_SUMMARIES: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
_LAST_SCENARIO_BY_REGION: dict[str, dict[str, Any]] = {}
_GLOBAL_STATE_LOCK = threading.Lock()


def _normalize_region(region: str) -> str:
    reg = region.strip().lower()
    if not _REGION_SLUG_RE.fullmatch(reg):
        raise ValueError(
            f"Invalid city region slug: '{region}'. Expected [a-z0-9_-]."
        )
    return reg


def list_available_regions(prod_dir: Path | None = None) -> list[dict[str, Any]]:
    """Discover all ingested regional GeoParquet twins present under `data/prod/`."""
    base = Path(prod_dir) if prod_dir is not None else PROD_DATA_DIR
    if not base.exists():
        return []
    entries: list[dict[str, Any]] = []
    suffix = "_buildings.parquet"
    for p in sorted(base.glob(f"*{suffix}")):
        reg = p.name[: -len(suffix)].lower()
        if not _REGION_SLUG_RE.fullmatch(reg):
            continue
        entries.append(
            {
                "region": reg,
                "parquet_path": str(p),
                "bytes": p.stat().st_size,
                "has_roads": (base / f"{reg}_road_edges.parquet").exists()
                and (base / f"{reg}_road_nodes.parquet").exists(),
                "has_facilities": (base / f"{reg}_facilities.parquet").exists(),
                "has_dem": (base / f"{reg}_dem_30m.tif").exists()
                and (base / f"{reg}_vs30_30m.tif").exists(),
            }
        )
    priority = {"antakya": 0, "istanbul": 1}
    entries.sort(key=lambda item: (priority.get(str(item["region"]), 99), str(item["region"])))
    return entries


def _resolve_buildings_parquet(region: str, prod_dir: Path | None = None) -> Path:
    reg = _normalize_region(region)
    base = Path(prod_dir) if prod_dir is not None else PROD_DATA_DIR
    path = base / f"{reg}_buildings.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Production buildings GeoParquet not found: {path}")
    return path


_PRESET_FALLBACK_TRACES: dict[str, list[tuple[float, float]]] = {
    "defne": [(36.04, 36.02), (36.14, 36.10), (36.24, 36.19)],
    "elbistan": [(36.65, 38.05), (37.203, 38.089), (37.78, 38.12)],
    "pazarcik": [(35.98, 35.92), (36.15, 36.20), (36.58, 36.75), (37.043, 37.288)],
    "marmara": [(28.05, 40.86), (28.68, 40.81), (29.25, 40.76)],
}


def _wells_coppersmith_trace_around_epicenter(
    region: str,
    epicenter_lon: float,
    epicenter_lat: float,
    magnitude: float,
) -> tuple[list[tuple[float, float]], str]:
    from zemin.ogc import (
        clip_trace_to_length_around_point,
        find_nearest_fault_trace,
        wells_coppersmith_rupture_length_km,
    )

    if magnitude < 6.0:
        dl = 0.005
        return (
            [
                (round(epicenter_lon - dl, 5), round(epicenter_lat, 5)),
                (round(epicenter_lon, 5), round(epicenter_lat, 5)),
                (round(epicenter_lon + dl, 5), round(epicenter_lat, 5)),
            ],
            "point_source_epicenter",
        )

    target_len_km = wells_coppersmith_rupture_length_km(magnitude)
    nearest = find_nearest_fault_trace(epicenter_lat, epicenter_lon, max_dist_km=20.0)
    if nearest and len(nearest) >= 2:
        clipped = clip_trace_to_length_around_point(
            nearest, epicenter_lon, epicenter_lat, target_len_km
        )
        return (clipped, "gem_mta_nearest_clipped")

    half_km = 0.5 * target_len_km
    strike_deg = 92.0 if _normalize_region(region) == "istanbul" else 35.0
    rad = math.radians(strike_deg)
    km_per_deg_lat = 110.57
    km_per_deg_lon = max(20.0, 111.32 * math.cos(math.radians(epicenter_lat)))
    dlat = (half_km * math.cos(rad)) / km_per_deg_lat
    dlon = (half_km * math.sin(rad)) / km_per_deg_lon
    return (
        [
            (round(epicenter_lon - dlon, 5), round(epicenter_lat - dlat, 5)),
            (round(epicenter_lon, 5), round(epicenter_lat, 5)),
            (round(epicenter_lon + dlon, 5), round(epicenter_lat + dlat, 5)),
        ],
        "wells_coppersmith_epicenter",
    )


def resolve_fault_trace_with_source(
    region: str,
    scenario_key: str | None = None,
    *,
    fault_trace: list[tuple[float, float]] | None = None,
    epicenter_lon: float | None = None,
    epicenter_lat: float | None = None,
    magnitude: float = 7.5,
) -> tuple[list[tuple[float, float]], str]:
    """Resolve authoritative fault rupture trace plus explicit provenance label.

    Never hijacks ``scenario_key == 'custom'`` or custom-epicenter events to
    hardcoded Marmara or Pazarcik preset traces.
    """
    if fault_trace and len(fault_trace) >= 2:
        return ([(float(x), float(y)) for x, y in fault_trace], "user_drawn_trace")

    reg = _normalize_region(region)
    key = (scenario_key or "").strip().lower()

    if key in {"pazarcik", "elbistan", "defne"}:
        from zemin.assimilation import load_real_rupture_trace

        real_trace = load_real_rupture_trace(key)
        if real_trace and len(real_trace) >= 2:
            return (real_trace, f"usgs_2023_rupture:{key}")
        return (list(_PRESET_FALLBACK_TRACES[key]), f"preset_rupture:{key}")

    if key == "marmara":
        return (list(_PRESET_FALLBACK_TRACES["marmara"]), "naf_marmara_preset")

    if key == "custom" or (epicenter_lon is not None and epicenter_lat is not None):
        if epicenter_lon is not None and epicenter_lat is not None:
            return _wells_coppersmith_trace_around_epicenter(
                reg, float(epicenter_lon), float(epicenter_lat), float(magnitude)
            )
        if reg == "istanbul":
            return (list(_PRESET_FALLBACK_TRACES["marmara"]), "naf_marmara_preset")
        return (list(_PRESET_FALLBACK_TRACES["pazarcik"]), "preset_rupture:pazarcik")

    if reg == "istanbul":
        return (list(_PRESET_FALLBACK_TRACES["marmara"]), "naf_marmara_preset")

    from zemin.assimilation import load_real_rupture_trace

    real_pzc = load_real_rupture_trace("pazarcik")
    if real_pzc and len(real_pzc) >= 2:
        return (real_pzc, "usgs_2023_rupture:pazarcik")
    return (list(_PRESET_FALLBACK_TRACES["pazarcik"]), "preset_rupture:pazarcik")


def default_fault_trace_for_scenario(
    region: str,
    scenario_key: str | None = None,
    epicenter_lon: float | None = None,
    epicenter_lat: float | None = None,
    magnitude: float = 7.5,
) -> list[tuple[float, float]]:
    """Build an authoritative finite-fault surface trace for presets or custom events."""
    trace, _ = resolve_fault_trace_with_source(
        region,
        scenario_key=scenario_key,
        epicenter_lon=epicenter_lon,
        epicenter_lat=epicenter_lat,
        magnitude=magnitude,
    )
    return trace


_DATASET_VERSION_CACHE: str | None = None


def _load_dataset_version() -> str:
    global _DATASET_VERSION_CACHE
    if _DATASET_VERSION_CACHE is not None:
        return _DATASET_VERSION_CACHE
    from zemin.site_characterization import REAL_DATA_DIR

    manifest_path = REAL_DATA_DIR / "manifest.json"
    version = "local-prod"
    if manifest_path.exists():
        try:
            with open(manifest_path, encoding="utf-8") as f:
                data = json.load(f)
            gen = str(data.get("generated_at_utc") or "").strip()
            if gen:
                version = gen
        except (OSError, ValueError):
            pass
    _DATASET_VERSION_CACHE = version
    return version


def resolve_existing_scenario_id(
    region: str, scenario_id: str | None = None
) -> tuple[str, dict[str, Any] | None]:
    """Resolve ``scenario_id`` cleanly; raise ``KeyError`` if an explicit ID is missing."""
    reg = _normalize_region(region)
    sid_raw = (scenario_id or "").strip()
    if not sid_raw or sid_raw == "default":
        with _GLOBAL_STATE_LOCK:
            last = _LAST_SCENARIO_BY_REGION.get(reg)
        if last is not None:
            return str(last["scenario_id"]), last
        return "default", None

    with _GLOBAL_STATE_LOCK:
        hit = _SCENARIO_SUMMARIES.get((reg, sid_raw))
    if hit is not None:
        return sid_raw, hit

    raise KeyError(f"Scenario '{sid_raw}' not found for region '{reg}'")


def get_scenario_summary(region: str, scenario_id: str | None = None) -> dict[str, Any] | None:
    """Return cached city assessment summary for ``(region, scenario_id)`` if available."""
    reg = _normalize_region(region)
    with _GLOBAL_STATE_LOCK:
        if scenario_id and scenario_id != "default":
            hit = _SCENARIO_SUMMARIES.get((reg, scenario_id))
            if hit is not None:
                return hit
        if not scenario_id or scenario_id == "default":
            return _LAST_SCENARIO_BY_REGION.get(reg)
        return None


def make_scenario_id(
    region: str,
    magnitude: float,
    depth_km: float,
    fault_trace: list[tuple[float, float]],
    fast_mode: bool,
    occupancy: str,
    *,
    fault_mechanism: str = "strike-slip",
    fast_model: str = "ASB14",
    use_csm: bool = False,
    enable_directivity: bool = False,
    topo_st: float = 1.0,
    kriging_pga_multiplier: float = 1.0,
    lpi_default: float = 0.0,
    enable_basin_amp: bool = False,
    z1pt0_m: float | None = None,
    assimilate_stations: bool = False,
    use_dem_slope_topo: bool = False,
    apply_insar_fusion: bool = False,
    insar_weight: float = 0.55,
) -> str:
    payload_dict: dict[str, Any] = {
        "r": region,
        "m": round(float(magnitude), 3),
        "d": round(float(depth_km), 2),
        "t": [[round(x, 4), round(y, 4)] for x, y in fault_trace],
        "f": bool(fast_mode),
        "fm": fast_model.strip().upper(),
        "mech": fault_mechanism.strip().lower(),
        "o": occupancy.upper(),
    }
    if use_csm:
        payload_dict["csm"] = True
    if enable_directivity:
        payload_dict["dir"] = True
    if abs(topo_st - 1.0) > 1e-4:
        payload_dict["st"] = round(float(topo_st), 3)
    if abs(kriging_pga_multiplier - 1.0) > 1e-4:
        payload_dict["km"] = round(float(kriging_pga_multiplier), 3)
    if lpi_default > 0.5:
        payload_dict["lpi"] = round(float(lpi_default), 2)
    if enable_basin_amp:
        payload_dict["bsn"] = True
    if z1pt0_m is not None:
        payload_dict["z1"] = round(float(z1pt0_m), 1)
    if assimilate_stations:
        payload_dict["krig"] = True
    if use_dem_slope_topo:
        payload_dict["demst"] = True
    if apply_insar_fusion:
        payload_dict["insar"] = round(float(insar_weight), 3)
    payload = json.dumps(payload_dict, sort_keys=True)
    digest = hashlib.sha1(payload.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
    return f"{region}_{digest}"


def _get_duckdb_state(region: str) -> _RegionDuckDbState:
    reg = _normalize_region(region)
    with _GLOBAL_STATE_LOCK:
        st = _REGION_STATES.get(reg)
        if st is None:
            st = _RegionDuckDbState()
            _REGION_STATES[reg] = st
        return st


def _ensure_duckdb_loaded(st: _RegionDuckDbState, parquet_path: Path) -> duckdb.DuckDBPyConnection:
    p_str = str(parquet_path)
    if st.conn is not None and st.parquet_path == p_str:
        return st.conn

    if st.conn is not None:
        st.conn.close()
    con = duckdb.connect()
    con.execute(
        f"""
        CREATE TABLE buildings AS
        SELECT
            (row_number() OVER () - 1)::INTEGER AS row_idx,
            building_id,
            gers_id,
            mahalle_id,
            centroid_lon,
            centroid_lat,
            footprint_area_m2,
            floors,
            height,
            year_built,
            typology,
            vs30_ms,
            soil_class,
            has_soft_story
        FROM read_parquet('{p_str.replace("'", "''")}')
        """
    )
    cnt_row = con.sql("SELECT COUNT(*) FROM buildings").fetchall()
    st.conn = con
    st.parquet_path = p_str
    st.total_buildings = int(cnt_row[0][0]) if cnt_row else 0
    st.active_scenario_id = ""
    return con


def _sync_duckdb_risk(
    st: _RegionDuckDbState,
    con: duckdb.DuckDBPyConnection,
    region: str,
    scenario_id: str,
) -> None:
    if st.active_scenario_id == scenario_id:
        return

    try:
        grades, cprobs, pgas = zemin_core.get_city_risk_arrays(region, scenario_id)
        n = len(grades)
        dg_arr = np.asarray(grades, dtype=np.uint8)
        cp_arr = np.asarray(cprobs, dtype=np.float32)
        pga_arr = np.asarray(pgas, dtype=np.float32)
        eff_scen = scenario_id
    except ValueError:
        n = st.total_buildings
        dg_arr = np.zeros(n, dtype=np.uint8)
        cp_arr = np.zeros(n, dtype=np.float32)
        pga_arr = np.zeros(n, dtype=np.float32)
        eff_scen = "__unassessed__"

    risk_tbl = pa.table(
        {
            "row_idx": pa.array(np.arange(n, dtype=np.int32)),
            "damage_grade": pa.array(dg_arr),
            "collapse_prob": pa.array(cp_arr),
            "pga_g": pa.array(pga_arr),
        }
    )
    con.register("_risk_stage", risk_tbl)
    con.execute(
        """
        CREATE OR REPLACE TABLE buildings_risk AS
        SELECT
            b.*,
            r.damage_grade,
            r.collapse_prob,
            r.pga_g
        FROM buildings b
        JOIN _risk_stage r USING (row_idx)
        """
    )
    con.unregister("_risk_stage")
    st.active_scenario_id = eff_scen


def _build_station_residuals(
    scenario_key: str | None,
    magnitude: float,
    depth_km: float,
    trace: list[tuple[float, float]],
    fault_mechanism: str,
) -> list[tuple[float, float, float]]:
    from zemin.assimilation import load_real_strong_motion_stations

    ev_key = (scenario_key or "").strip().lower()
    if ev_key not in {"pazarcik", "elbistan", "defne"}:
        return []
    stations = load_real_strong_motion_stations(ev_key)
    if not stations:
        return []

    mech_norm = fault_mechanism.strip().lower()
    is_strike_or_rev = mech_norm != "normal"
    obs: list[tuple[float, float, float]] = []
    for st in stations:
        # Approximate R_jb distance to fault trace segments
        kx = 111.32 * max(0.2, math.cos(math.radians(st.lat)))
        ky = 110.57
        r_jb = float("inf")
        for idx in range(len(trace) - 1):
            ax, ay = (trace[idx][0] - st.lon) * kx, (trace[idx][1] - st.lat) * ky
            bx, by = (trace[idx + 1][0] - st.lon) * kx, (trace[idx + 1][1] - st.lat) * ky
            vx, vy = bx - ax, by - ay
            seg_sq = vx * vx + vy * vy
            if seg_sq <= 1e-9:
                d = math.hypot(ax, ay)
            else:
                t_p = max(0.0, min(1.0, (-ax * vx - ay * vy) / seg_sq))
                d = math.hypot(ax + t_p * vx, ay + t_p * vy)
            if d < r_jb:
                r_jb = d
        r_jb = max(0.5, r_jb)
        raw = json.loads(
            zemin_core.calc_gmpe(
                float(magnitude),
                float(depth_km),
                is_strike_or_rev,
                float(st.vs30),
                r_jb,
                mech_norm,
            )
        )
        pga_pred = max(1e-4, float(raw.get("pga_g", 0.1)))
        pga_rec = max(1e-4, float(st.pga_recorded_g))
        res = max(-1.8, min(1.8, math.log(pga_rec / pga_pred)))
        obs.append((float(st.lon), float(st.lat), res))
    return obs


def _sample_insar_dpm_for_buildings(
    region: str,
    lons: npt.NDArray[np.float64],
    lats: npt.NDArray[np.float64],
    magnitude: float,
) -> list[float] | None:
    from zemin.site_characterization import REAL_DATA_DIR

    dpm_path = REAL_DATA_DIR / f"{region}_sentinel1_dpm_2023.tif"
    if not dpm_path.exists():
        return None
    import rasterio

    with rasterio.open(dpm_path) as src:
        arr = src.read(1).astype(np.float32)
        inv = ~src.transform
        raw_cols = np.round(inv.a * lons + inv.b * lats + inv.c).astype(np.int64)
        raw_rows = np.round(inv.d * lons + inv.e * lats + inv.f).astype(np.int64)
        in_bounds = (
            (raw_cols >= 0) & (raw_cols < src.width) & (raw_rows >= 0) & (raw_rows < src.height)
        )
        vals = np.zeros(len(lons), dtype=np.float64)
        if np.any(in_bounds):
            vals[in_bounds] = arr[raw_rows[in_bounds], raw_cols[in_bounds]].astype(np.float64)
    if magnitude < 7.5:
        scale = float(min(1.0, max(0.55, (magnitude - 5.2) / 2.6)))
        vals = vals * scale
    vals = np.where(np.isfinite(vals) & (vals >= 0.0), np.clip(vals, 0.0, 1.0), 0.0)
    return [float(x) for x in vals]


def assess_full_city(
    region: str,
    *,
    scenario_id: str | None = None,
    scenario_key: str | None = None,
    magnitude: float = 7.5,
    depth_km: float = 10.0,
    epicenter_lon: float | None = None,
    epicenter_lat: float | None = None,
    fault_trace: list[tuple[float, float]] | None = None,
    fault_mechanism: str = "strike-slip",
    fast_mode: bool = True,
    fast_model: str = "ASB14",
    occupancy: str = "NIGHT",
    use_csm: bool = False,
    try_per_usd: float = 34.5,
    enable_directivity: bool = False,
    topo_st: float = 1.0,
    kriging_pga_multiplier: float = 1.0,
    lpi_default: float = 0.0,
    enable_basin_amp: bool = False,
    z1pt0_m: float | None = None,
    assimilate_stations: bool = False,
    use_dem_slope_topo: bool = False,
    apply_insar_fusion: bool = False,
    insar_weight: float = 0.55,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Run Rust 100% city-scale assessment + populate live MVT dynamic risk buffer."""
    reg = _normalize_region(region)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    trace, fault_source = resolve_fault_trace_with_source(
        reg,
        scenario_key=scenario_key,
        fault_trace=fault_trace,
        epicenter_lon=epicenter_lon,
        epicenter_lat=epicenter_lat,
        magnitude=magnitude,
    )
    sid = scenario_id or make_scenario_id(
        reg,
        magnitude,
        depth_km,
        trace,
        fast_mode,
        occupancy,
        fault_mechanism=fault_mechanism,
        fast_model=fast_model,
        use_csm=use_csm,
        enable_directivity=enable_directivity,
        topo_st=topo_st,
        kriging_pga_multiplier=kriging_pga_multiplier,
        lpi_default=lpi_default,
        enable_basin_amp=enable_basin_amp,
        z1pt0_m=z1pt0_m,
        assimilate_stations=assimilate_stations,
        use_dem_slope_topo=use_dem_slope_topo,
        apply_insar_fusion=apply_insar_fusion,
        insar_weight=insar_weight,
    )
    mech = fault_mechanism.strip().lower()
    dip_deg = 55.0 if mech in {"normal", "reverse"} else 82.0
    rake_deg = -90.0 if mech == "normal" else (90.0 if mech == "reverse" else 0.0)

    station_obs: list[tuple[float, float, float]] | None = None
    if assimilate_stations:
        obs_list = _build_station_residuals(scenario_key, magnitude, depth_km, trace, mech)
        if obs_list:
            station_obs = obs_list

    per_b_topo: list[float] | None = None
    per_b_slope: list[float] | None = None
    per_b_insar: list[float] | None = None
    if use_dem_slope_topo or apply_insar_fusion:
        lons_v, lats_v = zemin_core.get_city_coords(reg, str(parquet_path))
        lons_np = np.asarray(lons_v, dtype=np.float64)
        lats_np = np.asarray(lats_v, dtype=np.float64)
        if use_dem_slope_topo:
            from zemin.site_characterization import get_site_lookup

            _, _, slope_deg_arr, topo_st_arr = get_site_lookup().sample_points_with_slope(
                lons_np, lats_np
            )
            per_b_slope = slope_deg_arr.astype(np.float32).tolist()
            per_b_topo = np.maximum(topo_st_arr, float(topo_st)).astype(np.float32).tolist()
        if apply_insar_fusion:
            per_b_insar = _sample_insar_dpm_for_buildings(reg, lons_np, lats_np, magnitude)

    summary_json, h3_json = zemin_core.assess_city_scenario(
        reg,
        sid,
        str(parquet_path),
        float(magnitude),
        trace,
        dip_deg,
        rake_deg,
        1.0,
        float(depth_km),
        18.0,
        bool(fast_mode),
        fast_model,
        occupancy,
        bool(use_csm),
        float(try_per_usd),
        None,
        bool(enable_directivity),
        float(topo_st),
        float(kriging_pga_multiplier),
        float(lpi_default),
        bool(enable_basin_amp),
        float(z1pt0_m) if z1pt0_m is not None else None,
        station_obs,
        30.0,
        per_b_topo,
        per_b_slope,
        per_b_insar,
        float(insar_weight) if per_b_insar is not None else 0.0,
    )
    summary: dict[str, Any] = json.loads(summary_json)
    h3_aggs: list[dict[str, Any]] = json.loads(h3_json)
    h3_aggs.sort(key=lambda c: -float(c.get("sum_collapse_prob", 0.0)))

    total_b = int(summary["building_count"])
    collapsed = float(summary["collapse_expected_count"])
    heavy_plus = float(summary["heavy_or_collapse_count"])

    result: dict[str, Any] = {
        "status": "success",
        "region": reg,
        "scenario_id": sid,
        "truncated": False,
        "total_buildings": total_b,
        "collapsed_buildings": round(collapsed, 1),
        "heavy_or_collapse_count": round(heavy_plus, 1),
        "collapsed_percent": round((collapsed / max(total_b, 1)) * 100.0, 3),
        "mean_pga_g": round(float(summary["mean_pga_g"]), 4),
        "max_pga_g": round(float(summary["max_pga_g"]), 4),
        "expected_ds_counts": [round(float(x), 1) for x in summary["expected_ds_counts"]],
        "estimated_fatalities": round(float(summary["fatalities_expected"]), 1),
        "displaced_persons": round(float(summary["displaced_persons"]), 1),
        "displaced_households": round(float(summary["displaced_households"]), 1),
        "economic_loss_usd": round(float(summary["economic_loss_usd"]), 0),
        "economic_loss_try": round(float(summary["economic_loss_try"]), 0),
        "debris_volume_m3": round(float(summary["debris_volume_m3"]), 1),
        "debris_weight_ton": round(float(summary["debris_weight_ton"]), 1),
        "collapse_p16": round(float(summary.get("collapse_p16", collapsed)), 1),
        "collapse_p50": round(float(summary.get("collapse_p50", collapsed)), 1),
        "collapse_p84": round(float(summary.get("collapse_p84", collapsed)), 1),
        "fatalities_p16": round(
            float(summary.get("fatalities_p16", summary["fatalities_expected"])), 1
        ),
        "fatalities_p50": round(
            float(summary.get("fatalities_p50", summary["fatalities_expected"])), 1
        ),
        "fatalities_p84": round(
            float(summary.get("fatalities_p84", summary["fatalities_expected"])), 1
        ),
        "loss_usd_p16": round(
            float(summary.get("loss_usd_p16", summary["economic_loss_usd"])), 0
        ),
        "loss_usd_p50": round(
            float(summary.get("loss_usd_p50", summary["economic_loss_usd"])), 0
        ),
        "loss_usd_p84": round(
            float(summary.get("loss_usd_p84", summary["economic_loss_usd"])), 0
        ),
        "landslide_exposed_buildings": int(summary.get("landslide_exposed_buildings", 0)),
        "max_newmark_dn_cm": round(float(summary.get("max_newmark_dn_cm", 0.0)), 2),
        "physics_flags": {
            "enable_directivity": bool(enable_directivity),
            "topo_st": float(topo_st),
            "kriging_pga_multiplier": float(kriging_pga_multiplier),
            "lpi_default": float(lpi_default),
            "use_csm": bool(use_csm),
            "enable_basin_amp": bool(enable_basin_amp),
            "assimilate_stations": bool(station_obs is not None),
            "stations_assimilated": len(station_obs) if station_obs else 0,
            "use_dem_slope_topo": bool(use_dem_slope_topo),
            "apply_insar_fusion": bool(per_b_insar is not None),
        },
        "load_ms": round(float(summary["load_ms"]), 2),
        "compute_ms": round(float(summary["compute_ms"]), 2),
        "total_ms": round(float(summary["total_ms"]), 2),
        "h3_res8_cells": int(summary["h3_res8_cells"]),
        "h3_top_cells": h3_aggs[:25],
        "tile_url_template": f"/api/v1/tiles/{reg}/{sid}/{{z}}/{{x}}/{{y}}.mvt",
        "arrow_url": f"/api/v1/city/{reg}/{sid}/buildings.arrow",
        "query_url": f"/api/v1/city/{reg}/buildings/query?scenario_id={sid}",
        "fault_trace": trace,
        "fault_source": fault_source,
        "dataset_version": _load_dataset_version(),
        "data_origin": "model",
        "magnitude": float(magnitude),
        "occupancy": occupancy,
        "fast_mode": bool(fast_mode),
        "engine_inputs": {
            "engine_backend": "rust_zemin_core",
            "gmpe_model": (
                f"{fast_model} (OpenQuake AkkarEtAlRjb2014 parity)"
                if fast_mode
                else "7-GMPE Logic Tree (ASB14/KAAH15/KWB20/ASK14/BSSA14/CB14/CY14)"
            ),
            "scenario_key": scenario_key or ("marmara" if reg == "istanbul" else "pazarcik"),
            "fault_source": fault_source,
            "fault_trace_points": len(trace),
            "fault_trace": trace,
            "magnitude": float(magnitude),
            "depth_km": float(depth_km),
            "ztor_km": 1.0,
            "width_km": 18.0,
            "dip_deg": dip_deg,
            "rake_deg": rake_deg,
            "fault_mechanism": mech,
            "occupancy": occupancy,
            "fast_mode": bool(fast_mode),
            "vs30_source": "Copernicus GLO-30 30m DEM Wald-Allen (per-building parquet)",
            "use_csm": bool(use_csm),
            "enable_directivity": bool(enable_directivity),
            "topo_st": float(topo_st),
            "kriging_pga_multiplier": float(kriging_pga_multiplier),
            "lpi_default": float(lpi_default),
            "enable_basin_amp": bool(enable_basin_amp),
            "z1pt0_m": float(z1pt0_m) if z1pt0_m is not None else None,
            "assimilate_stations": bool(station_obs is not None),
            "stations_assimilated": len(station_obs) if station_obs else 0,
            "use_dem_slope_topo": bool(use_dem_slope_topo),
            "apply_insar_fusion": bool(per_b_insar is not None),
            "try_per_usd": float(try_per_usd),
        },
    }

    with _GLOBAL_STATE_LOCK:
        cache_key = (reg, sid)
        _SCENARIO_SUMMARIES[cache_key] = result
        _SCENARIO_SUMMARIES.move_to_end(cache_key)
        while len(_SCENARIO_SUMMARIES) > MAX_CACHED_SCENARIOS:
            _SCENARIO_SUMMARIES.popitem(last=False)
        _LAST_SCENARIO_BY_REGION[reg] = result

    # Pre-warm scalar DuckDB table so first inventory query is instant too.
    st = _get_duckdb_state(reg)
    with st.lock:
        con = _ensure_duckdb_loaded(st, parquet_path)
        _sync_duckdb_risk(st, con, reg, sid)

    return result


def run_aftershock_sequence(
    region: str,
    *,
    base_scenario_id: str,
    aftershock_mag: float = 6.4,
    depth_km: float = 10.0,
    fault_trace: list[tuple[float, float]] | None = None,
    fault_mechanism: str = "strike-slip",
    occupancy: str = "NIGHT",
    fast_mode: bool = True,
    enable_directivity: bool = False,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Apply state-dependent Markov aftershock damage transitions onto `base_scenario_id`."""
    reg = _normalize_region(region)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    trace = (
        fault_trace
        if fault_trace and len(fault_trace) >= 2
        else default_fault_trace_for_scenario(reg, magnitude=aftershock_mag)
    )
    mech = fault_mechanism.strip().lower()
    dip_deg = 55.0 if mech in {"normal", "reverse"} else 82.0
    rake_deg = -90.0 if mech == "normal" else (90.0 if mech == "reverse" else 0.0)
    aftershock_sid = f"{base_scenario_id}_as{round(float(aftershock_mag) * 10)}"

    summary_json = zemin_core.assess_aftershock_sequence(
        reg,
        base_scenario_id,
        aftershock_sid,
        str(parquet_path),
        float(aftershock_mag),
        trace,
        dip_deg,
        rake_deg,
        2.0,
        float(depth_km),
        14.0,
        bool(fast_mode),
        "ASB14",
        occupancy,
        False,
        34.5,
        None,
        bool(enable_directivity),
        1.0,
        1.0,
        0.0,
    )
    summary: dict[str, Any] = json.loads(summary_json)

    st = _get_duckdb_state(reg)
    with st.lock:
        con = _ensure_duckdb_loaded(st, parquet_path)
        _sync_duckdb_risk(st, con, reg, aftershock_sid)

    result: dict[str, Any] = {
        "status": "success",
        "region": reg,
        "base_scenario_id": base_scenario_id,
        "aftershock_scenario_id": aftershock_sid,
        "scenario_id": aftershock_sid,
        "aftershock_mag": float(aftershock_mag),
        "building_count": int(summary["building_count"]),
        "prior_collapse_count": round(float(summary["prior_collapse_count"]), 1),
        "post_collapse_count": round(float(summary["post_collapse_count"]), 1),
        "incremental_collapse_count": round(float(summary["incremental_collapse_count"]), 1),
        "upgraded_heavy_plus_count": round(float(summary["upgraded_heavy_plus_count"]), 1),
        "incremental_fatalities": round(float(summary["incremental_fatalities"]), 1),
        "incremental_debris_m3": round(float(summary["incremental_debris_m3"]), 1),
        "mean_sa_aftershock_g": round(float(summary["mean_sa_aftershock_g"]), 4),
        "compute_ms": round(float(summary["compute_ms"]), 2),
        "tile_url_template": f"/api/v1/tiles/{reg}/{aftershock_sid}/{{z}}/{{x}}/{{y}}.mvt",
        "query_url": f"/api/v1/city/{reg}/buildings/query?scenario_id={aftershock_sid}",
    }
    with _GLOBAL_STATE_LOCK:
        _SCENARIO_SUMMARIES[(reg, aftershock_sid)] = result
        _SCENARIO_SUMMARIES.move_to_end((reg, aftershock_sid))
        while len(_SCENARIO_SUMMARIES) > MAX_CACHED_SCENARIOS:
            _SCENARIO_SUMMARIES.popitem(last=False)
    return result


def get_latest_scenario_info(region: str) -> dict[str, Any] | None:
    reg = _normalize_region(region)
    with _GLOBAL_STATE_LOCK:
        return _LAST_SCENARIO_BY_REGION.get(reg)


def get_mvt_tile_bytes(
    region: str,
    scenario_id: str,
    z: int,
    x: int,
    y: int,
    *,
    prod_dir: Path | None = None,
) -> bytes:
    """Return MVT v2.1 `.pbf` protobuf bytes for `(region, scenario_id, z, x, y)`."""
    reg = _normalize_region(region)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    zemin_core.load_city_tile_index(reg, str(parquet_path))
    return bytes(zemin_core.render_mvt_tile(reg, scenario_id, int(z), int(x), int(y)))


def _estimate_tbdy_ss_s1(lon: float, lat: float) -> tuple[float, float]:
    """Coordinate-aware TBDY-2018 DD-2 (475-yr) Ss and S1 hazard baseline."""
    # Marmara / Istanbul gradient (south coastal strip near NAF higher than northern Black Sea side)
    if 27.5 <= lon <= 30.2 and 40.5 <= lat <= 41.7:
        ss = max(0.65, min(1.55, 1.38 - (lat - 40.95) * 1.35))
        s1 = max(0.18, min(0.45, ss * 0.30))
        return round(ss, 2), round(s1, 2)
    # Hatay / East Anatolian Fault zone
    if 35.5 <= lon <= 37.5 and 35.7 <= lat <= 37.6:
        d_km = math.hypot((lon - 36.15) * 90.0, (lat - 36.20) * 111.0)
        ss = max(1.15, min(1.65, 1.56 - 0.008 * d_km))
        s1 = max(0.32, min(0.48, ss * 0.29))
        return round(ss, 2), round(s1, 2)
    return 1.15, 0.34


def _row_to_building_item(r: tuple[Any, ...], reg: str) -> dict[str, Any]:
    bid = int(r[0])
    mah = str(r[2] or "").strip()
    lon = float(r[3])
    lat = float(r[4])
    area = float(r[5])
    fl = int(r[6])
    ht = float(r[7])
    yr = int(r[8]) if r[8] is not None else 1999
    typ = str(r[9])
    vs30 = float(r[10])
    soil = str(r[11] or "ZD")
    soft = bool(r[12])
    dg = int(r[13])
    cprob = float(r[14])
    pga = float(r[15])
    dg_label = _DAMAGE_GRADE_LABELS[max(0, min(4, dg))]
    occ = max(2, int(round(area * fl * 0.03)))
    est_fat = round(occ * cprob * 0.10, 2)
    tbdy_ss, tbdy_s1 = _estimate_tbdy_ss_s1(lon, lat)
    city_label = (
        "Antakya"
        if reg == "antakya"
        else ("İstanbul" if reg == "istanbul" else reg.title())
    )
    return {
        "id": f"BLD_{bid}",
        "name": f"{city_label} {mah} #{bid}" if mah else f"{city_label} Yapı #{bid}",
        "typology": typ,
        "typology_label": _TYPOLOGY_LABELS.get(typ, typ),
        "floors": fl,
        "height": round(ht, 1),
        "occupancy": occ,
        "pga_g": round(pga, 3),
        "p_collapse": round(cprob, 4),
        "p_extensive": round(min(1.0, cprob * 1.45), 4),
        "estimated_fatalities": est_fat,
        "damage_grade": dg_label,
        "failure_mode": ("Yumuşak Kat & Ağır Göçme" if (soft and dg >= 3) else dg_label),
        "coordinates": [round(lon, 6), round(lat, 6)],
        "soil_class": soil,
        "year_built": yr,
        "has_soft_story": soft,
        "has_short_column": False,
        "footprint_area_m2": round(area, 1),
        "vs30_ms": round(vs30, 1),
        "tbdy_ss": tbdy_ss,
        "tbdy_s1": tbdy_s1,
        "data_source": "ZeminRisk GeoParquet + DuckDB",
    }


def get_city_building_detail(
    region: str,
    building_id: int | str,
    *,
    scenario_id: str = "default",
    prod_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Fetch a single building dossier record by integer ID or `BLD_<id>` across full city stock."""
    reg = _normalize_region(region)
    raw = str(building_id).strip().upper()
    if raw.startswith("BLD_"):
        raw = raw[4:]
    try:
        bid = int(raw)
    except ValueError as err:
        raise ValueError(f"Invalid building_id '{building_id}'") from err

    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    resolved_sid, scen_summary = resolve_existing_scenario_id(reg, scenario_id)
    st = _get_duckdb_state(reg)
    with st.lock:
        con = _ensure_duckdb_loaded(st, parquet_path)
        _sync_duckdb_risk(st, con, reg, resolved_sid)
        rows = con.execute(
            """
            SELECT
                building_id,
                gers_id,
                mahalle_id,
                centroid_lon,
                centroid_lat,
                footprint_area_m2,
                floors,
                height,
                year_built,
                typology,
                vs30_ms,
                soil_class,
                has_soft_story,
                damage_grade,
                collapse_prob,
                pga_g
            FROM buildings_risk
            WHERE building_id = ?
            LIMIT 1
            """,
            [bid],
        ).fetchall()
    if not rows:
        return None
    item = _row_to_building_item(rows[0], reg)
    item["scenario_id"] = resolved_sid
    item["data_origin"] = str(scen_summary.get("data_origin", "model")) if scen_summary else "model"
    item["dataset_version"] = (
        str(scen_summary.get("dataset_version", _load_dataset_version()))
        if scen_summary
        else _load_dataset_version()
    )
    if scen_summary:
        item["fault_source"] = scen_summary.get("fault_source")
        eng = scen_summary.get("engine_inputs") or {}
        if isinstance(eng, dict) and "gmpe_model" in eng:
            item["gmpe_model"] = eng["gmpe_model"]
    return item


def query_city_buildings(
    region: str,
    *,
    scenario_id: str = "default",
    bbox: tuple[float, float, float, float] | None = None,
    damage_grade: str | int | None = None,
    min_floors: int | None = None,
    max_floors: int | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Paginated & filtered DuckDB query over all 100% regional buildings."""
    reg = _normalize_region(region)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    resolved_sid, scen_summary = resolve_existing_scenario_id(reg, scenario_id)
    st = _get_duckdb_state(reg)

    where_clauses: list[str] = []
    params: list[Any] = []

    if bbox is not None:
        min_lon, min_lat, max_lon, max_lat = bbox
        where_clauses.append(
            "centroid_lon BETWEEN ? AND ? AND centroid_lat BETWEEN ? AND ?"
        )
        params.extend([float(min_lon), float(max_lon), float(min_lat), float(max_lat)])

    if damage_grade is not None and str(damage_grade).strip().lower() not in {"", "all"}:
        if isinstance(damage_grade, int):
            dg_num = int(damage_grade)
        elif str(damage_grade).isdigit():
            dg_num = int(str(damage_grade))
        else:
            dg_num = _GRADE_FROM_LABEL.get(str(damage_grade).strip(), -1)
        if 0 <= dg_num <= 4:
            where_clauses.append("damage_grade = ?")
            params.append(dg_num)

    if min_floors is not None:
        where_clauses.append("floors >= ?")
        params.append(int(min_floors))
    if max_floors is not None:
        where_clauses.append("floors <= ?")
        params.append(int(max_floors))
    if search is not None and search.strip():
        q_like = f"%{search.strip()}%"
        where_clauses.append(
            "(CAST(building_id AS VARCHAR) ILIKE ? OR COALESCE(mahalle_id, '') ILIKE ? "
            "OR typology ILIKE ? OR COALESCE(soil_class, '') ILIKE ?)"
        )
        params.extend([q_like, q_like, q_like, q_like])

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    with st.lock:
        con = _ensure_duckdb_loaded(st, parquet_path)
        _sync_duckdb_risk(st, con, reg, resolved_sid)

        t_q0 = time.perf_counter()
        cnt_rows = con.execute(
            f"SELECT COUNT(*) FROM buildings_risk {where_sql}",
            params,
        ).fetchall()
        total_matched = int(cnt_rows[0][0]) if cnt_rows else 0

        lim = max(1, min(int(limit), 500))
        off = max(0, int(offset))
        rows = con.execute(
            f"""
            SELECT
                building_id,
                gers_id,
                mahalle_id,
                centroid_lon,
                centroid_lat,
                footprint_area_m2,
                floors,
                height,
                year_built,
                typology,
                vs30_ms,
                soil_class,
                has_soft_story,
                damage_grade,
                collapse_prob,
                pga_g
            FROM buildings_risk
            {where_sql}
            ORDER BY collapse_prob DESC, building_id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, lim, off],
        ).fetchall()
        query_ms = (time.perf_counter() - t_q0) * 1000.0
        total_city = st.total_buildings

    ds_ver = (
        str(scen_summary.get("dataset_version", _load_dataset_version()))
        if scen_summary
        else _load_dataset_version()
    )
    items = []
    for r in rows:
        item = _row_to_building_item(r, reg)
        item["scenario_id"] = resolved_sid
        item["data_origin"] = "model"
        item["dataset_version"] = ds_ver
        if scen_summary:
            item["fault_source"] = scen_summary.get("fault_source")
        items.append(item)

    return {
        "region": reg,
        "scenario_id": resolved_sid,
        "data_origin": "model",
        "dataset_version": ds_ver,
        "fault_source": scen_summary.get("fault_source") if scen_summary else None,
        "total_city_buildings": total_city,
        "total_matched": total_matched,
        "offset": off,
        "limit": lim,
        "query_ms": round(query_ms, 2),
        "items": items,
    }


def stream_city_buildings_arrow(
    region: str,
    scenario_id: str = "default",
    *,
    bbox: tuple[float, float, float, float] | None = None,
    limit: int = 50_000,
    prod_dir: Path | None = None,
) -> bytes:
    """Serialize filtered regional buildings + live scenario risk as Apache Arrow IPC Stream."""
    reg = _normalize_region(region)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    resolved_sid, _ = resolve_existing_scenario_id(reg, scenario_id)
    st = _get_duckdb_state(reg)

    where_sql = ""
    params: list[Any] = []
    if bbox is not None:
        min_lon, min_lat, max_lon, max_lat = bbox
        where_sql = (
            "WHERE centroid_lon BETWEEN ? AND ? AND centroid_lat BETWEEN ? AND ?"
        )
        params.extend([float(min_lon), float(max_lon), float(min_lat), float(max_lat)])

    lim = max(1, min(int(limit), 250_000))
    with st.lock:
        con = _ensure_duckdb_loaded(st, parquet_path)
        _sync_duckdb_risk(st, con, reg, resolved_sid)
        tbl = con.sql(
            f"""
            SELECT
                building_id,
                centroid_lon,
                centroid_lat,
                footprint_area_m2,
                floors,
                height,
                typology,
                damage_grade,
                collapse_prob,
                pga_g
            FROM buildings_risk
            {where_sql}
            LIMIT ?
            """,
            params=[*params, lim],
        ).to_arrow_table()

    sink = io.BytesIO()
    with pa_ipc.new_stream(sink, tbl.schema) as writer:
        writer.write_table(tbl)
    return sink.getvalue()


def export_region_pmtiles(
    region: str,
    scenario_id: str,
    output_path: Path,
    *,
    min_zoom: int = 12,
    max_zoom: int = 14,
    max_tiles: int | None = None,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Package MVT v2 tiles generated by Rust `zemin_core` into a v3 `.pmtiles` archive."""
    reg = _normalize_region(region)
    resolved_sid, _ = resolve_existing_scenario_id(reg, scenario_id)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    stats = json.loads(zemin_core.load_city_tile_index(reg, str(parquet_path)))

    candidates: list[tuple[int, int, int, int]] = []
    for z in range(int(min_zoom), int(max_zoom) + 1):
        coords = zemin_core.list_city_populated_tiles(reg, z)
        for tx, ty in coords:
            candidates.append((zxy_to_tileid(z, tx, ty), z, tx, ty))
    candidates.sort(key=lambda item: item[0])
    if max_tiles is not None and max_tiles > 0:
        candidates = candidates[: int(max_tiles)]

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    written_coords: list[tuple[int, int, int]] = []
    t0 = time.perf_counter()
    with open(output_path, "wb") as f:
        writer = PMTilesWriter(f)  # type: ignore[no-untyped-call]
        for tid, z, tx, ty in candidates:
            raw = bytes(zemin_core.render_mvt_tile(reg, resolved_sid, z, tx, ty))
            if raw:
                writer.write_tile(tid, gzip.compress(raw, mtime=0))  # type: ignore[no-untyped-call]
                written += 1
                if len(written_coords) < 5:
                    written_coords.append((z, tx, ty))

        min_lon = float(stats["min_lon"])
        max_lon = float(stats["max_lon"])
        min_lat = float(stats["min_lat"])
        max_lat = float(stats["max_lat"])
        header = {
            "version": 3,
            "tile_compression": Compression.GZIP,
            "tile_type": TileType.MVT,
            "min_lon_e7": int(round(min_lon * 1e7)),
            "min_lat_e7": int(round(min_lat * 1e7)),
            "max_lon_e7": int(round(max_lon * 1e7)),
            "max_lat_e7": int(round(max_lat * 1e7)),
            "center_zoom": int(max_zoom),
            "center_lon_e7": int(round(0.5 * (min_lon + max_lon) * 1e7)),
            "center_lat_e7": int(round(0.5 * (min_lat + max_lat) * 1e7)),
        }
        metadata = {
            "name": f"zeminrisk_{reg}_{scenario_id}",
            "format": "pbf",
            "vector_layers": [
                {"id": "buildings", "minzoom": 13, "maxzoom": 16},
                {"id": "buildings_overview", "minzoom": 8, "maxzoom": 13},
            ],
        }
        writer.finalize(header, metadata)  # type: ignore[no-untyped-call]

    return {
        "region": reg,
        "scenario_id": scenario_id,
        "pmtiles_path": str(output_path),
        "tiles_written": written,
        "sample_tiles": written_coords,
        "bytes": output_path.stat().st_size,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def latlon_to_tile(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    """Convert WGS84 `(lon, lat)` to slippy tile `(x, y)` at `zoom`."""
    n = 1 << zoom
    x = max(0, min(n - 1, int((lon + 180.0) / 360.0 * n)))
    lat_rad = math.radians(max(-85.0511, min(85.0511, lat)))
    y = max(
        0,
        min(
            n - 1,
            int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) * 0.5 * n),
        ),
    )
    return x, y
