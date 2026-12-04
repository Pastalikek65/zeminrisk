"""OGC API Features (ISO 19168-1) Core Implementation.

Provides standard-compliant collections, conformance declarations,
and spatial filtering for Active Faults, Strong-Motion Stations, and Hazard Layers.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

REAL_DATA_DIR = Path(__file__).resolve().parents[3] / "data" / "real"

# Active Tectonic Faults of Turkey & Surrounding Region (MTA / AFAD reference)
MTA_ACTIVE_FAULTS: list[dict[str, Any]] = [
    {
        "id": "EAF_AMANOS",
        "name": "East Anatolian Fault - Amanos Segment",
        "mechanism": "strike-slip (left-lateral)",
        "slip_rate_mm_yr": 6.5,
        "last_rupture": "2023-02-06 (Mw 7.8 Pazarcık)",
        "length_km": 115.0,
        "coordinates": [
            [36.14, 36.18],
            [36.25, 36.32],
            [36.32, 36.42],
            [36.45, 36.65],
            [36.58, 36.85],
        ],
    },
    {
        "id": "EAF_PAZARCIK",
        "name": "East Anatolian Fault - Pazarcık / Narlı Segment",
        "mechanism": "strike-slip (left-lateral)",
        "slip_rate_mm_yr": 8.0,
        "last_rupture": "2023-02-06 (Mw 7.8 Pazarcık)",
        "length_km": 140.0,
        "coordinates": [
            [36.58, 36.85],
            [36.80, 37.10],
            [37.04, 37.29],
            [37.30, 37.55],
            [37.52, 37.74],
        ],
    },
    {
        "id": "EAF_ERKENEK",
        "name": "East Anatolian Fault - Erkenek / Çelikhan Segment",
        "mechanism": "strike-slip (left-lateral)",
        "slip_rate_mm_yr": 9.2,
        "last_rupture": "2023-02-06 (Mw 7.8 Pazarcık)",
        "length_km": 95.0,
        "coordinates": [
            [37.52, 37.74],
            [37.82, 37.92],
            [38.05, 38.08],
            [38.25, 38.22],
        ],
    },
    {
        "id": "CARDAK_FAULT",
        "name": "Çardak - Sürgü Fault Zone",
        "mechanism": "strike-slip (left-lateral)",
        "slip_rate_mm_yr": 4.5,
        "last_rupture": "2023-02-06 (Mw 7.6 Elbistan)",
        "length_km": 160.0,
        "coordinates": [
            [36.60, 38.02],
            [36.90, 38.05],
            [37.20, 38.09],
            [37.60, 38.02],
            [37.95, 37.98],
        ],
    },
    {
        "id": "DSF_HATAY",
        "name": "Dead Sea Fault - Hatay / Ghab Valley Segment",
        "mechanism": "strike-slip (left-lateral)",
        "slip_rate_mm_yr": 5.0,
        "last_rupture": "1822 Aleppo / 1872 Amik",
        "length_km": 85.0,
        "coordinates": [
            [36.35, 35.50],
            [36.30, 35.85],
            [36.20, 36.15],
            [36.14, 36.18],
        ],
    },
]


def get_ogc_conformance() -> dict[str, list[str]]:
    """Return OGC API Features conformance classes."""
    return {
        "conformsTo": [
            "http://www.opengis.net/spec/ogcapi-features-1/1.0/req/core",
            "http://www.opengis.net/spec/ogcapi-features-1/1.0/req/oas30",
            "http://www.opengis.net/spec/ogcapi-features-1/1.0/req/geojson",
        ]
    }


def get_ogc_collections_metadata(base_url: str) -> dict[str, Any]:
    """Return OGC API collection catalog."""
    return {
        "links": [
            {"rel": "self", "type": "application/json", "href": f"{base_url}/collections"},
        ],
        "collections": [
            {
                "id": "active-faults",
                "title": "MTA Active Tectonic Faults",
                "description": (
                    "Active fault traces and rupture histories in the Eastern "
                    "Mediterranean tectonic regime."
                ),
                "extent": {
                    "spatial": {"bbox": [[35.0, 35.0, 39.0, 39.0]]},
                    "temporal": {"interval": [["1822-01-01T00:00:00Z", None]]},
                },
                "itemType": "feature",
                "links": [
                    {
                        "rel": "items",
                        "type": "application/geo+json",
                        "href": f"{base_url}/collections/active-faults/items",
                    }
                ],
            },
            {
                "id": "strong-motion-stations",
                "title": "AFAD Strong Ground Motion Stations",
                "description": (
                    "Seismometer stations recording Peak Ground Acceleration (PGA) "
                    "and Velocity (PGV)."
                ),
                "extent": {
                    "spatial": {"bbox": [[35.5, 35.8, 38.5, 38.0]]},
                    "temporal": {"interval": [["2023-02-06T00:00:00Z", None]]},
                },
                "itemType": "feature",
                "links": [
                    {
                        "rel": "items",
                        "type": "application/geo+json",
                        "href": f"{base_url}/collections/strong-motion-stations/items",
                    }
                ],
            },
            {
                "id": "liquefaction-zones",
                "title": "Asi Basin Soil Liquefaction Zones",
                "description": (
                    "Soil Liquefaction Potential Index (LPI) and lateral spreading "
                    "hazard across the Asi River Holocene alluvial floodplain."
                ),
                "extent": {
                    "spatial": {"bbox": [[36.14, 36.18, 36.18, 36.23]]},
                    "temporal": {"interval": [["2023-02-06T00:00:00Z", None]]},
                },
                "itemType": "feature",
                "links": [
                    {
                        "rel": "items",
                        "type": "application/geo+json",
                        "href": f"{base_url}/collections/liquefaction-zones/items",
                    }
                ],
            },
        ],
    }


_REAL_FAULTS_CACHE: list[dict[str, Any]] | None = None
_FAULT_TREE_CACHE: tuple[Any, list[list[tuple[float, float]]]] | None = None


def _load_real_fault_catalog(data_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load Turkey GEM Harmonized / EMME active fault traces from GeoParquet."""
    global _REAL_FAULTS_CACHE
    if data_dir is None and _REAL_FAULTS_CACHE is not None:
        return _REAL_FAULTS_CACHE

    parquet_path = (data_dir or REAL_DATA_DIR) / "turkey_active_faults.parquet"
    if not parquet_path.exists():
        return MTA_ACTIVE_FAULTS

    import geopandas as gpd

    gdf = gpd.read_parquet(parquet_path)
    loaded: list[dict[str, Any]] = []
    for row in gdf.itertuples():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        if geom.geom_type == "LineString":
            coords = [[round(float(x), 5), round(float(y), 5)] for x, y in geom.coords]
        elif geom.geom_type == "MultiLineString" and len(geom.geoms) > 0:
            coords = [[round(float(x), 5), round(float(y), 5)] for x, y in geom.geoms[0].coords]
        else:
            continue
        if len(coords) < 2:
            continue
        loaded.append(
            {
                "id": str(getattr(row, "id", f"FAULT_{len(loaded)}")),
                "name": str(getattr(row, "name", "Active Fault")),
                "mechanism": str(getattr(row, "mechanism", "Strike-Slip")),
                "slip_rate_mm_yr": float(getattr(row, "slip_rate_mm_yr", 5.0)),
                "last_rupture": str(getattr(row, "last_rupture", "Active Holocene")),
                "length_km": float(getattr(row, "length_km", 10.0)),
                "coordinates": coords,
            }
        )

    # Sort longest / highest slip-rate faults first so default pages are most salient
    loaded.sort(
        key=lambda item: float(item["length_km"]) * float(item["slip_rate_mm_yr"]),
        reverse=True,
    )
    result = loaded if loaded else MTA_ACTIVE_FAULTS
    if data_dir is None:
        _REAL_FAULTS_CACHE = result
    return result


def _get_fault_strtree() -> tuple[Any, list[list[tuple[float, float]]]]:
    """Build or return cached Shapely STRtree index over GEM/MTA active fault polylines."""
    global _FAULT_TREE_CACHE
    if _FAULT_TREE_CACHE is not None:
        return _FAULT_TREE_CACHE

    from shapely import STRtree
    from shapely.geometry import LineString

    faults = _load_real_fault_catalog()
    geoms: list[LineString] = []
    traces: list[list[tuple[float, float]]] = []
    for f in faults:
        coords = f["coordinates"]
        if len(coords) < 2:
            continue
        pts = [(float(pt[0]), float(pt[1])) for pt in coords]
        geoms.append(LineString(pts))
        traces.append(pts)

    tree = STRtree(geoms) if geoms else None
    _FAULT_TREE_CACHE = (tree, traces)
    return _FAULT_TREE_CACHE


def wells_coppersmith_rupture_length_km(magnitude: float) -> float:
    """Wells & Coppersmith (1994) all-slip subsurface rupture length (km)."""
    m = max(4.0, min(9.5, float(magnitude)))
    return float(max(1.0, min(400.0, float(10.0 ** (-3.22 + 0.69 * m)))))


def clip_trace_to_length_around_point(
    trace: list[tuple[float, float]],
    lon: float,
    lat: float,
    target_length_km: float,
) -> list[tuple[float, float]]:
    """Clip a fault polyline symmetrically around the closest projection of ``(lon, lat)``."""
    if len(trace) < 2 or target_length_km <= 0.0:
        return list(trace)

    kx = 111.32 * max(0.2, math.cos(math.radians(lat)))
    ky = 110.57

    def _seg_len_km(p0: tuple[float, float], p1: tuple[float, float]) -> float:
        return math.hypot((p1[0] - p0[0]) * kx, (p1[1] - p0[1]) * ky)

    best_seg = 0
    best_t = 0.0
    best_dist = float("inf")
    for i in range(len(trace) - 1):
        ax, ay = (trace[i][0] - lon) * kx, (trace[i][1] - lat) * ky
        bx, by = (trace[i + 1][0] - lon) * kx, (trace[i + 1][1] - lat) * ky
        vx, vy = bx - ax, by - ay
        seg_sq = vx * vx + vy * vy
        if seg_sq <= 1e-9:
            t = 0.0
            d = math.hypot(ax, ay)
        else:
            t = max(0.0, min(1.0, (-ax * vx - ay * vy) / seg_sq))
            d = math.hypot(ax + t * vx, ay + t * vy)
        if d < best_dist:
            best_dist = d
            best_seg = i
            best_t = t

    anchor = (
        trace[best_seg][0] + best_t * (trace[best_seg + 1][0] - trace[best_seg][0]),
        trace[best_seg][1] + best_t * (trace[best_seg + 1][1] - trace[best_seg][1]),
    )
    half_target = 0.5 * target_length_km

    # Walk backward from anchor along trace[0..best_seg]
    backward_pts: list[tuple[float, float]] = []
    cur = anchor
    rem = half_target
    for idx in range(best_seg, -1, -1):
        nxt = trace[idx]
        seg_km = _seg_len_km(cur, nxt)
        if seg_km <= 1e-6:
            cur = nxt
            continue
        if seg_km >= rem:
            frac = rem / seg_km
            end_pt = (
                round(cur[0] + frac * (nxt[0] - cur[0]), 5),
                round(cur[1] + frac * (nxt[1] - cur[1]), 5),
            )
            backward_pts.append(end_pt)
            rem = 0.0
            break
        backward_pts.append((round(nxt[0], 5), round(nxt[1], 5)))
        rem -= seg_km
        cur = nxt

    # Walk forward from anchor along trace[best_seg+1..]
    forward_pts: list[tuple[float, float]] = []
    cur = anchor
    rem = half_target
    for idx in range(best_seg + 1, len(trace)):
        nxt = trace[idx]
        seg_km = _seg_len_km(cur, nxt)
        if seg_km <= 1e-6:
            cur = nxt
            continue
        if seg_km >= rem:
            frac = rem / seg_km
            end_pt = (
                round(cur[0] + frac * (nxt[0] - cur[0]), 5),
                round(cur[1] + frac * (nxt[1] - cur[1]), 5),
            )
            forward_pts.append(end_pt)
            rem = 0.0
            break
        forward_pts.append((round(nxt[0], 5), round(nxt[1], 5)))
        rem -= seg_km
        cur = nxt

    clipped = (
        list(reversed(backward_pts))
        + [(round(anchor[0], 5), round(anchor[1], 5))]
        + forward_pts
    )
    dedup: list[tuple[float, float]] = []
    for pt in clipped:
        if not dedup or math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > 1e-5:
            dedup.append(pt)
    return dedup if len(dedup) >= 2 else list(trace)


def find_nearest_fault_trace(
    lat: float,
    lon: float,
    max_dist_km: float = 35.0,
) -> list[tuple[float, float]] | None:
    """Find closest real GEM/MTA fault polyline vertices [(lon, lat), ...] using STRtree R-tree."""
    from shapely.geometry import Point

    tree, traces = _get_fault_strtree()
    if tree is None or not traces:
        return None

    pt = Point(lon, lat)
    deg_buf = max(0.05, max_dist_km / 95.0)
    cand_indices = list(tree.query(pt.buffer(deg_buf)))
    if not cand_indices:
        nearest_idx = int(tree.nearest(pt))
        cand_indices = [nearest_idx]

    kx = 111.32 * max(0.2, math.cos(math.radians(lat)))
    ky = 110.57
    best_dist = float("inf")
    best_trace: list[tuple[float, float]] | None = None

    for idx in cand_indices:
        pts = traces[int(idx)]
        for i in range(len(pts) - 1):
            ax, ay = (pts[i][0] - lon) * kx, (pts[i][1] - lat) * ky
            bx, by = (pts[i + 1][0] - lon) * kx, (pts[i + 1][1] - lat) * ky
            vx, vy = bx - ax, by - ay
            seg_sq = vx * vx + vy * vy
            if seg_sq <= 1e-9:
                d = math.hypot(ax, ay)
            else:
                t = max(0.0, min(1.0, (-ax * vx - ay * vy) / seg_sq))
                d = math.hypot(ax + t * vx, ay + t * vy)
            if d < best_dist:
                best_dist = d
                best_trace = pts

    if best_dist <= max_dist_km and best_trace is not None:
        return best_trace
    return None


def get_active_faults_geojson(
    bbox: tuple[float, float, float, float] | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return GEM/MTA Active Faults as standard GeoJSON FeatureCollection."""
    catalog = _load_real_fault_catalog()
    features = []
    for f in catalog:
        coords = f["coordinates"]
        # Spatial bbox filter if provided: (min_lon, min_lat, max_lon, max_lat)
        if bbox is not None:
            min_lon, min_lat, max_lon, max_lat = bbox
            has_intersect = any(
                min_lon <= pt[0] <= max_lon and min_lat <= pt[1] <= max_lat for pt in coords
            )
            if not has_intersect:
                continue

        features.append(
            {
                "type": "Feature",
                "id": f["id"],
                "geometry": {
                    "type": "LineString",
                    "coordinates": coords,
                },
                "properties": {
                    "name": f["name"],
                    "mechanism": f["mechanism"],
                    "slip_rate_mm_yr": f["slip_rate_mm_yr"],
                    "last_rupture": f["last_rupture"],
                    "length_km": f["length_km"],
                },
            }
        )

    paginated = features[offset : offset + limit]
    return {
        "type": "FeatureCollection",
        "features": paginated,
        "numberMatched": len(features),
        "numberReturned": len(paginated),
    }
