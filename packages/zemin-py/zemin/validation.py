"""2023 Antakya Real Ground-Truth Validation Engine.

Validates ZeminRisk's Rust 7-GMPE + 14-class fragility model (and 5-fold spatial CV
Sentinel-1A InSAR fusion) against the 23,167 ground-truth damage inspections
(4,193 collapses) in ``data/prod/antakya_2023_validation.parquet``.
"""

from __future__ import annotations

import json
import math
import threading
import time
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import numpy.typing as npt

from zemin.assimilation import (
    load_real_rupture_trace,
    load_real_strong_motion_stations,
)
from zemin.insar import (
    _fit_logistic_l2_irls,
    _predict_logistic,
    evaluate_damage_calibration_metrics,
)
from zemin.ops_pipeline import PROD_DATA_DIR
from zemin.site_characterization import REAL_DATA_DIR

_VALIDATION_LOCK = threading.Lock()
_VALIDATION_CACHE: dict[tuple[float, bool], dict[str, Any]] = {}
_EVENT_STATIONS_CACHE: dict[tuple[str, float], dict[str, Any]] = {}

HISTORICAL_2023_EVENTS: dict[str, dict[str, Any]] = {
    "pazarcik": {
        "usgs_event_id": "us6000jllz",
        "label": "6 Şubat 2023 Kahramanmaraş-Pazarcık Depremi (Mw 7.8, h = 8.6 km)",
        "magnitude": 7.8,
        "depth_km": 8.6,
        "fault_mechanism": "strike-slip",
        "upstream_catalog": (
            "USGS ComCat ShakeMap stationlist.json "
            "(event us6000jllz, Mw 7.8, 2023-02-06 01:17:34 UTC)"
        ),
        "fallback_trace": [
            (36.135, 36.191),
            (36.32, 36.42),
            (36.58, 36.85),
            (37.043, 37.288),
            (37.52, 37.74),
            (38.05, 38.08),
        ],
    },
    "elbistan": {
        "usgs_event_id": "us6000jlqa",
        "label": "6 Şubat 2023 Elbistan / Ekinözü Depremi (Mw 7.6, h = 7.0 km)",
        "magnitude": 7.6,
        "depth_km": 7.0,
        "fault_mechanism": "strike-slip",
        "upstream_catalog": (
            "USGS ComCat ShakeMap stationlist.json "
            "(event us6000jlqa, USGS Mw 7.5 / preset Mw 7.6, 2023-02-06 10:24:49 UTC)"
        ),
        "fallback_trace": [
            (36.65, 38.05),
            (37.203, 38.089),
            (37.78, 38.12),
        ],
    },
    "defne": {
        "usgs_event_id": "us6000jqcn",
        "label": "20 Şubat 2023 Defne / Hatay Depremi (Mw 6.4, h = 16.0 km)",
        "magnitude": 6.4,
        "depth_km": 16.0,
        "fault_mechanism": "strike-slip",
        "upstream_catalog": (
            "USGS ComCat ShakeMap stationlist.json "
            "(event us6000jqcn, USGS Mw 6.3 / preset Mw 6.4, 2023-02-20 17:04:29 UTC)"
        ),
        "fallback_trace": [
            (36.04, 36.02),
            (36.14, 36.10),
            (36.24, 36.19),
        ],
    },
}


def _binary_confusion(
    y_true: npt.NDArray[np.bool_],
    probs: npt.NDArray[np.float64],
    threshold: float,
) -> dict[str, Any]:
    y_pred = probs >= float(threshold)
    tp = int(np.sum(y_true & y_pred))
    fp = int(np.sum((~y_true) & y_pred))
    fn = int(np.sum(y_true & (~y_pred)))
    tn = int(np.sum((~y_true) & (~y_pred)))
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)
    accuracy = (tp + tn) / max(1, tp + fp + fn + tn)
    return {
        "threshold": round(float(threshold), 3),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "accuracy": round(float(accuracy), 4),
    }


def run_antakya_2023_validation(
    *,
    threshold: float = 0.25,
    fast_mode: bool = False,
    refresh: bool = False,
    buildings_parquet: Path | None = None,
    validation_parquet: Path | None = None,
    dpm_tif: Path | None = None,
) -> dict[str, Any]:
    """Evaluate physical and InSAR-calibrated predictions against 2023 Antakya field truth."""
    cache_key = (round(float(threshold), 3), bool(fast_mode))
    is_default_paths = (
        buildings_parquet is None and validation_parquet is None and dpm_tif is None
    )
    if is_default_paths and not refresh:
        with _VALIDATION_LOCK:
            cached = _VALIDATION_CACHE.get(cache_key)
            if cached is not None:
                return cached

    t0 = time.perf_counter()
    import zemin_core  # type: ignore[import-untyped]

    bld_p = (
        Path(buildings_parquet)
        if buildings_parquet is not None
        else PROD_DATA_DIR / "antakya_buildings.parquet"
    )
    val_p = (
        Path(validation_parquet)
        if validation_parquet is not None
        else PROD_DATA_DIR / "antakya_2023_validation.parquet"
    )
    dpm_p = (
        Path(dpm_tif) if dpm_tif is not None else REAL_DATA_DIR / "antakya_sentinel1_dpm_2023.tif"
    )

    for p in (bld_p, val_p):
        if not p.exists():
            raise FileNotFoundError(f"Missing Antakya 2023 validation dataset: {p}")

    con = duckdb.connect()
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        raw_stats = con.execute(
            """
            SELECT
                COUNT(*)::INTEGER AS total_pts,
                SUM(CASE WHEN is_collapsed THEN 1 ELSE 0 END)::INTEGER AS total_collapses,
                SUM(CASE WHEN damage_grade_gt >= 3 THEN 1 ELSE 0 END)::INTEGER AS total_severe
            FROM read_parquet(?)
            """,
            [str(val_p)],
        ).fetchone()
        total_val_pts = int(raw_stats[0]) if raw_stats else 0
        total_val_collapses = int(raw_stats[1]) if raw_stats else 0
        total_val_severe = int(raw_stats[2]) if raw_stats else 0

        joined = con.execute(
            """
            SELECT
                b.building_id,
                ANY_VALUE(b.h3_res8)::UBIGINT AS h3_res8,
                ANY_VALUE(b.centroid_lon) AS lon,
                ANY_VALUE(b.centroid_lat) AS lat,
                ANY_VALUE(b.footprint_area_m2) AS area_m2,
                ANY_VALUE(b.floors) AS floors,
                ANY_VALUE(b.height) AS height_m,
                ANY_VALUE(b.typology) AS typology,
                ANY_VALUE(b.has_soft_story) AS has_soft_story,
                ANY_VALUE(b.vs30_ms) AS vs30_ms,
                ANY_VALUE(b.elevation_m) AS elevation_m,
                MAX(v.damage_grade_gt)::INTEGER AS max_grade_gt,
                MAX(CASE WHEN v.is_collapsed THEN 1 ELSE 0 END)::INTEGER AS y_collapsed
            FROM read_parquet(?) b
            JOIN read_parquet(?) v
                ON ST_Intersects(b.geometry, ST_Point(v.lon, v.lat))
            GROUP BY b.building_id
            ORDER BY b.building_id
            """,
            [str(bld_p), str(val_p)],
        ).fetchnumpy()
    finally:
        con.close()

    h3_arr = joined["h3_res8"].astype(np.uint64)
    lons = joined["lon"].astype(np.float64)
    lats = joined["lat"].astype(np.float64)
    areas = joined["area_m2"].astype(np.float64)
    floors = joined["floors"].astype(np.uint8)
    heights = joined["height_m"].astype(np.float64)
    typs = [str(t) for t in joined["typology"]]
    softs = joined["has_soft_story"].astype(bool)
    vs30s = joined["vs30_ms"].astype(np.float64)
    elevs = joined["elevation_m"].astype(np.float64)
    gt_grades = np.clip(joined["max_grade_gt"].astype(np.int64), 0, 4)
    y_col = joined["y_collapsed"].astype(np.int64) >= 1
    y_sev = gt_grades >= 3
    n = len(lons)

    if n == 0:
        raise ValueError("No buildings matched between buildings parquet and validation parquet")

    pred_grades_raw, p_phys_raw, _ = zemin_core.assess_building_stock_batch(
        lons.tolist(),
        lats.tolist(),
        areas.tolist(),
        floors.tolist(),
        heights.tolist(),
        typs,
        [bool(x) for x in softs],
        vs30s.tolist(),
        7.8,
        [(36.12, 36.05), (36.18, 36.22), (36.24, 36.38)],
        82.0,
        0.0,
        0.0,
        10.0,
        18.0,
        bool(fast_mode),
        "ASB14",
        "NIGHT",
        False,
        34.5,
        None,
    )
    pred_grades = np.clip(np.asarray(pred_grades_raw, dtype=np.int64), 0, 4)
    p_phys = np.clip(np.asarray(p_phys_raw, dtype=np.float64), 1e-4, 1.0 - 1e-4)

    phys_metrics = evaluate_damage_calibration_metrics(y_col, p_phys, threshold=threshold)
    phys_cm = _binary_confusion(y_col, p_phys, threshold=threshold)

    # 5x5 grade confusion matrix (rows = observed D0..D4, cols = predicted D0..D4)
    grade_matrix = [[0] * 5 for _ in range(5)]
    for obs_g, pred_g in zip(gt_grades.tolist(), pred_grades.tolist(), strict=False):
        grade_matrix[int(obs_g)][int(pred_g)] += 1

    # Optional Sentinel-1A InSAR 5-fold disjoint spatial CV calibration
    calibrated_block: dict[str, Any] | None = None
    insar_raster_coverage: dict[str, Any] | None = None
    oof_probs = p_phys
    if dpm_p.exists():
        import rasterio

        with rasterio.open(dpm_p) as src:
            dpm_raster = src.read(1).astype(np.float64)
            inv = ~src.transform
            raw_cols = np.round(inv.a * lons + inv.b * lats + inv.c).astype(int)
            raw_rows = np.round(inv.d * lons + inv.e * lats + inv.f).astype(int)
            in_bounds = (
                (raw_cols >= 0)
                & (raw_cols < src.width)
                & (raw_rows >= 0)
                & (raw_rows < src.height)
            )
            dpm_vals = np.zeros(n, dtype=np.float64)
            if np.any(in_bounds):
                dpm_vals[in_bounds] = np.clip(
                    dpm_raster[raw_rows[in_bounds], raw_cols[in_bounds]], 0.0, 1.0
                )
        in_cnt = int(np.sum(in_bounds))
        out_cnt = int(n - in_cnt)
        insar_raster_coverage = {
            "in_bounds_buildings": in_cnt,
            "out_of_bounds_buildings": out_cnt,
            "in_bounds_pct": round(100.0 * in_cnt / max(1, n), 2),
        }

        lon_edges = np.quantile(lons, [0.2, 0.4, 0.6, 0.8])
        fold_ids = np.clip(np.searchsorted(lon_edges, lons, side="right"), 0, 4)
        logit_phys = np.log(p_phys / (1.0 - p_phys))
        x_feat = np.column_stack(
            [
                logit_phys,
                dpm_vals,
                np.log(np.maximum(vs30s, 120.0)),
                elevs,
                floors.astype(np.float64),
                softs.astype(np.float64),
            ]
        )
        oof_col = np.zeros(n, dtype=np.float64)
        oof_sev = np.zeros(n, dtype=np.float64)
        for f in range(5):
            te = fold_ids == f
            tr = ~te
            if int(np.sum(tr)) < 10 or int(np.sum(te)) == 0:
                oof_col[te] = p_phys[te]
                oof_sev[te] = p_phys[te]
                continue
            w_c, m_c, s_c = _fit_logistic_l2_irls(x_feat[tr], y_col[tr].astype(np.float64))
            oof_col[te] = _predict_logistic(x_feat[te], w_c, m_c, s_c)
            w_s, m_s, s_s = _fit_logistic_l2_irls(x_feat[tr], y_sev[tr].astype(np.float64))
            oof_sev[te] = _predict_logistic(x_feat[te], w_s, m_s, s_s)

        cal_thr = max(0.15, float(np.mean(y_col)))
        cal_col_m = evaluate_damage_calibration_metrics(y_col, oof_col, threshold=cal_thr)
        cal_col_cm = _binary_confusion(y_col, oof_col, threshold=cal_thr)
        cal_sev_m = evaluate_damage_calibration_metrics(y_sev, oof_sev, threshold=0.50)
        oof_probs = oof_col
        calibrated_block = {
            "cv_scheme": "5-fold disjoint longitude spatial block CV",
            "dpm_source": dpm_p.name,
            "insar_raster_coverage": insar_raster_coverage,
            "collapse": {**cal_col_m, "confusion_matrix": cal_col_cm},
            "severe_ds3_plus": cal_sev_m,
        }

    # Spatial error breakdown grouped by H3-res8 cell
    unique_h3, inv_idx = np.unique(h3_arr, return_inverse=True)
    spatial_cells: list[dict[str, Any]] = []
    for c_idx, cell_u64 in enumerate(unique_h3.tolist()):
        mask = inv_idx == c_idx
        cnt = int(np.sum(mask))
        if cnt < 10:
            continue
        obs_rate = float(np.mean(y_col[mask]))
        pred_phys_rate = float(np.mean(p_phys[mask]))
        pred_cal_rate = float(np.mean(oof_probs[mask]))
        bias = pred_cal_rate - obs_rate
        mae = float(np.mean(np.abs(oof_probs[mask] - y_col[mask].astype(np.float64))))
        spatial_cells.append(
            {
                "h3_index": f"{int(cell_u64):x}",
                "building_count": cnt,
                "lon": round(float(np.mean(lons[mask])), 6),
                "lat": round(float(np.mean(lats[mask])), 6),
                "observed_collapses": int(np.sum(y_col[mask])),
                "observed_collapse_rate": round(obs_rate, 4),
                "predicted_physics_rate": round(pred_phys_rate, 4),
                "predicted_calibrated_rate": round(pred_cal_rate, 4),
                "rate_bias": round(bias, 4),
                "abs_rate_error": round(abs(bias), 4),
                "brier_mae": round(mae, 4),
                "mean_vs30_ms": round(float(np.mean(vs30s[mask])), 1),
            }
        )

    spatial_cells.sort(key=lambda c: -float(c["abs_rate_error"]))
    spatial_geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                "properties": {
                    "h3_index": c["h3_index"],
                    "building_count": c["building_count"],
                    "observed_collapse_rate": c["observed_collapse_rate"],
                    "predicted_calibrated_rate": c["predicted_calibrated_rate"],
                    "rate_bias": c["rate_bias"],
                    "abs_rate_error": c["abs_rate_error"],
                    "mean_vs30_ms": c["mean_vs30_ms"],
                    "color": (
                        "#ef4444"
                        if float(c["abs_rate_error"]) >= 0.25
                        else ("#f59e0b" if float(c["abs_rate_error"]) >= 0.12 else "#10b981")
                    ),
                },
            }
            for c in spatial_cells
        ],
    }

    manifest_path = REAL_DATA_DIR / "manifest.json"
    dataset_version = "local-prod"
    if manifest_path.exists():
        try:
            man = json.loads(manifest_path.read_text(encoding="utf-8"))
            gen = str(man.get("generated_at_utc") or "").strip()
            if gen:
                dataset_version = gen
        except (OSError, ValueError):
            pass

    cal_col_dict = (
        calibrated_block["collapse"]
        if calibrated_block is not None and isinstance(calibrated_block.get("collapse"), dict)
        else {}
    )
    compute_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    result: dict[str, Any] = {
        "status": "success",
        "event": "6 Şubat 2023 Pazarcık Depremi (Mw 7.8) — Antakya",
        "ground_truth_source": "Zenodo-18437501 Visual Inspection (CC BY 4.0) + Overture Buildings",
        "dataset_version": dataset_version,
        "match_coverage": {
            "matched_buildings": n,
            "total_validation_points": total_val_pts,
            "coverage_pct": round(100.0 * n / max(1, total_val_pts), 2),
            "insar_raster_coverage": insar_raster_coverage,
        },
        "uncertainty_summary": {
            "physics_brier": phys_metrics.get("brier_score"),
            "physics_ece": phys_metrics.get("ece_10bin"),
            "calibrated_brier": cal_col_dict.get("brier_score"),
            "calibrated_ece": cal_col_dict.get("ece_10bin"),
            "spatial_cv_folds": 5 if calibrated_block is not None else 0,
        },
        "total_validation_points": total_val_pts,
        "total_validation_collapses": total_val_collapses,
        "total_validation_severe_ds3_plus": total_val_severe,
        "matched_buildings": n,
        "matched_collapses": int(np.sum(y_col)),
        "matched_severe_ds3_plus": int(np.sum(y_sev)),
        "engine_mode": "fast_asb14" if fast_mode else "full_7gmpe_logic_tree",
        "physics_only": {
            **phys_metrics,
            "confusion_matrix": phys_cm,
            "grade_confusion_5x5": grade_matrix,
        },
        "insar_calibrated": calibrated_block,
        "spatial_error_summary": {
            "evaluated_h3_cells": len(spatial_cells),
            "mean_cell_abs_error": round(
                float(np.mean([c["abs_rate_error"] for c in spatial_cells]))
                if spatial_cells
                else 0.0,
                4,
            ),
            "worst_cells": spatial_cells[:20],
            "best_calibrated_cells": sorted(
                spatial_cells, key=lambda c: float(c["abs_rate_error"])
            )[:10],
        },
        "spatial_error_geojson": spatial_geojson,
        "compute_ms": compute_ms,
    }

    if is_default_paths:
        with _VALIDATION_LOCK:
            _VALIDATION_CACHE[cache_key] = result
    return result


def _rjb_point_to_trace_km(
    lon: float,
    lat: float,
    trace: list[tuple[float, float]],
) -> float:
    kx = 111.32 * max(0.2, math.cos(math.radians(lat)))
    ky = 110.57
    best = float("inf")
    for idx in range(len(trace) - 1):
        ax, ay = (trace[idx][0] - lon) * kx, (trace[idx][1] - lat) * ky
        bx, by = (trace[idx + 1][0] - lon) * kx, (trace[idx + 1][1] - lat) * ky
        vx, vy = bx - ax, by - ay
        seg_sq = vx * vx + vy * vy
        if seg_sq <= 1e-9:
            d = math.hypot(ax, ay)
        else:
            t = max(0.0, min(1.0, (-ax * vx - ay * vy) / seg_sq))
            d = math.hypot(ax + t * vx, ay + t * vy)
        if d < best:
            best = d
    return max(0.0, best)


def _summarize_station_subset(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "count": 0,
            "mean_ln_residual": 0.0,
            "median_ratio_obs_over_pred": 0.0,
            "rmse_ln_pga": 0.0,
            "mae_pga_g": 0.0,
            "rmse_ln_pgv": 0.0,
            "mae_mmi": 0.0,
            "mean_pred_sigma_ln": 0.0,
            "std_z_score": 0.0,
            "within_1_sigma_pct": 0.0,
            "within_2_sigma_pct": 0.0,
        }
    ln_res = np.array([float(r["ln_res_pga"]) for r in rows], dtype=np.float64)
    z_signed = np.array([float(r["z_pga"]) for r in rows], dtype=np.float64)
    z_vals = np.abs(z_signed)
    sigmas = np.array([float(r["sigma_ln"]) for r in rows], dtype=np.float64)
    obs_pga = np.array([float(r["obs_pga_g"]) for r in rows], dtype=np.float64)
    pred_pga = np.array([float(r["pred_pga_g"]) for r in rows], dtype=np.float64)
    ratios = obs_pga / np.maximum(1e-6, pred_pga)

    ln_res_pgv = np.array(
        [float(r["ln_res_pgv"]) for r in rows if r["ln_res_pgv"] is not None],
        dtype=np.float64,
    )
    mmi_errs = np.array(
        [float(r["mmi_err"]) for r in rows if r["mmi_err"] is not None],
        dtype=np.float64,
    )

    return {
        "count": len(rows),
        "mean_ln_residual": round(float(np.mean(ln_res)), 4),
        "median_ratio_obs_over_pred": round(float(np.median(ratios)), 4),
        "rmse_ln_pga": round(float(np.sqrt(np.mean(ln_res * ln_res))), 4),
        "mae_pga_g": round(float(np.mean(np.abs(obs_pga - pred_pga))), 4),
        "rmse_ln_pgv": (
            round(float(np.sqrt(np.mean(ln_res_pgv * ln_res_pgv))), 4)
            if len(ln_res_pgv) > 0
            else 0.0
        ),
        "mae_mmi": (
            round(float(np.mean(np.abs(mmi_errs))), 3) if len(mmi_errs) > 0 else 0.0
        ),
        "mean_pred_sigma_ln": round(float(np.mean(sigmas)), 4),
        "std_z_score": round(float(np.std(z_signed)), 4),
        "within_1_sigma_pct": round(float(np.mean(z_vals <= 1.0) * 100.0), 2),
        "within_2_sigma_pct": round(float(np.mean(z_vals <= 2.0) * 100.0), 2),
    }


def run_2023_event_station_comparison(
    event_key: str,
    *,
    correlation_length_km: float = 30.0,
    refresh: bool = False,
) -> dict[str, Any]:
    """Compare a 2023 earthquake against sourced stations under frozen GMPE/Kriging settings.

    Uses the exact same OpenQuake-parity ASB14 engine and Residual Kriging configuration
    (``correlation_length_km = 30.0``, GMPE total prior ``sigma_ln`` with predictive
    observation nugget fraction ``0.10``) across Pazarcik, Elbistan, and Defne without
    per-event parameter tuning.
    """
    key = event_key.strip().lower()
    if key not in HISTORICAL_2023_EVENTS:
        raise ValueError(
            f"Unsupported 2023 validation event '{event_key}'. "
            f"Expected one of: {sorted(HISTORICAL_2023_EVENTS)}"
        )

    corr_key = round(float(correlation_length_km), 2)
    cache_id = (key, corr_key)
    if not refresh:
        with _VALIDATION_LOCK:
            cached = _EVENT_STATIONS_CACHE.get(cache_id)
            if cached is not None:
                return cached

    t0 = time.perf_counter()
    import zemin_core

    spec = HISTORICAL_2023_EVENTS[key]
    stations = load_real_strong_motion_stations(key)
    trace = load_real_rupture_trace(key) or list(spec["fallback_trace"])

    mw = float(spec["magnitude"])
    depth_km = float(spec["depth_km"])
    mech = str(spec["fault_mechanism"])
    usgs_event_id = str(spec["usgs_event_id"])
    network_counts: dict[str, int] = {}
    rows: list[dict[str, Any]] = []

    for st in stations:
        net = st.network.strip() or st.code.split(".")[0]
        network_counts[net] = network_counts.get(net, 0) + 1
        r_jb = _rjb_point_to_trace_km(st.lon, st.lat, trace)
        raw = json.loads(
            zemin_core.calc_gmpe(
                mw,
                depth_km,
                mech != "normal",
                float(st.vs30),
                float(r_jb),
                mech,
            )
        )
        pred_pga = max(1e-5, float(raw["pga_g"]))
        pred_pgv = max(1e-4, float(raw["pgv_cms"]))
        pred_mmi = float(raw["mmi"])
        sigma_ln = max(1e-4, float(raw["sigma_ln"]))

        obs_pga = max(1e-5, float(st.pga_recorded_g))
        obs_pgv = float(st.pgv_recorded_cms)
        obs_mmi = float(st.mmi_observed)

        ln_res_pga = math.log(obs_pga / pred_pga)
        z_pga = ln_res_pga / sigma_ln
        ln_res_pgv = math.log(obs_pgv / pred_pgv) if obs_pgv > 0.0 else None
        mmi_err = (obs_mmi - pred_mmi) if obs_mmi > 0.0 else None

        rows.append(
            {
                "code": st.code,
                "name": st.name,
                "network": net,
                "lon": round(float(st.lon), 5),
                "lat": round(float(st.lat), 5),
                "vs30_ms": round(float(st.vs30), 1),
                "r_jb_km": round(float(r_jb), 2),
                "obs_pga_g": round(float(st.pga_recorded_g), 4),
                "pred_pga_g": round(pred_pga, 4),
                "obs_pgv_cms": round(obs_pgv, 2),
                "pred_pgv_cms": round(pred_pgv, 2),
                "obs_mmi": round(obs_mmi, 2),
                "pred_mmi": round(pred_mmi, 2),
                "sigma_ln": round(sigma_ln, 4),
                "sigma_ln_pga": round(sigma_ln, 4),
                "ln_res_pga": round(ln_res_pga, 4),
                "z_pga": round(z_pga, 3),
                "ln_res_pgv": round(ln_res_pgv, 4) if ln_res_pgv is not None else None,
                "mmi_err": round(mmi_err, 3) if mmi_err is not None else None,
            }
        )

    # Leave-one-out Residual Kriging using the exact same Rust engine and frozen parameters
    lons_all = [float(st.lon) for st in stations]
    lats_all = [float(st.lat) for st in stations]
    res_all = [float(r["ln_res_pga"]) for r in rows]
    pred_all = [float(r["pred_pga_g"]) for r in rows]

    nugget_fraction = 0.10
    loo_rows: list[dict[str, Any]] = []
    for idx in range(len(stations)):
        other_lons = lons_all[:idx] + lons_all[idx + 1 :]
        other_lats = lats_all[:idx] + lats_all[idx + 1 :]
        other_res = res_all[:idx] + res_all[idx + 1 :]
        prior_sig = float(rows[idx]["sigma_ln_pga"])
        if other_lons:
            cond_list, sigma_list = zemin_core.assimilate_stations_kriging(
                [lons_all[idx]],
                [lats_all[idx]],
                [pred_all[idx]],
                other_lons,
                other_lats,
                other_res,
                float(correlation_length_km),
                25,
                prior_sig,
                nugget_fraction,
            )
            loo_pred = max(1e-5, float(cond_list[0]))
            loo_sig = max(1e-4, float(sigma_list[0]))
        else:
            loo_pred = pred_all[idx]
            loo_sig = prior_sig
        obs_pga = float(rows[idx]["obs_pga_g"])
        loo_ln_res = math.log(max(1e-5, obs_pga) / loo_pred)
        rows[idx]["loo_kriging_pga_g"] = round(loo_pred, 4)
        rows[idx]["loo_kriging_sigma_ln"] = round(loo_sig, 4)
        rows[idx]["loo_ln_res_pga"] = round(loo_ln_res, 4)
        loo_rows.append(
            {
                "r_jb_km": rows[idx]["r_jb_km"],
                "sigma_ln": round(loo_sig, 4),
                "ln_res_pga": loo_ln_res,
                "z_pga": loo_ln_res / loo_sig,
                "obs_pga_g": obs_pga,
                "pred_pga_g": loo_pred,
                "ln_res_pgv": None,
                "mmi_err": None,
            }
        )

    near_field_rows = [r for r in rows if float(r["r_jb_km"]) <= 50.0]
    near_field_loo_rows = [r for r in loo_rows if float(r["r_jb_km"]) <= 50.0]
    hatay_rows = [
        r
        for r in rows
        if str(r["code"]).startswith("TK.31")
        or (35.8 <= float(r["lat"]) <= 36.9 and 35.8 <= float(r["lon"]) <= 36.7)
    ]

    priority_codes = (
        {
            "TK.4614",
            "TK.2708",
            "TK.3129",
            "TK.3123",
            "TK.3126",
            "TK.3124",
            "TK.3135",
            "TK.3138",
            "TK.4612",
            "KO.KHMN",
        }
        if key == "pazarcik"
        else set()
    )
    sorted_by_rjb = sorted(rows, key=lambda r: float(r["r_jb_km"]))
    key_stations = [r for r in sorted_by_rjb if str(r["code"]) in priority_codes]
    seen_codes = {str(r["code"]) for r in key_stations}
    for r in sorted_by_rjb:
        if len(key_stations) >= 15:
            break
        if str(r["code"]) not in seen_codes:
            key_stations.append(r)
            seen_codes.add(str(r["code"]))
    key_stations.sort(key=lambda r: float(r["r_jb_km"]))

    r_jb_vals = [float(r["r_jb_km"]) for r in rows]
    min_r_jb = round(min(r_jb_vals), 2) if r_jb_vals else 0.0
    max_r_jb = round(max(r_jb_vals), 2) if r_jb_vals else 0.0
    coverage_note = (
        f"En yakın istasyon R_jb = {min_r_jb} km; 0–50 km yakın fay bandında istasyon yok "
        f"(yalnızca {len(rows)} uzak saha istasyonu mevcut)."
        if not near_field_rows
        else (
            f"R_jb aralığı {min_r_jb}–{max_r_jb} km; 0–50 km yakın fay bandında "
            f"{len(near_field_rows)} istasyon mevcut."
        )
    )

    uncond_blocks: dict[str, Any] = {
        "all_stations": _summarize_station_subset(rows),
        "near_field_rjb_lte_50km": _summarize_station_subset(near_field_rows),
    }
    if key == "pazarcik":
        uncond_blocks["hatay_antakya"] = _summarize_station_subset(hatay_rows)

    mean_prior_sigma_sq = (
        round(float(np.mean([float(r["sigma_ln_pga"]) ** 2 for r in rows])), 4) if rows else 0.5071
    )
    mean_nugget = round(nugget_fraction * mean_prior_sigma_sq, 4)

    result: dict[str, Any] = {
        "status": "success",
        "event_key": key,
        "event": str(spec["label"]),
        "usgs_event_id": usgs_event_id,
        "min_r_jb_km": min_r_jb,
        "max_r_jb_km": max_r_jb,
        "data_coverage_note": coverage_note,
        "sources": {
            "station_dataset": "data/real/usgs_2023_stations.parquet",
            "upstream_catalog": str(spec["upstream_catalog"]),
            "rupture_dataset": (
                f"data/real/usgs_2023_ruptures.json "
                f"(USGS ShakeMap finite-fault rupture trace, {usgs_event_id})"
            ),
            "networks": {
                "counts": network_counts,
                "descriptions": {
                    "TK": (
                        "AFAD (T.C. İçişleri Bakanlığı Afet ve Acil Durum Yönetimi Başkanlığı)"
                    ),
                    "KO": (
                        "KOERI (Boğaziçi Üni. Kandilli Rasathanesi ve Deprem Araştırma Enst.)"
                    ),
                    "TU": (
                        f"TÜBİTAK / Ulusal Sismoloji Ağı Katkısı (USGS ComCat via {usgs_event_id})"
                    ),
                },
            },
            "gmpe_model": (
                "Akkar, Sandikkaya & Bommer (2014) [ASB14] — "
                "OpenQuake AkkarEtAlRjb2014 parity"
            ),
            "scenario_params": {
                "magnitude": mw,
                "depth_km": depth_km,
                "fault_mechanism": mech,
                "rupture_points": len(trace),
                "kriging_correlation_length_km": float(correlation_length_km),
                "kriging_prior_sigma_source": "gmpe_sigma_ln",
                "kriging_prior_sigma_sq": mean_prior_sigma_sq,
                "kriging_nugget_fraction": nugget_fraction,
                "kriging_nugget": mean_nugget,
                "per_event_tuning": False,
            },
        },
        "station_count": len(rows),
        "metrics_unconditioned_asb14": uncond_blocks,
        "metrics_loo_kriging_conditioned": _summarize_station_subset(loo_rows),
        "metrics_loo_kriging_near_field_50km": _summarize_station_subset(near_field_loo_rows),
        "key_stations": key_stations,
        "stations": sorted_by_rjb,
        "compute_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }

    with _VALIDATION_LOCK:
        _EVENT_STATIONS_CACHE[cache_id] = result
    return result


def run_pazarcik_station_comparison(
    *,
    correlation_length_km: float = 30.0,
    refresh: bool = False,
) -> dict[str, Any]:
    """Compare Pazarcik Mw 7.8 ASB14 predictions against 257 sourced AFAD/KOERI stations."""
    return run_2023_event_station_comparison(
        "pazarcik",
        correlation_length_km=correlation_length_km,
        refresh=refresh,
    )


def run_2023_multi_event_station_benchmark(
    *,
    correlation_length_km: float = 30.0,
    refresh: bool = False,
) -> dict[str, Any]:
    """Run identical frozen ASB14 + LOO Kriging benchmark across Pazarcik, Elbistan & Defne."""
    events: dict[str, dict[str, Any]] = {}
    summary_table: list[dict[str, Any]] = []
    for ev_key in ("pazarcik", "elbistan", "defne"):
        ev_res = run_2023_event_station_comparison(
            ev_key,
            correlation_length_km=correlation_length_km,
            refresh=refresh,
        )
        events[ev_key] = ev_res
        u_all = ev_res["metrics_unconditioned_asb14"]["all_stations"]
        u_nf = ev_res["metrics_unconditioned_asb14"]["near_field_rjb_lte_50km"]
        k_all = ev_res["metrics_loo_kriging_conditioned"]
        k_nf = ev_res["metrics_loo_kriging_near_field_50km"]
        summary_table.append(
            {
                "event_key": ev_key,
                "event": ev_res["event"],
                "usgs_event_id": ev_res["usgs_event_id"],
                "station_count": ev_res["station_count"],
                "near_field_count": u_nf["count"],
                "min_r_jb_km": ev_res["min_r_jb_km"],
                "max_r_jb_km": ev_res["max_r_jb_km"],
                "networks": ev_res["sources"]["networks"]["counts"],
                "data_coverage_note": ev_res["data_coverage_note"],
                "unconditioned_all": u_all,
                "loo_kriging_all": k_all,
                "unconditioned_near_field_50km": u_nf,
                "loo_kriging_near_field_50km": k_nf,
            }
        )

    return {
        "status": "success",
        "frozen_settings": {
            "gmpe_model": "ASB14 (OpenQuake AkkarEtAlRjb2014 parity)",
            "kriging_correlation_length_km": float(correlation_length_km),
            "kriging_prior_sigma_source": "gmpe_sigma_ln",
            "kriging_prior_sigma_sq": round(0.7121**2, 4),
            "kriging_nugget_fraction": 0.10,
            "kriging_nugget": round(0.10 * (0.7121**2), 4),
            "per_event_tuning": False,
        },
        "summary_table": summary_table,
        "events": events,
    }
