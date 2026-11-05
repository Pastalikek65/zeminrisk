"""Command-line interface for ZeminRisk."""

from __future__ import annotations

import argparse
import asyncio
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
    serve_parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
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
        res = asyncio.run(simulate_shakemap(req))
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


if __name__ == "__main__":
    main()
