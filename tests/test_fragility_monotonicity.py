"""Verification of 14 Turkish ESRM20 fragility classes, CSM, soft-story, and HAZUS occupancy."""

from __future__ import annotations

import math

import numpy as np
import pytest
from zemin.damage import assess_building_stock_fast_rust

ESRM20_14_CLASSES: list[str] = [
    "CR_LFINF_CDL_H1-3",
    "CR_LFINF_CDL_H4-7",
    "CR_LFINF_CDL_H8+",
    "CR_LFINF_CDM_H1-3",
    "CR_LFINF_CDM_H4-7",
    "CR_LDUAL_CDH_H1-3",
    "CR_LDUAL_CDH_H4-7",
    "CR_LDUAL_CDH_H8+",
    "CR_LDUAL_CDM_H8+",
    "MUR_LWAL_CDN_H1-2",
    "MUR_LWAL_CDL_H3-4",
    "S_LFM_CDM_H1-3",
    "S_LFM_CDH_H4+",
    "W_LFM_CDL_H1-2",
]

LEGACY_ALIASES: list[str] = [
    "RC_PRE_2000",
    "RC_POST_2000",
    "URM",
    "ADOBE",
    "KERPIC",
    "STEEL",
    "WOOD",
]

TRACE = [(28.90, 41.00), (29.10, 41.00)]


def test_all_14_classes_and_aliases_simplex_conservation() -> None:
    """Every ESRM20 typology & legacy alias yields conserved [DS0..DS4] simplex & finite loss."""
    all_typs = ESRM20_14_CLASSES + LEGACY_ALIASES
    n = len(all_typs)
    lons = [29.00] * n
    lats = [41.02] * n
    areas = [180.0] * n
    low_rise = ("URM", "ADOBE", "KERPIC", "WOOD")
    floors = [2 if ("H1-2" in t or "H1-3" in t or t in low_rise) else 5 for t in all_typs]
    heights = [f * 3.1 for f in floors]
    softs = [False] * n
    vs30s = [320.0] * n

    grades, collapse_probs, summary = assess_building_stock_fast_rust(
        lons, lats, areas, floors, heights, all_typs, softs, vs30s,
        mag=7.4, fault_trace=TRACE, occupancy="NIGHT",
    )

    assert len(grades) == n
    assert np.all(grades <= 4)
    assert np.all((collapse_probs >= 0.0) & (collapse_probs <= 1.0))

    ds_counts = summary["expected_ds_counts"]
    assert len(ds_counts) == 5
    assert all(c >= 0.0 for c in ds_counts)
    assert sum(ds_counts) == pytest.approx(float(n), abs=1e-4)
    assert summary["debris_volume_m3"] > 0.0
    assert summary["economic_loss_usd"] > 0.0
    assert summary["economic_loss_try"] > summary["economic_loss_usd"]


def test_magnitude_monotonicity_and_soft_story_penalty() -> None:
    """Collapse probabilities increase monotonically with Mw and with soft-story irregularity."""
    n = 14
    lons = [29.00] * n
    lats = [41.03] * n
    areas = [150.0] * n
    floors = [4] * n
    heights = [12.0] * n
    vs30s = [280.0] * n

    prev_coll = np.zeros(n, dtype=np.float32)
    for mag in (5.0, 6.2, 7.2, 7.8):
        _, coll, _ = assess_building_stock_fast_rust(
            lons, lats, areas, floors, heights, ESRM20_14_CLASSES, [False] * n, vs30s,
            mag=mag, fault_trace=TRACE,
        )
        assert np.all(coll + 1e-6 >= prev_coll)
        prev_coll = coll

    # Soft-story increases expected collapse vs regular frame
    _, reg_coll, reg_sum = assess_building_stock_fast_rust(
        lons, lats, areas, floors, heights, ESRM20_14_CLASSES, [False] * n, vs30s,
        mag=7.3, fault_trace=TRACE,
    )
    _, soft_coll, soft_sum = assess_building_stock_fast_rust(
        lons, lats, areas, floors, heights, ESRM20_14_CLASSES, [True] * n, vs30s,
        mag=7.3, fault_trace=TRACE,
    )
    assert np.all(soft_coll + 1e-6 >= reg_coll)
    assert soft_sum["collapse_expected_count"] > reg_sum["collapse_expected_count"]


def test_csm_solver_and_hazus_occupancy_ordering() -> None:
    """CSM solver converges cleanly and HAZUS NIGHT > DAY > COMMUTE fatality ordering holds."""
    n = len(ESRM20_14_CLASSES)
    lons = [29.02] * n
    lats = [41.015] * n
    areas = [220.0] * n
    floors = [5] * n
    heights = [15.0] * n
    softs = [False] * n
    vs30s = [240.0] * n

    # CSM mode (Full logic tree disabled -> Fast + CSM)
    grades_csm, coll_csm, sum_csm = assess_building_stock_fast_rust(
        lons, lats, areas, floors, heights, ESRM20_14_CLASSES, softs, vs30s,
        mag=7.4, fault_trace=TRACE, use_csm=True,
    )
    assert len(grades_csm) == n
    assert np.all(np.isfinite(coll_csm))
    assert math.isfinite(sum_csm["collapse_expected_count"])
    assert sum(sum_csm["expected_ds_counts"]) == pytest.approx(float(n), abs=1e-4)

    # Occupancy ordering: NIGHT (0.92) > DAY (0.68) > COMMUTE (0.35)
    fats: dict[str, float] = {}
    for occ in ("NIGHT", "DAY", "COMMUTE"):
        _, _, summary = assess_building_stock_fast_rust(
            lons, lats, areas, floors, heights, ESRM20_14_CLASSES, softs, vs30s,
            mag=7.4, fault_trace=TRACE, occupancy=occ,
        )
        fats[occ] = float(summary["fatalities_expected"])
    assert fats["NIGHT"] > fats["DAY"] > fats["COMMUTE"] > 0.0
