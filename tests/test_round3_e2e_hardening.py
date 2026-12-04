"""Round 3 end-to-end hardening & verification suite.

Covers:
1. Same-PGA ZIP binding & Antakya building detail parity across distinct scenarios,
   plus HTTP 404 on unknown ``scenario_id``.
2. City operations cache & parameter isolation (different ``debris_clearance`` / ``mc_runs``).
3. Protected field inspection read endpoints behind ``ZEMIN_API_KEY`` + webhook auth parity.
4. Clean-working-directory ``uvicorn zemin.api:app`` startup serving core API routes.
5. Out-of-raster-bounds InSAR sampling without edge-pixel clamping and explicit coverage stats.
"""

from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from rasterio.transform import from_bounds
from zemin import tile_service, validation
from zemin.api import app
from zemin.ops_pipeline import PROD_DATA_DIR

_HAS_ANTAKYA_PROD = (PROD_DATA_DIR / "antakya_buildings.parquet").exists()


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.skipif(
    not _HAS_ANTAKYA_PROD,
    reason="Production Antakya GeoParquet absent in clean checkout",
)
def test_same_pga_zip_binds_to_selected_antakya_scenario() -> None:
    """Two Antakya scenarios exported at equal pga_g stay isolated & match building detail."""
    client = TestClient(app)

    r_strike = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "scenario_key": "pazarcik",
            "magnitude": 7.6,
            "depth_km": 10.0,
            "fault_mechanism": "strike-slip",
            "occupancy": "NIGHT",
            "fast_mode": True,
        },
    )
    assert r_strike.status_code == 200, r_strike.text
    s_strike = r_strike.json()["scenario_id"]

    r_normal = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "scenario_key": "defne",
            "magnitude": 6.4,
            "depth_km": 16.0,
            "fault_mechanism": "normal",
            "occupancy": "DAY",
            "fast_mode": True,
        },
    )
    assert r_normal.status_code == 200, r_normal.text
    s_normal = r_normal.json()["scenario_id"]
    assert s_strike != s_normal

    # Export both bundles passing the EXACT same pga_g query param
    z_strike_resp = client.get(
        f"/api/v1/export/scenario-pack.zip?pga_g=0.95&region=antakya&scenario_id={s_strike}"
    )
    assert z_strike_resp.status_code == 200, z_strike_resp.text
    z_normal_resp = client.get(
        f"/api/v1/export/scenario-pack.zip?pga_g=0.95&region=antakya&scenario_id={s_normal}"
    )
    assert z_normal_resp.status_code == 200, z_normal_resp.text

    with zipfile.ZipFile(io.BytesIO(z_strike_resp.content)) as z1:
        prov1 = json.loads(z1.read("scenario_provenance.json").decode("utf-8"))
        geo1 = json.loads(z1.read("building_damage_assessment.geojson").decode("utf-8"))
        csv1 = z1.read("disaster_impact_summary.csv").decode("utf-8")

    with zipfile.ZipFile(io.BytesIO(z_normal_resp.content)) as z2:
        prov2 = json.loads(z2.read("scenario_provenance.json").decode("utf-8"))
        geo2 = json.loads(z2.read("building_damage_assessment.geojson").decode("utf-8"))
        csv2 = z2.read("disaster_impact_summary.csv").decode("utf-8")

    assert prov1["scenario_id"] == s_strike
    assert prov2["scenario_id"] == s_normal
    assert csv1 != csv2
    assert len(geo1["features"]) > 0
    assert len(geo2["features"]) > 0

    feat1 = geo1["features"][0]["properties"]
    assert feat1["scenario_id"] == s_strike

    # Verify the exported building's values match the building detail endpoint verbatim
    bld_id = feat1["id"]
    detail_strike = client.get(
        f"/api/v1/city/antakya/buildings/{bld_id}?scenario_id={s_strike}"
    )
    assert detail_strike.status_code == 200, detail_strike.text
    det1 = detail_strike.json()
    assert det1["scenario_id"] == s_strike
    assert det1["pga_g"] == pytest.approx(feat1["pga_g"], rel=1e-6, abs=1e-6)
    assert det1["p_collapse"] == pytest.approx(feat1["p_collapse"], rel=1e-6, abs=1e-6)
    assert det1["damage_grade"] == feat1["damage_grade"]

    detail_normal = client.get(
        f"/api/v1/city/antakya/buildings/{bld_id}?scenario_id={s_normal}"
    )
    assert detail_normal.status_code == 200, detail_normal.text
    det2 = detail_normal.json()
    assert det2["scenario_id"] == s_normal
    assert det2["pga_g"] != pytest.approx(det1["pga_g"], rel=1e-4, abs=1e-4)

    # Unknown explicit scenario_id must return HTTP 404 across endpoints
    missing_sid = "antakya_missing_scenario_999"
    assert (
        client.get(
            f"/api/v1/export/scenario-pack.zip?pga_g=0.95&region=antakya&scenario_id={missing_sid}"
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/city/antakya/buildings/query?scenario_id={missing_sid}"
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/city/antakya/buildings/{bld_id}?scenario_id={missing_sid}"
        ).status_code
        == 404
    )

    # Single-file GeoJSON & CSV exports also bind to selected scenario_id and 404 when unknown
    g_strike = client.get(
        f"/api/v1/export/damage.geojson?pga_g=0.95&region=antakya&scenario_id={s_strike}"
    )
    g_normal = client.get(
        f"/api/v1/export/damage.geojson?pga_g=0.95&region=antakya&scenario_id={s_normal}"
    )
    assert g_strike.status_code == 200 and g_normal.status_code == 200
    assert g_strike.json()["features"][0]["properties"]["scenario_id"] == s_strike
    assert g_normal.json()["features"][0]["properties"]["scenario_id"] == s_normal
    assert (
        client.get(
            f"/api/v1/export/damage.geojson?pga_g=0.95&region=antakya&scenario_id={missing_sid}"
        ).status_code
        == 404
    )

    c_strike = client.get(
        f"/api/v1/export/disaster-summary.csv?pga_g=0.95&region=antakya&scenario_id={s_strike}"
    )
    c_normal = client.get(
        f"/api/v1/export/disaster-summary.csv?pga_g=0.95&region=antakya&scenario_id={s_normal}"
    )
    assert c_strike.status_code == 200 and c_normal.status_code == 200
    assert s_strike in c_strike.text
    assert s_normal in c_normal.text
    assert c_strike.text != c_normal.text
    assert (
        client.get(
            f"/api/v1/export/disaster-summary.csv?pga_g=0.95&region=antakya&scenario_id={missing_sid}"
        ).status_code
        == 404
    )

    # Secondary scenario-bound endpoints reject unknown explicit scenario_id with 404
    assert (
        client.get(
            f"/api/v1/city/export/pmtiles/download?region=antakya&scenario_id={missing_sid}&max_tiles=2"
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/city/retrofit-optimize",
            json={
                "region": "antakya",
                "scenario_id": missing_sid,
                "budget_usd": 10_000_000.0,
                "strategy": "RC_JACKETING",
            },
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/city/multi-hazard",
            json={
                "region": "antakya",
                "scenario_id": missing_sid,
                "tsunami_runup_m": 2.0,
                "wind_speed_kmh": 20.0,
            },
        ).status_code
        == 404
    )


@pytest.mark.skipif(
    not (
        _HAS_ANTAKYA_PROD
        and (PROD_DATA_DIR / "antakya_road_edges.parquet").exists()
        and (PROD_DATA_DIR / "antakya_road_nodes.parquet").exists()
    ),
    reason="Production Antakya operations GeoParquet assets absent in clean checkout",
)
def test_city_operations_settings_isolation() -> None:
    """Distinct debris_clearance and mc_runs must never collide in _CITY_OPS_CACHE."""
    client = TestClient(app)

    r_a = client.post(
        "/api/v1/city/operations",
        json={
            "region": "antakya",
            "magnitude": 7.5,
            "occupancy": "NIGHT",
            "debris_clearance": 0.0,
            "mc_runs": 5,
            "fast_mode": True,
        },
    )
    assert r_a.status_code == 200, r_a.text
    body_a = r_a.json()

    r_b = client.post(
        "/api/v1/city/operations",
        json={
            "region": "antakya",
            "magnitude": 7.5,
            "occupancy": "NIGHT",
            "debris_clearance": 0.6,
            "mc_runs": 10,
            "fast_mode": True,
        },
    )
    assert r_b.status_code == 200, r_b.text
    body_b = r_b.json()

    assert body_a["run_dir"] != body_b["run_dir"]
    assert body_a["ops_settings"]["debris_clearance"] == pytest.approx(0.0)
    assert body_b["ops_settings"]["debris_clearance"] == pytest.approx(0.6)
    assert body_a["ops_settings"]["mc_runs"] == 5
    assert body_b["ops_settings"]["mc_runs"] == 10


def test_field_reads_and_realtime_webhook_protected_by_api_key(tmp_path: Path, monkeypatch) -> None:
    """Field inspection GETs and realtime ingest enforce X-API-Key when ZEMIN_API_KEY is set."""
    from zemin import field_inspection

    monkeypatch.setattr(
        field_inspection, "DEFAULT_FIELD_DB_PATH", tmp_path / "field_auth.sqlite"
    )
    monkeypatch.setenv("ZEMIN_API_KEY", "round3-secret-token")

    client = TestClient(app)

    # Unauthenticated field POST/GET and webhook POST must be rejected (401)
    assert client.get("/api/v1/field/inspections").status_code == 401
    assert client.get("/api/v1/field/calibration?region=antakya").status_code == 401
    assert (
        client.post(
            "/api/v1/realtime/ingest-event",
            json={
                "event_id": "rt_auth_check_1",
                "magnitude": 6.2,
                "lat": 36.20,
                "lon": 36.16,
                "depth_km": 10.0,
                "location_name": "Antakya Test",
            },
        ).status_code
        == 401
    )

    headers = {"X-API-Key": "round3-secret-token"}
    r_post = client.post(
        "/api/v1/field/inspections",
        headers=headers,
        json={
            "region": "antakya",
            "building_id": "BLD_R3_1",
            "atc20_tag": "RED",
            "observed_ds": 4,
            "predicted_collapse_prob": 0.42,
        },
    )
    assert r_post.status_code == 200, r_post.text

    r_list = client.get(
        "/api/v1/field/inspections?region=antakya&building_id=BLD_R3_1", headers=headers
    )
    assert r_list.status_code == 200, r_list.text
    assert r_list.json()["count"] == 1

    r_cal = client.get("/api/v1/field/calibration?region=antakya", headers=headers)
    assert r_cal.status_code == 200, r_cal.text
    assert r_cal.json()["status"] == "success"

    r_rt = client.post(
        "/api/v1/realtime/ingest-event",
        headers=headers,
        json={
            "event_id": "rt_auth_check_1",
            "magnitude": 6.2,
            "lat": 36.20,
            "lon": 36.16,
            "depth_km": 10.0,
            "location_name": "Antakya Test",
        },
    )
    assert r_rt.status_code == 200, r_rt.text
    assert r_rt.json()["status"] == "accepted"


def test_clean_cwd_uvicorn_startup_serves_api_routes(tmp_path: Path) -> None:
    """Starting uvicorn from an empty cwd still serves health, metrics, and provenance."""
    repo_root = Path(__file__).resolve().parent.parent
    py_pkg_dir = repo_root / "packages" / "zemin-py"
    port = _find_free_port()

    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{py_pkg_dir}{os.pathsep}{existing_pp}" if existing_pp else str(py_pkg_dir)

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "zemin.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(tmp_path),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        base_url = f"http://127.0.0.1:{port}"
        deadline = time.time() + 20.0
        health_payload: dict[str, object] | None = None
        while time.time() < deadline:
            if proc.poll() is not None:
                out, err = proc.communicate(timeout=2)
                raise AssertionError(
                    f"uvicorn exited prematurely ({proc.returncode}): stdout={out!r} stderr={err!r}"
                )
            try:
                with urllib.request.urlopen(f"{base_url}/healthz", timeout=1.0) as resp:
                    if resp.status == 200:
                        health_payload = json.loads(resp.read().decode("utf-8"))
                        break
            except Exception:
                time.sleep(0.25)

        assert health_payload is not None, "uvicorn failed to respond on /healthz within timeout"
        assert health_payload.get("status") == "healthy"

        with urllib.request.urlopen(f"{base_url}/api/v1/system/metrics", timeout=3.0) as resp:
            assert resp.status == 200
            metrics = json.loads(resp.read().decode("utf-8"))
            assert metrics.get("status") == "ok"

        with urllib.request.urlopen(f"{base_url}/api/v1/data/provenance", timeout=3.0) as resp:
            assert resp.status == 200
            prov = json.loads(resp.read().decode("utf-8"))
            assert prov.get("status") == "real_data_active"
            assert isinstance(prov.get("datasets"), dict)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def test_out_of_raster_insar_sampling_does_not_clamp_edge_pixels(
    tmp_path: Path, monkeypatch
) -> None:
    """Outside buildings get 0.0 (not edge pixel 0.95) and accurate coverage metrics."""
    # Small 4x4 DPM raster covering lon [36.10, 36.14], lat [36.10, 36.14] with uniform value 0.95
    dpm_path = tmp_path / "synthetic_dpm.tif"
    raster_data = np.full((4, 4), 0.95, dtype=np.float32)
    transform = from_bounds(36.10, 36.10, 36.14, 36.14, 4, 4)
    with rasterio.open(
        dpm_path,
        "w",
        driver="GTiff",
        height=4,
        width=4,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
    ) as dst:
        dst.write(raster_data, 1)

    # 1) Direct tile_service sampler check: 1 inside point, 2 outside points
    from zemin import site_characterization

    monkeypatch.setattr(site_characterization, "REAL_DATA_DIR", tmp_path)
    # Create antakya_sentinel1_dpm_2023.tif alias inside tmp_path
    alias_tif = tmp_path / "antakya_sentinel1_dpm_2023.tif"
    alias_tif.write_bytes(dpm_path.read_bytes())

    sampled = tile_service._sample_insar_dpm_for_buildings(
        "antakya",
        np.array([36.12, 35.50, 36.80], dtype=np.float64),
        np.array([36.12, 35.50, 36.80], dtype=np.float64),
        7.6,
    )
    assert sampled is not None
    assert sampled[0] == pytest.approx(0.95, abs=1e-4)
    assert sampled[1] == pytest.approx(0.0, abs=1e-9)
    assert sampled[2] == pytest.approx(0.0, abs=1e-9)

    # 2) Full validation pipeline check: 10 inside + 10 outside buildings across longitudes
    bld_parquet = tmp_path / "buildings.parquet"
    val_parquet = tmp_path / "validation.parquet"

    con = duckdb.connect()
    try:
        con.execute("INSTALL spatial; LOAD spatial;")
        con.execute(
            """
            CREATE TABLE bld (
                building_id BIGINT,
                gers_id VARCHAR,
                mahalle_id VARCHAR,
                h3_res8 UBIGINT,
                centroid_lon DOUBLE,
                centroid_lat DOUBLE,
                footprint_area_m2 DOUBLE,
                floors TINYINT,
                height DOUBLE,
                year_built INTEGER,
                typology VARCHAR,
                has_soft_story BOOLEAN,
                vs30_ms DOUBLE,
                elevation_m DOUBLE,
                geometry GEOMETRY
            );
            CREATE TABLE val (
                lon DOUBLE,
                lat DOUBLE,
                damage_grade_gt INTEGER,
                is_collapsed BOOLEAN
            );
            """
        )
        for idx in range(20):
            inside = idx < 10
            if inside:
                lon = 36.105 + (idx * 0.003)
                lat = 36.120
            else:
                lon = 36.500 + ((idx - 10) * 0.01)
                lat = 36.500
            d = 0.0001
            wkt = (
                f"POLYGON(({lon - d} {lat - d}, {lon + d} {lat - d}, "
                f"{lon + d} {lat + d}, {lon - d} {lat + d}, {lon - d} {lat - d}))"
            )
            grade = 4 if idx % 3 == 0 else 1
            collapsed = idx % 3 == 0
            con.execute(
                f"""
                INSERT INTO bld VALUES (
                    ?, ?, 'M1', ?, ?, ?, 120.0, 4, 12.0, 2005, 'RC_Frame', FALSE,
                    320.0, 95.0, ST_GeomFromText('{wkt}')
                )
                """,
                [idx + 1, f"G_{idx + 1}", 613697600000000000 + (idx % 4), lon, lat],
            )
            con.execute(
                "INSERT INTO val VALUES (?, ?, ?, ?)",
                [lon, lat, grade, collapsed],
            )

        con.execute(f"COPY bld TO '{bld_parquet.as_posix()}' (FORMAT PARQUET)")
        con.execute(f"COPY val TO '{val_parquet.as_posix()}' (FORMAT PARQUET)")
    finally:
        con.close()

    res = validation.run_antakya_2023_validation(
        threshold=0.25,
        fast_mode=True,
        refresh=True,
        buildings_parquet=bld_parquet,
        validation_parquet=val_parquet,
        dpm_tif=dpm_path,
    )
    cov = res["insar_calibrated"]["insar_raster_coverage"]
    assert cov["in_bounds_buildings"] == 10
    assert cov["out_of_bounds_buildings"] == 10
    assert cov["in_bounds_pct"] == pytest.approx(50.0, abs=1e-2)
    assert res["match_coverage"]["insar_raster_coverage"] == cov
