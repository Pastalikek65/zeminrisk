"""Round 1 E2E verification: single Antakya scenario traceability & isolation."""

from __future__ import annotations

import io
import json
import math
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PY_PKG = ROOT / "packages" / "zemin-py"
if str(PY_PKG) not in sys.path:
    sys.path.insert(0, str(PY_PKG))

from zemin.api import app  # noqa: E402
from zemin.ops_pipeline import PROD_DATA_DIR  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (PROD_DATA_DIR / "antakya_buildings.parquet").exists(),
    reason="Production Antakya GeoParquet absent in clean checkout",
)

client = TestClient(app)


def _latlon_to_tile(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    n = 2**zoom
    x = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return x, y


def test_antakya_e2e_traceability_assess_map_detail_export() -> None:
    """Verify assess -> MVT tile -> query -> building detail -> ZIP export traceability."""
    r_prov = client.get("/api/v1/data/provenance")
    assert r_prov.status_code == 200
    expected_version = r_prov.json().get("generated_at_utc") or "local-prod"

    r_assess = client.post(
        "/api/v1/city/assess",
        json={
            "region": "antakya",
            "scenario_key": "pazarcik",
            "magnitude": 7.8,
            "depth_km": 8.6,
            "fault_mechanism": "strike-slip",
            "occupancy": "NIGHT",
            "fast_mode": True,
        },
    )
    assert r_assess.status_code == 200
    assess = r_assess.json()
    sid = assess["scenario_id"]
    assert assess["data_origin"] == "model"
    assert assess["dataset_version"] == expected_version
    assert assess["fault_source"] == "usgs_2023_rupture:pazarcik"
    assert assess["engine_inputs"]["scenario_key"] == "pazarcik"

    # Map tile for the exact scenario_id
    tx, ty = _latlon_to_tile(36.160, 36.202, 15)
    r_mvt = client.get(f"/api/v1/tiles/antakya/{sid}/15/{tx}/{ty}.mvt")
    assert r_mvt.status_code == 200
    assert b"buildings" in r_mvt.content

    # Inventory query carries matching scenario_id & provenance
    r_query = client.get(
        f"/api/v1/city/antakya/buildings/query?scenario_id={sid}&limit=5"
    )
    assert r_query.status_code == 200
    q_data = r_query.json()
    assert q_data["scenario_id"] == sid
    assert q_data["dataset_version"] == expected_version
    assert q_data["fault_source"] == "usgs_2023_rupture:pazarcik"
    assert len(q_data["items"]) >= 1

    # Single building dossier carries matching scenario_id, data_origin & fault_source
    bld = q_data["items"][0]
    r_det = client.get(
        f"/api/v1/city/antakya/buildings/{bld['id']}?scenario_id={sid}"
    )
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["scenario_id"] == sid
    assert det["data_origin"] == "model"
    assert det["dataset_version"] == expected_version
    assert det["fault_source"] == "usgs_2023_rupture:pazarcik"
    assert det["pga_g"] == bld["pga_g"]

    # Export bundle preserves the exact scenario_id & engine_inputs
    r_zip = client.get(
        f"/api/v1/export/scenario-pack.zip?pga_g={assess['max_pga_g']}&region=antakya&scenario_id={sid}"
    )
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
        assert "scenario_provenance.json" in zf.namelist()
        prov = json.loads(zf.read("scenario_provenance.json").decode("utf-8"))
        assert prov["scenario_id"] == sid
        assert prov["data_origin"] == "model"
        assert prov["dataset_version"] == expected_version
        assert prov["fault_source"] == "usgs_2023_rupture:pazarcik"
        assert prov["engine_inputs"]["scenario_key"] == "pazarcik"


def test_antakya_different_settings_never_mix() -> None:
    """Two Antakya runs with different settings produce distinct scenario_ids without mixing."""
    base_req = {
        "region": "antakya",
        "scenario_key": "pazarcik",
        "magnitude": 7.5,
        "depth_km": 10.0,
        "occupancy": "NIGHT",
        "fast_mode": True,
    }
    res_ss = client.post(
        "/api/v1/city/assess",
        json={**base_req, "fault_mechanism": "strike-slip", "use_csm": False},
    ).json()
    res_norm_csm = client.post(
        "/api/v1/city/assess",
        json={**base_req, "fault_mechanism": "normal", "use_csm": True},
    ).json()

    sid_1 = res_ss["scenario_id"]
    sid_2 = res_norm_csm["scenario_id"]
    assert sid_1 != sid_2
    assert res_ss["engine_inputs"]["fault_mechanism"] == "strike-slip"
    assert res_norm_csm["engine_inputs"]["fault_mechanism"] == "normal"
    assert res_norm_csm["engine_inputs"]["use_csm"] is True

    # Query first scenario AFTER running second: risk arrays & provenance must stay isolated
    q1 = client.get(f"/api/v1/city/antakya/buildings/query?scenario_id={sid_1}&limit=1").json()
    q2 = client.get(f"/api/v1/city/antakya/buildings/query?scenario_id={sid_2}&limit=1").json()
    assert q1["scenario_id"] == sid_1
    assert q2["scenario_id"] == sid_2

    bld1 = client.get(
        f"/api/v1/city/antakya/buildings/{q1['items'][0]['id']}?scenario_id={sid_1}"
    ).json()
    bld2 = client.get(
        f"/api/v1/city/antakya/buildings/{q1['items'][0]['id']}?scenario_id={sid_2}"
    ).json()
    assert bld1["scenario_id"] == sid_1
    assert bld2["scenario_id"] == sid_2
    # Normal vs Strike-Slip shifts ASB14 ground motion on the exact same building
    assert bld1["pga_g"] != bld2["pga_g"]
