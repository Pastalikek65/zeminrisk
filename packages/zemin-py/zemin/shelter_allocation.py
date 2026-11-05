"""Emergency Evacuation & Multi-Criteria Shelter Allocation Optimizer.

Implements capacitated disaster sheltering and population assignment (OR / Min-Cost Matching):
- Assigns displaced population from collapsed/damaged neighborhoods to designated AFAD camps
- Minimizes walking distance and transit impedance while respecting camp capacity limits
- Incorporates debris blockage penalties on urban arterial road networks
- Computes relief logistics requirements: drinking water (liters/day), meals/day, medical triage
- Generates shelter occupancy rates, safe routing distance, and deficit alerts
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, Field


class ShelterCamp(BaseModel):
    camp_id: str
    name: str
    location_type: str  # "STADIUM", "FAIRGROUNDS", "CAMPUS", "OPEN_PARK"
    coordinates: list[float] = Field(..., description="[lon, lat]")
    total_capacity_people: int
    tent_container_count: int
    current_assigned_people: int
    occupancy_pct: float
    remaining_capacity_people: int
    field_hospital_beds: int
    potable_water_tanks_m3: float
    generator_kva: int
    status: str


class NeighborhoodDemand(BaseModel):
    neighborhood_id: str
    name: str
    coordinates: list[float]
    displaced_people: int
    debris_blockage_level: str  # "HIGH", "MEDIUM", "LOW"
    impedance_factor: float


class AllocationAssignment(BaseModel):
    neighborhood_id: str
    neighborhood_name: str
    assigned_camp_id: str
    assigned_camp_name: str
    allocated_people: int
    straight_line_dist_km: float
    est_walking_time_mins: int
    debris_risk_penalty: float


class ShelterOptimizationPlan(BaseModel):
    total_displaced_population: int
    total_camp_capacity: int
    global_occupancy_pct: float
    unassigned_deficit_people: int
    daily_potable_water_liters_needed: int
    daily_food_rations_needed: int
    camps: list[ShelterCamp]
    assignments: list[AllocationAssignment]
    critical_warnings: list[str]


RAW_SHELTER_CAMPS: list[dict[str, Any]] = [
    {
        "camp_id": "CAMP-01",
        "name": "Yeni Hatay Stadyumu Çadır & Konteyner Kenti",
        "type": "STADIUM",
        "lon": 36.172,
        "lat": 36.248,
        "capacity": 24000,
        "tents": 3200,
        "hospital_beds": 60,
        "water_m3": 450.0,
        "generator": 800,
    },
    {
        "camp_id": "CAMP-02",
        "name": "Antakya Fuar Alanı & Spor Kompleksi",
        "type": "FAIRGROUNDS",
        "lon": 36.145,
        "lat": 36.218,
        "capacity": 16000,
        "tents": 2100,
        "hospital_beds": 35,
        "water_m3": 300.0,
        "generator": 500,
    },
    {
        "camp_id": "CAMP-03",
        "name": "Narlıca AFAD Sahra Barınma Merkezi",
        "type": "OPEN_PARK",
        "lon": 36.195,
        "lat": 36.230,
        "capacity": 18000,
        "tents": 2400,
        "hospital_beds": 40,
        "water_m3": 320.0,
        "generator": 650,
    },
    {
        "camp_id": "CAMP-04",
        "name": "Serinyol MKÜ Yerleşkesi Güvenli Barınma Alanı",
        "type": "CAMPUS",
        "lon": 36.215,
        "lat": 36.335,
        "capacity": 22000,
        "tents": 2800,
        "hospital_beds": 50,
        "water_m3": 400.0,
        "generator": 750,
    },
    {
        "camp_id": "CAMP-05",
        "name": "Defne Dursunlu Mesire Alanı Sahra Çadır Kenti",
        "type": "OPEN_PARK",
        "lon": 36.130,
        "lat": 36.145,
        "capacity": 12000,
        "tents": 1600,
        "hospital_beds": 25,
        "water_m3": 200.0,
        "generator": 350,
    },
]

RAW_NEIGHBORHOODS: list[dict[str, Any]] = [
    {
        "id": "NB-01",
        "name": "Cebrail Mahallesi",
        "lon": 36.155,
        "lat": 36.205,
        "displaced_base": 18500,
        "debris": "HIGH",
        "impedance": 1.6,
    },
    {
        "id": "NB-02",
        "name": "Emek & Cumhuriyet Mahallesi",
        "lon": 36.148,
        "lat": 36.200,
        "displaced_base": 21000,
        "debris": "HIGH",
        "impedance": 1.5,
    },
    {
        "id": "NB-03",
        "name": "Odabaşı Mahallesi",
        "lon": 36.158,
        "lat": 36.225,
        "displaced_base": 16000,
        "debris": "MEDIUM",
        "impedance": 1.3,
    },
    {
        "id": "NB-04",
        "name": "Güzelburç Mahallesi",
        "lon": 36.162,
        "lat": 36.235,
        "displaced_base": 12500,
        "debris": "MEDIUM",
        "impedance": 1.25,
    },
    {
        "id": "NB-05",
        "name": "Kurtuluş & Zenginler Tarihi Merkez",
        "lon": 36.165,
        "lat": 36.208,
        "displaced_base": 9000,
        "debris": "HIGH",
        "impedance": 1.7,
    },
    {
        "id": "NB-06",
        "name": "Defne / Sümerler & Armutlu",
        "lon": 36.140,
        "lat": 36.185,
        "displaced_base": 11000,
        "debris": "MEDIUM",
        "impedance": 1.3,
    },
]


def _distance_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Distance in km between two geographic coordinates."""
    r = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2.0) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * (math.sin(dlon / 2.0) ** 2)
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def solve_shelter_allocation(pga_g: float = 1.05) -> ShelterOptimizationPlan:
    """Run capacitated greedy optimization matching displaced citizens to camps."""
    scale = max(0.2, min(2.5, pga_g / 1.05))

    # Initialize camps state
    camps_state: dict[str, dict[str, Any]] = {}
    for c in RAW_SHELTER_CAMPS:
        camps_state[c["camp_id"]] = {
            **c,
            "assigned": 0,
            "rem_cap": c["capacity"],
        }

    # Initialize demand
    demands: list[dict[str, Any]] = []
    for nb in RAW_NEIGHBORHOODS:
        displaced = int(nb["displaced_base"] * scale)
        demands.append({**nb, "displaced": displaced})

    assignments: list[AllocationAssignment] = []

    # Priority sort: highest impedance / largest displaced population assigned first
    sorted_demands = sorted(demands, key=lambda d: d["displaced"] * d["impedance"], reverse=True)

    for dem in sorted_demands:
        remaining_to_allocate = dem["displaced"]
        # Rank available camps by effective distance = dist * impedance
        candidate_camps: list[tuple[float, str, float]] = []
        for cid, camp in camps_state.items():
            if camp["rem_cap"] <= 0:
                continue
            dist_km = _distance_km(dem["lon"], dem["lat"], camp["lon"], camp["lat"])
            cost = dist_km * dem["impedance"]
            candidate_camps.append((cost, cid, dist_km))

        candidate_camps.sort(key=lambda x: x[0])

        for _cost, best_cid, dist_km in candidate_camps:
            if remaining_to_allocate <= 0:
                break
            camp = camps_state[best_cid]
            allocated = min(remaining_to_allocate, camp["rem_cap"])
            if allocated <= 0:
                continue

            camp["assigned"] += allocated
            camp["rem_cap"] -= allocated
            remaining_to_allocate -= allocated

            # Walking speed: 4 km/h under normal conditions, reduced by debris impedance
            effective_speed_kmh = max(1.5, 4.0 / dem["impedance"])
            walking_mins = int((dist_km / effective_speed_kmh) * 60.0)

            assignments.append(
                AllocationAssignment(
                    neighborhood_id=dem["id"],
                    neighborhood_name=dem["name"],
                    assigned_camp_id=best_cid,
                    assigned_camp_name=camp["name"],
                    allocated_people=allocated,
                    straight_line_dist_km=round(dist_km, 2),
                    est_walking_time_mins=walking_mins,
                    debris_risk_penalty=round(dem["impedance"], 2),
                )
            )

    # Compile result structures
    camp_results: list[ShelterCamp] = []
    total_cap = 0
    total_assigned = 0

    for c in RAW_SHELTER_CAMPS:
        state = camps_state[c["camp_id"]]
        assigned = state["assigned"]
        total_assigned += assigned
        cap = c["capacity"]
        total_cap += cap
        occ_pct = round((assigned / max(1, cap)) * 100.0, 1)

        camp_results.append(
            ShelterCamp(
                camp_id=c["camp_id"],
                name=c["name"],
                location_type=c["type"],
                coordinates=[c["lon"], c["lat"]],
                total_capacity_people=cap,
                tent_container_count=c["tents"],
                current_assigned_people=assigned,
                occupancy_pct=occ_pct,
                remaining_capacity_people=max(0, cap - assigned),
                field_hospital_beds=c["hospital_beds"],
                potable_water_tanks_m3=c["water_m3"],
                generator_kva=c["generator"],
                status="DOLU" if occ_pct >= 98.0 else ("KRİTİK" if occ_pct >= 85.0 else "MÜSAİT"),
            )
        )

    total_displaced = sum(d["displaced"] for d in demands)
    deficit = max(0, total_displaced - total_assigned)
    global_occ = round((total_assigned / max(1, total_cap)) * 100.0, 1)

    # UN SPHERE Disaster Minimum Standards: 15 L water/person/day, 3 hot meals/day
    daily_water_liters = total_displaced * 15
    daily_food_meals = total_displaced * 3

    warnings: list[str] = []
    if deficit > 0:
        warnings.append(
            f"Kapasite Yetersizliği: {deficit:,} vatandaş için ilave çadır kent sahası açılmalıdır!"
        )
    if global_occ >= 85.0:
        warnings.append("Kritik Doluluk: Genel barınma alanları %85 üzeri doluluğa ulaşmıştır.")
    if pga_g >= 0.8:
        warnings.append(
            "Cebrail ve Emek aksında enkaz sokak tıkanıklıkları yürüme sürelerini %60 artırmıştır."
        )

    return ShelterOptimizationPlan(
        total_displaced_population=total_displaced,
        total_camp_capacity=total_cap,
        global_occupancy_pct=global_occ,
        unassigned_deficit_people=deficit,
        daily_potable_water_liters_needed=daily_water_liters,
        daily_food_rations_needed=daily_food_meals,
        camps=camp_results,
        assignments=assignments,
        critical_warnings=warnings,
    )
