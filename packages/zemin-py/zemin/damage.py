"""Building Vulnerability, Fragility Curves, and Damage Assessment Engine.

Implements EMS-98 / GEM fragility curves, casualty estimation,
and multi-modal ground motion + InSAR fusion for building stock.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import numpy.typing as npt
import rasterio
from shapely.geometry import Polygon

from zemin.site_characterization import REAL_DATA_DIR, get_site_lookup, vs30_to_tbdy_class

_OSM_BUILDINGS_CACHE: dict[str, gpd.GeoDataFrame] = {}


class BuildingTypology(StrEnum):
    RC_PRE_2000 = "RC_PRE_2000"  # Pre-1999 seismic code RC frame (high vulnerability)
    RC_POST_2000 = "RC_POST_2000"  # Modern compliant RC frame
    UNREINFORCED_MASONRY = "URM"  # Unreinforced brick/stone masonry
    STEEL_FRAME = "STEEL"  # Structural steel frame


@dataclass(frozen=True)
class FragilityParameters:
    """Lognormal median capacity theta (in g) and log-standard deviation beta."""

    theta_slight: float
    theta_moderate: float
    theta_extensive: float
    theta_collapse: float
    beta: float = 0.60


# Regional calibration based on Turkish Building Earthquake Code (TBDY 2018)
# and European Seismic Risk Model (ESRM20)
TYPOLOGY_FRAGILITY: dict[BuildingTypology, FragilityParameters] = {
    BuildingTypology.RC_PRE_2000: FragilityParameters(
        theta_slight=0.12,
        theta_moderate=0.24,
        theta_extensive=0.42,
        theta_collapse=0.68,
        beta=0.62,
    ),
    BuildingTypology.RC_POST_2000: FragilityParameters(
        theta_slight=0.22,
        theta_moderate=0.45,
        theta_extensive=0.78,
        theta_collapse=1.15,
        beta=0.58,
    ),
    BuildingTypology.UNREINFORCED_MASONRY: FragilityParameters(
        theta_slight=0.08,
        theta_moderate=0.16,
        theta_extensive=0.30,
        theta_collapse=0.48,
        beta=0.65,
    ),
    BuildingTypology.STEEL_FRAME: FragilityParameters(
        theta_slight=0.30,
        theta_moderate=0.60,
        theta_extensive=1.05,
        theta_collapse=1.55,
        beta=0.55,
    ),
}


def lognormal_cdf(
    im: npt.NDArray[np.float64],
    theta: float,
    beta: float,
) -> npt.NDArray[np.float64]:
    """Vectorized lognormal cumulative distribution function: Phi((ln(IM) - ln(theta)) / beta)."""
    im_arr = np.asarray(im, dtype=np.float64)
    result = np.zeros_like(im_arr, dtype=np.float64)
    positive_mask = (im_arr > 0.0) & np.isfinite(im_arr)
    if not np.any(positive_mask):
        return result

    im_pos = im_arr[positive_mask]
    im_safe = np.maximum(im_pos, 1e-6)
    x = (np.log(im_safe) - math.log(theta)) / beta
    # Approximation of erf for vectorization: 0.5 * (1 + erf(x / sqrt(2)))
    # scipy.special.erf equivalent using math or vectorized expansion
    erf_vec = np.vectorize(math.erf)
    result[positive_mask] = np.clip(0.5 * (1.0 + erf_vec(x / math.sqrt(2.0))), 0.0, 1.0).astype(
        np.float64
    )
    return result


def evaluate_fragility_state_probabilities(
    pga_array: npt.NDArray[np.float64],
    typology: BuildingTypology,
) -> dict[str, npt.NDArray[np.float64]]:
    """Compute discrete probabilities for damage states DS0 (None) through DS4 (Collapse)."""
    params = TYPOLOGY_FRAGILITY[typology]

    p_ge_ds1 = lognormal_cdf(pga_array, params.theta_slight, params.beta)
    p_ge_ds2 = lognormal_cdf(pga_array, params.theta_moderate, params.beta)
    p_ge_ds3 = lognormal_cdf(pga_array, params.theta_extensive, params.beta)
    p_ge_ds4 = lognormal_cdf(pga_array, params.theta_collapse, params.beta)

    # Discrete probabilities
    p_ds0 = np.clip(1.0 - p_ge_ds1, 0.0, 1.0)
    p_ds1 = np.clip(p_ge_ds1 - p_ge_ds2, 0.0, 1.0)
    p_ds2 = np.clip(p_ge_ds2 - p_ge_ds3, 0.0, 1.0)
    p_ds3 = np.clip(p_ge_ds3 - p_ge_ds4, 0.0, 1.0)
    p_ds4 = p_ge_ds4

    expected_ds = p_ds1 * 1.0 + p_ds2 * 2.0 + p_ds3 * 3.0 + p_ds4 * 4.0

    return {
        "p_none": p_ds0,
        "p_slight": p_ds1,
        "p_moderate": p_ds2,
        "p_extensive": p_ds3,
        "p_collapse": p_ds4,
        "expected_damage_state": expected_ds,
    }


def beta_pdf(x: npt.NDArray[np.float64], a: float, b: float) -> npt.NDArray[np.float64]:
    """Beta probability density function with log-gamma normalization for numerical stability."""
    log_beta_const = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    x_safe = np.clip(x, 1e-4, 1.0 - 1e-4)
    log_pdf = (a - 1.0) * np.log(x_safe) + (b - 1.0) * np.log(1.0 - x_safe) - log_beta_const
    return np.exp(log_pdf)


def bayesian_insar_fragility_fusion(
    p_none: npt.NDArray[np.float64],
    p_slight: npt.NDArray[np.float64],
    p_moderate: npt.NDArray[np.float64],
    p_extensive: npt.NDArray[np.float64],
    p_collapse: npt.NDArray[np.float64],
    dpm_values: npt.NDArray[np.float64],
) -> dict[str, npt.NDArray[np.float64]]:
    """Perform rigorous Bayesian updating of damage state probabilities using InSAR DPM evidence.

    Priors: GEM / EMS-98 fragility curve state probabilities P(DS_k | PGA).
    Likelihoods: Beta distributions calibrated to radar decorrelation (Fielding et al. 2005).
        - DS0: Beta(1.5, 6.0) (mean ~0.20)
        - DS1: Beta(2.5, 5.0) (mean ~0.33)
        - DS2: Beta(4.0, 4.0) (mean ~0.50)
        - DS3: Beta(6.0, 3.0) (mean ~0.67)
        - DS4: Beta(8.0, 1.5) (mean ~0.84)
    Posterior: P(DS_k | PGA, DPM) = [L(DPM | DS_k) * P(DS_k)] / Normalizing_Evidence
    """
    dpm = np.asarray(dpm_values, dtype=np.float64)

    # Likelihood densities
    l_0 = beta_pdf(dpm, 1.5, 6.0)
    l_1 = beta_pdf(dpm, 2.5, 5.0)
    l_2 = beta_pdf(dpm, 4.0, 4.0)
    l_3 = beta_pdf(dpm, 6.0, 3.0)
    l_4 = beta_pdf(dpm, 8.0, 1.5)

    # Unnormalized posterior
    unnorm_0 = l_0 * p_none
    unnorm_1 = l_1 * p_slight
    unnorm_2 = l_2 * p_moderate
    unnorm_3 = l_3 * p_extensive
    unnorm_4 = l_4 * p_collapse

    evidence = unnorm_0 + unnorm_1 + unnorm_2 + unnorm_3 + unnorm_4
    evidence = np.maximum(evidence, 1e-12)

    post_0 = unnorm_0 / evidence
    post_1 = unnorm_1 / evidence
    post_2 = unnorm_2 / evidence
    post_3 = unnorm_3 / evidence
    post_4 = unnorm_4 / evidence

    expected_ds = post_1 * 1.0 + post_2 * 2.0 + post_3 * 3.0 + post_4 * 4.0

    return {
        "post_none": post_0,
        "post_slight": post_1,
        "post_moderate": post_2,
        "post_extensive": post_3,
        "post_collapse": post_4,
        "expected_damage_state": expected_ds,
    }


def assess_building_stock_damage(
    buildings: gpd.GeoDataFrame,
    pga_g: float | npt.NDArray[np.float64],
    dpm_values: npt.NDArray[np.float64] | None = None,
) -> gpd.GeoDataFrame:
    """Perform building damage assessment across a GeoDataFrame of building footprints.

    Computes damage states, casualty potentials, and fused InSAR damage probability.
    """
    gdf = buildings.copy()
    n = len(gdf)

    if isinstance(pga_g, (int, float)):
        pga_arr = np.full(n, float(pga_g), dtype=np.float64)
    else:
        pga_arr = np.asarray(pga_g, dtype=np.float64)

    # Default typology if column absent
    if "typology" not in gdf.columns:
        gdf["typology"] = BuildingTypology.RC_PRE_2000.value

    # Default occupancy
    if "occupancy" not in gdf.columns:
        gdf["occupancy"] = 10

    # Calculate probabilities per typology subset
    p_none = np.zeros(n, dtype=np.float64)
    p_slight = np.zeros(n, dtype=np.float64)
    p_moderate = np.zeros(n, dtype=np.float64)
    p_collapse = np.zeros(n, dtype=np.float64)
    p_extensive = np.zeros(n, dtype=np.float64)
    expected_ds = np.zeros(n, dtype=np.float64)

    if n > 0:
        for typo in BuildingTypology:
            mask = gdf["typology"] == typo.value
            if np.any(mask):
                sub_pga = pga_arr[mask]
                probs = evaluate_fragility_state_probabilities(sub_pga, typo)
                p_none[mask] = probs["p_none"]
                p_slight[mask] = probs["p_slight"]
                p_moderate[mask] = probs["p_moderate"]
                p_collapse[mask] = probs["p_collapse"]
                p_extensive[mask] = probs["p_extensive"]
                expected_ds[mask] = probs["expected_damage_state"]

    gdf["pga_g"] = np.round(pga_arr, 4)
    gdf["p_collapse"] = np.round(p_collapse, 4)
    gdf["p_extensive"] = np.round(p_extensive, 4)
    gdf["expected_ds"] = np.round(expected_ds, 2)

    # Rigorous Bayesian fusion with InSAR DPM if provided
    if dpm_values is not None and len(dpm_values) == n and n > 0:
        gdf["dpm_coherence_loss"] = np.round(dpm_values, 3)
        bayes_res = bayesian_insar_fragility_fusion(
            p_none=p_none,
            p_slight=p_slight,
            p_moderate=p_moderate,
            p_extensive=p_extensive,
            p_collapse=p_collapse,
            dpm_values=dpm_values,
        )
        gdf["bayesian_posterior_collapse"] = np.round(bayes_res["post_collapse"], 4)
        gdf["fused_damage_prob"] = gdf["bayesian_posterior_collapse"]
        gdf["expected_ds"] = np.round(bayes_res["expected_damage_state"], 2)
        # Update effective collapse probability for downstream classification
        effective_p_collapse = bayes_res["post_collapse"]
        effective_p_extensive = bayes_res["post_extensive"]
    else:
        gdf["fused_damage_prob"] = gdf["p_collapse"]
        effective_p_collapse = p_collapse
        effective_p_extensive = p_extensive

    # Coburn & Spence (1992) casualty model:
    # Fatalities = Occupants * P(Collapse) * Indoor_trapped_rate (0.5) * Lethality_rate (0.2)
    lethality_rate = 0.10
    occupants = (
        gdf["occupancy"].to_numpy(dtype=np.float64) if n > 0 else np.zeros(0, dtype=np.float64)
    )
    gdf["estimated_fatalities"] = np.round(occupants * effective_p_collapse * lethality_rate, 1)

    # Discrete classification
    if n == 0:
        gdf["damage_grade"] = np.array([], dtype=object)
    else:
        gdf["damage_grade"] = np.where(
            effective_p_collapse >= 0.50,
            "D4_Collapse",
            np.where(
                effective_p_extensive >= 0.40,
                "D3_Extensive",
                np.where(
                    gdf["expected_ds"] >= 1.5,
                    "D2_Moderate",
                    np.where(
                        gdf["expected_ds"] >= 0.5,
                        "D1_Slight",
                        "D0_None",
                    ),
                ),
            ),
        )

    return gdf


def generate_sample_antakya_buildings(
    center_lon: float = 36.160,
    center_lat: float = 36.202,
    count: int = 50,
    radius_deg: float = 0.02,
    seed: int = 42,
) -> gpd.GeoDataFrame:
    """Generate a sample synthetic building stock GeoDataFrame for Antakya center."""
    if count <= 0:
        return gpd.GeoDataFrame(
            {
                "building_id": [],
                "typology": [],
                "occupancy": [],
                "geometry": [],
            },
            crs="EPSG:4326",
        )
    rng = np.random.default_rng(seed)
    polygons = []
    typologies = []
    occupancies = []
    heights = []
    floors_list = []
    names = []

    # Antakya urban street alignment angle (~33 degrees, matching Asi River NNW-SSE axis)
    azimuth = math.radians(33.0)
    cos_a, sin_a = math.cos(azimuth), math.sin(azimuth)

    sample_names = [
        "Rönesans Rezidans A Blok",
        "Rönesans Rezidans B Blok",
        "İlke Apartmanı (Yumuşak Kat)",
        "Kule Apartmanı",
        "Cumhuriyet Sitesi 1. Blok",
        "Cumhuriyet Sitesi 2. Blok",
        "Antakya Şehir Kulübü",
        "Habib-i Neccar Tarihi Çarşısı",
        "Asi Nehri Yalı Konutları",
        "Cebrail Mahallesi Çiçek Apt",
        "Sümerler Kooperatifi A Blok",
        "Armutlu Çarşı Rezidans",
        "Hatay Valiliği Ek Hizmet Binası",
        "Kurtuluş Konakları",
        "Gündüz Caddesi İş Merkezi",
        "Atatürk Parkı Külliyesi",
        "Köprübaşı Esnaf Blokları",
        "Akevler Apartmanı",
        "Defne Yaşam Sitesi",
        "Asi Manzara Evleri",
    ]

    for i in range(count):
        bx = center_lon + rng.uniform(-radius_deg, radius_deg)
        by = center_lat + rng.uniform(-radius_deg, radius_deg)

        # Scale in degrees (1 degree lat ~ 111,000m, 1m ~ 9e-6 deg)
        m_to_deg = 9.0e-6
        length_m = rng.uniform(18.0, 38.0) * m_to_deg
        width_m = rng.uniform(12.0, 24.0) * m_to_deg

        # 35% L-shaped buildings, 65% street-aligned rotated rectangles
        is_l_shaped = rng.random() < 0.35
        if is_l_shaped:
            cut_x = length_m * 0.5
            cut_y = width_m * 0.5
            local_pts = [
                (0.0, 0.0),
                (length_m, 0.0),
                (length_m, cut_y),
                (cut_x, cut_y),
                (cut_x, width_m),
                (0.0, width_m),
                (0.0, 0.0),
            ]
        else:
            local_pts = [
                (-length_m / 2, -width_m / 2),
                (length_m / 2, -width_m / 2),
                (length_m / 2, width_m / 2),
                (-length_m / 2, width_m / 2),
                (-length_m / 2, -width_m / 2),
            ]

        # Rotate by street azimuth and shift to centroid
        rot_pts = [
            (
                bx + (lx * cos_a - ly * sin_a),
                by + (lx * sin_a + ly * cos_a),
            )
            for lx, ly in local_pts
        ]

        polygons.append(Polygon(rot_pts))

        # Typology distribution in Antakya historic district
        t_choice = rng.choice(
            [
                BuildingTypology.RC_PRE_2000.value,
                BuildingTypology.RC_POST_2000.value,
                BuildingTypology.UNREINFORCED_MASONRY.value,
            ],
            p=[0.60, 0.25, 0.15],
        )
        typologies.append(t_choice)

        floors = int(rng.integers(3, 11))
        floors_list.append(floors)
        heights.append(round(floors * 3.15, 1))
        occupancies.append(int(floors * rng.integers(3, 6)))
        names.append(sample_names[i % len(sample_names)])

    return gpd.GeoDataFrame(
        {
            "building_id": [f"BLD_{i + 1:04d}" for i in range(count)],
            "building_name": names,
            "typology": typologies,
            "floors": floors_list,
            "height": heights,
            "occupancy": occupancies,
            "geometry": polygons,
        },
        crs="EPSG:4326",
    )


def assess_multi_hazard_damage(
    buildings: gpd.GeoDataFrame,
    pga_g: float | npt.NDArray[np.float64],
    lpi_values: float | npt.NDArray[np.float64] | None = None,
    dpm_values: npt.NDArray[np.float64] | None = None,
) -> gpd.GeoDataFrame:
    """Assess compound building vulnerability under combined ground shaking and soil liquefaction.

    Incorporates Bird et al. (2006) and HAZUS-MH geotechnical liquefaction damage methodology.
    Liquefaction-induced bearing capacity loss, differential settlement, and lateral spread
    interact with inertial structural vibration to exacerbate collapse potential.

    Args:
        buildings: GeoDataFrame of building footprints.
        pga_g: Ground shaking Peak Ground Acceleration in g.
        lpi_values: Iwasaki Liquefaction Potential Index (LPI) array or scalar.
        dpm_values: Optional Sentinel-1 InSAR Damage Proxy Map coherence loss.

    Returns:
        GeoDataFrame enriched with shaking, geotechnical, compound collapse, and primary mode.
    """
    gdf = assess_building_stock_damage(buildings, pga_g=pga_g, dpm_values=dpm_values)
    n = len(gdf)
    if n == 0:
        gdf["lpi"] = np.array([], dtype=np.float64)
        gdf["p_geotechnical_failure"] = np.array([], dtype=np.float64)
        gdf["primary_failure_mode"] = np.array([], dtype=object)
        return gdf

    if lpi_values is None:
        lpi_arr = np.zeros(n, dtype=np.float64)
    elif isinstance(lpi_values, (int, float)):
        lpi_arr = np.full(n, float(lpi_values), dtype=np.float64)
    else:
        lpi_arr = np.asarray(lpi_values, dtype=np.float64)

    # Logistic geotechnical vulnerability model based on Iwasaki LPI (midpoint at LPI=13.0)
    # LPI < 5  -> p_geo ~ 0.05
    # LPI = 13 -> p_geo ~ 0.50
    # LPI >= 18 -> p_geo ~ 0.88
    p_geo = 1.0 / (1.0 + np.exp(-(lpi_arr - 13.0) / 2.5))
    p_geo = np.clip(p_geo, 0.0, 0.98)

    # Shaking collapse probability
    p_shaking_collapse = gdf["p_collapse"].to_numpy(dtype=np.float64)

    # Compound failure: probability that building collapses from shaking OR foundation failure
    # P_compound = 1 - (1 - P_shaking) * (1 - 0.70 * P_geo)
    p_compound_collapse = 1.0 - (1.0 - p_shaking_collapse) * (1.0 - 0.70 * p_geo)
    p_compound_collapse = np.clip(p_compound_collapse, 0.0, 1.0)

    # Determine primary failure driver
    primary_modes = []
    for p_shk, p_g in zip(p_shaking_collapse, p_geo, strict=False):
        if max(p_shk, p_g) < 0.20:
            primary_modes.append("Minimal Hazard")
        elif p_g >= 0.50 and p_shk < 0.35:
            primary_modes.append("Geotechnical Liquefaction")
        elif p_shk >= 0.50 and p_g < 0.35:
            primary_modes.append("Structural Inertial")
        else:
            primary_modes.append("Compound Multi-Hazard")

    gdf["lpi"] = np.round(lpi_arr, 2)
    gdf["p_geotechnical_failure"] = np.round(p_geo, 4)
    gdf["p_collapse_multihazard"] = np.round(p_compound_collapse, 4)
    gdf["primary_failure_mode"] = primary_modes

    # Re-evaluate damage grades and fatalities using compound collapse probability
    lethality_rate = 0.10
    occupants = gdf["occupancy"].to_numpy(dtype=np.float64)
    gdf["estimated_fatalities"] = np.round(occupants * p_compound_collapse * lethality_rate, 1)

    gdf["damage_grade"] = np.where(
        gdf["p_collapse_multihazard"] >= 0.50,
        "D4_Collapse",
        np.where(
            gdf["p_extensive"] >= 0.40,
            "D3_Extensive",
            np.where(
                gdf["expected_ds"] >= 1.5,
                "D2_Moderate",
                np.where(
                    gdf["expected_ds"] >= 0.5,
                    "D1_Slight",
                    "D0_None",
                ),
            ),
        ),
    )

    return gdf


def load_real_osm_buildings(
    region: str = "antakya",
    max_count: int | None = None,
    data_dir: Path | None = None,
) -> gpd.GeoDataFrame:
    """Load real OpenStreetMap building footprints & Copernicus DEM Vs30 from GeoParquet.

    Uses spatial striding across the sorted city envelope when `max_count` is smaller than
    the full building stock so all districts remain represented.
    """
    key = region.lower().strip()
    if data_dir is None and key in _OSM_BUILDINGS_CACHE:
        base_gdf = _OSM_BUILDINGS_CACHE[key]
    else:
        target_dir = data_dir or REAL_DATA_DIR
        parquet_path = target_dir / f"{key}_buildings_osm.parquet"
        if not parquet_path.exists():
            center_lon, center_lat = (28.877, 40.980) if key == "istanbul" else (36.160, 36.202)
            fallback = generate_sample_antakya_buildings(
                center_lon=center_lon,
                center_lat=center_lat,
                count=max_count or 100,
            )
            fallback["footprint_area_m2"] = 180.0
            fallback["osm_id"] = np.arange(1, len(fallback) + 1)
            fallback["data_source"] = "Synthetic Fallback"
            return fallback

        raw_gdf = gpd.read_parquet(parquet_path)
        if "centroid_lat" in raw_gdf.columns and "centroid_lon" in raw_gdf.columns:
            raw_gdf = raw_gdf.sort_values(
                by=["centroid_lat", "centroid_lon"], kind="mergesort"
            ).reset_index(drop=True)
        if data_dir is None:
            _OSM_BUILDINGS_CACHE[key] = raw_gdf
        base_gdf = raw_gdf

    if max_count is not None and 0 < max_count < len(base_gdf):
        idx = np.linspace(0, len(base_gdf) - 1, max_count, dtype=int)
        return base_gdf.iloc[idx].copy().reset_index(drop=True)
    return base_gdf.copy()


def _sample_raster_dpm(
    lons: npt.NDArray[np.float64],
    lats: npt.NDArray[np.float64],
    pga_g: float,
    data_dir: Path,
) -> npt.NDArray[np.float64] | None:
    dpm_path = data_dir / "antakya_sentinel1_dpm_2023.tif"
    if not dpm_path.exists():
        return None
    with rasterio.open(dpm_path) as src:
        arr = src.read(1).astype(np.float64)
        b = src.bounds
        inv = ~src.transform
        nrows, ncols = arr.shape
        dpm_out = np.full(len(lons), 0.35, dtype=np.float64)
        inside = (lons >= b.left) & (lons <= b.right) & (lats >= b.bottom) & (lats <= b.top)
        if not np.any(inside):
            return None
        cols = np.clip(
            np.round(inv.a * lons[inside] + inv.b * lats[inside] + inv.c).astype(int),
            0,
            ncols - 1,
        )
        rows = np.clip(
            np.round(inv.d * lons[inside] + inv.e * lats[inside] + inv.f).astype(int),
            0,
            nrows - 1,
        )
        sampled = np.clip(arr[rows, cols] * min(1.0, pga_g / 0.95), 0.05, 0.96)
        dpm_out[inside] = sampled
        return dpm_out


def assess_real_urban_damage(
    region: str = "antakya",
    pga_g: float = 1.05,
    max_buildings: int = 600,
    include_insar: bool = True,
    data_dir: Path | None = None,
) -> gpd.GeoDataFrame:
    """Assess seismic + liquefaction + Sentinel-1A InSAR structural damage on real OSM stock."""
    target_dir = data_dir or REAL_DATA_DIR
    gdf = load_real_osm_buildings(region=region, max_count=max_buildings, data_dir=data_dir)
    n = len(gdf)
    if n == 0:
        return assess_multi_hazard_damage(gdf, pga_g=pga_g)

    if "centroid_lon" in gdf.columns and "centroid_lat" in gdf.columns:
        lons = gdf["centroid_lon"].to_numpy(dtype=np.float64)
        lats = gdf["centroid_lat"].to_numpy(dtype=np.float64)
    else:
        projected_centroids = gdf.geometry.to_crs("EPSG:3857").centroid.to_crs("EPSG:4326")
        lons = projected_centroids.x.to_numpy(dtype=np.float64)
        lats = projected_centroids.y.to_numpy(dtype=np.float64)

    if "vs30_ms" not in gdf.columns or "elevation_m" not in gdf.columns:
        elev_arr, vs30_arr = get_site_lookup().sample_points(lons, lats)
        gdf["elevation_m"] = np.round(elev_arr, 1)
        gdf["vs30_ms"] = np.round(vs30_arr, 1)
    else:
        elev_arr = gdf["elevation_m"].to_numpy(dtype=np.float64)
        vs30_arr = gdf["vs30_ms"].to_numpy(dtype=np.float64)

    if "soil_class" not in gdf.columns:
        gdf["soil_class"] = [vs30_to_tbdy_class(float(v)) for v in vs30_arr]

    # Site-modulated PGA using real building Copernicus DEM Vs30
    if pga_g <= 0.0:
        local_pga = np.zeros(n, dtype=np.float64)
        local_lpi = np.zeros(n, dtype=np.float64)
    else:
        local_pga = np.clip(pga_g * ((360.0 / np.maximum(140.0, vs30_arr)) ** 0.35), 0.01, 3.5)
        soft_basin = (vs30_arr < 320.0) & (elev_arr < 105.0)
        raw_lpi = (pga_g / 0.85) * np.clip((320.0 - vs30_arr) / 8.5, 0.0, 24.0)
        local_lpi = np.where(soft_basin & (pga_g >= 0.12), raw_lpi, 0.0)

    dpm_vals: npt.NDArray[np.float64] | None = None
    if region.lower().strip() == "antakya" and include_insar and pga_g >= 0.45:
        dpm_vals = _sample_raster_dpm(lons, lats, pga_g=pga_g, data_dir=target_dir)

    assessed = assess_multi_hazard_damage(
        gdf,
        pga_g=local_pga,
        lpi_values=local_lpi,
        dpm_values=dpm_vals,
    )
    assessed["failure_mode"] = assessed["primary_failure_mode"]
    assessed["p_collapse"] = assessed["p_collapse_multihazard"]
    return assessed


def assess_building_stock_fast_rust(
    lons: Sequence[float] | npt.NDArray[np.float64],
    lats: Sequence[float] | npt.NDArray[np.float64],
    areas_m2: Sequence[float] | npt.NDArray[np.float64],
    floors: Sequence[int] | npt.NDArray[np.uint8],
    heights_m: Sequence[float] | npt.NDArray[np.float64],
    typologies: Sequence[str],
    soft_stories: Sequence[bool] | npt.NDArray[np.bool_],
    vs30s: Sequence[float] | npt.NDArray[np.float64],
    *,
    mag: float = 7.5,
    fault_trace: list[tuple[float, float]] | None = None,
    dip_deg: float = 82.0,
    rake_deg: float = 0.0,
    ztor_km: float = 1.0,
    hypo_depth_km: float = 12.0,
    width_km: float = 18.0,
    fast_mode: bool = True,
    fast_model: str = "ASB14",
    occupancy: str = "NIGHT",
    use_csm: bool = False,
    try_per_usd: float = 34.5,
    logic_tree_weights: list[float] | None = None,
) -> tuple[npt.NDArray[np.uint8], npt.NDArray[np.float32], dict[str, Any]]:
    """Run Rust Rayon parallel multi-hazard assessment over in-memory building arrays."""
    import zemin_core  # type: ignore[import-untyped]

    grades, collapse_probs, summary_json = zemin_core.assess_building_stock_batch(
        np.asarray(lons, dtype=np.float64).tolist(),
        np.asarray(lats, dtype=np.float64).tolist(),
        np.asarray(areas_m2, dtype=np.float64).tolist(),
        np.clip(np.asarray(floors, dtype=np.int64), 1, 255).astype(np.uint8).tolist(),
        np.asarray(heights_m, dtype=np.float64).tolist(),
        [str(t) for t in typologies],
        [bool(s) for s in soft_stories],
        np.asarray(vs30s, dtype=np.float64).tolist(),
        float(mag),
        fault_trace,
        float(dip_deg),
        float(rake_deg),
        float(ztor_km),
        float(hypo_depth_km),
        float(width_km),
        bool(fast_mode),
        str(fast_model),
        str(occupancy),
        bool(use_csm),
        float(try_per_usd),
        logic_tree_weights,
    )
    grades_arr = np.asarray(grades, dtype=np.uint8)
    collapse_arr = np.asarray(collapse_probs, dtype=np.float32)
    summary: dict[str, Any] = json.loads(summary_json)
    return grades_arr, collapse_arr, summary


def assess_building_stock_parquet_rust(
    input_parquet: str | Path,
    output_parquet: str | Path | None = None,
    *,
    mag: float = 7.5,
    fault_trace: list[tuple[float, float]] | None = None,
    dip_deg: float = 82.0,
    rake_deg: float = 0.0,
    ztor_km: float = 1.0,
    hypo_depth_km: float = 12.0,
    width_km: float = 18.0,
    fast_mode: bool = True,
    fast_model: str = "ASB14",
    occupancy: str = "NIGHT",
    use_csm: bool = False,
    try_per_usd: float = 34.5,
    logic_tree_weights: list[float] | None = None,
    region_label: str = "custom",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run Rust Arrow-native Parquet columnar building assessment (zero GeoPandas overhead)."""
    import zemin_core

    out_str = str(Path(output_parquet)) if output_parquet is not None else None
    summary_json, aggs_json = zemin_core.assess_building_stock_parquet(
        str(Path(input_parquet)),
        out_str,
        float(mag),
        fault_trace,
        float(dip_deg),
        float(rake_deg),
        float(ztor_km),
        float(hypo_depth_km),
        float(width_km),
        bool(fast_mode),
        str(fast_model),
        str(occupancy),
        bool(use_csm),
        float(try_per_usd),
        logic_tree_weights,
        str(region_label),
    )
    summary: dict[str, Any] = json.loads(summary_json)
    h3_aggs: list[dict[str, Any]] = json.loads(aggs_json)
    return summary, h3_aggs
