"""OGC API and FastAPI service for ZeminRisk."""

from __future__ import annotations

import hmac
import json
import math
import os
import shutil
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import numpy as np
import numpy.typing as npt
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from zemin.assimilation import (
    StrongMotionStation,
    condition_shakemap_with_stations,
    load_real_rupture_trace,
    load_real_strong_motion_stations,
    stations_to_geojson,
)
from zemin.live_seismic import haversine_km
from zemin.ogc import (
    find_nearest_fault_trace,
    get_active_faults_geojson,
    get_ogc_collections_metadata,
    get_ogc_conformance,
)
from zemin.site_characterization import REAL_DATA_DIR, get_site_lookup

_APP_START_MONO = time.monotonic()


def _cleanup_runtime_temp_dirs() -> None:
    tmp_base = Path(tempfile.gettempdir())
    for sub in ("zeminrisk_ops", "zeminrisk_pmtiles"):
        target = tmp_base / sub
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)


def _require_api_key(request: Request) -> None:
    expected = os.environ.get("ZEMIN_API_KEY", "").strip()
    if not expected:
        return
    provided = request.headers.get("X-API-Key", "").strip()
    if not provided:
        auth_hdr = request.headers.get("Authorization", "").strip()
        if auth_hdr.lower().startswith("bearer "):
            provided = auth_hdr[7:].strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@asynccontextmanager
async def _app_lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    _JOB_EXECUTOR.shutdown(wait=False, cancel_futures=True)
    _cleanup_runtime_temp_dirs()


app = FastAPI(
    title="ZeminRisk Seismic Hazard & Impact API",
    description="Real-time ShakeMap and disaster response platform.",
    version="0.2.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=_app_lifespan,
)

_raw_cors = os.environ.get("ZEMIN_CORS_ORIGINS", "*").strip()
_cors_origins = [o.strip() for o in _raw_cors.split(",") if o.strip()] or ["*"]
_cors_credentials = "*" not in _cors_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EarthquakeEventRequest(BaseModel):
    magnitude: float = Field(..., ge=2.0, le=9.5, description="Moment magnitude (Mw)")
    depth_km: float = Field(..., ge=0.0, le=700.0, description="Focal depth in km")
    epicenter_lat: float = Field(..., ge=-90.0, le=90.0, description="Epicenter latitude")
    epicenter_lon: float = Field(..., ge=-180.0, le=180.0, description="Epicenter longitude")
    fault_mechanism: Literal["strike-slip", "normal", "reverse"] = "strike-slip"
    default_vs30: float = Field(
        default=360.0,
        ge=100.0,
        le=2500.0,
        description="Time-averaged shear wave velocity Vs30 (m/s)",
    )
    grid_resolution: int = Field(
        default=50, ge=10, le=200, description="Grid resolution (NxN points)"
    )
    assimilate_stations: bool = Field(
        default=True,
        description="Assimilate recorded AFAD/KOERI strong-motion stations via Residual Kriging",
    )
    scenario_key: str | None = Field(
        default=None,
        description="Scenario identifier ('pazarcik', 'elbistan', 'defne', 'marmara', or 'custom')",
    )
    fault_trace: list[tuple[float, float]] | None = Field(
        default=None,
        description="Optional explicit [(lon, lat), ...] surface rupture trace",
    )


class ShakeMapResponse(BaseModel):
    status: str
    metadata: dict[str, Any]
    geojson: dict[str, Any]


def evaluate_asb14_python_fallback(
    mw: float,
    r_jb_km: float,
    vs30: float,
    fault_mechanism: str = "strike-slip",
) -> tuple[float, float, float]:
    """Pure-Python Akkar, Sandikkaya & Bommer (2014) [OpenQuake AkkarEtAlRjb2014 parity].

    Returns ``(pga_g, pgv_cms, sigma_total_pga)`` using exact ASB14 coefficients from
    ``crates/zemin-core/src/gmpe_tables.rs``.
    """
    m = max(1.0, min(10.0, float(mw)))
    r = max(0.0, float(r_jb_km))
    mech = (fault_mechanism or "strike-slip").strip().lower()
    is_norm = mech == "normal"
    is_rev = mech in {"reverse", "thrust"}

    c1 = 6.75
    vref = 750.0
    vcon = 1000.0
    c_nl = 2.5
    n_nl = 3.2
    vs = max(100.0, min(vcon, float(vs30)))
    vs_ratio = vs / vref

    def _eval_row(
        a1: float,
        a2: float,
        a3: float,
        a4: float,
        a5: float,
        a6: float,
        a7: float,
        a8: float,
        a9: float,
        b1: float,
        b2: float,
        pga_ref_g: float,
    ) -> float:
        dm = m - c1
        slope = a2 if m <= c1 else a7
        mag_term = a1 + slope * dm + a3 * ((8.5 - m) ** 2)
        dist_term = (a4 + a5 * dm) * math.log(math.sqrt(r * r + a6 * a6))
        sof_term = a8 if is_norm else (a9 if is_rev else 0.0)
        ln_ref = mag_term + dist_term + sof_term
        site_lin = b1 * math.log(vs_ratio)
        if vs <= vref:
            vr_n = vs_ratio**n_nl
            site_nl = b2 * math.log((pga_ref_g + c_nl * vr_n) / ((pga_ref_g + c_nl) * vr_n))
        else:
            site_nl = 0.0
        return math.exp(ln_ref + site_lin + site_nl)

    dm = m - c1
    pga_slope = 0.0029 if m <= c1 else -0.5096
    pga_sof = -0.1091 if is_norm else (0.0937 if is_rev else 0.0)
    pga_ref_g = math.exp(
        1.85329
        + pga_slope * dm
        - 0.02807 * ((8.5 - m) ** 2)
        + (-1.23452 + 0.2529 * dm) * math.log(math.sqrt(r * r + 7.5 * 7.5))
        + pga_sof
    )

    pga_g = _eval_row(
        1.85329,
        0.0029,
        -0.02807,
        -1.23452,
        0.2529,
        7.5,
        -0.5096,
        -0.1091,
        0.0937,
        -0.41997,
        -0.28846,
        pga_ref_g,
    )
    pgv_cms = _eval_row(
        5.61201,
        0.0029,
        -0.0998,
        -0.98388,
        0.2529,
        7.5,
        -0.5096,
        -0.0616,
        0.063,
        -0.72057,
        -0.19688,
        pga_ref_g,
    )
    sigma_total = math.hypot(0.6201, 0.3501)
    return (
        max(1e-5, min(5.0, pga_g)),
        max(1e-4, min(300.0, pgv_cms)),
        sigma_total,
    )


def _match_2023_event_key(mag: float, lat: float, lon: float) -> str | None:
    refs = [
        ("pazarcik", 37.288, 37.043, 7.8),
        ("elbistan", 38.089, 37.203, 7.6),
        ("defne", 36.084, 36.126, 6.4),
    ]
    for key, rlat, rlon, rmag in refs:
        if haversine_km(lat, lon, rlat, rlon) <= 45.0 and abs(mag - rmag) <= 0.45:
            return key
    return None


def _point_to_trace_km(
    lon: float,
    lat: float,
    trace: list[tuple[float, float]] | None,
    epi_lon: float,
    epi_lat: float,
) -> float:
    if not trace or len(trace) < 2:
        return max(0.5, haversine_km(lat, lon, epi_lat, epi_lon))
    kx = 111.32 * max(0.2, math.cos(math.radians(lat)))
    ky = 110.57
    best = float("inf")
    for i in range(len(trace) - 1):
        ax, ay = (trace[i][0] - lon) * kx, (trace[i][1] - lat) * ky
        bx, by = (trace[i + 1][0] - lon) * kx, (trace[i + 1][1] - lat) * ky
        vx, vy = bx - ax, by - ay
        seg_sq = vx * vx + vy * vy
        if seg_sq <= 1e-9:
            d = math.hypot(ax, ay)
        else:
            t = max(0.0, min(1.0, (-ax * vx - ay * vy) / seg_sq))
            d = math.hypot(ax + t * vx, ay + t * vy)
        if d < best:
            best = d
    return max(0.5, best)


def _compute_mmi_worden12(
    pga_g: npt.NDArray[np.float64],
    pgv_cms: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    pga_cms2 = np.maximum(1e-4, pga_g * 980.665)
    log_pga = np.log10(pga_cms2)
    mmi_pga = np.where(log_pga <= 1.57, 1.78 + 1.55 * log_pga, -1.60 + 3.70 * log_pga)

    log_pgv = np.log10(np.maximum(0.01, pgv_cms))
    mmi_pgv = np.where(log_pgv <= 0.53, 3.78 + 1.80 * log_pgv, 3.29 + 2.72 * log_pgv)

    w = np.clip((mmi_pga - 4.5) / 2.5, 0.0, 1.0)
    mmi = np.where(mmi_pga < 4.5, mmi_pga, (1.0 - w) * mmi_pga + w * mmi_pgv)
    return np.asarray(np.clip(mmi, 1.0, 10.0), dtype=np.float64)


@app.get("/healthz")
async def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": "zeminrisk-api", "version": "0.2.0"}


@app.post("/api/v1/shakemap/simulate", response_model=ShakeMapResponse)
def simulate_shakemap(req: EarthquakeEventRequest) -> ShakeMapResponse:
    """Simulate ground motion field using Rust finite-fault ASB14 + 30m DEM Vs30 + Kriging."""
    from zemin.tile_service import resolve_fault_trace_with_source

    try:
        delta = 2.0
        min_lat = req.epicenter_lat - delta
        max_lat = req.epicenter_lat + delta
        min_lon = req.epicenter_lon - delta
        max_lon = req.epicenter_lon + delta
        nrows = req.grid_resolution
        ncols = req.grid_resolution

        lats = np.linspace(min_lat, max_lat, nrows, dtype=np.float64)
        lons = np.linspace(min_lon, max_lon, ncols, dtype=np.float64)
        grid_lon, grid_lat = np.meshgrid(lons, lats)
        flat_lons = grid_lon.ravel()
        flat_lats = grid_lat.ravel()
        grid_coords = np.column_stack([flat_lons, flat_lats])

        _, vs30_grid = get_site_lookup().sample_points(
            flat_lons, flat_lats, default_vs30=req.default_vs30
        )

        req_key = (req.scenario_key or "").strip().lower()
        is_custom = req_key == "custom"
        inferred_region = "istanbul" if req.epicenter_lat >= 39.5 else "antakya"
        matched_key = (
            None
            if (is_custom or req.fault_trace)
            else (
                req_key
                if req_key in {"pazarcik", "elbistan", "defne"}
                else _match_2023_event_key(
                    req.magnitude, req.epicenter_lat, req.epicenter_lon
                )
            )
        )
        effective_key = req_key or matched_key or "custom"
        rupture_trace, fault_source = resolve_fault_trace_with_source(
            inferred_region,
            scenario_key=effective_key,
            fault_trace=req.fault_trace,
            epicenter_lon=req.epicenter_lon,
            epicenter_lat=req.epicenter_lat,
            magnitude=req.magnitude,
        )

        stations_assimilated = 0
        inter_event_bias = 0.0

        try:
            import zemin_core  # type: ignore[import-untyped]

            pga_vec, pgv_vec, mmi_vec = zemin_core.compute_shakemap_grid(
                req.magnitude,
                req.depth_km,
                req.epicenter_lat,
                req.epicenter_lon,
                min_lat,
                max_lat,
                min_lon,
                max_lon,
                nrows,
                ncols,
                req.default_vs30,
                len(rupture_trace) >= 2,
                req.fault_mechanism,
                rupture_trace,
                vs30_grid.tolist(),
            )
            pga_arr = np.asarray(pga_vec, dtype=np.float64)
            pgv_arr = np.asarray(pgv_vec, dtype=np.float64)
            mmi_arr = np.asarray(mmi_vec, dtype=np.float64)

            if req.assimilate_stations and matched_key is not None and not is_custom:
                stations = load_real_strong_motion_stations(matched_key)
                if stations:
                    is_strike_or_rev = req.fault_mechanism != "normal"

                    def _station_gmpe_fn(st: StrongMotionStation) -> float:
                        r_jb = _point_to_trace_km(
                            st.lon,
                            st.lat,
                            rupture_trace,
                            req.epicenter_lon,
                            req.epicenter_lat,
                        )
                        raw = json.loads(
                            zemin_core.calc_gmpe(
                                req.magnitude,
                                req.depth_km,
                                is_strike_or_rev,
                                st.vs30,
                                r_jb,
                                req.fault_mechanism,
                            )
                        )
                        return float(raw.get("pga_g", 0.1))

                    assim = condition_shakemap_with_stations(
                        grid_coords,
                        pga_arr,
                        stations,
                        _station_gmpe_fn,
                        correlation_length_km=30.0,
                    )
                    ratio = assim.pga_conditioned_g / np.maximum(1e-5, pga_arr)
                    pga_arr = np.clip(assim.pga_conditioned_g, 1e-5, 4.5)
                    pgv_arr = np.clip(pgv_arr * ratio, 1e-4, 320.0)
                    mmi_arr = _compute_mmi_worden12(pga_arr, pgv_arr)
                    stations_assimilated = len(stations)
                    inter_event_bias = round(assim.inter_event_bias, 4)

            engine_label = (
                "zemin_core::rust+kriging"
                if stations_assimilated > 0
                else "zemin_core::rust"
            )
        except ImportError:
            engine_label = "python_fallback"
            pga_list = np.zeros(len(flat_lons), dtype=np.float64)
            pgv_list = np.zeros(len(flat_lons), dtype=np.float64)
            for idx in range(len(flat_lons)):
                r_jb = _point_to_trace_km(
                    float(flat_lons[idx]),
                    float(flat_lats[idx]),
                    rupture_trace,
                    req.epicenter_lon,
                    req.epicenter_lat,
                )
                pga_val, pgv_val, _ = evaluate_asb14_python_fallback(
                    req.magnitude,
                    r_jb,
                    float(vs30_grid[idx]),
                    req.fault_mechanism,
                )
                pga_list[idx] = pga_val
                pgv_list[idx] = pgv_val
            pga_arr = pga_list
            pgv_arr = pgv_list
            mmi_arr = _compute_mmi_worden12(pga_arr, pgv_arr)

        features: list[dict[str, Any]] = []
        for idx in range(len(flat_lons)):
            mmi_v = float(mmi_arr[idx])
            if mmi_v >= 4.0:
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "Point",
                            "coordinates": [
                                round(float(flat_lons[idx]), 4),
                                round(float(flat_lats[idx]), 4),
                            ],
                        },
                        "properties": {
                            "pga_g": round(float(pga_arr[idx]), 4),
                            "pgv_cms": round(float(pgv_arr[idx]), 2),
                            "mmi": round(mmi_v, 2),
                            "vs30_ms": round(float(vs30_grid[idx]), 1),
                        },
                    }
                )

        max_pga = float(np.max(pga_arr)) if len(pga_arr) > 0 else 0.0
        max_mmi = float(np.max(mmi_arr)) if len(mmi_arr) > 0 else 0.0
        return ShakeMapResponse(
            status="success",
            metadata={
                "magnitude": req.magnitude,
                "epicenter": [req.epicenter_lon, req.epicenter_lat],
                "max_pga_g": round(max_pga, 4),
                "max_mmi": round(max_mmi, 2),
                "total_points_evaluated": nrows * ncols,
                "points_exported": len(features),
                "stations_assimilated": stations_assimilated,
                "inter_event_bias": inter_event_bias,
                "engine": engine_label,
                "fault_source": fault_source,
                "fault_trace": rupture_trace,
                "engine_inputs": {
                    "engine_backend": engine_label,
                    "gmpe_model": "ASB14 (Akkar, Sandikkaya & Bommer 2014, OpenQuake parity)",
                    "scenario_key": effective_key,
                    "fault_source": fault_source,
                    "fault_trace_points": len(rupture_trace),
                    "magnitude": float(req.magnitude),
                    "depth_km": float(req.depth_km),
                    "epicenter": [float(req.epicenter_lon), float(req.epicenter_lat)],
                    "fault_mechanism": req.fault_mechanism,
                    "vs30_source": (
                        "Copernicus GLO-30 30m DEM Wald-Allen (with default_vs30 fallback)"
                    ),
                    "default_vs30": float(req.default_vs30),
                    "grid_resolution": f"{nrows}x{ncols}",
                    "grid_bbox": [
                        round(min_lon, 4),
                        round(min_lat, 4),
                        round(max_lon, 4),
                        round(max_lat, 4),
                    ],
                    "assimilate_stations": bool(req.assimilate_stations),
                    "stations_assimilated": stations_assimilated,
                    "kriging_correlation_km": 30.0 if stations_assimilated > 0 else None,
                },
            },
            geojson={
                "type": "FeatureCollection",
                "features": features,
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


class ResponseSpectrumRequest(BaseModel):
    magnitude: float = Field(default=7.8, ge=2.0, le=9.5)
    depth_km: float = Field(default=10.0, ge=0.0, le=100.0)
    lat: float = Field(default=36.202, ge=-90.0, le=90.0)
    lon: float = Field(default=36.160, ge=-180.0, le=180.0)
    epicenter_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    epicenter_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    vs30: float = Field(default=360.0, ge=50.0, le=2500.0)
    s_ds: float = Field(default=1.50, ge=0.05, le=3.0)
    s_d1: float = Field(default=0.45, ge=0.01, le=2.0)


@app.post("/api/v1/shakemap/response-spectrum")
def compute_response_spectrum(req: ResponseSpectrumRequest) -> dict[str, Any]:
    """Compute period-dependent response spectral acceleration Sa(T) and TBDY-2018 spectrum."""
    site_vs30 = req.vs30
    if abs(req.vs30 - 360.0) < 1e-3:
        _, vs_sampled = get_site_lookup().sample_points(
            np.array([req.lon], dtype=np.float64),
            np.array([req.lat], dtype=np.float64),
            default_vs30=req.vs30,
        )
        site_vs30 = float(vs_sampled[0])

    if req.epicenter_lat is not None and req.epicenter_lon is not None:
        matched = _match_2023_event_key(req.magnitude, req.epicenter_lat, req.epicenter_lon)
        trace = load_real_rupture_trace(matched) if matched else None
        if trace is None and req.magnitude >= 6.5:
            trace = find_nearest_fault_trace(req.epicenter_lat, req.epicenter_lon, max_dist_km=30.0)
        r_jb = _point_to_trace_km(
            req.lon, req.lat, trace, req.epicenter_lon, req.epicenter_lat
        )
    else:
        trace = (
            find_nearest_fault_trace(req.lat, req.lon, max_dist_km=60.0)
            if req.magnitude >= 6.5
            else None
        )
        r_jb = _point_to_trace_km(req.lon, req.lat, trace, 37.043, 37.288)

    try:
        import zemin_core

        spec_str = zemin_core.calc_response_spectrum(
            req.magnitude,
            req.depth_km,
            r_jb,
            site_vs30,
            req.s_ds,
            req.s_d1,
        )
        data: dict[str, Any] = json.loads(spec_str)
        data["status"] = "success"
        data["r_jb_km"] = round(r_jb, 2)
        data["site_vs30_ms"] = round(site_vs30, 1)
        data["engine"] = "zemin_core::rust"
        return data
    except ImportError:
        periods = [0.01, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]
        pga = 1.05
        sa_g = [
            (
                pga * (1.0 + 1.6 * math.exp(-((math.log(t) - math.log(0.25)) ** 2) / 0.6))
                if t > 0.02
                else pga
            )
            for t in periods
        ]
        tbdy_sa = [
            (
                req.s_ds
                if 0.06 <= t <= 0.30
                else (req.s_ds * (0.4 + 0.6 * t / 0.06) if t < 0.06 else req.s_d1 / t)
            )
            for t in periods
        ]
        return {
            "status": "success",
            "periods": periods,
            "sa_g": [round(x, 4) for x in sa_g],
            "tbdy_design_sa_g": [round(x, 4) for x in tbdy_sa],
            "pga_g": round(pga, 4),
            "pgv_cms": 115.0,
            "r_jb_km": round(r_jb, 2),
            "site_vs30_ms": round(site_vs30, 1),
            "engine": "python_fallback",
        }


class InSARDpmRequest(BaseModel):
    min_lon: float = Field(default=35.9)
    min_lat: float = Field(default=35.9)
    max_lon: float = Field(default=36.4)
    max_lat: float = Field(default=36.4)
    epicenter_lon: float = Field(default=36.160)
    epicenter_lat: float = Field(default=36.202)
    magnitude: float = Field(default=7.8, ge=3.0, le=9.5)
    resolution: int = Field(default=40, ge=10, le=100)


@app.post("/api/v1/insar/simulate-dpm")
def simulate_insar_endpoint(req: InSARDpmRequest) -> dict[str, Any]:
    """Return real Sentinel-1A InSAR Damage Proxy Map or calibrated coherence-loss field."""
    from zemin.insar import get_real_or_simulated_dpm

    bounds = (req.min_lon, req.min_lat, req.max_lon, req.max_lat)
    epicenter = (req.epicenter_lon, req.epicenter_lat)
    res, data_source = get_real_or_simulated_dpm(
        bounds=bounds,
        epicenter=epicenter,
        magnitude=req.magnitude,
        nrows=req.resolution,
        ncols=req.resolution,
    )
    features = []
    nrows, ncols = res.dpm.shape
    dlon = (req.max_lon - req.min_lon) / ncols
    dlat = (req.max_lat - req.min_lat) / nrows

    for r in range(nrows):
        lat0 = req.max_lat - (r + 1) * dlat
        lat1 = req.max_lat - r * dlat
        for c in range(ncols):
            val = float(res.dpm[r, c])
            if val > 0.25:
                lon0 = req.min_lon + c * dlon
                lon1 = req.min_lon + (c + 1) * dlon
                poly_coords = [
                    [round(lon0, 5), round(lat0, 5)],
                    [round(lon1, 5), round(lat0, 5)],
                    [round(lon1, 5), round(lat1, 5)],
                    [round(lon0, 5), round(lat1, 5)],
                    [round(lon0, 5), round(lat0, 5)],
                ]
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": [poly_coords]},
                        "properties": {
                            "dpm": round(val, 3),
                            "loss_percent": round(val * 100),
                            "severity": (
                                "Critical"
                                if val > 0.65
                                else ("Heavy" if val > 0.45 else "Moderate")
                            ),
                        },
                    }
                )

    return {
        "status": "success",
        "data_source": data_source,
        "severe_damage_ratio": round(res.severe_damage_ratio, 4),
        "resolution_deg": round(res.resolution_deg, 6),
        "mean_dpm": round(float(res.dpm.mean()), 4),
        "max_dpm": round(float(res.dpm.max()), 4),
        "bounds": list(res.bounds),
        "geojson": {
            "type": "FeatureCollection",
            "features": features,
        },
    }


@app.get("/api/v1/insar/stac-scenes")
def get_insar_stac_scenes_endpoint() -> dict[str, Any]:
    """Return Sentinel-1A Planetary Computer STAC acquisitions covering Antakya."""
    from zemin.insar import get_cached_or_live_stac_scenes

    return get_cached_or_live_stac_scenes()


class DamageAssessmentRequest(BaseModel):
    pga_g: float = Field(default=0.65, ge=0.0, le=3.5)
    building_count: int = Field(default=30, ge=5, le=500)


class RealBuildingsDamageRequest(BaseModel):
    region: Literal["antakya", "istanbul"] = "antakya"
    pga_g: float = Field(default=1.05, ge=0.0, le=3.5)
    max_buildings: int = Field(default=500, ge=5, le=25000)
    include_insar: bool = Field(default=True)


class MultiHazardDamageRequest(BaseModel):
    pga_g: float = Field(default=0.65, ge=0.01, le=3.0)
    lpi_average: float = Field(default=15.0, ge=0.0, le=50.0)
    building_count: int = Field(default=30, ge=5, le=500)
    include_insar: bool = Field(default=True)


def _format_damage_response(
    assessed: Any,
    pga_input_g: float,
    data_source: str,
    region: str = "antakya",
) -> dict[str, Any]:
    geojson_data: dict[str, Any] = json.loads(assessed.to_json())
    total_fatalities = float(assessed["estimated_fatalities"].sum())
    collapsed_count = int((assessed["damage_grade"] == "D4_Collapse").sum())
    extensive_count = int((assessed["damage_grade"] == "D3_Extensive").sum())
    return {
        "status": "success",
        "data_source": data_source,
        "region": region,
        "summary": {
            "total_buildings": len(assessed),
            "collapsed_buildings": collapsed_count,
            "extensive_buildings": extensive_count,
            "estimated_fatalities": round(total_fatalities, 1),
            "pga_input_g": pga_input_g,
        },
        "geojson": geojson_data,
    }


@app.post("/api/v1/damage/sample-antakya")
def assess_sample_buildings_endpoint(
    req: DamageAssessmentRequest,
) -> dict[str, Any]:
    """Run multi-hazard structural damage assessment on real Antakya OSM buildings."""
    from zemin.damage import assess_real_urban_damage

    assessed = assess_real_urban_damage(
        region="antakya",
        pga_g=req.pga_g,
        max_buildings=req.building_count,
        include_insar=True,
    )
    return _format_damage_response(
        assessed,
        pga_input_g=req.pga_g,
        data_source="OpenStreetMap + Copernicus DEM Vs30 + Sentinel-1A DPM",
        region="antakya",
    )


@app.post("/api/v1/damage/real-buildings")
def assess_real_buildings_endpoint(
    req: RealBuildingsDamageRequest,
) -> dict[str, Any]:
    """Run site-modulated damage assessment on real Antakya or Istanbul OSM buildings."""
    from zemin.damage import assess_real_urban_damage

    assessed = assess_real_urban_damage(
        region=req.region,
        pga_g=req.pga_g,
        max_buildings=req.max_buildings,
        include_insar=req.include_insar,
    )
    source_desc = (
        "OpenStreetMap + Copernicus DEM Vs30 + Sentinel-1A DPM"
        if req.region == "antakya" and req.include_insar
        else "OpenStreetMap + Copernicus DEM Vs30"
    )
    return _format_damage_response(
        assessed,
        pga_input_g=req.pga_g,
        data_source=source_desc,
        region=req.region,
    )


@app.post("/api/v1/damage/multi-hazard")
def assess_multi_hazard_endpoint(
    req: MultiHazardDamageRequest,
) -> dict[str, Any]:
    """Assess multi-hazard building vulnerability combining shaking and soil liquefaction."""
    from zemin.damage import assess_multi_hazard_damage, load_real_osm_buildings

    blds = load_real_osm_buildings("antakya", max_count=req.building_count)
    dpm_arr = (
        np.random.default_rng(42).uniform(0.3, 0.9, size=len(blds))
        if req.include_insar
        else None
    )

    assessed = assess_multi_hazard_damage(
        blds,
        pga_g=req.pga_g,
        lpi_values=req.lpi_average,
        dpm_values=dpm_arr,
    )

    geojson_data = json.loads(assessed.to_json())

    total_fatalities = float(assessed["estimated_fatalities"].sum())
    collapsed_count = int((assessed["damage_grade"] == "D4_Collapse").sum())
    modes = assessed["primary_failure_mode"].value_counts().to_dict()

    return {
        "status": "success",
        "summary": {
            "total_buildings": len(assessed),
            "collapsed_buildings": collapsed_count,
            "estimated_fatalities": round(total_fatalities, 1),
            "pga_input_g": req.pga_g,
            "lpi_average": req.lpi_average,
            "failure_modes": modes,
        },
        "geojson": geojson_data,
    }


class IsochroneRequest(BaseModel):
    center_lon: float = Field(default=36.160)
    center_lat: float = Field(default=36.202)
    cutoff_minutes: float = Field(default=10.0, ge=1.0, le=60.0)
    pga_g: float = Field(default=0.85, ge=0.0, le=3.5)


class EvacuationRouteRequest(BaseModel):
    origin_lon: float = Field(default=36.154)
    origin_lat: float = Field(default=36.211)
    dest_lon: float = Field(default=36.1428)
    dest_lat: float = Field(default=36.2165)
    pga_g: float = Field(default=1.05, ge=0.0, le=3.5)
    debris_cleared: bool = Field(default=False)
    region: Literal["antakya", "istanbul"] = "antakya"
    num_realizations: int = Field(default=80, ge=10, le=300)


class MonteCarloRoutingRequest(BaseModel):
    origin_node: int = Field(default=0, ge=0)
    destination_node: int = Field(default=24, ge=0)
    grid_size: int = Field(default=5, ge=3, le=10)
    pga_center: float = Field(default=0.75, ge=0.05, le=3.0)
    num_realizations: int = Field(default=100, ge=10, le=500)
    seed: int = Field(default=42)


@app.post("/api/v1/routing/evacuate")
def compute_evacuation_route_endpoint(req: EvacuationRouteRequest) -> dict[str, Any]:
    """Compute real OSM street-level evacuation corridor under earthquake debris blockage."""
    from zemin.routing import compute_real_evacuation_route

    return compute_real_evacuation_route(
        origin_lon=req.origin_lon,
        origin_lat=req.origin_lat,
        dest_lon=req.dest_lon,
        dest_lat=req.dest_lat,
        pga_g=req.pga_g,
        debris_cleared=req.debris_cleared,
        region=req.region,
        num_realizations=req.num_realizations,
    )


@app.post("/api/v1/routing/monte-carlo")
def monte_carlo_routing_endpoint(req: MonteCarloRoutingRequest) -> dict[str, Any]:
    """Simulate stochastic evacuation routing under debris blockage using Monte Carlo trials."""
    from zemin.routing import create_sample_antakya_road_grid

    grid = create_sample_antakya_road_grid(
        grid_n=req.grid_size,
        pga_center=req.pga_center,
    )

    dest = min(req.destination_node, req.grid_size * req.grid_size - 1)
    orig = min(req.origin_node, req.grid_size * req.grid_size - 1)

    result = grid.simulate_monte_carlo_routing(
        origin=orig,
        destination=dest,
        num_realizations=req.num_realizations,
        seed=req.seed,
    )

    path_coords = [
        [grid.nodes[nid].lon, grid.nodes[nid].lat]
        for nid in result.primary_robust_path
        if nid in grid.nodes
    ]

    path_feature = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": path_coords},
        "properties": {
            "origin": orig,
            "destination": dest,
            "mean_travel_time_sec": result.mean_travel_time_sec,
            "p95_travel_time_sec": result.p95_travel_time_sec,
            "connectivity_reliability": result.connectivity_reliability,
        },
    }

    return {
        "status": "success",
        "summary": {
            "origin": orig,
            "destination": dest,
            "num_realizations": result.num_realizations,
            "successful_realizations": result.successful_realizations,
            "connectivity_reliability": result.connectivity_reliability,
            "mean_travel_time_sec": result.mean_travel_time_sec,
            "median_travel_time_sec": result.median_travel_time_sec,
            "p90_travel_time_sec": result.p90_travel_time_sec,
            "p95_travel_time_sec": result.p95_travel_time_sec,
            "std_travel_time_sec": result.std_travel_time_sec,
            "path_selection_frequencies": result.path_selection_frequencies,
            "edge_criticality_index": result.edge_criticality_index,
        },
        "robust_path_geojson": path_feature,
    }


@app.post("/api/v1/routing/isochrone")
def compute_isochrone_endpoint(req: IsochroneRequest) -> dict[str, Any]:
    """Compute emergency reachability isochrone on real OSM streets under debris blockage."""
    from shapely.geometry import mapping

    from zemin.routing import (
        create_sample_antakya_road_grid,
        generate_isochrone_polygon,
        load_real_osm_road_graph,
    )

    in_antakya = 36.10 <= req.center_lon <= 36.24 and 36.14 <= req.center_lat <= 36.28
    in_istanbul = 28.82 <= req.center_lon <= 28.94 and 40.95 <= req.center_lat <= 41.02

    poly = None
    data_source = "Synthetic Street Grid"
    if in_antakya or in_istanbul:
        region = "istanbul" if in_istanbul else "antakya"
        graph = load_real_osm_road_graph(region=region, pga_g=req.pga_g, force_bidirectional=True)
        if graph.nodes:
            closest_node = min(
                graph.nodes.keys(),
                key=lambda nid: (
                    (graph.nodes[nid].lat - req.center_lat) ** 2
                    + (graph.nodes[nid].lon - req.center_lon) ** 2
                ),
            )
            poly = generate_isochrone_polygon(graph, closest_node, req.cutoff_minutes)
            if poly is not None:
                data_source = f"OpenStreetMap {region.title()} Road Graph"

    if poly is None:
        grid = create_sample_antakya_road_grid(
            center_lon=req.center_lon, center_lat=req.center_lat, grid_n=7
        )
        closest_node = min(
            grid.nodes.keys(),
            key=lambda nid: (
                (grid.nodes[nid].lat - req.center_lat) ** 2
                + (grid.nodes[nid].lon - req.center_lon) ** 2
            ),
        )
        poly = generate_isochrone_polygon(grid, closest_node, req.cutoff_minutes)

    if poly is None:
        raise HTTPException(status_code=400, detail="Could not form polygon from reachable nodes")

    return {
        "status": "success",
        "data_source": data_source,
        "cutoff_minutes": req.cutoff_minutes,
        "isochrone_geojson": mapping(poly),
    }


# =========================================================================
# OGC API Features (ISO 19168-1) Standards Implementation
# =========================================================================


@app.get("/conformance")
@app.get("/ogc/conformance")
def ogc_conformance_endpoint() -> dict[str, list[str]]:
    """Declare conformance with OGC API Features Part 1: Core requirements."""
    return get_ogc_conformance()


@app.get("/collections")
@app.get("/ogc/collections")
def ogc_collections_endpoint(request: Request) -> dict[str, Any]:
    """Catalog of spatial collections available via OGC API."""
    base_url = str(request.base_url).rstrip("/")
    return get_ogc_collections_metadata(base_url)


@app.get("/collections/active-faults/items")
@app.get("/ogc/collections/active-faults/items")
@app.get("/api/v1/faults/mta-active")
def get_active_faults_items(
    bbox: str | None = Query(default=None, description="min_lon,min_lat,max_lon,max_lat"),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return GEM/MTA Active Tectonic Faults as standard OGC GeoJSON FeatureCollection."""
    parsed_bbox: tuple[float, float, float, float] | None = None
    if bbox:
        try:
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) == 4:
                parsed_bbox = (parts[0], parts[1], parts[2], parts[3])
        except ValueError as err:
            raise HTTPException(
                status_code=400,
                detail="Invalid bbox format. Expected min_lon,min_lat,max_lon,max_lat",
            ) from err
    return get_active_faults_geojson(bbox=parsed_bbox, limit=limit, offset=offset)


@app.get("/collections/strong-motion-stations/items")
@app.get("/ogc/collections/strong-motion-stations/items")
@app.get("/api/v1/stations/afad-2023")
def get_strong_motion_stations(
    event: str = Query(
        default="pazarcik",
        description="Event key: pazarcik, elbistan, defne, or all",
    ),
) -> dict[str, Any]:
    """Return real AFAD/KOERI strong-motion station records as OGC GeoJSON FeatureCollection."""
    return stations_to_geojson(load_real_strong_motion_stations(event))


class LiquefactionSimRequest(BaseModel):
    pga_g: float = Field(default=1.05, ge=0.05, le=3.0)
    magnitude: float = Field(default=7.8, ge=4.0, le=9.5)
    region: str = "antakya"


@app.post("/api/v1/liquefaction/simulate")
def simulate_liquefaction_endpoint(
    req: LiquefactionSimRequest | None = None,
    pga_g: float | None = Query(default=None, ge=0.05, le=3.0),
    magnitude: float | None = Query(default=None, ge=4.0, le=9.5),
    region: str | None = Query(default=None),
) -> dict[str, Any]:
    """Simulate Soil Liquefaction Susceptibility and LPI from JSON body or query params."""
    from zemin.liquefaction import generate_asi_basin_liquefaction_geojson

    eff_pga = pga_g if pga_g is not None else (req.pga_g if req is not None else 1.05)
    eff_mag = magnitude if magnitude is not None else (req.magnitude if req is not None else 7.8)
    eff_reg = region if region is not None else (req.region if req is not None else "antakya")
    return generate_asi_basin_liquefaction_geojson(
        pga_g=eff_pga, magnitude=eff_mag, region=eff_reg
    )


@app.get("/collections/liquefaction-zones/items")
@app.get("/ogc/collections/liquefaction-zones/items")
def get_liquefaction_zones(
    pga_g: float = Query(default=1.05, ge=0.05, le=3.0),
    magnitude: float = Query(default=7.8, ge=4.0, le=9.5),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return Soil Liquefaction Susceptibility and LPI as OGC GeoJSON FeatureCollection."""
    from zemin.liquefaction import generate_asi_basin_liquefaction_geojson

    return generate_asi_basin_liquefaction_geojson(
        pga_g=pga_g, magnitude=magnitude, region=region
    )


# =========================================================================
# Enterprise Endpoints: TBDY-2018 Spectrum, Critical Infrastructure, Executive Report
# =========================================================================


class TbdySpectrumRequest(BaseModel):
    ss: float = Field(
        default=1.50, ge=0.0, le=4.0, description="Short-period map spectral acceleration Ss"
    )
    s1: float = Field(default=0.45, ge=0.0, le=2.0, description="1.0s map spectral acceleration S1")
    site_class: Literal["ZA", "ZB", "ZC", "ZD", "ZE"] = "ZD"
    r_factor: float = Field(
        default=7.0, ge=1.0, le=10.0, description="Structural behavior factor R"
    )
    i_factor: float = Field(default=1.0, ge=1.0, le=1.5, description="Building importance factor I")
    building_height_m: float = Field(
        default=24.0, ge=2.0, le=200.0, description="Building height in meters"
    )
    structural_system: str = Field(
        default="rc_frame", description="rc_frame, steel_frame, masonry, etc."
    )


@app.post("/api/v1/spectrum/tbdy2018")
def calculate_spectrum_endpoint(req: TbdySpectrumRequest) -> dict[str, Any]:
    """Calculate TBDY-2018 Chapter 2 design spectrum, site coefficients and demand."""
    from zemin.spectrum import calculate_tbdy2018_spectrum

    res = calculate_tbdy2018_spectrum(
        ss=req.ss,
        s1=req.s1,
        site_class=req.site_class,
        r_factor=req.r_factor,
        i_factor=req.i_factor,
        building_height_m=req.building_height_m,
        structural_system=req.structural_system,
    )
    return res.model_dump()


@app.get("/api/v1/infrastructure/critical")
@app.get("/collections/critical-infrastructure/items")
def get_critical_infrastructure_endpoint(
    current_pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return critical hospitals, fire stations, bridges and shelters with status."""
    from zemin.infrastructure import get_critical_infrastructure_geojson

    return get_critical_infrastructure_geojson(current_pga_g=current_pga_g, region=region)


class ExecutiveReportRequest(BaseModel):
    pga_g: float = Field(default=1.05, ge=0.05, le=3.0)
    scenario_name: str = Field(default="6 Şubat 2023 Pazarcık Depremi (Mw 7.8)")


@app.post("/api/v1/report/executive-summary")
def generate_executive_report_endpoint(req: ExecutiveReportRequest) -> dict[str, Any]:
    """Generate comprehensive disaster loss, debris, shelter and SAR priority report."""
    from zemin.executive_report import generate_executive_disaster_report

    report = generate_executive_disaster_report(
        pga_g=req.pga_g,
        scenario_name=req.scenario_name,
    )
    return report.model_dump()


@app.get("/api/v1/scenarios/catalog")
def get_scenarios_catalog_endpoint() -> list[dict[str, Any]]:
    """Return catalog of historical and benchmark earthquake scenarios."""
    from zemin.scenarios import SCENARIO_CATALOG

    return [s.model_dump() for s in SCENARIO_CATALOG]


# =========================================================================
# Geotechnical Boreholes & 4D Dynamic Wave Propagation Endpoints
# =========================================================================


@app.get("/api/v1/geotech/boreholes")
@app.get("/collections/boreholes/items")
def get_boreholes_endpoint(
    current_pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return geotechnical borehole locations as standard OGC GeoJSON FeatureCollection."""
    from zemin.boreholes import get_boreholes_geojson

    return get_boreholes_geojson(pga_g=current_pga_g, region=region)


@app.get("/api/v1/geotech/borehole/{borehole_id}")
def get_borehole_detail_endpoint(
    borehole_id: str,
    current_pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return comprehensive geotechnical borehole log, stratigraphy and FS_liq curve."""
    from zemin.boreholes import generate_boreholes

    bhs = generate_boreholes(pga_g=current_pga_g, region="all")
    for b in bhs:
        if b.id.upper() == borehole_id.upper():
            return b.model_dump()

    raise HTTPException(status_code=404, detail=f"Borehole '{borehole_id}' not found")


class WavePropagationRequest(BaseModel):
    elapsed_time_sec: float = Field(default=25.0, ge=0.0, le=180.0)
    pga_g: float = Field(default=1.05, ge=0.05, le=3.0)
    epicenter_lon: float = Field(default=37.043)
    epicenter_lat: float = Field(default=37.288)
    region: str = "antakya"


@app.post("/api/v1/simulation/wavefront")
def compute_wavefront_endpoint(req: WavePropagationRequest) -> dict[str, Any]:
    """Compute moving rupture front and expanding wavefront circles at elapsed time t."""
    from zemin.wave_propagation import compute_wave_propagation_state

    state = compute_wave_propagation_state(
        elapsed_time_sec=req.elapsed_time_sec,
        epicenter_lon=req.epicenter_lon,
        epicenter_lat=req.epicenter_lat,
        pga_g=req.pga_g,
        region=req.region,
    )
    return state.model_dump()


@app.get("/api/v1/seismic/live-events")
def get_live_seismic_events_endpoint(
    min_magnitude: float = Query(default=3.0, ge=1.0, le=9.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Fetch live real-time AFAD/EMSC/USGS earthquakes with basin early-warning metrics."""
    from zemin.live_seismic import fetch_live_or_catalog_events

    events = fetch_live_or_catalog_events(min_magnitude=min_magnitude, region=region)
    return {"count": len(events), "events": events}


@app.get("/api/v1/scenarios/comparison-matrix")
def get_scenario_matrix_endpoint(
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Side-by-side benchmark earthquake scenario comparative impact matrix."""
    from zemin.scenario_matrix import get_scenario_comparison_matrix

    return get_scenario_comparison_matrix(region=region)


@app.get("/api/v1/export/damage.geojson")
def export_damage_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
    scenario_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """Download building stock damage assessment as RFC 7946 GeoJSON."""
    from zemin.export_engine import export_building_damage_geojson

    try:
        return export_building_damage_geojson(
            pga_g=pga_g, region=region, scenario_id=scenario_id
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/export/boreholes.geojson")
def export_boreholes_geojson_endpoint(
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Download geotechnical boreholes as RFC 7946 GeoJSON."""
    from zemin.export_engine import export_boreholes_geojson

    return export_boreholes_geojson(region=region)


@app.get("/api/v1/export/critical-facilities.geojson")
def export_critical_facilities_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Download critical infrastructure lifelines as RFC 7946 GeoJSON."""
    from zemin.export_engine import export_critical_facilities_geojson

    return export_critical_facilities_geojson(pga_g=pga_g, region=region)


@app.get("/api/v1/export/disaster-summary.csv")
def export_disaster_csv_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
    scenario_id: str | None = Query(default=None),
) -> Response:
    """Download disaster, rubble, and shelter matrix as CSV."""
    from zemin.export_engine import export_neighborhood_disaster_csv

    try:
        csv_content = export_neighborhood_disaster_csv(
            pga_g=pga_g, region=region, scenario_id=scenario_id
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    suffix = f"{region}_{scenario_id}" if scenario_id else f"{pga_g:.2f}g"
    filename = f"zeminrisk_disaster_summary_{suffix}.csv"
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.get("/api/v1/export/scenario-pack.zip")
def export_scenario_zip_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
    scenario_id: str | None = Query(default=None),
) -> Response:
    """Download complete multi-layer GIS package bundle as ZIP archive."""
    from zemin.export_engine import create_scenario_zip_bundle

    try:
        zip_bytes = create_scenario_zip_bundle(
            pga_g=pga_g, region=region, scenario_id=scenario_id
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    zip_name = f"zeminrisk_gis_bundle_{region}_{pga_g:.2f}g.zip"
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={zip_name}"},
    )


@app.get("/api/v1/utilities/network")
def get_utilities_network_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return underground utility pipeline network as GeoJSON with ALA-2001 damage states."""
    from zemin.utilities import get_utility_network_geojson

    return get_utility_network_geojson(pga_g=pga_g, region=region)


@app.get("/api/v1/utilities/summary")
def get_utilities_summary_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return municipal water breaks, pressure loss, and gas hazard evaluation."""
    from zemin.utilities import assess_all_utility_networks

    return assess_all_utility_networks(pga_g=pga_g, region=region)


@app.get("/api/v1/logistics/debris-dispatch")
def get_debris_logistics_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return debris removal hauling dispatch plan, fleet requirements, and site capacities."""
    from zemin.debris_logistics import optimize_debris_logistics

    return optimize_debris_logistics(pga_g=pga_g)


@app.get("/api/v1/hazards/secondary-cascade")
def get_secondary_hazards_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    wind_speed_km_h: float = Query(default=22.0, ge=0.0, le=120.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return post-earthquake fire ignitions, spread radius, and secondary cascade risk."""
    from zemin.secondary_hazards import calculate_secondary_hazards

    return calculate_secondary_hazards(
        pga_g=pga_g, wind_speed_km_h=wind_speed_km_h, region=region
    )


class RetrofitEvaluateRequest(BaseModel):
    building_id: str = "BLD-CEB-042"
    typology: str = "RC_Frame"
    floors: int = 6
    total_area_m2: float = 1400.0
    pga_g: float = 1.05
    strategy_id: str = "STEEL_BRACING"


class RemediateBoreholeRequest(BaseModel):
    borehole_id: str = "SK-01"
    technique_id: str = "JET_GROUTING"
    pga_g: float = 1.05


@app.get("/api/v1/retrofit/strategies")
def get_retrofit_strategies_endpoint() -> list[dict[str, Any]]:
    """Return available structural strengthening and retrofit strategies."""
    from zemin.retrofit_engine import RETROFIT_STRATEGIES

    return [s.model_dump() for s in RETROFIT_STRATEGIES]


@app.post("/api/v1/retrofit/evaluate-building")
def evaluate_building_retrofit_endpoint(req: RetrofitEvaluateRequest) -> dict[str, Any]:
    """Evaluate financial BCR, avoided collapse, and cost for retrofitting a specific building."""
    from zemin.retrofit_engine import evaluate_building_retrofit

    result = evaluate_building_retrofit(
        building_id=req.building_id,
        typology=req.typology,
        floors=req.floors,
        total_area_m2=req.total_area_m2,
        pga_g=req.pga_g,
        strategy_id=req.strategy_id,
    )
    return result.model_dump()


@app.get("/api/v1/retrofit/portfolio")
def get_retrofit_portfolio_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    building_count: int = Query(default=1500, ge=10, le=50000),
) -> dict[str, Any]:
    """Evaluate district-wide portfolio retrofitting mitigation investment options."""
    from zemin.retrofit_engine import evaluate_portfolio_mitigation

    return evaluate_portfolio_mitigation(pga_g=pga_g, building_count=building_count)


@app.get("/api/v1/geotech/remediation-techniques")
def get_remediation_techniques_endpoint() -> list[dict[str, Any]]:
    """Return catalog of geotechnical ground improvement techniques."""
    from zemin.soil_remediation import get_available_remediation_techniques

    return get_available_remediation_techniques()


@app.post("/api/v1/geotech/remediate-borehole")
def remediate_borehole_endpoint(req: RemediateBoreholeRequest) -> dict[str, Any]:
    """Apply ground remediation to borehole and recalculate Vs30, FS_liq, and LPI."""
    from zemin.soil_remediation import apply_ground_remediation

    result = apply_ground_remediation(
        borehole_id=req.borehole_id,
        technique_id=req.technique_id,
        pga_g=req.pga_g,
    )
    return result.model_dump()


@app.get("/api/v1/sar/incident-board")
def get_sar_incident_board_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return INSARAG / AFAD operational Urban Search & Rescue commander incident data."""
    from zemin.usar_command import get_usar_incident_board

    return get_usar_incident_board(pga_g=pga_g)


@app.get("/api/v1/sar/incident-geojson")
def get_sar_incident_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return GeoJSON of USAR command posts and acoustic detection points."""
    from zemin.usar_command import get_usar_geojson

    return get_usar_geojson(pga_g=pga_g)


@app.get("/api/v1/shm/stations")
def get_shm_stations_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> list[dict[str, Any]]:
    """Return list of instrumented critical structures with real-time SHM safety tags."""
    from zemin.shm_sensors import get_shm_stations

    stations = get_shm_stations(pga_g=pga_g, region=region)
    return [s.model_dump() for s in stations]


@app.get("/api/v1/shm/stations-geojson")
def get_shm_stations_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return GeoJSON FeatureCollection of all SHM instrumented buildings."""
    from zemin.shm_sensors import get_shm_stations_geojson

    return get_shm_stations_geojson(pga_g=pga_g, region=region)


@app.get("/api/v1/shm/summary")
def get_shm_summary_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return citywide structural health monitoring network summary."""
    from zemin.shm_sensors import get_shm_network_summary

    return get_shm_network_summary(pga_g=pga_g, region=region).model_dump()


@app.get("/api/v1/shm/telemetry/{station_id}")
def get_shm_telemetry_endpoint(
    station_id: str,
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    region: str = Query(default="all"),
) -> dict[str, Any]:
    """Return detailed real-time waveform telemetry and FFT power spectrum for a station."""
    from zemin.shm_sensors import get_shm_telemetry_detail

    detail = get_shm_telemetry_detail(station_id=station_id, pga_g=pga_g, region=region)
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail=f"SHM station '{station_id}' not found in instrumented network",
        )
    return detail.model_dump()


@app.get("/api/v1/geotech/stratigraphy/profile")
def get_stratigraphy_profile_endpoint(
    lat: float = Query(default=36.202, ge=25.0, le=45.0),
    lon: float = Query(default=36.160, ge=25.0, le=45.0),
    region: str | None = Query(default=None),
) -> dict[str, Any]:
    """Return continuous 3D geotechnical stratigraphy and site resonance period at coordinates."""
    from zemin.stratigraphy import interpolate_subsurface_profile

    try:
        return interpolate_subsurface_profile(lat=lat, lon=lon, region=region).model_dump()
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/geotech/stratigraphy/3d-fence")
def get_stratigraphy_fence_endpoint(
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Return longitudinal 3D fence profile diagram across the target basin."""
    from zemin.stratigraphy import get_fence_diagram_transect

    return get_fence_diagram_transect(region=region).model_dump()


@app.get("/api/v1/shelter/optimization")
def get_shelter_optimization_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Run capacitated multi-criteria emergency shelter allocation algorithm."""
    from zemin.shelter_allocation import solve_shelter_allocation

    return solve_shelter_allocation(pga_g=pga_g).model_dump()


class TransectRequest(BaseModel):
    coords: list[list[float]] | None = None
    num_points: int = Field(default=60, ge=10, le=200)
    pga_g: float = Field(default=1.05, ge=0.0, le=3.5)
    region: str = "antakya"


@app.post("/api/v1/geotech/transect")
def compute_transect_endpoint(req: TransectRequest) -> dict[str, Any]:
    """Compute continuous topographic and subsurface cross-section from 30m Copernicus DEM."""
    from zemin.stratigraphy import compute_topographic_transect

    return compute_topographic_transect(
        coords=req.coords,
        num_points=req.num_points,
        pga_g=req.pga_g,
        region=req.region,
    )


@app.get("/api/v1/data/provenance")
def get_data_provenance_endpoint() -> dict[str, Any]:
    """Return authoritative ingested real-data manifest and record counts."""
    manifest_path = REAL_DATA_DIR / "manifest.json"
    if not manifest_path.exists():
        return {
            "status": "uninitialized",
            "datasets": {},
            "summary": {
                "osm_buildings_total": 0,
                "osm_road_edges_total": 0,
                "strong_motion_stations_total": 0,
                "active_fault_segments": 0,
                "copernicus_dem_regions": 0,
                "sentinel1_stac_scenes": 0,
            },
        }
    with open(manifest_path, encoding="utf-8") as f:
        manifest: dict[str, Any] = json.load(f)

    ds = manifest.get("datasets", {})
    osm = ds.get("osm_urban_twins", {})
    ant = osm.get("antakya", {})
    ist = osm.get("istanbul", {})
    s1 = ds.get("sentinel1_antakya_dpm", {})
    sm = ds.get("usgs_afad_2023_shakemaps", {})
    flt = ds.get("gem_turkey_active_faults", {})
    dem = ds.get("copernicus_dem_vs30", {})

    return {
        "status": "real_data_active",
        "generated_at_utc": manifest.get("generated_at_utc"),
        "summary": {
            "osm_buildings_total": int(ant.get("buildings", 0)) + int(ist.get("buildings", 0)),
            "osm_road_edges_total": int(ant.get("road_edges", 0)) + int(ist.get("road_edges", 0)),
            "strong_motion_stations_total": int(sm.get("stations_total", 0)),
            "active_fault_segments": int(flt.get("fault_segments", 0)),
            "copernicus_dem_regions": len(dem),
            "sentinel1_stac_scenes": len(s1.get("stac_scenes", [])),
        },
        "datasets": ds,
    }


# ---------------------------------------------------------------------------
# High-Scale Zero-Truncation City Assessment, MVT Tiles, DuckDB & Exports
# ---------------------------------------------------------------------------


class CityAssessRequest(BaseModel):
    region: str = "antakya"
    scenario_key: str | None = None
    magnitude: float = Field(default=7.5, ge=3.5, le=9.5)
    depth_km: float = Field(default=10.0, ge=1.0, le=100.0)
    epicenter_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    epicenter_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    fault_mechanism: Literal["strike-slip", "normal", "reverse"] = "strike-slip"
    fault_trace: list[tuple[float, float]] | None = None
    fast_mode: bool = Field(default=True)
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = "NIGHT"
    use_csm: bool = Field(default=False)
    try_per_usd: float = Field(default=34.5, gt=0.0)
    enable_directivity: bool = Field(default=False)
    topo_st: float = Field(default=1.0, ge=0.8, le=1.6)
    kriging_pga_multiplier: float = Field(default=1.0, ge=0.5, le=2.0)
    lpi_default: float = Field(default=0.0, ge=0.0, le=60.0)


def _parse_bbox_param(bbox: str | None) -> tuple[float, float, float, float] | None:
    if bbox is None or not bbox.strip():
        return None
    parts = [p.strip() for p in bbox.split(",")]
    if len(parts) != 4:
        raise HTTPException(
            status_code=400,
            detail="bbox must have 4 comma-separated floats: min_lon,min_lat,max_lon,max_lat",
        )
    try:
        vals = tuple(float(p) for p in parts)
        return (vals[0], vals[1], vals[2], vals[3])
    except ValueError as err:
        raise HTTPException(status_code=400, detail=f"Invalid bbox coordinates: {bbox}") from err


@app.post("/api/v1/city/assess")
def assess_full_city_endpoint(req: CityAssessRequest) -> dict[str, Any]:
    """Run Rust batch seismic risk across 100% of buildings & update MVT risk buffer."""
    from zemin.tile_service import assess_full_city

    try:
        return assess_full_city(
            req.region,
            scenario_key=req.scenario_key,
            magnitude=req.magnitude,
            depth_km=req.depth_km,
            epicenter_lon=req.epicenter_lon,
            epicenter_lat=req.epicenter_lat,
            fault_trace=req.fault_trace,
            fault_mechanism=req.fault_mechanism,
            fast_mode=req.fast_mode,
            occupancy=req.occupancy,
            use_csm=req.use_csm,
            try_per_usd=req.try_per_usd,
            enable_directivity=req.enable_directivity,
            topo_st=req.topo_st,
            kriging_pga_multiplier=req.kriging_pga_multiplier,
            lpi_default=req.lpi_default,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/city/regions")
def list_city_regions_endpoint() -> dict[str, Any]:
    """List dynamically discovered regional GeoParquet datasets in `data/prod/`."""
    from zemin.tile_service import list_available_regions

    return {"status": "success", "regions": list_available_regions()}


@app.get("/api/v1/tiles/{region}/{scenario_id}/{z}/{x}/{y}.mvt")
def get_city_mvt_tile_endpoint(
    region: str,
    scenario_id: str,
    z: int,
    x: int,
    y: int,
) -> Response:
    """Serve Rust-encoded Mapbox Vector Tile (MVT v2.1) for MapLibre 3D extrusion."""
    from zemin.tile_service import get_mvt_tile_bytes

    if z < 0 or z > 22:
        raise HTTPException(status_code=400, detail=f"Zoom level {z} out of bounds [0, 22]")
    try:
        payload = get_mvt_tile_bytes(region, scenario_id, z, x, y)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    if not payload:
        return Response(status_code=204, headers={"Cache-Control": "public, max-age=300"})
    return Response(
        content=payload,
        media_type="application/vnd.mapbox-vector-tile",
        headers={"Cache-Control": "public, max-age=300"},
    )


@app.get("/api/v1/city/{region}/buildings/query")
def query_city_buildings_endpoint(
    region: str,
    scenario_id: str = Query(default="default"),
    bbox: str | None = Query(default=None),
    damage_grade: str | None = Query(default=None),
    min_floors: int | None = Query(default=None, ge=1, le=200),
    max_floors: int | None = Query(default=None, ge=1, le=200),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Query paginated, filtered building slices via DuckDB across 100% of city stock."""
    from zemin.tile_service import query_city_buildings

    parsed_bbox = _parse_bbox_param(bbox)
    try:
        return query_city_buildings(
            region,
            scenario_id=scenario_id,
            bbox=parsed_bbox,
            damage_grade=damage_grade,
            min_floors=min_floors,
            max_floors=max_floors,
            search=search,
            limit=limit,
            offset=offset,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/city/{region}/buildings/{building_id}")
def get_city_building_detail_endpoint(
    region: str,
    building_id: str,
    scenario_id: str = Query(default="default"),
) -> dict[str, Any]:
    """Fetch a single building dossier from full city stock by building_id or `BLD_<id>`."""
    from zemin.tile_service import get_city_building_detail

    try:
        detail = get_city_building_detail(region, building_id, scenario_id=scenario_id)
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    if detail is None:
        raise HTTPException(
            status_code=404,
            detail=f"Building '{building_id}' not found in region '{region}'",
        )
    return detail


@app.get("/api/v1/city/{region}/{scenario_id}/buildings.arrow")
def stream_city_buildings_arrow_endpoint(
    region: str,
    scenario_id: str,
    bbox: str | None = Query(default=None),
    limit: int = Query(default=50_000, ge=1, le=250_000),
) -> Response:
    """Stream filtered city buildings + scenario risk as Apache Arrow IPC Stream."""
    from zemin.tile_service import stream_city_buildings_arrow

    parsed_bbox = _parse_bbox_param(bbox)
    try:
        payload = stream_city_buildings_arrow(
            region,
            scenario_id=scenario_id,
            bbox=parsed_bbox,
            limit=limit,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    return Response(
        content=payload,
        media_type="application/vnd.apache.arrow.stream",
        headers={"Cache-Control": "no-store"},
    )


class CityOperationsRequest(BaseModel):
    region: str = "antakya"
    magnitude: float = Field(default=7.5, ge=4.0, le=9.5)
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = "NIGHT"
    debris_clearance: float = Field(default=0.0, ge=0.0, le=1.0)
    mc_runs: int = Field(default=20, ge=0, le=200)
    fast_mode: bool = Field(default=True)


class CityExportRequest(BaseModel):
    region: str = "antakya"
    magnitude: float = Field(default=7.5, ge=4.0, le=9.5)
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = "NIGHT"
    debris_clearance: float = Field(default=0.0, ge=0.0, le=1.0)
    mc_runs: int = Field(default=20, ge=0, le=200)
    max_buildings_gpkg: int | None = Field(default=None, ge=100)


_MAX_OPS_CACHE = 12
_CITY_OPS_CACHE: OrderedDict[tuple[str, float, str, float, int, bool], dict[str, Any]] = (
    OrderedDict()
)
_CITY_OPS_LOCK = threading.Lock()


def _run_or_get_city_ops(
    region: str,
    magnitude: float,
    occupancy: str,
    *,
    debris_clearance: float = 0.0,
    mc_runs: int = 20,
    fast_mode: bool = True,
) -> dict[str, Any]:
    from zemin.ops_pipeline import run_disaster_operations_pipeline
    from zemin.tile_service import _normalize_region, default_fault_trace_for_scenario

    reg = _normalize_region(region)
    occ_norm = occupancy.strip().upper()
    dc_norm = round(float(debris_clearance), 3)
    mc_norm = int(mc_runs)
    fast_norm = bool(fast_mode)
    key = (reg, round(magnitude, 2), occ_norm, dc_norm, mc_norm, fast_norm)
    with _CITY_OPS_LOCK:
        if key in _CITY_OPS_CACHE:
            cached = _CITY_OPS_CACHE[key]
            run_dir = Path(str(cached.get("run_dir", "")))
            if run_dir.exists():
                _CITY_OPS_CACHE.move_to_end(key)
                return cached

    run_dir = (
        Path(tempfile.gettempdir())
        / "zeminrisk_ops"
        / f"{reg}_m{magnitude:.1f}_{occ_norm}_dc{dc_norm:.2f}_{uuid.uuid4().hex[:10]}"
    )
    trace = default_fault_trace_for_scenario(reg, magnitude=magnitude)
    res = run_disaster_operations_pipeline(
        reg,
        mag=magnitude,
        fault_trace=trace,
        run_dir=run_dir,
        fast_mode=fast_norm,
        occupancy=occ_norm,
        mc_runs=mc_norm,
        debris_clearance=dc_norm,
    )
    res["ops_settings"] = {
        "region": reg,
        "magnitude": round(float(magnitude), 2),
        "occupancy": occ_norm,
        "debris_clearance": dc_norm,
        "mc_runs": mc_norm,
        "fast_mode": fast_norm,
    }
    evicted_dirs: list[Path] = []
    with _CITY_OPS_LOCK:
        _CITY_OPS_CACHE[key] = res
        _CITY_OPS_CACHE.move_to_end(key)
        while len(_CITY_OPS_CACHE) > _MAX_OPS_CACHE:
            _, evicted = _CITY_OPS_CACHE.popitem(last=False)
            evicted_dirs.append(Path(str(evicted.get("run_dir", ""))))
    for old_dir in evicted_dirs:
        if old_dir.exists():
            shutil.rmtree(old_dir, ignore_errors=True)
    return res


@app.post("/api/v1/city/operations")
def run_city_operations_endpoint(req: CityOperationsRequest) -> dict[str, Any]:
    """Run interconnected Modül A -> E -> B -> C & D pipeline on regional production data."""
    try:
        return _run_or_get_city_ops(
            req.region,
            req.magnitude,
            req.occupancy,
            debris_clearance=req.debris_clearance,
            mc_runs=req.mc_runs,
            fast_mode=req.fast_mode,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/city/operations/{region}/layers/{layer_name}")
def get_city_ops_layer_endpoint(
    region: str,
    layer_name: str,
    magnitude: float = Query(default=7.5, ge=4.0, le=9.5),
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = Query(default="NIGHT"),
    debris_clearance: float = Query(default=0.0, ge=0.0, le=1.0),
    mc_runs: int = Query(default=20, ge=0, le=200),
    max_features: int = Query(default=2000, ge=50, le=10000),
) -> dict[str, Any]:
    """Serve live Modül B-E GeoJSON operational map overlays (roads, zones, SAR, shelters)."""
    from zemin.ops_layers import build_ops_layer_geojson

    try:
        ops_res = _run_or_get_city_ops(
            region,
            magnitude,
            occupancy,
            debris_clearance=debris_clearance,
            mc_runs=mc_runs,
        )
        return build_ops_layer_geojson(ops_res, layer_name, max_features=max_features)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/city/operations/{region}/panel/{panel_name}")
def get_city_ops_panel_endpoint(
    region: str,
    panel_name: str,
    magnitude: float = Query(default=7.5, ge=4.0, le=9.5),
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = Query(default="NIGHT"),
    debris_clearance: float = Query(default=0.0, ge=0.0, le=1.0),
    mc_runs: int = Query(default=20, ge=0, le=200),
    scenario_name: str | None = Query(default=None),
) -> dict[str, Any]:
    """Serve live Modül A-E command dashboard summaries for shelter, USAR, debris, or SitRep."""
    from zemin.ops_layers import (
        build_debris_panel_data,
        build_executive_panel_data,
        build_shelter_panel_data,
        build_usar_panel_data,
    )

    pname = panel_name.strip().lower()
    if pname not in ("shelter", "usar", "debris", "executive"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid panel '{panel_name}'. Expected shelter, usar, debris, or executive.",
        )

    try:
        ops_res = _run_or_get_city_ops(
            region,
            magnitude,
            occupancy,
            debris_clearance=debris_clearance,
            mc_runs=mc_runs,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    if pname == "shelter":
        return build_shelter_panel_data(ops_res)
    if pname == "usar":
        return build_usar_panel_data(ops_res)
    if pname == "debris":
        return build_debris_panel_data(ops_res)
    return build_executive_panel_data(ops_res, scenario_name=scenario_name)


@app.get("/api/v1/tiles/dem/{region}/{z}/{x}/{y}.png")
def get_local_dem_tile_endpoint(region: str, z: int, x: int, y: int) -> Response:
    """Serve 256x256 Mapbox Terrarium RGB PNG tiles directly from local 30m DEM GeoTIFF."""
    from zemin.dem_tiles import render_dem_terrarium_tile

    try:
        png_bytes = render_dem_terrarium_tile(region, z, x, y)
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


def _build_city_gpkg(
    region: str,
    magnitude: float,
    occupancy: str,
    max_buildings_gpkg: int | None = None,
    *,
    debris_clearance: float = 0.0,
    mc_runs: int = 20,
) -> dict[str, Any]:
    from zemin.gpkg_export import export_operations_geopackage
    from zemin.ops_pipeline import PROD_DATA_DIR
    from zemin.tile_service import _normalize_region, default_fault_trace_for_scenario

    reg = _normalize_region(region)
    ops_res = _run_or_get_city_ops(
        reg,
        magnitude,
        occupancy,
        debris_clearance=debris_clearance,
        mc_runs=mc_runs,
    )
    run_dir = Path(str(ops_res["run_dir"]))
    out_gpkg = run_dir / f"zeminrisk_{reg}_m{magnitude:.1f}.gpkg"
    trace = default_fault_trace_for_scenario(reg, magnitude=magnitude)
    stats = export_operations_geopackage(
        ops_result=ops_res,
        buildings_parquet=PROD_DATA_DIR / f"{reg}_buildings.parquet",
        road_edges_parquet=PROD_DATA_DIR / f"{reg}_road_edges.parquet",
        output_gpkg=out_gpkg,
        run_metadata={
            "run_id": f"{reg}-m{magnitude:.1f}-{occupancy}",
            "event_params": {
                "region": reg,
                "magnitude": magnitude,
                "debris_clearance": debris_clearance,
                "mc_runs": mc_runs,
            },
        },
        fault_trace=trace,
        max_buildings=max_buildings_gpkg,
    )
    return {"status": "success", **stats}


def _build_city_sitrep(
    region: str,
    magnitude: float,
    occupancy: str,
    *,
    debris_clearance: float = 0.0,
    mc_runs: int = 20,
) -> dict[str, Any]:
    from zemin.tamp_sitrep import generate_tamp_sitrep_bundle
    from zemin.tile_service import _normalize_region

    reg = _normalize_region(region)
    ops_res = _run_or_get_city_ops(
        reg,
        magnitude,
        occupancy,
        debris_clearance=debris_clearance,
        mc_runs=mc_runs,
    )
    run_dir = Path(str(ops_res["run_dir"]))
    sitrep_dir = run_dir / "sitrep"
    bundle = generate_tamp_sitrep_bundle(
        ops_res,
        sitrep_dir,
        run_id=f"{reg}-m{magnitude:.1f}-{occupancy}",
    )
    return {"status": "success", **bundle}


@app.post("/api/v1/city/export/gpkg")
def export_city_gpkg_endpoint(req: CityExportRequest) -> dict[str, Any]:
    """Export 7-layer OGC GeoPackage + R*Tree + QGIS layer_styles for a scenario."""
    try:
        return _build_city_gpkg(
            req.region,
            req.magnitude,
            req.occupancy,
            req.max_buildings_gpkg,
            debris_clearance=req.debris_clearance,
            mc_runs=req.mc_runs,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/city/export/gpkg/download")
def download_city_gpkg_endpoint(
    region: str = Query(default="antakya"),
    magnitude: float = Query(default=7.8, ge=4.0, le=9.5),
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = Query(default="NIGHT"),
    debris_clearance: float = Query(default=0.0, ge=0.0, le=1.0),
    mc_runs: int = Query(default=20, ge=0, le=200),
    max_buildings: int | None = Query(default=None, ge=100),
) -> FileResponse:
    """Build and stream downloadable 7-layer OGC GeoPackage (`.gpkg`) with QGIS QML styles."""
    try:
        stats = _build_city_gpkg(
            region,
            magnitude,
            occupancy,
            max_buildings,
            debris_clearance=debris_clearance,
            mc_runs=mc_runs,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    path = Path(str(stats["output_gpkg"]))
    return FileResponse(
        path=path,
        media_type="application/geopackage+sqlite3",
        filename=f"zeminrisk_{region}_m{magnitude:.1f}.gpkg",
    )


@app.post("/api/v1/city/export/sitrep")
def export_city_sitrep_endpoint(req: CityExportRequest) -> dict[str, Any]:
    """Compile deterministic AFAD TAMP Typst SitRep PDF + JSON + HTML bundle."""
    try:
        return _build_city_sitrep(
            req.region,
            req.magnitude,
            req.occupancy,
            debris_clearance=req.debris_clearance,
            mc_runs=req.mc_runs,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/city/export/sitrep/download")
def download_city_sitrep_endpoint(
    region: str = Query(default="antakya"),
    magnitude: float = Query(default=7.8, ge=4.0, le=9.5),
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = Query(default="NIGHT"),
    debris_clearance: float = Query(default=0.0, ge=0.0, le=1.0),
    mc_runs: int = Query(default=20, ge=0, le=200),
) -> FileResponse:
    """Compile and stream downloadable deterministic AFAD TAMP SitRep `.pdf`."""
    try:
        bundle = _build_city_sitrep(
            region,
            magnitude,
            occupancy,
            debris_clearance=debris_clearance,
            mc_runs=mc_runs,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    path = Path(str(bundle["pdf_path"]))
    return FileResponse(
        path=path,
        media_type="application/pdf",
        filename=f"zeminrisk_{region}_m{magnitude:.1f}_sitrep.pdf",
    )


@app.get("/api/v1/city/export/pmtiles/download")
def download_city_pmtiles_endpoint(
    region: str = Query(default="antakya"),
    scenario_id: str = Query(default="default"),
    min_zoom: int = Query(default=12, ge=8, le=16),
    max_zoom: int = Query(default=14, ge=8, le=16),
    max_tiles: int | None = Query(default=64, ge=1, le=2000),
) -> FileResponse:
    """Package and stream downloadable offline `.pmtiles` v3 vector archive."""
    from zemin.tile_service import export_region_pmtiles

    if min_zoom > max_zoom:
        raise HTTPException(status_code=400, detail="min_zoom cannot exceed max_zoom")
    out_dir = Path(tempfile.gettempdir()) / "zeminrisk_pmtiles"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"zeminrisk_{region}_{uuid.uuid4().hex[:8]}.pmtiles"
    try:
        export_region_pmtiles(
            region,
            scenario_id,
            out_path,
            min_zoom=min_zoom,
            max_zoom=max_zoom,
            max_tiles=max_tiles,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return FileResponse(
        path=out_path,
        media_type="application/vnd.pmtiles",
        filename=f"zeminrisk_{region}_{scenario_id}.pmtiles",
    )


# ---------------------------------------------------------------------------
# Background Job Queue & SSE Progress Streaming (Heavy Istanbul Jobs)
# ---------------------------------------------------------------------------


class CityJobRequest(BaseModel):
    job_type: Literal["assess", "operations", "gpkg", "sitrep"] = "assess"
    region: str = "antakya"
    magnitude: float = Field(default=7.5, ge=3.5, le=9.5)
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = "NIGHT"
    fast_mode: bool = Field(default=True)
    mc_runs: int = Field(default=10, ge=0, le=200)
    max_buildings_gpkg: int | None = Field(default=None, ge=100)


_MAX_JOBS = 32
_MAX_ACTIVE_JOBS = 16
_JOB_STORE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_JOB_LOCK = threading.Lock()
_JOB_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="zemin-job")


def _count_active_jobs_locked() -> int:
    return sum(
        1 for j in _JOB_STORE.values() if j.get("status") in {"queued", "running"}
    )


def _evict_finished_jobs_locked() -> None:
    while len(_JOB_STORE) > _MAX_JOBS:
        victim = next(
            (
                jid
                for jid, rec in _JOB_STORE.items()
                if rec.get("status") in {"completed", "failed"}
            ),
            None,
        )
        if victim is None:
            break
        _JOB_STORE.pop(victim, None)


def _update_job(
    job_id: str,
    *,
    status: str | None = None,
    progress_pct: int | None = None,
    stage: str | None = None,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    with _JOB_LOCK:
        entry = _JOB_STORE.get(job_id)
        if entry is None:
            return
        if status is not None:
            entry["status"] = status
        if progress_pct is not None:
            entry["progress_pct"] = progress_pct
        if stage is not None:
            entry["stage"] = stage
        if result is not None:
            entry["result"] = result
        if error is not None:
            entry["error"] = error
        entry["updated_at_epoch"] = round(time.time(), 3)


def _execute_city_job(job_id: str, req: CityJobRequest) -> None:
    from zemin.tile_service import assess_full_city

    _update_job(job_id, status="running", progress_pct=15, stage=f"starting:{req.job_type}")
    try:
        if req.job_type == "assess":
            _update_job(job_id, progress_pct=45, stage="rust_gmpe_fragility")
            res = assess_full_city(
                req.region,
                magnitude=req.magnitude,
                fast_mode=req.fast_mode,
                occupancy=req.occupancy,
            )
        elif req.job_type == "operations":
            _update_job(job_id, progress_pct=50, stage="ops_modules_a_to_e")
            res = _run_or_get_city_ops(
                req.region,
                req.magnitude,
                req.occupancy,
                mc_runs=req.mc_runs,
                fast_mode=req.fast_mode,
            )
        elif req.job_type == "gpkg":
            _update_job(job_id, progress_pct=60, stage="writing_ogc_geopackage")
            res = _build_city_gpkg(
                req.region, req.magnitude, req.occupancy, req.max_buildings_gpkg
            )
        else:
            _update_job(job_id, progress_pct=65, stage="compiling_typst_sitrep")
            res = _build_city_sitrep(req.region, req.magnitude, req.occupancy)
        _update_job(job_id, status="completed", progress_pct=100, stage="done", result=res)
    except Exception as exc:
        _update_job(job_id, status="failed", progress_pct=100, stage="failed", error=str(exc))


@app.post("/api/v1/city/jobs")
def submit_city_job_endpoint(req: CityJobRequest) -> dict[str, Any]:
    """Queue a heavy city-scale job (assessment, Modül A-E, .gpkg, SitRep PDF) with SSE progress."""
    from zemin.tile_service import _normalize_region

    try:
        reg = _normalize_region(req.region)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    req_norm = req.model_copy(update={"region": reg})
    job_id = uuid.uuid4().hex[:12]
    record: dict[str, Any] = {
        "job_id": job_id,
        "job_type": req_norm.job_type,
        "region": req_norm.region,
        "status": "queued",
        "progress_pct": 0,
        "stage": "queued",
        "result": None,
        "error": None,
        "updated_at_epoch": round(time.time(), 3),
    }
    with _JOB_LOCK:
        active = _count_active_jobs_locked()
        if active >= _MAX_ACTIVE_JOBS:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Job queue saturated ({active}/{_MAX_ACTIVE_JOBS} active jobs). "
                    "Retry after active jobs finish."
                ),
            )
        _JOB_STORE[job_id] = record
        _evict_finished_jobs_locked()
        queue_depth = _count_active_jobs_locked()

    _JOB_EXECUTOR.submit(_execute_city_job, job_id, req_norm)
    out = dict(record)
    out["active_jobs"] = queue_depth
    out["max_active_jobs"] = _MAX_ACTIVE_JOBS
    return out


@app.get("/api/v1/city/jobs")
def list_city_jobs_endpoint(
    limit: int = Query(default=20, ge=1, le=64),
) -> dict[str, Any]:
    """List recent city jobs and live queue depth."""
    with _JOB_LOCK:
        active = _count_active_jobs_locked()
        items = [dict(v) for v in reversed(list(_JOB_STORE.values()))][:limit]
    return {
        "status": "success",
        "active_jobs": active,
        "max_active_jobs": _MAX_ACTIVE_JOBS,
        "count": len(items),
        "jobs": items,
    }


@app.get("/api/v1/city/jobs/{job_id}")
def get_city_job_status_endpoint(job_id: str) -> dict[str, Any]:
    """Poll current status and result of a queued city job."""
    with _JOB_LOCK:
        entry = _JOB_STORE.get(job_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
        out = dict(entry)
        out["active_jobs"] = _count_active_jobs_locked()
        out["max_active_jobs"] = _MAX_ACTIVE_JOBS
        return out


@app.get("/api/v1/city/jobs/{job_id}/events")
async def stream_city_job_events_endpoint(job_id: str) -> StreamingResponse:
    """Server-Sent Events (SSE) progress stream until job reaches terminal state."""
    import asyncio

    with _JOB_LOCK:
        if job_id not in _JOB_STORE:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")

    async def event_gen() -> AsyncIterator[str]:
        last_sig: tuple[str, int, str] | None = None
        for _ in range(300):
            with _JOB_LOCK:
                snap = dict(_JOB_STORE.get(job_id, {}))
            if not snap:
                break
            sig = (str(snap["status"]), int(snap["progress_pct"]), str(snap["stage"]))
            if sig != last_sig:
                yield f"event: progress\ndata: {json.dumps(snap, ensure_ascii=False)}\n\n"
                last_sig = sig
            if snap["status"] in {"completed", "failed"}:
                break
            await asyncio.sleep(0.05)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------------------------------------------------------------------
# Wave 3 Scientific & Enterprise API Endpoints
# ---------------------------------------------------------------------------


class AftershockSequenceRequest(BaseModel):
    region: str = "antakya"
    base_scenario_id: str = "default"
    aftershock_mag: float = Field(default=6.4, ge=4.0, le=8.5)
    depth_km: float = Field(default=10.0, ge=1.0, le=100.0)
    fault_trace: list[tuple[float, float]] | None = None
    fault_mechanism: Literal["strike-slip", "normal", "reverse"] = "strike-slip"
    occupancy: Literal["NIGHT", "DAY", "COMMUTE"] = "NIGHT"
    fast_mode: bool = Field(default=True)
    enable_directivity: bool = Field(default=False)


class RetrofitOptimizeRequest(BaseModel):
    region: str = "antakya"
    scenario_id: str = "default"
    budget_usd: float = Field(default=50_000_000.0, gt=0.0, le=50_000_000_000.0)
    strategy: str = "RC_JACKETING"
    max_clusters: int = Field(default=40, ge=1, le=200)


class CityMultiHazardRequest(BaseModel):
    region: str = "istanbul"
    scenario_id: str = "default"
    tsunami_runup_m: float = Field(default=4.5, ge=0.0, le=30.0)
    wind_speed_kmh: float = Field(default=25.0, ge=0.0, le=150.0)
    wind_dir_deg: float = Field(default=270.0, ge=0.0, le=360.0)


class FieldInspectionRequest(BaseModel):
    region: str = "antakya"
    building_id: str
    atc20_tag: str
    observed_ds: int = Field(ge=0, le=4)
    inspector_id: str = "AFAD-FIELD-01"
    predicted_collapse_prob: float = Field(default=0.15, ge=0.0, le=1.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    notes: str = ""


class RealtimeEventRequest(BaseModel):
    event_id: str
    magnitude: float = Field(ge=1.0, le=10.0)
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    depth_km: float = Field(default=10.0, ge=0.0, le=700.0)
    location_name: str = "Unknown"
    max_pga_g: float = Field(default=0.0, ge=0.0, le=5.0)
    max_mmi: float = Field(default=0.0, ge=0.0, le=12.0)
    severity: str = "Moderate"
    region: str | None = None
    trigger_city_assess: bool = False


class RegionIngestRequest(BaseModel):
    region: str
    bbox: tuple[float, float, float, float] | None = None
    release: str | None = None
    skip_validation: bool = False


_REALTIME_EVENTS: list[dict[str, Any]] = []
_REALTIME_LOCK = threading.Lock()
_MAX_REALTIME_EVENTS = 50


@app.post("/api/v1/city/aftershock-sequence")
def assess_aftershock_sequence_endpoint(req: AftershockSequenceRequest) -> dict[str, Any]:
    """Run state-dependent Markov aftershock damage transitions onto an existing scenario."""
    from zemin.tile_service import run_aftershock_sequence

    try:
        return run_aftershock_sequence(
            req.region,
            base_scenario_id=req.base_scenario_id,
            aftershock_mag=req.aftershock_mag,
            depth_km=req.depth_km,
            fault_trace=req.fault_trace,
            fault_mechanism=req.fault_mechanism,
            occupancy=req.occupancy,
            fast_mode=req.fast_mode,
            enable_directivity=req.enable_directivity,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.post("/api/v1/city/retrofit-optimize")
def optimize_city_retrofit_endpoint(req: RetrofitOptimizeRequest) -> dict[str, Any]:
    """Run 0/1 Knapsack retrofit optimizer across H3 x typology clusters."""
    from zemin.retrofit_optimizer import optimize_city_retrofit_budget

    try:
        return optimize_city_retrofit_budget(
            req.region,
            scenario_id=req.scenario_id,
            budget_usd=req.budget_usd,
            strategy=req.strategy,
            max_clusters=req.max_clusters,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.post("/api/v1/city/multi-hazard")
def evaluate_city_multi_hazard_endpoint(req: CityMultiHazardRequest) -> dict[str, Any]:
    """Evaluate coastal tsunami inundation and wind-driven urban fire spread at city scale."""
    from zemin.multi_hazard_city import evaluate_city_multi_hazard

    try:
        return evaluate_city_multi_hazard(
            req.region,
            scenario_id=req.scenario_id,
            tsunami_runup_m=req.tsunami_runup_m,
            wind_speed_kmh=req.wind_speed_kmh,
            wind_dir_deg=req.wind_dir_deg,
        )
    except KeyError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.post("/api/v1/field/inspections")
def submit_field_inspection_endpoint(
    req: FieldInspectionRequest, request: Request
) -> dict[str, Any]:
    """Record a post-earthquake ATC-20 rapid inspection tag to SQLite."""
    _require_api_key(request)
    from zemin.field_inspection import submit_field_inspection

    try:
        return submit_field_inspection(
            req.region,
            req.building_id,
            req.atc20_tag,
            req.observed_ds,
            inspector_id=req.inspector_id,
            predicted_collapse_prob=req.predicted_collapse_prob,
            lon=req.lon,
            lat=req.lat,
            notes=req.notes,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/field/inspections")
def list_field_inspections_endpoint(
    request: Request,
    region: str | None = Query(default=None),
    atc20_tag: str | None = Query(default=None),
    building_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    """List submitted ATC-20 field inspections."""
    _require_api_key(request)
    from zemin.field_inspection import list_field_inspections

    try:
        items = list_field_inspections(
            region=region,
            atc20_tag=atc20_tag,
            building_id=building_id,
            limit=limit,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    return {"status": "success", "count": len(items), "items": items}


@app.get("/api/v1/field/calibration")
def get_field_calibration_endpoint(
    request: Request,
    region: str = Query(default="antakya"),
) -> dict[str, Any]:
    """Compute Conjugate Beta Bayesian posterior damage calibration & kriging multiplier."""
    _require_api_key(request)
    from zemin.field_inspection import compute_bayesian_field_calibration

    try:
        return compute_bayesian_field_calibration(region)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.post("/api/v1/realtime/ingest-event")
def ingest_realtime_event_endpoint(req: RealtimeEventRequest, request: Request) -> dict[str, Any]:
    """Ingest webhook alerts from zemin-rt idempotently on ``event_id``."""
    _require_api_key(request)
    from zemin.tile_service import assess_full_city

    with _REALTIME_LOCK:
        existing = next(
            (ev for ev in _REALTIME_EVENTS if ev.get("event_id") == req.event_id),
            None,
        )
        if existing is not None:
            existing["delivery_attempts"] = int(existing.get("delivery_attempts", 1)) + 1
            existing["last_delivered_epoch"] = round(time.time(), 3)
            return {
                "status": "accepted",
                "deduplicated": True,
                "buffered_events": len(_REALTIME_EVENTS),
                "event": dict(existing),
            }

    now_epoch = round(time.time(), 3)
    entry: dict[str, Any] = {
        "event_id": req.event_id,
        "magnitude": req.magnitude,
        "lat": req.lat,
        "lon": req.lon,
        "depth_km": req.depth_km,
        "location_name": req.location_name,
        "max_pga_g": req.max_pga_g,
        "max_mmi": req.max_mmi,
        "severity": req.severity,
        "received_epoch": now_epoch,
        "last_delivered_epoch": now_epoch,
        "delivery_attempts": 1,
        "city_assessment": None,
    }
    if req.trigger_city_assess:
        reg = req.region or ("istanbul" if req.lat >= 40.2 else "antakya")
        try:
            assess_res = assess_full_city(
                reg,
                magnitude=max(4.0, req.magnitude),
                depth_km=max(1.0, req.depth_km),
                epicenter_lon=req.lon,
                epicenter_lat=req.lat,
                fast_mode=True,
            )
            entry["city_assessment"] = {
                "region": assess_res["region"],
                "scenario_id": assess_res["scenario_id"],
                "collapsed_buildings": assess_res["collapsed_buildings"],
                "estimated_fatalities": assess_res["estimated_fatalities"],
            }
        except (FileNotFoundError, ValueError) as exc:
            entry["city_assessment"] = {"error": str(exc)}

    with _REALTIME_LOCK:
        again = next(
            (ev for ev in _REALTIME_EVENTS if ev.get("event_id") == req.event_id),
            None,
        )
        if again is not None:
            again["delivery_attempts"] = int(again.get("delivery_attempts", 1)) + 1
            again["last_delivered_epoch"] = round(time.time(), 3)
            return {
                "status": "accepted",
                "deduplicated": True,
                "buffered_events": len(_REALTIME_EVENTS),
                "event": dict(again),
            }
        _REALTIME_EVENTS.insert(0, entry)
        if len(_REALTIME_EVENTS) > _MAX_REALTIME_EVENTS:
            del _REALTIME_EVENTS[_MAX_REALTIME_EVENTS:]
        count = len(_REALTIME_EVENTS)

    return {
        "status": "accepted",
        "deduplicated": False,
        "buffered_events": count,
        "event": entry,
    }


@app.get("/api/v1/realtime/events")
def list_realtime_events_endpoint(
    limit: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    """Return latest webhook-ingested real-time seismic alerts."""
    with _REALTIME_LOCK:
        items = list(_REALTIME_EVENTS[:limit])
    return {"status": "success", "count": len(items), "events": items}


def _execute_region_ingest_job(
    job_id: str,
    region: str,
    bbox: tuple[float, float, float, float] | None,
    release: str | None,
    skip_validation: bool,
) -> None:
    from zemin.overture_etl import OVERTURE_RELEASE_DEFAULT, ingest_region

    _update_job(job_id, status="running", progress_pct=20, stage="downloading_overture_copernicus")
    try:
        stats = ingest_region(
            region,
            bbox=bbox,
            release=release or OVERTURE_RELEASE_DEFAULT,
            skip_validation=skip_validation,
        )
        _update_job(
            job_id,
            status="completed",
            progress_pct=100,
            stage="done",
            result={
                "region": stats.region,
                "bbox": list(stats.bbox),
                "buildings_count": stats.buildings_count,
                "road_nodes_count": stats.road_nodes_count,
                "road_edges_count": stats.road_edges_count,
                "facilities_count": stats.facilities_count,
                "manifest_path": stats.manifest_path,
            },
        )
    except Exception as exc:
        _update_job(job_id, status="failed", progress_pct=100, stage="failed", error=str(exc))


@app.post("/api/v1/city/regions/ingest")
def submit_region_ingest_endpoint(req: RegionIngestRequest, request: Request) -> dict[str, Any]:
    """Queue an on-demand Overture + Copernicus ETL ingestion job for a city/province."""
    _require_api_key(request)
    from zemin.overture_etl import PRESET_REGIONS
    from zemin.tile_service import _normalize_region

    try:
        reg = _normalize_region(req.region)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err

    if req.bbox is None and reg not in PRESET_REGIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unknown preset region '{reg}'. Provide bbox=[min_lon,min_lat,max_lon,max_lat] "
                f"or use one of {sorted(PRESET_REGIONS)}."
            ),
        )
    if req.bbox is not None and (req.bbox[0] >= req.bbox[2] or req.bbox[1] >= req.bbox[3]):
        raise HTTPException(status_code=400, detail="Invalid bbox: min must be less than max.")

    job_id = uuid.uuid4().hex[:12]
    record: dict[str, Any] = {
        "job_id": job_id,
        "job_type": "ingest",
        "region": reg,
        "status": "queued",
        "progress_pct": 0,
        "stage": "queued",
        "result": None,
        "error": None,
        "updated_at_epoch": round(time.time(), 3),
    }
    with _JOB_LOCK:
        active = _count_active_jobs_locked()
        if active >= _MAX_ACTIVE_JOBS:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Job queue saturated ({active}/{_MAX_ACTIVE_JOBS} active jobs). "
                    "Retry after active jobs finish."
                ),
            )
        _JOB_STORE[job_id] = record
        _evict_finished_jobs_locked()

    _JOB_EXECUTOR.submit(
        _execute_region_ingest_job,
        job_id,
        reg,
        req.bbox,
        req.release,
        req.skip_validation,
    )
    return dict(record)


# ---------------------------------------------------------------------------
# Wave 5 Ground-Truth Validation & Observability Metrics
# ---------------------------------------------------------------------------


@app.get("/api/v1/validation/antakya-2023")
def get_antakya_2023_validation_endpoint(
    threshold: float = Query(default=0.25, ge=0.05, le=0.90),
    fast_mode: bool = Query(default=True),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    """Validate physical + InSAR-calibrated predictions against 23,167 ground-truth buildings."""
    from zemin.validation import run_antakya_2023_validation

    try:
        return run_antakya_2023_validation(
            threshold=threshold,
            fast_mode=fast_mode,
            refresh=refresh,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/validation/pazarcik-stations")
def get_pazarcik_station_validation_endpoint(
    correlation_length_km: float = Query(default=30.0, ge=5.0, le=120.0),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    """Compare Pazarcik Mw 7.8 ASB14 predictions against 257 sourced AFAD/KOERI stations."""
    from zemin.validation import run_pazarcik_station_comparison

    try:
        return run_pazarcik_station_comparison(
            correlation_length_km=correlation_length_km,
            refresh=refresh,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/validation/2023-stations")
def get_multi_event_station_validation_endpoint(
    event: Literal["all", "pazarcik", "elbistan", "defne"] = Query(default="all"),
    correlation_length_km: float = Query(default=30.0, ge=5.0, le=120.0),
    refresh: bool = Query(default=False),
) -> dict[str, Any]:
    """Compare Pazarcik, Elbistan & Defne under frozen OpenQuake ASB14 + Kriging settings."""
    from zemin.validation import (
        run_2023_event_station_comparison,
        run_2023_multi_event_station_benchmark,
    )

    try:
        if event == "all":
            return run_2023_multi_event_station_benchmark(
                correlation_length_km=correlation_length_km,
                refresh=refresh,
            )
        return run_2023_event_station_comparison(
            event,
            correlation_length_km=correlation_length_km,
            refresh=refresh,
        )
    except FileNotFoundError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/system/metrics")
def get_system_metrics_endpoint() -> dict[str, Any]:
    """Return runtime observability metrics for regions, cached scenarios, jobs, and auth."""
    from zemin.tile_service import list_available_regions

    regions = list_available_regions()
    with _JOB_LOCK:
        total_jobs = len(_JOB_STORE)
        active_jobs = sum(
            1 for j in _JOB_STORE.values() if j.get("status") in {"queued", "running"}
        )
    with _REALTIME_LOCK:
        rt_count = len(_REALTIME_EVENTS)

    return {
        "status": "ok",
        "uptime_sec": round(time.monotonic() - _APP_START_MONO, 2),
        "regions_available": [r["region"] for r in regions],
        "region_count": len(regions),
        "total_jobs_tracked": total_jobs,
        "active_jobs": active_jobs,
        "buffered_realtime_events": rt_count,
        "api_key_enforced": bool(os.environ.get("ZEMIN_API_KEY", "").strip()),
    }




