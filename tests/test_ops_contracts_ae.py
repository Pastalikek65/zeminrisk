"""End-to-end contracts and city-scale performance tests for Modül A-E operations pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from zemin.ops_pipeline import PROD_DATA_DIR, run_disaster_operations_pipeline

ANTAKYA_TRACE = [(36.12, 36.05), (36.18, 36.22), (36.24, 36.38)]
ISTANBUL_TRACE = [(28.25, 40.82), (28.80, 40.80), (29.30, 40.76)]


def test_antakya_full_operations_contracts_and_feedback(tmp_path: Path) -> None:
    """Verify Antakya Modül A->E contracts, MC stats, bridge feedback, SPHERE & SAR ranking."""
    bld_p = PROD_DATA_DIR / "antakya_buildings.parquet"
    if not bld_p.exists():
        pytest.skip("Production Antakya assets missing")

    res = run_disaster_operations_pipeline(
        "antakya",
        mag=7.8,
        fault_trace=ANTAKYA_TRACE,
        run_dir=tmp_path / "antakya_ops",
        fast_mode=True,
        occupancy="NIGHT",
        mc_runs=50,
    )
    assert res["module_a"]["building_count"] == 127_494
    assert res["module_b"]["edge_count"] == 36_426
    assert res["module_b"]["mc_ms"] < 1500.0
    assert res["module_b"]["dijkstra_ms"] < 80.0

    # All 11 operational artifacts must exist on disk
    for path_str in res["artifacts"].values():
        assert Path(path_str).exists(), f"Missing Modül A-E output: {path_str}"

    # Modül A schema & row count
    imp = pq.read_table(res["artifacts"]["building_impact_parquet"])
    assert imp.num_rows == 127_494

    # Modül E bridge feedback propagated into Modül B road_edge_status
    road_tbl = pq.read_table(res["artifacts"]["road_edge_status_parquet"])
    assert road_tbl.num_rows == 36_426
    assert max(road_tbl["p_bridge_fail"].to_pylist()) > 0.0

    # Modül B OD matrix + Monte Carlo reachability monotonicity
    od_tbl = pq.read_table(res["artifacts"]["od_travel_time_matrix_parquet"])
    assert od_tbl.num_rows > 100
    rprobs = od_tbl["reachability_prob"].to_pylist()
    assert all(0.0 <= p <= 1.0 for p in rprobs)
    iso_tbl = pq.read_table(res["artifacts"]["isolated_polygons_parquet"])
    reasons = set(iso_tbl["isolation_reason"].to_pylist())
    assert reasons.issubset({"BRIDGE_COLLAPSE", "DEBRIS_CORRIDOR", "LIQUEFACTION"})

    # Modül C capacitated shelter dummy-overflow conservation + UN SPHERE rations
    mod_c = res["module_c"]
    assert (
        mod_c["assigned_persons"] + mod_c["unassigned_deficit_persons"]
        == mod_c["total_displaced_persons"]
    )
    assert mod_c["sphere_daily_potable_water_liters"] == mod_c["total_displaced_persons"] * 15
    assert mod_c["sphere_daily_meals"] == mod_c["total_displaced_persons"] * 3
    if mod_c["unassigned_deficit_persons"] > 0:
        alerts = json.loads(Path(res["artifacts"]["overload_alerts_json"]).read_text("utf-8"))
        assert "EMERGENCY_SPILLOVER_SITE_REQUIRED" in alerts["alerts"]
        alloc_tbl = pq.read_table(res["artifacts"]["shelter_allocation_parquet"])
        assert "DUMMY_OVERFLOW_SINK" in set(alloc_tbl["shelter_id"].to_pylist())

    # Modül D SAR golden-hour priority ranking & modes
    sar_tbl = pq.read_table(res["artifacts"]["sar_priority_sectors_parquet"])
    assert sar_tbl.num_rows > 0
    ranks = sar_tbl["priority_rank"].to_pylist()
    assert ranks == list(range(1, len(ranks) + 1))
    urgencies = sar_tbl["urgency_score"].to_pylist()
    assert urgencies == sorted(urgencies, reverse=True)
    modes = set(sar_tbl["access_mode"].to_pylist())
    assert modes.issubset({"VEHICLE", "CONTRAFLOW", "AIR_OR_FOOT"})


def test_istanbul_csr_routing_and_shelter_performance_gates(tmp_path: Path) -> None:
    """Verify Istanbul (509k road edges, 1.34M bldgs) CSR Dijkstra < 2.5s and Modül C < 1.0s."""
    bld_p = PROD_DATA_DIR / "istanbul_buildings.parquet"
    if not bld_p.exists():
        pytest.skip("Production Istanbul assets missing")

    res = run_disaster_operations_pipeline(
        "istanbul",
        mag=7.5,
        fault_trace=ISTANBUL_TRACE,
        run_dir=tmp_path / "istanbul_ops",
        fast_mode=True,
        occupancy="NIGHT",
        mc_runs=0,
    )
    assert res["module_a"]["building_count"] == 1_336_590
    assert res["module_b"]["edge_count"] == 509_333
    assert res["module_b"]["dijkstra_ms"] < 2500.0
    assert res["module_c"]["solve_ms"] < 1000.0
    assert res["module_e"]["hospital_count"] == 1_911
    assert res["module_e"]["bridge_count"] == 906
