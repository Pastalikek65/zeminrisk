"""Round 2 tests: field access, job load behavior, alert idempotency & validation provenance."""

from __future__ import annotations

import os
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PY_PKG = ROOT / "packages" / "zemin-py"
if str(PY_PKG) not in sys.path:
    sys.path.insert(0, str(PY_PKG))

import zemin.api as zapi  # noqa: E402
from zemin.field_inspection import list_field_inspections, submit_field_inspection  # noqa: E402
from zemin.ops_pipeline import PROD_DATA_DIR  # noqa: E402

client = TestClient(zapi.app)


def test_field_inspection_auth_filters_and_wal_concurrency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify API key guard, filtered query params, and concurrent SQLite WAL writes."""
    db_file = tmp_path / "wal_field.sqlite"
    http_db = tmp_path / "http_field.sqlite"
    monkeypatch.setattr("zemin.field_inspection.DEFAULT_FIELD_DB_PATH", http_db)

    def _write_one(idx: int) -> dict[str, object]:
        tag = "RED" if idx % 2 == 0 else "GREEN"
        ds = 4 if tag == "RED" else 0
        return submit_field_inspection(
            "antakya",
            f"BLD_WAL_{idx}",
            tag,
            ds,
            inspector_id=f"INSP_{idx}",
            db_path=db_file,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_write_one, range(8)))
    assert len(results) == 8

    reds = list_field_inspections("antakya", atc20_tag="RED", db_path=db_file)
    assert len(reds) == 4
    assert all(r["atc20_tag"] == "RED" for r in reds)
    single = list_field_inspections("antakya", building_id="BLD_WAL_3", db_path=db_file)
    assert len(single) == 1
    assert single[0]["building_id"] == "BLD_WAL_3"

    # API key auth check on HTTP POST + filtered GET
    prev = os.environ.get("ZEMIN_API_KEY")
    os.environ["ZEMIN_API_KEY"] = "round2-secret-key"
    try:
        r_unauth = client.post(
            "/api/v1/field/inspections",
            json={
                "region": "antakya",
                "building_id": "BLD_AUTH_1",
                "atc20_tag": "RED",
                "observed_ds": 4,
            },
        )
        assert r_unauth.status_code == 401

        r_ok = client.post(
            "/api/v1/field/inspections",
            headers={"X-API-Key": "round2-secret-key"},
            json={
                "region": "antakya",
                "building_id": "BLD_AUTH_1",
                "atc20_tag": "RED",
                "observed_ds": 4,
            },
        )
        assert r_ok.status_code == 200
        r_get_unauth = client.get("/api/v1/field/inspections?region=antakya&building_id=BLD_AUTH_1")
        assert r_get_unauth.status_code == 401
        r_get = client.get(
            "/api/v1/field/inspections?region=antakya&building_id=BLD_AUTH_1",
            headers={"X-API-Key": "round2-secret-key"},
        )
        assert r_get.status_code == 200
        assert r_get.json()["count"] >= 1
    finally:
        if prev is None:
            os.environ.pop("ZEMIN_API_KEY", None)
        else:
            os.environ["ZEMIN_API_KEY"] = prev


def test_job_store_preserves_active_jobs_and_applies_backpressure() -> None:
    """Under burst load, active jobs are never evicted and saturation returns HTTP 429."""
    with zapi._JOB_LOCK:
        saved = dict(zapi._JOB_STORE)
        zapi._JOB_STORE.clear()
        try:
            # Fill with 32 jobs: first 2 active, remaining 30 completed
            for i in range(32):
                jid = f"load_{i}"
                zapi._JOB_STORE[jid] = {
                    "job_id": jid,
                    "job_type": "assess",
                    "region": "antakya",
                    "status": "running" if i < 2 else "completed",
                    "progress_pct": 50 if i < 2 else 100,
                    "stage": "running" if i < 2 else "done",
                    "result": None,
                    "error": None,
                    "updated_at_epoch": 1.0,
                }
            zapi._JOB_STORE["load_32"] = {
                "job_id": "load_32",
                "job_type": "assess",
                "region": "antakya",
                "status": "completed",
                "progress_pct": 100,
                "stage": "done",
                "result": None,
                "error": None,
                "updated_at_epoch": 2.0,
            }
            zapi._evict_finished_jobs_locked()
            assert "load_0" in zapi._JOB_STORE
            assert "load_1" in zapi._JOB_STORE
            assert "load_2" not in zapi._JOB_STORE

            # Fill up to _MAX_ACTIVE_JOBS active entries -> next submit must return 429
            zapi._JOB_STORE.clear()
            for i in range(zapi._MAX_ACTIVE_JOBS):
                jid = f"sat_{i}"
                zapi._JOB_STORE[jid] = {
                    "job_id": jid,
                    "job_type": "assess",
                    "region": "antakya",
                    "status": "queued",
                    "progress_pct": 0,
                    "stage": "queued",
                    "result": None,
                    "error": None,
                    "updated_at_epoch": 1.0,
                }
        finally:
            pass

    try:
        r_sat = client.post(
            "/api/v1/city/jobs",
            json={"region": "antakya", "job_type": "assess", "magnitude": 7.0},
        )
        assert r_sat.status_code == 429
        r_list = client.get("/api/v1/city/jobs")
        assert r_list.status_code == 200
        assert r_list.json()["active_jobs"] == zapi._MAX_ACTIVE_JOBS
    finally:
        with zapi._JOB_LOCK:
            zapi._JOB_STORE.clear()
            zapi._JOB_STORE.update(saved)


def test_realtime_alert_redelivery_is_idempotent() -> None:
    """Retrying an identical alert event_id increments delivery_attempts without duplicating."""
    ev_id = f"RT_RETRY_{uuid.uuid4().hex[:8]}"
    payload = {
        "event_id": ev_id,
        "magnitude": 5.9,
        "lat": 36.20,
        "lon": 36.15,
        "depth_km": 10.0,
        "location_name": "Antakya Retry Test",
        "max_pga_g": 0.25,
        "max_mmi": 6.8,
        "severity": "Severe",
        "trigger_city_assess": False,
    }
    r1 = client.post("/api/v1/realtime/ingest-event", json=payload)
    assert r1.status_code == 200
    assert r1.json()["deduplicated"] is False
    assert r1.json()["event"]["delivery_attempts"] == 1

    r2 = client.post("/api/v1/realtime/ingest-event", json=payload)
    assert r2.status_code == 200
    assert r2.json()["deduplicated"] is True
    assert r2.json()["event"]["delivery_attempts"] == 2

    events = client.get("/api/v1/realtime/events?limit=50").json()["events"]
    assert sum(1 for e in events if e["event_id"] == ev_id) == 1


@pytest.mark.skipif(
    not (
        (PROD_DATA_DIR / "antakya_buildings.parquet").exists()
        and (PROD_DATA_DIR / "antakya_2023_validation.parquet").exists()
    ),
    reason="Production Antakya validation GeoParquet absent in clean checkout",
)
def test_validation_carries_version_coverage_and_uncertainty() -> None:
    """Validation endpoint exposes dataset_version, match_coverage, and uncertainty_summary."""
    r = client.get("/api/v1/validation/antakya-2023?fast_mode=true")
    assert r.status_code == 200
    data = r.json()
    assert data["dataset_version"]
    cov = data["match_coverage"]
    assert cov["matched_buildings"] == data["matched_buildings"]
    assert cov["total_validation_points"] == data["total_validation_points"]
    assert 0.0 < cov["coverage_pct"] <= 100.0
    unc = data["uncertainty_summary"]
    assert unc["physics_brier"] >= 0.0
    assert unc["physics_ece"] >= 0.0
    assert unc["spatial_cv_folds"] == 5
