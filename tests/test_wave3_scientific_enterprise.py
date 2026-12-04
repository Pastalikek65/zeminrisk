"""Wave 3 end-to-end verification tests for scientific & enterprise capabilities."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from zemin.api import app
from zemin.ops_pipeline import PROD_DATA_DIR
from zemin.postgis_sync import export_region_to_postgis_sql

client = TestClient(app)


def _skip_if_prod_missing(region: str) -> None:
    if not (PROD_DATA_DIR / f"{region}_buildings.parquet").exists():
        pytest.skip(f"Production {region} dataset absent in clean checkout")


def test_wave3_directivity_topo_kriging_lpi_and_epistemic_bands() -> None:
    _skip_if_prod_missing("antakya")
    base_res = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "magnitude": 7.1,
            "depth_km": 10.0,
            "fast_mode": True,
            "enable_directivity": False,
            "topo_st": 1.0,
            "kriging_pga_multiplier": 1.0,
            "lpi_default": 0.0,
        },
    )
    assert base_res.status_code == 200
    d0 = base_res.json()

    boost_res = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "magnitude": 7.1,
            "depth_km": 10.0,
            "fast_mode": True,
            "enable_directivity": True,
            "topo_st": 1.25,
            "kriging_pga_multiplier": 1.15,
            "lpi_default": 22.0,
        },
    )
    assert boost_res.status_code == 200
    d1 = boost_res.json()

    assert d0["scenario_id"] != d1["scenario_id"]
    assert d1["mean_pga_g"] > d0["mean_pga_g"]
    assert d1["collapsed_buildings"] > d0["collapsed_buildings"]
    for doc in (d0, d1):
        assert doc["collapse_p16"] <= doc["collapse_p50"] <= doc["collapse_p84"]
        assert doc["fatalities_p16"] <= doc["fatalities_p50"] <= doc["fatalities_p84"]
        assert doc["loss_usd_p16"] <= doc["loss_usd_p50"] <= doc["loss_usd_p84"]


def test_wave3_aftershock_markov_sequence_and_mvt_recolor() -> None:
    _skip_if_prod_missing("antakya")
    import zemin_core  # type: ignore[import-untyped]

    main_res = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "magnitude": 7.2,
            "depth_km": 10.0,
            "fast_mode": True,
        },
    )
    assert main_res.status_code == 200
    base_sid = main_res.json()["scenario_id"]

    as_res = client.post(
        "/api/v1/city/aftershock-sequence",
        json={
            "region": "antakya",
            "base_scenario_id": base_sid,
            "aftershock_mag": 6.4,
            "fast_mode": True,
        },
    )
    assert as_res.status_code == 200
    as_doc = as_res.json()
    assert as_doc["building_count"] == 127_494
    assert as_doc["post_collapse_count"] >= as_doc["prior_collapse_count"]
    assert as_doc["mean_sa_aftershock_g"] > 0.0

    z15_tiles = zemin_core.list_city_populated_tiles("antakya", 15)
    assert len(z15_tiles) > 0
    tx, ty = z15_tiles[len(z15_tiles) // 2]
    mvt = client.get(
        f"/api/v1/tiles/antakya/{as_doc['aftershock_scenario_id']}/15/{tx}/{ty}.mvt"
    )
    assert mvt.status_code == 200
    assert len(mvt.content) > 20


def test_wave3_knapsack_retrofit_optimizer() -> None:
    _skip_if_prod_missing("antakya")
    resp = client.post(
        "/api/v1/city/retrofit-optimize",
        json={
            "region": "antakya",
            "scenario_id": "default",
            "budget_usd": 25_000_000.0,
            "strategy": "RC_JACKETING",
            "max_clusters": 20,
        },
    )
    assert resp.status_code == 200
    doc = resp.json()
    assert doc["spent_usd"] <= 25_000_000.0 + 1e-3
    assert doc["buildings_retrofitted"] > 0
    assert doc["expected_lives_saved"] > 0.0
    assert doc["portfolio_bcr"] > 0.0
    assert len(doc["selected_clusters"]) > 0
    assert doc["geojson"]["type"] == "FeatureCollection"


def test_wave3_field_inspection_sqlite_and_bayesian_calibration(
    tmp_path: Path, monkeypatch: object
) -> None:
    import pytest

    mp = pytest.MonkeyPatch() if not hasattr(monkeypatch, "setattr") else monkeypatch
    db_file = tmp_path / "field_test.sqlite"
    mp.setattr("zemin.field_inspection.DEFAULT_FIELD_DB_PATH", db_file)  # type: ignore[attr-defined]

    samples = [
        ("BLD_101", "RED", 4, 0.12),
        ("BLD_102", "RED", 3, 0.14),
        ("BLD_103", "RED", 3, 0.10),
        ("BLD_104", "GREEN", 0, 0.08),
    ]
    for bid, tag, ds, pred in samples:
        r = client.post(
            "/api/v1/field/inspections",
            json={
                "region": "antakya",
                "building_id": bid,
                "atc20_tag": tag,
                "observed_ds": ds,
                "predicted_collapse_prob": pred,
                "notes": "Test ATC-20 entry",
            },
        )
        assert r.status_code == 200

    lst = client.get("/api/v1/field/inspections?region=antakya&limit=20")
    assert lst.status_code == 200
    assert lst.json()["count"] == 4

    cal = client.get("/api/v1/field/calibration?region=antakya")
    assert cal.status_code == 200
    cdoc = cal.json()
    assert cdoc["sample_size"] == 4
    assert cdoc["heavy_or_red_observed"] == 3
    assert cdoc["tag_counts"] == {"GREEN": 1, "YELLOW": 0, "RED": 3}
    assert 0.75 <= cdoc["recommended_kriging_multiplier"] <= 1.35
    assert cdoc["recommended_kriging_multiplier"] > 1.0


def test_wave3_city_multi_hazard_tsunami_and_ffe() -> None:
    _skip_if_prod_missing("istanbul")
    r_low = client.post(
        "/api/v1/city/multi-hazard",
        json={
            "region": "istanbul",
            "scenario_id": "default",
            "tsunami_runup_m": 2.0,
            "wind_speed_kmh": 10.0,
        },
    )
    r_high = client.post(
        "/api/v1/city/multi-hazard",
        json={
            "region": "istanbul",
            "scenario_id": "default",
            "tsunami_runup_m": 9.0,
            "wind_speed_kmh": 48.0,
        },
    )
    assert r_low.status_code == 200
    assert r_high.status_code == 200
    low_d = r_low.json()
    high_d = r_high.json()

    assert low_d["tsunami"]["inundated_buildings"] > 0
    assert high_d["tsunami"]["inundated_buildings"] > low_d["tsunami"]["inundated_buildings"]
    assert (
        high_d["fire_following_earthquake"]["hamada_spread_rate_m_min"]
        > low_d["fire_following_earthquake"]["hamada_spread_rate_m_min"]
    )


def test_wave3_realtime_webhook_and_postgis_sql_export(tmp_path: Path) -> None:
    _skip_if_prod_missing("antakya")
    wh = client.post(
        "/api/v1/realtime/ingest-event",
        json={
            "event_id": "RT_TEST_ANTAKYA_M65",
            "magnitude": 6.5,
            "lat": 36.20,
            "lon": 36.16,
            "depth_km": 10.0,
            "location_name": "Antakya Test Hook",
            "max_pga_g": 0.62,
            "max_mmi": 7.8,
            "severity": "Severe",
            "region": "antakya",
            "trigger_city_assess": True,
        },
    )
    assert wh.status_code == 200
    wh_doc = wh.json()
    assert wh_doc["status"] == "accepted"
    assert wh_doc["event"]["city_assessment"]["region"] == "antakya"

    ev_list = client.get("/api/v1/realtime/events?limit=10")
    assert ev_list.status_code == 200
    assert any(e["event_id"] == "RT_TEST_ANTAKYA_M65" for e in ev_list.json()["events"])

    sql_out = tmp_path / "antakya_postgis.sql"
    pg_meta = export_region_to_postgis_sql("antakya", sql_out, max_buildings=25)
    assert pg_meta["buildings_exported"] == 25
    assert pg_meta["facilities_exported"] > 0
    sql_txt = sql_out.read_text(encoding="utf-8")
    assert "INSERT INTO exposure.buildings" in sql_txt
    assert "INSERT INTO exposure.facilities" in sql_txt
    assert "ST_Multi(ST_GeomFromText(" in sql_txt
    assert "COMMIT;" in sql_txt


def test_wave3_region_ingest_validation() -> None:
    bad_slug = client.post(
        "/api/v1/city/regions/ingest",
        json={"region": "invalid region!"},
    )
    assert bad_slug.status_code == 400

    missing_bbox = client.post(
        "/api/v1/city/regions/ingest",
        json={"region": "adana"},
    )
    assert missing_bbox.status_code == 400
