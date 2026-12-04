"""PostGIS spatial loader & Martin vector tile SQL exporter matching `docker/postgis/initdb.sql`."""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import duckdb
from shapely import wkb as shp_wkb

from zemin.tile_service import _normalize_region, _resolve_buildings_parquet


def _sql_str(val: str) -> str:
    return "'" + val.replace("'", "''") + "'"


def export_region_to_postgis_sql(
    region: str,
    output_sql_path: Path | str,
    *,
    max_buildings: int = 5000,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Generate schema-aligned PostGIS `INSERT` SQL for `exposure.buildings` and `facilities`."""
    reg = _normalize_region(region)
    parquet_path = _resolve_buildings_parquet(reg, prod_dir)
    base_dir = parquet_path.parent
    out_path = Path(output_sql_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lim = max(1, int(max_buildings))

    p_esc = str(parquet_path).replace("'", "''")
    con = duckdb.connect()
    try:
        bld_rows = con.execute(
            f"""
            SELECT
                h3_res8::UBIGINT AS h3_u64,
                typology,
                floors,
                year_built,
                GREATEST(footprint_area_m2, 20.0) * GREATEST(floors, 1) AS gross_m2,
                geometry
            FROM read_parquet('{p_esc}')
            LIMIT {lim}
            """
        ).fetchall()

        fac_rows: list[tuple[Any, ...]] = []
        fac_path = base_dir / f"{reg}_facilities.parquet"
        if fac_path.exists():
            f_esc = str(fac_path).replace("'", "''")
            fac_rows = con.execute(
                f"""
                SELECT facility_type, name, capacity, lon, lat
                FROM read_parquet('{f_esc}')
                """
            ).fetchall()
    finally:
        con.close()

    lines: list[str] = [
        f"-- ZeminRisk PostGIS bulk exposure load for region: {reg}",
        "BEGIN;",
        "",
    ]

    exported_bld = 0
    for h3_u64, typology, floors, year_built, gross_m2, geom_raw in bld_rows:
        if geom_raw is None:
            continue
        geom_bytes = bytes(geom_raw)
        wkt = shp_wkb.loads(geom_bytes).wkt
        h3_hex = f"{int(h3_u64):x}"[:16]
        fl_i = max(1, int(floors or 1))
        yr_i = int(year_built or 1999)
        gross_f = float(gross_m2 or 120.0)
        repl_usd = round(gross_f * 750.0, 2)
        occ_night = max(1, int(round(gross_f * 0.032 * 0.92)))
        occ_day = max(1, int(round(gross_f * 0.032 * 0.68)))
        lines.append(
            "INSERT INTO exposure.buildings "
            "(h3_index, gem_taxonomy, stories, construction_year, replacement_cost_usd, "
            "occupancy_night, occupancy_day, geom) VALUES ("
            f"{_sql_str(h3_hex)}, {_sql_str(str(typology))}, {fl_i}, {yr_i}, {repl_usd}, "
            f"{occ_night}, {occ_day}, ST_Multi(ST_GeomFromText({_sql_str(wkt)}, 4326)));"
        )
        exported_bld += 1

    exported_fac = 0
    for ftype, name, cap, lon, lat in fac_rows:
        cap_i = max(0, int(cap or 0))
        lines.append(
            "INSERT INTO exposure.facilities "
            "(facility_type, name, bed_capacity, is_operational, geom) VALUES ("
            f"{_sql_str(str(ftype or 'FACILITY'))}, {_sql_str(str(name or 'Unnamed'))}, "
            f"{cap_i}, TRUE, ST_SetSRID(ST_MakePoint({float(lon):.6f}, {float(lat):.6f}), 4326));"
        )
        exported_fac += 1

    lines.extend(["", "COMMIT;", ""])
    sql_text = "\n".join(lines)
    out_path.write_text(sql_text, encoding="utf-8")

    return {
        "status": "success",
        "region": reg,
        "output_sql_path": str(out_path),
        "buildings_exported": exported_bld,
        "facilities_exported": exported_fac,
        "bytes": out_path.stat().st_size,
    }


def sync_region_to_postgis(
    region: str,
    dsn: str,
    *,
    max_buildings: int = 5000,
    prod_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute regional PostGIS sync via `psycopg` or `psycopg2` against `dsn`."""
    import tempfile

    pg_mod: Any = None
    for mod_name in ("psycopg", "psycopg2"):
        try:
            pg_mod = importlib.import_module(mod_name)
            break
        except ImportError:
            continue
    if pg_mod is None:
        raise RuntimeError(
            "PostGIS driver missing (install psycopg or psycopg2, or use "
            "`export_region_to_postgis_sql` to generate offline SQL)."
        )

    with tempfile.NamedTemporaryFile(suffix=".sql", delete=False) as tf:
        sql_path = Path(tf.name)
    try:
        meta = export_region_to_postgis_sql(
            region, sql_path, max_buildings=max_buildings, prod_dir=prod_dir
        )
        sql_payload = sql_path.read_text(encoding="utf-8")
        with pg_mod.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute(sql_payload)
        return {**meta, "synced": True}
    finally:
        sql_path.unlink(missing_ok=True)
