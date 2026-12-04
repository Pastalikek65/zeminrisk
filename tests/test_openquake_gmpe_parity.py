"""Cross-verification of cleanroom Rust GMPEs & Logic Tree against OpenQuake golden fixtures."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
import zemin_core  # type: ignore[import-not-found]

GOLDEN_PATH = Path(__file__).resolve().parent / "fixtures" / "oq_gmpe_golden.json"


def _imt_to_query(imt_key: str) -> str:
    if imt_key == "PGA":
        return "pga"
    if imt_key == "PGV":
        return "pgv"
    if imt_key.startswith("SA_"):
        return f"sa({imt_key[3:]})"
    raise ValueError(f"Unexpected golden IMT key: {imt_key}")


def test_openquake_gmpe_50pt_7models_9imts_parity() -> None:
    """Verify Rust eval_gmpe_model matches OpenQuake golden medians & sigmas within 1e-4."""
    assert GOLDEN_PATH.exists(), f"Missing OpenQuake golden fixture: {GOLDEN_PATH}"
    golden: dict[str, Any] = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    inp = golden["inputs"]
    models: dict[str, Any] = golden["models"]
    imt_keys: list[str] = golden["imt_keys"]

    n_check = min(50, int(golden["n"]))
    assert n_check == 50

    for idx in range(n_check):
        mag = float(inp["mag"][idx])
        rake = float(inp["rake"][idx])
        dip = float(inp["dip"][idx])
        ztor = float(inp["ztor"][idx])
        hypo_depth = float(inp["hypo_depth"][idx])
        width = float(inp["width"][idx])
        rjb = float(inp["rjb"][idx])
        rrup = float(inp["rrup"][idx])
        rx = float(inp["rx"][idx])
        ry0 = float(inp["ry0"][idx])
        vs30 = float(inp["vs30"][idx])
        vs30_meas = bool(inp["vs30measured"][idx])
        z1pt0 = inp["z1pt0_m"][idx]
        z2pt5 = inp["z2pt5_km"][idx]

        for model_name, model_data in models.items():
            for imt_key in imt_keys:
                expected = model_data[imt_key]
                exp_med = float(expected["median"][idx])
                exp_sig = float(expected["sigma"][idx])

                ev = json.loads(
                    zemin_core.eval_gmpe_model(
                        model_name,
                        _imt_to_query(imt_key),
                        mag,
                        rake,
                        dip,
                        ztor,
                        hypo_depth,
                        width,
                        rjb,
                        rrup,
                        rx,
                        ry0,
                        vs30,
                        vs30_meas,
                        z1pt0,
                        z2pt5,
                    )
                )
                med_rel = abs(ev["median"] - exp_med) / max(abs(exp_med), 1e-12)
                sig_rel = abs(ev["sigma_total"] - exp_sig) / max(abs(exp_sig), 1e-12)
                assert med_rel < 1e-4, (
                    f"{model_name} {imt_key} idx={idx} median: got={ev['median']}, exp={exp_med}"
                )
                assert sig_rel < 1e-4, (
                    f"{model_name} {imt_key} idx={idx} sigma: "
                    f"got={ev['sigma_total']}, exp={exp_sig}"
                )


def test_logic_tree_quantiles_variance_and_flags() -> None:
    """Verify CBR Logic Tree quantiles, weight checks, basin proxy, & extrapolation flags."""
    res_default = json.loads(
        zemin_core.eval_logic_tree(
            "pga",
            7.0,
            0.0,
            90.0,
            1.0,
            10.0,
            15.0,
            15.0,
            15.05,
            15.0,
            0.0,
            400.0,
            None,
            False,
            None,
            None,
        )
    )
    assert math.isfinite(res_default["mu_mix"])
    assert math.isfinite(res_default["sigma_total"])
    assert 0.0 < res_default["p16"] < res_default["p50"] < res_default["p84"]
    assert res_default["basin_proxy_used"] is True
    assert res_default["extrapolation_warning"] is False

    # Explicit Z1.0 and Z2.5 disable basin proxy fallback
    res_explicit = json.loads(
        zemin_core.eval_logic_tree(
            "sa(1.0)",
            6.8,
            0.0,
            90.0,
            1.0,
            10.0,
            15.0,
            15.0,
            15.05,
            15.0,
            0.0,
            350.0,
            None,
            True,
            250.0,
            1.4,
        )
    )
    assert res_explicit["basin_proxy_used"] is False
    assert 0.0 < res_explicit["p16"] < res_explicit["p50"] < res_explicit["p84"]

    # Out-of-bounds magnitude / distance set extrapolation_warning
    res_extrap_m = json.loads(
        zemin_core.eval_logic_tree(
            "pga", 8.8, 0.0, 90.0, 1.0, 12.0, 20.0, 25.0, 25.0, 25.0, 0.0, 400.0
        )
    )
    assert res_extrap_m["extrapolation_warning"] is True
    assert math.isfinite(res_extrap_m["p50"])

    res_extrap_r = json.loads(
        zemin_core.eval_logic_tree(
            "pga", 7.0, 0.0, 90.0, 1.0, 12.0, 15.0, 350.0, 350.2, 350.0, 0.0, 400.0
        )
    )
    assert res_extrap_r["extrapolation_warning"] is True

    # Single-branch delta weight [1, 0, ...] matches ASB14 exactly
    single = json.loads(
        zemin_core.eval_logic_tree(
            "pga", 7.2, 0.0, 85.0, 1.0, 12.0, 16.0, 12.0, 12.1, 12.0, 0.0, 320.0,
            [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        )
    )
    asb = json.loads(
        zemin_core.eval_gmpe_model(
            "ASB14", "pga", 7.2, 0.0, 85.0, 1.0, 12.0, 16.0, 12.0, 12.1, 12.0, 0.0, 320.0
        )
    )
    assert single["p50"] == pytest.approx(asb["median"], rel=1e-12)
    assert single["sigma_total"] == pytest.approx(asb["sigma_total"], rel=1e-12)


@pytest.mark.parametrize(
    "bad_weights",
    [
        [0.5, 0.5, 0.0, 0.0, 0.0, 0.0, 0.5],  # sum = 1.5
        [0.2, 0.2, 0.2, 0.2, 0.1, 0.1, -0.05],  # negative
        [0.5, 0.5],  # wrong arity
    ],
)
def test_logic_tree_rejects_invalid_weights(bad_weights: list[float]) -> None:
    """InvalidLogicTreeWeights raises ValueError cleanly."""
    with pytest.raises(ValueError, match="InvalidLogicTreeWeights"):
        zemin_core.eval_logic_tree(
            "pga", 7.0, 0.0, 90.0, 1.0, 10.0, 15.0, 10.0, 10.1, 10.0, 0.0, 400.0, bad_weights
        )
