"""Multi-Hazard Secondary Cascade Engine: Fire Following Earthquake (FFE) & Dam Breach.

Models secondary cascading threats triggered by strong ground motion:
1. Fire Following Earthquake (FFE): HAZUS / Hamada model for ignition probability,
   urban fire spread, and firefighting water starvation from broken water mains.
2. Asi River & Yarseli Dam Inundation: Embankment crack severity, floodplain inundation,
   and low-lying urban flood exposure.
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel

from zemin.utilities import assess_all_utility_networks


class FireIgnitionZone(BaseModel):
    zone_id: str
    name: str
    center: list[float]  # [lon, lat]
    expected_ignitions: int
    fire_spread_radius_m: float
    at_risk_buildings_count: int
    water_supply_status: str  # "SUFFICIENT", "DEGRADED", "STARVED_NO_PRESSURE"
    fire_suppression_feasibility: str  # "HIGH", "MODERATE", "IMPOSSIBLE_EVACUATE"


def calculate_secondary_hazards(
    pga_g: float = 1.05,
    wind_speed_km_h: float = 22.0,
) -> dict[str, Any]:
    """Compute secondary cascading hazards: post-earthquake urban fires & flood risks."""
    # 1. Evaluate utility network for water breaks and gas leaks
    utility_data = assess_all_utility_networks(pga_g=pga_g)
    water_summary = utility_data["potable_water_summary"]
    gas_summary = utility_data["natural_gas_summary"]

    water_breaks = int(water_summary["total_breaks"])
    gas_breaks = int(gas_summary["total_breaks"])

    # 2. Fire Following Earthquake (FFE) Modeling
    # Empirical ignition density: N_ign ~ 0.5 * (PGA / 0.5)^1.6 * (1 + 0.3 * gas_breaks)
    base_ignitions = max(1, int(round(4.0 * (pga_g**1.7) * (1.0 + 0.25 * gas_breaks))))

    # Wind-driven fire spread rate (Hamada 1975 equation: V = c * (1 + 0.1 * w)^1.2)
    # in densely packed masonry/concrete urban fabric (m/hour)
    spread_rate_m_hr = round(35.0 * ((1.0 + 0.08 * wind_speed_km_h) ** 1.15), 1)
    spread_radius_2hr = round(spread_rate_m_hr * 2.0, 1)

    # Water starvation factor for firefighting
    # When water main breaks >= 4, fire hydrants have 0 bar residual pressure
    if water_breaks >= 4:
        water_status = "STARVED_NO_PRESSURE"
        suppression = "IMPOSSIBLE_EVACUATE"
    elif water_breaks >= 2:
        water_status = "DEGRADED"
        suppression = "MODERATE"
    else:
        water_status = "SUFFICIENT"
        suppression = "HIGH"

    ignition_hotspots = [
        FireIgnitionZone(
            zone_id="FIRE-01",
            name="Cebrail - İnönü Caddesi Gaz & Enkaz Yangın Odağı",
            center=[36.152, 36.208],
            expected_ignitions=max(1, int(base_ignitions * 0.45)),
            fire_spread_radius_m=spread_radius_2hr,
            at_risk_buildings_count=int(28 * (spread_radius_2hr / 70.0)),
            water_supply_status=water_status,
            fire_suppression_feasibility=suppression,
        ),
        FireIgnitionZone(
            zone_id="FIRE-02",
            name="Odabaşı Sanayi Sitesi Kimyasal Depo & Gaz Hattı",
            center=[36.158, 36.228],
            expected_ignitions=max(1, int(base_ignitions * 0.35)),
            fire_spread_radius_m=round(spread_radius_2hr * 0.85, 1),
            at_risk_buildings_count=int(19 * (spread_radius_2hr / 70.0)),
            water_supply_status=water_status,
            fire_suppression_feasibility=suppression,
        ),
        FireIgnitionZone(
            zone_id="FIRE-03",
            name="Kurtuluş Tarihi Ahşap/Kagir Çarşı Koridoru",
            center=[36.162, 36.204],
            expected_ignitions=max(1, int(base_ignitions * 0.20)),
            fire_spread_radius_m=round(spread_radius_2hr * 1.25, 1),  # higher timber fuel load
            at_risk_buildings_count=int(34 * (spread_radius_2hr / 70.0)),
            water_supply_status=water_status,
            fire_suppression_feasibility=suppression,
        ),
    ]

    total_burnt_area_m2 = round(
        sum(math.pi * (z.fire_spread_radius_m**2) for z in ignition_hotspots), 0
    )

    # 3. Yarseli Dam & Asi River Flood Inundation Assessment
    # Yarseli Dam embankment crest crack risk under PGA
    dam_crack_probability = min(1.0, round(1.0 / (1.0 + math.exp(-10.0 * (pga_g - 0.55))), 2))
    dam_status = (
        "KRİTİK ÇATLAK - TAHLİYE TAVSİYE EDİLİR"
        if pga_g >= 0.70
        else ("GÖZETİM ALTINDA - SIZINTI RİSKİ" if pga_g >= 0.40 else "GÜVENLİ")
    )

    asi_river_flood_exposure = {
        "dam_name": "Yarseli Barajı (Antakya Doğusu)",
        "embankment_crack_probability": dam_crack_probability,
        "structural_integrity_status": dam_status,
        "asi_floodplain_risk_level": (
            "YÜKSEK (Rakım < 85m Taşkın Riski)" if pga_g >= 0.65 else "ORTA"
        ),
        "inundation_water_depth_m": 1.4 if pga_g >= 0.65 else 0.4,
        "critical_submerged_infrastructure": [
            "Cumhuriyet Meydanı Alt Geçidi",
            "Asi Sahil Parkı Koridoru",
            "Kanatlı Köprüsü Yaklaşım Rampası",
        ],
        "recommended_flood_action": (
            "Asi Nehri kıyı şeridinden 150m içeriye acil tahliye koridoru oluşturulmalı."
            if pga_g >= 0.65
            else "Köprü ayaklarında tortu ve enkaz birikimi temizlenmeli."
        ),
    }

    water_alert = (
        "KRİTİK: Şebeke boru kırıkları nedeniyle itfaiye arazözleri şebekeden su alamıyor. "
        "Asi nehrinden motopomp takviyesi zorunlu!"
        if water_status == "STARVED_NO_PRESSURE"
        else "NORMAL DESTEK"
    )

    return {
        "scenario_pga_g": pga_g,
        "wind_speed_km_h": wind_speed_km_h,
        "fire_following_earthquake": {
            "total_expected_ignitions": base_ignitions,
            "fire_spread_rate_m_hr": spread_rate_m_hr,
            "total_projected_burnt_area_m2": total_burnt_area_m2,
            "water_hydrant_starvation": water_status == "STARVED_NO_PRESSURE",
            "firefighting_capacity_alert": water_alert,
            "ignition_zones": [z.model_dump() for z in ignition_hotspots],
        },
        "hydraulic_and_dam_risk": asi_river_flood_exposure,
    }
