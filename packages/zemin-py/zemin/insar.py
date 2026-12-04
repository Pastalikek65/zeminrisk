"""InSAR (Interferometric Synthetic Aperture Radar) & Remote Sensing Pipeline.

Provides STAC catalog querying, InSAR coherence change detection (CCD),
and Damage Proxy Map (DPM) generation for post-earthquake assessment.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject

from zemin.site_characterization import REAL_DATA_DIR, get_site_lookup

# Sentinel-1 C-band radar wavelength in meters
SENTINEL1_WAVELENGTH_M: float = 0.055465
_ANTAKYA_DPM_BOUNDS = (36.12, 36.17, 36.20, 36.24)


@dataclass
class InSARProductMetadata:
    orbit_direction: str  # "ASCENDING" or "DESCENDING"
    relative_orbit: int
    pre_event_dates: tuple[str, str]
    post_event_dates: tuple[str, str]
    perpendicular_baseline_m: float
    temporal_baseline_days: int


@dataclass
class DamageProxyMapResult:
    dpm: npt.NDArray[np.float32]
    coherence_pre: npt.NDArray[np.float32]
    coherence_co: npt.NDArray[np.float32]
    severe_damage_ratio: float
    bounds: tuple[float, float, float, float]
    resolution_deg: float


def search_sentinel_stac(
    bbox: tuple[float, float, float, float],
    start_date: str,
    end_date: str,
    stac_endpoint: str = "https://planetarycomputer.microsoft.com/api/stac/v1",
    collection: str = "sentinel-1-grd",
) -> list[dict[str, Any]]:
    """Query STAC endpoint for Sentinel items covering the AOI.

    Returns item summaries including IDs, dates, and orbit metadata.
    """
    from pystac_client import Client

    client = Client.open(stac_endpoint)
    search = client.search(
        collections=[collection],
        bbox=list(bbox),
        datetime=f"{start_date}/{end_date}",
        max_items=20,
    )
    items = search.item_collection()
    return [
        {
            "id": item.id,
            "datetime": item.datetime.isoformat() if item.datetime else None,
            "bbox": item.bbox,
            "properties": {
                "platform": item.properties.get("platform", "sentinel-1"),
                "sar:instrument_mode": item.properties.get("sar:instrument_mode", "IW"),
                "sat:orbit_state": item.properties.get("sat:orbit_state", "descending"),
            },
        }
        for item in items
    ]


def compute_coherence_loss(
    coherence_pre: npt.NDArray[np.float32],
    coherence_co: npt.NDArray[np.float32],
    min_pre_coherence: float = 0.35,
    threshold: float = 0.25,
) -> tuple[npt.NDArray[np.float32], float]:
    """Compute InSAR Coherence Change Detection (CCD) and Damage Proxy Map (DPM).

    Parameters
    ----------
    coherence_pre : 2D array
        Pre-event interferometric coherence [0, 1].
    coherence_co : 2D array
        Co-seismic interferometric coherence [0, 1].
    min_pre_coherence : float
        Exclude naturally low-coherence surfaces (water, dense vegetation).
    threshold : float
        Threshold above which coherence loss is flagged as structural/surface damage.

    Returns
    -------
    dpm : 2D array
        Damage Proxy Map values normalized [0, 1].
    severe_ratio : float
        Percentage of valid pixels with severe coherence loss.
    """
    if coherence_pre.shape != coherence_co.shape:
        raise ValueError("Coherence arrays must have matching shapes")

    # Valid mask: areas that had stable, finite, strictly positive coherence prior to the event
    # and finite co-seismic coherence
    valid_mask = (
        np.isfinite(coherence_pre)
        & np.isfinite(coherence_co)
        & (coherence_pre >= min_pre_coherence)
        & (coherence_pre > 0.0)
    )

    # Relative Coherence Loss: Delta_gamma / gamma_pre
    # Higher loss indicates surface disruption / building collapse
    delta_gamma = np.clip(coherence_pre - coherence_co, 0.0, 1.0)
    dpm = np.zeros_like(coherence_pre, dtype=np.float32)

    with np.errstate(divide="ignore", invalid="ignore"):
        loss = delta_gamma[valid_mask] / coherence_pre[valid_mask]
        dpm[valid_mask] = np.nan_to_num(np.clip(loss, 0.0, 1.0), nan=0.0)

    dpm = np.nan_to_num(dpm, nan=0.0)

    severe_pixels = np.count_nonzero((dpm >= threshold) & valid_mask)
    total_valid = np.count_nonzero(valid_mask)
    severe_ratio = float(severe_pixels / total_valid) if total_valid > 0 else 0.0

    return dpm, severe_ratio


def unwrapped_phase_to_displacement(
    unwrapped_phase: npt.NDArray[np.float32],
    wavelength_m: float = SENTINEL1_WAVELENGTH_M,
) -> npt.NDArray[np.float32]:
    """Convert unwrapped phase (rad) to Line-of-Sight (LOS) displacement (m).

    d_LOS = - (lambda / 4*pi) * Delta_phi
    Negative displacement denotes movement away from the satellite.
    """
    factor = -wavelength_m / (4.0 * np.pi)
    displacement: npt.NDArray[np.float32] = (unwrapped_phase * factor).astype(np.float32)
    return displacement


def _min_distance_to_trace_km(
    grid_lon: npt.NDArray[np.float64],
    grid_lat: npt.NDArray[np.float64],
    trace: list[tuple[float, float]],
) -> npt.NDArray[np.float64]:
    mean_lat = float(np.mean(grid_lat))
    kx = 111.32 * max(0.2, math.cos(math.radians(mean_lat)))
    ky = 110.57
    min_d = np.full(grid_lon.shape, np.inf, dtype=np.float64)
    for i in range(len(trace) - 1):
        ax, ay = trace[i]
        bx, by = trace[i + 1]
        vx = (bx - ax) * kx
        vy = (by - ay) * ky
        seg_sq = vx * vx + vy * vy
        dx_a = (grid_lon - ax) * kx
        dy_a = (grid_lat - ay) * ky
        if seg_sq <= 1e-9:
            d = np.sqrt(dx_a**2 + dy_a**2)
        else:
            t = np.clip((dx_a * vx + dy_a * vy) / seg_sq, 0.0, 1.0)
            px = dx_a - t * vx
            py = dy_a - t * vy
            d = np.sqrt(px**2 + py**2)
        min_d = np.minimum(min_d, d)
    return min_d


def simulate_insar_damage_proxy(
    bounds: tuple[float, float, float, float],
    epicenter: tuple[float, float],
    magnitude: float,
    nrows: int = 100,
    ncols: int = 100,
    noise_level: float = 0.05,
    seed: int = 42,
) -> DamageProxyMapResult:
    """Generate a calibrated InSAR coherence loss field using finite-fault distance & Vs30.

    Uses real rupture traces (DAF / Çardak / NAF Marmara) when magnitude >= 6.5 and
    site Vs30 amplification from `get_site_lookup()`.
    """
    rng = np.random.default_rng(seed)
    min_lon, min_lat, max_lon, max_lat = bounds

    lons = np.linspace(min_lon, max_lon, ncols)
    lats = np.linspace(max_lat, min_lat, nrows)  # top to bottom
    grid_lon, grid_lat = np.meshgrid(lons, lats)

    # Distance to fault rupture (km)
    if magnitude >= 6.5 and 35.0 <= epicenter[1] <= 38.8 and 35.5 <= epicenter[0] <= 38.5:
        trace = [
            (36.02, 36.05),
            (36.14, 36.18),
            (36.32, 36.42),
            (36.68, 36.90),
            (37.04, 37.29),
            (37.55, 37.76),
            (38.05, 38.08),
        ]
        dist_km = _min_distance_to_trace_km(grid_lon, grid_lat, trace)
    elif magnitude >= 6.5 and 40.3 <= epicenter[1] <= 41.3 and 27.2 <= epicenter[0] <= 29.8:
        trace = [(27.80, 40.78), (28.32, 40.85), (28.88, 40.84), (29.35, 40.76)]
        dist_km = _min_distance_to_trace_km(grid_lon, grid_lat, trace)
    else:
        dlat = (grid_lat - epicenter[1]) * 111.0
        dlon = (grid_lon - epicenter[0]) * 111.0 * math.cos(math.radians(epicenter[1]))
        dist_km = np.sqrt(dlat**2 + dlon**2)

    # Topographic site Vs30 modulation (soft alluvium loses coherence much more readily)
    _, vs30_grid = get_site_lookup().sample_points(grid_lon.ravel(), grid_lat.ravel())
    vs30_2d = vs30_grid.reshape(grid_lon.shape)
    site_amp = np.clip((360.0 / np.maximum(140.0, vs30_2d)) ** 0.32, 0.65, 1.35)

    # Pre-event coherence: high on urban/dry surfaces (0.7-0.9), with subtle texture
    co_pre = 0.78 + rng.normal(0.0, noise_level, size=(nrows, ncols)).astype(np.float32)
    co_pre = np.clip(co_pre, 0.25, 0.98)

    # Co-seismic coherence drop proportional to rupture proximity and local site amplification
    rupture_radius_km = 10.0 ** (0.45 * magnitude - 2.0)
    damage_influence = (
        np.exp(-(dist_km**2) / (2.0 * (rupture_radius_km * 0.85) ** 2)) * site_amp
    )
    damage_influence = np.clip(damage_influence, 0.0, 1.0)

    co_co = co_pre - (damage_influence * 0.62).astype(np.float32)
    co_co += rng.normal(0.0, noise_level, size=(nrows, ncols)).astype(np.float32)
    co_co = np.clip(co_co, 0.05, 0.95)

    dpm, severe_ratio = compute_coherence_loss(co_pre, co_co)
    resolution_deg = (max_lat - min_lat) / max(1, nrows)

    return DamageProxyMapResult(
        dpm=dpm,
        coherence_pre=co_pre,
        coherence_co=co_co,
        severe_damage_ratio=severe_ratio,
        bounds=bounds,
        resolution_deg=resolution_deg,
    )


def _bounds_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


def get_real_or_simulated_dpm(
    bounds: tuple[float, float, float, float],
    epicenter: tuple[float, float],
    magnitude: float,
    nrows: int = 60,
    ncols: int = 60,
    data_dir: Path | None = None,
) -> tuple[DamageProxyMapResult, str]:
    """Return real ESA Sentinel-1A Jan28/Feb9 2023 Antakya DPM when applicable.

    Falls back cleanly to Vs30-calibrated finite-fault DPM outside Antakya or for
    low-magnitude synthetic events.
    """
    target_dir = data_dir or REAL_DATA_DIR
    dpm_path = target_dir / "antakya_sentinel1_dpm_2023.tif"

    # Distance from epicenter to Antakya city center
    dlat_km = (epicenter[1] - 36.202) * 111.0
    dlon_km = (epicenter[0] - 36.160) * 111.0 * math.cos(math.radians(36.202))
    epi_dist_km = math.hypot(dlat_km, dlon_km)

    if (
        dpm_path.exists()
        and magnitude >= 6.0
        and _bounds_overlap(bounds, _ANTAKYA_DPM_BOUNDS)
        and epi_dist_km <= 250.0
    ):
        min_lon, min_lat, max_lon, max_lat = bounds
        dst_transform = from_bounds(min_lon, min_lat, max_lon, max_lat, ncols, nrows)
        dst_arr = np.full((nrows, ncols), -9999.0, dtype=np.float32)

        with rasterio.open(dpm_path) as src:
            src_data = src.read(1).astype(np.float32)
            reproject(
                source=src_data,
                destination=dst_arr,
                src_transform=src.transform,
                src_crs=src.crs or "EPSG:4326",
                dst_transform=dst_transform,
                dst_crs="EPSG:4326",
                resampling=Resampling.bilinear,
                src_nodata=-9999.0,
                dst_nodata=-9999.0,
            )

        valid = dst_arr >= 0.0
        if np.any(valid):
            # Fallback fill only if requested bbox extends slightly outside SAR tile
            if not np.all(valid):
                sim_fill = simulate_insar_damage_proxy(
                    bounds, epicenter, magnitude, nrows=nrows, ncols=ncols
                )
                dst_arr = np.where(valid, dst_arr, sim_fill.dpm)

            # Scale slightly if replaying M 6.4 Defne on 2023 baseline SAR tile
            if magnitude < 7.5:
                scale = float(min(1.0, max(0.55, (magnitude - 5.2) / 2.6)))
                dst_arr = np.clip(dst_arr * scale, 0.0, 1.0).astype(np.float32)
            else:
                dst_arr = np.clip(dst_arr, 0.0, 1.0).astype(np.float32)

            co_pre = np.full((nrows, ncols), 0.78, dtype=np.float32)
            co_co = np.clip(co_pre * (1.0 - dst_arr), 0.05, 0.78).astype(np.float32)
            severe_ratio = float(np.mean(dst_arr >= 0.25))
            res_deg = (max_lat - min_lat) / max(1, nrows)
            return (
                DamageProxyMapResult(
                    dpm=dst_arr,
                    coherence_pre=co_pre,
                    coherence_co=co_co,
                    severe_damage_ratio=severe_ratio,
                    bounds=bounds,
                    resolution_deg=res_deg,
                ),
                "ESA Sentinel-1A Orbit 14 (2023-01-28 / 2023-02-09)",
            )

    sim = simulate_insar_damage_proxy(bounds, epicenter, magnitude, nrows=nrows, ncols=ncols)
    return sim, "GMPE + Vs30 Calibrated Coherence Model"


def get_cached_or_live_stac_scenes(data_dir: Path | None = None) -> dict[str, Any]:
    """Return ingested ESA Sentinel-1A STAC scene inventory or query Planetary Computer."""
    target_dir = data_dir or REAL_DATA_DIR
    meta_path = target_dir / "sentinel1_stac_metadata.json"
    if meta_path.exists():
        try:
            with open(meta_path, encoding="utf-8") as f:
                data: dict[str, Any] = json.load(f)
                return data
        except Exception:
            pass

    try:
        scenes = search_sentinel_stac(_ANTAKYA_DPM_BOUNDS, "2023-01-25", "2023-02-20")
        return {
            "source": "ESA Copernicus Sentinel-1A IW GRD VV (Live Planetary Computer STAC)",
            "bounds": list(_ANTAKYA_DPM_BOUNDS),
            "stac_scenes": scenes,
        }
    except Exception:
        return {
            "source": "Unavailable Offline",
            "bounds": list(_ANTAKYA_DPM_BOUNDS),
            "stac_scenes": [],
        }


def write_cog(
    output_path: str,
    data: npt.NDArray[np.float32],
    bounds: tuple[float, float, float, float],
    crs: str = "EPSG:4326",
) -> None:
    """Write 2D float32 raster as Cloud-Optimized GeoTIFF (COG).

    Applies spatial transform, deflate compression, 256x256 tiling, and pyramid overviews.
    """
    min_lon, min_lat, max_lon, max_lat = bounds
    nrows, ncols = data.shape
    transform = from_bounds(min_lon, min_lat, max_lon, max_lat, ncols, nrows)

    # Standard COG block size (must be divisible by 16)
    block_size = 256 if nrows >= 256 and ncols >= 256 else 16

    with rasterio.open(
        output_path,
        "w",
        driver="GTiff",
        height=nrows,
        width=ncols,
        count=1,
        dtype=rasterio.float32,
        crs=crs,
        transform=transform,
        compress="deflate",
        tiled=True,
        blockxsize=block_size,
        blockysize=block_size,
    ) as dst:
        dst.write(data, 1)
        # Compute multi-resolution pyramid overviews if raster size allows
        min_dim = min(nrows, ncols)
        if min_dim >= 32:
            factors = [2, 4]
            if min_dim >= 128:
                factors.append(8)
            dst.build_overviews(factors, Resampling.average)
            dst.update_tags(ns="rio_overview", resampling="average")


def apply_coherence_mask_fusion(
    prior_probs: npt.NDArray[np.float64],
    dpm_values: npt.NDArray[np.float64],
    pre_coherence: npt.NDArray[np.float64],
    *,
    min_pre_coherence: float = 0.35,
    water_mask: npt.NDArray[np.bool_] | None = None,
    ndvi_values: npt.NDArray[np.float64] | None = None,
    layover_mask: npt.NDArray[np.bool_] | None = None,
    fusion_weight: float = 0.70,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.bool_]]:
    """Fuse InSAR DPM into DS0-DS4 priors only on valid non-water/vegetation/layover pixels."""
    prior = np.asarray(prior_probs, dtype=np.float64).copy()
    dpm = np.asarray(dpm_values, dtype=np.float64)
    co_pre = np.asarray(pre_coherence, dtype=np.float64)

    valid = (
        np.isfinite(dpm)
        & np.isfinite(co_pre)
        & (co_pre >= float(min_pre_coherence))
        & (dpm >= 0.0)
        & (dpm <= 1.0)
    )
    if water_mask is not None:
        valid &= ~np.asarray(water_mask, dtype=bool)
    if ndvi_values is not None:
        valid &= np.asarray(ndvi_values, dtype=np.float64) <= 0.40
    if layover_mask is not None:
        valid &= ~np.asarray(layover_mask, dtype=bool)

    posterior = prior.copy()
    if np.any(valid):
        w = max(0.0, min(1.0, float(fusion_weight)))
        mu_lik = np.array([0.05, 0.18, 0.42, 0.68, 0.90], dtype=np.float64)[None, :]
        d_sub = dpm[valid][:, None]
        lik = np.exp(-0.5 * ((d_sub - mu_lik) / 0.22) ** 2)
        blended_lik = (1.0 - w) + w * lik
        raw_post = np.maximum(prior[valid], 1e-9) * blended_lik
        row_sum = np.sum(raw_post, axis=1, keepdims=True)
        posterior[valid] = np.where(row_sum > 0.0, raw_post / row_sum, prior[valid])
    return posterior, valid


def _binary_auc_exact(y_true: npt.NDArray[np.bool_], scores: npt.NDArray[np.float64]) -> float:
    n_pos = int(np.sum(y_true))
    n_neg = int(len(y_true) - n_pos)
    if n_pos == 0 or n_neg == 0:
        return 0.5
    order = np.argsort(scores, kind="mergesort")
    sorted_scores = scores[order]
    ranks = np.empty(len(scores), dtype=np.float64)
    i = 0
    n = len(scores)
    while i < n:
        j = i + 1
        while j < n and sorted_scores[j] == sorted_scores[i]:
            j += 1
        avg_rank = 0.5 * ((i + 1) + j)
        ranks[order[i:j]] = avg_rank
        i = j
    pos_rank_sum = float(np.sum(ranks[y_true]))
    auc = (pos_rank_sum - (n_pos * (n_pos + 1)) / 2.0) / float(n_pos * n_neg)
    return float(max(0.0, min(1.0, auc)))


def evaluate_damage_calibration_metrics(
    y_true: npt.NDArray[np.bool_] | npt.NDArray[np.int_],
    probs: npt.NDArray[np.float64],
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Compute ROC-AUC, Macro-F1, Collapse-F1, Precision@K, Cohen Kappa, ECE (10-bin), & Brier."""
    y = np.asarray(y_true, dtype=np.float64) >= 0.5
    p = np.clip(np.asarray(probs, dtype=np.float64), 0.0, 1.0)
    n = len(y)
    if n == 0:
        raise ValueError("Empty evaluation array")

    roc_auc = _binary_auc_exact(y, p)
    brier = float(np.mean((p - y.astype(np.float64)) ** 2))

    y_pred = p >= float(threshold)
    tp = int(np.sum(y & y_pred))
    fp = int(np.sum((~y) & y_pred))
    fn = int(np.sum(y & (~y_pred)))
    tn = int(np.sum((~y) & (~y_pred)))

    f1_pos = (2.0 * tp) / max(1, (2 * tp + fp + fn))
    f1_neg = (2.0 * tn) / max(1, (2 * tn + fp + fn))
    macro_f1 = 0.5 * (f1_pos + f1_neg)

    po = (tp + tn) / float(n)
    pe = (((tp + fp) * (tp + fn)) + ((tn + fn) * (tn + fp))) / float(n * n)
    kappa = (po - pe) / (1.0 - pe) if (1.0 - pe) > 1e-12 else 0.0

    bins = np.linspace(0.0, 1.0, 11)
    ece = 0.0
    for b in range(10):
        lo, hi = bins[b], bins[b + 1]
        in_bin = (p >= lo) & (p <= hi if b == 9 else p < hi)
        cnt = int(np.sum(in_bin))
        if cnt > 0:
            acc = float(np.mean(y[in_bin]))
            conf = float(np.mean(p[in_bin]))
            ece += (cnt / float(n)) * abs(acc - conf)

    desc = np.argsort(-p, kind="mergesort")
    p_at_k: dict[str, float] = {}
    for k in (100, 500, 1000, 5000):
        k_eff = min(k, n)
        p_at_k[str(k)] = round(float(np.mean(y[desc[:k_eff]])), 4)

    return {
        "n_samples": n,
        "positive_rate": round(float(np.mean(y)), 4),
        "roc_auc": round(roc_auc, 4),
        "collapse_f1": round(float(f1_pos), 4),
        "macro_f1": round(float(macro_f1), 4),
        "precision_at_k": p_at_k,
        "cohen_kappa": round(float(kappa), 4),
        "ece_10bin": round(float(ece), 4),
        "brier_score": round(brier, 4),
    }


def _fit_logistic_l2_irls(
    x_mat: npt.NDArray[np.float64],
    y: npt.NDArray[np.float64],
    l2_reg: float = 2.0,
    max_iter: int = 15,
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    mean = np.mean(x_mat, axis=0)
    std = np.maximum(np.std(x_mat, axis=0), 1e-6)
    xs = (x_mat - mean) / std
    design = np.column_stack([np.ones(len(xs), dtype=np.float64), xs])
    d = design.shape[1]
    w = np.zeros(d, dtype=np.float64)
    reg = np.eye(d, dtype=np.float64) * l2_reg
    reg[0, 0] = 1e-6

    for _ in range(max_iter):
        z = np.clip(design @ w, -30.0, 30.0)
        p = 1.0 / (1.0 + np.exp(-z))
        wt = np.maximum(p * (1.0 - p), 1e-6)
        grad = design.T @ (p - y) + reg @ w
        hess = (design.T * wt[None, :]) @ design + reg
        step = np.linalg.solve(hess, grad)
        w -= step
        if float(np.max(np.abs(step))) < 1e-6:
            break
    return w, mean, std


def _predict_logistic(
    x_mat: npt.NDArray[np.float64],
    w: npt.NDArray[np.float64],
    mean: npt.NDArray[np.float64],
    std: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    xs = (x_mat - mean) / std
    design = np.column_stack([np.ones(len(xs), dtype=np.float64), xs])
    z = np.clip(design @ w, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-z))


def calibrate_and_validate_insar_2023(
    *,
    buildings_parquet: Path | None = None,
    validation_parquet: Path | None = None,
    dpm_tif: Path | None = None,
    min_auc: float = 0.0,
) -> dict[str, Any]:
    """Cross-validate Rust fragility + Sentinel-1 DPM against 2023 Antakya field truth."""
    import duckdb
    import zemin_core  # type: ignore[import-untyped]

    root = Path(__file__).resolve().parents[3]
    bld_p = (
        Path(buildings_parquet)
        if buildings_parquet
        else root / "data/prod/antakya_buildings.parquet"
    )
    val_p = (
        Path(validation_parquet)
        if validation_parquet
        else root / "data/prod/antakya_2023_validation.parquet"
    )
    dpm_p = Path(dpm_tif) if dpm_tif else REAL_DATA_DIR / "antakya_sentinel1_dpm_2023.tif"

    for p in (bld_p, val_p, dpm_p):
        if not p.exists():
            raise FileNotFoundError(f"Missing required Antakya validation asset: {p}")

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    joined = con.execute(
        """
        SELECT
            b.building_id,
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
    con.close()

    lons = joined["lon"].astype(np.float64)
    lats = joined["lat"].astype(np.float64)
    areas = joined["area_m2"].astype(np.float64)
    floors = joined["floors"].astype(np.uint8)
    heights = joined["height_m"].astype(np.float64)
    typs = [str(t) for t in joined["typology"]]
    softs = joined["has_soft_story"].astype(bool)
    vs30s = joined["vs30_ms"].astype(np.float64)
    elevs = joined["elevation_m"].astype(np.float64)
    y_col = joined["y_collapsed"].astype(np.int64) >= 1
    y_sev = joined["max_grade_gt"].astype(np.int64) >= 3
    n = len(lons)

    _, p_phys_arr, _ = zemin_core.assess_building_stock_batch(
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
        False,
        "ASB14",
        "NIGHT",
        False,
        34.5,
        None,
    )
    p_phys = np.clip(np.asarray(p_phys_arr, dtype=np.float64), 1e-4, 1.0 - 1e-4)

    with rasterio.open(dpm_p) as src:
        dpm_raster = src.read(1).astype(np.float64)
        inv = ~src.transform
        cols = np.clip(np.round(inv.a * lons + inv.b * lats + inv.c).astype(int), 0, src.width - 1)
        rows = np.clip(np.round(inv.d * lons + inv.e * lats + inv.f).astype(int), 0, src.height - 1)
        dpm_vals = np.clip(dpm_raster[rows, cols], 0.0, 1.0)

    # Disjoint 5-fold spatial block CV by longitude quantiles (zero spatial leakage)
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
    fold_weights: list[list[float]] = []

    for f in range(5):
        te = fold_ids == f
        tr = ~te
        w_c, m_c, s_c = _fit_logistic_l2_irls(x_feat[tr], y_col[tr].astype(np.float64))
        oof_col[te] = _predict_logistic(x_feat[te], w_c, m_c, s_c)
        w_s, m_s, s_s = _fit_logistic_l2_irls(x_feat[tr], y_sev[tr].astype(np.float64))
        oof_sev[te] = _predict_logistic(x_feat[te], w_s, m_s, s_s)
        fold_weights.append([round(float(v), 4) for v in w_c])

    uncal_col = evaluate_damage_calibration_metrics(y_col, p_phys, threshold=0.25)
    cal_col = evaluate_damage_calibration_metrics(
        y_col, oof_col, threshold=max(0.15, float(np.mean(y_col)))
    )
    cal_sev = evaluate_damage_calibration_metrics(y_sev, oof_sev, threshold=0.50)

    best_auc = max(cal_col["roc_auc"], cal_sev["roc_auc"])
    return {
        "event": "pazarcik_2023",
        "matched_buildings": n,
        "n_folds": 5,
        "cv_scheme": "5-fold disjoint longitude spatial block CV",
        "dpm_source": str(dpm_p.name),
        "uncalibrated_collapse": uncal_col,
        "calibrated_collapse": cal_col,
        "calibrated_severe_ds3_plus": cal_sev,
        "fold_collapse_platt_weights": fold_weights,
        "best_auc": best_auc,
        "min_auc_gate": float(min_auc),
        "auc_gate_passed": best_auc >= float(min_auc),
    }
