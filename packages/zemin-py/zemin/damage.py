"""Building Vulnerability, Fragility Curves, and Damage Assessment Engine.

Implements EMS-98 / GEM fragility curves, casualty estimation,
and multi-modal ground motion + InSAR fusion for building stock.
"""

import math
from dataclasses import dataclass
from enum import StrEnum

import geopandas as gpd
import numpy as np
import numpy.typing as npt
from shapely.geometry import Polygon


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
