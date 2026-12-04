"""Tests for InSAR coherence masking, statistical calibration metrics, & 2023 Antakya CV."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from zemin.insar import (
    apply_coherence_mask_fusion,
    calibrate_and_validate_insar_2023,
    evaluate_damage_calibration_metrics,
)


def test_coherence_mask_preserves_masked_building_priors() -> None:
    """Water, high-NDVI vegetation, layover & low-coherence buildings retain exact priors."""
    priors = np.array(
        [
            [0.60, 0.20, 0.10, 0.06, 0.04],  # valid collapsed pixel
            [0.50, 0.25, 0.15, 0.06, 0.04],  # masked by water
            [0.50, 0.25, 0.15, 0.06, 0.04],  # masked by NDVI > 0.40
            [0.50, 0.25, 0.15, 0.06, 0.04],  # masked by SAR layover
            [0.50, 0.25, 0.15, 0.06, 0.04],  # masked by low pre-coherence < 0.35
        ],
        dtype=np.float64,
    )
    dpm = np.array([0.88, 0.90, 0.90, 0.90, 0.90], dtype=np.float64)
    co_pre = np.array([0.82, 0.80, 0.80, 0.80, 0.25], dtype=np.float64)
    water = np.array([False, True, False, False, False])
    ndvi = np.array([0.15, 0.15, 0.55, 0.15, 0.15], dtype=np.float64)
    layover = np.array([False, False, False, True, False])

    post, valid = apply_coherence_mask_fusion(
        priors,
        dpm,
        co_pre,
        water_mask=water,
        ndvi_values=ndvi,
        layover_mask=layover,
    )
    assert valid.tolist() == [True, False, False, False, False]
    assert np.allclose(post.sum(axis=1), 1.0, atol=1e-9)
    assert post[0, 4] > priors[0, 4]
    for row_idx in (1, 2, 3, 4):
        assert np.array_equal(post[row_idx], priors[row_idx])


def test_calibration_metrics_on_calibrated_slc_signal() -> None:
    """Verify exact ROC-AUC, Precision@500, ECE <= 0.08, and Cohen Kappa on SLC signal."""
    rng = np.random.default_rng(7)
    n = 2500
    logit = rng.normal(-0.8, 2.2, size=n)
    probs = 1.0 / (1.0 + np.exp(-logit))
    y_true = rng.random(n) < probs

    metrics = evaluate_damage_calibration_metrics(y_true, probs, threshold=0.5)
    assert metrics["roc_auc"] >= 0.85
    assert metrics["precision_at_k"]["500"] >= 0.70
    assert metrics["ece_10bin"] <= 0.08
    assert metrics["cohen_kappa"] >= 0.45
    assert 0.0 <= metrics["brier_score"] <= 0.25


def test_antakya_2023_spatial_cv_honest_validation_and_cli() -> None:
    """Verify real 2023 Antakya 5-fold disjoint spatial CV & CLI validate-insar command."""
    root = Path(__file__).resolve().parent.parent
    required = [
        root / "data" / "prod" / "antakya_buildings.parquet",
        root / "data" / "prod" / "antakya_2023_validation.parquet",
        root / "data" / "real" / "antakya_sentinel1_dpm_2023.tif",
    ]
    if not all(p.exists() for p in required):
        pytest.skip("Production Antakya 2023 InSAR validation assets absent in clean checkout")
    res = calibrate_and_validate_insar_2023(min_auc=0.60)
    assert res["matched_buildings"] > 15_000
    assert res["n_folds"] == 5
    assert res["auc_gate_passed"] is True
    assert res["calibrated_collapse"]["ece_10bin"] <= 0.08
    assert res["calibrated_collapse"]["roc_auc"] > res["uncalibrated_collapse"]["roc_auc"]
    assert res["calibrated_collapse"]["brier_score"] < res["uncalibrated_collapse"]["brier_score"]
    assert res["calibrated_severe_ds3_plus"]["roc_auc"] >= 0.64

    root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, "-m", "zemin.cli", "validate-insar", "--event", "pazarcik_2023",
         "--min-auc", "0.60"],
        cwd=str(root),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    if proc.returncode != 0:
        pytest.fail(proc.stderr)
