"""Offline Mapbox Terrarium RGB-PNG 30m DEM Tile Server.

Reads local Copernicus GLO-30 DEM GeoTIFFs (`data/prod/{region}_dem_30m.tif`) and
reprojects on demand into `256x256` Web Mercator Terrarium RGB PNG tiles using stdlib
`struct` + `zlib` (zero Pillow dependency).
"""

from __future__ import annotations

import math
import struct
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
import numpy.typing as npt
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject

from zemin.ops_pipeline import PROD_DATA_DIR
from zemin.tile_service import _normalize_region

_WEB_MERCATOR_HALF_WORLD = 20037508.342789244


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_rgb_png(rgb: npt.NDArray[np.uint8]) -> bytes:
    """Encode an `(H, W, 3)` uint8 RGB array into a valid PNG byte stream."""
    height, width, channels = rgb.shape
    if channels != 3:
        raise ValueError(f"Expected 3 RGB channels, got {channels}")

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = bytearray()
    for r in range(height):
        raw_rows.append(0)  # Filter type 0 (None)
        raw_rows.extend(rgb[r].tobytes())
    compressed = zlib.compress(bytes(raw_rows), level=1)

    return b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            _png_chunk(b"IHDR", ihdr),
            _png_chunk(b"IDAT", compressed),
            _png_chunk(b"IEND", b""),
        ]
    )


def _tile_bounds_3857(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    n = float(1 << z)
    world_span = 2.0 * _WEB_MERCATOR_HALF_WORLD
    minx = -_WEB_MERCATOR_HALF_WORLD + (float(x) / n) * world_span
    maxx = -_WEB_MERCATOR_HALF_WORLD + (float(x + 1) / n) * world_span
    maxy = _WEB_MERCATOR_HALF_WORLD - (float(y) / n) * world_span
    miny = _WEB_MERCATOR_HALF_WORLD - (float(y + 1) / n) * world_span
    return minx, miny, maxx, maxy


def _encode_terrarium_rgb(elev_m: npt.NDArray[np.float32]) -> npt.NDArray[np.uint8]:
    """Encode elevation meters into Mapbox Terrarium RGB channels `(R*256 + G + B/256) - 32768`."""
    finite_elev = np.where(np.isfinite(elev_m), elev_m.astype(np.float64), 0.0)
    shifted = np.clip(finite_elev + 32768.0, 0.0, 65535.996)
    r = np.floor(shifted / 256.0).astype(np.uint8)
    g = np.floor(shifted % 256.0).astype(np.uint8)
    b = np.floor((shifted - np.floor(shifted)) * 256.0).astype(np.uint8)
    return np.stack([r, g, b], axis=-1)


@lru_cache(maxsize=256)
def render_dem_terrarium_tile(
    region: str,
    z: int,
    x: int,
    y: int,
    prod_dir: str | None = None,
) -> bytes:
    """Render a `256x256` Mapbox Terrarium RGB PNG tile from `{region}_dem_30m.tif`."""
    reg = _normalize_region(region)
    if z < 0 or z > 16:
        raise ValueError(f"Zoom level {z} out of supported DEM range [0, 16]")
    max_coord = (1 << z) - 1
    if x < 0 or x > max_coord or y < 0 or y > max_coord:
        raise ValueError(f"Tile coordinates ({z}/{x}/{y}) out of range [0, {max_coord}]")

    base = Path(prod_dir) if prod_dir is not None else PROD_DATA_DIR
    dem_path = base / f"{reg}_dem_30m.tif"
    if not dem_path.exists():
        raise FileNotFoundError(f"Local 30m DEM GeoTIFF not found: {dem_path}")

    minx, miny, maxx, maxy = _tile_bounds_3857(z, x, y)
    dst_transform = from_bounds(minx, miny, maxx, maxy, 256, 256)
    dst = np.full((256, 256), math.nan, dtype=np.float32)

    with rasterio.open(dem_path) as src:
        reproject(
            source=rasterio.band(src, 1),
            destination=dst,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            resampling=Resampling.bilinear,
            dst_nodata=math.nan,
        )

    rgb = _encode_terrarium_rgb(dst)
    return _encode_rgb_png(rgb)
