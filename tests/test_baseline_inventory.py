"""Verification tests for Faz 0 full-city open-data inventory in ``data/prod/``."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq
import pytest

PROD_DIR = Path(__file__).resolve().parents[1] / "data" / "prod"

EXPECTED_BUILDING_COLUMNS = [
    "building_id",
    "gers_id",
    "mahalle_id",
    "h3_res8",
    "h3_res9",
    "centroid_lon",
    "centroid_lat",
    "footprint_area_m2",
    "floors",
    "height",
    "year_built",
    "typology",
    "legacy_typology",
    "has_soft_story",
    "elevation_m",
    "vs30_ms",
    "soil_class",
    "imputed_attrs_mask",
    "geometry",
]

MAX_PARQUET_BYTES = 350 * 1024 * 1024


def test_prod_manifest_and_license_firewall() -> None:
    manifest_path = PROD_DIR / "manifest.json"
    if not manifest_path.exists():
        pytest.skip("Production manifest absent in clean checkout")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    firewall = manifest["license_firewall"]
    assert firewall["core_code_license"] == "Apache-2.0"
    assert firewall["cc_by_nc_4_0_present"] is False
    assert firewall["google_open_buildings_turkey"] is False

    assert manifest["regions"]["antakya"]["buildings"] >= 100_000
    assert manifest["regions"]["istanbul"]["buildings"] >= 1_200_000


@pytest.mark.parametrize(
    ("region", "min_buildings", "bbox"),
    [
        ("antakya", 100_000, (36.02, 36.06, 36.36, 36.38)),
        ("istanbul", 1_200_000, (27.95, 40.76, 29.95, 41.58)),
    ],
)
def test_region_buildings_parquet_contract(
    region: str, min_buildings: int, bbox: tuple[float, float, float, float]
) -> None:
    bldg_path = PROD_DIR / f"{region}_buildings.parquet"
    if not bldg_path.exists():
        pytest.skip(f"Production dataset {bldg_path.name} absent in clean checkout")
    size_bytes = bldg_path.stat().st_size
    assert size_bytes < MAX_PARQUET_BYTES, f"{bldg_path.name} exceeds 350 MB: {size_bytes}"

    pf = pq.ParquetFile(bldg_path)
    meta = pf.metadata
    assert meta.num_rows >= min_buildings

    col_names = [pf.schema_arrow.field(i).name for i in range(len(pf.schema_arrow))]
    assert col_names == EXPECTED_BUILDING_COLUMNS

    # Read sample coordinates & heights cleanly using column pruning across row groups
    first_rg = pf.read_row_group(
        0, columns=["centroid_lon", "centroid_lat", "height", "vs30_ms", "typology"]
    )
    lons = first_rg["centroid_lon"].to_pylist()
    lats = first_rg["centroid_lat"].to_pylist()
    heights = first_rg["height"].to_pylist()
    vs30s = first_rg["vs30_ms"].to_pylist()

    min_lon, min_lat, max_lon, max_lat = bbox
    # Boundary-intersecting Overture polygons may have centroids up to ~1 km outside clip bbox
    margin = 0.01
    assert all((min_lon - margin) <= x <= (max_lon + margin) for x in lons)
    assert all((min_lat - margin) <= y <= (max_lat + margin) for y in lats)
    assert all(h > 0.0 for h in heights)
    assert all(100.0 <= v <= 1500.0 for v in vs30s)

    # Check total missing height ratio across all row-group statistics
    height_idx = col_names.index("height")
    null_heights = sum(
        meta.row_group(r).column(height_idx).statistics.null_count
        for r in range(meta.num_row_groups)
    )
    assert null_heights / meta.num_rows < 0.05


@pytest.mark.parametrize("region", ["antakya", "istanbul"])
def test_region_supporting_layers_present(region: str) -> None:
    if not (PROD_DIR / f"{region}_buildings.parquet").exists():
        pytest.skip(f"Production assets for {region} absent in clean checkout")
    for suffix in (
        "road_nodes.parquet",
        "road_edges.parquet",
        "facilities.parquet",
        "dem_30m.tif",
        "vs30_30m.tif",
    ):
        path = PROD_DIR / f"{region}_{suffix}"
        assert path.exists(), f"Missing {path}"
        assert path.stat().st_size > 10_000

    assert pq.ParquetFile(PROD_DIR / f"{region}_road_nodes.parquet").metadata.num_rows > 10_000
    assert pq.ParquetFile(PROD_DIR / f"{region}_road_edges.parquet").metadata.num_rows > 10_000
    assert pq.ParquetFile(PROD_DIR / f"{region}_facilities.parquet").metadata.num_rows >= 500


def test_antakya_2023_validation_ground_truth() -> None:
    val_path = PROD_DIR / "antakya_2023_validation.parquet"
    if not val_path.exists():
        pytest.skip("Antakya 2023 validation parquet absent in clean checkout")
    assert val_path.exists()
    table = pq.read_table(val_path)
    assert table.num_rows >= 20_000
    levels = set(table["damage_grade_gt"].to_pylist())
    assert levels == {0, 2, 3, 4}
    collapsed = sum(bool(x) for x in table["is_collapsed"].to_pylist())
    assert collapsed >= 4000
