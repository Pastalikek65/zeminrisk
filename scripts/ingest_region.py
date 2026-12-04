"""Standalone CLI runner for Cloud-Native Overture + Copernicus `data/prod/` ingestion."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from zemin.overture_etl import PRESET_REGIONS, ingest_region


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest full-city open geospatial layers")
    parser.add_argument(
        "--region",
        default="all",
        help="Target region preset ('antakya', 'istanbul', 'all') or custom district name",
    )
    parser.add_argument(
        "--bbox",
        type=str,
        default=None,
        help="Custom bounding box 'min_lon,min_lat,max_lon,max_lat'",
    )
    parser.add_argument("--out-dir", type=str, default=None, help="Output directory (data/prod)")
    parser.add_argument("--release", type=str, default="2026-10-21.0", help="Overture release tag")
    args = parser.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else None
    parsed_bbox: tuple[float, float, float, float] | None = None
    if args.bbox:
        parts = [float(x.strip()) for x in args.bbox.split(",")]
        if len(parts) != 4:
            raise ValueError("--bbox must have 4 comma-separated floats")
        parsed_bbox = (parts[0], parts[1], parts[2], parts[3])

    targets = (
        list(PRESET_REGIONS.keys())
        if args.region == "all" and not parsed_bbox
        else [args.region]
    )
    results = []
    for reg in targets:
        stats = ingest_region(reg, bbox=parsed_bbox, out_dir=out_dir, release=args.release)
        results.append(asdict(stats))

    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
