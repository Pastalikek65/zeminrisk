"""Monotonicity tests proving debris clearance strictly improves road reachability."""

from __future__ import annotations

import json
from pathlib import Path

import h3
import pytest
import zemin_core  # type: ignore[import-untyped]
from zemin.ops_pipeline import PROD_DATA_DIR, run_disaster_operations_pipeline

ANTAKYA_TRACE = [(36.12, 36.05), (36.18, 36.22), (36.24, 36.38)]


def test_monotonic_road_recovery_with_debris_clearance(tmp_path: Path) -> None:
    """Increasing debris_clearance from 0% -> 50% -> 100% monotonically opens blocked edges."""
    bld_p = PROD_DATA_DIR / "antakya_buildings.parquet"
    nodes_p = PROD_DATA_DIR / "antakya_road_nodes.parquet"
    edges_p = PROD_DATA_DIR / "antakya_road_edges.parquet"
    if not (bld_p.exists() and nodes_p.exists() and edges_p.exists()):
        pytest.skip("Production Antakya road/building assets missing in clean checkout")

    ops0 = run_disaster_operations_pipeline(
        "antakya",
        mag=7.8,
        fault_trace=ANTAKYA_TRACE,
        run_dir=tmp_path / "run0",
        debris_clearance=0.0,
    )
    impact_p = Path(ops0["artifacts"]["building_impact_parquet"])
    origins = [(36.152, 36.208), (36.172, 36.248), (36.142, 36.216)]
    targets = [
        (float(lon), float(lat))
        for lat, lon in (
            h3.cell_to_latlng(h3.int_to_str(int(c)))
            for c in ops0["h3_aggregates"]["cells"][::4]
        )
    ]

    evals: list[dict[str, float | int]] = []
    for clearance in (0.0, 0.5, 1.0):
        raw = json.loads(
            zemin_core.eval_road_network_parquet(
                str(nodes_p),
                str(edges_p),
                origins,
                targets,
                str(impact_p),
                str(bld_p),
                None,
                None,
                float(clearance),
                0,
            )
        )
        evals.append(
            {
                "blocked_edges": int(raw["blocked_edge_count"]),
                "blocked_km": float(raw["blocked_length_km"]),
                "reachable": int(raw["reachable_target_count"]),
                "mean_eta": float(raw["mean_eta_sec"]),
            }
        )

    assert evals[0]["blocked_edges"] >= evals[1]["blocked_edges"] >= evals[2]["blocked_edges"]
    assert evals[0]["blocked_edges"] > evals[2]["blocked_edges"]
    assert evals[2]["blocked_edges"] == 0
    assert evals[0]["blocked_km"] >= evals[1]["blocked_km"] >= evals[2]["blocked_km"]
    assert evals[0]["reachable"] <= evals[1]["reachable"] <= evals[2]["reachable"]
    assert evals[2]["mean_eta"] <= evals[0]["mean_eta"]
