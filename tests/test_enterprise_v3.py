"""Unit and Integration Tests for Underground Lifelines, Debris Logistics, and Secondary Hazards."""

from __future__ import annotations

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.debris_logistics import optimize_debris_logistics
from zemin.secondary_hazards import calculate_secondary_hazards
from zemin.utilities import (
    ANTAKYA_UTILITY_PIPELINES,
    assess_all_utility_networks,
    calculate_pipeline_damage,
    get_utility_network_geojson,
)

client = TestClient(app)


def test_pipeline_damage_calculation() -> None:
    # High vulnerability cast iron pipe under 1.05g
    pipe = ANTAKYA_UTILITY_PIPELINES[0]
    ass = calculate_pipeline_damage(pipe, pga_g=1.05)
    assert ass.expected_breaks >= 1
    assert ass.expected_leaks >= 1
    assert ass.hazard_risk_level in ["MODERATE", "CRITICAL"]

    # Low PGA
    ass_low = calculate_pipeline_damage(pipe, pga_g=0.10)
    assert ass_low.expected_breaks == 0
    assert ass_low.operational_status == "OPERATIONAL"


def test_assess_all_utility_networks() -> None:
    summary = assess_all_utility_networks(pga_g=1.05)
    assert summary["scenario_pga_g"] == 1.05
    assert summary["potable_water_summary"]["total_breaks"] > 0
    assert summary["natural_gas_summary"]["total_breaks"] > 0
    assert "firefighting_pressure_loss_pct" in summary["potable_water_summary"]

    geojson = get_utility_network_geojson(pga_g=1.05)
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) == len(ANTAKYA_UTILITY_PIPELINES)


def test_debris_logistics_optimization() -> None:
    logistics = optimize_debris_logistics(pga_g=1.05)
    assert logistics["total_debris_m3"] > 10_000
    assert logistics["fleet_totals_30d"]["dump_trucks_15m3"] > 0
    assert logistics["fleet_totals_30d"]["heavy_excavators_30t"] > 0
    assert len(logistics["sector_dispatch_plans"]) == 4
    assert len(logistics["disposal_facilities"]) == 3

    # Check disposal facility occupancy
    site1 = logistics["disposal_facilities"][0]
    assert site1["max_capacity_m3"] > 0
    assert site1["projected_occupancy_pct"] > 0


def test_secondary_cascading_hazards() -> None:
    hazards = calculate_secondary_hazards(pga_g=1.05, wind_speed_km_h=25.0)
    ffe = hazards["fire_following_earthquake"]
    assert ffe["total_expected_ignitions"] >= 1
    assert ffe["fire_spread_rate_m_hr"] > 20.0
    assert len(ffe["ignition_zones"]) == 3

    dam = hazards["hydraulic_and_dam_risk"]
    assert "Yarseli" in dam["dam_name"]
    assert dam["embankment_crack_probability"] > 0.5


def test_api_endpoints_enterprise_v3() -> None:
    r1 = client.get("/api/v1/utilities/network?pga_g=1.05")
    assert r1.status_code == 200
    assert r1.json()["type"] == "FeatureCollection"

    r2 = client.get("/api/v1/utilities/summary?pga_g=1.05")
    assert r2.status_code == 200
    assert "potable_water_summary" in r2.json()

    r3 = client.get("/api/v1/logistics/debris-dispatch?pga_g=1.05")
    assert r3.status_code == 200
    assert "fleet_totals_30d" in r3.json()

    r4 = client.get("/api/v1/hazards/secondary-cascade?pga_g=1.05&wind_speed_km_h=20.0")
    assert r4.status_code == 200
    assert "fire_following_earthquake" in r4.json()
