"""Türkiye Bina Deprem Yönetmeliği (TBDY-2018) Response Spectrum Engine.

Implements TBDY-2018 Chapter 2 & Section 16.5 design spectral acceleration
formulations, full Table 2.1 (Fs) and Table 2.2 (F1) interpolation up to
Ss = 1.50 / S1 = 0.60, overstrength reduction Eq. (2.4) with parameter D,
ZF §16.5 flagging, and scenario code-exceedance ratio ρ_code = Sa(T1)/Sae(T1).
"""

from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import BaseModel

SiteClassType = Literal["ZA", "ZB", "ZC", "ZD", "ZE", "ZF"]

# TBDY-2018 Table 2.1 breakpoints for short-period map spectral acceleration Ss
_SS_BREAKS = np.array([0.25, 0.50, 0.75, 1.00, 1.25, 1.50], dtype=np.float64)
_FS_TABLE: dict[str, np.ndarray] = {
    "ZA": np.array([0.8, 0.8, 0.8, 0.8, 0.8, 0.8], dtype=np.float64),
    "ZB": np.array([0.9, 0.9, 0.9, 0.9, 0.9, 0.9], dtype=np.float64),
    "ZC": np.array([1.3, 1.3, 1.2, 1.2, 1.2, 1.2], dtype=np.float64),
    "ZD": np.array([1.6, 1.4, 1.2, 1.1, 1.0, 1.0], dtype=np.float64),
    "ZE": np.array([2.4, 1.7, 1.3, 1.1, 0.9, 0.8], dtype=np.float64),
}

# TBDY-2018 Table 2.2 breakpoints for 1-second map spectral acceleration S1
_S1_BREAKS = np.array([0.10, 0.20, 0.30, 0.40, 0.50, 0.60], dtype=np.float64)
_F1_TABLE: dict[str, np.ndarray] = {
    "ZA": np.array([0.8, 0.8, 0.8, 0.8, 0.8, 0.8], dtype=np.float64),
    "ZB": np.array([0.8, 0.8, 0.8, 0.8, 0.8, 0.8], dtype=np.float64),
    "ZC": np.array([1.5, 1.5, 1.5, 1.5, 1.5, 1.4], dtype=np.float64),
    "ZD": np.array([2.4, 2.2, 2.0, 1.9, 1.8, 1.7], dtype=np.float64),
    "ZE": np.array([4.2, 3.3, 2.8, 2.4, 2.2, 2.0], dtype=np.float64),
}


class SpectrumPoint(BaseModel):
    period_sec: float
    sa_e: float
    sa_r: float


class Tbdy2018SpectrumResponse(BaseModel):
    ss: float
    s1: float
    site_class: str
    fs: float
    f1: float
    sds: float
    sd1: float
    ta: float
    tb: float
    tl: float
    r_factor: float
    d_factor: float = 2.5
    i_factor: float
    requires_site_specific: bool = False
    building_period: float
    sa_elastic_demand: float
    sa_reduced_design: float
    base_shear_ratio: float
    scenario_exceedance_ratio: float | None = None
    points: list[SpectrumPoint]


def classify_tbdy_site_with_zf(
    vs30: float,
    lpi: float = 0.0,
    organic_or_soft_clay: bool = False,
) -> tuple[SiteClassType, bool]:
    """Classify TBDY-2018 Table 16.1 soil class including §16.5 ZF flagging."""
    if vs30 < 180.0 and (lpi > 15.0 or organic_or_soft_clay):
        return "ZF", True
    if vs30 > 1500.0:
        return "ZA", False
    if vs30 > 760.0:
        return "ZB", False
    if vs30 > 360.0:
        return "ZC", False
    if vs30 >= 180.0:
        return "ZD", False
    return "ZE", False


def get_tbdy_site_coefficients(
    site_class: SiteClassType,
    ss: float,
    s1: float,
) -> tuple[float, float]:
    """Calculate exact Fs and F1 site coefficients per TBDY-2018 Table 2.1 and Table 2.2.

    For Ss > 1.50 or S1 > 0.60, coefficients clamp at the upper table column (Ss=1.50 / S1=0.60)
    while raw Ss and S1 are multiplied afterward to form Sds and Sd1. For ZF (§16.5), ZE lower-bound
    screening factors are returned so downstream consumers must check `requires_site_specific`.
    """
    sc = site_class.upper()
    lookup_sc = "ZE" if sc == "ZF" else sc
    if lookup_sc not in _FS_TABLE:
        return 1.0, 1.0

    fs = float(np.interp(float(ss), _SS_BREAKS, _FS_TABLE[lookup_sc]))
    f1 = float(np.interp(float(s1), _S1_BREAKS, _F1_TABLE[lookup_sc]))
    return round(fs, 3), round(f1, 3)


def _elastic_sae(t: float, ta: float, tb: float, tl: float, sds: float, sd1: float) -> float:
    if t < ta:
        return (0.4 + 0.6 * (t / max(ta, 1e-6))) * sds
    if t <= tb:
        return sds
    if t <= tl:
        return sd1 / max(t, 1e-6)
    return (sd1 * tl) / max(t * t, 1e-6)


def _reduction_factor_ra(
    t: float,
    tb: float,
    r_factor: float,
    i_factor: float,
    d_factor: float,
) -> float:
    """TBDY-2018 Eq. (2.4) response reduction factor Ra(T) using overstrength D."""
    r_eff = r_factor / max(i_factor, 0.1)
    if t > tb or tb <= 0.0:
        return max(1.0, r_eff)
    d_eff = max(1.0, min(d_factor, r_eff))
    return max(1.0, d_eff + (r_eff - d_eff) * (t / tb))


def calculate_tbdy2018_spectrum(
    ss: float = 1.50,
    s1: float = 0.45,
    site_class: SiteClassType = "ZD",
    r_factor: float = 7.0,
    i_factor: float = 1.0,
    building_height_m: float = 24.0,
    structural_system: str = "rc_frame",
    d_factor: float | None = None,
    scenario_sa_t1: float | None = None,
) -> Tbdy2018SpectrumResponse:
    """Compute full TBDY-2018 design spectrum curve, building demand, and Eq. (2.4) Ra(T)."""
    sc_upper = site_class.upper()
    requires_site_specific = sc_upper == "ZF"
    fs, f1 = get_tbdy_site_coefficients(site_class, ss, s1)
    sds = ss * fs
    sd1 = s1 * f1

    ta = round(0.2 * (sd1 / sds), 3) if sds > 0 else 0.05
    tb = round((sd1 / sds), 3) if sds > 0 else 0.25
    tl = 6.0

    if d_factor is None:
        d_eff = 2.5 if structural_system in ("rc_frame", "steel_frame", "dual") else 2.0
    else:
        d_eff = float(d_factor)

    ct = (
        0.10
        if structural_system in ("rc_frame", "steel_frame")
        else (0.075 if structural_system == "dual" else 0.050)
    )
    t1 = round(ct * (max(1.0, building_height_m) ** 0.75), 3)

    periods: list[float] = [0.0, 0.05, 0.10]
    periods.extend([round(ta * 0.5, 3), round(ta, 3), round((ta + tb) * 0.5, 3), round(tb, 3)])
    p = 0.2
    while p <= 4.0:
        periods.append(round(p, 2))
        p += 0.1
    periods.append(t1)
    unique_periods = sorted(set(periods))

    points: list[SpectrumPoint] = []
    for t in unique_periods:
        sa_e = _elastic_sae(t, ta, tb, tl, sds, sd1)
        ra = _reduction_factor_ra(t, tb, r_factor, i_factor, d_eff)
        sa_r = sa_e / ra
        points.append(
            SpectrumPoint(
                period_sec=t,
                sa_e=round(sa_e, 4),
                sa_r=round(sa_r, 4),
            )
        )

    sa_e_demand = _elastic_sae(t1, ta, tb, tl, sds, sd1)
    ra_bld = _reduction_factor_ra(t1, tb, r_factor, i_factor, d_eff)
    sa_r_design = sa_e_demand / ra_bld
    min_base_shear = 0.04 * i_factor * sds
    base_shear_ratio = max(sa_r_design, min_base_shear)

    exceedance = (
        round(float(scenario_sa_t1) / max(sa_e_demand, 1e-6), 4)
        if scenario_sa_t1 is not None
        else None
    )

    return Tbdy2018SpectrumResponse(
        ss=round(ss, 3),
        s1=round(s1, 3),
        site_class=sc_upper,
        fs=fs,
        f1=f1,
        sds=round(sds, 3),
        sd1=round(sd1, 3),
        ta=round(ta, 3),
        tb=round(tb, 3),
        tl=round(tl, 1),
        r_factor=r_factor,
        d_factor=round(d_eff, 2),
        i_factor=i_factor,
        requires_site_specific=requires_site_specific,
        building_period=t1,
        sa_elastic_demand=round(sa_e_demand, 4),
        sa_reduced_design=round(sa_r_design, 4),
        base_shear_ratio=round(base_shear_ratio, 4),
        scenario_exceedance_ratio=exceedance,
        points=points,
    )
