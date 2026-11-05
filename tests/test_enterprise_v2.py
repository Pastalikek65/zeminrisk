"""Tests for Live Seismic Feed, GIS Export Engine, and Scenario Sensitivity Matrix."""

from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.export_engine import (
    create_scenario_zip_bundle,
    export_boreholes_geojson,
    export_building_damage_geojson,
    export_critical_facilities_geojson,
    export_neighborhood_disaster_csv,
)
from zemin.live_seismic import (
    classify_alert_level,
    estimate_antakya_pga_akkar14,
    fetch_live_or_catalog_events,
    haversine_km,
)
from zemin.scenario_matrix import get_scenario_comparison_matrix

client = TestClient(app)


def test_haversine_km_calculation() -> None:
    # Distance between Antakya (36.202, 36.160) and Pazarcık (37.288, 37.043) ~138 km
    dist = haversine_km(36.202, 36.160, 37.288, 37.043)
    assert 130.0 < dist < 150.0


def test_akkar14_gmpe_pga() -> None:
    # Pazarcık Mw 7.7 at ~138 km
    pga = estimate_antakya_pga_akkar14(mw=7.7, r_epi_km=138.0, depth_km=8.6)
    assert 0.05 < pga < 1.5

    # Near field Mw 6.4 at 14 km
    pga_near = estimate_antakya_pga_akkar14(mw=6.4, r_epi_km=14.0, depth_km=10.0)
    assert pga_near > 0.20


def test_alert_level_classification() -> None:
    level, desc, color = classify_alert_level(0.45)
    assert level == "CRITICAL"
    assert color == "#ef4444"

    level_low, _, _ = classify_alert_level(0.02)
    assert level_low == "INFO"


def test_live_seismic_feed_structure() -> None:
    events = fetch_live_or_catalog_events(timeout_seconds=0.5)
    assert len(events) >= 4
    first = events[0]
    assert "magnitude" in first
    assert "distance_to_antakya_km" in first
    assert "expected_antakya_pga_g" in first
    assert "travel_time_s_sec" in first
    assert first["distance_to_antakya_km"] > 0


def test_export_building_damage_geojson() -> None:
    data = export_building_damage_geojson(pga_g=1.05, count=15)
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 15
    props = data["features"][0]["properties"]
    assert "damage_grade" in props
    assert "p_collapse" in props


def test_export_boreholes_and_infrastructure_geojson() -> None:
    bhs = export_boreholes_geojson()
    assert bhs["type"] == "FeatureCollection"
    assert len(bhs["features"]) >= 6

    infra = export_critical_facilities_geojson(pga_g=1.05)
    assert infra["type"] == "FeatureCollection"
    assert len(infra["features"]) >= 5


def test_export_disaster_csv_and_zip() -> None:
    csv_text = export_neighborhood_disaster_csv(pga_g=1.05)
    assert "ZEMINRISK SEISMIC DIGITAL TWIN" in csv_text
    assert "Gocer / Coken Binalar" in csv_text
    assert "Tahmini Enkaz Hacmi" in csv_text

    zip_bytes = create_scenario_zip_bundle(pga_g=1.05)
    assert len(zip_bytes) > 1000
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        namelist = zf.namelist()
        assert "README.txt" in namelist
        assert "building_damage_assessment.geojson" in namelist
        assert "geotechnical_boreholes.geojson" in namelist
        assert "critical_infrastructure.geojson" in namelist
        assert "disaster_impact_summary.csv" in namelist


def test_scenario_comparison_matrix() -> None:
    matrix = get_scenario_comparison_matrix()
    assert matrix["benchmark_count"] == 4
    comps = matrix["comparisons"]
    assert comps[0]["scenario_id"] == "pazarcik-77"
    assert comps[0]["magnitude"] == 7.7
    assert comps[0]["collapsed_buildings_d4"] > 0
    assert comps[0]["debris_volume_m3"] > 0


def test_api_endpoints_enterprise_v2() -> None:
    # Live events endpoint
    r1 = client.get("/api/v1/seismic/live-events")
    assert r1.status_code == 200
    assert "events" in r1.json()

    # Scenario comparison endpoint
    r2 = client.get("/api/v1/scenarios/comparison-matrix")
    assert r2.status_code == 200
    assert r2.json()["benchmark_count"] == 4

    # GeoJSON exports
    r3 = client.get("/api/v1/export/damage.geojson?pga_g=0.8")
    assert r3.status_code == 200
    assert r3.json()["type"] == "FeatureCollection"

    r4 = client.get("/api/v1/export/boreholes.geojson")
    assert r4.status_code == 200
    assert r4.json()["type"] == "FeatureCollection"

    # CSV export
    r5 = client.get("/api/v1/export/disaster-summary.csv?pga_g=1.05")
    assert r5.status_code == 200
    assert "text/csv" in r5.headers.get("content-type", "")

    # ZIP package export
    r6 = client.get("/api/v1/export/scenario-pack.zip?pga_g=1.05")
    assert r6.status_code == 200
    assert "application/zip" in r6.headers.get("content-type", "")
