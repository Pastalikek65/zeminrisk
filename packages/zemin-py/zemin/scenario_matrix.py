"""Multi-Scenario Comparative & Sensitivity Analysis Engine.

Performs structured cross-scenario impact evaluation across major benchmark events:
1. 06.02.2023 Pazarcık (Mw 7.7) - Catastrophic Mainshock
2. 06.02.2023 Elbistan (Mw 7.6) - Northern Rupture Trigger
3. 20.02.2023 Defne (Mw 6.4) - Antakya Local Shallow Event
4. Sentetik Samandağ-Kıbrıs Yayı (Mw 6.8) - Offshore Subduction Scenario
"""

from __future__ import annotations

from typing import Any

from zemin.executive_report import generate_executive_disaster_report


def get_scenario_comparison_matrix(region: str = "antakya") -> dict[str, Any]:
    """Compute comparative matrix for all benchmark earthquake scenarios."""
    reg = region.strip().lower()
    if reg == "istanbul":
        scenarios_meta: list[dict[str, Any]] = [
            {
                "id": "marmara-75",
                "name": "Marmara Ana Fayı Kırılması (Mw 7.5)",
                "magnitude": 7.5,
                "depth_km": 10.0,
                "epicenter": [28.680, 40.810],
                "distance_to_antakya_km": 22.0,
                "pga_g": 0.78,
                "pgv_cm_s": 74.0,
                "insar_dpm_mean_cm": 11.2,
                "liquefaction_area_km2": 24.5,
                "description": (
                    "Kuzey Anadolu Fayı Merkez Marmara + Çınarcık segmenti tam yırtılması."
                ),
            },
            {
                "id": "adalar-72",
                "name": "Adalar Segmenti Senaryosu (Mw 7.2)",
                "magnitude": 7.2,
                "depth_km": 11.0,
                "epicenter": [29.020, 40.850],
                "distance_to_antakya_km": 18.0,
                "pga_g": 0.62,
                "pgv_cm_s": 56.0,
                "insar_dpm_mean_cm": 8.4,
                "liquefaction_area_km2": 14.0,
                "description": "Anadolu yakası sahili ve Tarihi Yarımada odaklı yakın alan yükü.",
            },
            {
                "id": "kumburgaz-70",
                "name": "Kumburgaz Segmenti (Mw 7.0)",
                "magnitude": 7.0,
                "depth_km": 12.0,
                "epicenter": [28.450, 40.880],
                "distance_to_antakya_km": 28.0,
                "pga_g": 0.48,
                "pgv_cm_s": 41.5,
                "insar_dpm_mean_cm": 5.9,
                "liquefaction_area_km2": 10.4,
                "description": "Büyükçekmece-Avcılar batı alüvyon koridoru odaklı sarsıntı.",
            },
            {
                "id": "marmara-65",
                "name": "Marmara Güçlü Artçı / Öncü (Mw 6.5)",
                "magnitude": 6.5,
                "depth_km": 10.0,
                "epicenter": [28.800, 40.890],
                "distance_to_antakya_km": 15.0,
                "pga_g": 0.36,
                "pgv_cm_s": 31.0,
                "insar_dpm_mean_cm": 3.4,
                "liquefaction_area_km2": 4.8,
                "description": "Önceden yorulmuş 1999 öncesi yapılarda ilave hasar riski.",
            },
        ]
        target_label = "İstanbul / Marmara Havzası"
    else:
        scenarios_meta = [
            {
                "id": "pazarcik-77",
                "name": "6 Şubat 2023 Pazarcık Depremi",
                "magnitude": 7.7,
                "depth_km": 8.6,
                "epicenter": [37.043, 37.288],
                "distance_to_antakya_km": 138.5,
                "pga_g": 1.05,
                "pgv_cm_s": 98.4,
                "insar_dpm_mean_cm": 14.8,
                "liquefaction_area_km2": 18.6,
                "description": (
                    "Doğu Anadolu Fay Zonu Amanos-Pazarcık segmenti kırılması. "
                    "Antakya havzasında rezonans ve aşırı hasar."
                ),
            },
            {
                "id": "elbistan-76",
                "name": "6 Şubat 2023 Elbistan Depremi",
                "magnitude": 7.6,
                "depth_km": 7.0,
                "epicenter": [37.239, 38.089],
                "distance_to_antakya_km": 218.0,
                "pga_g": 0.38,
                "pgv_cm_s": 32.1,
                "insar_dpm_mean_cm": 4.2,
                "liquefaction_area_km2": 4.1,
                "description": (
                    "Çardak-Sürgü fay kolu kırılması. "
                    "Uzak alan etkisi ve önceden yorulmuş binalarda ilave çökmeler."
                ),
            },
            {
                "id": "defne-64",
                "name": "20 Şubat 2023 Defne Depremi",
                "magnitude": 6.4,
                "depth_km": 16.0,
                "epicenter": [36.065, 36.126],
                "distance_to_antakya_km": 14.2,
                "pga_g": 0.65,
                "pgv_cm_s": 54.0,
                "insar_dpm_mean_cm": 8.7,
                "liquefaction_area_km2": 9.8,
                "description": (
                    "Antakya fay segmenti sığ odaklı yırtılma. "
                    "Şehir merkezine doğrudan yakın alan şiddeti."
                ),
            },
            {
                "id": "samandag-68",
                "name": "Sentetik Samandağ-Kıbrıs Yayı Depremi",
                "magnitude": 6.8,
                "depth_km": 12.0,
                "epicenter": [35.850, 36.010],
                "distance_to_antakya_km": 32.0,
                "pga_g": 0.52,
                "pgv_cm_s": 44.5,
                "insar_dpm_mean_cm": 6.5,
                "liquefaction_area_km2": 11.2,
                "description": (
                    "Ölü Deniz Fayı - Kıbrıs Yayı kesişim simülasyonu. "
                    "Asi deltası ve sahil şeridi sıvılaşması."
                ),
            },
        ]
        target_label = "Antakya Havzası / Hatay"

    comparisons: list[dict[str, Any]] = []

    for sc in scenarios_meta:
        pga_val = float(str(sc["pga_g"]))
        rep = generate_executive_disaster_report(pga_g=pga_val, scenario_name=str(sc["name"]))
        d_map = rep.damage_distribution

        comparisons.append(
            {
                "scenario_id": sc["id"],
                "scenario_name": sc["name"],
                "magnitude": sc["magnitude"],
                "distance_km": sc["distance_to_antakya_km"],
                "pga_g": sc["pga_g"],
                "pgv_cm_s": sc["pgv_cm_s"],
                "insar_dpm_mean_cm": sc["insar_dpm_mean_cm"],
                "liquefaction_area_km2": sc["liquefaction_area_km2"],
                "total_buildings": rep.total_buildings_analyzed,
                "collapsed_buildings_d4": d_map.get("D4_Collapse", 0),
                "collapsed_ratio_pct": rep.collapse_rate_percent,
                "severe_damaged_d3": d_map.get("D3_Extensive", 0),
                "debris_volume_m3": rep.debris_volume_m3,
                "debris_weight_tons": rep.debris_weight_tons,
                "displaced_persons": rep.estimated_displaced_persons,
                "required_tents_containers": rep.required_tents_containers,
                "estimated_fatalities": rep.estimated_fatalities,
                "estimated_injuries": rep.estimated_severe_injuries,
                "road_blockage_km": rep.road_blockage_km,
                "description": sc["description"],
            }
        )

    return {
        "benchmark_count": len(comparisons),
        "target_region": target_label,
        "comparisons": comparisons,
    }
