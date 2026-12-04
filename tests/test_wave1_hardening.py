"""Wave 1 hardening tests: single-building lookup, downloads, jobs/SSE, CORS, CLI & regions."""

from __future__ import annotations

import json
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient
from zemin.api import app
from zemin.ops_pipeline import PROD_DATA_DIR


def _require_region(region: str) -> None:
    if not (PROD_DATA_DIR / f"{region}_buildings.parquet").exists():
        pytest.skip(f"Missing production buildings Parquet for {region}")


def test_city_regions_and_slug_validation() -> None:
    """List ingested regions dynamically and reject invalid/missing region slugs safely."""
    _require_region("antakya")
    _require_region("istanbul")
    client = TestClient(app)

    res = client.get("/api/v1/city/regions")
    assert res.status_code == 200
    regions = {r["region"]: r for r in res.json()["regions"]}
    assert "antakya" in regions
    assert "istanbul" in regions
    assert regions["antakya"]["has_roads"] is True
    assert regions["istanbul"]["has_dem"] is True

    r_missing = client.get("/api/v1/city/izmir_demo/buildings/query")
    assert r_missing.status_code == 404

    r_bad = client.get("/api/v1/city/bad$slug/buildings/query")
    assert r_bad.status_code == 400


def test_single_building_dossier_lookup_across_istanbul() -> None:
    """Lookup any building clicked in MVT tiles directly from 1.34M DuckDB inventory."""
    _require_region("istanbul")
    client = TestClient(app)

    assess = client.post(
        "/api/v1/city/assess",
        json={"region": "istanbul", "scenario_key": "marmara", "magnitude": 7.5},
    ).json()
    sid = assess["scenario_id"]

    page = client.get(f"/api/v1/city/istanbul/buildings/query?scenario_id={sid}&limit=1").json()
    first = page["items"][0]
    raw_id = first["id"].replace("BLD_", "")

    r_prefixed = client.get(f"/api/v1/city/istanbul/buildings/{first['id']}?scenario_id={sid}")
    assert r_prefixed.status_code == 200
    detail = r_prefixed.json()
    assert detail["id"] == first["id"]
    assert detail["tbdy_ss"] >= 0.65
    assert detail["tbdy_s1"] >= 0.18

    r_numeric = client.get(f"/api/v1/city/istanbul/buildings/{raw_id}?scenario_id={sid}")
    assert r_numeric.status_code == 200
    assert r_numeric.json()["id"] == first["id"]

    r_404 = client.get(f"/api/v1/city/istanbul/buildings/999999999?scenario_id={sid}")
    assert r_404.status_code == 404


def test_real_download_streams_gpkg_sitrep_pmtiles() -> None:
    """Verify binary streaming downloads for OGC GeoPackage, Typst PDF, and PMTiles v3."""
    _require_region("antakya")
    client = TestClient(app)

    assess = client.post(
        "/api/v1/city/assess",
        json={"region": "antakya", "scenario_key": "pazarcik", "magnitude": 7.8},
    ).json()
    sid = assess["scenario_id"]

    r_gpkg = client.get(
        "/api/v1/city/export/gpkg/download?region=antakya&magnitude=7.8&max_buildings=800"
    )
    assert r_gpkg.status_code == 200
    assert r_gpkg.headers["content-type"] == "application/geopackage+sqlite3"
    assert r_gpkg.content[:15] == b"SQLite format 3"

    r_pdf = client.get("/api/v1/city/export/sitrep/download?region=antakya&magnitude=7.8")
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert r_pdf.content[:4] == b"%PDF"

    r_pm = client.get(
        f"/api/v1/city/export/pmtiles/download?region=antakya&scenario_id={sid}&min_zoom=13&max_zoom=13&max_tiles=8"
    )
    assert r_pm.status_code == 200
    assert r_pm.content[:7] == b"PMTiles"


def test_background_job_queue_and_sse_events() -> None:
    """Submit city assessment job and stream SSE progress through completion."""
    _require_region("antakya")
    client = TestClient(app)

    r_sub = client.post(
        "/api/v1/city/jobs",
        json={"job_type": "assess", "region": "antakya", "magnitude": 7.6, "fast_mode": True},
    )
    assert r_sub.status_code == 200
    job_id = r_sub.json()["job_id"]

    events: list[dict[str, object]] = []
    with client.stream("GET", f"/api/v1/city/jobs/{job_id}/events") as stream_resp:
        assert stream_resp.status_code == 200
        for line in stream_resp.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    assert len(events) >= 1
    assert events[-1]["status"] == "completed"

    # Poll endpoint confirms persisted result
    deadline = time.time() + 2.0
    final_status = client.get(f"/api/v1/city/jobs/{job_id}").json()
    while final_status["status"] not in {"completed", "failed"} and time.time() < deadline:
        time.sleep(0.05)
        final_status = client.get(f"/api/v1/city/jobs/{job_id}").json()
    assert final_status["status"] == "completed"
    assert final_status["result"]["total_buildings"] == 127_494


def test_cors_hardening_and_cli_commands() -> None:
    """Verify CORS wildcard disables credentials and CLI aligns on port 8001 + new subcommands."""
    client = TestClient(app)
    r_cors = client.get(
        "/healthz",
        headers={"Origin": "http://localhost:5173"},
    )
    assert r_cors.status_code == 200
    assert r_cors.headers.get("access-control-allow-credentials") != "true"

    proc_help = subprocess.run(
        [sys.executable, "-m", "zemin.cli", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    for sub in ("run-ops", "export-gpkg", "export-sitrep", "export-pmtiles"):
        assert sub in proc_help.stdout

    proc_serve = subprocess.run(
        [sys.executable, "-m", "zemin.cli", "serve", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "8001" in proc_serve.stdout
