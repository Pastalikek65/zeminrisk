"""Debris Removal Logistics & Heavy Machinery Dispatch Optimization Engine.

Calculates hauling operations, authorized disposal site capacities, turnaround cycle times,
and heavy fleet allocation (excavators, loaders, 15m³ dump trucks) for Antakya municipal sectors.
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel

from zemin.executive_report import generate_executive_disaster_report


class DebrisDisposalSite(BaseModel):
    site_id: str
    name: str
    location: list[float]  # [lon, lat]
    max_capacity_m3: float
    current_occupancy_m3: float
    distance_to_center_km: float
    environmental_containment_status: str  # "APPROVED_ASBESTOS_LINED", "PERMITTED", "TEMPORARY"


class SectorConfig(BaseModel):
    sector_id: str
    name: str
    weight_ratio: float
    closest_site_id: str
    avg_haul_distance_km: float


# Authorized Debris Disposal Facilities in Hatay / Antakya
AUTHORIZED_DISPOSAL_SITES: list[DebrisDisposalSite] = [
    DebrisDisposalSite(
        site_id="SITE-01",
        name="Narlıca Taş Ocağı Rehabilitasyon ve Döküm Sahası",
        location=[36.245, 36.230],
        max_capacity_m3=4_500_000.0,
        current_occupancy_m3=1_250_000.0,
        distance_to_center_km=9.8,
        environmental_containment_status="APPROVED_ASBESTOS_LINED",
    ),
    DebrisDisposalSite(
        site_id="SITE-02",
        name="Serinyol Karayolu Kuzey Rezerv Depolama Sahası",
        location=[36.220, 36.350],
        max_capacity_m3=3_000_000.0,
        current_occupancy_m3=680_000.0,
        distance_to_center_km=18.5,
        environmental_containment_status="PERMITTED",
    ),
    DebrisDisposalSite(
        site_id="SITE-03",
        name="Güzelburç Sanayi Geçici Geri Kazanım ve Ayrıştırma İstasyonu",
        location=[36.195, 36.225],
        max_capacity_m3=1_500_000.0,
        current_occupancy_m3=410_000.0,
        distance_to_center_km=5.2,
        environmental_containment_status="TEMPORARY",
    ),
]


def optimize_debris_logistics(pga_g: float = 1.05) -> dict[str, Any]:
    """Optimize debris removal logistics, fleet sizing, and disposal site allocation."""
    report = generate_executive_disaster_report(pga_g=pga_g)
    total_rubble_m3 = report.debris_volume_m3
    total_rubble_tons = report.debris_weight_tons

    # Truck capacity: standard heavy three-axle dump truck ~ 15 m3
    truck_capacity_m3 = 15.0

    # Sector breakdown of debris
    sectors: list[SectorConfig] = [
        SectorConfig(
            sector_id="SEC-A",
            name="Cebrail - Emek Mahalleleri",
            weight_ratio=0.42,
            closest_site_id="SITE-01",
            avg_haul_distance_km=9.2,
        ),
        SectorConfig(
            sector_id="SEC-B",
            name="Atatürk Caddesi & Asi Sahil Koridoru",
            weight_ratio=0.28,
            closest_site_id="SITE-03",
            avg_haul_distance_km=5.4,
        ),
        SectorConfig(
            sector_id="SEC-C",
            name="Odabaşı - Güzelburç Aksı",
            weight_ratio=0.18,
            closest_site_id="SITE-03",
            avg_haul_distance_km=4.8,
        ),
        SectorConfig(
            sector_id="SEC-D",
            name="Kurtuluş Tarihi Merkez & Habib-i Neccar",
            weight_ratio=0.12,
            closest_site_id="SITE-01",
            avg_haul_distance_km=10.5,
        ),
    ]

    sector_results: list[dict[str, Any]] = []

    for sec in sectors:
        sec_m3 = total_rubble_m3 * sec.weight_ratio
        dist_km = sec.avg_haul_distance_km

        # Hauling cycle time in minutes:
        # Load time: 12 min, Dump time: 8 min, Travel speed ~25 km/h in damaged city
        t_travel_min = (2.0 * dist_km / 25.0) * 60.0
        t_cycle_min = round(12.0 + 8.0 + t_travel_min, 1)

        # Trips per 10-hour work shift per truck
        trips_per_day = max(1, int(600.0 / t_cycle_min))
        m3_per_truck_day = trips_per_day * truck_capacity_m3

        # Trucks needed to clear sector in 30 days
        target_days = 30
        trucks_needed_30d = math.ceil(sec_m3 / (m3_per_truck_day * target_days))

        # Heavy equipment balance: 1 excavator (30 ton) can feed 4-5 dump trucks
        excavators_needed = math.ceil(trucks_needed_30d / 4.5)
        loaders_needed = math.ceil(excavators_needed * 0.7)

        # Dust suppression water tanker demand (liters/day)
        dust_water_liters_day = int(sec_m3 * 1.5)

        sector_results.append({
            "sector_id": sec.sector_id,
            "name": sec.name,
            "debris_volume_m3": round(sec_m3, 0),
            "debris_weight_tons": round(sec_m3 * 1.8, 0),
            "assigned_disposal_site": sec.closest_site_id,
            "avg_haul_distance_km": dist_km,
            "roundtrip_cycle_min": t_cycle_min,
            "trips_per_truck_day": trips_per_day,
            "required_dump_trucks_30d": trucks_needed_30d,
            "required_heavy_excavators": excavators_needed,
            "required_wheel_loaders": loaders_needed,
            "daily_dust_suppression_water_m3": round(dust_water_liters_day / 1000.0, 1),
        })

    # Total fleet requirements across all sectors
    total_trucks = sum(s["required_dump_trucks_30d"] for s in sector_results)
    total_excavators = sum(s["required_heavy_excavators"] for s in sector_results)
    total_loaders = sum(s["required_wheel_loaders"] for s in sector_results)

    # Disposal sites status after incoming debris
    site_capacities: list[dict[str, Any]] = []
    for site in AUTHORIZED_DISPOSAL_SITES:
        allocated_m3 = sum(
            s["debris_volume_m3"]
            for s in sector_results
            if s["assigned_disposal_site"] == site.site_id
        )
        post_volume = site.current_occupancy_m3 + allocated_m3
        occupancy_pct = min(100.0, round((post_volume / site.max_capacity_m3) * 100.0, 1))

        site_capacities.append({
            "site_id": site.site_id,
            "name": site.name,
            "max_capacity_m3": site.max_capacity_m3,
            "allocated_rubble_m3": allocated_m3,
            "projected_occupancy_pct": occupancy_pct,
            "has_capacity_overflow": post_volume > site.max_capacity_m3,
            "environmental_containment": site.environmental_containment_status,
        })

    return {
        "scenario_pga_g": pga_g,
        "total_debris_m3": total_rubble_m3,
        "total_debris_tons": total_rubble_tons,
        "fleet_totals_30d": {
            "dump_trucks_15m3": total_trucks,
            "heavy_excavators_30t": total_excavators,
            "wheel_loaders": total_loaders,
            "estimated_daily_diesel_liters": int(
                total_trucks * 120 + total_excavators * 280 + total_loaders * 180
            ),
        },
        "sector_dispatch_plans": sector_results,
        "disposal_facilities": site_capacities,
    }
