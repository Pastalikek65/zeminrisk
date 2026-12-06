"""End-to-end verification tests for ZeminRisk Real-Data MVP integration."""

from __future__ import annotations

import json

import numpy as np
import pytest
from fastapi.testclient import TestClient
from zemin.api import app
from zemin.assimilation import load_real_strong_motion_stations
from zemin.site_characterization import REAL_DATA_DIR, get_site_lookup

client = TestClient(app)

pytestmark = pytest.mark.skipif(
    not (REAL_DATA_DIR / "antakya_dem_30m.tif").exists(),
    reason="Real data lakehouse artifacts absent in clean checkout",
)


def test_real_data_lakehouse_artifacts_present() -> None:
    """All authoritative Copernicus, Sentinel-1A, USGS/AFAD, GEM, and OSM artifacts exist."""
    expected_files = [
        "manifest.json",
        "antakya_dem_30m.tif",
        "antakya_vs30_30m.tif",
        "istanbul_dem_30m.tif",
        "istanbul_vs30_30m.tif",
        "usgs_2023_stations.parquet",
        "usgs_2023_ruptures.json",
        "antakya_sentinel1_dpm_2023.tif",
        "sentinel1_stac_metadata.json",
        "turkey_active_faults.parquet",
        "turkey_active_faults.geojson",
        "antakya_buildings_osm.parquet",
        "antakya_roads_osm.json",
        "antakya_facilities_osm.parquet",
        "istanbul_buildings_osm.parquet",
        "istanbul_roads_osm.json",
        "istanbul_facilities_osm.parquet",
    ]
    for fname in expected_files:
        path = REAL_DATA_DIR / fname
        assert path.exists(), f"Missing ingested artifact: {fname}"
        assert path.stat().st_size > 0, f"Empty ingested artifact: {fname}"

    # afad_live_cache.json is an ephemeral gitignored live-feed snapshot cache;
    # validate its structure when populated locally without requiring it in clean CI checkouts.
    live_cache = REAL_DATA_DIR / "afad_live_cache.json"
    if live_cache.exists():
        assert live_cache.stat().st_size > 0, "Empty live cache artifact: afad_live_cache.json"
        with open(live_cache, encoding="utf-8") as f:
            cache_payload = json.load(f)
        assert isinstance(cache_payload.get("events"), list)

    with open(REAL_DATA_DIR / "manifest.json", encoding="utf-8") as f:
        manifest = json.load(f)
    assert manifest["datasets"]["osm_urban_twins"]["antakya"]["buildings"] >= 5000
    assert manifest["datasets"]["osm_urban_twins"]["istanbul"]["buildings"] >= 1000


def test_copernicus_dem_and_vs30_valley_vs_ridge_contrast() -> None:
    """Copernicus 30m DEM separates low soft Asi alluvium from steep Habib-i Neccar limestone."""
    lookup = get_site_lookup()
    lons = np.array([36.158, 36.178], dtype=np.float64)
    lats = np.array([36.202, 36.202], dtype=np.float64)
    elev, vs30 = lookup.sample_points(lons, lats)

    # Index 0: Asi Valley floor; Index 1: Habib-i Neccar mountain ridge
    assert elev[0] < 110.0, f"Asi valley elevation unexpectedly high: {elev[0]}"
    assert vs30[0] < 300.0, f"Asi valley Vs30 unexpectedly stiff: {vs30[0]}"
    assert elev[1] > 220.0, f"Habib-i Neccar ridge elevation unexpectedly low: {elev[1]}"
    assert vs30[1] > 500.0, f"Habib-i Neccar Vs30 unexpectedly soft: {vs30[1]}"


def test_real_strong_motion_stations_percent_g_conversion() -> None:
    """Verify USGS ShakeMap stationlist %g -> g conversion across >= 200 Pazarcik stations."""
    stations = load_real_strong_motion_stations("pazarcik")
    assert len(stations) >= 200
    pgas = [s.pga_recorded_g for s in stations]
    assert min(pgas) >= 0.0005
    assert max(pgas) <= 3.0, f"PGA exceeded physical 3.0g bound (possible %g bug): {max(pgas)}"

    tk2708 = next((s for s in stations if "2708" in s.code), None)
    assert tk2708 is not None
    assert 1.2 < tk2708.pga_recorded_g < 2.2


def test_shakemap_pazarcik_kriging_and_marmara_rupture() -> None:
    """Pazarcik ShakeMap assimilates real stations; Marmara Mw 7.5 centers hazard in Marmara."""
    res_paz = client.post(
        "/api/v1/shakemap/simulate",
        json={
            "magnitude": 7.8,
            "depth_km": 8.6,
            "epicenter_lat": 37.288,
            "epicenter_lon": 37.043,
            "fault_mechanism": "strike-slip",
            "grid_resolution": 25,
            "assimilate_stations": True,
        },
    )
    assert res_paz.status_code == 200
    paz_data = res_paz.json()
    assert paz_data["metadata"]["stations_assimilated"] >= 200
    assert "kriging" in paz_data["metadata"]["engine"]
    assert paz_data["metadata"]["max_pga_g"] > 0.8

    res_mar = client.post(
        "/api/v1/shakemap/simulate",
        json={
            "magnitude": 7.5,
            "depth_km": 10.0,
            "epicenter_lat": 40.850,
            "epicenter_lon": 28.320,
            "fault_mechanism": "strike-slip",
            "grid_resolution": 25,
        },
    )
    assert res_mar.status_code == 200
    mar_data = res_mar.json()
    # Under exact OpenQuake ASB14, a 25x25 offshore Marmara grid yields ~0.38g peak
    assert mar_data["metadata"]["max_pga_g"] > 0.30
    assert mar_data["metadata"]["points_exported"] > 50


def test_gem_turkey_active_faults_endpoint() -> None:
    """GEM/EMME Turkey catalog returns >= 400 real LineString fault segments."""
    res = client.get("/api/v1/faults/mta-active?limit=500")
    assert res.status_code == 200
    data = res.json()
    assert len(data["features"]) >= 400
    assert data["features"][0]["geometry"]["type"] == "LineString"


def test_real_sentinel1_dpm_and_stac_scenes() -> None:
    """Antakya Mw 7.8 InSAR DPM uses real ESA Sentinel-1A raster and STAC metadata."""
    res_dpm = client.post(
        "/api/v1/insar/simulate-dpm",
        json={
            "min_lon": 36.12,
            "min_lat": 36.17,
            "max_lon": 36.20,
            "max_lat": 36.24,
            "epicenter_lon": 37.043,
            "epicenter_lat": 37.288,
            "magnitude": 7.8,
            "resolution": 30,
        },
    )
    assert res_dpm.status_code == 200
    dpm_data = res_dpm.json()
    assert "ESA Sentinel-1A" in dpm_data["data_source"]
    assert len(dpm_data["geojson"]["features"]) > 50

    res_stac = client.get("/api/v1/insar/stac-scenes")
    assert res_stac.status_code == 200
    stac_data = res_stac.json()
    assert len(stac_data["stac_scenes"]) >= 4


def test_real_osm_building_damage_antakya_and_istanbul() -> None:
    """Real OSM building assessments work in both Antakya and Istanbul with Copernicus Vs30."""
    for region in ("antakya", "istanbul"):
        res = client.post(
            "/api/v1/damage/real-buildings",
            json={
                "region": region,
                "pga_g": 1.05,
                "max_buildings": 120,
                "include_insar": True,
            },
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload["summary"]["total_buildings"] == 120
        assert payload["summary"]["collapsed_buildings"] > 0
        first = payload["geojson"]["features"][0]["properties"]
        assert str(first["building_id"]).startswith("OSM_")
        assert float(first["footprint_area_m2"]) > 25.0
        assert 140.0 <= float(first["vs30_ms"]) <= 1200.0


def test_real_osm_evacuation_routing_and_debris_clearance() -> None:
    """Evacuation route follows real OSM street vertices and improves when debris is cleared."""
    base_payload = {
        "origin_lon": 36.154,
        "origin_lat": 36.211,
        "dest_lon": 36.148,
        "dest_lat": 36.215,
        "pga_g": 1.05,
        "region": "antakya",
        "num_realizations": 60,
    }
    res_blocked = client.post(
        "/api/v1/routing/evacuate",
        json={**base_payload, "debris_cleared": False},
    )
    res_cleared = client.post(
        "/api/v1/routing/evacuate",
        json={**base_payload, "debris_cleared": True},
    )
    assert res_blocked.status_code == 200
    assert res_cleared.status_code == 200

    blocked = res_blocked.json()
    cleared = res_cleared.json()
    assert blocked["vertex_count"] >= 6
    assert len(blocked["traversed_streets"]) >= 1
    assert blocked["route_geojson"]["geometry"]["type"] == "LineString"
    assert cleared["ambulance_minutes"] <= blocked["ambulance_minutes"]
    assert cleared["blocked_streets_count"] == 0


def test_copernicus_dem_transect_and_provenance_endpoints() -> None:
    """Transect endpoint returns 60 real Copernicus DEM samples and provenance reports counts."""
    res_tr = client.post("/api/v1/geotech/transect", json={"num_points": 60, "pga_g": 1.05})
    assert res_tr.status_code == 200
    tr = res_tr.json()
    assert len(tr["points"]) == 60
    assert tr["max_elev_m"] > 200.0
    assert tr["min_elev_m"] < 105.0

    res_prov = client.get("/api/v1/data/provenance")
    assert res_prov.status_code == 200
    prov = res_prov.json()
    assert prov["status"] == "real_data_active"
    assert prov["summary"]["osm_buildings_total"] >= 10000
    assert prov["summary"]["strong_motion_stations_total"] >= 300
    assert prov["summary"]["active_fault_segments"] >= 400
