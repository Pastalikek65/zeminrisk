"""City-scale multi-hazard cascade engine: Hydrological Coastal Tsunami & Hamada Fire Spread.

Upgrades raw elevation bathtub filtering to a hydrologically connected coastal flood-fill
on 30m Copernicus DEM GeoTIFFs with overland runup attenuation (Hills & Mader / FEMA
0.45 m/km slope decay), excluding disconnected interior basins/quarries.
"""

from __future__ import annotations

import heapq
import math
from collections import deque
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import numpy.typing as npt
import zemin_core  # type: ignore[import-untyped]

from zemin.ops_pipeline import PROD_DATA_DIR
from zemin.tile_service import _normalize_region, _resolve_buildings_parquet


def _try_get_risk_arrays(
    region: str,
    scenario_id: str,
    expected_rows: int,
) -> tuple[npt.NDArray[np.int32], npt.NDArray[np.float64], npt.NDArray[np.float64], str] | None:
    try:
        grades, cprobs, pgas = zemin_core.get_city_risk_arrays(region, scenario_id)
    except (ValueError, RuntimeError):
        return None
    if len(grades) != expected_rows:
        return None
    cp_arr = np.asarray(cprobs, dtype=np.float64)
    pga_arr = np.asarray(pgas, dtype=np.float64)
    if float(np.max(cp_arr, initial=0.0)) <= 1e-6:
        return None
    dg_arr = np.asarray(grades, dtype=np.int32)
    return dg_arr, cp_arr, pga_arr, f"scenario:{scenario_id}"


def _evaluate_newmark_landslide(
    region: str,
    dem_path: Path,
    p_escaped: str,
    con: duckdb.DuckDBPyConnection,
    pga_arr: npt.NDArray[np.float64] | None,
) -> dict[str, Any]:
    """Compute Jibson (2007) Newmark seismic landslide displacement Dn (cm) from 30m DEM slope."""
    if not dem_path.exists():
        return {
            "model": "Jibson (2007) Newmark Rigid-Block (DEM unavailable)",
            "high_risk_buildings": 0,
            "moderate_risk_buildings": 0,
            "max_newmark_dn_cm": 0.0,
            "mean_slope_deg_high_risk": 0.0,
            "top_hotspots": [],
            "geojson": {"type": "FeatureCollection", "features": []},
        }

    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds

    with rasterio.open(dem_path) as src:
        max_dim = 480
        scale = max(1.0, max(src.width, src.height) / float(max_dim))
        out_w = max(16, int(round(src.width / scale)))
        out_h = max(16, int(round(src.height / scale)))
        elev = src.read(1, out_shape=(out_h, out_w), resampling=Resampling.bilinear).astype(
            np.float64
        )
        b = src.bounds
        min_lon, min_lat, max_lon, max_lat = (
            float(b.left),
            float(b.bottom),
            float(b.right),
            float(b.top),
        )
        inv_tr = ~from_bounds(min_lon, min_lat, max_lon, max_lat, out_w, out_h)

    elev = np.where(np.isfinite(elev), elev, 0.0)
    mean_lat = 0.5 * (min_lat + max_lat)
    cos_lat = max(0.2, math.cos(math.radians(mean_lat)))
    dx_m = ((max_lon - min_lon) / max(1, out_w)) * 111_320.0 * cos_lat
    dy_m = ((max_lat - min_lat) / max(1, out_h)) * 110_574.0
    dz_dy, dz_dx = np.gradient(elev, max(5.0, dy_m), max(5.0, dx_m))
    slope_deg_grid = np.clip(np.degrees(np.arctan(np.hypot(dz_dx, dz_dy))), 0.0, 58.0)

    bldg_df = con.execute(
        f"""
        SELECT
            h3_res8::UBIGINT AS h3_u64,
            centroid_lon::DOUBLE AS lon,
            centroid_lat::DOUBLE AS lat,
            COALESCE(vs30_ms, 300.0)::DOUBLE AS vs30_ms
        FROM read_parquet('{p_escaped}')
        """
    ).fetchnumpy()
    lons = bldg_df["lon"].astype(np.float64)
    lats = bldg_df["lat"].astype(np.float64)
    h3_u64 = bldg_df["h3_u64"].astype(np.uint64)
    vs30 = np.clip(bldg_df["vs30_ms"].astype(np.float64), 150.0, 1000.0)

    cols = np.clip(
        np.floor(inv_tr.a * lons + inv_tr.b * lats + inv_tr.c).astype(np.int64), 0, out_w - 1
    )
    rows = np.clip(
        np.floor(inv_tr.d * lons + inv_tr.e * lats + inv_tr.f).astype(np.int64), 0, out_h - 1
    )
    slopes = slope_deg_grid[rows, cols]

    # Jibson (2007) infinite-slope critical acceleration a_c and displacement Dn (cm)
    alpha_rad = np.radians(np.maximum(slopes, 1.5))
    phi_deg = 25.0 + 13.0 * np.clip((vs30 - 180.0) / 420.0, 0.0, 1.0)
    tan_phi = np.tan(np.radians(phi_deg))
    c_eff = 0.22
    m_wet = 0.25
    fs = c_eff / np.maximum(np.sin(alpha_rad), 0.06) + (
        (1.0 - 0.35 * m_wet) * tan_phi
    ) / np.tan(alpha_rad)
    fs = np.where(slopes < 8.0, np.maximum(fs, 1.15), np.maximum(fs, 1.02))
    ac = np.maximum(0.025, (fs - 1.0) * np.sin(alpha_rad))

    if pga_arr is not None and len(pga_arr) == len(lons):
        pga_eff = np.clip(pga_arr, 0.05, 2.5)
    else:
        pga_eff = np.full(len(lons), 0.55 if region != "istanbul" else 0.45, dtype=np.float64)

    ratio = np.clip(ac / pga_eff, 0.05, 0.999)
    active = (slopes >= 8.0) & (pga_eff > ac)
    dn_raw = np.power(10.0, 0.215) * np.power(1.0 - ratio, 2.341) * np.power(ratio, -1.438)
    dn_cm = np.where(active, np.clip(dn_raw, 0.0, 250.0), 0.0)

    high_mask = dn_cm >= 5.0
    mod_mask = (dn_cm >= 1.0) & (~high_mask)
    high_cnt = int(np.sum(high_mask))
    mod_cnt = int(np.sum(mod_mask))
    max_dn = round(float(np.max(dn_cm, initial=0.0)), 2)
    mean_slope_hi = round(float(np.mean(slopes[high_mask])), 1) if high_cnt > 0 else 0.0

    hotspots: list[dict[str, Any]] = []
    any_mask = high_mask | mod_mask
    if np.any(any_mask):
        m_h3 = h3_u64[any_mask]
        m_lon = lons[any_mask]
        m_lat = lats[any_mask]
        m_dn = dn_cm[any_mask]
        m_slp = slopes[any_mask]
        m_hi = high_mask[any_mask]
        uniq_h3, inv_idx = np.unique(m_h3, return_inverse=True)
        for idx_u, h3_val in enumerate(uniq_h3.tolist()):
            cell_m = inv_idx == idx_u
            hi_c = int(np.sum(m_hi[cell_m]))
            tot_c = int(np.sum(cell_m))
            hotspots.append(
                {
                    "h3_index": f"{int(h3_val):x}",
                    "high_risk_buildings": hi_c,
                    "affected_buildings": tot_c,
                    "lon": round(float(np.mean(m_lon[cell_m])), 6),
                    "lat": round(float(np.mean(m_lat[cell_m])), 6),
                    "mean_slope_deg": round(float(np.mean(m_slp[cell_m])), 1),
                    "mean_dn_cm": round(float(np.mean(m_dn[cell_m])), 2),
                    "max_dn_cm": round(float(np.max(m_dn[cell_m])), 2),
                }
            )
        hotspots.sort(key=lambda c: (-int(c["high_risk_buildings"]), -float(c["max_dn_cm"])))

    top_spots = hotspots[:25]
    cell_m = round(0.5 * (dx_m + dy_m))
    return {
        "model": f"Jibson (2007) Newmark Rigid-Block (30m DEM ~{cell_m}m slope)",
        "high_risk_buildings": high_cnt,
        "moderate_risk_buildings": mod_cnt,
        "max_newmark_dn_cm": max_dn,
        "mean_slope_deg_high_risk": mean_slope_hi,
        "top_hotspots": top_spots,
        "geojson": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                    "properties": {
                        "h3_index": c["h3_index"],
                        "high_risk_buildings": c["high_risk_buildings"],
                        "affected_buildings": c["affected_buildings"],
                        "mean_slope_deg": c["mean_slope_deg"],
                        "mean_dn_cm": c["mean_dn_cm"],
                        "max_dn_cm": c["max_dn_cm"],
                        "color": (
                            "#dc2626" if float(c["max_dn_cm"]) >= 15.0 else "#f59e0b"
                        ),
                    },
                }
                for c in top_spots
            ],
        },
    }


def _compute_hydrological_flood_grid(
    region: str,
    dem_path: Path,
    runup_m: float,
    *,
    attenuation_m_per_km: float = 0.45,
    max_dim: int = 560,
) -> tuple[npt.NDArray[np.float32], Any, float, float]:
    """Run hydrologically connected 8-neighbor coastal flood-fill with overland runup decay.

    Returns `(depth_m_grid, inv_affine, max_inland_km, pixel_size_m)`.
    """
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds

    with rasterio.open(dem_path) as src:
        scale = max(1.0, max(src.width, src.height) / float(max_dim))
        out_w = max(16, int(round(src.width / scale)))
        out_h = max(16, int(round(src.height / scale)))
        elev = src.read(
            1,
            out_shape=(out_h, out_w),
            resampling=Resampling.bilinear,
        ).astype(np.float32)
        b = src.bounds
        min_lon, min_lat, max_lon, max_lat = (
            float(b.left),
            float(b.bottom),
            float(b.right),
            float(b.top),
        )
        transform = from_bounds(min_lon, min_lat, max_lon, max_lat, out_w, out_h)

    inv_transform = ~transform
    elev = np.where(np.isfinite(elev), elev, 9999.0)
    mean_lat = 0.5 * (min_lat + max_lat)
    cos_lat = max(0.2, math.cos(math.radians(mean_lat)))
    dx_km = ((max_lon - min_lon) / max(1, out_w)) * 111.32 * cos_lat
    dy_km = ((max_lat - min_lat) / max(1, out_h)) * 110.574
    diag_km = math.hypot(dx_km, dy_km)
    px_m = 1000.0 * 0.5 * (dx_km + dy_km)

    if runup_m <= 0.0:
        return np.zeros((out_h, out_w), dtype=np.float32), inv_transform, 0.0, px_m

    # Row-center latitudes for Marmara sea-source filtering in Istanbul
    row_lats = max_lat - (np.arange(out_h, dtype=np.float64) + 0.5) * (
        (max_lat - min_lat) / float(out_h)
    )
    source_band = (
        row_lats <= 41.12 if region == "istanbul" else np.ones(out_h, dtype=bool)
    )

    # 1. Identify hydrologically connected open-water sea pixels starting from raster borders
    sea_candidate = (elev <= 0.5) & source_band[:, None]
    connected_sea = np.zeros((out_h, out_w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    for c in range(out_w):
        if sea_candidate[0, c]:
            connected_sea[0, c] = True
            q.append((0, c))
        if sea_candidate[out_h - 1, c] and not connected_sea[out_h - 1, c]:
            connected_sea[out_h - 1, c] = True
            q.append((out_h - 1, c))
    for r in range(out_h):
        if sea_candidate[r, 0] and not connected_sea[r, 0]:
            connected_sea[r, 0] = True
            q.append((r, 0))
        if sea_candidate[r, out_w - 1] and not connected_sea[r, out_w - 1]:
            connected_sea[r, out_w - 1] = True
            q.append((r, out_w - 1))

    while q:
        r, c = q.popleft()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            in_bounds = 0 <= nr < out_h and 0 <= nc < out_w
            if in_bounds and sea_candidate[nr, nc] and not connected_sea[nr, nc]:
                connected_sea[nr, nc] = True
                q.append((nr, nc))

    if not np.any(connected_sea):
        return np.zeros((out_h, out_w), dtype=np.float32), inv_transform, 0.0, px_m

    # 2. Dijkstra inland wave propagation from shoreline with hydraulic runup decay
    water_surface = np.full((out_h, out_w), -999.0, dtype=np.float32)
    dist_km_grid = np.full((out_h, out_w), 999.0, dtype=np.float32)
    water_surface[connected_sea] = float(runup_m)
    dist_km_grid[connected_sea] = 0.0

    # Push only shoreline sea cells bordering low land (`elev < runup_m`)
    heap: list[tuple[float, int, int]] = []
    neighbors = (
        (-1, 0, dy_km),
        (1, 0, dy_km),
        (0, -1, dx_km),
        (0, 1, dx_km),
        (-1, -1, diag_km),
        (-1, 1, diag_km),
        (1, -1, diag_km),
        (1, 1, diag_km),
    )

    # Vectorized detection of shoreline sea pixels adjacent to non-sea pixels
    land_mask = ~connected_sea
    adj_land = np.zeros_like(connected_sea)
    adj_land[1:, :] |= land_mask[:-1, :]
    adj_land[:-1, :] |= land_mask[1:, :]
    adj_land[:, 1:] |= land_mask[:, :-1]
    adj_land[:, :-1] |= land_mask[:, 1:]
    shore_rows, shore_cols = np.where(connected_sea & adj_land)
    for r_i, c_i in zip(shore_rows.tolist(), shore_cols.tolist(), strict=False):
        heapq.heappush(heap, (-float(runup_m), r_i, c_i))

    max_inland_km = 0.0
    while heap:
        neg_w, r, c = heapq.heappop(heap)
        w = -neg_w
        if w < float(water_surface[r, c]) - 1e-3:
            continue
        cur_d = float(dist_km_grid[r, c])
        for dr, dc, step_km in neighbors:
            nr, nc = r + dr, c + dc
            if not (0 <= nr < out_h and 0 <= nc < out_w):
                continue
            if connected_sea[nr, nc] or not source_band[nr]:
                continue
            next_w = w - attenuation_m_per_km * step_km
            cell_elev = float(elev[nr, nc])
            if next_w <= cell_elev + 0.02:
                continue
            if next_w > float(water_surface[nr, nc]) + 0.02:
                water_surface[nr, nc] = float(next_w)
                nd = cur_d + step_km
                dist_km_grid[nr, nc] = float(nd)
                if nd > max_inland_km:
                    max_inland_km = nd
                heapq.heappush(heap, (-next_w, nr, nc))

    depth_grid = np.where(
        (~connected_sea) & (water_surface > elev),
        np.maximum(0.0, water_surface - elev),
        0.0,
    ).astype(np.float32)
    return depth_grid, inv_transform, max_inland_km, px_m


def evaluate_city_multi_hazard(
    region: str,
    *,
    scenario_id: str = "default",
    tsunami_runup_m: float = 4.5,
    wind_speed_kmh: float = 25.0,
    wind_dir_deg: float = 270.0,
    attenuation_m_per_km: float = 0.45,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Evaluate 100% building stock for hydrologically connected tsunami & wind-driven FFE."""
    reg = _normalize_region(region)
    from zemin.tile_service import resolve_existing_scenario_id

    resolved_sid, _ = resolve_existing_scenario_id(reg, scenario_id)
    if tsunami_runup_m < 0.0 or tsunami_runup_m > 30.0:
        raise ValueError("tsunami_runup_m must be in [0, 30]")
    if wind_speed_kmh < 0.0 or wind_speed_kmh > 150.0:
        raise ValueError("wind_speed_kmh must be in [0, 150]")

    base_dir = Path(prod_dir) if prod_dir is not None else PROD_DATA_DIR
    parquet_path = _resolve_buildings_parquet(reg, base_dir)
    dem_path = base_dir / f"{reg}_dem_30m.tif"
    p_escaped = str(parquet_path).replace("'", "''")

    con = duckdb.connect()
    try:
        row_cnt = int(
            con.sql(f"SELECT COUNT(*) FROM read_parquet('{p_escaped}')").fetchall()[0][0]
        )
        risk_res = _try_get_risk_arrays(reg, resolved_sid, row_cnt)

        coastal_filter = "AND centroid_lat <= 41.12" if reg == "istanbul" else ""
        # Pull low-elevation candidate buildings once (fast columnar filter)
        cand_df = con.execute(
            f"""
            SELECT
                h3_res8::UBIGINT AS h3_u64,
                centroid_lon::DOUBLE AS lon,
                centroid_lat::DOUBLE AS lat,
                elevation_m::DOUBLE AS elev_m,
                (GREATEST(footprint_area_m2, 20.0) * GREATEST(floors, 1) * 0.029)::DOUBLE AS pop_est
            FROM read_parquet('{p_escaped}')
            WHERE elevation_m IS NOT NULL
              AND elevation_m >= -2.0
              AND elevation_m <= {float(tsunami_runup_m)}
              {coastal_filter}
            """
        ).fetchnumpy()

        cand_h3 = cand_df["h3_u64"].astype(np.uint64)
        cand_lons = cand_df["lon"].astype(np.float64)
        cand_lats = cand_df["lat"].astype(np.float64)
        cand_elev = cand_df["elev_m"].astype(np.float64)
        cand_pop = cand_df["pop_est"].astype(np.float64)
        bathtub_count = len(cand_lons)

        max_inland_km = 0.0
        disconnected_excluded = 0
        if dem_path.exists() and tsunami_runup_m > 0.0:
            depth_grid, inv_tr, max_inland_km, px_m = _compute_hydrological_flood_grid(
                reg,
                dem_path,
                float(tsunami_runup_m),
                attenuation_m_per_km=attenuation_m_per_km,
            )
            if bathtub_count > 0:
                gh, gw = depth_grid.shape
                raw_cols = np.floor(inv_tr.a * cand_lons + inv_tr.b * cand_lats + inv_tr.c).astype(
                    np.int64
                )
                raw_rows = np.floor(inv_tr.d * cand_lons + inv_tr.e * cand_lats + inv_tr.f).astype(
                    np.int64
                )
                in_bounds = (
                    (raw_cols >= 0) & (raw_cols < gw) & (raw_rows >= 0) & (raw_rows < gh)
                )
                grid_depth = np.zeros(bathtub_count, dtype=np.float64)
                if np.any(in_bounds):
                    grid_depth[in_bounds] = depth_grid[
                        raw_rows[in_bounds], raw_cols[in_bounds]
                    ].astype(np.float64)
                # Use fine building DEM elevation to refine depth wherever hydrologically connected
                connected_mask = grid_depth > 0.01
                bldg_depth = np.where(
                    connected_mask,
                    np.maximum(0.05, np.minimum(grid_depth, float(tsunami_runup_m) - cand_elev)),
                    0.0,
                )
                disconnected_excluded = int(bathtub_count - int(np.sum(connected_mask)))
            else:
                connected_mask = np.zeros(0, dtype=bool)
                bldg_depth = np.zeros(0, dtype=np.float64)
            coastal_model = (
                f"Hydrologically Connected 30m DEM Flood-Fill (~{round(px_m)}m grid, "
                f"{attenuation_m_per_km:.2f} m/km decay)"
            )
        else:
            connected_mask = np.ones(bathtub_count, dtype=bool)
            bldg_depth = np.maximum(0.0, float(tsunami_runup_m) - cand_elev)
            coastal_model = "Elevation Bathtub Fallback (DEM unavailable)"

        # Aggregate connected tsunami buildings by H3 cell
        inundated_buildings = int(np.sum(connected_mask))
        inundated_pop = float(np.sum(cand_pop[connected_mask])) if inundated_buildings > 0 else 0.0
        mean_depth = float(np.mean(bldg_depth[connected_mask])) if inundated_buildings > 0 else 0.0
        max_depth = float(np.max(bldg_depth[connected_mask])) if inundated_buildings > 0 else 0.0

        tsunami_cells: list[dict[str, Any]] = []
        if inundated_buildings > 0:
            c_h3 = cand_h3[connected_mask]
            c_lon = cand_lons[connected_mask]
            c_lat = cand_lats[connected_mask]
            c_dep = bldg_depth[connected_mask]
            c_pop = cand_pop[connected_mask]
            uniq_h3, inv_idx = np.unique(c_h3, return_inverse=True)
            for idx_u, h3_u in enumerate(uniq_h3.tolist()):
                m = inv_idx == idx_u
                tsunami_cells.append(
                    {
                        "h3_index": f"{int(h3_u):x}",
                        "inundated_buildings": int(np.sum(m)),
                        "lon": round(float(np.mean(c_lon[m])), 6),
                        "lat": round(float(np.mean(c_lat[m])), 6),
                        "mean_depth_m": round(float(np.mean(c_dep[m])), 2),
                        "max_depth_m": round(float(np.max(c_dep[m])), 2),
                        "affected_population": int(round(float(np.sum(c_pop[m])))),
                    }
                )
            tsunami_cells.sort(key=lambda item: -int(item["inundated_buildings"]))

        inundated_h3_count = len(tsunami_cells)
        top_tsunami_cells = tsunami_cells[:40]

        if risk_res is not None:
            import pyarrow as pa

            dg_arr, cp_arr, pga_arr, risk_source = risk_res
            risk_tbl = pa.table(
                {
                    "row_idx": pa.array(np.arange(row_cnt, dtype=np.int32)),
                    "dg": pa.array(dg_arr),
                    "cprob": pa.array(cp_arr),
                }
            )
            con.register("_mh_risk", risk_tbl)
            ffe_rows = con.execute(
                f"""
                WITH base AS (
                    SELECT
                        (row_number() OVER () - 1)::INTEGER AS row_idx,
                        h3_res8,
                        centroid_lon,
                        centroid_lat,
                        footprint_area_m2,
                        floors,
                        typology
                    FROM read_parquet('{p_escaped}')
                )
                SELECT
                    b.h3_res8::UBIGINT AS h3_u64,
                    COUNT(*)::INTEGER AS bcount,
                    AVG(b.centroid_lon)::DOUBLE AS lon,
                    AVG(b.centroid_lat)::DOUBLE AS lat,
                    SUM(
                        GREATEST(b.footprint_area_m2, 20.0) * GREATEST(b.floors, 1)
                    )::DOUBLE AS gross_m2,
                    SUM(
                        CASE
                            WHEN r.dg >= 3 THEN 0.014 * GREATEST(r.cprob, 0.25)
                            ELSE 0.0025 * r.cprob + 0.00015
                        END
                    )::DOUBLE AS expected_ignitions,
                    AVG(r.cprob)::DOUBLE AS mean_cprob
                FROM base b
                JOIN _mh_risk r USING (row_idx)
                GROUP BY b.h3_res8
                ORDER BY expected_ignitions DESC
                LIMIT 40
                """
            ).fetchall()
            con.unregister("_mh_risk")
        else:
            risk_source = "typology_prior_baseline"
            ffe_rows = con.execute(
                f"""
                WITH base AS (
                    SELECT
                        h3_res8,
                        centroid_lon,
                        centroid_lat,
                        footprint_area_m2,
                        floors,
                        (
                            CASE
                                WHEN typology LIKE 'MUR_%' THEN 0.24
                                WHEN typology LIKE 'CR_LFINF_CDL_%' THEN 0.16
                                WHEN typology LIKE 'CR_LFINF_CDM_%' THEN 0.07
                                ELSE 0.03
                            END
                            + CASE WHEN has_soft_story THEN 0.06 ELSE 0.0 END
                        ) AS prior_cp
                    FROM read_parquet('{p_escaped}')
                )
                SELECT
                    h3_res8::UBIGINT AS h3_u64,
                    COUNT(*)::INTEGER AS bcount,
                    AVG(centroid_lon)::DOUBLE AS lon,
                    AVG(centroid_lat)::DOUBLE AS lat,
                    SUM(
                        GREATEST(footprint_area_m2, 20.0) * GREATEST(floors, 1)
                    )::DOUBLE AS gross_m2,
                    SUM(0.0038 * prior_cp + 0.0002)::DOUBLE AS expected_ignitions,
                    AVG(prior_cp)::DOUBLE AS mean_cprob
                FROM base
                GROUP BY h3_res8
                ORDER BY expected_ignitions DESC
                LIMIT 40
                """
            ).fetchall()
        landslide_res = _evaluate_newmark_landslide(
            reg,
            dem_path,
            p_escaped,
            con,
            risk_res[2] if risk_res is not None else None,
        )
    finally:
        con.close()

    # Hamada (1951) / HAZUS urban fire downwind spread velocity (m/min)
    wind_ms = float(wind_speed_kmh) / 3.6
    hamada_v_m_min = round(1.15 + 0.42 * wind_ms + 0.035 * (wind_ms ** 1.4), 2)
    wind_rad = math.radians(float(wind_dir_deg))
    downwind_km = max(0.08, (hamada_v_m_min * 45.0) / 1000.0)
    downwind_dlon = (downwind_km * math.sin(wind_rad)) / 88.0
    downwind_dlat = (downwind_km * math.cos(wind_rad)) / 111.0

    fire_hotspots: list[dict[str, Any]] = []
    total_ignitions = 0.0
    total_fire_exposed = 0
    for r in ffe_rows:
        h3_u64, bcount, lon, lat, gross_m2, ign_sum, mean_cp = r
        bcount_i = int(bcount)
        ign_f = float(ign_sum or 0.0)
        density_factor = min(1.0, (float(gross_m2 or 0.0) / max(bcount_i, 1)) / 800.0)
        spread_frac = min(0.85, (0.04 + 0.012 * wind_ms) * (0.6 + 0.6 * density_factor))
        exposed_b = int(round(bcount_i * spread_frac * min(1.0, ign_f * 0.45)))
        total_ignitions += ign_f
        total_fire_exposed += exposed_b
        fire_hotspots.append(
            {
                "h3_index": f"{int(h3_u64):x}",
                "building_count": bcount_i,
                "lon": round(float(lon), 6),
                "lat": round(float(lat), 6),
                "plume_end_lon": round(float(lon) + downwind_dlon, 6),
                "plume_end_lat": round(float(lat) + downwind_dlat, 6),
                "expected_ignitions": round(ign_f, 2),
                "mean_collapse_prob": round(float(mean_cp or 0.0), 4),
                "buildings_at_fire_risk": exposed_b,
            }
        )

    return {
        "status": "success",
        "region": reg,
        "scenario_id": scenario_id,
        "risk_source": risk_source,
        "tsunami": {
            "runup_m": float(tsunami_runup_m),
            "inundated_buildings": inundated_buildings,
            "inundated_population": int(round(inundated_pop)),
            "inundated_h3_cell_count": inundated_h3_count,
            "mean_inundation_depth_m": round(mean_depth, 2),
            "max_inundation_depth_m": round(max_depth, 2),
            "attenuation_m_per_km": float(attenuation_m_per_km),
            "max_inland_reach_km": round(max_inland_km, 2),
            "disconnected_sink_buildings_excluded": disconnected_excluded,
            "coastal_model": coastal_model,
            "top_cells": top_tsunami_cells,
            "geojson": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "Point",
                            "coordinates": [c["lon"], c["lat"]],
                        },
                        "properties": {
                            "h3_index": c["h3_index"],
                            "inundated_buildings": c["inundated_buildings"],
                            "mean_depth_m": c["mean_depth_m"],
                            "max_depth_m": c["max_depth_m"],
                            "affected_population": c["affected_population"],
                            "color": (
                                "#0284c7" if float(c["max_depth_m"]) >= 2.0 else "#38bdf8"
                            ),
                        },
                    }
                    for c in top_tsunami_cells
                ],
            },
        },
        "fire_following_earthquake": {
            "wind_speed_kmh": float(wind_speed_kmh),
            "wind_dir_deg": float(wind_dir_deg),
            "hamada_spread_rate_m_min": hamada_v_m_min,
            "expected_ignitions_top40": round(total_ignitions, 1),
            "buildings_at_fire_risk": total_fire_exposed,
            "top_hotspots": fire_hotspots[:20],
            "geojson": {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [h["lon"], h["lat"]],
                                [h["plume_end_lon"], h["plume_end_lat"]],
                            ],
                        },
                        "properties": {
                            "h3_index": h["h3_index"],
                            "expected_ignitions": h["expected_ignitions"],
                            "buildings_at_fire_risk": h["buildings_at_fire_risk"],
                            "color": (
                                "#ef4444"
                                if float(h["expected_ignitions"]) >= 1.5
                                else "#f97316"
                            ),
                        },
                    }
                    for h in fire_hotspots[:20]
                ],
            },
        },
        "landslide": landslide_res,
    }
