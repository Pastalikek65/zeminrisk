"""Cloud-Native GeoParquet Lakehouse Module for ZeminRisk.

Provides high-performance conversion, reading, and metadata inspection for
vector geospatial datasets (ShakeMaps, Building Fragility, Liquefaction, and Road Networks)
following the OGC GeoParquet 1.0+ specification.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import pyarrow.parquet as pq


def to_geodataframe(data: gpd.GeoDataFrame | dict[str, Any] | str | Path) -> gpd.GeoDataFrame:
    """Normalize input (GeoDataFrame, GeoJSON dict, or GeoJSON filepath) into a GeoDataFrame."""
    if isinstance(data, gpd.GeoDataFrame):
        gdf = data
    elif isinstance(data, (str, Path)):
        p = Path(data)
        if not p.exists():
            raise FileNotFoundError(f"Input spatial file not found: {p}")
        if p.suffix.lower() == ".parquet":
            gdf = gpd.read_parquet(p)
        else:
            with open(p, encoding="utf-8") as f:
                content = json.load(f)
            gdf = gpd.GeoDataFrame.from_features(content.get("features", []))
    elif isinstance(data, dict):
        gdf = gpd.GeoDataFrame.from_features(data.get("features", []))
    else:
        raise TypeError(f"Unsupported data type for GeoDataFrame conversion: {type(data)}")

    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    return gdf


def write_geoparquet(
    data: gpd.GeoDataFrame | dict[str, Any] | str | Path,
    output_path: str | Path,
    compression: str = "snappy",
) -> Path:
    """Export geospatial dataset to cloud-native GeoParquet format.

    Args:
        data: GeoDataFrame, GeoJSON FeatureCollection dict, or file path.
        output_path: Target path for the .parquet file.
        compression: Parquet compression codec (default: 'snappy', e.g. 'zstd', 'gzip').

    Returns:
        Path to the saved GeoParquet file.
    """
    gdf = to_geodataframe(data)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    gdf.to_parquet(out, compression=compression, index=False)
    return out


def read_geoparquet(input_path: str | Path) -> gpd.GeoDataFrame:
    """Read a cloud-native GeoParquet file into a GeoPandas GeoDataFrame.

    Args:
        input_path: Path to the .parquet file.

    Returns:
        GeoDataFrame with active geometry and CRS.
    """
    p = Path(input_path)
    if not p.exists():
        raise FileNotFoundError(f"GeoParquet file not found: {p}")

    gdf = gpd.read_parquet(p)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    return gdf


def geoparquet_to_geojson(
    input_path: str | Path,
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Convert a GeoParquet file to a GeoJSON FeatureCollection dict and optional file."""
    gdf = read_geoparquet(input_path)
    geojson_str = gdf.to_json()
    geojson_data: dict[str, Any] = json.loads(geojson_str)

    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(geojson_data, f, indent=2)

    return geojson_data


def inspect_geoparquet_metadata(input_path: str | Path) -> dict[str, Any]:
    """Inspect low-level schema and OGC GeoParquet metadata without loading the full table."""
    p = Path(input_path)
    if not p.exists():
        raise FileNotFoundError(f"GeoParquet file not found: {p}")

    parquet_file = pq.ParquetFile(p)
    schema = parquet_file.schema_arrow
    raw_metadata = schema.metadata or {}

    geo_meta: dict[str, Any] = {}
    if b"geo" in raw_metadata:
        geo_meta = json.loads(raw_metadata[b"geo"].decode("utf-8"))

    return {
        "file_name": p.name,
        "file_size_bytes": p.stat().st_size,
        "num_rows": parquet_file.metadata.num_rows,
        "num_columns": parquet_file.metadata.num_columns,
        "column_names": schema.names,
        "geo_metadata": geo_meta,
    }
