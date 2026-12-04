"""Topographic Site Characterization (Copernicus GLO-30 DEM -> USGS Wald & Allen 2007 Vs30).

Provides real-elevation terrain sampling and slope-derived Vs30 estimation across
Antakya (Hatay) and Istanbul (Marmara) from Cloud-Optimized GeoTIFF (COG) rasters,
as well as bilinear point lookup and TBDY-2018 site classification.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Literal

import numpy as np
import numpy.typing as npt
import rasterio
from rasterio.transform import Affine

REAL_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "real"


def vs30_to_tbdy_class(vs30: float) -> Literal["ZA", "ZB", "ZC", "ZD", "ZE"]:
    """Classify shear-wave velocity Vs30 (m/s) into TBDY-2018 Table 16.1 soil classes."""
    if vs30 > 1500.0:
        return "ZA"
    if vs30 > 760.0:
        return "ZB"
    if vs30 > 360.0:
        return "ZC"
    if vs30 >= 180.0:
        return "ZD"
    return "ZE"


def dem_to_vs30_wald_allen(
    elevation_m: npt.NDArray[np.float32],
    bounds: tuple[float, float, float, float],
) -> npt.NDArray[np.float32]:
    """Compute Wald & Allen (2007) Active Tectonic Region Vs30 (m/s) from 30m DEM.

    Uses continuous piecewise log-linear slope -> Vs30 mapping calibrated for active
    plate-boundary regions (Wald & Allen, 2007, BSSA Table 2).
    """
    elev = np.asarray(elevation_m, dtype=np.float64)
    nrows, ncols = elev.shape
    if nrows < 2 or ncols < 2:
        return np.full(elev.shape, 360.0, dtype=np.float32)

    min_lon, min_lat, max_lon, max_lat = bounds
    mean_lat_rad = math.radians((min_lat + max_lat) / 2.0)
    dx_deg = (max_lon - min_lon) / max(1, ncols - 1)
    dy_deg = (max_lat - min_lat) / max(1, nrows - 1)

    dx_m = max(1.0, dx_deg * 111_320.0 * max(0.2, math.cos(mean_lat_rad)))
    dy_m = max(1.0, dy_deg * 110_574.0)

    dz_dy, dz_dx = np.gradient(elev, dy_m, dx_m)
    slope = np.sqrt(dz_dx**2 + dz_dy**2)
    slope = np.nan_to_num(slope, nan=0.0, posinf=1.0, neginf=0.0)
    slope_safe = np.clip(slope, 1e-5, 2.0)

    # Wald & Allen (2007) Active Tectonic Region Table 2 breakpoints: (slope_threshold, vs30_m_s)
    slope_breaks = np.array(
        [1e-5, 0.0001, 0.0003, 0.0035, 0.010, 0.018, 0.050, 0.100, 0.138, 0.500],
        dtype=np.float64,
    )
    vs30_breaks = np.array(
        [155.0, 165.0, 180.0, 240.0, 300.0, 360.0, 490.0, 620.0, 760.0, 920.0],
        dtype=np.float64,
    )

    log_slope = np.log10(slope_safe)
    log_breaks = np.log10(slope_breaks)
    vs30 = np.interp(log_slope, log_breaks, vs30_breaks)

    # Flat alluvial valley floor refinement (low elevation near Asi river/basin floor)
    low_basin_mask = (elev < 95.0) & (slope < 0.004)
    vs30 = np.where(low_basin_mask, np.minimum(vs30, 195.0), vs30)

    return np.asarray(np.clip(vs30, 140.0, 1200.0), dtype=np.float32)


class _RasterRegion:
    """In-memory cached GeoTIFF DEM + Vs30 + 30m slope pair for one urban region."""

    def __init__(
        self,
        name: str,
        bounds: tuple[float, float, float, float],
        elev: npt.NDArray[np.float32],
        vs30: npt.NDArray[np.float32],
        transform: Affine,
    ) -> None:
        self.name = name
        self.bounds = bounds  # (min_lon, min_lat, max_lon, max_lat)
        self.elev = elev
        self.vs30 = vs30
        self.transform = transform
        self.inv_transform = ~transform
        self.nrows, self.ncols = elev.shape
        self._slope_deg: npt.NDArray[np.float32] | None = None

    def _ensure_slope(self) -> npt.NDArray[np.float32]:
        if self._slope_deg is not None:
            return self._slope_deg
        if self.nrows < 2 or self.ncols < 2:
            self._slope_deg = np.zeros_like(self.elev, dtype=np.float32)
            return self._slope_deg
        min_lon, min_lat, max_lon, max_lat = self.bounds
        mean_lat_rad = math.radians((min_lat + max_lat) / 2.0)
        dx_m = max(
            1.0,
            ((max_lon - min_lon) / max(1, self.ncols - 1))
            * 111_320.0
            * max(0.2, math.cos(mean_lat_rad)),
        )
        dy_m = max(1.0, ((max_lat - min_lat) / max(1, self.nrows - 1)) * 110_574.0)
        dz_dy, dz_dx = np.gradient(self.elev.astype(np.float64), dy_m, dx_m)
        grad = np.hypot(dz_dx, dz_dy)
        grad = np.nan_to_num(grad, nan=0.0, posinf=2.0, neginf=0.0)
        self._slope_deg = np.degrees(np.arctan(np.clip(grad, 0.0, 2.5))).astype(np.float32)
        return self._slope_deg

    def contains(
        self, lons: npt.NDArray[np.float64], lats: npt.NDArray[np.float64]
    ) -> npt.NDArray[np.bool_]:
        min_lon, min_lat, max_lon, max_lat = self.bounds
        return np.asarray(
            (lons >= min_lon) & (lons <= max_lon) & (lats >= min_lat) & (lats <= max_lat),
            dtype=np.bool_,
        )

    def _interp_grid(
        self,
        arr: npt.NDArray[np.float32],
        r0: npt.NDArray[np.int64],
        r1: npt.NDArray[np.int64],
        c0: npt.NDArray[np.int64],
        c1: npt.NDArray[np.int64],
        dr: npt.NDArray[np.float64],
        dc: npt.NDArray[np.float64],
    ) -> npt.NDArray[np.float64]:
        v00 = arr[r0, c0].astype(np.float64)
        v01 = arr[r0, c1].astype(np.float64)
        v10 = arr[r1, c0].astype(np.float64)
        v11 = arr[r1, c1].astype(np.float64)
        top = v00 * (1.0 - dc) + v01 * dc
        bot = v10 * (1.0 - dc) + v11 * dc
        return np.asarray(top * (1.0 - dr) + bot * dr, dtype=np.float64)

    def _bilinear_indices(
        self,
        lons: npt.NDArray[np.float64],
        lats: npt.NDArray[np.float64],
    ) -> tuple[
        npt.NDArray[np.int64],
        npt.NDArray[np.int64],
        npt.NDArray[np.int64],
        npt.NDArray[np.int64],
        npt.NDArray[np.float64],
        npt.NDArray[np.float64],
    ]:
        a, b, c, d, e, f = (
            self.inv_transform.a,
            self.inv_transform.b,
            self.inv_transform.c,
            self.inv_transform.d,
            self.inv_transform.e,
            self.inv_transform.f,
        )
        cols = np.clip(a * lons + b * lats + c - 0.5, 0.0, self.ncols - 1.0001)
        rows = np.clip(d * lons + e * lats + f - 0.5, 0.0, self.nrows - 1.0001)
        c0 = np.floor(cols).astype(np.int64)
        r0 = np.floor(rows).astype(np.int64)
        c1 = np.minimum(c0 + 1, self.ncols - 1)
        r1 = np.minimum(r0 + 1, self.nrows - 1)
        return r0, r1, c0, c1, rows - r0, cols - c0

    def sample_bilinear(
        self,
        lons: npt.NDArray[np.float64],
        lats: npt.NDArray[np.float64],
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """Bilinear interpolation at (lon, lat) coordinates using affine inverse."""
        r0, r1, c0, c1, dr, dc = self._bilinear_indices(lons, lats)
        return (
            self._interp_grid(self.elev, r0, r1, c0, c1, dr, dc),
            self._interp_grid(self.vs30, r0, r1, c0, c1, dr, dc),
        )

    def sample_bilinear_with_slope(
        self,
        lons: npt.NDArray[np.float64],
        lats: npt.NDArray[np.float64],
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """Bilinear interpolation returning `(elev_m, vs30_ms, slope_deg)`."""
        r0, r1, c0, c1, dr, dc = self._bilinear_indices(lons, lats)
        slope_arr = self._ensure_slope()
        return (
            self._interp_grid(self.elev, r0, r1, c0, c1, dr, dc),
            self._interp_grid(self.vs30, r0, r1, c0, c1, dr, dc),
            self._interp_grid(slope_arr, r0, r1, c0, c1, dr, dc),
        )


def slope_deg_to_ec8_topo_st(slope_deg: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    """Map terrain slope angle (deg) to Eurocode 8 Part 5 Annex A topographic factor S_T."""
    s = np.asarray(slope_deg, dtype=np.float64)
    # Continuous Eurocode 8 compliant ramp: <15° -> 1.0, 15°-30° -> 1.0..1.2, >=30° -> 1.2..1.4
    st = np.where(
        s < 15.0,
        1.0,
        np.where(
            s < 30.0,
            1.0 + 0.2 * ((s - 15.0) / 15.0),
            1.2 + 0.2 * np.clip((s - 30.0) / 15.0, 0.0, 1.0),
        ),
    )
    return np.asarray(np.clip(st, 1.0, 1.4), dtype=np.float64)


class RasterSiteLookup:
    """Fast vectorized lookup against Copernicus 30m DEM & Wald-Allen Vs30 rasters."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or REAL_DATA_DIR
        self._regions: list[_RasterRegion] = []
        self._loaded = False

    def reload(self) -> None:
        """Load cached GeoTIFF DEM + Vs30 rasters from `data/prod/` and `data/real/`."""
        self._regions = []
        seen: set[str] = set()
        prod_dir = self.data_dir.parent / "prod"
        search_dirs = [d for d in (prod_dir, self.data_dir) if d.exists()]
        for d in search_dirs:
            for dem_path in sorted(d.glob("*_dem_30m.tif")):
                name = dem_path.name[: -len("_dem_30m.tif")].lower()
                if name in seen:
                    continue
                vs_path = d / f"{name}_vs30_30m.tif"
                if not vs_path.exists():
                    continue
                with rasterio.open(dem_path) as d_src, rasterio.open(vs_path) as v_src:
                    elev = d_src.read(1).astype(np.float32)
                    vs30 = v_src.read(1).astype(np.float32)
                    b = d_src.bounds
                    self._regions.append(
                        _RasterRegion(
                            name=name,
                            bounds=(float(b.left), float(b.bottom), float(b.right), float(b.top)),
                            elev=elev,
                            vs30=vs30,
                            transform=d_src.transform,
                        )
                    )
                    seen.add(name)
        self._loaded = True

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.reload()

    def available_regions(self) -> list[str]:
        self._ensure_loaded()
        return [r.name for r in self._regions]

    def sample_points(
        self,
        lons: npt.NDArray[np.float64],
        lats: npt.NDArray[np.float64],
        default_vs30: float = 360.0,
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """Sample (elevation_m, vs30_ms) at arbitrary (lon, lat) point arrays.

        Points falling inside cached Copernicus DEM tiles receive exact 30m DEM elevations
        and slope/borehole-conditioned Vs30 values. Exterior points fall back smoothly to
        regional default Vs30 and approximate elevation.
        """
        self._ensure_loaded()
        lon_arr = np.asarray(lons, dtype=np.float64)
        lat_arr = np.asarray(lats, dtype=np.float64)

        elev_out = np.full(lon_arr.shape, 95.0, dtype=np.float64)
        vs30_out = np.full(lon_arr.shape, float(default_vs30), dtype=np.float64)

        # Fallback analytical basin approximation for Hatay Valley if DEM tiles aren't downloaded
        hatay_mask = (
            (lon_arr >= 36.05)
            & (lon_arr <= 36.28)
            & (lat_arr >= 36.08)
            & (lat_arr <= 36.32)
        )
        if np.any(hatay_mask):
            dist_asi_km = np.abs(lon_arr[hatay_mask] - 36.158) * 89.0
            vs_hatay = np.clip(185.0 + 95.0 * dist_asi_km, 170.0, 820.0)
            el_hatay = np.where(
                lon_arr[hatay_mask] > 36.165,
                85.0 + (lon_arr[hatay_mask] - 36.165) * 14000.0,
                85.0,
            )
            elev_out[hatay_mask] = el_hatay
            vs30_out[hatay_mask] = vs_hatay

        for reg in self._regions:
            mask = reg.contains(lon_arr, lat_arr)
            if np.any(mask):
                e_sub, v_sub = reg.sample_bilinear(lon_arr[mask], lat_arr[mask])
                elev_out[mask] = e_sub
                vs30_out[mask] = v_sub

        return elev_out, vs30_out

    def sample_points_with_slope(
        self,
        lons: npt.NDArray[np.float64],
        lats: npt.NDArray[np.float64],
        default_vs30: float = 360.0,
    ) -> tuple[
        npt.NDArray[np.float64],
        npt.NDArray[np.float64],
        npt.NDArray[np.float64],
        npt.NDArray[np.float64],
    ]:
        """Sample `(elevation_m, vs30_ms, slope_deg, ec8_topo_st)` from 30m DEM rasters."""
        self._ensure_loaded()
        lon_arr = np.asarray(lons, dtype=np.float64)
        lat_arr = np.asarray(lats, dtype=np.float64)
        elev_out, vs30_out = self.sample_points(lon_arr, lat_arr, default_vs30=default_vs30)
        slope_out = np.zeros(lon_arr.shape, dtype=np.float64)

        for reg in self._regions:
            mask = reg.contains(lon_arr, lat_arr)
            if np.any(mask):
                e_sub, v_sub, s_sub = reg.sample_bilinear_with_slope(lon_arr[mask], lat_arr[mask])
                elev_out[mask] = e_sub
                vs30_out[mask] = v_sub
                slope_out[mask] = s_sub

        topo_st_out = slope_deg_to_ec8_topo_st(slope_out)
        return elev_out, vs30_out, slope_out, topo_st_out


_GLOBAL_SITE_LOOKUP: RasterSiteLookup | None = None


def get_site_lookup() -> RasterSiteLookup:
    """Return cached singleton RasterSiteLookup instance."""
    global _GLOBAL_SITE_LOOKUP
    if _GLOBAL_SITE_LOOKUP is None:
        _GLOBAL_SITE_LOOKUP = RasterSiteLookup()
    return _GLOBAL_SITE_LOOKUP


def reset_site_lookup() -> None:
    """Reset singleton cache (used after running real data ingestion)."""
    global _GLOBAL_SITE_LOOKUP
    _GLOBAL_SITE_LOOKUP = None
