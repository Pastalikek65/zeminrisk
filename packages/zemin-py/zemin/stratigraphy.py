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

from pydantic import BaseModel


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


def interpolate_subsurface_profile(lat: float, lon: float) -> SyntheticBoreholeProfile:
    """Interpolate continuous 3D geotechnical stratigraphy at any coordinate."""
    # Check coverage area: must be within 25 km of surveyed Antakya basin borehole network
    min_dist_m = min(
        _haversine_m(lon, lat, node["lon"], node["lat"]) for node in BOREHOLE_STRAT_NODES
    )
    if min_dist_m > 25000.0:
        raise ValueError(
            f"Koordinat ({lat:.3f}, {lon:.3f}) Antakya graben havzası mikrobölgeleme "
            f"kapsama alanı dışındadır (mesafe: {min_dist_m / 1000:.1f} km > 25 km)."
        )

    weights: list[float] = []
    for node in BOREHOLE_STRAT_NODES:
        dist = max(30.0, _haversine_m(lon, lat, node["lon"], node["lat"]))
        weights.append(1.0 / (dist ** 2.0))

    total_w = sum(weights)
    norm_w = [w / total_w for w in weights]

    nodes = BOREHOLE_STRAT_NODES
    bedrock_depth = sum(w * n["bedrock_depth"] for w, n in zip(norm_w, nodes, strict=False))
    gwt = sum(w * n["gwt"] for w, n in zip(norm_w, nodes, strict=False))
    vs_alluvium = sum(w * n["vs_alluvium"] for w, n in zip(norm_w, nodes, strict=False))
    elev = sum(w * n["elev"] for w, n in zip(norm_w, nodes, strict=False))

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


def get_fence_diagram_transect() -> FenceDiagramResult:
    """Generate 3D longitudinal fence diagram across the Antakya graben."""
    profile_points: list[FenceProfilePoint] = []
    total_dist = 0.0

    prev_coords: list[float] | None = None
    for node in BOREHOLE_STRAT_NODES:
        coords = [node["lon"], node["lat"]]
        if prev_coords is not None:
            total_dist += _haversine_m(prev_coords[0], prev_coords[1], coords[0], coords[1])
        prev_coords = coords

        profile = interpolate_subsurface_profile(node["lat"], node["lon"])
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
