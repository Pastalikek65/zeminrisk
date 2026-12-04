"""Reference tests for OpenQuake ASB14 parity, custom faults, and Pazarcik stations."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PY_PKG = ROOT / "packages" / "zemin-py"
if str(PY_PKG) not in sys.path:
    sys.path.insert(0, str(PY_PKG))

import zemin_core  # noqa: E402  # type: ignore[import-untyped]
from zemin.api import app, evaluate_asb14_python_fallback  # noqa: E402
from zemin.tile_service import resolve_fault_trace_with_source  # noqa: E402

GOLDEN_PATH = ROOT / "tests" / "fixtures" / "oq_gmpe_golden.json"
client = TestClient(app)


def _mechanism_from_rake(rake: float) -> str:
    if 30.0 <= rake <= 150.0:
        return "reverse"
    if -120.0 <= rake <= -60.0:
        return "normal"
    return "strike-slip"


def test_rust_calc_gmpe_and_eval_model_match_openquake_asb14_1000pt() -> None:
    """Both zemin_core.calc_gmpe and zemin_core.eval_gmpe_model must match OpenQuake < 1e-4."""
    root = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    n = int(root["n"])
    inp = root["inputs"]
    asb = root["models"]["ASB14"]

    max_rel_pga = 0.0
    max_rel_pgv = 0.0
    max_rel_sa03 = 0.0
    max_rel_sa10 = 0.0
    max_rel_sig = 0.0

    for i in range(n):
        mw = float(inp["mag"][i])
        rake = float(inp["rake"][i])
        depth = float(inp["hypo_depth"][i])
        vs30 = float(inp["vs30"][i])
        r_jb = float(inp["rjb"][i])
        mech = _mechanism_from_rake(rake)

        raw = json.loads(
            zemin_core.calc_gmpe(mw, depth, mech != "normal", vs30, r_jb, mech)
        )
        oq_pga = float(asb["PGA"]["median"][i])
        oq_sig = float(asb["PGA"]["sigma"][i])
        oq_pgv = float(asb["PGV"]["median"][i])
        oq_sa03 = float(asb["SA_0.3"]["median"][i])
        oq_sa10 = float(asb["SA_1.0"]["median"][i])

        max_rel_pga = max(max_rel_pga, abs(float(raw["pga_g"]) - oq_pga) / max(1e-12, oq_pga))
        max_rel_sig = max(max_rel_sig, abs(float(raw["sigma_ln"]) - oq_sig) / max(1e-12, oq_sig))
        max_rel_pgv = max(max_rel_pgv, abs(float(raw["pgv_cms"]) - oq_pgv) / max(1e-12, oq_pgv))
        max_rel_sa03 = max(
            max_rel_sa03, abs(float(raw["sa_03s_g"]) - oq_sa03) / max(1e-12, oq_sa03)
        )
        max_rel_sa10 = max(
            max_rel_sa10, abs(float(raw["sa_10s_g"]) - oq_sa10) / max(1e-12, oq_sa10)
        )

    assert max_rel_pga < 1e-4, f"max_rel_pga={max_rel_pga}"
    assert max_rel_sig < 1e-4, f"max_rel_sig={max_rel_sig}"
    assert max_rel_pgv < 1e-4, f"max_rel_pgv={max_rel_pgv}"
    assert max_rel_sa03 < 1e-4, f"max_rel_sa03={max_rel_sa03}"
    assert max_rel_sa10 < 1e-4, f"max_rel_sa10={max_rel_sa10}"


def test_python_fallback_matches_openquake_asb14_1000pt() -> None:
    """Pure-Python ASB14 fallback must also match OpenQuake AkkarEtAlRjb2014 < 1e-4."""
    root = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    n = int(root["n"])
    inp = root["inputs"]
    asb = root["models"]["ASB14"]

    max_rel_pga = 0.0
    max_rel_pgv = 0.0
    max_rel_sig = 0.0
    for i in range(n):
        mw = float(inp["mag"][i])
        mech = _mechanism_from_rake(float(inp["rake"][i]))
        r_jb = float(inp["rjb"][i])
        vs30 = float(inp["vs30"][i])
        pga_py, pgv_py, sig_py = evaluate_asb14_python_fallback(mw, r_jb, vs30, mech)

        oq_pga = float(asb["PGA"]["median"][i])
        oq_pgv = float(asb["PGV"]["median"][i])
        oq_sig = float(asb["PGA"]["sigma"][i])
        max_rel_pga = max(max_rel_pga, abs(pga_py - oq_pga) / max(1e-12, oq_pga))
        max_rel_pgv = max(max_rel_pgv, abs(pgv_py - oq_pgv) / max(1e-12, oq_pgv))
        max_rel_sig = max(max_rel_sig, abs(sig_py - oq_sig) / max(1e-12, oq_sig))

    assert max_rel_pga < 1e-4
    assert max_rel_pgv < 1e-4
    assert max_rel_sig < 1e-4


def test_custom_scenario_fault_selection_and_engine_inputs() -> None:
    """Custom scenarios must honor custom epicenter/fault_trace and expose engine_inputs."""
    # 1. Istanbul custom epicenter far from Marmara Kumburgaz must NOT hijack Marmara trace
    ist_trace, ist_src = resolve_fault_trace_with_source(
        "istanbul",
        scenario_key="custom",
        epicenter_lon=29.55,
        epicenter_lat=41.20,
        magnitude=6.4,
    )
    assert ist_src in {"gem_mta_nearest_clipped", "wells_coppersmith_epicenter"}
    mean_lon = sum(p[0] for p in ist_trace) / len(ist_trace)
    mean_lat = sum(p[1] for p in ist_trace) / len(ist_trace)
    assert abs(mean_lon - 29.55) < 0.25
    assert abs(mean_lat - 41.20) < 0.25
    assert (28.05, 40.86) not in ist_trace

    # 2. Explicit user-drawn trace takes top precedence
    drawn = [(28.90, 41.02), (29.02, 41.04), (29.12, 41.05)]
    tr_drawn, src_drawn = resolve_fault_trace_with_source(
        "istanbul", scenario_key="custom", fault_trace=drawn
    )
    assert src_drawn == "user_drawn_trace"
    assert tr_drawn == drawn

    # 3. Custom ShakeMap near Antakya must NOT assimilate 2023 Pazarcik stations
    resp = client.post(
        "/api/v1/shakemap/simulate",
        json={
            "magnitude": 7.6,
            "depth_km": 12.0,
            "epicenter_lat": 36.25,
            "epicenter_lon": 36.20,
            "fault_mechanism": "strike-slip",
            "scenario_key": "custom",
            "default_vs30": 360.0,
            "grid_resolution": 16,
            "assimilate_stations": True,
        },
    )
    assert resp.status_code == 200
    meta = resp.json()["metadata"]
    assert meta["stations_assimilated"] == 0
    assert meta["fault_source"] != "usgs_2023_rupture:pazarcik"
    assert "engine_inputs" in meta
    assert meta["engine_inputs"]["scenario_key"] == "custom"
    assert meta["engine_inputs"]["gmpe_model"].startswith("ASB14")


def test_pazarcik_station_validation_endpoint() -> None:
    """GET /api/v1/validation/pazarcik-stations compares Mw 7.8 predictions to 257 stations."""
    resp = client.get("/api/v1/validation/pazarcik-stations")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert data["station_count"] == 257
    assert "sources" in data
    assert "TK" in data["sources"]["networks"]["counts"]
    assert "KO" in data["sources"]["networks"]["counts"]

    all_m = data["metrics_unconditioned_asb14"]["all_stations"]
    nf_m = data["metrics_unconditioned_asb14"]["near_field_rjb_lte_50km"]
    loo_m = data["metrics_loo_kriging_conditioned"]

    assert all_m["count"] == 257
    assert nf_m["count"] > 10
    assert 0.0 < all_m["rmse_ln_pga"] < 2.0
    assert 40.0 <= all_m["within_2_sigma_pct"] <= 100.0
    # Leave-one-out Residual Kriging should tighten RMSE compared to unconditioned ASB14
    assert loo_m["rmse_ln_pga"] < all_m["rmse_ln_pga"]
    assert len(data["key_stations"]) >= 10


def test_multi_event_2023_station_benchmark_frozen_settings() -> None:
    """Multi-event benchmark evaluates Pazarcik, Elbistan & Defne under frozen settings."""
    resp = client.get("/api/v1/validation/2023-stations")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "success"
    assert payload["frozen_settings"]["per_event_tuning"] is False
    assert payload["frozen_settings"]["kriging_correlation_length_km"] == 30.0
    assert payload["frozen_settings"]["kriging_prior_sigma_source"] == "gmpe_sigma_ln"
    assert payload["frozen_settings"]["kriging_nugget_fraction"] == 0.10

    expected_counts = {"pazarcik": 257, "elbistan": 74, "defne": 14}
    for key, exp_count in expected_counts.items():
        ev = payload["events"][key]
        assert ev["station_count"] == exp_count
        u_all = ev["metrics_unconditioned_asb14"]["all_stations"]
        k_all = ev["metrics_loo_kriging_conditioned"]
        assert u_all["count"] == exp_count
        assert u_all["mean_pred_sigma_ln"] > 0.0
        assert k_all["mean_pred_sigma_ln"] > 0.0
        # Calibrated ShakeMap MVN predictive variance preserves >=90% ±2σ coverage & ~1.0 std(z)
        assert 90.0 <= k_all["within_2_sigma_pct"] <= 100.0
        assert 0.8 <= k_all["std_z_score"] <= 1.25
        assert "metrics_loo_kriging_near_field_50km" in ev

    # Defne has no stations within 30km of each other in near field: recovers GMPE prior sigma
    defne_u = payload["events"]["defne"]["metrics_unconditioned_asb14"]["all_stations"]
    defne_k = payload["events"]["defne"]["metrics_loo_kriging_conditioned"]
    assert abs(defne_k["mean_pred_sigma_ln"] - defne_u["mean_pred_sigma_ln"]) < 0.01

    for key, exp_count in (("elbistan", 74), ("defne", 14)):
        ev_resp = client.get(f"/api/v1/validation/2023-stations?event={key}")
        assert ev_resp.status_code == 200
        assert ev_resp.json()["station_count"] == exp_count

