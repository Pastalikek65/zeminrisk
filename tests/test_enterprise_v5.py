"""Tests for Enterprise v5: SHM Sensors, 3D Stratigraphy, Shelter Allocation, and USAR GeoJSON."""

from __future__ import annotations

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.shelter_allocation import solve_shelter_allocation
from zemin.shm_sensors import (
    get_shm_network_summary,
    get_shm_stations,
    get_shm_telemetry_detail,
)
from zemin.stratigraphy import (
    get_fence_diagram_transect,
    interpolate_subsurface_profile,
)
from zemin.usar_command import get_usar_geojson


def test_shm_sensor_network_and_physics() -> None:
    """Test SHM stations response under severe seismic shaking."""
    stations = get_shm_stations(pga_g=1.20)
    assert len(stations) >= 8

    # Base-isolated structure test (MKÜ Hospital)
    isolated = next(s for s in stations if s.station_id == "SHM-01")
    assert isolated.safety_tag == "GREEN_TAG"
    assert isolated.roof_amplification_factor < 1.0
    assert not isolated.requires_evacuation

    # Non-isolated tall frame under high PGA (Cebrail Kuleleri)
    cebrail = next(s for s in stations if s.station_id == "SHM-06")
    assert cebrail.safety_tag in ["YELLOW_TAG", "RED_TAG"]
    assert cebrail.frequency_drop_pct > 15.0
    assert cebrail.stiffness_retention_pct < 100.0

    # Summary metrics
    summary = get_shm_network_summary(pga_g=1.20)
    assert summary.total_instrumented_structures == len(stations)
    tag_sum = summary.green_tag_count + summary.yellow_tag_count + summary.red_tag_count
    assert tag_sum == len(stations)
    assert summary.highest_pfa_value_g > 0.5


def test_shm_telemetry_and_fft() -> None:
    """Test time-series acceleration records and FFT spectrum synthesis."""
    telemetry = get_shm_telemetry_detail("SHM-02", pga_g=1.05)
    assert len(telemetry.waveform) == 100
    assert len(telemetry.fft_spectrum) == 60
    assert len(telemetry.engineering_notes) >= 4

    # Check peak PSD values
    max_psd = max(p.baseline_psd for p in telemetry.fft_spectrum)
    assert max_psd > 1.0


def test_3d_stratigraphy_and_basin_resonance() -> None:
    """Test geotechnical layer interpolation and quarter-wavelength resonance period."""
    # Deep basin alluvium test (Cebrail / Odabaşı)
    basin_profile = interpolate_subsurface_profile(lat=36.205, lon=36.155)
    assert basin_profile.bedrock_depth_m >= 25.0
    assert basin_profile.tbdy_soil_class in ["ZD", "ZE"]
    assert basin_profile.site_resonance_period_t0_sec >= 0.5
    assert len(basin_profile.layers) == 5
    assert len(basin_profile.double_resonance_critical_floors) > 0

    # Mountain front shallow bedrock test (Habib-i Neccar)
    mountain_profile = interpolate_subsurface_profile(lat=36.206, lon=36.168)
    assert mountain_profile.bedrock_depth_m < basin_profile.bedrock_depth_m
    assert mountain_profile.average_vs_alluvium_ms > basin_profile.average_vs_alluvium_ms

    # 3D Fence Diagram test
    fence = get_fence_diagram_transect()
    assert fence.total_length_m > 1000.0
    assert len(fence.stations) >= 5
    assert len(fence.engineering_insights) >= 3


def test_shelter_allocation_optimizer() -> None:
    """Test multi-criteria capacitated shelter allocation algorithm."""
    plan = solve_shelter_allocation(pga_g=1.05)
    assert plan.total_displaced_population > 20000
    assert plan.total_camp_capacity >= 80000
    assert len(plan.camps) == 5
    assert len(plan.assignments) >= 5
    assert plan.daily_potable_water_liters_needed == plan.total_displaced_population * 15
    assert plan.daily_food_rations_needed == plan.total_displaced_population * 3

    # Check that each camp respects capacity constraint
    for camp in plan.camps:
        assert camp.current_assigned_people <= camp.total_capacity_people
        assert 0.0 <= camp.occupancy_pct <= 100.0


def test_usar_spatial_geojson() -> None:
    """Test USAR GeoJSON generation for 3D map rendering."""
    geojson = get_usar_geojson(pga_g=1.05)
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) >= 6

    # Verify types of features
    types = {f["properties"]["type"] for f in geojson["features"]}
    assert "SECTOR_HQ" in types
    assert "ACOUSTIC_SIGNAL" in types


def test_api_endpoints_http_contract() -> None:
    """Test HTTP API contract, status codes, and 404/400 validation."""
    client = TestClient(app)

    # 1. SHM Telemetry 404 on invalid ID
    res_404 = client.get("/api/v1/shm/telemetry/INVALID_STATION_ID")
    assert res_404.status_code == 404

    # 2. SHM Telemetry 200 on valid ID
    res_200 = client.get("/api/v1/shm/telemetry/SHM-01")
    assert res_200.status_code == 200
    data_shm = res_200.json()
    assert data_shm["station"]["station_id"] == "SHM-01"
    assert len(data_shm["waveform"]) == 100

    # 3. SHM Stations GeoJSON endpoint
    res_shm_geo = client.get("/api/v1/shm/stations-geojson?pga_g=1.05")
    assert res_shm_geo.status_code == 200
    shm_geo = res_shm_geo.json()
    assert shm_geo["type"] == "FeatureCollection"
    assert len(shm_geo["features"]) >= 8

    # 4. Stratigraphy out-of-bounds coordinate returns 400
    res_strat_oob = client.get("/api/v1/geotech/stratigraphy/profile?lat=35.0&lon=35.0")
    assert res_strat_oob.status_code == 400

    # 5. Stratigraphy valid coordinate returns 200
    res_strat_ok = client.get("/api/v1/geotech/stratigraphy/profile?lat=36.205&lon=36.155")
    assert res_strat_ok.status_code == 200
    strat_data = res_strat_ok.json()
    assert strat_data["tbdy_soil_class"] in ["ZD", "ZE"]

    # 6. Shelter optimization returns 200
    res_shelter = client.get("/api/v1/shelter/optimization?pga_g=1.05")
    assert res_shelter.status_code == 200

    # 7. USAR GeoJSON returns 200
    res_usar = client.get("/api/v1/sar/incident-geojson?pga_g=1.05")
    assert res_usar.status_code == 200
    assert res_usar.json()["type"] == "FeatureCollection"
