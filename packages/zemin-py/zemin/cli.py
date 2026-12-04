"""Command-line interface for ZeminRisk."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import uvicorn

from zemin.api import EarthquakeEventRequest, simulate_shakemap


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="zemin",
        description="ZeminRisk CLI: Seismic Hazard, ShakeMap & Disaster Analytics",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # serve command
    serve_parser = subparsers.add_parser("serve", help="Start the OGC API / FastAPI server")
    serve_parser.add_argument("--host", default="0.0.0.0", help="Host address (default: 0.0.0.0)")
    serve_parser.add_argument("--port", type=int, default=8001, help="Port (default: 8001)")
    serve_parser.add_argument("--reload", action="store_true", help="Enable hot reload")

    # simulate command
    sim_parser = subparsers.add_parser(
        "simulate", help="Simulate a ShakeMap for an earthquake event"
    )
    sim_parser.add_argument("--mag", type=float, required=True, help="Moment magnitude (Mw)")
    sim_parser.add_argument("--lat", type=float, required=True, help="Epicenter latitude")
    sim_parser.add_argument("--lon", type=float, required=True, help="Epicenter longitude")
    sim_parser.add_argument(
        "--depth", type=float, default=10.0, help="Focal depth in km (default: 10.0)"
    )
    sim_parser.add_argument(
        "--mechanism",
        choices=["strike-slip", "normal", "reverse"],
        default="strike-slip",
        help="Fault mechanism",
    )
    sim_parser.add_argument(
        "--resolution", type=int, default=60, help="Grid size NxN (default: 60)"
    )
    sim_parser.add_argument("--output", type=str, help="Output path for GeoJSON result")

    # assess command
    assess_parser = subparsers.add_parser(
        "assess", help="Assess building stock damage and fatalities"
    )
    assess_parser.add_argument("--pga", type=float, default=0.65, help="PGA in g (default: 0.65)")
    assess_parser.add_argument(
        "--count", type=int, default=50, help="Number of sample buildings (default: 50)"
    )
    assess_parser.add_argument("--output", type=str, help="Output GeoJSON path")

    # insar command
    insar_parser = subparsers.add_parser("insar", help="Simulate InSAR Damage Proxy Map (DPM)")
    insar_parser.add_argument("--mag", type=float, default=7.8, help="Magnitude")
    insar_parser.add_argument("--cog", type=str, help="Export result as GeoTIFF / COG")

    # parquet command
    parquet_parser = subparsers.add_parser(
        "parquet", help="Convert spatial datasets between GeoJSON and Cloud-Native GeoParquet"
    )
    parquet_parser.add_argument(
        "--input", "-i", required=True, type=str, help="Input GeoJSON or GeoParquet file path"
    )
    parquet_parser.add_argument(
        "--output", "-o", required=True, type=str, help="Output file path (.parquet or .geojson)"
    )
    parquet_parser.add_argument(
        "--compression",
        choices=["snappy", "zstd", "gzip"],
        default="snappy",
        help="Parquet compression codec (default: snappy)",
    )

    # parquet-info command
    info_parser = subparsers.add_parser(
        "parquet-info", help="Inspect metadata and schema of a GeoParquet file"
    )
    info_parser.add_argument("--input", "-i", required=True, type=str, help="GeoParquet file path")

    # liquefaction command
    liq_parser = subparsers.add_parser(
        "liquefaction", help="Simulate soil liquefaction potential index (LPI)"
    )
    liq_parser.add_argument(
        "--pga", type=float, default=0.65, help="Surface PGA in g (default: 0.65)"
    )
    liq_parser.add_argument(
        "--mag", type=float, default=7.8, help="Earthquake magnitude Mw (default: 7.8)"
    )
    liq_parser.add_argument("--grid-size", type=int, default=15, help="Grid size NxN (default: 15)")
    liq_parser.add_argument("--output", type=str, help="Output GeoJSON or Parquet path")

    # ingest-real-data command
    ingest_parser = subparsers.add_parser(
        "ingest-real-data",
        help="Download & build real DEM, Sentinel-1A, AFAD/USGS, GEM Faults & OSM datasets",
    )
    ingest_parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help="Optional override directory for real datasets (default: data/real)",
    )

    # ingest command (full-city Overture GeoParquet + Copernicus ETL -> data/prod)
    city_parser = subparsers.add_parser(
        "ingest",
        help=(
            "Ingest full-city Overture Maps buildings, roads, facilities & DEM/Vs30 into data/prod"
        ),
    )
    city_parser.add_argument(
        "--region",
        required=True,
        help="Region preset ('antakya', 'istanbul') or custom district/province slug",
    )
    city_parser.add_argument(
        "--bbox",
        type=str,
        default=None,
        help="Optional custom bbox 'min_lon,min_lat,max_lon,max_lat'",
    )
    city_parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help="Optional output directory (default: data/prod)",
    )
    city_parser.add_argument(
        "--release",
        type=str,
        default="2026-10-21.0",
        help="Overture Maps STAC release tag (or 'latest')",
    )

    # validate-insar command (2023 Antakya spatial-block CV calibration & benchmark)
    val_parser = subparsers.add_parser(
        "validate-insar",
        help="Run Sentinel-1 DPM + Rust fragility spatial CV validation on 2023 Antakya data",
    )
    val_parser.add_argument(
        "--event",
        type=str,
        default="pazarcik_2023",
        help="Validation event identifier (default: pazarcik_2023)",
    )
    val_parser.add_argument(
        "--min-auc",
        type=float,
        default=0.0,
        help="Minimum ROC-AUC gate required for exit code 0",
    )
    val_parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Optional path to save full JSON validation metrics",
    )

    # run-ops command (Modül A -> E -> B -> C & D)
    ops_parser = subparsers.add_parser(
        "run-ops",
        help="Run interconnected disaster operations pipeline (Modül A->E->B->C&D)",
    )
    ops_parser.add_argument("--region", required=True, help="Region slug (antakya/istanbul)")
    ops_parser.add_argument("--mag", type=float, default=7.5, help="Magnitude Mw (default: 7.5)")
    ops_parser.add_argument(
        "--occupancy",
        choices=["NIGHT", "DAY", "COMMUTE"],
        default="NIGHT",
        help="Time-of-day occupancy scenario",
    )
    ops_parser.add_argument("--mc-runs", type=int, default=20, help="Monte Carlo road iterations")
    ops_parser.add_argument("--output-dir", required=True, help="Directory for output artifacts")

    # export-gpkg command
    gpkg_parser = subparsers.add_parser(
        "export-gpkg",
        help="Export 7-layer OGC GeoPackage (.gpkg) with R*Tree & QGIS QML styles",
    )
    gpkg_parser.add_argument("--region", required=True, help="Region slug (antakya/istanbul)")
    gpkg_parser.add_argument("--mag", type=float, default=7.5, help="Magnitude Mw (default: 7.5)")
    gpkg_parser.add_argument("--output", required=True, help="Destination .gpkg file path")
    gpkg_parser.add_argument(
        "--max-buildings", type=int, default=None, help="Optional building export limit"
    )

    # export-sitrep command
    sitrep_parser = subparsers.add_parser(
        "export-sitrep",
        help="Compile deterministic AFAD TAMP Typst SitRep PDF + JSON/HTML bundle",
    )
    sitrep_parser.add_argument("--region", required=True, help="Region slug")
    sitrep_parser.add_argument("--mag", type=float, default=7.5, help="Magnitude Mw (default: 7.5)")
    sitrep_parser.add_argument("--output-dir", required=True, help="Output bundle directory")

    # export-pmtiles command
    pm_parser = subparsers.add_parser(
        "export-pmtiles",
        help="Build offline PMTiles v3 MVT vector tile archive from GeoParquet",
    )
    pm_parser.add_argument("--region", required=True, help="Region slug")
    pm_parser.add_argument("--mag", type=float, default=7.5, help="Magnitude Mw (default: 7.5)")
    pm_parser.add_argument("--output", required=True, help="Destination .pmtiles file path")
    pm_parser.add_argument("--min-zoom", type=int, default=12, help="Minimum zoom (default: 12)")
    pm_parser.add_argument("--max-zoom", type=int, default=14, help="Maximum zoom (default: 14)")

    args = parser.parse_args()

    if args.command == "serve":
        print(f"Starting ZeminRisk API on http://{args.host}:{args.port}")
        uvicorn.run("zemin.api:app", host=args.host, port=args.port, reload=args.reload)

    elif args.command == "simulate":
        req = EarthquakeEventRequest(
            magnitude=args.mag,
            depth_km=args.depth,
            epicenter_lat=args.lat,
            epicenter_lon=args.lon,
            fault_mechanism=args.mechanism,
            grid_resolution=args.resolution,
        )
        res = simulate_shakemap(req)
        meta = res.metadata
        print("Simulation complete:")
        print(f"   Max PGA: {meta['max_pga_g']} g")
        print(f"   Max MMI: {meta['max_mmi']}")
        print(f"   Points evaluated: {meta['total_points_evaluated']}")
        print(f"   Damaging points (MMI >= 5): {meta['points_exported']}")

        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(res.geojson, f, indent=2)
            print(f"Saved GeoJSON to {args.output}")
        else:
            print(f"GeoJSON Preview: {len(res.geojson['features'])} features generated.")

    elif args.command == "assess":
        from zemin.damage import assess_building_stock_damage, generate_sample_antakya_buildings

        blds = generate_sample_antakya_buildings(count=args.count)
        res = assess_building_stock_damage(blds, pga_g=args.pga)
        collapsed = (res["damage_grade"] == "D4_Collapse").sum()
        fatalities = res["estimated_fatalities"].sum()
        print("Building Damage Assessment Complete:")
        print(f"   Evaluated: {len(res)} buildings")
        print(f"   Collapsed (D4): {collapsed} ({collapsed / len(res) * 100:.1f}%)")
        print(f"   Estimated Fatalities: {fatalities:.1f}")

        if args.output:
            res.to_file(args.output, driver="GeoJSON")
            print(f"Saved assessed footprints to {args.output}")

    elif args.command == "insar":
        from zemin.insar import simulate_insar_damage_proxy, write_cog

        bounds = (35.9, 35.9, 36.4, 36.4)
        epicenter = (36.160, 36.202)
        dpm_res = simulate_insar_damage_proxy(bounds, epicenter, magnitude=args.mag)
        print("InSAR Damage Proxy Map (DPM) Generated:")
        print(f"   Severe Damage Ratio: {dpm_res.severe_damage_ratio * 100:.2f}%")
        print(f"   Mean Coherence Loss: {float(dpm_res.dpm.mean()):.3f}")

        if args.cog:
            write_cog(args.cog, dpm_res.dpm, dpm_res.bounds)
            print(f"Exported Cloud-Optimized GeoTIFF to {args.cog}")

    elif args.command == "parquet":
        from zemin.parquet import geoparquet_to_geojson, write_geoparquet

        in_p = Path(args.input)
        out_p = Path(args.output)
        if out_p.suffix.lower() == ".parquet":
            write_geoparquet(in_p, out_p, compression=args.compression)
            print(f"Converted {in_p.name} -> GeoParquet: {out_p} ({out_p.stat().st_size} bytes)")
        elif out_p.suffix.lower() in [".geojson", ".json"]:
            geoparquet_to_geojson(in_p, out_p)
            print(f"Converted {in_p.name} -> GeoJSON: {out_p}")
        else:
            print("Error: output file extension must be .parquet or .geojson")

    elif args.command == "parquet-info":
        from zemin.parquet import inspect_geoparquet_metadata

        meta = inspect_geoparquet_metadata(args.input)
        print("GeoParquet Metadata:")
        print(f"   File: {meta['file_name']} ({meta['file_size_bytes']} bytes)")
        print(f"   Rows: {meta['num_rows']}, Columns: {meta['num_columns']}")
        print(f"   Columns: {', '.join(meta['column_names'])}")
        if meta.get("geo_metadata"):
            print(f"   OGC Geo Version: {meta['geo_metadata'].get('version', '1.0.0')}")
            print(f"   Primary Geometry: {meta['geo_metadata'].get('primary_column', 'geometry')}")

    elif args.command == "liquefaction":
        from zemin.liquefaction import generate_asi_basin_liquefaction_geojson
        from zemin.parquet import write_geoparquet

        grid_geojson = generate_asi_basin_liquefaction_geojson(pga_g=args.pga, magnitude=args.mag)
        print("Soil Liquefaction (LPI) Simulation Complete:")
        print(f"   Features generated: {len(grid_geojson['features'])}")

        if args.output:
            out_p = Path(args.output)
            if out_p.suffix.lower() == ".parquet":
                write_geoparquet(grid_geojson, out_p)
                print(f"Saved Liquefaction GeoParquet to {out_p}")
            else:
                with open(out_p, "w", encoding="utf-8") as f:
                    json.dump(grid_geojson, f, indent=2)
                print(f"Saved Liquefaction GeoJSON to {out_p}")

    elif args.command == "ingest-real-data":
        from zemin.real_data import run_all_ingestions

        target_dir = Path(args.output_dir) if args.output_dir else None
        manifest = run_all_ingestions(target_dir)
        print("Real-Data Ingestion Complete:")
        print(json.dumps(manifest, indent=2, ensure_ascii=False))

    elif args.command == "ingest":
        from dataclasses import asdict

        from zemin.overture_etl import ingest_region

        parsed_bbox: tuple[float, float, float, float] | None = None
        if args.bbox:
            parts = [float(x.strip()) for x in args.bbox.split(",")]
            if len(parts) != 4:
                raise SystemExit("--bbox must be min_lon,min_lat,max_lon,max_lat")
            parsed_bbox = (parts[0], parts[1], parts[2], parts[3])
        target_dir = Path(args.output_dir) if args.output_dir else None
        stats = ingest_region(
            region=args.region,
            bbox=parsed_bbox,
            out_dir=target_dir,
            release=args.release,
        )
        print(json.dumps(asdict(stats), indent=2, ensure_ascii=False))

    elif args.command == "validate-insar":
        from zemin.insar import calibrate_and_validate_insar_2023

        report = calibrate_and_validate_insar_2023(min_auc=args.min_auc)
        payload = json.dumps(report, indent=2, ensure_ascii=False)
        if args.output_json:
            Path(args.output_json).write_text(payload, encoding="utf-8")
        print(payload)
        if not report["auc_gate_passed"]:
            raise SystemExit(
                f"ROC-AUC {report['best_auc']:.4f} below --min-auc {args.min_auc:.4f}"
            )

    elif args.command == "run-ops":
        from zemin.ops_pipeline import run_disaster_operations_pipeline
        from zemin.tile_service import default_fault_trace_for_scenario

        trace = default_fault_trace_for_scenario(args.region, magnitude=args.mag)
        ops_res = run_disaster_operations_pipeline(
            args.region,
            mag=args.mag,
            fault_trace=trace,
            run_dir=Path(args.output_dir),
            occupancy=args.occupancy,
            mc_runs=args.mc_runs,
        )
        print(json.dumps(ops_res, indent=2, ensure_ascii=False))

    elif args.command == "export-gpkg":
        import tempfile

        from zemin.gpkg_export import export_operations_geopackage
        from zemin.ops_pipeline import PROD_DATA_DIR, run_disaster_operations_pipeline
        from zemin.tile_service import default_fault_trace_for_scenario

        reg = args.region.strip().lower()
        trace = default_fault_trace_for_scenario(reg, magnitude=args.mag)
        out_p = Path(args.output)
        with tempfile.TemporaryDirectory(prefix="zemin_gpkg_") as tmpd:
            ops_res = run_disaster_operations_pipeline(
                reg, mag=args.mag, fault_trace=trace, run_dir=Path(tmpd)
            )
            gpkg_stats = export_operations_geopackage(
                ops_result=ops_res,
                buildings_parquet=PROD_DATA_DIR / f"{reg}_buildings.parquet",
                road_edges_parquet=PROD_DATA_DIR / f"{reg}_road_edges.parquet",
                output_gpkg=out_p,
                run_metadata={
                    "run_id": f"cli-{reg}-m{args.mag:.1f}",
                    "event_params": {"region": reg, "magnitude": args.mag},
                },
                fault_trace=trace,
                max_buildings=args.max_buildings,
            )
        print(json.dumps(gpkg_stats, indent=2, ensure_ascii=False))

    elif args.command == "export-sitrep":
        from zemin.ops_pipeline import run_disaster_operations_pipeline
        from zemin.tamp_sitrep import generate_tamp_sitrep_bundle
        from zemin.tile_service import default_fault_trace_for_scenario

        reg = args.region.strip().lower()
        trace = default_fault_trace_for_scenario(reg, magnitude=args.mag)
        out_dir = Path(args.output_dir)
        ops_res = run_disaster_operations_pipeline(
            reg, mag=args.mag, fault_trace=trace, run_dir=out_dir / "ops"
        )
        bundle = generate_tamp_sitrep_bundle(
            ops_res, out_dir, run_id=f"cli-{reg}-m{args.mag:.1f}"
        )
        print(json.dumps(bundle, indent=2, ensure_ascii=False))

    elif args.command == "export-pmtiles":
        from zemin.tile_service import assess_full_city, export_region_pmtiles

        assessed = assess_full_city(args.region, magnitude=args.mag, fast_mode=True)
        pm_stats = export_region_pmtiles(
            args.region,
            assessed["scenario_id"],
            Path(args.output),
            min_zoom=args.min_zoom,
            max_zoom=args.max_zoom,
        )
        print(json.dumps(pm_stats, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
