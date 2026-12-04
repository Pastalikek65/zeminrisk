"""Wave 4 & Wave 5 regression tests: API hardening, validation, Newmark landslide & multi-city."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from zemin.api import app
from zemin.multi_hazard_city import evaluate_city_multi_hazard
from zemin.ops_pipeline import PROD_DATA_DIR

client = TestClient(app)

_HAS_ANTAKYA_PROD = (PROD_DATA_DIR / "antakya_buildings.parquet").exists()
_HAS_ANTAKYA_VAL = (PROD_DATA_DIR / "antakya_2023_validation.parquet").exists()
_HAS_ANTAKYA_DEM = (PROD_DATA_DIR / "antakya_dem_30m.tif").exists()


def test_system_metrics_endpoint() -> None:
    res = client.get("/api/v1/system/metrics")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert "uptime_sec" in body and body["uptime_sec"] >= 0
    assert "api_key_enforced" in body
    assert isinstance(body["regions_available"], list)
    assert body["region_count"] == len(body["regions_available"])


def test_optional_api_key_auth_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "zemin-test-secret-42"
    monkeypatch.setenv("ZEMIN_API_KEY", secret)

    # Without API key -> 401
    res_missing = client.post(
        "/api/v1/realtime/ingest-event",
        json={"event_id": "TEST-1", "magnitude": 5.4, "lat": 36.2, "lon": 36.16},
    )
    assert res_missing.status_code == 401

    # With wrong API key -> 401
    res_wrong = client.post(
        "/api/v1/realtime/ingest-event",
        headers={"X-API-Key": "wrong-key"},
        json={"event_id": "TEST-1", "magnitude": 5.4, "lat": 36.2, "lon": 36.16},
    )
    assert res_wrong.status_code == 401

    # Valid X-API-Key -> 200 (purely in-memory event log)
    res_ok = client.post(
        "/api/v1/realtime/ingest-event",
        headers={"X-API-Key": secret},
        json={
            "event_id": "TEST-2",
            "magnitude": 5.8,
            "lat": 36.2,
            "lon": 36.16,
            "region": "antakya",
        },
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["status"] == "accepted"

    # Valid Authorization Bearer passes auth guard before input validation (400 on unknown slug)
    res_bearer = client.post(
        "/api/v1/city/regions/ingest",
        headers={"Authorization": f"Bearer {secret}"},
        json={"region": "nonexistent_custom_city_without_bbox"},
    )
    assert res_bearer.status_code == 400


def test_multi_city_istanbul_endpoints() -> None:
    util_net = client.get("/api/v1/utilities/network?pga_g=0.90&region=istanbul")
    assert util_net.status_code == 200
    assert util_net.json()["metadata"]["region"] == "istanbul"
    assert len(util_net.json()["features"]) >= 4

    util_sum = client.get("/api/v1/utilities/summary?pga_g=0.90&region=istanbul")
    assert util_sum.status_code == 200
    u_body = util_sum.json()
    assert u_body["region"] == "istanbul"
    assert (
        u_body["potable_water_summary"]["total_breaks"]
        + u_body["natural_gas_summary"]["total_breaks"]
    ) > 0

    shm_st = client.get("/api/v1/shm/stations?pga_g=0.90&region=istanbul")
    assert shm_st.status_code == 200
    assert any(s["station_id"].startswith("IST-") for s in shm_st.json())

    shm_sum = client.get("/api/v1/shm/summary?pga_g=0.90&region=istanbul")
    assert shm_sum.status_code == 200
    assert shm_sum.json()["total_instrumented_structures"] >= 4

    strat = client.get("/api/v1/geotech/stratigraphy/profile?lat=40.985&lon=28.875&region=istanbul")
    assert strat.status_code == 200
    assert strat.json()["average_vs_alluvium_ms"] > 0
    assert strat.json()["site_resonance_period_t0_sec"] > 0

    fence = client.get("/api/v1/geotech/stratigraphy/3d-fence?region=istanbul")
    assert fence.status_code == 200
    assert "İstanbul" in fence.json()["name"]

    sec = client.get("/api/v1/hazards/secondary-cascade?pga_g=0.90&region=istanbul")
    assert sec.status_code == 200
    assert sec.json()["region"] == "istanbul"

    liq = client.get("/collections/liquefaction-zones/items?pga_g=0.90&region=istanbul")
    assert liq.status_code == 200
    liq_json = liq.json()
    assert liq_json["type"] == "FeatureCollection"
    assert len(liq_json["features"]) > 0
    assert "Marmara" in liq_json["features"][0]["properties"]["zone"]

    matrix = client.get("/api/v1/scenarios/comparison-matrix?region=istanbul")
    assert matrix.status_code == 200
    assert "İstanbul" in matrix.json()["target_region"]

    live = client.get("/api/v1/seismic/live-events?min_magnitude=3.0&region=istanbul")
    assert live.status_code == 200
    assert "events" in live.json()

    liq_post = client.post(
        "/api/v1/liquefaction/simulate",
        json={"pga_g": 0.9, "magnitude": 7.5, "region": "istanbul"},
    )
    assert liq_post.status_code == 200
    assert "Marmara" in liq_post.json()["features"][0]["properties"]["zone"]

    exp_bh = client.get("/api/v1/export/boreholes.geojson?region=istanbul")
    assert exp_bh.status_code == 200
    assert any(
        f["properties"]["borehole_id"].startswith("IST-")
        for f in exp_bh.json()["features"]
    )

    exp_cf = client.get("/api/v1/export/critical-facilities.geojson?pga_g=0.9&region=istanbul")
    assert exp_cf.status_code == 200
    assert len(exp_cf.json()["features"]) > 0


@pytest.mark.skipif(
    not (_HAS_ANTAKYA_PROD and _HAS_ANTAKYA_VAL),
    reason="Antakya GeoParquet or 2023 validation GeoParquet not present in data/prod",
)
def test_antakya_2023_validation_endpoint() -> None:
    res = client.get("/api/v1/validation/antakya-2023?fast_mode=true&threshold=0.25")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert data["matched_buildings"] > 1000
    phys = data["physics_only"]
    assert 0.5 < phys["roc_auc"] <= 1.0
    assert "collapse_f1" in phys and "macro_f1" in phys and "ece_10bin" in phys
    assert "tp" in phys["confusion_matrix"]
    first_cell = data["spatial_error_summary"]["worst_cells"][0]
    assert "building_count" in first_cell and "abs_rate_error" in first_cell
    assert data["spatial_error_geojson"]["type"] == "FeatureCollection"
    assert len(data["spatial_error_geojson"]["features"]) > 0
    assert data["spatial_error_geojson"]["features"][0]["properties"]["color"].startswith("#")


@pytest.mark.skipif(
    not (_HAS_ANTAKYA_PROD and _HAS_ANTAKYA_DEM),
    reason="Antakya GeoParquet or 30m DEM GeoTIFF not present in data/prod",
)
def test_multi_hazard_includes_newmark_landslide() -> None:
    res = evaluate_city_multi_hazard(
        region="antakya",
        scenario_id="default",
        tsunami_runup_m=4.5,
        wind_speed_kmh=22.0,
    )
    assert "landslide" in res
    ls = res["landslide"]
    assert "Jibson (2007)" in ls["model"]
    assert ls["max_newmark_dn_cm"] >= 0.0
    assert ls["geojson"]["type"] == "FeatureCollection"
    if ls["geojson"]["features"]:
        assert ls["geojson"]["features"][0]["properties"]["color"].startswith("#")
    if res["tsunami"]["geojson"]["features"]:
        assert res["tsunami"]["geojson"]["features"][0]["properties"]["color"].startswith("#")
    if res["fire_following_earthquake"]["geojson"]["features"]:
        assert res["fire_following_earthquake"]["geojson"]["features"][0]["properties"][
            "color"
        ].startswith("#")
