"""OGC GeoPackage 1.3/1.4, R*Tree index, & QGIS QML style verification tests."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pyogrio
import pytest
from zemin.export_engine import export_operations_geopackage
from zemin.ops_pipeline import PROD_DATA_DIR, run_disaster_operations_pipeline

ANTAKYA_TRACE = [(36.12, 36.05), (36.18, 36.22), (36.24, 36.38)]
SPATIAL_LAYERS = [
    "buildings_damage",
    "mahalle_risk_summary",
    "hazard_contours_faults",
    "road_blockage_network",
    "shelter_allocation_sites",
    "sar_priority_zones",
    "critical_infrastructure",
]


def test_antakya_127k_gpkg_export_ogr_rtree_and_qgis_styles(tmp_path: Path) -> None:
    """Export all 127,494 Antakya buildings into <4s OGC .gpkg verified by pyogrio & sqlite3."""
    bld_p = PROD_DATA_DIR / "antakya_buildings.parquet"
    edge_p = PROD_DATA_DIR / "antakya_road_edges.parquet"
    if not bld_p.exists():
        pytest.skip("Production Antakya assets missing")

    ops = run_disaster_operations_pipeline(
        "antakya",
        mag=7.8,
        fault_trace=ANTAKYA_TRACE,
        run_dir=tmp_path / "ops",
    )
    out_gpkg = tmp_path / "antakya_full.gpkg"
    stats = export_operations_geopackage(
        ops_result=ops,
        buildings_parquet=bld_p,
        road_edges_parquet=edge_p,
        output_gpkg=out_gpkg,
        run_metadata={
            "run_id": "antakya-test-run",
            "created_utc": "2026-11-23T12:00:00Z",
            "zemin_core_version": "0.1.0",
            "event_params": {"mag": 7.8, "region": "antakya"},
            "gmpe_logic_tree": {"ASB14": 0.2},
            "input_sha256": {},
            "insar_validation_metrics": {"status": "VERİ BEKLENİYOR"},
        },
        fault_trace=ANTAKYA_TRACE,
    )
    assert stats["buildings_written"] == 127_494
    assert stats["road_edges_written"] == 36_426
    assert stats["export_ms"] < 4000.0, f"Antakya .gpkg export took {stats['export_ms']:.1f}ms"

    # GDAL / pyogrio layer & CRS validation
    layers_raw = pyogrio.list_layers(out_gpkg)
    layer_names = [row[0] for row in layers_raw]
    for lyr in SPATIAL_LAYERS + ["zeminrisk_run_metadata"]:
        assert lyr in layer_names

    b_info = pyogrio.read_info(out_gpkg, layer="buildings_damage")
    assert b_info["features"] == 127_494
    assert b_info["crs"] == "EPSG:4326"
    sub = pyogrio.read_dataframe(
        out_gpkg, layer="buildings_damage", bbox=(36.15, 36.19, 36.17, 36.21)
    )
    assert len(sub) > 1_000

    # SQLite verification of R*Tree extensions, metadata audit row & QGIS layer_styles
    con = sqlite3.connect(str(out_gpkg))
    try:
        ext_rows = con.execute(
            "SELECT table_name, extension_name FROM gpkg_extensions "
            "WHERE extension_name = 'gpkg_rtree_index'"
        ).fetchall()
        ext_tables = {r[0] for r in ext_rows}
        assert set(SPATIAL_LAYERS).issubset(ext_tables)

        rtree_cnt = con.execute("SELECT COUNT(*) FROM rtree_buildings_damage_geom").fetchone()[0]
        assert rtree_cnt == 127_494

        meta_row = con.execute(
            "SELECT run_id, event_params_json FROM zeminrisk_run_metadata"
        ).fetchone()
        assert meta_row is not None
        assert meta_row[0] == "antakya-test-run"
        assert json.loads(meta_row[1])["mag"] == 7.8

        styles = con.execute(
            "SELECT f_table_name, useAsDefault, styleQML FROM layer_styles"
        ).fetchall()
        styled_tables = {r[0] for r in styles if int(r[1]) == 1 and "<qgis" in r[2]}
        assert set(SPATIAL_LAYERS).issubset(styled_tables)
    finally:
        con.close()
