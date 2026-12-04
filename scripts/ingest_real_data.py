"""One-shot CLI runner to populate `data/real/` with authoritative real datasets."""

from __future__ import annotations

import json
import time

from zemin.real_data import (
    ingest_afad_live_snapshot,
    ingest_copernicus_dem_and_vs30,
    ingest_gem_turkey_faults,
    ingest_osm_urban_twins,
    ingest_sentinel1_antakya_dpm,
    ingest_usgs_afad_2023_shakemaps,
)
from zemin.site_characterization import REAL_DATA_DIR


def main() -> None:
    REAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
    steps = [
        ("copernicus_dem_vs30", ingest_copernicus_dem_and_vs30),
        ("usgs_afad_2023_shakemaps", ingest_usgs_afad_2023_shakemaps),
        ("sentinel1_antakya_dpm", ingest_sentinel1_antakya_dpm),
        ("gem_turkey_active_faults", ingest_gem_turkey_faults),
        ("osm_urban_twins", ingest_osm_urban_twins),
        ("afad_live_snapshot", ingest_afad_live_snapshot),
    ]
    manifest = {
        "data_dir": str(REAL_DATA_DIR),
        "datasets": {},
    }
    for name, fn in steps:
        t0 = time.time()
        print(f"[INGEST] Starting {name}...", flush=True)
        res = fn(REAL_DATA_DIR)
        elapsed = round(time.time() - t0, 2)
        manifest["datasets"][name] = res
        print(f"[INGEST] Finished {name} in {elapsed}s -> {res}", flush=True)

    from datetime import UTC, datetime

    manifest["generated_at_utc"] = datetime.now(tz=UTC).isoformat()
    with open(REAL_DATA_DIR / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"[INGEST] Wrote manifest to {REAL_DATA_DIR / 'manifest.json'}", flush=True)


if __name__ == "__main__":
    main()
