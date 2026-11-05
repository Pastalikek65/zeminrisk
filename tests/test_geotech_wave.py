"""Unit tests for geotechnical borehole stratigraphy and 4D wave propagation."""

from fastapi.testclient import TestClient
from zemin.api import app
from zemin.boreholes import (
    compute_layer_fs_liq,
    generate_boreholes,
    get_boreholes_geojson,
)
from zemin.wave_propagation import (
    compute_wave_propagation_state,
    generate_synthetic_station_waveform,
)

client = TestClient(app)


def test_compute_layer_fs_liq():
    # Non-liquefiable bedrock or unsaturated soil
    fs_rock = compute_layer_fs_liq(depth_m=20.0, spt_n60=50, is_saturated=False, soil_symbol="ROCK")
    assert fs_rock >= 3.0

    # Highly liquefiable loose saturated sand under 1.2g PGA
    fs_sand = compute_layer_fs_liq(
        depth_m=8.0, spt_n60=4, is_saturated=True, soil_symbol="SP", pga_g=1.2, magnitude=7.8
    )
    assert fs_sand < 1.0


def test_boreholes_generation_and_lpi():
    bhs = generate_boreholes(pga_g=1.05)
    assert len(bhs) == 6

    # SK-01 in Asi floodplain should have high liquefaction and site class ZD or ZE
    sk01 = next(b for b in bhs if b.id == "SK-01")
    assert sk01.tbdy_site_class in ("ZD", "ZE")
    assert sk01.lpi_score > 5.0
    assert len(sk01.layers) == 5

    # SK-05 on Habib-i Neccar mountain ridge should have high Vs30 (> 700) and rock
    sk05 = next(b for b in bhs if b.id == "SK-05")
    assert sk05.tbdy_site_class in ("ZA", "ZB", "ZC")
    assert sk05.lpi_score == 0.0


def test_boreholes_geojson():
    geojson = get_boreholes_geojson(pga_g=1.05)
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) == 6
    assert "borehole_id" in geojson["features"][0]["properties"]


def test_synthetic_station_waveform():
    trace = generate_synthetic_station_waveform(duration_sec=90.0, dt=0.5, pga_g=1.05)
    assert len(trace) > 100

    # Max acceleration near PGA in Gal (~1.05 * 981 ~ 1030 Gal)
    max_acc = max(abs(s.accel_gal) for s in trace)
    assert max_acc > 500.0


def test_wave_propagation_kinematics():
    # At t = 20s
    state_20 = compute_wave_propagation_state(elapsed_time_sec=20.0, pga_g=1.05)
    assert state_20.elapsed_time_sec == 20.0
    assert state_20.rupture_length_km > 50.0
    assert len(state_20.wavefronts) == 3

    # Check P-wave radius is larger than S-wave radius
    r_p = next(w.radius_km for w in state_20.wavefronts if "P-Wave" in w.wave_type)
    r_s = next(w.radius_km for w in state_20.wavefronts if "S-Wave" in w.wave_type)
    assert r_p > r_s


def test_api_boreholes_and_wave_endpoints():
    # 1. Boreholes collection
    resp_bhs = client.get("/api/v1/geotech/boreholes?current_pga_g=1.10")
    assert resp_bhs.status_code == 200
    bhs_json = resp_bhs.json()
    assert bhs_json["type"] == "FeatureCollection"

    # 2. Single borehole detail
    resp_bh = client.get("/api/v1/geotech/borehole/SK-01?current_pga_g=1.10")
    assert resp_bh.status_code == 200
    bh_json = resp_bh.json()
    assert bh_json["id"] == "SK-01"
    assert len(bh_json["layers"]) > 0

    # 3. Wavefront simulation
    resp_wave = client.post(
        "/api/v1/simulation/wavefront",
        json={"elapsed_time_sec": 35.0, "pga_g": 1.15},
    )
    assert resp_wave.status_code == 200
    wave_json = resp_wave.json()
    assert wave_json["elapsed_time_sec"] == 35.0
    assert "wavefronts" in wave_json
    assert "instantaneous_station_accel_gal" in wave_json
