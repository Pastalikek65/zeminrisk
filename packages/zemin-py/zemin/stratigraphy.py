"""3D Geotechnical Subsurface Stratigraphy & Bedrock Interpolation Engine.

Provides deep geotechnical basin modeling across Antakya and the Asi River graben:
- 3D layer horizon tracking (Fill, Soft Silty Clay, Liquefiable Sand, Stiff Clay, Bedrock)
- Spatial Inverse Distance Weighting (IDW) interpolation from deep borehole logs
- Engineering bedrock depth (Vs >= 760 m/s) contouring
- Quarter-wavelength site fundamental resonance period: T0 = 4 * H / Vs_avg
- Site-Structure Double Resonance Risk Factor (|Tbld - T0| / T0)
- 3D Fence profile transects for geotechnical visualization
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from pydantic import BaseModel

from zemin.site_characterization import get_site_lookup, vs30_to_tbdy_class


class StratigraphyLayer(BaseModel):
    layer_name: str
    geological_code: str
    depth_top_m: float
    depth_bottom_m: float
    thickness_m: float
    vs_ms: float
    spt_n60: int
    soil_class_tbdy: str
    color_hex: str
    description: str


class SyntheticBoreholeProfile(BaseModel):
    latitude: float
    longitude: float
    ground_elevation_m: float
    groundwater_table_m: float
    bedrock_depth_m: float
    alluvium_thickness_m: float
    average_vs_alluvium_ms: float
    site_resonance_period_t0_sec: float
    site_fundamental_frequency_f0_hz: float
    tbdy_soil_class: str
    double_resonance_critical_floors: list[int]
    layers: list[StratigraphyLayer]


class FenceProfilePoint(BaseModel):
    station_name: str
    coordinates: list[float]
    distance_along_transect_m: float
    groundwater_m: float
    bedrock_depth_m: float
    layers: list[StratigraphyLayer]


class FenceDiagramResult(BaseModel):
    transect_id: str
    name: str
    total_length_m: float
    stations: list[FenceProfilePoint]
    engineering_insights: list[str]


# Key Borehole nodes with surveyed bedrock & soil horizons
BOREHOLE_STRAT_NODES: list[dict[str, Any]] = [
    {
        "id": "BH-01",
        "name": "Cebrail Havza Derin Sondajı",
        "lon": 36.155,
        "lat": 36.205,
        "elev": 82.0,
        "gwt": 2.2,
        "bedrock_depth": 36.0,
        "vs_alluvium": 175.0,
        "soil_class": "ZE",
    },
    {
        "id": "BH-02",
        "name": "Emek - Cumhuriyet Alüvyon Sondajı",
        "lon": 36.148,
        "lat": 36.200,
        "elev": 80.0,
        "gwt": 2.8,
        "bedrock_depth": 32.0,
        "vs_alluvium": 190.0,
        "soil_class": "ZD",
    },
    {
        "id": "BH-03",
        "name": "Odabaşı Sıvılaşma Odak Sondajı",
        "lon": 36.158,
        "lat": 36.225,
        "elev": 77.0,
        "gwt": 1.5,
        "bedrock_depth": 42.0,
        "vs_alluvium": 160.0,
        "soil_class": "ZE",
    },
    {
        "id": "BH-04",
        "name": "Güzelburç Taşkın Ovası Sondajı",
        "lon": 36.162,
        "lat": 36.235,
        "elev": 75.0,
        "gwt": 1.2,
        "bedrock_depth": 48.0,
        "vs_alluvium": 155.0,
        "soil_class": "ZE",
    },
    {
        "id": "BH-05",
        "name": "Habib-i Neccar Dağ Eteği Yamaç Sondajı",
        "lon": 36.168,
        "lat": 36.206,
        "elev": 135.0,
        "gwt": 8.5,
        "bedrock_depth": 9.0,
        "vs_alluvium": 480.0,
        "soil_class": "ZB",
    },
    {
        "id": "BH-06",
        "name": "Devlet Hastanesi Zemin Sondajı",
        "lon": 36.142,
        "lat": 36.215,
        "elev": 84.0,
        "gwt": 3.4,
        "bedrock_depth": 26.0,
        "vs_alluvium": 220.0,
        "soil_class": "ZC",
    },
]

ISTANBUL_STRAT_NODES: list[dict[str, Any]] = [
    {
        "id": "IST-BH-01",
        "name": "Avcılar Sahil Gürpınar Kil Formasyonu Sondajı",
        "lon": 28.718,
        "lat": 40.978,
        "elev": 18.0,
        "gwt": 2.4,
        "bedrock_depth": 52.0,
        "vs_alluvium": 185.0,
        "soil_class": "ZD",
    },
    {
        "id": "IST-BH-02",
        "name": "Küçükçekmece Gölü Doğusu Alüvyon Sondajı",
        "lon": 28.778,
        "lat": 40.992,
        "elev": 9.0,
        "gwt": 1.4,
        "bedrock_depth": 46.0,
        "vs_alluvium": 165.0,
        "soil_class": "ZE",
    },
    {
        "id": "IST-BH-03",
        "name": "Bakırköy Kireçtaşı - Marn Geçiş Sondajı",
        "lon": 28.875,
        "lat": 40.985,
        "elev": 26.0,
        "gwt": 4.2,
        "bedrock_depth": 24.0,
        "vs_alluvium": 275.0,
        "soil_class": "ZC",
    },
    {
        "id": "IST-BH-04",
        "name": "Zeytinburnu Kıyı Dolgu & Çukurçeşme Sondajı",
        "lon": 28.905,
        "lat": 40.991,
        "elev": 12.0,
        "gwt": 1.8,
        "bedrock_depth": 38.0,
        "vs_alluvium": 195.0,
        "soil_class": "ZD",
    },
    {
        "id": "IST-BH-05",
        "name": "Fatih - Haliç Eski Nehir Yatağı Sondajı",
        "lon": 28.952,
        "lat": 41.018,
        "elev": 14.0,
        "gwt": 1.6,
        "bedrock_depth": 44.0,
        "vs_alluvium": 170.0,
        "soil_class": "ZE",
    },
    {
        "id": "IST-BH-06",
        "name": "Kadıköy Kurbağalıdere & Trakya Formasyonu Sondajı",
        "lon": 29.035,
        "lat": 40.990,
        "elev": 22.0,
        "gwt": 3.0,
        "bedrock_depth": 21.0,
        "vs_alluvium": 310.0,
        "soil_class": "ZC",
    },
]


def _strat_nodes_for_location(
    lat: float | None = None,
    lon: float | None = None,
    region: str | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    reg = (region or "").strip().lower()
    if reg == "istanbul" or (
        reg == "" and lat is not None and lon is not None and lat >= 40.2 and 27.5 <= lon <= 30.2
    ):
        return ISTANBUL_STRAT_NODES, True
    return BOREHOLE_STRAT_NODES, False


def _haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Haversine distance in meters."""
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * (math.sin(dlam / 2.0) ** 2)
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def interpolate_subsurface_profile(
    lat: float,
    lon: float,
    region: str | None = None,
) -> SyntheticBoreholeProfile:
    """Interpolate continuous 3D geotechnical stratigraphy at any coordinate."""
    nodes, is_ist = _strat_nodes_for_location(lat=lat, lon=lon, region=region)
    area_name = "İstanbul / Marmara Havzası" if is_ist else "Antakya graben havzası"
    max_dist_m = 45_000.0 if is_ist else 25_000.0
    min_dist_m = min(_haversine_m(lon, lat, node["lon"], node["lat"]) for node in nodes)
    if min_dist_m > max_dist_m:
        raise ValueError(
            f"Koordinat ({lat:.3f}, {lon:.3f}) {area_name} mikrobölgeleme "
            f"kapsama alanı dışındadır (mesafe: {min_dist_m / 1000:.1f} km)."
        )

    weights: list[float] = []
    for node in nodes:
        dist = max(30.0, _haversine_m(lon, lat, node["lon"], node["lat"]))
        weights.append(1.0 / (dist ** 2.0))

    total_w = sum(weights)
    norm_w = [w / total_w for w in weights]

    bedrock_depth = sum(w * n["bedrock_depth"] for w, n in zip(norm_w, nodes, strict=False))
    gwt = sum(w * n["gwt"] for w, n in zip(norm_w, nodes, strict=False))
    bh_vs_alluvium = sum(w * n["vs_alluvium"] for w, n in zip(norm_w, nodes, strict=False))

    # Ground surface elevation & Vs30 conditioned on real Copernicus GLO-30 30m DEM
    real_elev_arr, real_vs30_arr = get_site_lookup().sample_points(
        np.array([lon], dtype=np.float64),
        np.array([lat], dtype=np.float64),
    )
    elev = float(real_elev_arr[0])
    real_vs30 = float(real_vs30_arr[0])
    vs_alluvium = 0.65 * bh_vs_alluvium + 0.35 * real_vs30

    bedrock_depth = round(bedrock_depth, 1)
    gwt = round(gwt, 1)
    vs_alluvium = round(vs_alluvium, 1)
    elev = round(elev, 1)

    # Fundamental quarter-wavelength resonance period: T0 = 4 * H / Vs
    t0 = round((4.0 * bedrock_depth) / max(50.0, vs_alluvium), 2)
    f0 = round(1.0 / max(0.05, t0), 2)

    # Determine TBDY soil class
    if vs_alluvium < 180.0 or bedrock_depth > 35.0:
        soil_class = "ZE"
    elif vs_alluvium < 360.0:
        soil_class = "ZD"
    elif vs_alluvium < 760.0:
        soil_class = "ZC"
    else:
        soil_class = "ZB"

    # Identify building floor counts prone to site-structure double resonance
    resonant_floors: list[int] = []
    for n_floor in range(1, 25):
        t_bld = 0.08 * math.pow(n_floor, 0.9)
        if abs(t_bld - t0) / t0 <= 0.22:
            resonant_floors.append(n_floor)

    layers: list[StratigraphyLayer] = []

    # Layer 1: Antropojenik Dolgu
    fill_thick = min(2.5, bedrock_depth * 0.08)
    layers.append(
        StratigraphyLayer(
            layer_name="Antropojenik Dolgu (Kentsel Kalıntı & Molozlu Toprak)",
            geological_code="Q-dolgu",
            depth_top_m=0.0,
            depth_bottom_m=round(fill_thick, 1),
            thickness_m=round(fill_thick, 1),
            vs_ms=130.0,
            spt_n60=6,
            soil_class_tbdy="ZF",
            color_hex="#78716c",
            description="Gevşek, kontrolsüz tarihi ve kentsel dolgu tabakası.",
        )
    )

    # Layer 2: Yumuşak Alüvyal Kil & Silt
    clay_thick = min(12.0, (bedrock_depth - fill_thick) * 0.40)
    top_clay = fill_thick
    bot_clay = top_clay + clay_thick
    layers.append(
        StratigraphyLayer(
            layer_name="Yumuşak Plastik Alüvyon Kili (Asi Nehri Taşkın Çökeli)",
            geological_code="Q-al-cl",
            depth_top_m=round(top_clay, 1),
            depth_bottom_m=round(bot_clay, 1),
            thickness_m=round(clay_thick, 1),
            vs_ms=round(vs_alluvium * 0.9, 1),
            spt_n60=9,
            soil_class_tbdy=soil_class,
            color_hex="#ca8a04",
            description="Yüksek plastisiteli, deprem dalgalarını büyüten yumuşak kil tabakası.",
        )
    )

    # Layer 3: Sıvılaşabilir İnce-Orta Kum Merceği
    sand_thick = min(10.0, (bedrock_depth - bot_clay) * 0.50)
    top_sand = bot_clay
    bot_sand = top_sand + sand_thick
    layers.append(
        StratigraphyLayer(
            layer_name="Sıvılaşabilir Suya Doygun İnce Kum & Siltli Kum",
            geological_code="Q-al-sm",
            depth_top_m=round(top_sand, 1),
            depth_bottom_m=round(bot_sand, 1),
            thickness_m=round(sand_thick, 1),
            vs_ms=round(vs_alluvium * 1.05, 1),
            spt_n60=11,
            soil_class_tbdy="ZE",
            color_hex="#eab308",
            description="Yüksek yeraltı suyu altında kritik sıvılaşma potansiyeline sahip kum.",
        )
    )

    # Layer 4: Sıkı Çakıllı Alüvyon Tabanı
    gravel_thick = max(1.0, bedrock_depth - bot_sand)
    top_gravel = bot_sand
    bot_gravel = bedrock_depth
    layers.append(
        StratigraphyLayer(
            layer_name="Sıkı Çakıllı Kum ve Konglomera Geçiş Tabanı",
            geological_code="Q-al-gr",
            depth_top_m=round(top_gravel, 1),
            depth_bottom_m=round(bot_gravel, 1),
            thickness_m=round(gravel_thick, 1),
            vs_ms=round(vs_alluvium * 1.55, 1),
            spt_n60=38,
            soil_class_tbdy="ZC",
            color_hex="#0284c7",
            description="Yüksek taşıma güçlü, çimentolaşmış bazal alüvyon çakılları.",
        )
    )

    # Layer 5: Mühendislik Anakayası
    layers.append(
        StratigraphyLayer(
            layer_name="Miyosen Kireçtaşı / Masif Mühendislik Anakayası (Vs >= 760 m/s)",
            geological_code="M-krc",
            depth_top_m=round(bedrock_depth, 1),
            depth_bottom_m=round(bedrock_depth + 20.0, 1),
            thickness_m=20.0,
            vs_ms=850.0,
            spt_n60=60,
            soil_class_tbdy="ZB",
            color_hex="#475569",
            description="Sismik dalga empedans kontrastının başladığı sismik anakaya horizonu.",
        )
    )

    return SyntheticBoreholeProfile(
        latitude=lat,
        longitude=lon,
        ground_elevation_m=elev,
        groundwater_table_m=gwt,
        bedrock_depth_m=bedrock_depth,
        alluvium_thickness_m=bedrock_depth,
        average_vs_alluvium_ms=vs_alluvium,
        site_resonance_period_t0_sec=t0,
        site_fundamental_frequency_f0_hz=f0,
        tbdy_soil_class=soil_class,
        double_resonance_critical_floors=resonant_floors,
        layers=layers,
    )


def get_fence_diagram_transect(region: str = "antakya") -> FenceDiagramResult:
    """Generate 3D longitudinal fence diagram across the target graben/coastal basin."""
    nodes, is_ist = _strat_nodes_for_location(region=region)
    profile_points: list[FenceProfilePoint] = []
    total_dist = 0.0

    prev_coords: list[float] | None = None
    for node in nodes:
        coords = [node["lon"], node["lat"]]
        if prev_coords is not None:
            total_dist += _haversine_m(prev_coords[0], prev_coords[1], coords[0], coords[1])
        prev_coords = coords

        profile = interpolate_subsurface_profile(node["lat"], node["lon"], region=region)
        profile_points.append(
            FenceProfilePoint(
                station_name=node["name"],
                coordinates=coords,
                distance_along_transect_m=round(total_dist, 1),
                groundwater_m=profile.groundwater_table_m,
                bedrock_depth_m=profile.bedrock_depth_m,
                layers=profile.layers,
            )
        )

    if is_ist:
        insights = [
            "Avcılar - Küçükçekmece kıyı kesitinde alüvyon kalınlığı 44–52 m bandına ulaşır.",
            "Bakırköy ve Kadıköy Trakya Formasyonu kaya eşiği 21–24 m civarında yer alır.",
            "Yeraltı su tablası Küçükçekmece ve Haliç kıyısında 1.4–1.8 m derinliktedir.",
            (
                "Yumuşak kıyı zeminlerinde T0 = 0.9–1.2 s rezonans periyodu "
                "7-14 katlı yapıları etkiler."
            ),
        ]
        return FenceDiagramResult(
            transect_id="TRANSECT-ISTANBUL-3D-FENCE",
            name="İstanbul Marmara Kıyı Kuşağı 3D Geoteknik Stratigrafi Kesiti",
            total_length_m=round(total_dist, 1),
            stations=profile_points,
            engineering_insights=insights,
        )

    insights = [
        "Asi vadisinde alüvyon kalınlığı kuzeyde (Odabaşı) 48m derinliğe ulaşır.",
        "Mühendislik anakayası Habibi Neccar dağ eteğinde 9m iken vadi tabanında 40m'yi aşar.",
        "Yeraltı su tablası vadi ekseninde 1.2-2.8m olup sıvılaşabilir kumlarla örtüşür.",
        "Vadi rezonans periyodu T0 = 0.8-1.2s olup 6-12 katlı yapılarla rezonansa girer.",
    ]

    return FenceDiagramResult(
        transect_id="TRANSECT-ANTAKYA-3D-FENCE",
        name="Antakya Graben Havzası 3D Geoteknik Stratigrafi Kesiti",
        total_length_m=round(total_dist, 1),
        stations=profile_points,
        engineering_insights=insights,
    )


def compute_topographic_transect(
    coords: list[list[float]] | None = None,
    num_points: int = 60,
    pga_g: float = 1.05,
    region: str = "antakya",
) -> dict[str, Any]:
    """Sample a continuous 30m Copernicus DEM + Wald-Allen Vs30 cross-section transect."""
    default_pts = (
        [[28.720, 40.985], [28.875, 40.985], [28.952, 41.008]]
        if region.strip().lower() == "istanbul"
        else [[36.178, 36.202], [36.159, 36.202], [36.135, 36.202]]
    )
    if not coords or len(coords) < 2:
        pts_poly = default_pts
    else:
        pts_poly = [[float(c[0]), float(c[1])] for c in coords if len(c) >= 2]
        if len(pts_poly) < 2:
            pts_poly = default_pts

    n_out = max(10, min(200, int(num_points)))
    cum_km: list[float] = [0.0]
    for i in range(1, len(pts_poly)):
        seg_m = _haversine_m(
            pts_poly[i - 1][0], pts_poly[i - 1][1], pts_poly[i][0], pts_poly[i][1]
        )
        cum_km.append(cum_km[-1] + seg_m / 1000.0)

    total_km = max(0.05, cum_km[-1])
    sample_dists = np.linspace(0.0, cum_km[-1], n_out, dtype=np.float64)
    cum_arr = np.asarray(cum_km, dtype=np.float64)
    poly_lons = np.asarray([p[0] for p in pts_poly], dtype=np.float64)
    poly_lats = np.asarray([p[1] for p in pts_poly], dtype=np.float64)

    lons = np.interp(sample_dists, cum_arr, poly_lons)
    lats = np.interp(sample_dists, cum_arr, poly_lats)

    elev_arr, vs30_arr = get_site_lookup().sample_points(lons, lats)

    transect_points: list[dict[str, Any]] = []
    for i in range(n_out):
        elev_m = float(elev_arr[i])
        vs30_ms = float(vs30_arr[i])
        soil_cls = vs30_to_tbdy_class(vs30_ms)

        # Groundwater depth: shallow (~1.5m) on flat valley (<95m), deeper on rock slopes
        if elev_m < 95.0:
            gwt_depth = 1.5
        elif elev_m < 140.0:
            gwt_depth = 1.5 + (elev_m - 95.0) * 0.22
        else:
            gwt_depth = 11.5 + (elev_m - 140.0) * 0.04
        water_table_elev = elev_m - gwt_depth

        # Alluvium thickness above Miocene/limestone bedrock
        if vs30_ms < 220.0 and elev_m < 105.0:
            alluv_thick = float(np.clip(58.0 - (vs30_ms - 140.0) * 0.22, 34.0, 62.0))
        elif vs30_ms < 360.0:
            alluv_thick = float(np.clip(32.0 - (vs30_ms - 220.0) * 0.14, 12.0, 34.0))
        elif vs30_ms < 600.0:
            alluv_thick = float(np.clip(12.0 - (vs30_ms - 360.0) * 0.025, 5.0, 12.0))
        else:
            alluv_thick = 4.0
        bedrock_elev = elev_m - alluv_thick

        lpi = (
            float(
                np.clip((pga_g / 0.85) * (320.0 - vs30_ms) / 8.0, 0.0, 28.0)
            )
            if elev_m < 105.0 and vs30_ms < 320.0 and pga_g >= 0.12
            else 0.0
        )

        transect_points.append(
            {
                "distance_km": round(float(sample_dists[i]), 3),
                "lon": round(float(lons[i]), 6),
                "lat": round(float(lats[i]), 6),
                "elevation_m": round(elev_m, 1),
                "water_table_elev_m": round(water_table_elev, 1),
                "bedrock_elev_m": round(bedrock_elev, 1),
                "alluvium_thickness_m": round(alluv_thick, 1),
                "vs30_ms": round(vs30_ms, 1),
                "soil_class": soil_cls,
                "lpi": round(lpi, 1),
            }
        )

    return {
        "status": "success",
        "data_source": "Copernicus GLO-30 (30m DEM) + Wald-Allen Vs30",
        "total_distance_km": round(total_km, 2),
        "min_elev_m": round(float(np.min(elev_arr)), 1),
        "max_elev_m": round(float(np.max(elev_arr)), 1),
        "points": transect_points,
    }
