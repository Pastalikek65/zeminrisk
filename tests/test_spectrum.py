"""Unit tests for TBDY-2018 response spectrum calculations."""

import pytest
from zemin.spectrum import calculate_tbdy2018_spectrum, get_tbdy_site_coefficients


def test_site_coefficients_za_zb():
    fs_za, f1_za = get_tbdy_site_coefficients("ZA", 1.5, 0.5)
    assert fs_za == 0.8
    assert f1_za == 0.8

    fs_zb, f1_zb = get_tbdy_site_coefficients("ZB", 1.5, 0.5)
    assert fs_zb == 0.9
    assert f1_zb == 0.8


def test_site_coefficients_zd_interpolation():
    # Intermediate Ss between 0.25 and 1.25
    fs_zd, f1_zd = get_tbdy_site_coefficients("ZD", 0.75, 0.30)
    assert 1.0 <= fs_zd <= 1.6
    assert 1.7 <= f1_zd <= 2.4


def test_calculate_tbdy2018_spectrum_plateau():
    resp = calculate_tbdy2018_spectrum(
        ss=1.50,
        s1=0.45,
        site_class="ZD",
        r_factor=7.0,
        i_factor=1.0,
        building_height_m=24.0,
    )
    assert resp.sds > 0.0
    assert resp.sd1 > 0.0
    assert resp.ta < resp.tb
    assert resp.tl == 6.0
    assert resp.building_period > 0.0
    assert resp.sa_elastic_demand > 0.0
    assert resp.sa_reduced_design > 0.0
    assert resp.base_shear_ratio >= 0.04 * resp.sds
    assert len(resp.points) > 10

    # Test plateau values
    plateau_points = [p for p in resp.points if resp.ta <= p.period_sec <= resp.tb]
    for p in plateau_points:
        assert pytest.approx(p.sa_e, rel=1e-3) == resp.sds

