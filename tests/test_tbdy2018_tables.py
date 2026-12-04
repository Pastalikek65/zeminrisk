"""Verification of TBDY-2018 Table 2.1, Table 2.2, ZF §16.5 flagging, and Eq. (2.4) Ra(T)."""

from __future__ import annotations

import json

import pytest
import zemin_core  # type: ignore[import-not-found]
from zemin.spectrum import (
    SiteClassType,
    calculate_tbdy2018_spectrum,
    classify_tbdy_site_with_zf,
    get_tbdy_site_coefficients,
)

VS30_REPRESENTATIVES: list[tuple[SiteClassType, float]] = [
    ("ZA", 1600.0),
    ("ZB", 900.0),
    ("ZC", 500.0),
    ("ZD", 250.0),
    ("ZE", 150.0),
]

SS_BREAKS = [0.25, 0.50, 0.75, 1.00, 1.25, 1.50]
S1_BREAKS = [0.10, 0.20, 0.30, 0.40, 0.50, 0.60]


def test_tbdy2018_table21_22_rust_python_exact_agreement() -> None:
    """Rust calc_tbdy2018_spectrum matches Python Table 2.1 Fs and Table 2.2 F1 across classes."""
    for site_class, vs30 in VS30_REPRESENTATIVES:
        for ss in SS_BREAKS:
            for s1 in S1_BREAKS:
                py_fs, py_f1 = get_tbdy_site_coefficients(site_class, ss, s1)
                rust_spec = json.loads(zemin_core.calc_tbdy2018_spectrum(ss, s1, vs30))
                assert rust_spec["site_class"] == site_class
                assert rust_spec["fs"] == pytest.approx(py_fs, abs=1e-6)
                assert rust_spec["f1"] == pytest.approx(py_f1, abs=1e-6)
                assert rust_spec["requires_site_specific"] is False

    # Upper-breakpoint & clamping checks (ZE at S1=0.60 -> 2.0, ZD at Ss=1.00 -> 1.1)
    ze_high = json.loads(zemin_core.calc_tbdy2018_spectrum(1.75, 0.80, 150.0))
    assert ze_high["site_class"] == "ZE"
    assert ze_high["fs"] == pytest.approx(0.8, abs=1e-6)
    assert ze_high["f1"] == pytest.approx(2.0, abs=1e-6)
    assert ze_high["sds"] == pytest.approx(1.75 * 0.8, abs=1e-6)
    assert ze_high["sd1"] == pytest.approx(0.80 * 2.0, abs=1e-6)

    zd_100 = json.loads(zemin_core.calc_tbdy2018_spectrum(1.00, 0.40, 250.0))
    assert zd_100["fs"] == pytest.approx(1.1, abs=1e-6)
    assert zd_100["f1"] == pytest.approx(1.9, abs=1e-6)


def test_tbdy2018_zf_section165_flagging() -> None:
    """High LPI or organic/soft clay with Vs30 < 180 m/s triggers ZF §16.5 site-specific flag."""
    assert classify_tbdy_site_with_zf(150.0, lpi=20.0) == ("ZF", True)
    assert classify_tbdy_site_with_zf(150.0, organic_or_soft_clay=True) == ("ZF", True)
    assert classify_tbdy_site_with_zf(150.0, lpi=5.0) == ("ZE", False)

    rust_zf_lpi = json.loads(zemin_core.calc_tbdy2018_spectrum(1.2, 0.4, 150.0, lpi=20.0))
    assert rust_zf_lpi["site_class"] == "ZF"
    assert rust_zf_lpi["zf_hazard"] is True
    assert rust_zf_lpi["requires_site_specific"] is True

    rust_zf_org = json.loads(
        zemin_core.calc_tbdy2018_spectrum(1.2, 0.4, 150.0, organic_or_soft_clay=True)
    )
    assert rust_zf_org["site_class"] == "ZF"
    assert rust_zf_org["zf_hazard"] is True
    assert rust_zf_org["requires_site_specific"] is True

    py_zf = calculate_tbdy2018_spectrum(ss=1.2, s1=0.4, site_class="ZF")
    assert py_zf.requires_site_specific is True


def test_tbdy2018_eq24_reduction_factor_ra_and_spectrum_branches() -> None:
    """Verify TBDY-2018 Eq. (2.4) Ra(T) piecewise linear ramp, R/I plateau, and Sar = Sae / Ra."""
    periods = [0.0, 0.05, 0.15, 0.30, 0.60, 1.50, 6.50]
    spec = json.loads(
        zemin_core.calc_tbdy2018_spectrum(
            1.40,
            0.50,
            250.0,
            periods=periods,
            r=8.0,
            i=1.0,
            d=3.0,
        )
    )
    tb = float(spec["tb"])
    ra_vals: list[float] = spec["ra"]
    sae_vals: list[float] = spec["sae_g"]
    sar_vals: list[float] = spec["sar_g"]

    assert ra_vals[0] == pytest.approx(3.0, abs=1e-6)  # T = 0 -> D
    assert ra_vals == sorted(ra_vals)  # monotonically non-decreasing

    for t, ra, sae, sar in zip(periods, ra_vals, sae_vals, sar_vals, strict=True):
        if t > tb:
            assert ra == pytest.approx(8.0, abs=1e-6)
        assert sar == pytest.approx(sae / ra, rel=1e-9)

    # Importance factor I=1.5 reduces R_eff = R/I = 8.0 / 1.5
    spec_imp = json.loads(
        zemin_core.calc_tbdy2018_spectrum(1.40, 0.50, 250.0, periods=[2.0], r=8.0, i=1.5, d=3.0)
    )
    assert spec_imp["ra"][0] == pytest.approx(8.0 / 1.5, abs=1e-6)
