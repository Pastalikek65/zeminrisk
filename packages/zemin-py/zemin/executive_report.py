"""Executive Municipal Disaster Assessment and Impact Report Engine.

Aggregates building stock damage distributions, computes debris generation
quantities (FEMA/JICA method), estimates displaced population and emergency
shelter demand, and ranks Search and Rescue (SAR) priority zones.
"""

import datetime
from typing import Any

from pydantic import BaseModel

from zemin.damage import assess_real_urban_damage
from zemin.infrastructure import CRITICAL_FACILITIES, evaluate_facility_status
from zemin.tamp_sitrep import generate_tamp_sitrep_bundle

__all__ = [
    "ExecutiveReportData",
    "SarPriorityZone",
    "generate_executive_disaster_report",
    "generate_tamp_sitrep_bundle",
]


class SarPriorityZone(BaseModel):
    zone_id: str
    name: str
    center: list[float]  # [lon, lat]
    urgency_level: str  # "ACİL - KRİTİK", "YÜKSEK", "ORTA"
    collapsed_buildings: int
    estimated_trapped: int
    heavy_machinery_required: int
    recommended_action: str


class ExecutiveReportData(BaseModel):
    report_title: str
    scenario_name: str
    generation_timestamp: str
    total_buildings_analyzed: int
    damage_distribution: dict[str, int]
    collapse_rate_percent: float
    total_population_affected: int
    estimated_fatalities: int
    estimated_severe_injuries: int
    estimated_displaced_persons: int
    required_tents_containers: int
    debris_volume_m3: float
    debris_weight_tons: float
    road_blockage_km: float
    critical_facilities_summary: dict[str, Any]
    sar_priority_zones: list[SarPriorityZone]
    direct_economic_loss_try: float
    direct_economic_loss_usd: float


def generate_executive_disaster_report(
    pga_g: float = 1.05,
    scenario_name: str = "6 Şubat 2023 Pazarcık Depremi (Mw 7.8)",
) -> ExecutiveReportData:
    """Generate comprehensive executive disaster report for municipal command centers."""
    assessed_gdf = assess_real_urban_damage("antakya", pga_g=pga_g, max_buildings=300)
    total_bld = len(assessed_gdf)

    damage_counts = {
        "D0_None": 0,
        "D1_Slight": 0,
        "D2_Moderate": 0,
        "D3_Extensive": 0,
        "D4_Collapse": 0,
    }

    total_pop = 0
    total_fatalities = 0
    total_area_m2 = 0.0

    for row in assessed_gdf.itertuples():
        dg = str(getattr(row, "damage_grade", "D2_Moderate"))
        damage_counts[dg] = damage_counts.get(dg, 0) + 1
        pop = int(getattr(row, "occupancy", 15))
        total_pop += pop
        total_fatalities += int(getattr(row, "estimated_fatalities", 0))

        floors = int(getattr(row, "floors", 4))
        footprint = float(getattr(row, "footprint_area_m2", 180.0))
        bld_area = floors * footprint
        total_area_m2 += bld_area

    collapsed = damage_counts.get("D4_Collapse", 0)
    extensive = damage_counts.get("D3_Extensive", 0)
    moderate = damage_counts.get("D2_Moderate", 0)

    # Debris estimation (FEMA standard: approx 0.85 ton/m2 for collapsed, 0.35 for extensive)
    collapsed_area = (collapsed / max(total_bld, 1)) * total_area_m2
    extensive_area = (extensive / max(total_bld, 1)) * total_area_m2
    debris_weight_tons = (collapsed_area * 0.85) + (extensive_area * 0.35)
    debris_volume_m3 = debris_weight_tons / 1.6

    # Displaced population
    displaced = int((collapsed * 28) + (extensive * 22) + (moderate * 10))
    required_containers = int(displaced / 4.2)

    # Injuries ~ 3.5x fatalities
    severe_injuries = int(total_fatalities * 3.5)

    # Road blockage estimate (km)
    road_blockage_km = round((collapsed * 0.08) + (extensive * 0.025), 2)

    # Direct economic replacement cost
    replacement_rate_try = 28_000.0
    usd_rate = 34.20
    loss_try = (collapsed_area * replacement_rate_try) + (
        extensive_area * replacement_rate_try * 0.5
    )
    loss_usd = loss_try / usd_rate

    # Infrastructure status
    fac_status = {"operational": 0, "warning": 0, "critical": 0}
    for fac in CRITICAL_FACILITIES:
        _, badge, _ = evaluate_facility_status(fac, pga_g)
        if badge == "status-online":
            fac_status["operational"] += 1
        elif badge == "status-warning":
            fac_status["warning"] += 1
        else:
            fac_status["critical"] += 1

    # Search and Rescue Priority Zones in Antakya
    sar_zones = [
        SarPriorityZone(
            zone_id="SAR-ZONE-01",
            name="Asi Nehri Batı Yakası (Cebrail & Odabaşı Aksı)",
            center=[36.1550, 36.2100],
            urgency_level="ACİL - SEVİYE 1 (KRİTİK)",
            collapsed_buildings=max(5, int(collapsed * 0.45)),
            estimated_trapped=int(total_fatalities * 1.8),
            heavy_machinery_required=32,
            recommended_action=(
                "Akustik dinleme, termal kamera ile canlı arama ve hidrolik kesici konuşlandırması."
            ),
        ),
        SarPriorityZone(
            zone_id="SAR-ZONE-02",
            name="Tarihi Antakya & Habib-i Neccar Yamaçları",
            center=[36.1640, 36.2000],
            urgency_level="ACİL - SEVİYE 1 (KRİTİK)",
            collapsed_buildings=max(3, int(collapsed * 0.30)),
            estimated_trapped=int(total_fatalities * 0.9),
            heavy_machinery_required=18,
            recommended_action=(
                "Dar sokaklar nedeniyle hafif arama kurtarma timleri ve mini ekskavatör sevki."
            ),
        ),
        SarPriorityZone(
            zone_id="SAR-ZONE-03",
            name="Sümerler & Armutlu Güneydoğu Bölgesi",
            center=[36.1510, 36.1920],
            urgency_level="YÜKSEK - SEVİYE 2",
            collapsed_buildings=max(2, int(collapsed * 0.25)),
            estimated_trapped=int(total_fatalities * 0.5),
            heavy_machinery_required=12,
            recommended_action=(
                "Gaz kaçağı kontrolü, ikincil yangın önleme ve çadır kente tahliye koridoru açma."
            ),
        ),
    ]

    return ExecutiveReportData(
        report_title="T.C. AFAD & HATAY BÜYÜKŞEHİR BELEDİYESİ AFET HASAR TESPİT RAPORU",
        scenario_name=scenario_name,
        generation_timestamp=datetime.datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
        total_buildings_analyzed=total_bld,
        damage_distribution=damage_counts,
        collapse_rate_percent=round((collapsed / max(total_bld, 1)) * 100, 1),
        total_population_affected=total_pop,
        estimated_fatalities=total_fatalities,
        estimated_severe_injuries=severe_injuries,
        estimated_displaced_persons=displaced,
        required_tents_containers=required_containers,
        debris_volume_m3=round(debris_volume_m3, 0),
        debris_weight_tons=round(debris_weight_tons, 0),
        road_blockage_km=road_blockage_km,
        critical_facilities_summary={
            "total": len(CRITICAL_FACILITIES),
            "breakdown": fac_status,
        },
        sar_priority_zones=sar_zones,
        direct_economic_loss_try=round(loss_try, 0),
        direct_economic_loss_usd=round(loss_usd, 0),
    )
