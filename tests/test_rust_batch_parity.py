"""Parity, performance, and contract tests for Rust Rayon batch engine & Kriging assimilation."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
import zemin_core  # type: ignore[import-not-found]
from zemin.assimilation import StrongMotionStation, condition_shakemap_with_stations
from zemin.damage import assess_building_stock_fast_rust, assess_building_stock_parquet_rust

ROOT = Path(__file__).resolve().parent.parent
ANTAKYA_PARQUET = ROOT / "data" / "prod" / "antakya_buildings.parquet"
ISTANBUL_PARQUET = ROOT / "data" / "prod" / "istanbul_buildings.parquet"

ANTAKYA_TRACE = [(36.12, 36.05), (36.18, 36.22), (36.24, 36.38)]
ISTANBUL_TRACE = [(28.25, 40.82), (28.80, 40.80), (29.30, 40.76)]


def test_rust_batch_array_contracts_and_error_handling() -> None:
    """Array batch engine returns expected dtypes/bounds and rejects invalid inputs."""
    grades, probs, summary = assess_building_stock_fast_rust(
        [29.0, 29.05, 29.10],
        [41.0, 41.02, 41.05],
        [150.0, 220.0, 310.0],
        [3, 5, 9],
        [9.0, 15.5, 28.0],
        ["CR_LFINF_CDL_H1-3", "RC_POST_2000", "S_LFM_CDH_H4+"],
        [True, False, False],
        [220.0, 360.0, 620.0],
        mag=7.3,
        fault_trace=ISTANBUL_TRACE,
    )
    assert grades.dtype == np.uint8
    assert probs.dtype == np.float32
    assert grades.shape == (3,)
    assert probs.shape == (3,)
    assert summary["building_count"] == 3
    assert summary["fast_mode"] is True

    # Invalid logic tree weight sum raises ValueError
    with pytest.raises(ValueError, match="InvalidLogicTreeWeights"):
        assess_building_stock_fast_rust(
            [29.0], [41.0], [150.0], [3], [9.0], ["RC_PRE_2000"], [False], [300.0],
            logic_tree_weights=[0.5, 0.5, 0.5, 0.0, 0.0, 0.0, 0.0],
        )

    # Mismatched array lengths raise ValueError
    with pytest.raises(ValueError):
        zemin_core.assess_building_stock_batch(
            [29.0, 29.1], [41.0], [150.0], [3], [9.0], ["RC_PRE_2000"], [False], [300.0]
        )


def test_kriging_rust_vs_numpy_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rust spatial-bucketed Kriging matches NumPy Simple Kriging within < 1e-5."""
    stations = [
        StrongMotionStation("ST.01", "Antakya", 36.15, 36.20, 350.0, 0.85, 70.0, 8.5),
        StrongMotionStation("ST.02", "Samandag", 36.02, 36.10, 260.0, 1.15, 95.0, 9.0),
        StrongMotionStation("ST.03", "Kirikhan", 36.35, 36.48, 440.0, 0.42, 32.0, 7.0),
    ]
    grid_coords = np.array(
        [[36.15, 36.20], [36.10, 36.16], [36.25, 36.30], [36.50, 36.60]],
        dtype=np.float64,
    )
    prior_pga = np.array([0.50, 0.45, 0.35, 0.18], dtype=np.float64)

    def gmpe_fn(_: StrongMotionStation) -> float:
        return 0.50

    rust_res = condition_shakemap_with_stations(
        grid_coords, prior_pga, stations, gmpe_fn, correlation_length_km=35.0
    )

    monkeypatch.setitem(sys.modules, "zemin_core", None)
    np_res = condition_shakemap_with_stations(
        grid_coords, prior_pga, stations, gmpe_fn, correlation_length_km=35.0
    )

    assert np.allclose(rust_res.pga_conditioned_g, np_res.pga_conditioned_g, atol=1e-5, rtol=1e-5)
    assert np.allclose(rust_res.uncertainty_sigma, np_res.uncertainty_sigma, atol=1e-5, rtol=1e-5)


def test_prod_antakya_parquet_roundtrip_and_output(tmp_path: Path) -> None:
    """Full 127,494-building Antakya Parquet run + per-building Parquet output contract."""
    if not ANTAKYA_PARQUET.exists():
        pytest.skip("Production Antakya Parquet not present")

    out_path = tmp_path / "antakya_impact.parquet"
    summary, h3_aggs = assess_building_stock_parquet_rust(
        ANTAKYA_PARQUET,
        out_path,
        mag=7.8,
        fault_trace=ANTAKYA_TRACE,
        ztor_km=0.0,
        hypo_depth_km=10.0,
        fast_mode=False,
        occupancy="NIGHT",
        region_label="antakya",
    )
    assert summary["building_count"] == 127_494
    assert summary["fast_mode"] is False
    assert summary["total_ms"] < 2_500.0
    assert summary["collapse_expected_count"] > 5_000.0
    assert len(h3_aggs) > 100
    assert out_path.exists()

    tbl = pq.read_table(out_path)
    assert tbl.num_rows == 127_494
    expected_cols = {
        "building_id",
        "h3_res8",
        "h3_res9",
        "pga_g",
        "sa_t1_g",
        "p_ds0",
        "p_ds1",
        "p_ds2",
        "p_ds3",
        "p_ds4",
        "expected_damage_grade",
        "collapse_prob",
        "debris_m3",
        "debris_runout_m",
        "fatalities_expected",
        "economic_loss_usd",
    }
    assert expected_cols.issubset(set(tbl.column_names))
    p_sum = (
        tbl["p_ds0"].to_numpy()
        + tbl["p_ds1"].to_numpy()
        + tbl["p_ds2"].to_numpy()
        + tbl["p_ds3"].to_numpy()
        + tbl["p_ds4"].to_numpy()
    )
    assert np.allclose(p_sum, 1.0, atol=1e-4)


def test_prod_istanbul_134m_fast_and_full_performance_gates() -> None:
    """Verify Istanbul 1,336,590-building Fast (<=500ms) and Full 7-GMPE (<12s) SLAs."""
    if not ISTANBUL_PARQUET.exists():
        pytest.skip("Production Istanbul Parquet not present")

    fast_sum, fast_h3 = assess_building_stock_parquet_rust(
        ISTANBUL_PARQUET,
        None,
        mag=7.5,
        fault_trace=ISTANBUL_TRACE,
        fast_mode=True,
        fast_model="ASB14",
        occupancy="NIGHT",
        region_label="istanbul",
    )
    assert fast_sum["building_count"] == 1_336_590
    assert fast_sum["fast_mode"] is True
    assert fast_sum["total_ms"] <= 500.0, (
        f"Istanbul Fast took {fast_sum['total_ms']:.1f}ms (> 500ms)"
    )
    assert len(fast_h3) > 5_000

    full_sum, full_h3 = assess_building_stock_parquet_rust(
        ISTANBUL_PARQUET,
        None,
        mag=7.5,
        fault_trace=ISTANBUL_TRACE,
        fast_mode=False,
        occupancy="NIGHT",
        region_label="istanbul",
    )
    assert full_sum["building_count"] == 1_336_590
    assert full_sum["fast_mode"] is False
    assert full_sum["total_ms"] < 12_000.0, f"Istanbul Full took {full_sum['total_ms']:.1f}ms"
    assert len(full_h3) == len(fast_h3)
    assert sum(full_sum["expected_ds_counts"]) == pytest.approx(1_336_590.0, rel=1e-4)
