"""Unit and Integration Tests for Retrofit Engine, Soil Remediation, and USAR Commander."""

from __future__ import annotations

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.retrofit_engine import (
    RETROFIT_STRATEGIES,
    evaluate_building_retrofit,
    evaluate_portfolio_mitigation,
)
from zemin.soil_remediation import (
    REMEDIATION_TECHNIQUES,
    apply_ground_remediation,
    get_available_remediation_techniques,
)
from zemin.usar_command import get_usar_incident_board

client = TestClient(app)


def test_retrofit_evaluation() -> None:
    res = evaluate_building_retrofit(
        building_id="BLD-TEST-1",
        typology="RC_Frame",
        floors=7,
        total_area_m2=1500.0,
        pga_g=1.05,
        strategy_id="STEEL_BRACING",
    )
    assert res.baseline_collapse_prob > 0.40
    assert res.mitigated_collapse_prob < res.baseline_collapse_prob
    assert res.benefit_cost_ratio > 0.5
    assert res.retrofit_total_cost_try > 0

    portfolio = evaluate_portfolio_mitigation(pga_g=1.05, building_count=100)
    assert portfolio["total_analyzed_buildings"] == 100
    assert len(portfolio["strategies"]) == len(RETROFIT_STRATEGIES)
    assert portfolio["strategies"][0]["buildings_saved_from_collapse"] > 0


def test_soil_remediation() -> None:
    techniques = get_available_remediation_techniques()
    assert len(techniques) == len(REMEDIATION_TECHNIQUES)

    # Apply Jet Grouting to SK-01 (Asi alluvium)
    rem = apply_ground_remediation(
        borehole_id="SK-01",
        technique_id="JET_GROUTING",
        pga_g=1.05,
    )
    assert rem.remediated_vs30_ms > rem.baseline_vs30_ms
    assert rem.remediated_lpi < rem.baseline_lpi
    assert rem.remediated_lpi <= 5.0  # Liquefaction mitigated!
    assert rem.estimated_cost_per_borehole_try > 0


def test_usar_command_board() -> None:
    board = get_usar_incident_board(pga_g=1.05)
    assert board["scenario_pga_g"] == 1.05
    assert len(board["sectors"]) == 4
    assert len(board["squads"]) >= 4
    assert board["executive_kpis"]["total_rescued_alive"] > 0
    assert board["executive_kpis"]["total_field_personnel"] > 100


def test_api_endpoints_enterprise_v4() -> None:
    r1 = client.get("/api/v1/retrofit/strategies")
    assert r1.status_code == 200
    assert len(r1.json()) >= 4

    r2 = client.post(
        "/api/v1/retrofit/evaluate-building",
        json={
            "building_id": "BLD-01",
            "typology": "RC_Frame",
            "floors": 6,
            "total_area_m2": 1200.0,
            "pga_g": 1.05,
            "strategy_id": "CFRP_WRAP",
        },
    )
    assert r2.status_code == 200
    assert "benefit_cost_ratio" in r2.json()

    r3 = client.get("/api/v1/retrofit/portfolio?pga_g=1.05&building_count=500")
    assert r3.status_code == 200
    assert "strategies" in r3.json()

    r4 = client.get("/api/v1/geotech/remediation-techniques")
    assert r4.status_code == 200

    r5 = client.post(
        "/api/v1/geotech/remediate-borehole",
        json={
            "borehole_id": "SK-01",
            "technique_id": "JET_GROUTING",
            "pga_g": 1.05,
        },
    )
    assert r5.status_code == 200
    assert r5.json()["remediated_vs30_ms"] > r5.json()["baseline_vs30_ms"]

    r6 = client.get("/api/v1/sar/incident-board?pga_g=1.05")
    assert r6.status_code == 200
    assert "executive_kpis" in r6.json()
