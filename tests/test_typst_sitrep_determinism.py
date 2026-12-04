"""Tests for byte-deterministic Typst AFAD TAMP SitRep PDF, JSON, HTML & provenance outputs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from zemin.executive_report import generate_tamp_sitrep_bundle
from zemin.ops_pipeline import PROD_DATA_DIR, run_disaster_operations_pipeline

ANTAKYA_TRACE = [(36.12, 36.05), (36.18, 36.22), (36.24, 36.38)]


def test_typst_sitrep_determinism_watermark_and_sections(tmp_path: Path) -> None:
    """Two runs with fixed metadata yield byte-identical PDF SHA-256 and VERİ BEKLENİYOR note."""
    bld_p = PROD_DATA_DIR / "antakya_buildings.parquet"
    fac_p = PROD_DATA_DIR / "antakya_facilities.parquet"
    if not bld_p.exists():
        pytest.skip("Production Antakya assets missing")

    ops = run_disaster_operations_pipeline(
        "antakya",
        mag=7.8,
        fault_trace=ANTAKYA_TRACE,
        run_dir=tmp_path / "ops",
    )
    in_files = [bld_p, fac_p]

    rep1 = generate_tamp_sitrep_bundle(
        ops,
        tmp_path / "sitrep_1",
        run_id="antakya-tamp-001",
        created_utc="2026-11-23T12:00:00Z",
        insar_validation=None,
        input_files=in_files,
    )
    rep2 = generate_tamp_sitrep_bundle(
        ops,
        tmp_path / "sitrep_2",
        run_id="antakya-tamp-001",
        created_utc="2026-11-23T12:00:00Z",
        insar_validation=None,
        input_files=in_files,
    )

    assert rep2["compile_ms"] < 500.0
    assert rep1["pdf_sha256"] == rep2["pdf_sha256"]
    assert Path(rep1["pdf_path"]).read_bytes() == Path(rep2["pdf_path"]).read_bytes()
    assert Path(rep1["pdf_path"]).read_bytes().startswith(b"%PDF-")

    typ_txt = Path(rep1["typ_path"]).read_text(encoding="utf-8")
    html_txt = Path(rep1["html_path"]).read_text(encoding="utf-8")
    sitrep_json = json.loads(Path(rep1["json_path"]).read_text(encoding="utf-8"))
    prov_json = json.loads(Path(rep1["provenance_path"]).read_text(encoding="utf-8"))

    assert rep1["insar_status"] == "VERİ BEKLENİYOR"
    assert "VERİ BEKLENİYOR" in typ_txt
    assert "VERİ BEKLENİYOR" in html_txt
    assert sitrep_json["insar_status"] == "VERİ BEKLENİYOR"
    assert len(sitrep_json["sections"]) == 6
    assert prov_json["pdf_sha256"] == rep1["pdf_sha256"]
    assert len(prov_json["input_files"]) == 2

    # With InSAR validation supplied, report switches cleanly to DOĞRULANDI
    rep_insar = generate_tamp_sitrep_bundle(
        ops,
        tmp_path / "sitrep_insar",
        run_id="antakya-tamp-002",
        created_utc="2026-11-23T12:00:00Z",
        insar_validation={
            "matched_buildings": 20217,
            "calibrated_collapse": {"roc_auc": 0.60, "ece_10bin": 0.026, "brier_score": 0.143},
            "calibrated_severe_ds3_plus": {"roc_auc": 0.65, "precision_at_k": {"500": 0.72}},
        },
        input_files=in_files,
    )
    assert rep_insar["insar_status"] == "DOĞRULANDI"
    assert "VERİ BEKLENİYOR" not in Path(rep_insar["typ_path"]).read_text(encoding="utf-8")
