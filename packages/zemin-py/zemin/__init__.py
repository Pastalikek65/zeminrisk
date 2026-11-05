"""ZeminRisk: High-performance seismic risk, ShakeMap generation, and GeoAI disaster analytics."""

from zemin.parquet import (
    geoparquet_to_geojson,
    inspect_geoparquet_metadata,
    read_geoparquet,
    write_geoparquet,
)

__version__ = "0.1.0"
__all__ = [
    "write_geoparquet",
    "read_geoparquet",
    "geoparquet_to_geojson",
    "inspect_geoparquet_metadata",
]
