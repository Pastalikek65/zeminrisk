"""Enterprise GIS & Disaster Assessment Data Export Engine.

Supports exporting high-resolution simulation datasets into open industry standards:
- GeoJSON (RFC 7946) for QGIS, ArcGIS, Mapbox, Deck.gl
- CSV (RFC 4180) for tabular neighborhood aggregates, debris, and casualty estimation
- ZIP multi-layer package bundle for offline municipal disaster response
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from typing import Any

from zemin.boreholes import get_boreholes_geojson
from zemin.damage import assess_building_stock_damage, generate_sample_antakya_buildings
from zemin.executive_report import generate_executive_disaster_report
from zemin.infrastructure import get_critical_infrastructure_geojson


def export_building_damage_geojson(pga_g: float = 1.05, count: int = 300) -> dict[str, Any]:
    """Generate RFC 7946 GeoJSON FeatureCollection for evaluated building stock."""
    buildings = generate_sample_antakya_buildings(count=count)
    assessed = assess_building_stock_damage(buildings, pga_g=pga_g)
    geojson_str = assessed.to_json()
    data: dict[str, Any] = json.loads(geojson_str)
    return data


def export_boreholes_geojson() -> dict[str, Any]:
    """Generate RFC 7946 GeoJSON FeatureCollection for geotechnical boreholes."""
    return get_boreholes_geojson()


def export_critical_facilities_geojson(pga_g: float = 1.05) -> dict[str, Any]:
    """Generate RFC 7946 GeoJSON FeatureCollection for critical infrastructure lifelines."""
    return get_critical_infrastructure_geojson(current_pga_g=pga_g)


def export_neighborhood_disaster_csv(pga_g: float = 1.05) -> str:
    """Generate RFC 4180 CSV report containing neighborhood-level risk & debris metrics."""
    rep = generate_executive_disaster_report(pga_g=pga_g)

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")

    # Metadata Header
    writer.writerow(["# ZEMINRISK SEISMIC DIGITAL TWIN - AFAD & BELEDIYE RAPORU"])
    writer.writerow(["# Senaryo", f"PGA: {pga_g:.2f}g", "Tarih", rep.generation_timestamp])
    writer.writerow([])

    # General Impact Summary
    d_map = rep.damage_distribution
    writer.writerow(["GENEL AFET ETKI PARAMETRESI", "DEGER", "BIRIM"])
    writer.writerow(["Toplam Bina", rep.total_buildings_analyzed, "adet"])
    writer.writerow(["Gocer / Coken Binalar (D4)", d_map.get("D4_Collapse", 0), "adet"])
    writer.writerow(["Agir Hasarli Binalar (D3)", d_map.get("D3_Extensive", 0), "adet"])
    writer.writerow(["Orta Hasarli Binalar (D2)", d_map.get("D2_Moderate", 0), "adet"])
    writer.writerow(["Hafif Hasarli Binalar (D1)", d_map.get("D1_Slight", 0), "adet"])
    writer.writerow(["Tahmini Enkaz Hacmi", f"{rep.debris_volume_m3:,.0f}", "m3"])
    writer.writerow(["Tahmini Enkaz Agirligi", f"{rep.debris_weight_tons:,.0f}", "ton"])
    writer.writerow(["Barinma Ihtiyaci (Nufus)", f"{rep.estimated_displaced_persons:,}", "kisi"])
    writer.writerow(["Gereken Cadir / Konteyner", f"{rep.required_tents_containers:,}", "adet"])
    writer.writerow(["Tahmini Can Kaybi", f"{rep.estimated_fatalities:,}", "kisi"])
    writer.writerow(["Tahmini Agir Yarali", f"{rep.estimated_severe_injuries:,}", "kisi"])
    writer.writerow(["Kapanan Yol / Enkaz Koridoru", f"{rep.road_blockage_km:.1f}", "km"])
    writer.writerow([])

    # SAR Priority Zones
    writer.writerow(["SEKTOR KODU", "BOLGE ADI", "ACILIYET", "ENKAZ ALTI", "IS MAKINESI"])
    for zone in rep.sar_priority_zones:
        writer.writerow([
            zone.zone_id,
            zone.name,
            zone.urgency_level,
            f"{zone.estimated_trapped} kisi",
            f"{zone.heavy_machinery_required} adet",
        ])

    return output.getvalue()


def create_scenario_zip_bundle(pga_g: float = 1.05) -> bytes:
    """Bundle GeoJSON layers, CSV report, and metadata into a single zip archive."""
    bld_geojson = export_building_damage_geojson(pga_g=pga_g, count=250)
    boreholes_geojson = export_boreholes_geojson()
    crit_geojson = export_critical_facilities_geojson(pga_g=pga_g)
    csv_report = export_neighborhood_disaster_csv(pga_g=pga_g)

    readme_content = f"""# ZeminRisk - Sayısal Deprem İkizi GIS Veri Paketi
Senaryo PGA: {pga_g:.2f}g
Projeksiyon: WGS84 (EPSG:4326)

İçindekiler:
1. building_damage_assessment.geojson : Bina bazlı hasar dereceleri (D1-D4).
2. geotechnical_boreholes.geojson     : 30m sondaj verileri, Vs30 ve LPI.
3. critical_infrastructure.geojson   : Hastaneler, köprüler, toplanma alanları.
4. disaster_impact_summary.csv       : Enkaz hacmi ve çadır ihtiyacı tahmin tablosu.
"""

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt", readme_content)
        zf.writestr(
            "building_damage_assessment.geojson",
            json.dumps(bld_geojson, ensure_ascii=False, indent=2),
        )
        zf.writestr(
            "geotechnical_boreholes.geojson",
            json.dumps(boreholes_geojson, ensure_ascii=False, indent=2),
        )
        zf.writestr(
            "critical_infrastructure.geojson",
            json.dumps(crit_geojson, ensure_ascii=False, indent=2),
        )
        zf.writestr("disaster_impact_summary.csv", csv_report.encode("utf-8-sig"))

    return zip_buffer.getvalue()
