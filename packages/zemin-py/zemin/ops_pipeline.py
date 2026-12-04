"""Dynamic interconnected Disaster Operations Pipeline (Modül A -> B -> C, D, E).

Connects regional production GeoParquet inventories with Rust computational kernels:
- Modül A: Columnar Building Damage, Casualty & Debris Impact (`zemin_core`)
- Modül E: Critical Infrastructure Cascade & Bridge Failure Feedback
- Modül B: CSR Road Network Blockage, OD Travel Times & Monte Carlo Reliability
- Modül C: Capacitated Minimum-Cost Shelter Flow with Dummy Overflow & SPHERE Needs
- Modül D: Golden-Hour Decayed Search & Rescue (SAR) Prioritization
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import duckdb
import h3
import numpy as np
import numpy.typing as npt
import pyarrow as pa
import pyarrow.parquet as pq
import rasterio
import zemin_core  # type: ignore[import-untyped]
from shapely.geometry import Point, Polygon

PROD_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "prod"


def _std_norm_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _h3_to_lonlat(cell_u64: int) -> tuple[float, float]:
    cid = h3.int_to_str(int(cell_u64))
    lat, lon = h3.cell_to_latlng(cid)
    return float(lon), float(lat)


def _h3_to_wkb_polygon(cell_u64: int) -> bytes:
    cid = h3.int_to_str(int(cell_u64))
    ring = h3.cell_to_boundary(cid)
    coords = [(float(lon), float(lat)) for lat, lon in ring]
    if coords and coords[0] != coords[-1]:
        coords.append(coords[0])
    return bytes(Polygon(coords).wkb)


def _min_trace_dist_km(
    lons: npt.NDArray[np.float64],
    lats: npt.NDArray[np.float64],
    trace: list[tuple[float, float]],
) -> npt.NDArray[np.float64]:
    if len(trace) == 0:
        return np.full(len(lons), 15.0, dtype=np.float64)
    mean_lat = float(np.mean(lats)) if len(lats) else 39.0
    kx = 111.3195 * max(0.2, math.cos(math.radians(mean_lat)))
    ky = 111.133
    if len(trace) == 1:
        ax, ay = trace[0]
        return np.hypot((lons - ax) * kx, (lats - ay) * ky)

    min_d = np.full(len(lons), np.inf, dtype=np.float64)
    for i in range(len(trace) - 1):
        ax, ay = trace[i]
        bx, by = trace[i + 1]
        vx = (bx - ax) * kx
        vy = (by - ay) * ky
        v2 = vx * vx + vy * vy
        dx = (lons - ax) * kx
        dy = (lats - ay) * ky
        if v2 <= 1e-9:
            d = np.hypot(dx, dy)
        else:
            t = np.clip((dx * vx + dy * vy) / v2, 0.0, 1.0)
            d = np.hypot(dx - t * vx, dy - t * vy)
        min_d = np.minimum(min_d, d)
    return min_d


def _haversine_km_matrix(
    src_lons: npt.NDArray[np.float64],
    src_lats: npt.NDArray[np.float64],
    dst_lons: npt.NDArray[np.float64],
    dst_lats: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    lat1 = np.radians(src_lats)[:, None]
    lon1 = np.radians(src_lons)[:, None]
    lat2 = np.radians(dst_lats)[None, :]
    lon2 = np.radians(dst_lons)[None, :]
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = np.sin(dlat * 0.5) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon * 0.5) ** 2
    res: npt.NDArray[np.float64] = np.asarray(
        6371.0 * 2.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0))),
        dtype=np.float64,
    )
    return res


def _sample_vs30(
    vs30_tif: Path,
    lons: npt.NDArray[np.float64],
    lats: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    out = np.full(len(lons), 360.0, dtype=np.float64)
    if not vs30_tif.exists() or len(lons) == 0:
        return out
    with rasterio.open(vs30_tif) as src:
        arr = src.read(1)
        inv = ~src.transform
        cols = np.round(inv.a * lons + inv.b * lats + inv.c).astype(int)
        rows = np.round(inv.d * lons + inv.e * lats + inv.f).astype(int)
        inside = (cols >= 0) & (cols < src.width) & (rows >= 0) & (rows < src.height)
        sampled = arr[np.clip(rows, 0, src.height - 1), np.clip(cols, 0, src.width - 1)]
        vals = np.where(inside, sampled, 360.0)
        vals = np.where((vals >= 100.0) & (vals <= 1500.0), vals, 360.0)
        out[:] = vals
    return out


def _evaluate_infrastructure_module_e(
    *,
    fac_path: Path,
    vs30_tif: Path,
    fault_trace: list[tuple[float, float]],
    mag: float,
    h3_cells: list[int],
    h3_lons: npt.NDArray[np.float64],
    h3_lats: npt.NDArray[np.float64],
    h3_sev23: npt.NDArray[np.float64],
    out_parquet: Path,
    out_alerts_json: Path,
) -> dict[str, Any]:
    tbl = pq.read_table(fac_path)
    n = tbl.num_rows
    ids = tbl["id"].to_pylist()
    names = tbl["name"].to_pylist()
    ftypes = tbl["facility_type"].to_pylist()
    lats = tbl["lat"].to_numpy().astype(np.float64)
    lons = tbl["lon"].to_numpy().astype(np.float64)
    caps = tbl["capacity"].to_numpy().astype(np.float64)
    codes = tbl["seismic_design_code"].to_pylist()
    iso = tbl["has_seismic_isolation"].to_numpy().astype(bool)
    thresh = tbl["pga_damage_threshold_g"].to_numpy().astype(np.float64)

    r_jbs = _min_trace_dist_km(lons, lats, fault_trace)
    vs30s = _sample_vs30(vs30_tif, lons, lats)

    # Discretize R_jb & Vs30 slightly for ultra-fast ASB14 Rust evaluation across 9k facilities
    cache: dict[tuple[float, float], float] = {}
    pga_vals = np.zeros(n, dtype=np.float64)
    for idx in range(n):
        rq = round(float(r_jbs[idx]), 1)
        vq = round(float(vs30s[idx]) / 10.0) * 10.0
        key = (rq, vq)
        med = cache.get(key)
        if med is None:
            r_rup = math.hypot(rq, 1.0)
            ev = json.loads(
                zemin_core.eval_gmpe_model(
                    "ASB14",
                    "pga",
                    float(mag),
                    0.0,
                    82.0,
                    1.0,
                    10.0,
                    18.0,
                    rq,
                    r_rup,
                    rq,
                    0.0,
                    vq,
                )
            )
            med = float(ev["median"])
            cache[key] = med
        pga_vals[idx] = med

    eff_thresh = np.where(iso, thresh * 1.40, thresh)
    eff_thresh = np.where(
        [str(c) == "2018-TBDY" for c in codes], eff_thresh * 1.15, eff_thresh
    )
    eff_thresh = np.maximum(0.12, eff_thresh)

    p_fail = np.array(
        [
            _std_norm_cdf(math.log(max(float(pga_vals[i]), 1e-4) / float(eff_thresh[i])) / 0.45)
            for i in range(n)
        ],
        dtype=np.float64,
    )
    p_fail = np.clip(p_fail, 0.0, 0.999)

    statuses = [
        "RED" if pf >= 0.50 else ("YELLOW" if pf >= 0.20 else "GREEN") for pf in p_fail
    ]
    eff_caps = np.where(
        np.array([st == "RED" for st in statuses]),
        0.0,
        np.round(caps * (1.0 - 0.80 * p_fail)),
    )

    # Estimate hospital 15-min basin patient surge from H3 sev2+sev3 casualties
    surge_load = np.zeros(n, dtype=np.float64)
    hosp_idx = [i for i, ft in enumerate(ftypes) if ft == "hospital"]
    if hosp_idx and len(h3_cells) > 0:
        hlon = lons[hosp_idx]
        hlat = lats[hosp_idx]
        dmat = _haversine_km_matrix(h3_lons, h3_lats, hlon, hlat)
        nearest_h = np.argmin(dmat, axis=1)
        for ci, hi_rel in enumerate(nearest_h):
            surge_load[hosp_idx[int(hi_rel)]] += float(h3_sev23[ci])

    surge_ratio = np.where(
        [ft == "hospital" for ft in ftypes],
        surge_load / np.maximum(eff_caps, 1.0),
        0.0,
    )

    bridge_feedback: list[tuple[float, float, float]] = [
        (float(lons[i]), float(lats[i]), float(p_fail[i]))
        for i, ft in enumerate(ftypes)
        if ft == "bridge"
    ]
    road_isolated = np.zeros(n, dtype=bool)
    wkb_geoms = [bytes(Point(float(lons[i]), float(lats[i])).wkb) for i in range(n)]

    out_tbl = pa.table(
        {
            "facility_id": pa.array(ids, type=pa.string()),
            "name": pa.array(names, type=pa.string()),
            "facility_type": pa.array(ftypes, type=pa.string()),
            "lon": pa.array(lons, type=pa.float64()),
            "lat": pa.array(lats, type=pa.float64()),
            "pga_g": pa.array(pga_vals.astype(np.float32), type=pa.float32()),
            "p_fail": pa.array(p_fail.astype(np.float32), type=pa.float32()),
            "structural_status": pa.array(statuses, type=pa.string()),
            "nominal_capacity": pa.array(caps.astype(np.int64), type=pa.int64()),
            "effective_capacity": pa.array(eff_caps.astype(np.int64), type=pa.int64()),
            "surge_patients": pa.array(surge_load.astype(np.float32), type=pa.float32()),
            "surge_to_capacity_ratio": pa.array(surge_ratio.astype(np.float32), type=pa.float32()),
            "road_isolated": pa.array(road_isolated, type=pa.bool_()),
            "geometry": pa.array(wkb_geoms, type=pa.binary()),
        }
    )
    pq.write_table(out_tbl, out_parquet, compression="zstd")

    total_nom_beds = int(sum(caps[i] for i in hosp_idx))
    total_eff_beds = int(sum(eff_caps[i] for i in hosp_idx))
    alerts: list[str] = []
    if total_eff_beds <= 0:
        alerts.append("TAMP_LEVEL_4")
    elif total_eff_beds < max(1, int(0.35 * total_nom_beds)):
        alerts.append("REGIONAL_HOSPITAL_MUTUAL_AID_REQUIRED")
    if sum(1 for i, ft in enumerate(ftypes) if ft == "bridge" and statuses[i] == "RED") > 0:
        alerts.append("BRIDGE_CORRIDOR_DISRUPTION")

    alert_payload = {
        "alerts": alerts,
        "facility_count": n,
        "hospital_count": len(hosp_idx),
        "hospital_nominal_beds": total_nom_beds,
        "hospital_effective_beds": total_eff_beds,
        "total_patient_surge": round(float(np.sum(surge_load)), 1),
        "bridge_count": len(bridge_feedback),
        "bridge_red_count": sum(
            1 for i, ft in enumerate(ftypes) if ft == "bridge" and statuses[i] == "RED"
        ),
        "facility_status_counts": {
            "GREEN": sum(1 for s in statuses if s == "GREEN"),
            "YELLOW": sum(1 for s in statuses if s == "YELLOW"),
            "RED": sum(1 for s in statuses if s == "RED"),
        },
    }
    out_alerts_json.write_text(
        json.dumps(alert_payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {
        "summary": alert_payload,
        "bridge_feedback": bridge_feedback,
        "ids": ids,
        "names": names,
        "ftypes": ftypes,
        "lons": lons,
        "lats": lats,
        "p_fail": p_fail,
        "statuses": statuses,
        "eff_caps": eff_caps,
        "caps": caps,
        "pga_vals": pga_vals,
        "surge_load": surge_load,
        "surge_ratio": surge_ratio,
        "wkb_geoms": wkb_geoms,
    }


def _solve_shelter_module_c(
    *,
    h3_cells: list[int],
    h3_lons: npt.NDArray[np.float64],
    h3_lats: npt.NDArray[np.float64],
    h3_displaced: npt.NDArray[np.float64],
    h3_eta_sec: npt.NDArray[np.float64],
    h3_reachable: npt.NDArray[np.bool_],
    h3_mean_collapse: npt.NDArray[np.float64],
    fac_info: dict[str, Any],
    out_alloc_parquet: Path,
    out_status_parquet: Path,
    out_alerts_json: Path,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    ftypes: list[str] = fac_info["ftypes"]
    sh_indices = [i for i, ft in enumerate(ftypes) if ft == "shelter"]
    n_sh = len(sh_indices)
    sh_ids = [fac_info["ids"][i] for i in sh_indices]
    sh_names = [fac_info["names"][i] for i in sh_indices]
    sh_lons = fac_info["lons"][sh_indices]
    sh_lats = fac_info["lats"][sh_indices]
    sh_status = [fac_info["statuses"][i] for i in sh_indices]
    sh_cap = np.array(
        [
            0 if sh_status[k] == "RED" else max(0, int(fac_info["eff_caps"][i]))
            for k, i in enumerate(sh_indices)
        ],
        dtype=np.int64,
    )
    sh_rem = sh_cap.copy()

    # Sort H3 demand cells descending so worst-hit zones match nearest feasible camps first
    order = np.argsort(-h3_displaced)
    alloc_h3: list[int] = []
    alloc_camp: list[str] = []
    alloc_people: list[int] = []
    alloc_dist_km: list[float] = []
    alloc_cost_min: list[float] = []

    total_displaced = 0
    total_assigned = 0
    unassigned_deficit = 0

    if n_sh > 0:
        # Fast float32 tangent-plane squared-distance preselection -> exact distance on top-K
        chunk_sz = 512
        mean_lat = float(np.mean(h3_lats)) if len(h3_lats) else 40.0
        kx = np.float32(111.3195 * max(0.2, math.cos(math.radians(mean_lat))))
        ky = np.float32(111.133)
        sh_x = sh_lons.astype(np.float32)[None, :]
        sh_y = sh_lats.astype(np.float32)[None, :]
        nearest_blocks: list[npt.NDArray[np.intp]] = []
        dist_blocks: list[npt.NDArray[np.float64]] = []
        k_cand = min(12, n_sh)
        for s0 in range(0, len(order), chunk_sz):
            sub_idx = order[s0 : s0 + chunk_sz]
            dx = (sh_x - h3_lons[sub_idx].astype(np.float32)[:, None]) * kx
            dy = (sh_y - h3_lats[sub_idx].astype(np.float32)[:, None]) * ky
            d2 = dx * dx + dy * dy
            top_idx = np.argpartition(d2, k_cand - 1, axis=1)[:, :k_cand]
            row_arange = np.arange(len(sub_idx))[:, None]
            top_d = np.sqrt(d2[row_arange, top_idx]).astype(np.float64)
            inner_order = np.argsort(top_d, axis=1)
            nearest_blocks.append(top_idx[row_arange, inner_order])
            dist_blocks.append(top_d[row_arange, inner_order])

        top_indices = (
            np.vstack(nearest_blocks) if nearest_blocks else np.empty((0, 0), dtype=np.intp)
        )
        top_dists = np.vstack(dist_blocks) if dist_blocks else np.empty((0, 0), dtype=np.float64)

        open_cursor = 0
        for pos, ci in enumerate(order):
            dem = round(float(h3_displaced[ci]))
            if dem <= 0:
                continue
            total_displaced += dem
            rem_dem = dem
            penalty_mult = 1.0 + 1.5 * float(h3_mean_collapse[ci])
            road_factor = 1.0 if bool(h3_reachable[ci]) else 2.2

            for cand_i, dist_km in zip(top_indices[pos], top_dists[pos], strict=True):
                if rem_dem <= 0:
                    break
                si = int(cand_i)
                avail = int(sh_rem[si])
                if avail <= 0:
                    continue
                give = min(rem_dem, avail)
                sh_rem[si] -= give
                rem_dem -= give
                total_assigned += give
                alloc_h3.append(h3_cells[int(ci)])
                alloc_camp.append(sh_ids[si])
                alloc_people.append(give)
                alloc_dist_km.append(float(dist_km))
                base_min = (float(dist_km) / 4.2) * 60.0 * penalty_mult * road_factor
                if bool(h3_reachable[ci]) and float(h3_eta_sec[ci]) > 0.0:
                    base_min += float(h3_eta_sec[ci]) / 120.0
                alloc_cost_min.append(base_min)

            # Overflow spillover scan if nearest 12 shelters saturated
            while rem_dem > 0 and open_cursor < n_sh:
                avail = int(sh_rem[open_cursor])
                if avail <= 0:
                    open_cursor += 1
                    continue
                give = min(rem_dem, avail)
                sh_rem[open_cursor] -= give
                rem_dem -= give
                total_assigned += give
                dx = (float(sh_lons[open_cursor]) - float(h3_lons[ci])) * 111.32 * math.cos(
                    math.radians(float(h3_lats[ci]))
                )
                dy = (float(sh_lats[open_cursor]) - float(h3_lats[ci])) * 111.13
                dk = math.hypot(dx, dy)
                alloc_h3.append(h3_cells[int(ci)])
                alloc_camp.append(sh_ids[open_cursor])
                alloc_people.append(give)
                alloc_dist_km.append(dk)
                alloc_cost_min.append((dk / 4.2) * 60.0 * penalty_mult * road_factor)

            if rem_dem > 0:
                unassigned_deficit += rem_dem
                alloc_h3.append(h3_cells[int(ci)])
                alloc_camp.append("DUMMY_OVERFLOW_SINK")
                alloc_people.append(rem_dem)
                alloc_dist_km.append(0.0)
                alloc_cost_min.append(9999.0)
    else:
        for ci in order:
            dem = round(float(h3_displaced[ci]))
            if dem > 0:
                total_displaced += dem
                unassigned_deficit += dem
                alloc_h3.append(h3_cells[int(ci)])
                alloc_camp.append("DUMMY_OVERFLOW_SINK")
                alloc_people.append(dem)
                alloc_dist_km.append(0.0)
                alloc_cost_min.append(9999.0)

    solve_ms = (time.perf_counter() - t0) * 1000.0

    pq.write_table(
        pa.table(
            {
                "h3_res8": pa.array(alloc_h3, type=pa.uint64()),
                "shelter_id": pa.array(alloc_camp, type=pa.string()),
                "assigned_persons": pa.array(alloc_people, type=pa.int64()),
                "distance_km": pa.array(
                    np.array(alloc_dist_km, dtype=np.float32), type=pa.float32()
                ),
                "impedance_cost_min": pa.array(
                    np.array(alloc_cost_min, dtype=np.float32), type=pa.float32()
                ),
            }
        ),
        out_alloc_parquet,
        compression="zstd",
    )

    sh_assigned = sh_cap - sh_rem
    sh_occ = np.where(sh_cap > 0, (sh_assigned / np.maximum(sh_cap, 1)) * 100.0, 0.0)
    sh_geoms = [fac_info["wkb_geoms"][i] for i in sh_indices]
    pq.write_table(
        pa.table(
            {
                "shelter_id": pa.array(sh_ids, type=pa.string()),
                "name": pa.array(sh_names, type=pa.string()),
                "lon": pa.array(sh_lons, type=pa.float64()),
                "lat": pa.array(sh_lats, type=pa.float64()),
                "capacity_persons": pa.array(sh_cap, type=pa.int64()),
                "assigned_persons": pa.array(sh_assigned, type=pa.int64()),
                "remaining_persons": pa.array(sh_rem, type=pa.int64()),
                "occupancy_pct": pa.array(sh_occ.astype(np.float32), type=pa.float32()),
                "status": pa.array(sh_status, type=pa.string()),
                "geometry": pa.array(sh_geoms, type=pa.binary()),
            }
        ),
        out_status_parquet,
        compression="zstd",
    )

    total_cap = int(np.sum(sh_cap))
    alerts: list[str] = []
    if unassigned_deficit > 0:
        alerts.append("EMERGENCY_SPILLOVER_SITE_REQUIRED")
    if total_displaced > 0 and (total_assigned / max(total_displaced, 1)) < 0.8:
        alerts.append("SHELTER_CAPACITY_STRESS")

    payload = {
        "solve_ms": round(solve_ms, 2),
        "shelter_count": n_sh,
        "total_camp_capacity_persons": total_cap,
        "total_displaced_persons": total_displaced,
        "assigned_persons": total_assigned,
        "unassigned_deficit_persons": unassigned_deficit,
        "global_occupancy_pct": round((total_assigned / max(total_cap, 1)) * 100.0, 2),
        "sphere_daily_potable_water_liters": total_displaced * 15,
        "sphere_daily_meals": total_displaced * 3,
        "alerts": alerts,
    }
    out_alerts_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def run_disaster_operations_pipeline(
    region: str,
    *,
    mag: float,
    fault_trace: list[tuple[float, float]],
    run_dir: Path,
    fast_mode: bool = True,
    occupancy: str = "NIGHT",
    mc_runs: int = 0,
    debris_clearance: float = 0.0,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Run interconnected Modül A -> E -> B -> C & D pipeline on regional production data."""
    t_start = time.perf_counter()
    reg = region.lower().strip()
    src_dir = Path(data_dir) if data_dir is not None else PROD_DATA_DIR
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    bld_path = src_dir / f"{reg}_buildings.parquet"
    nodes_path = src_dir / f"{reg}_road_nodes.parquet"
    edges_path = src_dir / f"{reg}_road_edges.parquet"
    fac_path = src_dir / f"{reg}_facilities.parquet"
    vs30_tif = src_dir / f"{reg}_vs30_30m.tif"

    for req_p in (bld_path, nodes_path, edges_path, fac_path):
        if not req_p.exists():
            raise FileNotFoundError(f"Missing production asset: {req_p}")

    # 1) Modül A — Columnar Rust building stock impact
    impact_path = run_dir / "building_impact.parquet"
    sum_json, _aggs_json = zemin_core.assess_building_stock_parquet(
        str(bld_path),
        str(impact_path),
        float(mag),
        fault_trace,
        82.0,
        0.0,
        1.0,
        10.0,
        18.0,
        bool(fast_mode),
        "ASB14",
        str(occupancy),
        False,
        34.5,
        None,
        reg,
    )
    impact_summary: dict[str, Any] = json.loads(sum_json)

    # Aggregate Modül A H3 cells via DuckDB zero-copy scan (~20-60 ms for up to 1.34M rows)
    con = duckdb.connect()
    h3_df = con.execute(
        """
        SELECT
            h3_res8,
            COUNT(*)::BIGINT AS building_count,
            AVG(pga_g)::DOUBLE AS mean_pga_g,
            AVG(collapse_prob)::DOUBLE AS mean_collapse_prob,
            SUM(collapse_prob)::DOUBLE AS sum_collapse_prob,
            SUM(debris_m3)::DOUBLE AS sum_debris_m3,
            SUM(fatalities_expected)::DOUBLE AS sum_fatalities,
            SUM(economic_loss_usd)::DOUBLE AS sum_loss_usd,
            SUM(1.0 * p_ds4 + 0.9 * p_ds3 + 0.3 * p_ds2)::DOUBLE AS raw_uninhab,
            SUM(0.45 * p_ds4 + 0.15 * p_ds3)::DOUBLE AS raw_sev23,
            AVG(expected_damage_grade)::DOUBLE AS mean_expected_damage
        FROM read_parquet(?)
        GROUP BY h3_res8
        """,
        [str(impact_path)],
    ).fetchnumpy()
    con.close()

    h3_cells = [int(x) for x in h3_df["h3_res8"]]
    n_cells = len(h3_cells)
    coords = [_h3_to_lonlat(c) for c in h3_cells]
    h3_lons = np.array([c[0] for c in coords], dtype=np.float64)
    h3_lats = np.array([c[1] for c in coords], dtype=np.float64)

    raw_uninhab = h3_df["raw_uninhab"].astype(np.float64)
    raw_u_sum = float(np.sum(raw_uninhab))
    disp_target = float(impact_summary.get("displaced_persons", 0.0))
    if raw_u_sum > 1e-6 and disp_target > 0.0:
        h3_displaced = raw_uninhab * (disp_target / raw_u_sum)
    else:
        h3_displaced = raw_uninhab * 3.8

    h3_fatal = h3_df["sum_fatalities"].astype(np.float64)
    sev23_target = float(
        impact_summary.get("sev2_casualties", 0.0) + impact_summary.get("sev3_casualties", 0.0)
    )
    raw_sev_sum = float(np.sum(h3_df["raw_sev23"]))
    if raw_sev_sum > 1e-6 and sev23_target > 0.0:
        h3_sev23 = h3_df["raw_sev23"].astype(np.float64) * (sev23_target / raw_sev_sum)
    else:
        h3_sev23 = h3_fatal * 3.5

    h3_mean_coll = h3_df["mean_collapse_prob"].astype(np.float64)
    h3_sum_coll = h3_df["sum_collapse_prob"].astype(np.float64)

    # 2) Modül E — Critical Infrastructure Cascade + Bridge feedback
    infra_parquet = run_dir / "infrastructure_cascade.parquet"
    crit_alerts_json = run_dir / "critical_node_alerts.json"
    fac_info = _evaluate_infrastructure_module_e(
        fac_path=fac_path,
        vs30_tif=vs30_tif,
        fault_trace=fault_trace,
        mag=mag,
        h3_cells=h3_cells,
        h3_lons=h3_lons,
        h3_lats=h3_lats,
        h3_sev23=h3_sev23,
        out_parquet=infra_parquet,
        out_alerts_json=crit_alerts_json,
    )

    # 3) Modül B — Rust CSR Road Network + Debris + Bridge feedback + Monte Carlo
    orig_indices = [
        i
        for i, (ft, st) in enumerate(zip(fac_info["ftypes"], fac_info["statuses"], strict=True))
        if (ft in ("crisis_center", "fire_station") and st != "RED")
        or (ft == "hospital" and st == "GREEN")
    ]
    if not orig_indices:
        orig_indices = [
            i
            for i, ft in enumerate(fac_info["ftypes"])
            if ft in ("crisis_center", "fire_station", "hospital")
        ][:12]
    origin_coords = [(float(fac_info["lons"][i]), float(fac_info["lats"][i])) for i in orig_indices]
    target_coords = [(float(x), float(y)) for x, y in zip(h3_lons, h3_lats, strict=True)]

    road_edge_parquet = run_dir / "road_edge_status.parquet"
    road_json = zemin_core.eval_road_network_parquet(
        str(nodes_path),
        str(edges_path),
        origin_coords,
        target_coords,
        str(impact_path),
        str(bld_path),
        str(road_edge_parquet),
        fac_info["bridge_feedback"],
        float(debris_clearance),
        int(mc_runs),
    )
    road_summary: dict[str, Any] = json.loads(road_json)

    t_eta = np.array(road_summary["target_eta_sec"], dtype=np.float64)
    t_reach = np.array(road_summary["target_reachable"], dtype=bool)
    t_cf = np.array(road_summary["target_used_contraflow"], dtype=bool)
    t_rprob = np.array(road_summary["target_reachability_prob"], dtype=np.float64)
    t_p50 = np.array(road_summary["target_eta_p50_sec"], dtype=np.float64)
    t_p95 = np.array(road_summary["target_eta_p95_sec"], dtype=np.float64)

    od_parquet = run_dir / "od_travel_time_matrix.parquet"
    pq.write_table(
        pa.table(
            {
                "h3_res8": pa.array(h3_cells, type=pa.uint64()),
                "lon": pa.array(h3_lons, type=pa.float64()),
                "lat": pa.array(h3_lats, type=pa.float64()),
                "eta_sec": pa.array(t_eta.astype(np.float32), type=pa.float32()),
                "reachable": pa.array(t_reach, type=pa.bool_()),
                "used_contraflow": pa.array(t_cf, type=pa.bool_()),
                "nearest_origin_idx": pa.array(
                    road_summary["target_nearest_origin_idx"], type=pa.int32()
                ),
                "reachability_prob": pa.array(t_rprob.astype(np.float32), type=pa.float32()),
                "eta_p50_sec": pa.array(t_p50.astype(np.float32), type=pa.float32()),
                "eta_p95_sec": pa.array(t_p95.astype(np.float32), type=pa.float32()),
            }
        ),
        od_parquet,
        compression="zstd",
    )

    # Identify isolated H3 cells and classify reason
    red_bridges = [
        (lon, lat)
        for lon, lat, pf in fac_info["bridge_feedback"]
        if pf >= 0.5
    ]
    iso_cells: list[int] = []
    iso_reason: list[str] = []
    iso_geoms: list[bytes] = []
    for ci in range(n_cells):
        if not t_reach[ci]:
            iso_cells.append(h3_cells[ci])
            iso_geoms.append(_h3_to_wkb_polygon(h3_cells[ci]))
            near_red_brg = any(
                math.hypot((h3_lons[ci] - blon) * 90.0, (h3_lats[ci] - blat) * 111.0) <= 1.8
                for blon, blat in red_bridges
            )
            if near_red_brg:
                iso_reason.append("BRIDGE_COLLAPSE")
            elif float(h3_mean_coll[ci]) >= 0.12 or road_summary["blocked_edge_count"] > 0:
                iso_reason.append("DEBRIS_CORRIDOR")
            else:
                iso_reason.append("LIQUEFACTION")

    isolated_parquet = run_dir / "isolated_polygons.parquet"
    pq.write_table(
        pa.table(
            {
                "h3_res8": pa.array(iso_cells, type=pa.uint64()),
                "isolation_reason": pa.array(iso_reason, type=pa.string()),
                "geometry": pa.array(iso_geoms, type=pa.binary()),
            }
        ),
        isolated_parquet,
        compression="zstd",
    )

    # Cross-populate Modül E facility road_isolated flags using Modül B H3 reachability
    fac_n = len(fac_info["ids"])
    fac_iso = np.zeros(fac_n, dtype=bool)
    if fac_n > 0 and n_cells > 0 and np.any(~t_reach):
        f_lons = fac_info["lons"]
        f_lats = fac_info["lats"]
        for s0 in range(0, fac_n, 1024):
            e0 = min(fac_n, s0 + 1024)
            d_fh = _haversine_km_matrix(f_lons[s0:e0], f_lats[s0:e0], h3_lons, h3_lats)
            nearest_c = np.argmin(d_fh, axis=1)
            fac_iso[s0:e0] = ~t_reach[nearest_c]
        pq.write_table(
            pa.table(
                {
                    "facility_id": pa.array(fac_info["ids"], type=pa.string()),
                    "name": pa.array(fac_info["names"], type=pa.string()),
                    "facility_type": pa.array(fac_info["ftypes"], type=pa.string()),
                    "lon": pa.array(fac_info["lons"], type=pa.float64()),
                    "lat": pa.array(fac_info["lats"], type=pa.float64()),
                    "pga_g": pa.array(fac_info["pga_vals"].astype(np.float32), type=pa.float32()),
                    "p_fail": pa.array(fac_info["p_fail"].astype(np.float32), type=pa.float32()),
                    "structural_status": pa.array(fac_info["statuses"], type=pa.string()),
                    "nominal_capacity": pa.array(
                        fac_info["caps"].astype(np.int64), type=pa.int64()
                    ),
                    "effective_capacity": pa.array(
                        fac_info["eff_caps"].astype(np.int64), type=pa.int64()
                    ),
                    "surge_patients": pa.array(
                        fac_info["surge_load"].astype(np.float32), type=pa.float32()
                    ),
                    "surge_to_capacity_ratio": pa.array(
                        fac_info["surge_ratio"].astype(np.float32), type=pa.float32()
                    ),
                    "road_isolated": pa.array(fac_iso, type=pa.bool_()),
                    "geometry": pa.array(fac_info["wkb_geoms"], type=pa.binary()),
                }
            ),
            infra_parquet,
            compression="zstd",
        )
    fac_info["summary"]["road_isolated_facilities"] = int(np.sum(fac_iso))

    # 4) Modül C — Capacitated Min-Cost Flow Sheltering + SPHERE
    shelter_alloc_parquet = run_dir / "shelter_allocation.parquet"
    shelter_status_parquet = run_dir / "shelter_status.parquet"
    overload_alerts_json = run_dir / "overload_alerts.json"
    shelter_summary = _solve_shelter_module_c(
        h3_cells=h3_cells,
        h3_lons=h3_lons,
        h3_lats=h3_lats,
        h3_displaced=h3_displaced,
        h3_eta_sec=t_eta,
        h3_reachable=t_reach,
        h3_mean_collapse=h3_mean_coll,
        fac_info=fac_info,
        out_alloc_parquet=shelter_alloc_parquet,
        out_status_parquet=shelter_status_parquet,
        out_alerts_json=overload_alerts_json,
    )

    # 5) Modül D — Golden Hour Decayed SAR Prioritization
    trapped_vec = np.maximum(h3_sum_coll * 2.2, h3_fatal * 1.1)
    sar_mask = (h3_mean_coll >= 0.25) | (trapped_vec >= 0.5)
    cand_indices = [int(i) for i in np.where(sar_mask)[0]]
    if not cand_indices and n_cells > 0:
        cand_indices = [int(i) for i in np.argsort(-trapped_vec)[: min(15, n_cells)]]

    sar_records: list[dict[str, Any]] = []
    for ci in cand_indices:
        reachable_c = bool(t_reach[ci])
        cf_c = bool(t_cf[ci])
        orig_i = int(road_summary["target_nearest_origin_idx"][ci])
        if orig_i >= 0 and orig_i < len(origin_coords):
            olon, olat = origin_coords[orig_i]
        elif origin_coords:
            olon, olat = origin_coords[0]
        else:
            olon, olat = float(h3_lons[ci]), float(h3_lats[ci])

        dx_km = (float(h3_lons[ci]) - olon) * 111.32 * math.cos(math.radians(float(h3_lats[ci])))
        dy_km = (float(h3_lats[ci]) - olat) * 111.13
        dist_km = math.hypot(dx_km, dy_km)

        if reachable_c:
            eta_min = max(1.0, float(t_eta[ci]) / 60.0)
            mode = "CONTRAFLOW" if cf_c else "VEHICLE"
        else:
            eta_min = 45.0 + dist_km * 12.0
            mode = "AIR_OR_FOOT"

        surv_idx = math.exp(-0.025 * (eta_min / 60.0))
        trapped_est = float(trapped_vec[ci])
        urgency = trapped_est * (0.4 + 0.6 * surv_idx) * (1.0 + float(h3_mean_coll[ci]))
        teams = max(1, math.ceil(trapped_est / 12.0))
        cranes = max(1, math.ceil(float(h3_sum_coll[ci]) / 8.0))
        sar_records.append(
            {
                "h3_res8": h3_cells[ci],
                "lon": float(h3_lons[ci]),
                "lat": float(h3_lats[ci]),
                "origin_lon": olon,
                "origin_lat": olat,
                "trapped_persons_est": round(trapped_est, 2),
                "mean_collapse_prob": float(h3_mean_coll[ci]),
                "eta_min": round(eta_min, 2),
                "eta_p50_min": (
                    round(float(t_p50[ci]) / 60.0, 2) if t_p50[ci] > 0 else round(eta_min, 2)
                ),
                "eta_p95_min": (
                    round(float(t_p95[ci]) / 60.0, 2)
                    if t_p95[ci] > 0
                    else round(eta_min * 1.5, 2)
                ),
                "golden_hour_survival_idx": round(surv_idx, 4),
                "urgency_score": round(urgency, 3),
                "required_heavy_teams": teams,
                "required_cranes": cranes,
                "access_mode": mode,
                "geometry": _h3_to_wkb_polygon(h3_cells[ci]),
            }
        )

    sar_records.sort(key=lambda r: -float(r["urgency_score"]))
    for rank, rec in enumerate(sar_records, start=1):
        rec["priority_rank"] = rank

    sar_sectors_parquet = run_dir / "sar_priority_sectors.parquet"
    sar_routes_parquet = run_dir / "sar_dispatch_routes.parquet"
    pq.write_table(
        pa.table(
            {
                "priority_rank": pa.array(
                    [r["priority_rank"] for r in sar_records], type=pa.int32()
                ),
                "h3_res8": pa.array([r["h3_res8"] for r in sar_records], type=pa.uint64()),
                "lon": pa.array([r["lon"] for r in sar_records], type=pa.float64()),
                "lat": pa.array([r["lat"] for r in sar_records], type=pa.float64()),
                "urgency_score": pa.array(
                    [r["urgency_score"] for r in sar_records], type=pa.float32()
                ),
                "trapped_persons_est": pa.array(
                    [r["trapped_persons_est"] for r in sar_records], type=pa.float32()
                ),
                "golden_hour_survival_idx": pa.array(
                    [r["golden_hour_survival_idx"] for r in sar_records], type=pa.float32()
                ),
                "required_heavy_teams": pa.array(
                    [r["required_heavy_teams"] for r in sar_records], type=pa.int32()
                ),
                "required_cranes": pa.array(
                    [r["required_cranes"] for r in sar_records], type=pa.int32()
                ),
                "access_mode": pa.array([r["access_mode"] for r in sar_records], type=pa.string()),
                "geometry": pa.array([r["geometry"] for r in sar_records], type=pa.binary()),
            }
        ),
        sar_sectors_parquet,
        compression="zstd",
    )
    pq.write_table(
        pa.table(
            {
                "priority_rank": pa.array(
                    [r["priority_rank"] for r in sar_records], type=pa.int32()
                ),
                "h3_res8": pa.array([r["h3_res8"] for r in sar_records], type=pa.uint64()),
                "origin_lon": pa.array([r["origin_lon"] for r in sar_records], type=pa.float64()),
                "origin_lat": pa.array([r["origin_lat"] for r in sar_records], type=pa.float64()),
                "target_lon": pa.array([r["lon"] for r in sar_records], type=pa.float64()),
                "target_lat": pa.array([r["lat"] for r in sar_records], type=pa.float64()),
                "eta_p50_min": pa.array([r["eta_p50_min"] for r in sar_records], type=pa.float32()),
                "eta_p95_min": pa.array([r["eta_p95_min"] for r in sar_records], type=pa.float32()),
                "access_mode": pa.array([r["access_mode"] for r in sar_records], type=pa.string()),
            }
        ),
        sar_routes_parquet,
        compression="zstd",
    )

    total_wall_ms = (time.perf_counter() - t_start) * 1000.0
    return {
        "region": reg,
        "mag": float(mag),
        "fault_trace": fault_trace,
        "occupancy": occupancy,
        "run_dir": str(run_dir),
        "total_wall_ms": round(total_wall_ms, 2),
        "module_a": impact_summary,
        "module_b": {
            k: v
            for k, v in road_summary.items()
            if not k.startswith("target_")
        },
        "module_c": shelter_summary,
        "module_d": {
            "sector_count": len(sar_records),
            "air_or_foot_count": sum(1 for r in sar_records if r["access_mode"] == "AIR_OR_FOOT"),
            "contraflow_count": sum(1 for r in sar_records if r["access_mode"] == "CONTRAFLOW"),
            "total_required_teams": sum(int(r["required_heavy_teams"]) for r in sar_records),
            "total_required_cranes": sum(int(r["required_cranes"]) for r in sar_records),
            "top_sectors": [
                {k: v for k, v in r.items() if k != "geometry"} for r in sar_records[:10]
            ],
        },
        "module_e": fac_info["summary"],
        "h3_aggregates": {
            "cells": h3_cells,
            "lons": h3_lons.tolist(),
            "lats": h3_lats.tolist(),
            "building_counts": h3_df["building_count"].astype(int).tolist(),
            "mean_pga_g": h3_df["mean_pga_g"].astype(float).tolist(),
            "mean_expected_damage": h3_df["mean_expected_damage"].astype(float).tolist(),
            "sum_collapse_prob": h3_df["sum_collapse_prob"].astype(float).tolist(),
            "sum_debris_m3": h3_df["sum_debris_m3"].astype(float).tolist(),
            "sum_fatalities": h3_fatal.tolist(),
            "sum_loss_usd": h3_df["sum_loss_usd"].astype(float).tolist(),
        },
        "artifacts": {
            "building_impact_parquet": str(impact_path),
            "road_edge_status_parquet": str(road_edge_parquet),
            "od_travel_time_matrix_parquet": str(od_parquet),
            "isolated_polygons_parquet": str(isolated_parquet),
            "shelter_allocation_parquet": str(shelter_alloc_parquet),
            "shelter_status_parquet": str(shelter_status_parquet),
            "overload_alerts_json": str(overload_alerts_json),
            "sar_priority_sectors_parquet": str(sar_sectors_parquet),
            "sar_dispatch_routes_parquet": str(sar_routes_parquet),
            "infrastructure_cascade_parquet": str(infra_parquet),
            "critical_node_alerts_json": str(crit_alerts_json),
        },
    }
