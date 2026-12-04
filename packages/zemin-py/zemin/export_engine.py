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
from zemin.damage import assess_real_urban_damage
from zemin.executive_report import generate_executive_disaster_report
from zemin.gpkg_export import export_operations_geopackage
from zemin.infrastructure import get_critical_infrastructure_geojson

__all__ = [
    "create_scenario_zip_bundle",
    "export_boreholes_geojson",
    "export_building_damage_geojson",
    "export_critical_facilities_geojson",
    "export_neighborhood_disaster_csv",
    "export_operations_geopackage",
]


def export_building_damage_geojson(
    pga_g: float = 1.05,
    count: int = 300,
    region: str = "antakya",
    scenario_id: str | None = None,
) -> dict[str, Any]:
    """Generate RFC 7946 GeoJSON FeatureCollection for evaluated real building stock.

    When ``scenario_id`` is provided, binds directly to that scenario run (raising
    ``KeyError`` if an explicit non-default ``scenario_id`` is not found).
    """
    if scenario_id is not None and scenario_id.strip():
        from zemin.tile_service import resolve_existing_scenario_id

        resolved_sid, scen_summary = resolve_existing_scenario_id(region, scenario_id)
        if scen_summary is not None:
            return _scenario_buildings_to_geojson(region, resolved_sid, limit=count)

    assessed = assess_real_urban_damage(region, pga_g=pga_g, max_buildings=count)
    geojson_str = assessed.to_json()
    data: dict[str, Any] = json.loads(geojson_str)
    return data


def export_boreholes_geojson(region: str = "antakya") -> dict[str, Any]:
    """Generate RFC 7946 GeoJSON FeatureCollection for geotechnical boreholes."""
    return get_boreholes_geojson(region=region)


def export_critical_facilities_geojson(
    pga_g: float = 1.05, region: str = "antakya"
) -> dict[str, Any]:
    """Generate RFC 7946 GeoJSON FeatureCollection for critical infrastructure lifelines."""
    return get_critical_infrastructure_geojson(current_pga_g=pga_g, region=region)


def export_neighborhood_disaster_csv(
    pga_g: float = 1.05,
    region: str = "antakya",
    scenario_id: str | None = None,
) -> str:
    """Generate RFC 4180 CSV report containing disaster, debris, and shelter metrics.

    When ``scenario_id`` is provided, binds directly to that scenario summary (raising
    ``KeyError`` if an explicit non-default ``scenario_id`` is not found).
    """
    if scenario_id is not None and scenario_id.strip():
        from zemin.tile_service import resolve_existing_scenario_id

        _, scen_summary = resolve_existing_scenario_id(region, scenario_id)
        if scen_summary is not None:
            return _scenario_summary_to_csv(scen_summary)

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


def _scenario_buildings_to_geojson(
    region: str,
    scenario_id: str,
    *,
    limit: int = 250,
) -> dict[str, Any]:
    from zemin.tile_service import query_city_buildings

    page = query_city_buildings(region, scenario_id=scenario_id, limit=limit)
    features: list[dict[str, Any]] = []
    for item in page["items"]:
        lon, lat = item["coordinates"]
        features.append(
            {
                "type": "Feature",
                "id": item["id"],
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "id": item["id"],
                    "name": item["name"],
                    "typology": item["typology"],
                    "floors": item["floors"],
                    "pga_g": item["pga_g"],
                    "p_collapse": item["p_collapse"],
                    "damage_grade": item["damage_grade"],
                    "estimated_fatalities": item["estimated_fatalities"],
                    "soil_class": item["soil_class"],
                    "vs30_ms": item["vs30_ms"],
                    "scenario_id": page["scenario_id"],
                    "fault_source": page.get("fault_source"),
                    "dataset_version": page.get("dataset_version"),
                    "data_origin": "model",
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "metadata": {
            "region": region,
            "scenario_id": page["scenario_id"],
            "fault_source": page.get("fault_source"),
            "dataset_version": page.get("dataset_version"),
            "total_city_buildings": page["total_city_buildings"],
            "exported_count": len(features),
        },
        "features": features,
    }


def _scenario_summary_to_csv(scen: dict[str, Any]) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")
    ds_counts = scen.get("expected_ds_counts") or [0, 0, 0, 0, 0]
    writer.writerow(["# ZEMINRISK SEISMIC DIGITAL TWIN - SENARYO BAZLI AFAD RAPORU"])
    writer.writerow(["# Senaryo ID", scen.get("scenario_id"), "Bölge", scen.get("region")])
    writer.writerow(
        [
            "# Fay Kaynağı",
            scen.get("fault_source"),
            "Veri Sürümü",
            scen.get("dataset_version"),
        ]
    )
    writer.writerow([])
    writer.writerow(["AFET ETKİ PARAMETRESİ", "DEĞER", "BİRİM"])
    writer.writerow(["Senaryo Büyüklüğü", scen.get("magnitude"), "Mw"])
    writer.writerow(["Zaman Dilimi / Doluluk", scen.get("occupancy"), "-"])
    writer.writerow(
        [
            "Ortalama / Tepe PGA",
            f"{scen.get('mean_pga_g')} / {scen.get('max_pga_g')}",
            "g",
        ]
    )
    writer.writerow(["Analiz Edilen Bina", scen.get("total_buildings"), "adet"])
    d4_val = ds_counts[4] if len(ds_counts) > 4 else scen.get("collapsed_buildings")
    writer.writerow(["Beklenen Yıkım (D4)", d4_val, "adet"])
    writer.writerow(["Ağır + Yıkım (D3+D4)", scen.get("heavy_or_collapse_count"), "adet"])
    writer.writerow(["Orta Hasar (D2)", ds_counts[2] if len(ds_counts) > 2 else 0, "adet"])
    writer.writerow(["Hafif Hasar (D1)", ds_counts[1] if len(ds_counts) > 1 else 0, "adet"])
    writer.writerow(["Tahmini Enkaz Hacmi", scen.get("debris_volume_m3"), "m3"])
    writer.writerow(["Tahmini Enkaz Ağırlığı", scen.get("debris_weight_ton"), "ton"])
    writer.writerow(["Barınma İhtiyacı", scen.get("displaced_persons"), "kisi"])
    writer.writerow(["Hane İhtiyacı", scen.get("displaced_households"), "hane"])
    writer.writerow(["Tahmini Can Kaybı", scen.get("estimated_fatalities"), "kisi"])
    writer.writerow(["Doğrudan Ekonomik Kayıp (USD)", scen.get("economic_loss_usd"), "USD"])
    writer.writerow(["Doğrudan Ekonomik Kayıp (TRY)", scen.get("economic_loss_try"), "TRY"])
    return output.getvalue()


def create_scenario_zip_bundle(
    pga_g: float = 1.05,
    region: str = "antakya",
    scenario_id: str | None = None,
) -> bytes:
    """Bundle scenario-bound GeoJSON layers, CSV report, and provenance into a ZIP archive."""
    from zemin.tile_service import _load_dataset_version, resolve_existing_scenario_id

    resolved_sid, scen_summary = resolve_existing_scenario_id(region, scenario_id)
    if scen_summary is not None:
        bld_geojson = _scenario_buildings_to_geojson(region, resolved_sid, limit=250)
        csv_report = _scenario_summary_to_csv(scen_summary)
        eff_pga = float(scen_summary.get("max_pga_g", pga_g))
        data_origin = str(scen_summary.get("data_origin", "model"))
    else:
        bld_geojson = export_building_damage_geojson(pga_g=pga_g, count=250, region=region)
        csv_report = export_neighborhood_disaster_csv(pga_g=pga_g)
        eff_pga = float(pga_g)
        data_origin = "parametric_fallback"

    boreholes_geojson = export_boreholes_geojson(region=region)
    crit_geojson = export_critical_facilities_geojson(pga_g=eff_pga, region=region)

    provenance = {
        "region": region,
        "scenario_id": resolved_sid,
        "pga_g_query": float(pga_g),
        "pga_g_effective": eff_pga,
        "data_origin": data_origin,
        "dataset_version": (
            str(scen_summary.get("dataset_version", _load_dataset_version()))
            if scen_summary
            else _load_dataset_version()
        ),
        "fault_source": scen_summary.get("fault_source") if scen_summary else None,
        "engine_inputs": scen_summary.get("engine_inputs") if scen_summary else None,
        "layer_provenance": {
            "building_damage_assessment.geojson": data_origin,
            "disaster_impact_summary.csv": data_origin,
            "critical_infrastructure.geojson": "model",
            "geotechnical_boreholes.geojson": "synthetic",
        },
    }

    readme_content = f"""# ZeminRisk - Sayısal Deprem İkizi GIS Veri Paketi
Bölge: {region}
Senaryo ID: {resolved_sid}
Veri Kökeni: {data_origin}
Fay Kaynağı: {provenance['fault_source'] or 'parametric'}
Veri Sürümü: {provenance['dataset_version']}
Etkin Senaryo PGA: {eff_pga:.3f}g (İstek param: {pga_g:.2f}g)
Projeksiyon: WGS84 (EPSG:4326)

İçindekiler:
1. scenario_provenance.json           : Senaryo ID, veri kökeni, fay kaynağı ve motor girdileri.
2. building_damage_assessment.geojson : Senaryo bazlı bina hasar dereceleri (D1-D4).
3. geotechnical_boreholes.geojson     : 30m sondaj verileri, Vs30 ve LPI (sentetik).
4. critical_infrastructure.geojson    : Hastaneler, köprüler, toplanma alanları.
5. disaster_impact_summary.csv        : Enkaz hacmi, barınma ve can kaybı tahmin tablosu.
"""

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt", readme_content)
        zf.writestr(
            "scenario_provenance.json",
            json.dumps(provenance, ensure_ascii=False, indent=2),
        )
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
