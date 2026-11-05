"""Unit tests for critical infrastructure, executive disaster report, and scenario catalog."""

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.executive_report import generate_executive_disaster_report
from zemin.infrastructure import (
    CRITICAL_FACILITIES,
    evaluate_facility_status,
    get_critical_infrastructure_geojson,
)
from zemin.scenarios import SCENARIO_CATALOG, get_scenario_by_id

client = TestClient(app)


def test_critical_facilities_evaluation():
    hosp = CRITICAL_FACILITIES[0]
    status_low, badge_low, prob_low = evaluate_facility_status(hosp, current_pga_g=0.20)
    assert status_low == "Operasyonel"
    assert badge_low == "status-online"
    assert prob_low < 0.25

    status_high, badge_high, prob_high = evaluate_facility_status(hosp, current_pga_g=2.50)
    assert status_high == "Kritik Hasar / Devre Dışı"
    assert badge_high == "status-critical"
    assert prob_high > 0.80


def test_critical_infrastructure_geojson():
    geojson = get_critical_infrastructure_geojson(current_pga_g=1.05)
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) == len(CRITICAL_FACILITIES)
    first_feat = geojson["features"][0]
    assert "status_label" in first_feat["properties"]
    assert "capacity" in first_feat["properties"]


def test_executive_disaster_report_computation():
    rep = generate_executive_disaster_report(pga_g=1.20, scenario_name="Test Event Mw 7.8")
    assert rep.total_buildings_analyzed > 0
    assert rep.collapse_rate_percent >= 0.0
    assert rep.debris_volume_m3 > 0.0
    assert rep.debris_weight_tons > 0.0
    assert rep.required_tents_containers >= 0
    assert len(rep.sar_priority_zones) == 3
    assert rep.direct_economic_loss_try > 0.0
    assert rep.direct_economic_loss_usd > 0.0


def test_scenario_catalog_and_lookup():
    assert len(SCENARIO_CATALOG) >= 4
    sc_pazarcik = get_scenario_by_id("pazarcik-2023")
    assert sc_pazarcik is not None
    assert sc_pazarcik.magnitude == 7.8

    sc_unknown = get_scenario_by_id("non-existent")
    assert sc_unknown is None


def test_api_enterprise_endpoints():
    # 1. TBDY spectrum
    resp_spec = client.post(
        "/api/v1/spectrum/tbdy2018",
        json={
            "ss": 1.5,
            "s1": 0.45,
            "site_class": "ZD",
            "r_factor": 7.0,
            "i_factor": 1.0,
            "building_height_m": 24.0,
        },
    )
    assert resp_spec.status_code == 200
    spec_json = resp_spec.json()
    assert "sds" in spec_json
    assert "base_shear_ratio" in spec_json

    # 2. Critical infrastructure
    resp_infra = client.get("/api/v1/infrastructure/critical?current_pga_g=1.10")
    assert resp_infra.status_code == 200
    infra_json = resp_infra.json()
    assert infra_json["type"] == "FeatureCollection"

    # 3. Executive report
    resp_rep = client.post(
        "/api/v1/report/executive-summary",
        json={"pga_g": 1.10, "scenario_name": "Test Run"},
    )
    assert resp_rep.status_code == 200
    rep_json = resp_rep.json()
    assert "debris_volume_m3" in rep_json
    assert "sar_priority_zones" in rep_json

    # 4. Scenarios catalog
    resp_scen = client.get("/api/v1/scenarios/catalog")
    assert resp_scen.status_code == 200
    scens = resp_scen.json()
    assert len(scens) >= 4
