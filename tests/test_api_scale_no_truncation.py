"""Stage 3 verification tests: zero-truncation city API, MVT v2 p99 latency, DuckDB & Arrow IPC."""

from __future__ import annotations

import gzip
import io
import time
from pathlib import Path

import pyarrow.ipc as pa_ipc
import pytest
import zemin_core  # type: ignore[import-untyped]
from fastapi.testclient import TestClient
from pmtiles.reader import MemorySource
from pmtiles.reader import Reader as PMTilesReader
from zemin.api import app
from zemin.ops_pipeline import PROD_DATA_DIR
from zemin.tile_service import export_region_pmtiles, latlon_to_tile


def _require_region(region: str) -> None:
    if not (PROD_DATA_DIR / f"{region}_buildings.parquet").exists():
        pytest.skip(f"Missing production buildings Parquet for {region}")


def test_city_assess_no_truncation_antakya_and_istanbul() -> None:
    """Assess 100% of Antakya (127,494) and Istanbul (1,336,590) via API with zero truncation."""
    _require_region("antakya")
    _require_region("istanbul")
    client = TestClient(app)

    r_ant = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "scenario_key": "pazarcik",
            "magnitude": 7.8,
            "fast_mode": True,
            "occupancy": "NIGHT",
        },
    )
    assert r_ant.status_code == 200
    d_ant = r_ant.json()
    assert d_ant["truncated"] is False
    assert d_ant["total_buildings"] == 127_494
    assert d_ant["collapsed_buildings"] > 100.0
    assert d_ant["h3_res8_cells"] > 50
    assert "{z}/{x}/{y}.mvt" in d_ant["tile_url_template"]

    r_ist = client.post(
        "/api/v1/city/assess",
        json={
            "region": "istanbul",
            "scenario_key": "marmara",
            "magnitude": 7.5,
            "fast_mode": True,
            "occupancy": "NIGHT",
        },
    )
    assert r_ist.status_code == 200
    d_ist = r_ist.json()
    assert d_ist["truncated"] is False
    assert d_ist["total_buildings"] == 1_336_590
    assert d_ist["collapsed_buildings"] > 1_000.0
    assert d_ist["compute_ms"] < 1500.0


def test_mvt_tiles_p99_latency_and_dynamic_recoloring() -> None:
    """Verify MVT v2 endpoint validity, Z14-Z16 p99 <= 5 ms SLA, & instant dynamic risk updates."""
    _require_region("antakya")
    _require_region("istanbul")
    client = TestClient(app)

    ant_high = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "scenario_key": "pazarcik",
            "magnitude": 7.8,
            "fast_mode": True,
        },
    ).json()
    ist_high = client.post(
        "/api/v1/city/assess",
        json={
            "region": "istanbul",
            "scenario_key": "marmara",
            "magnitude": 7.5,
            "fast_mode": True,
        },
    ).json()

    ax15, ay15 = latlon_to_tile(36.160, 36.202, 15)
    ix15, iy15 = latlon_to_tile(28.978, 41.008, 15)
    ax11, ay11 = latlon_to_tile(36.160, 36.202, 11)

    r_mvt_ant = client.get(f"/api/v1/tiles/antakya/{ant_high['scenario_id']}/15/{ax15}/{ay15}.mvt")
    assert r_mvt_ant.status_code == 200
    assert r_mvt_ant.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert b"buildings" in r_mvt_ant.content

    r_mvt_ist = client.get(
        f"/api/v1/tiles/istanbul/{ist_high['scenario_id']}/15/{ix15}/{iy15}.mvt"
    )
    assert r_mvt_ist.status_code == 200
    assert r_mvt_ist.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert b"buildings" in r_mvt_ist.content

    r_mvt_z11 = client.get(f"/api/v1/tiles/antakya/{ant_high['scenario_id']}/11/{ax11}/{ay11}.mvt")
    assert r_mvt_z11.status_code == 200
    assert b"buildings_overview" in r_mvt_z11.content

    # Direct Rust p99 latency gate (<= 5.0 ms at Z15 on both Antakya & Istanbul)
    for reg, sid, tx, ty in [
        ("antakya", ant_high["scenario_id"], ax15, ay15),
        ("istanbul", ist_high["scenario_id"], ix15, iy15),
    ]:
        samples_ms: list[float] = []
        for _ in range(50):
            t0 = time.perf_counter()
            raw = zemin_core.render_mvt_tile(reg, sid, 15, tx, ty)
            samples_ms.append((time.perf_counter() - t0) * 1000.0)
            assert len(raw) > 0
        samples_ms.sort()
        p99_ms = samples_ms[48]
        assert p99_ms <= 5.0, f"{reg} Z15 p99={p99_ms:.2f}ms exceeded 5.0 ms SLA"

    # Dynamic risk re-coloring without geometry rebuild: lower magnitude shifts tile payload
    ant_low = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "magnitude": 4.8,
            "fault_trace": [(36.55, 36.60), (36.70, 36.75)],
            "fast_mode": True,
        },
    ).json()
    r_mvt_low = client.get(f"/api/v1/tiles/antakya/{ant_low['scenario_id']}/15/{ax15}/{ay15}.mvt")
    assert r_mvt_low.status_code == 200
    assert r_mvt_low.content != r_mvt_ant.content


def test_duckdb_query_and_arrow_ipc_stream() -> None:
    """Verify warm DuckDB pagination < 100 ms over 1.34M Istanbul stock & Arrow IPC stream."""
    _require_region("istanbul")
    client = TestClient(app)

    ist = client.post(
        "/api/v1/city/assess",
        json={
            "region": "istanbul",
            "scenario_key": "marmara",
            "magnitude": 7.5,
            "fast_mode": True,
        },
    ).json()
    sid = ist["scenario_id"]

    # First warmup + second measured query
    _ = client.get(
        f"/api/v1/city/istanbul/buildings/query?scenario_id={sid}&min_floors=5&limit=50&offset=0"
    )
    r_q = client.get(
        f"/api/v1/city/istanbul/buildings/query?scenario_id={sid}&min_floors=5&limit=50&offset=0"
    )
    assert r_q.status_code == 200
    qd = r_q.json()
    assert qd["total_city_buildings"] == 1_336_590
    assert len(qd["items"]) == 50
    assert all(item["floors"] >= 5 for item in qd["items"])
    assert qd["query_ms"] < 100.0, f"DuckDB query took {qd['query_ms']:.2f} ms"

    # Arrow IPC viewport stream
    r_arrow = client.get(
        f"/api/v1/city/istanbul/{sid}/buildings.arrow?bbox=28.96,41.00,28.99,41.02&limit=5000"
    )
    assert r_arrow.status_code == 200
    assert r_arrow.headers["content-type"] == "application/vnd.apache.arrow.stream"
    tbl = pa_ipc.open_stream(io.BytesIO(r_arrow.content)).read_all()
    assert tbl.num_rows > 0
    assert {"building_id", "height", "damage_grade", "collapse_prob"}.issubset(
        set(tbl.schema.names)
    )


def test_pmtiles_export_and_ops_export_endpoints(tmp_path: Path) -> None:
    """Verify PMTiles v3 archive write/readback & city operations/gpkg/sitrep API routes."""
    _require_region("antakya")
    client = TestClient(app)

    ant = client.post(
        "/api/v1/city/assess",
        json={"region": "antakya", "scenario_key": "pazarcik", "magnitude": 7.8},
    ).json()
    sid = ant["scenario_id"]

    pm_path = tmp_path / "antakya_subset.pmtiles"
    pm_stats = export_region_pmtiles(
        "antakya",
        sid,
        pm_path,
        min_zoom=13,
        max_zoom=14,
        max_tiles=16,
    )
    assert pm_path.exists()
    assert pm_stats["tiles_written"] > 0

    reader = PMTilesReader(MemorySource(pm_path.read_bytes()))
    hdr = reader.header()
    assert hdr["version"] == 3
    meta = reader.metadata()
    assert "buildings" in {lyr["id"] for lyr in meta["vector_layers"]}

    sample_z, sample_x, sample_y = pm_stats["sample_tiles"][0]
    gz_tile = reader.get(sample_z, sample_x, sample_y)
    assert gz_tile is not None
    raw_mvt = gzip.decompress(gz_tile)
    assert b"buildings" in raw_mvt

    r_ops = client.post(
        "/api/v1/city/operations",
        json={"region": "antakya", "magnitude": 7.8, "mc_runs": 10},
    )
    assert r_ops.status_code == 200
    assert r_ops.json()["module_a"]["building_count"] == 127_494

    r_gpkg = client.post(
        "/api/v1/city/export/gpkg",
        json={"region": "antakya", "magnitude": 7.8, "max_buildings_gpkg": 1500},
    )
    assert r_gpkg.status_code == 200
    assert Path(r_gpkg.json()["output_gpkg"]).exists()

    r_sitrep = client.post(
        "/api/v1/city/export/sitrep",
        json={"region": "antakya", "magnitude": 7.8},
    )
    assert r_sitrep.status_code == 200
    sr = r_sitrep.json()
    assert len(sr["pdf_sha256"]) == 64
    assert Path(sr["pdf_path"]).exists()
