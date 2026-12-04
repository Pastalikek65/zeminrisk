"""ATC-20 Rapid Field Damage Inspection CRUD & Conjugate Beta Bayesian Calibration."""

from __future__ import annotations

import math
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_FIELD_DB_PATH = Path(__file__).resolve().parents[3] / "data" / "field_inspections.sqlite"
_DB_LOCK = threading.Lock()
_VALID_TAGS = {"GREEN", "YELLOW", "RED"}


def _resolve_db_path(db_path: Path | None) -> Path:
    path = Path(db_path) if db_path is not None else DEFAULT_FIELD_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS field_inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            region TEXT NOT NULL,
            building_id TEXT NOT NULL,
            inspector_id TEXT NOT NULL,
            atc20_tag TEXT NOT NULL,
            observed_ds INTEGER NOT NULL,
            predicted_collapse_prob REAL NOT NULL,
            lon REAL,
            lat REAL,
            notes TEXT NOT NULL DEFAULT '',
            created_at_utc TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_field_region ON field_inspections(region, id DESC)"
    )
    return conn


def submit_field_inspection(
    region: str,
    building_id: str,
    atc20_tag: str,
    observed_ds: int,
    *,
    inspector_id: str = "AFAD-FIELD-01",
    predicted_collapse_prob: float = 0.15,
    lon: float | None = None,
    lat: float | None = None,
    notes: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Persist one ATC-20 rapid post-earthquake field observation to SQLite."""
    reg = region.strip().lower()
    if not reg:
        raise ValueError("region must be non-empty")
    tag = atc20_tag.strip().upper()
    if tag not in _VALID_TAGS:
        raise ValueError(f"Invalid ATC-20 tag '{atc20_tag}'. Expected GREEN, YELLOW, or RED.")
    ds_val = int(observed_ds)
    if ds_val < 0 or ds_val > 4:
        raise ValueError(f"observed_ds must be in [0, 4], got {observed_ds}")
    pred = max(0.0, min(1.0, float(predicted_collapse_prob)))
    created_at = datetime.now(tz=UTC).isoformat()

    path = _resolve_db_path(db_path)
    with _DB_LOCK:
        conn = _connect(path)
        try:
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO field_inspections (
                        region, building_id, inspector_id, atc20_tag, observed_ds,
                        predicted_collapse_prob, lon, lat, notes, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        reg,
                        building_id.strip(),
                        inspector_id.strip() or "AFAD-FIELD-01",
                        tag,
                        ds_val,
                        pred,
                        lon,
                        lat,
                        notes.strip(),
                        created_at,
                    ),
                )
                row_id = int(cur.lastrowid or 0)
        finally:
            conn.close()

    return {
        "id": row_id,
        "region": reg,
        "building_id": building_id.strip(),
        "inspector_id": inspector_id.strip() or "AFAD-FIELD-01",
        "atc20_tag": tag,
        "observed_ds": ds_val,
        "predicted_collapse_prob": round(pred, 4),
        "lon": lon,
        "lat": lat,
        "notes": notes.strip(),
        "created_at_utc": created_at,
    }


def list_field_inspections(
    region: str | None = None,
    *,
    atc20_tag: str | None = None,
    building_id: str | None = None,
    limit: int = 100,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return latest ATC-20 field observations filtered optionally by region, tag, or building."""
    path = _resolve_db_path(db_path)
    lim = max(1, min(1000, int(limit)))
    clauses: list[str] = []
    params: list[Any] = []
    if region and region.strip():
        clauses.append("region = ?")
        params.append(region.strip().lower())
    if atc20_tag and atc20_tag.strip():
        tag_norm = atc20_tag.strip().upper()
        if tag_norm not in _VALID_TAGS:
            raise ValueError(f"Invalid ATC-20 tag '{atc20_tag}'. Expected GREEN, YELLOW, or RED.")
        clauses.append("atc20_tag = ?")
        params.append(tag_norm)
    if building_id and building_id.strip():
        clauses.append("building_id = ?")
        params.append(building_id.strip())
    where_sql = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    with _DB_LOCK:
        conn = _connect(path)
        try:
            rows = conn.execute(
                f"SELECT * FROM field_inspections {where_sql}ORDER BY id DESC LIMIT ?",
                (*params, lim),
            ).fetchall()
        finally:
            conn.close()

    return [
        {
            "id": int(r["id"]),
            "region": str(r["region"]),
            "building_id": str(r["building_id"]),
            "inspector_id": str(r["inspector_id"]),
            "atc20_tag": str(r["atc20_tag"]),
            "observed_ds": int(r["observed_ds"]),
            "predicted_collapse_prob": round(float(r["predicted_collapse_prob"]), 4),
            "lon": float(r["lon"]) if r["lon"] is not None else None,
            "lat": float(r["lat"]) if r["lat"] is not None else None,
            "notes": str(r["notes"]),
            "created_at_utc": str(r["created_at_utc"]),
        }
        for r in rows
    ]


def compute_bayesian_field_calibration(
    region: str,
    *,
    prior_alpha: float = 2.0,
    prior_beta: float = 18.0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Compute Conjugate Beta posterior heavy-damage rate and kriging bias multiplier."""
    reg = region.strip().lower()
    if not reg:
        raise ValueError("region must be non-empty")
    path = _resolve_db_path(db_path)
    with _DB_LOCK:
        conn = _connect(path)
        try:
            rows = conn.execute(
                """
                SELECT atc20_tag, observed_ds, predicted_collapse_prob
                FROM field_inspections
                WHERE region = ?
                """,
                (reg,),
            ).fetchall()
        finally:
            conn.close()

    n = len(rows)
    tag_counts = {"GREEN": 0, "YELLOW": 0, "RED": 0}
    heavy_obs = 0
    pred_sum = 0.0
    for r in rows:
        tag = str(r["atc20_tag"]).upper()
        if tag in tag_counts:
            tag_counts[tag] += 1
        ds = int(r["observed_ds"])
        if ds >= 3 or tag == "RED":
            heavy_obs += 1
        pred_sum += float(r["predicted_collapse_prob"])

    alpha_post = float(prior_alpha) + float(heavy_obs)
    beta_post = float(prior_beta) + float(n - heavy_obs)
    total_ab = alpha_post + beta_post
    post_mean = alpha_post / total_ab
    post_sd = math.sqrt((alpha_post * beta_post) / ((total_ab * total_ab) * (total_ab + 1.0)))
    ci95_low = max(0.0, post_mean - 1.96 * post_sd)
    ci95_high = min(1.0, post_mean + 1.96 * post_sd)

    prior_mean = float(prior_alpha) / (float(prior_alpha) + float(prior_beta))
    pred_mean = (pred_sum / n) if n > 0 else prior_mean
    pred_eff = max(pred_mean, 0.05)
    bias_ratio = post_mean / pred_eff
    rec_mult = 1.0 if n == 0 else max(0.75, min(1.35, math.pow(max(bias_ratio, 0.25), 0.35)))

    return {
        "status": "success",
        "region": reg,
        "sample_size": n,
        "heavy_or_red_observed": heavy_obs,
        "tag_counts": tag_counts,
        "prior_alpha": round(float(prior_alpha), 2),
        "prior_beta": round(float(prior_beta), 2),
        "alpha_post": round(alpha_post, 2),
        "beta_post": round(beta_post, 2),
        "posterior_mean_heavy_rate": round(post_mean, 4),
        "ci95_low": round(ci95_low, 4),
        "ci95_high": round(ci95_high, 4),
        "predicted_mean_rate": round(pred_mean, 4),
        "bias_ratio": round(bias_ratio, 3),
        "recommended_kriging_multiplier": round(rec_mult, 3),
    }
