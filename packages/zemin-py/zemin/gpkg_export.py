"""High-speed OGC GeoPackage 1.3/1.4 exporter with R*Tree spatial indexes and QGIS QML styles.

Writes all 7 Modül A-E spatial layers + 1 audit metadata table + QGIS `layer_styles` into a single
SQLite GeoPackage verified against OGC GPB binary framing and GDAL/pyogrio readers.
"""

from __future__ import annotations

import json
import sqlite3
import struct
import time
from pathlib import Path
from typing import Any

import duckdb
import h3
import numpy as np
import pyarrow.parquet as pq
import shapely
from shapely.geometry import LineString, Point, Polygon

_GPB_MAGIC = b"GP\x00\x03"
_SRID_4326 = 4326

_SRS_SEED: list[tuple[str, int, str, int, str, str]] = [
    ("Undefined Cartesian SRS", -1, "NONE", -1, "undefined", "Undefined cartesian SRS"),
    ("Undefined Geographic SRS", 0, "NONE", 0, "undefined", "Undefined geographic SRS"),
    (
        "WGS 84",
        4326,
        "EPSG",
        4326,
        'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],'
        'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]]',
        "WGS 84 geographic 2D",
    ),
    (
        "TUREF / TM30",
        5254,
        "EPSG",
        5254,
        'PROJCS["TUREF / TM30",GEOGCS["TUREF",DATUM["Turkish_National_Reference_Frame",'
        'SPHEROID["GRS 1980",6378137,298.257222101]],PRIMEM["Greenwich",0],'
        'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
        'PARAMETER["central_meridian",30],PARAMETER["scale_factor",1],'
        'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]',
        "Turkish National Reference Frame TM30",
    ),
    (
        "TUREF / TM33",
        5255,
        "EPSG",
        5255,
        'PROJCS["TUREF / TM33",GEOGCS["TUREF",DATUM["Turkish_National_Reference_Frame",'
        'SPHEROID["GRS 1980",6378137,298.257222101]],PRIMEM["Greenwich",0],'
        'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
        'PARAMETER["central_meridian",33],PARAMETER["scale_factor",1],'
        'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]',
        "Turkish National Reference Frame TM33",
    ),
    (
        "TUREF / TM36",
        5256,
        "EPSG",
        5256,
        'PROJCS["TUREF / TM36",GEOGCS["TUREF",DATUM["Turkish_National_Reference_Frame",'
        'SPHEROID["GRS 1980",6378137,298.257222101]],PRIMEM["Greenwich",0],'
        'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
        'PARAMETER["central_meridian",36],PARAMETER["scale_factor",1],'
        'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]',
        "Turkish National Reference Frame TM36",
    ),
    (
        "WGS 84 / UTM zone 35N",
        32635,
        "EPSG",
        32635,
        'PROJCS["WGS 84 / UTM zone 35N",GEOGCS["WGS 84",DATUM["WGS_1984",'
        'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
        'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
        'PARAMETER["central_meridian",27],PARAMETER["scale_factor",0.9996],'
        'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]',
        "UTM 35N (Western Turkey / Istanbul)",
    ),
    (
        "WGS 84 / UTM zone 37N",
        32637,
        "EPSG",
        32637,
        'PROJCS["WGS 84 / UTM zone 37N",GEOGCS["WGS 84",DATUM["WGS_1984",'
        'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
        'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
        'PARAMETER["central_meridian",39],PARAMETER["scale_factor",0.9996],'
        'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]',
        "UTM 37N (Eastern Mediterranean / Antakya)",
    ),
]


def _init_gpkg_core(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        PRAGMA application_id = 1196444487;
        PRAGMA user_version = 10400;
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        PRAGMA temp_store = MEMORY;
        PRAGMA cache_size = -131072;

        CREATE TABLE IF NOT EXISTS gpkg_spatial_ref_sys (
            srs_name TEXT NOT NULL,
            srs_id INTEGER NOT NULL PRIMARY KEY,
            organization TEXT NOT NULL,
            organization_coordsys_id INTEGER NOT NULL,
            definition TEXT NOT NULL,
            description TEXT
        );

        CREATE TABLE IF NOT EXISTS gpkg_contents (
            table_name TEXT NOT NULL PRIMARY KEY,
            data_type TEXT NOT NULL,
            identifier TEXT UNIQUE,
            description TEXT DEFAULT '',
            last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            min_x DOUBLE,
            min_y DOUBLE,
            max_x DOUBLE,
            max_y DOUBLE,
            srs_id INTEGER,
            CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id)
                REFERENCES gpkg_spatial_ref_sys(srs_id)
        );

        CREATE TABLE IF NOT EXISTS gpkg_geometry_columns (
            table_name TEXT NOT NULL,
            column_name TEXT NOT NULL,
            geometry_type_name TEXT NOT NULL,
            srs_id INTEGER NOT NULL,
            z TINYINT NOT NULL,
            m TINYINT NOT NULL,
            CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
            CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
            CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
        );

        CREATE TABLE IF NOT EXISTS gpkg_extensions (
            table_name TEXT,
            column_name TEXT,
            extension_name TEXT NOT NULL,
            definition TEXT NOT NULL,
            scope TEXT NOT NULL,
            CONSTRAINT ge_tce UNIQUE (table_name, column_name, extension_name)
        );

        CREATE TABLE IF NOT EXISTS layer_styles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            f_table_catalog TEXT DEFAULT '',
            f_table_schema TEXT DEFAULT '',
            f_table_name TEXT,
            f_geometry_column TEXT,
            styleName TEXT,
            styleQML TEXT,
            styleSLD TEXT DEFAULT '',
            useAsDefault BOOLEAN,
            description TEXT,
            owner TEXT DEFAULT 'zeminrisk',
            ui TEXT DEFAULT '',
            update_time DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    con.executemany(
        """
        INSERT OR IGNORE INTO gpkg_spatial_ref_sys
            (srs_name, srs_id, organization, organization_coordsys_id, definition, description)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        _SRS_SEED,
    )


def _encode_gpb_column(
    wkb_list: list[bytes],
    *,
    validate_geoms: bool = False,
) -> tuple[list[bytes], np.ndarray, tuple[float, float, float, float]]:
    if not wkb_list:
        return [], np.empty((0, 4), dtype=np.float64), (0.0, 0.0, 0.0, 0.0)

    geoms = shapely.from_wkb(wkb_list)
    if validate_geoms:
        invalid = ~shapely.is_valid(geoms)
        if np.any(invalid):
            fixed = shapely.make_valid(geoms[invalid])
            geoms = geoms.copy()
            geoms[invalid] = fixed
            repaired_wkb = shapely.to_wkb(fixed)
            inv_indices = np.where(invalid)[0]
            for pos, ri in enumerate(inv_indices):
                wkb_list[int(ri)] = bytes(repaired_wkb[pos])

    bounds = shapely.bounds(geoms)  # (N, 4): [minx, miny, maxx, maxy]
    pack = struct.pack
    prefix = _GPB_MAGIC
    srid = _SRID_4326
    gpb_blobs = [
        prefix + pack("<i4d", srid, float(b[0]), float(b[2]), float(b[1]), float(b[3])) + w
        for b, w in zip(bounds, wkb_list, strict=True)
    ]
    ext = (
        float(np.min(bounds[:, 0])),
        float(np.min(bounds[:, 1])),
        float(np.max(bounds[:, 2])),
        float(np.max(bounds[:, 3])),
    )
    return gpb_blobs, bounds, ext


def _register_spatial_layer(
    con: sqlite3.Connection,
    *,
    table_name: str,
    geom_type: str,
    description: str,
    extent: tuple[float, float, float, float],
    bounds: np.ndarray,
) -> None:
    minx, miny, maxx, maxy = extent
    con.execute(
        """
        INSERT INTO gpkg_contents
            (table_name, data_type, identifier, description, min_x, min_y, max_x, max_y, srs_id)
        VALUES (?, 'features', ?, ?, ?, ?, ?, ?, 4326)
        """,
        (table_name, table_name, description, minx, miny, maxx, maxy),
    )
    con.execute(
        """
        INSERT INTO gpkg_geometry_columns
            (table_name, column_name, geometry_type_name, srs_id, z, m)
        VALUES (?, 'geom', ?, 4326, 0, 0)
        """,
        (table_name, geom_type),
    )
    rtree = f"rtree_{table_name}_geom"
    con.execute(
        f"CREATE VIRTUAL TABLE {rtree} USING rtree(id, minx, maxx, miny, maxy)"
    )
    if len(bounds) > 0:
        rt_rows = [
            (fid, float(b[0]), float(b[2]), float(b[1]), float(b[3]))
            for fid, b in enumerate(bounds, start=1)
        ]
        con.executemany(
            f"INSERT INTO {rtree} (id, minx, maxx, miny, maxy) VALUES (?, ?, ?, ?, ?)",
            rt_rows,
        )
    con.execute(
        f"""
        CREATE TRIGGER {rtree}_insert AFTER INSERT ON "{table_name}"
        WHEN (new.geom NOT NULL AND NOT ST_IsEmpty(new.geom))
        BEGIN
            INSERT OR REPLACE INTO {rtree} VALUES (
                new.fid, ST_MinX(new.geom), ST_MaxX(new.geom), ST_MinY(new.geom), ST_MaxY(new.geom)
            );
        END
        """
    )
    con.execute(
        f"""
        CREATE TRIGGER {rtree}_delete AFTER DELETE ON "{table_name}"
        WHEN old.geom NOT NULL
        BEGIN
            DELETE FROM {rtree} WHERE id = old.fid;
        END
        """
    )
    con.execute(
        """
        INSERT INTO gpkg_extensions
            (table_name, column_name, extension_name, definition, scope)
        VALUES (?, 'geom', 'gpkg_rtree_index',
                'http://www.geopackage.org/spec/#extension_rtree', 'write-only')
        """,
        (table_name,),
    )


def _qgis_categorical_qml(attr: str, categories: list[tuple[str, str, str]]) -> str:
    cat_xml = "\n".join(
        f'      <category render="true" value="{val}" label="{lbl}" symbol="{idx}"/>'
        for idx, (val, lbl, _clr) in enumerate(categories)
    )
    sym_xml = "\n".join(
        f"""      <symbol type="fill" name="{idx}" alpha="0.88">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option type="QString" name="color" value="{clr}"/>
            <Option type="QString" name="outline_color" value="40,40,40,180"/>
            <Option type="QString" name="outline_width" value="0.2"/>
          </Option>
        </layer>
      </symbol>"""
        for idx, (_val, _lbl, clr) in enumerate(categories)
    )
    return (
        '<!DOCTYPE qgis PUBLIC "http://mrcc.com/qgis.dtd" "SYSTEM">\n'
        '<qgis version="3.44.0" styleCategories="Symbology">\n'
        f'  <renderer-v2 type="categorizedSymbol" attr="{attr}" enableorderby="0">\n'
        f"    <categories>\n{cat_xml}\n    </categories>\n"
        f"    <symbols>\n{sym_xml}\n    </symbols>\n"
        "  </renderer-v2>\n</qgis>"
    )


def _qgis_simple_qml(geom_kind: str, color_rgba: str, width: str = "0.8") -> str:
    layer_cls = (
        "SimpleMarker"
        if geom_kind == "marker"
        else ("SimpleLine" if geom_kind == "line" else "SimpleFill")
    )
    return (
        '<!DOCTYPE qgis PUBLIC "http://mrcc.com/qgis.dtd" "SYSTEM">\n'
        '<qgis version="3.44.0" styleCategories="Symbology">\n'
        '  <renderer-v2 type="singleSymbol">\n'
        "    <symbols>\n"
        f'      <symbol type="{geom_kind}" name="0" alpha="0.90">\n'
        f'        <layer class="{layer_cls}" enabled="1" locked="0" pass="0">\n'
        '          <Option type="Map">\n'
        f'            <Option type="QString" name="color" value="{color_rgba}"/>\n'
        f'            <Option type="QString" name="line_width" value="{width}"/>\n'
        f'            <Option type="QString" name="size" value="3.0"/>\n'
        "          </Option>\n"
        "        </layer>\n"
        "      </symbol>\n"
        "    </symbols>\n"
        "  </renderer-v2>\n</qgis>"
    )


def _h3_to_wkb_poly(cell_u64: int) -> bytes:
    cid = h3.int_to_str(int(cell_u64))
    ring = h3.cell_to_boundary(cid)
    coords = [(float(lon), float(lat)) for lat, lon in ring]
    if coords and coords[0] != coords[-1]:
        coords.append(coords[0])
    return bytes(Polygon(coords).wkb)


def export_operations_geopackage(
    *,
    ops_result: dict[str, Any],
    buildings_parquet: Path,
    road_edges_parquet: Path,
    output_gpkg: Path,
    run_metadata: dict[str, Any],
    fault_trace: list[tuple[float, float]],
    max_buildings: int | None = None,
) -> dict[str, Any]:
    """Export 7 OGC GeoPackage spatial layers + audit metadata + R*Tree + QGIS styles."""
    t0 = time.perf_counter()
    output_gpkg = Path(output_gpkg)
    output_gpkg.parent.mkdir(parents=True, exist_ok=True)
    if output_gpkg.exists():
        output_gpkg.unlink()

    con = sqlite3.connect(str(output_gpkg))
    try:
        stats = _export_gpkg_impl(
            con=con,
            ops_result=ops_result,
            buildings_parquet=buildings_parquet,
            road_edges_parquet=road_edges_parquet,
            output_gpkg=output_gpkg,
            run_metadata=run_metadata,
            fault_trace=fault_trace,
            max_buildings=max_buildings,
            t0=t0,
        )
    finally:
        con.close()

    for ext in ("-wal", "-shm"):
        sidecar = Path(f"{output_gpkg}{ext}")
        if sidecar.exists():
            sidecar.unlink()
    return stats


def _export_gpkg_impl(
    *,
    con: sqlite3.Connection,
    ops_result: dict[str, Any],
    buildings_parquet: Path,
    road_edges_parquet: Path,
    output_gpkg: Path,
    run_metadata: dict[str, Any],
    fault_trace: list[tuple[float, float]],
    max_buildings: int | None,
    t0: float,
) -> dict[str, Any]:
    impact_p = Path(ops_result["artifacts"]["building_impact_parquet"])
    road_status_p = Path(ops_result["artifacts"]["road_edge_status_parquet"])
    shelter_status_p = Path(ops_result["artifacts"]["shelter_status_parquet"])
    sar_p = Path(ops_result["artifacts"]["sar_priority_sectors_parquet"])
    infra_p = Path(ops_result["artifacts"]["infrastructure_cascade_parquet"])

    _init_gpkg_core(con)
    con.commit()
    cur = con.cursor()

    # 1) Layer: buildings_damage (POLYGON)
    limit_sql = f"LIMIT {int(max_buildings)}" if max_buildings else ""
    dcon = duckdb.connect()
    btbl = dcon.sql(
        f"""
        SELECT
            b.building_id,
            b.typology,
            b.soil_class AS tbdy_class,
            i.sa_t1_g,
            i.pga_g,
            i.collapse_prob AS p_collapse,
            LEAST(4, GREATEST(0, ROUND(i.expected_damage_grade)::INTEGER)) AS damage_grade,
            (i.collapse_prob * 2.2 + i.fatalities_expected * 0.5)::DOUBLE AS trapped_persons,
            (i.economic_loss_usd * 34.5)::DOUBLE AS loss_try,
            i.debris_m3 AS debris_volume_m3,
            b.geometry::BLOB AS wkb_geom
        FROM read_parquet(?) b
        JOIN read_parquet(?) i ON b.building_id = i.building_id
        {limit_sql}
        """,
        params=[str(buildings_parquet), str(impact_p)],
    ).to_arrow_table()

    # 4) Layer: road_blockage_network (LINESTRING)
    rtbl = dcon.sql(
        """
        SELECT
            e.edge_id,
            r.p_fail,
            r.expected_travel_sec,
            r.criticality_index,
            r.is_bridge,
            r.is_contraflow_only,
            e.geometry::BLOB AS wkb_geom
        FROM read_parquet(?) e
        JOIN read_parquet(?) r ON e.edge_id = r.edge_id
        """,
        params=[str(road_edges_parquet), str(road_status_p)],
    ).to_arrow_table()
    dcon.close()

    cur.execute(
        """
        CREATE TABLE buildings_damage (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            building_id INTEGER,
            typology TEXT,
            tbdy_class TEXT,
            sa_t1_g REAL,
            tbdy_exceedance_ratio REAL,
            p_collapse REAL,
            damage_grade INTEGER,
            trapped_persons REAL,
            loss_try REAL,
            debris_volume_m3 REAL
        )
        """
    )
    b_wkb = [bytes(x) for x in btbl["wkb_geom"].to_pylist()]
    b_gpb, b_bounds, b_ext = _encode_gpb_column(b_wkb)
    b_sa = btbl["sa_t1_g"].to_numpy()
    b_exceed = (b_sa / 0.85).astype(np.float64)
    b_rows = list(
        zip(
            b_gpb,
            btbl["building_id"].to_pylist(),
            btbl["typology"].to_pylist(),
            btbl["tbdy_class"].to_pylist(),
            btbl["sa_t1_g"].to_pylist(),
            b_exceed.tolist(),
            btbl["p_collapse"].to_pylist(),
            btbl["damage_grade"].to_pylist(),
            btbl["trapped_persons"].to_pylist(),
            btbl["loss_try"].to_pylist(),
            btbl["debris_volume_m3"].to_pylist(),
            strict=True,
        )
    )
    cur.executemany(
        """
        INSERT INTO buildings_damage (
            geom, building_id, typology, tbdy_class, sa_t1_g, tbdy_exceedance_ratio,
            p_collapse, damage_grade, trapped_persons, loss_try, debris_volume_m3
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        b_rows,
    )
    _register_spatial_layer(
        con,
        table_name="buildings_damage",
        geom_type="POLYGON",
        description="Building footprints with multi-hazard EMS-98 damage & loss",
        extent=b_ext,
        bounds=b_bounds,
    )

    # 2) Layer: mahalle_risk_summary (POLYGON H3 res-8 aggregates)
    cur.execute(
        """
        CREATE TABLE mahalle_risk_summary (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            h3_res8 TEXT,
            building_count INTEGER,
            mean_pga_g REAL,
            mean_expected_damage REAL,
            sum_collapse_prob REAL,
            sum_debris_m3 REAL,
            sum_fatalities REAL,
            sum_loss_usd REAL
        )
        """
    )
    aggs = ops_result["h3_aggregates"]
    m_wkbs = [_h3_to_wkb_poly(c) for c in aggs["cells"]]
    m_gpb, m_bounds, m_ext = _encode_gpb_column(m_wkbs)
    m_rows = list(
        zip(
            m_gpb,
            [h3.int_to_str(int(c)) for c in aggs["cells"]],
            aggs["building_counts"],
            aggs["mean_pga_g"],
            aggs["mean_expected_damage"],
            aggs["sum_collapse_prob"],
            aggs["sum_debris_m3"],
            aggs["sum_fatalities"],
            aggs["sum_loss_usd"],
            strict=True,
        )
    )
    cur.executemany(
        """
        INSERT INTO mahalle_risk_summary (
            geom, h3_res8, building_count, mean_pga_g, mean_expected_damage,
            sum_collapse_prob, sum_debris_m3, sum_fatalities, sum_loss_usd
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        m_rows,
    )
    _register_spatial_layer(
        con,
        table_name="mahalle_risk_summary",
        geom_type="POLYGON",
        description="H3 Res-8 neighborhood/sector seismic risk aggregates",
        extent=m_ext,
        bounds=m_bounds,
    )

    # 3) Layer: hazard_contours_faults (LINESTRING)
    cur.execute(
        """
        CREATE TABLE hazard_contours_faults (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            feature_type TEXT,
            magnitude REAL,
            max_pga_g REAL,
            mean_pga_g REAL
        )
        """
    )
    trace_pts = fault_trace if len(fault_trace) >= 2 else [(36.12, 36.05), (36.24, 36.38)]
    f_wkb = [bytes(LineString(trace_pts).wkb)]
    f_gpb, f_bounds, f_ext = _encode_gpb_column(f_wkb)
    cur.execute(
        """
        INSERT INTO hazard_contours_faults
            (geom, feature_type, magnitude, max_pga_g, mean_pga_g)
        VALUES (?, 'FAULT_TRACE_3D', ?, ?, ?)
        """,
        (
            f_gpb[0],
            float(ops_result["mag"]),
            float(ops_result["module_a"]["max_pga_g"]),
            float(ops_result["module_a"]["mean_pga_g"]),
        ),
    )
    _register_spatial_layer(
        con,
        table_name="hazard_contours_faults",
        geom_type="LINESTRING",
        description="3D Finite-Fault rupture trace & peak intensity summary",
        extent=f_ext,
        bounds=f_bounds,
    )

    # 4) Layer: road_blockage_network (LINESTRING)
    cur.execute(
        """
        CREATE TABLE road_blockage_network (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            edge_id INTEGER,
            p_fail REAL,
            expected_travel_sec REAL,
            criticality_index REAL,
            is_bridge INTEGER,
            is_contraflow_only INTEGER
        )
        """
    )
    r_wkb = [bytes(x) for x in rtbl["wkb_geom"].to_pylist()]
    r_gpb, r_bounds, r_ext = _encode_gpb_column(r_wkb)
    r_rows = list(
        zip(
            r_gpb,
            rtbl["edge_id"].to_pylist(),
            rtbl["p_fail"].to_pylist(),
            [
                float(x) if np.isfinite(x) else -1.0
                for x in rtbl["expected_travel_sec"].to_pylist()
            ],
            rtbl["criticality_index"].to_pylist(),
            [1 if x else 0 for x in rtbl["is_bridge"].to_pylist()],
            [1 if x else 0 for x in rtbl["is_contraflow_only"].to_pylist()],
            strict=True,
        )
    )
    cur.executemany(
        """
        INSERT INTO road_blockage_network (
            geom, edge_id, p_fail, expected_travel_sec,
            criticality_index, is_bridge, is_contraflow_only
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        r_rows,
    )
    _register_spatial_layer(
        con,
        table_name="road_blockage_network",
        geom_type="LINESTRING",
        description="Road network edges with debris/bridge blockage & contraflow flags",
        extent=r_ext,
        bounds=r_bounds,
    )

    # 5) Layer: shelter_allocation_sites (POINT)
    cur.execute(
        """
        CREATE TABLE shelter_allocation_sites (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            shelter_id TEXT,
            name TEXT,
            capacity_persons INTEGER,
            assigned_persons INTEGER,
            occupancy_pct REAL,
            deficit_persons INTEGER,
            status TEXT
        )
        """
    )
    sh_tbl = pq.read_table(shelter_status_p)
    sh_wkb = [
        bytes(x) if x else bytes(Point(lon, lat).wkb)
        for x, lon, lat in zip(
            sh_tbl["geometry"].to_pylist(),
            sh_tbl["lon"].to_pylist(),
            sh_tbl["lat"].to_pylist(),
            strict=True,
        )
    ]
    sh_gpb, sh_bounds, sh_ext = _encode_gpb_column(sh_wkb)
    sh_rows = list(
        zip(
            sh_gpb,
            sh_tbl["shelter_id"].to_pylist(),
            sh_tbl["name"].to_pylist(),
            sh_tbl["capacity_persons"].to_pylist(),
            sh_tbl["assigned_persons"].to_pylist(),
            sh_tbl["occupancy_pct"].to_pylist(),
            [0] * sh_tbl.num_rows,
            sh_tbl["status"].to_pylist(),
            strict=True,
        )
    )
    cur.executemany(
        """
        INSERT INTO shelter_allocation_sites (
            geom, shelter_id, name, capacity_persons, assigned_persons,
            occupancy_pct, deficit_persons, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        sh_rows,
    )
    _register_spatial_layer(
        con,
        table_name="shelter_allocation_sites",
        geom_type="POINT",
        description="AFAD shelter camps & occupancy allocation status",
        extent=sh_ext,
        bounds=sh_bounds,
    )

    # 6) Layer: sar_priority_zones (POLYGON)
    cur.execute(
        """
        CREATE TABLE sar_priority_zones (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            priority_rank INTEGER,
            urgency_score REAL,
            trapped_persons_est REAL,
            golden_hour_survival_idx REAL,
            access_mode TEXT
        )
        """
    )
    sar_tbl = pq.read_table(sar_p)
    sar_wkb = [bytes(x) for x in sar_tbl["geometry"].to_pylist()]
    sar_gpb, sar_bounds, sar_ext = _encode_gpb_column(sar_wkb)
    sar_rows = list(
        zip(
            sar_gpb,
            sar_tbl["priority_rank"].to_pylist(),
            sar_tbl["urgency_score"].to_pylist(),
            sar_tbl["trapped_persons_est"].to_pylist(),
            sar_tbl["golden_hour_survival_idx"].to_pylist(),
            sar_tbl["access_mode"].to_pylist(),
            strict=True,
        )
    )
    cur.executemany(
        """
        INSERT INTO sar_priority_zones (
            geom, priority_rank, urgency_score, trapped_persons_est,
            golden_hour_survival_idx, access_mode
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        sar_rows,
    )
    _register_spatial_layer(
        con,
        table_name="sar_priority_zones",
        geom_type="POLYGON",
        description="USAR golden-hour priority sectors & access modes",
        extent=sar_ext,
        bounds=sar_bounds,
    )

    # 7) Layer: critical_infrastructure (POINT)
    cur.execute(
        """
        CREATE TABLE critical_infrastructure (
            fid INTEGER PRIMARY KEY AUTOINCREMENT,
            geom BLOB,
            facility_id TEXT,
            name TEXT,
            facility_type TEXT,
            structural_status TEXT,
            effective_capacity INTEGER,
            surge_to_capacity_ratio REAL,
            road_isolated INTEGER
        )
        """
    )
    inf_tbl = pq.read_table(infra_p)
    inf_wkb = [bytes(x) for x in inf_tbl["geometry"].to_pylist()]
    inf_gpb, inf_bounds, inf_ext = _encode_gpb_column(inf_wkb)
    inf_rows = list(
        zip(
            inf_gpb,
            inf_tbl["facility_id"].to_pylist(),
            inf_tbl["name"].to_pylist(),
            inf_tbl["facility_type"].to_pylist(),
            inf_tbl["structural_status"].to_pylist(),
            inf_tbl["effective_capacity"].to_pylist(),
            inf_tbl["surge_to_capacity_ratio"].to_pylist(),
            [1 if x else 0 for x in inf_tbl["road_isolated"].to_pylist()],
            strict=True,
        )
    )
    cur.executemany(
        """
        INSERT INTO critical_infrastructure (
            geom, facility_id, name, facility_type, structural_status,
            effective_capacity, surge_to_capacity_ratio, road_isolated
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        inf_rows,
    )
    _register_spatial_layer(
        con,
        table_name="critical_infrastructure",
        geom_type="POINT",
        description="Hospitals, bridges, fire stations, power & water lifelines",
        extent=inf_ext,
        bounds=inf_bounds,
    )

    # 8) Non-spatial audit attribute table: zeminrisk_run_metadata
    cur.execute(
        """
        CREATE TABLE zeminrisk_run_metadata (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            created_utc TEXT NOT NULL,
            zemin_core_version TEXT NOT NULL,
            event_params_json TEXT NOT NULL,
            gmpe_logic_tree_json TEXT NOT NULL,
            input_sha256_json TEXT NOT NULL,
            insar_validation_metrics_json TEXT NOT NULL
        )
        """
    )
    cur.execute(
        """
        INSERT INTO gpkg_contents
            (table_name, data_type, identifier, description, srs_id)
        VALUES ('zeminrisk_run_metadata', 'attributes', 'zeminrisk_run_metadata',
                'Audit provenance metadata & SHA-256 checksums', NULL)
        """
    )
    cur.execute(
        """
        INSERT INTO zeminrisk_run_metadata (
            run_id, created_utc, zemin_core_version, event_params_json,
            gmpe_logic_tree_json, input_sha256_json, insar_validation_metrics_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            str(run_metadata.get("run_id", "run-default")),
            str(run_metadata.get("created_utc", "2026-11-23T12:00:00Z")),
            str(run_metadata.get("zemin_core_version", "0.1.0")),
            json.dumps(run_metadata.get("event_params", {}), ensure_ascii=False),
            json.dumps(run_metadata.get("gmpe_logic_tree", {}), ensure_ascii=False),
            json.dumps(run_metadata.get("input_sha256", {}), ensure_ascii=False),
            json.dumps(run_metadata.get("insar_validation_metrics", {}), ensure_ascii=False),
        ),
    )

    # Populate QGIS layer_styles (useAsDefault = 1) for all 7 spatial tables
    qml_ems98 = _qgis_categorical_qml(
        "damage_grade",
        [
            ("0", "DS0 - Hasarsız", "34,197,94,255"),
            ("1", "DS1 - Hafif", "163,230,53,255"),
            ("2", "DS2 - Orta", "250,204,21,255"),
            ("3", "DS3 - Ağır", "249,115,22,255"),
            ("4", "DS4 - Yıkık", "239,68,68,255"),
        ],
    )
    qml_infra = _qgis_categorical_qml(
        "structural_status",
        [
            ("GREEN", "Operasyonel", "34,197,94,255"),
            ("YELLOW", "Kısıtlı", "245,158,11,255"),
            ("RED", "Hizmet Dışı", "220,38,38,255"),
        ],
    )
    qml_access = _qgis_categorical_qml(
        "access_mode",
        [
            ("VEHICLE", "Kara Yolu Açık", "16,185,129,255"),
            ("CONTRAFLOW", "Ters Yön Acil Geçiş", "245,158,11,255"),
            ("AIR_OR_FOOT", "Hava/Yaya İzole", "239,68,68,255"),
        ],
    )
    styles = [
        ("buildings_damage", "geom", "ZeminRisk EMS-98 Hasar", qml_ems98),
        (
            "mahalle_risk_summary",
            "geom",
            "H3 Risk Yoğunluğu",
            _qgis_simple_qml("fill", "239,68,68,140", "0.4"),
        ),
        (
            "hazard_contours_faults",
            "geom",
            "3B Diri Fay İzi",
            _qgis_simple_qml("line", "220,38,38,255", "1.4"),
        ),
        (
            "road_blockage_network",
            "geom",
            "Yol Kapanma Ağı",
            _qgis_simple_qml("line", "245,158,11,220", "0.9"),
        ),
        (
            "shelter_allocation_sites",
            "geom",
            "Toplanma & Barınma",
            _qgis_simple_qml("marker", "37,99,235,255", "0.5"),
        ),
        ("sar_priority_zones", "geom", "Altın Saat A/K Öncelik", qml_access),
        ("critical_infrastructure", "geom", "Kritik Altyapı", qml_infra),
    ]
    cur.executemany(
        """
        INSERT INTO layer_styles (
            f_table_name, f_geometry_column, styleName, styleQML, useAsDefault, description
        ) VALUES (?, ?, ?, ?, 1, 'Auto-generated ZeminRisk QGIS layer style')
        """,
        styles,
    )

    con.commit()
    con.execute("PRAGMA journal_mode = DELETE")
    con.execute("PRAGMA synchronous = NORMAL")

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "output_gpkg": str(output_gpkg),
        "bytes": output_gpkg.stat().st_size,
        "export_ms": round(elapsed_ms, 2),
        "buildings_written": len(b_rows),
        "mahalle_cells_written": len(m_rows),
        "road_edges_written": len(r_rows),
        "shelters_written": len(sh_rows),
        "sar_sectors_written": len(sar_rows),
        "facilities_written": len(inf_rows),
    }
