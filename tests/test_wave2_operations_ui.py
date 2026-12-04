"""Wave 2 tests: Modül A-E overlays, panel views, offline DEM tiles, and Istanbul boreholes."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.ops_pipeline import PROD_DATA_DIR

client = TestClient(app)


def test_ops_layers_and_panels_real_antakya() -> None:
    if not (PROD_DATA_DIR / "antakya_buildings.parquet").exists():
        return

    for layer in ("road_blockage", "isolated_zones", "sar_sectors", "shelters"):
        r = client.get(f"/api/v1/city/operations/antakya/layers/{layer}?magnitude=7.8")
        assert r.status_code == 200, f"layer {layer} failed: {r.text}"
        fc = r.json()
        assert fc["type"] == "FeatureCollection"
        assert fc["metadata"]["region"] == "antakya"
        assert fc["metadata"]["layer"] == layer
        assert isinstance(fc["features"], list)
        if layer in ("sar_sectors", "shelters", "road_blockage"):
            assert len(fc["features"]) > 0

    bad_layer = client.get("/api/v1/city/operations/antakya/layers/invalid_layer")
    assert bad_layer.status_code == 400

    # Shelter panel (Modül C)
    sh = client.get("/api/v1/city/operations/antakya/panel/shelter?magnitude=7.8")
    assert sh.status_code == 200
    sh_data = sh.json()
    assert sh_data["total_camp_capacity"] > 0
    assert len(sh_data["camps"]) > 0
    assert len(sh_data["assignments"]) > 0

    # USAR panel (Modül D)
    us = client.get("/api/v1/city/operations/antakya/panel/usar?magnitude=7.8")
    assert us.status_code == 200
    us_data = us.json()
    assert len(us_data["sectors"]) > 0
    assert len(us_data["squads"]) > 0
    assert us_data["executive_kpis"]["total_heavy_cranes_deployed"] > 0

    # Debris logistics panel (Modül A)
    db = client.get("/api/v1/city/operations/antakya/panel/debris?magnitude=7.8")
    assert db.status_code == 200
    db_data = db.json()
    assert db_data["total_debris_m3"] > 0
    assert db_data["fleet_totals_30d"]["dump_trucks_15m3"] > 0
    assert len(db_data["disposal_facilities"]) == 4

    # Executive SitRep panel (Modül A-E)
    ex = client.get("/api/v1/city/operations/antakya/panel/executive?magnitude=7.8")
    assert ex.status_code == 200
    ex_data = ex.json()
    assert ex_data["total_buildings_analyzed"] == 127_494
    assert ex_data["debris_volume_m3"] > 0
    assert ex_data["direct_economic_loss_try"] > 0
    assert len(ex_data["sar_priority_zones"]) > 0

    bad_panel = client.get("/api/v1/city/operations/antakya/panel/unknown")
    assert bad_panel.status_code == 400


def test_local_dem_terrarium_tiles() -> None:
    if (PROD_DATA_DIR / "antakya_dem_30m.tif").exists():
        # Antakya center (lon 36.16, lat 36.20) at Z12 -> x=2459, y=1606
        r_ant = client.get("/api/v1/tiles/dem/antakya/12/2459/1606.png")
        assert r_ant.status_code == 200
        assert r_ant.headers["content-type"].startswith("image/png")
        assert r_ant.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(r_ant.content) > 500

    if (PROD_DATA_DIR / "istanbul_dem_30m.tif").exists():
        # Istanbul Bakirkoy (lon 28.88, lat 40.98) at Z12 -> x=2377, y=1535
        r_ist = client.get("/api/v1/tiles/dem/istanbul/12/2377/1535.png")
        assert r_ist.status_code == 200
        assert r_ist.headers["content-type"].startswith("image/png")
        assert r_ist.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(r_ist.content) > 500

    r_missing = client.get("/api/v1/tiles/dem/nonexistent_city/12/0/0.png")
    assert r_missing.status_code == 404


def test_istanbul_and_antakya_boreholes_endpoint() -> None:
    r_ist = client.get("/api/v1/geotech/boreholes?current_pga_g=0.75&region=istanbul")
    assert r_ist.status_code == 200
    fc_ist = r_ist.json()
    assert fc_ist["metadata"]["region"] == "istanbul"
    assert len(fc_ist["features"]) == 6
    for feat in fc_ist["features"]:
        lon, lat = feat["geometry"]["coordinates"]
        assert 28.5 <= lon <= 29.5
        assert 40.7 <= lat <= 41.2
        assert feat["properties"]["borehole_id"].startswith("IST-")

    r_detail = client.get("/api/v1/geotech/borehole/IST-01?current_pga_g=0.75")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["id"] == "IST-01"
    assert len(detail["layers"]) >= 4

    # Backward compatibility: default region remains Antakya SK-01..06
    r_ant = client.get("/api/v1/geotech/boreholes?current_pga_g=1.05")
    assert r_ant.status_code == 200
    ids = {f["properties"]["borehole_id"] for f in r_ant.json()["features"]}
    assert "SK-01" in ids


def test_tauri_capability_file_present() -> None:
    repo_root = Path(os.path.dirname(os.path.dirname(__file__)))
    cap_path = repo_root / "crates" / "zemin-desktop" / "capabilities" / "default.json"
    assert cap_path.exists()
