"""Türkiye Bina Deprem Yönetmeliği (TBDY-2018) Response Spectrum Engine.

Implements TBDY-2018 Chapter 2 design spectral acceleration formulations,
site coefficients, corner periods, and base shear calculations.
"""

from typing import Literal

from pydantic import BaseModel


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
    i_factor: float
    building_period: float
    sa_elastic_demand: float
    sa_reduced_design: float
    base_shear_ratio: float
    points: list[SpectrumPoint]


def get_tbdy_site_coefficients(
    site_class: Literal["ZA", "ZB", "ZC", "ZD", "ZE"],
    ss: float,
    s1: float,
) -> tuple[float, float]:
    """Calculate Fs and F1 site coefficients according to TBDY-2018 Table 2.1 and Table 2.2."""
    sc = site_class.upper()
    if sc == "ZA":
        return 0.8, 0.8
    if sc == "ZB":
        return 0.9, 0.8

    if sc == "ZC":
        if ss <= 0.25:
            fs = 1.3
        elif ss >= 1.25:
            fs = 1.2
        else:
            fs = 1.3 - (ss - 0.25) / (1.25 - 0.25) * (1.3 - 1.2)

        if s1 <= 0.10:
            f1 = 1.5
        elif s1 >= 0.50:
            f1 = 1.4
        else:
            f1 = 1.5 - (s1 - 0.10) / (0.50 - 0.10) * (1.5 - 1.4)
        return round(fs, 3), round(f1, 3)

    if sc == "ZD":
        if ss <= 0.25:
            fs = 1.6
        elif ss >= 1.25:
            fs = 1.0
        else:
            fs = 1.6 - (ss - 0.25) / (1.25 - 0.25) * (1.6 - 1.0)

        if s1 <= 0.10:
            f1 = 2.4
        elif s1 >= 0.50:
            f1 = 1.7
        else:
            f1 = 2.4 - (s1 - 0.10) / (0.50 - 0.10) * (2.4 - 1.7)
        return round(fs, 3), round(f1, 3)

    if sc == "ZE":
        if ss <= 0.25:
            fs = 2.4
        elif ss >= 1.25:
            fs = 0.8
        else:
            fs = 2.4 - (ss - 0.25) / (1.25 - 0.25) * (2.4 - 0.8)

        if s1 <= 0.10:
            f1 = 4.2
        elif s1 >= 0.50:
            f1 = 2.4
        else:
            f1 = 4.2 - (s1 - 0.10) / (0.50 - 0.10) * (4.2 - 2.4)
        return round(fs, 3), round(f1, 3)

    return 1.0, 1.0


def calculate_tbdy2018_spectrum(
    ss: float = 1.50,
    s1: float = 0.45,
    site_class: Literal["ZA", "ZB", "ZC", "ZD", "ZE"] = "ZD",
    r_factor: float = 7.0,
    i_factor: float = 1.0,
    building_height_m: float = 24.0,
    structural_system: str = "rc_frame",
) -> Tbdy2018SpectrumResponse:
    """Compute complete TBDY-2018 design spectrum curve and building demand."""
    fs, f1 = get_tbdy_site_coefficients(site_class, ss, s1)
    sds = ss * fs
    sd1 = s1 * f1

    ta = round(0.2 * (sd1 / sds), 3) if sds > 0 else 0.05
    tb = round((sd1 / sds), 3) if sds > 0 else 0.25
    tl = 6.0

    ct = 0.075 if structural_system in ("rc_frame", "steel_frame") else 0.050
    t1 = round(ct * (building_height_m**0.75), 3)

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
        if t < ta:
            sa_e = (0.4 + 0.6 * (t / ta)) * sds
        elif t <= tb:
            sa_e = sds
        elif t <= tl:
            sa_e = sd1 / t
        else:
            sa_e = (sd1 * tl) / (t * t)

        ra = r_factor / i_factor if t > tb else 1.0 + ((r_factor / i_factor) - 1.0) * (t / tb)
        sa_r = sa_e / ra
        points.append(
            SpectrumPoint(
                period_sec=t,
                sa_e=round(sa_e, 4),
                sa_r=round(sa_r, 4),
            )
        )

    if t1 < ta:
        sa_e_demand = (0.4 + 0.6 * (t1 / ta)) * sds
    elif t1 <= tb:
        sa_e_demand = sds
    elif t1 <= tl:
        sa_e_demand = sd1 / t1
    else:
        sa_e_demand = (sd1 * tl) / (t1 * t1)

    ra_bld = r_factor / i_factor if t1 > tb else 1.0 + ((r_factor / i_factor) - 1.0) * (t1 / tb)
    sa_r_design = sa_e_demand / ra_bld
    min_base_shear = 0.04 * i_factor * sds
    base_shear_ratio = max(sa_r_design, min_base_shear)

    return Tbdy2018SpectrumResponse(
        ss=round(ss, 3),
        s1=round(s1, 3),
        site_class=site_class,
        fs=fs,
        f1=f1,
        sds=round(sds, 3),
        sd1=round(sd1, 3),
        ta=round(ta, 3),
        tb=round(tb, 3),
        tl=round(tl, 1),
        r_factor=r_factor,
        i_factor=i_factor,
        building_period=t1,
        sa_elastic_demand=round(sa_e_demand, 4),
        sa_reduced_design=round(sa_r_design, 4),
        base_shear_ratio=round(base_shear_ratio, 4),
        points=points,
    )
