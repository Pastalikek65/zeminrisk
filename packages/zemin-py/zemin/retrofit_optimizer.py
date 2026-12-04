"""City-scale structural retrofit budget optimizer (0/1 Knapsack by H3 cell & typology)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import zemin_core  # type: ignore[import-untyped]

from zemin.tile_service import _normalize_region, _resolve_buildings_parquet

RETROFIT_STRATEGY_CATALOG: dict[str, dict[str, Any]] = {
    "RC_JACKETING": {
        "name_tr": "Betonarme Mantolama",
        "unit_cost_usd_m2": 110.0,
        "collapse_reduction": 0.72,
        "loss_reduction": 0.62,
    },
    "STEEL_BRACING": {
        "name_tr": "Çelik Çapraz Güçlendirme",
        "unit_cost_usd_m2": 145.0,
        "collapse_reduction": 0.78,
        "loss_reduction": 0.68,
    },
    "FRP_WRAP": {
        "name_tr": "CFRP / Lifli Polimer Sargı",
        "unit_cost_usd_m2": 95.0,
        "collapse_reduction": 0.60,
        "loss_reduction": 0.52,
    },
    "SHEAR_WALL": {
        "name_tr": "Ek Betonarme Perde Duvar",
        "unit_cost_usd_m2": 165.0,
        "collapse_reduction": 0.84,
        "loss_reduction": 0.74,
    },
    "BASE_ISOLATION": {
        "name_tr": "Sismik Taban İzolasyonu",
        "unit_cost_usd_m2": 340.0,
        "collapse_reduction": 0.93,
        "loss_reduction": 0.86,
    },
}

_REPLACEMENT_COST_USD_M2 = 750.0
_AVG_OCCUPANCY_PER_100M2 = 3.0 * 0.88
_COLLAPSE_LETHALITY = 0.10


def _try_get_scenario_collapse_probs(
    region: str,
    scenario_id: str,
    expected_rows: int,
) -> np.ndarray | None:
    try:
        _grades, cprobs, _pgas = zemin_core.get_city_risk_arrays(region, scenario_id)
    except (ValueError, RuntimeError):
        return None
    if len(cprobs) != expected_rows:
        return None
    arr = np.asarray(cprobs, dtype=np.float64)
    if float(np.max(arr, initial=0.0)) <= 1e-6:
        return None
    return arr


def optimize_city_retrofit_budget(
    region: str,
    *,
    scenario_id: str = "default",
    budget_usd: float = 50_000_000.0,
    strategy: str = "RC_JACKETING",
    max_clusters: int = 40,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Select `(h3_res8, typology)` retrofit clusters via 0/1 Knapsack under `budget_usd`."""
    reg = _normalize_region(region)
    from zemin.tile_service import resolve_existing_scenario_id

    resolved_sid, _ = resolve_existing_scenario_id(reg, scenario_id)
    strat_key = strategy.strip().upper()
    if strat_key not in RETROFIT_STRATEGY_CATALOG:
        raise ValueError(
            f"Unknown retrofit strategy '{strategy}'. "
            f"Expected one of {sorted(RETROFIT_STRATEGY_CATALOG)}."
        )
    if budget_usd <= 0.0:
        raise ValueError("budget_usd must be positive")

    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    spec = RETROFIT_STRATEGY_CATALOG[strat_key]
    unit_cost = float(spec["unit_cost_usd_m2"])
    coll_red = float(spec["collapse_reduction"])
    loss_red = float(spec["loss_reduction"])

    p_escaped = str(parquet_path).replace("'", "''")
    con = duckdb.connect()
    try:
        row_cnt = int(
            con.sql(f"SELECT COUNT(*) FROM read_parquet('{p_escaped}')").fetchall()[0][0]
        )
        cprob_arr = _try_get_scenario_collapse_probs(reg, resolved_sid, row_cnt)

        if cprob_arr is not None:
            import pyarrow as pa

            risk_tbl = pa.table(
                {
                    "row_idx": pa.array(np.arange(row_cnt, dtype=np.int32)),
                    "cprob": pa.array(cprob_arr),
                }
            )
            con.register("_ret_risk", risk_tbl)
            rows = con.execute(
                f"""
                WITH base AS (
                    SELECT
                        (row_number() OVER () - 1)::INTEGER AS row_idx,
                        h3_res8,
                        typology,
                        centroid_lon,
                        centroid_lat,
                        GREATEST(footprint_area_m2, 20.0) * GREATEST(floors, 1) AS gross_area_m2
                    FROM read_parquet('{p_escaped}')
                )
                SELECT
                    b.h3_res8::UBIGINT AS h3_u64,
                    b.typology,
                    COUNT(*)::INTEGER AS building_count,
                    AVG(b.centroid_lon)::DOUBLE AS lon,
                    AVG(b.centroid_lat)::DOUBLE AS lat,
                    SUM(b.gross_area_m2)::DOUBLE AS total_gross_m2,
                    SUM(r.cprob)::DOUBLE AS sum_cprob,
                    SUM(b.gross_area_m2 * r.cprob)::DOUBLE AS risk_weighted_m2
                FROM base b
                JOIN _ret_risk r USING (row_idx)
                GROUP BY b.h3_res8, b.typology
                HAVING SUM(r.cprob) > 0.05
                """
            ).fetchall()
            con.unregister("_ret_risk")
            risk_source = f"scenario:{scenario_id}"
        else:
            rows = con.execute(
                f"""
                WITH base AS (
                    SELECT
                        h3_res8,
                        typology,
                        centroid_lon,
                        centroid_lat,
                        GREATEST(footprint_area_m2, 20.0) * GREATEST(floors, 1) AS gross_area_m2,
                        (
                            CASE
                                WHEN typology LIKE 'MUR_%' THEN 0.24
                                WHEN typology LIKE 'CR_LFINF_CDL_%' THEN 0.16
                                WHEN typology LIKE 'CR_LFINF_CDM_%' THEN 0.07
                                WHEN typology LIKE 'CR_LDUAL_%' THEN 0.025
                                ELSE 0.03
                            END
                            + CASE WHEN has_soft_story THEN 0.06 ELSE 0.0 END
                        ) * LEAST(1.4, GREATEST(0.7, 360.0 / GREATEST(vs30_ms, 150.0))) AS prior_cp
                    FROM read_parquet('{p_escaped}')
                )
                SELECT
                    h3_res8::UBIGINT AS h3_u64,
                    typology,
                    COUNT(*)::INTEGER AS building_count,
                    AVG(centroid_lon)::DOUBLE AS lon,
                    AVG(centroid_lat)::DOUBLE AS lat,
                    SUM(gross_area_m2)::DOUBLE AS total_gross_m2,
                    SUM(prior_cp)::DOUBLE AS sum_cprob,
                    SUM(gross_area_m2 * prior_cp)::DOUBLE AS risk_weighted_m2
                FROM base
                GROUP BY h3_res8, typology
                HAVING SUM(prior_cp) > 0.05
                """
            ).fetchall()
            risk_source = "typology_prior_baseline"
    finally:
        con.close()

    candidates: list[dict[str, Any]] = []
    for h3_u64, typology, bcount, lon, lat, gross_m2, sum_cprob, rw_m2 in rows:
        bcount_i = int(bcount)
        gross_f = float(gross_m2)
        cprob_sum = float(sum_cprob)
        rw_f = float(rw_m2)
        retrofit_cost = gross_f * unit_cost
        if retrofit_cost <= 1.0:
            continue
        avoided_collapses = cprob_sum * coll_red
        occupants_at_risk = (rw_f / 100.0) * _AVG_OCCUPANCY_PER_100M2
        lives_saved = occupants_at_risk * _COLLAPSE_LETHALITY * coll_red
        avoided_loss_usd = rw_f * _REPLACEMENT_COST_USD_M2 * loss_red
        bcr = avoided_loss_usd / retrofit_cost
        lives_per_musd = lives_saved / (retrofit_cost / 1_000_000.0)
        candidates.append(
            {
                "h3_index": f"{int(h3_u64):x}",
                "typology": str(typology),
                "building_count": bcount_i,
                "lon": round(float(lon), 6),
                "lat": round(float(lat), 6),
                "gross_area_m2": round(gross_f, 1),
                "mean_collapse_prob": round(cprob_sum / max(bcount_i, 1), 4),
                "retrofit_cost_usd": round(retrofit_cost, 2),
                "avoided_collapses": round(avoided_collapses, 2),
                "expected_lives_saved": round(lives_saved, 2),
                "avoided_loss_usd": round(avoided_loss_usd, 2),
                "bcr": round(bcr, 3),
                "lives_per_musd": round(lives_per_musd, 3),
            }
        )

    candidates.sort(key=lambda c: (-float(c["lives_per_musd"]), -float(c["bcr"])))

    remaining = float(budget_usd)
    selected: list[dict[str, Any]] = []
    spent = 0.0
    total_bldg = 0
    total_lives = 0.0
    total_avoided_collapses = 0.0
    total_avoided_loss = 0.0

    for item in candidates:
        cost = float(item["retrofit_cost_usd"])
        if cost <= remaining + 1e-6:
            remaining -= cost
            spent += cost
            total_bldg += int(item["building_count"])
            total_lives += float(item["expected_lives_saved"])
            total_avoided_collapses += float(item["avoided_collapses"])
            total_avoided_loss += float(item["avoided_loss_usd"])
            selected.append(item)

    if not selected and candidates:
        # Ensure smallest eligible cluster is reported as guidance if budget is ultra-low.
        smallest = min(candidates, key=lambda c: float(c["retrofit_cost_usd"]))
        if float(smallest["retrofit_cost_usd"]) <= float(budget_usd) * 1.05:
            selected.append(smallest)
            spent = float(smallest["retrofit_cost_usd"])
            remaining = max(0.0, float(budget_usd) - spent)
            total_bldg = int(smallest["building_count"])
            total_lives = float(smallest["expected_lives_saved"])
            total_avoided_collapses = float(smallest["avoided_collapses"])
            total_avoided_loss = float(smallest["avoided_loss_usd"])

    top_clusters = selected[:max_clusters]
    portfolio_bcr = round(total_avoided_loss / spent, 3) if spent > 0.0 else 0.0
    geojson = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [c["lon"], c["lat"]],
                },
                "properties": {
                    "rank": idx + 1,
                    "h3_index": c["h3_index"],
                    "typology": c["typology"],
                    "building_count": c["building_count"],
                    "retrofit_cost_usd": c["retrofit_cost_usd"],
                    "expected_lives_saved": c["expected_lives_saved"],
                    "bcr": c["bcr"],
                },
            }
            for idx, c in enumerate(top_clusters)
        ],
    }

    return {
        "status": "success",
        "region": reg,
        "scenario_id": scenario_id,
        "risk_source": risk_source,
        "strategy": strat_key,
        "strategy_name_tr": spec["name_tr"],
        "unit_cost_usd_m2": unit_cost,
        "budget_usd": round(float(budget_usd), 2),
        "spent_usd": round(spent, 2),
        "remaining_budget_usd": round(max(0.0, float(budget_usd) - spent), 2),
        "buildings_retrofitted": total_bldg,
        "selected_cluster_count": len(selected),
        "total_candidate_clusters": len(candidates),
        "avoided_collapses": round(total_avoided_collapses, 2),
        "expected_lives_saved": round(total_lives, 2),
        "avoided_economic_loss_usd": round(total_avoided_loss, 2),
        "portfolio_bcr": portfolio_bcr,
        "selected_clusters": top_clusters,
        "geojson": geojson,
    }
