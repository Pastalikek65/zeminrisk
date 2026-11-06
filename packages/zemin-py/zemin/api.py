"""OGC API and FastAPI service for ZeminRisk."""

import math
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from zemin.assimilation import AFAD_2023_PAZARCIK_STATIONS, stations_to_geojson
from zemin.ogc import (
    get_active_faults_geojson,
    get_ogc_collections_metadata,
    get_ogc_conformance,
)

app = FastAPI(
    title="ZeminRisk Seismic Hazard & Impact API",
    description="Real-time ShakeMap and disaster response platform.",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EarthquakeEventRequest(BaseModel):
    magnitude: float = Field(..., ge=2.0, le=9.5, description="Moment magnitude (Mw)")
    depth_km: float = Field(..., ge=0.0, le=700.0, description="Focal depth in km")
    epicenter_lat: float = Field(..., ge=-90.0, le=90.0, description="Epicenter latitude")
    epicenter_lon: float = Field(..., ge=-180.0, le=180.0, description="Epicenter longitude")
    fault_mechanism: Literal["strike-slip", "normal", "reverse"] = "strike-slip"
    default_vs30: float = Field(
        default=360.0,
        ge=100.0,
        le=2500.0,
        description="Time-averaged shear wave velocity Vs30 (m/s)",
    )
    grid_resolution: int = Field(
        default=50, ge=10, le=200, description="Grid resolution (NxN points)"
    )


class ShakeMapResponse(BaseModel):
    status: str
    metadata: dict[str, Any]
    geojson: dict[str, Any]


@app.get("/healthz")
async def health_check() -> dict[str, str]:
    return {"status": "healthy", "service": "zeminrisk-api", "version": "0.1.0"}


@app.post("/api/v1/shakemap/simulate", response_model=ShakeMapResponse)
async def simulate_shakemap(req: EarthquakeEventRequest) -> ShakeMapResponse:
    """Simulate ground motion field (PGA, PGV, MMI) using Akkar-Sandikkaya-Bommer formulation."""
    try:
        import json

        # Bounding box ~2 degrees around epicenter
        delta = 2.0
        min_lat = req.epicenter_lat - delta
        max_lat = req.epicenter_lat + delta
        min_lon = req.epicenter_lon - delta
        max_lon = req.epicenter_lon + delta
        nrows = req.grid_resolution
        ncols = req.grid_resolution

        try:
            import zemin_core  # type: ignore[import-untyped]

            geojson_str = zemin_core.compute_shakemap_geojson(
                req.magnitude,
                req.depth_km,
                req.epicenter_lat,
                req.epicenter_lon,
                min_lat,
                max_lat,
                min_lon,
                max_lon,
                nrows,
                ncols,
                req.default_vs30,
                True,
            )
            geojson_obj: dict[str, Any] = json.loads(geojson_str)
            meta: dict[str, Any] = geojson_obj.get("metadata", {})
            return ShakeMapResponse(
                status="success",
                metadata={
                    "magnitude": req.magnitude,
                    "epicenter": [req.epicenter_lon, req.epicenter_lat],
                    "max_pga_g": meta.get("max_pga_g", 0.0),
                    "max_mmi": meta.get("max_mmi", 0.0),
                    "total_points_evaluated": nrows * ncols,
                    "points_exported": len(geojson_obj.get("features", [])),
                    "engine": "zemin_core::rust",
                },
                geojson=geojson_obj,
            )
        except ImportError:
            pass

        # Python fallback implementation
        lat_step = (max_lat - min_lat) / (nrows - 1)
        lon_step = (max_lon - min_lon) / (ncols - 1)

        features = []
        max_pga = 0.0
        max_mmi = 0.0

        for r in range(nrows):
            lat = min_lat + r * lat_step
            for c in range(ncols):
                lon = min_lon + c * lon_step

                # Geodetic distance (Haversine approximation)
                dlat = math.radians(lat - req.epicenter_lat)
                dlon = math.radians(lon - req.epicenter_lon)
                a = (
                    math.sin(dlat / 2) ** 2
                    + math.cos(math.radians(req.epicenter_lat))
                    * math.cos(math.radians(lat))
                    * math.sin(dlon / 2) ** 2
                )
                r_jb = 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
                r_jb = max(0.1, r_jb)

                # ASB14 Ground Motion Formulation
                mw = req.magnitude
                c1 = 6.75
                a1 = 2.4563
                a2 = 0.4050 if mw <= c1 else 0.0520
                a3 = -0.0580
                a4 = -1.1440
                a5 = 0.1650
                a6 = 7.50

                f_mag = a1 + a2 * (mw - c1) + a3 * ((8.5 - mw) ** 2)
                f_dist = (a4 + a5 * (mw - c1)) * math.log(math.sqrt(r_jb**2 + a6**2))
                f_site = -0.420 * math.log(req.default_vs30 / 750.0)

                ln_pga_g = f_mag + f_dist + f_site
                pga_g = max(1e-5, min(5.0, math.exp(ln_pga_g)))
                pgv_cms = max(1e-4, min(300.0, pga_g * 980.665 * 0.12 * ((mw / 6.0) ** 1.8)))

                # Worden et al. MMI with PGA in cm/s^2
                pga_cms2 = pga_g * 980.665
                log_pga = math.log10(pga_cms2)
                mmi_pga = 1.78 + 1.55 * log_pga if log_pga <= 1.57 else -1.60 + 3.70 * log_pga
                log_pgv = math.log10(max(0.01, pgv_cms))
                mmi_pgv = 3.78 + 1.80 * log_pgv if log_pgv <= 0.53 else 3.29 + 2.72 * log_pgv

                mmi = mmi_pga if mmi_pga < 4.5 else 0.4 * mmi_pga + 0.6 * mmi_pgv
                mmi = max(1.0, min(10.0, mmi))

                if pga_g > max_pga:
                    max_pga = pga_g
                if mmi > max_mmi:
                    max_mmi = mmi

                if mmi >= 5.0:  # Only export moderately felt or damaging points to GeoJSON
                    features.append(
                        {
                            "type": "Feature",
                            "geometry": {
                                "type": "Point",
                                "coordinates": [round(lon, 4), round(lat, 4)],
                            },
                            "properties": {
                                "pga_g": round(pga_g, 4),
                                "pgv_cms": round(pgv_cms, 2),
                                "mmi": round(mmi, 2),
                            },
                        }
                    )

        return ShakeMapResponse(
            status="success",
            metadata={
                "magnitude": req.magnitude,
                "epicenter": [req.epicenter_lon, req.epicenter_lat],
                "max_pga_g": round(max_pga, 4),
                "max_mmi": round(max_mmi, 2),
                "total_points_evaluated": nrows * ncols,
                "points_exported": len(features),
                "engine": "python_fallback",
            },
            geojson={
                "type": "FeatureCollection",
                "features": features,
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


class ResponseSpectrumRequest(BaseModel):
    magnitude: float = Field(default=7.8, ge=2.0, le=9.5)
    depth_km: float = Field(default=10.0, ge=0.0, le=100.0)
    lat: float = Field(default=36.202, ge=-90.0, le=90.0)
    lon: float = Field(default=36.160, ge=-180.0, le=180.0)
    vs30: float = Field(default=360.0, ge=50.0, le=2500.0)
    s_ds: float = Field(default=1.50, ge=0.05, le=3.0)
    s_d1: float = Field(default=0.45, ge=0.01, le=2.0)


@app.post("/api/v1/shakemap/response-spectrum")
async def compute_response_spectrum(req: ResponseSpectrumRequest) -> dict[str, Any]:
    """Compute period-dependent response spectral acceleration Sa(T) and TBDY-2018 spectrum."""
    import json

    # Calculate distance to 2023 East Anatolian Fault rupture if M >= 7.0
    r_jb = 2.5
    if req.magnitude < 7.0:
        dlat = math.radians(req.lat - 37.288)
        dlon = math.radians(req.lon - 37.043)
        a = (
            math.sin(dlat / 2) ** 2
            + math.cos(math.radians(37.288))
            * math.cos(math.radians(req.lat))
            * math.sin(dlon / 2) ** 2
        )
        r_jb = max(0.5, 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))

    try:
        import zemin_core

        spec_str = zemin_core.calc_response_spectrum(
            req.magnitude,
            req.depth_km,
            r_jb,
            req.vs30,
            req.s_ds,
            req.s_d1,
        )
        data: dict[str, Any] = json.loads(spec_str)
        data["status"] = "success"
        data["r_jb_km"] = round(r_jb, 2)
        data["engine"] = "zemin_core::rust"
        return data
    except ImportError:
        # Fallback calculation
        periods = [0.01, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0]
        pga = 1.05
        sa_g = [
            (
                pga * (1.0 + 1.6 * math.exp(-((math.log(t) - math.log(0.25)) ** 2) / 0.6))
                if t > 0.02
                else pga
            )
            for t in periods
        ]
        tbdy_sa = [
            (
                req.s_ds
                if 0.06 <= t <= 0.30
                else (req.s_ds * (0.4 + 0.6 * t / 0.06) if t < 0.06 else req.s_d1 / t)
            )
            for t in periods
        ]
        return {
            "status": "success",
            "periods": periods,
            "sa_g": [round(x, 4) for x in sa_g],
            "tbdy_design_sa_g": [round(x, 4) for x in tbdy_sa],
            "pga_g": round(pga, 4),
            "pgv_cms": 115.0,
            "r_jb_km": round(r_jb, 2),
            "engine": "python_fallback",
        }


class InSARDpmRequest(BaseModel):
    min_lon: float = Field(default=35.9)
    min_lat: float = Field(default=35.9)
    max_lon: float = Field(default=36.4)
    max_lat: float = Field(default=36.4)
    epicenter_lon: float = Field(default=36.160)
    epicenter_lat: float = Field(default=36.202)
    magnitude: float = Field(default=7.8, ge=3.0, le=9.5)
    resolution: int = Field(default=40, ge=10, le=100)


@app.post("/api/v1/insar/simulate-dpm")
async def simulate_insar_endpoint(req: InSARDpmRequest) -> dict[str, Any]:
    """Generate simulated InSAR Coherence Loss & Damage Proxy Map."""
    from zemin.insar import simulate_insar_damage_proxy

    bounds = (req.min_lon, req.min_lat, req.max_lon, req.max_lat)
    epicenter = (req.epicenter_lon, req.epicenter_lat)
    res = simulate_insar_damage_proxy(
        bounds=bounds,
        epicenter=epicenter,
        magnitude=req.magnitude,
        nrows=req.resolution,
        ncols=req.resolution,
    )
    # Build GeoJSON polygon grid of DPM features
    features = []
    nrows, ncols = res.dpm.shape
    dlon = (req.max_lon - req.min_lon) / ncols
    dlat = (req.max_lat - req.min_lat) / nrows

    for r in range(nrows):
        lat0 = req.max_lat - (r + 1) * dlat
        lat1 = req.max_lat - r * dlat
        for c in range(ncols):
            val = float(res.dpm[r, c])
            if val > 0.25:
                lon0 = req.min_lon + c * dlon
                lon1 = req.min_lon + (c + 1) * dlon
                poly_coords = [
                    [round(lon0, 5), round(lat0, 5)],
                    [round(lon1, 5), round(lat0, 5)],
                    [round(lon1, 5), round(lat1, 5)],
                    [round(lon0, 5), round(lat1, 5)],
                    [round(lon0, 5), round(lat0, 5)],
                ]
                features.append(
                    {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": [poly_coords]},
                        "properties": {
                            "dpm": round(val, 3),
                            "loss_percent": round(val * 100),
                            "severity": (
                                "Critical"
                                if val > 0.65
                                else ("Heavy" if val > 0.45 else "Moderate")
                            ),
                        },
                    }
                )

    return {
        "status": "success",
        "severe_damage_ratio": round(res.severe_damage_ratio, 4),
        "resolution_deg": round(res.resolution_deg, 6),
        "mean_dpm": round(float(res.dpm.mean()), 4),
        "max_dpm": round(float(res.dpm.max()), 4),
        "bounds": list(res.bounds),
        "geojson": {
            "type": "FeatureCollection",
            "features": features,
        },
    }


class DamageAssessmentRequest(BaseModel):
    pga_g: float = Field(default=0.65, ge=0.01, le=3.0)
    building_count: int = Field(default=30, ge=5, le=500)


class MultiHazardDamageRequest(BaseModel):
    pga_g: float = Field(default=0.65, ge=0.01, le=3.0)
    lpi_average: float = Field(default=15.0, ge=0.0, le=50.0)
    building_count: int = Field(default=30, ge=5, le=500)
    include_insar: bool = Field(default=True)


@app.post("/api/v1/damage/sample-antakya")
async def assess_sample_buildings_endpoint(
    req: DamageAssessmentRequest,
) -> dict[str, Any]:
    """Run building damage assessment on sample Antakya building stock."""
    import json

    from zemin.damage import assess_building_stock_damage, generate_sample_antakya_buildings

    blds = generate_sample_antakya_buildings(count=req.building_count)
    assessed = assess_building_stock_damage(blds, pga_g=req.pga_g)

    geojson_str = assessed.to_json()
    geojson_data = json.loads(geojson_str)

    total_fatalities = float(assessed["estimated_fatalities"].sum())
    collapsed_count = int((assessed["damage_grade"] == "D4_Collapse").sum())

    return {
        "status": "success",
        "summary": {
            "total_buildings": len(assessed),
            "collapsed_buildings": collapsed_count,
            "estimated_fatalities": round(total_fatalities, 1),
            "pga_input_g": req.pga_g,
        },
        "geojson": geojson_data,
    }


@app.post("/api/v1/damage/multi-hazard")
async def assess_multi_hazard_endpoint(
    req: MultiHazardDamageRequest,
) -> dict[str, Any]:
    """Assess multi-hazard building vulnerability combining shaking and soil liquefaction."""
    import json

    import numpy as np

    from zemin.damage import assess_multi_hazard_damage, generate_sample_antakya_buildings

    blds = generate_sample_antakya_buildings(count=req.building_count)
    dpm_arr = np.random.uniform(0.3, 0.9, size=len(blds)) if req.include_insar else None

    assessed = assess_multi_hazard_damage(
        blds,
        pga_g=req.pga_g,
        lpi_values=req.lpi_average,
        dpm_values=dpm_arr,
    )

    geojson_str = assessed.to_json()
    geojson_data = json.loads(geojson_str)

    total_fatalities = float(assessed["estimated_fatalities"].sum())
    collapsed_count = int((assessed["damage_grade"] == "D4_Collapse").sum())
    modes = assessed["primary_failure_mode"].value_counts().to_dict()

    return {
        "status": "success",
        "summary": {
            "total_buildings": len(assessed),
            "collapsed_buildings": collapsed_count,
            "estimated_fatalities": round(total_fatalities, 1),
            "pga_input_g": req.pga_g,
            "lpi_average": req.lpi_average,
            "failure_modes": modes,
        },
        "geojson": geojson_data,
    }


class IsochroneRequest(BaseModel):
    center_lon: float = Field(default=36.160)
    center_lat: float = Field(default=36.202)
    cutoff_minutes: float = Field(default=10.0, ge=1.0, le=60.0)


class MonteCarloRoutingRequest(BaseModel):
    origin_node: int = Field(default=0, ge=0)
    destination_node: int = Field(default=24, ge=0)
    grid_size: int = Field(default=5, ge=3, le=10)
    pga_center: float = Field(default=0.75, ge=0.05, le=3.0)
    num_realizations: int = Field(default=100, ge=10, le=500)
    seed: int = Field(default=42)


@app.post("/api/v1/routing/monte-carlo")
async def monte_carlo_routing_endpoint(req: MonteCarloRoutingRequest) -> dict[str, Any]:
    """Simulate stochastic evacuation routing under debris blockage using Monte Carlo trials."""
    from zemin.routing import create_sample_antakya_road_grid

    grid = create_sample_antakya_road_grid(
        grid_n=req.grid_size,
        pga_center=req.pga_center,
    )

    dest = min(req.destination_node, req.grid_size * req.grid_size - 1)
    orig = min(req.origin_node, req.grid_size * req.grid_size - 1)

    result = grid.simulate_monte_carlo_routing(
        origin=orig,
        destination=dest,
        num_realizations=req.num_realizations,
        seed=req.seed,
    )

    # Convert robust path to GeoJSON LineString coordinates
    path_coords = [
        [grid.nodes[nid].lon, grid.nodes[nid].lat]
        for nid in result.primary_robust_path
        if nid in grid.nodes
    ]

    path_feature = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": path_coords},
        "properties": {
            "origin": orig,
            "destination": dest,
            "mean_travel_time_sec": result.mean_travel_time_sec,
            "p95_travel_time_sec": result.p95_travel_time_sec,
            "connectivity_reliability": result.connectivity_reliability,
        },
    }

    return {
        "status": "success",
        "summary": {
            "origin": orig,
            "destination": dest,
            "num_realizations": result.num_realizations,
            "successful_realizations": result.successful_realizations,
            "connectivity_reliability": result.connectivity_reliability,
            "mean_travel_time_sec": result.mean_travel_time_sec,
            "median_travel_time_sec": result.median_travel_time_sec,
            "p90_travel_time_sec": result.p90_travel_time_sec,
            "p95_travel_time_sec": result.p95_travel_time_sec,
            "std_travel_time_sec": result.std_travel_time_sec,
            "path_selection_frequencies": result.path_selection_frequencies,
            "edge_criticality_index": result.edge_criticality_index,
        },
        "robust_path_geojson": path_feature,
    }


@app.post("/api/v1/routing/isochrone")
async def compute_isochrone_endpoint(req: IsochroneRequest) -> dict[str, Any]:
    """Compute reachability isochrone under earthquake damage and debris blockage."""
    from shapely.geometry import mapping

    from zemin.routing import create_sample_antakya_road_grid, generate_isochrone_polygon

    grid = create_sample_antakya_road_grid(
        center_lon=req.center_lon, center_lat=req.center_lat, grid_n=7
    )
    closest_node = min(
        grid.nodes.keys(),
        key=lambda nid: (
            (grid.nodes[nid].lat - req.center_lat) ** 2
            + (grid.nodes[nid].lon - req.center_lon) ** 2
        ),
    )
    poly = generate_isochrone_polygon(grid, closest_node, req.cutoff_minutes)

    if poly is None:
        raise HTTPException(status_code=400, detail="Could not form polygon from reachable nodes")

    return {
        "status": "success",
        "cutoff_minutes": req.cutoff_minutes,
        "isochrone_geojson": mapping(poly),
    }


# =========================================================================
# OGC API Features (ISO 19168-1) Standards Implementation
# =========================================================================


@app.get("/conformance")
@app.get("/ogc/conformance")
async def ogc_conformance_endpoint() -> dict[str, list[str]]:
    """Declare conformance with OGC API Features Part 1: Core requirements."""
    return get_ogc_conformance()


@app.get("/collections")
@app.get("/ogc/collections")
async def ogc_collections_endpoint(request: Request) -> dict[str, Any]:
    """Catalog of spatial collections available via OGC API."""
    base_url = str(request.base_url).rstrip("/")
    return get_ogc_collections_metadata(base_url)


@app.get("/collections/active-faults/items")
@app.get("/ogc/collections/active-faults/items")
@app.get("/api/v1/faults/mta-active")
async def get_active_faults_items(
    bbox: str | None = Query(default=None, description="min_lon,min_lat,max_lon,max_lat"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Return MTA Active Tectonic Faults as standard OGC GeoJSON FeatureCollection."""
    parsed_bbox: tuple[float, float, float, float] | None = None
    if bbox:
        try:
            parts = [float(x.strip()) for x in bbox.split(",")]
            if len(parts) == 4:
                parsed_bbox = (parts[0], parts[1], parts[2], parts[3])
        except ValueError as err:
            raise HTTPException(
                status_code=400,
                detail="Invalid bbox format. Expected min_lon,min_lat,max_lon,max_lat",
            ) from err
    return get_active_faults_geojson(bbox=parsed_bbox, limit=limit, offset=offset)


@app.get("/collections/strong-motion-stations/items")
@app.get("/ogc/collections/strong-motion-stations/items")
@app.get("/api/v1/stations/afad-2023")
async def get_strong_motion_stations() -> dict[str, Any]:
    """Return AFAD Strong-Motion Seismograph stations as OGC GeoJSON FeatureCollection."""
    return stations_to_geojson(AFAD_2023_PAZARCIK_STATIONS)


class LiquefactionSimRequest(BaseModel):
    pga_g: float = Field(default=1.05, ge=0.05, le=3.0)
    magnitude: float = Field(default=7.8, ge=4.0, le=9.5)


@app.post("/api/v1/liquefaction/simulate")
@app.get("/collections/liquefaction-zones/items")
@app.get("/ogc/collections/liquefaction-zones/items")
async def get_liquefaction_zones(
    pga_g: float = Query(default=1.05, ge=0.05, le=3.0),
    magnitude: float = Query(default=7.8, ge=4.0, le=9.5),
) -> dict[str, Any]:
    """Return Soil Liquefaction Susceptibility and LPI as OGC GeoJSON FeatureCollection."""
    from zemin.liquefaction import generate_asi_basin_liquefaction_geojson

    return generate_asi_basin_liquefaction_geojson(pga_g=pga_g, magnitude=magnitude)


# =========================================================================
# Enterprise Endpoints: TBDY-2018 Spectrum, Critical Infrastructure, Executive Report
# =========================================================================


class TbdySpectrumRequest(BaseModel):
    ss: float = Field(
        default=1.50, ge=0.0, le=4.0, description="Short-period map spectral acceleration Ss"
    )
    s1: float = Field(default=0.45, ge=0.0, le=2.0, description="1.0s map spectral acceleration S1")
    site_class: Literal["ZA", "ZB", "ZC", "ZD", "ZE"] = "ZD"
    r_factor: float = Field(
        default=7.0, ge=1.0, le=10.0, description="Structural behavior factor R"
    )
    i_factor: float = Field(default=1.0, ge=1.0, le=1.5, description="Building importance factor I")
    building_height_m: float = Field(
        default=24.0, ge=2.0, le=200.0, description="Building height in meters"
    )
    structural_system: str = Field(
        default="rc_frame", description="rc_frame, steel_frame, masonry, etc."
    )


@app.post("/api/v1/spectrum/tbdy2018")
async def calculate_spectrum_endpoint(req: TbdySpectrumRequest) -> dict[str, Any]:
    """Calculate TBDY-2018 Chapter 2 design spectrum, site coefficients and demand."""
    from zemin.spectrum import calculate_tbdy2018_spectrum

    res = calculate_tbdy2018_spectrum(
        ss=req.ss,
        s1=req.s1,
        site_class=req.site_class,
        r_factor=req.r_factor,
        i_factor=req.i_factor,
        building_height_m=req.building_height_m,
        structural_system=req.structural_system,
    )
    return res.model_dump()


@app.get("/api/v1/infrastructure/critical")
@app.get("/collections/critical-infrastructure/items")
async def get_critical_infrastructure_endpoint(
    current_pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return critical hospitals, fire stations, bridges and shelters with status."""
    from zemin.infrastructure import get_critical_infrastructure_geojson

    return get_critical_infrastructure_geojson(current_pga_g=current_pga_g)


class ExecutiveReportRequest(BaseModel):
    pga_g: float = Field(default=1.05, ge=0.05, le=3.0)
    scenario_name: str = Field(default="6 Şubat 2023 Pazarcık Depremi (Mw 7.8)")


@app.post("/api/v1/report/executive-summary")
async def generate_executive_report_endpoint(req: ExecutiveReportRequest) -> dict[str, Any]:
    """Generate comprehensive disaster loss, debris, shelter and SAR priority report."""
    from zemin.executive_report import generate_executive_disaster_report

    report = generate_executive_disaster_report(
        pga_g=req.pga_g,
        scenario_name=req.scenario_name,
    )
    return report.model_dump()


@app.get("/api/v1/scenarios/catalog")
async def get_scenarios_catalog_endpoint() -> list[dict[str, Any]]:
    """Return catalog of historical and benchmark earthquake scenarios."""
    from zemin.scenarios import SCENARIO_CATALOG

    return [s.model_dump() for s in SCENARIO_CATALOG]


# =========================================================================
# Geotechnical Boreholes & 4D Dynamic Wave Propagation Endpoints
# =========================================================================


@app.get("/api/v1/geotech/boreholes")
@app.get("/collections/boreholes/items")
async def get_boreholes_endpoint(
    current_pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return geotechnical borehole locations as standard OGC GeoJSON FeatureCollection."""
    from zemin.boreholes import get_boreholes_geojson

    return get_boreholes_geojson(pga_g=current_pga_g)


@app.get("/api/v1/geotech/borehole/{borehole_id}")
async def get_borehole_detail_endpoint(
    borehole_id: str,
    current_pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return comprehensive geotechnical borehole log, stratigraphy and FS_liq curve."""
    from zemin.boreholes import generate_boreholes

    bhs = generate_boreholes(pga_g=current_pga_g)
    for b in bhs:
        if b.id.upper() == borehole_id.upper():
            return b.model_dump()

    raise HTTPException(status_code=404, detail=f"Borehole '{borehole_id}' not found")


class WavePropagationRequest(BaseModel):
    elapsed_time_sec: float = Field(default=25.0, ge=0.0, le=180.0)
    pga_g: float = Field(default=1.05, ge=0.05, le=3.0)
    epicenter_lon: float = Field(default=37.043)
    epicenter_lat: float = Field(default=37.288)


@app.post("/api/v1/simulation/wavefront")
async def compute_wavefront_endpoint(req: WavePropagationRequest) -> dict[str, Any]:
    """Compute moving rupture front and expanding wavefront circles at elapsed time t."""
    from zemin.wave_propagation import compute_wave_propagation_state

    state = compute_wave_propagation_state(
        elapsed_time_sec=req.elapsed_time_sec,
        epicenter_lon=req.epicenter_lon,
        epicenter_lat=req.epicenter_lat,
        pga_g=req.pga_g,
    )
    return state.model_dump()


@app.get("/api/v1/seismic/live-events")
async def get_live_seismic_events_endpoint() -> dict[str, Any]:
    """Fetch live real-time or verified Anatolian earthquakes with early warning metrics."""
    from zemin.live_seismic import fetch_live_or_catalog_events

    events = fetch_live_or_catalog_events()
    return {"count": len(events), "events": events}


@app.get("/api/v1/scenarios/comparison-matrix")
async def get_scenario_matrix_endpoint() -> dict[str, Any]:
    """Side-by-side benchmark earthquake scenario comparative impact matrix."""
    from zemin.scenario_matrix import get_scenario_comparison_matrix

    return get_scenario_comparison_matrix()


@app.get("/api/v1/export/damage.geojson")
async def export_damage_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Download full building stock damage assessment as RFC 7946 GeoJSON."""
    from zemin.export_engine import export_building_damage_geojson

    return export_building_damage_geojson(pga_g=pga_g)


@app.get("/api/v1/export/boreholes.geojson")
async def export_boreholes_geojson_endpoint() -> dict[str, Any]:
    """Download geotechnical boreholes as RFC 7946 GeoJSON."""
    from zemin.export_engine import export_boreholes_geojson

    return export_boreholes_geojson()


@app.get("/api/v1/export/critical-facilities.geojson")
async def export_critical_facilities_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Download critical infrastructure lifelines as RFC 7946 GeoJSON."""
    from zemin.export_engine import export_critical_facilities_geojson

    return export_critical_facilities_geojson(pga_g=pga_g)


@app.get("/api/v1/export/disaster-summary.csv")
async def export_disaster_csv_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> Response:
    """Download neighborhood disaster, rubble, and shelter matrix as CSV."""
    from zemin.export_engine import export_neighborhood_disaster_csv

    csv_content = export_neighborhood_disaster_csv(pga_g=pga_g)
    filename = f"zeminrisk_disaster_summary_{pga_g:.2f}g.csv"
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.get("/api/v1/export/scenario-pack.zip")
async def export_scenario_zip_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> Response:
    """Download complete multi-layer GIS package bundle as ZIP archive."""
    from zemin.export_engine import create_scenario_zip_bundle

    zip_bytes = create_scenario_zip_bundle(pga_g=pga_g)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename=zeminrisk_gis_bundle_{pga_g:.2f}g.zip"
        },
    )


@app.get("/api/v1/utilities/network")
async def get_utilities_network_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return underground utility pipeline network as GeoJSON with ALA-2001 damage states."""
    from zemin.utilities import get_utility_network_geojson

    return get_utility_network_geojson(pga_g=pga_g)


@app.get("/api/v1/utilities/summary")
async def get_utilities_summary_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return municipal water breaks, pressure loss, and gas hazard evaluation."""
    from zemin.utilities import assess_all_utility_networks

    return assess_all_utility_networks(pga_g=pga_g)


@app.get("/api/v1/logistics/debris-dispatch")
async def get_debris_logistics_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return debris removal hauling dispatch plan, fleet requirements, and site capacities."""
    from zemin.debris_logistics import optimize_debris_logistics

    return optimize_debris_logistics(pga_g=pga_g)


@app.get("/api/v1/hazards/secondary-cascade")
async def get_secondary_hazards_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    wind_speed_km_h: float = Query(default=22.0, ge=0.0, le=120.0),
) -> dict[str, Any]:
    """Return post-earthquake fire ignitions, spread radius, and Asi river dam breach risk."""
    from zemin.secondary_hazards import calculate_secondary_hazards

    return calculate_secondary_hazards(pga_g=pga_g, wind_speed_km_h=wind_speed_km_h)


class RetrofitEvaluateRequest(BaseModel):
    building_id: str = "BLD-CEB-042"
    typology: str = "RC_Frame"
    floors: int = 6
    total_area_m2: float = 1400.0
    pga_g: float = 1.05
    strategy_id: str = "STEEL_BRACING"


class RemediateBoreholeRequest(BaseModel):
    borehole_id: str = "SK-01"
    technique_id: str = "JET_GROUTING"
    pga_g: float = 1.05


@app.get("/api/v1/retrofit/strategies")
async def get_retrofit_strategies_endpoint() -> list[dict[str, Any]]:
    """Return available structural strengthening and retrofit strategies."""
    from zemin.retrofit_engine import RETROFIT_STRATEGIES

    return [s.model_dump() for s in RETROFIT_STRATEGIES]


@app.post("/api/v1/retrofit/evaluate-building")
async def evaluate_building_retrofit_endpoint(req: RetrofitEvaluateRequest) -> dict[str, Any]:
    """Evaluate financial BCR, avoided collapse, and cost for retrofitting a specific building."""
    from zemin.retrofit_engine import evaluate_building_retrofit

    result = evaluate_building_retrofit(
        building_id=req.building_id,
        typology=req.typology,
        floors=req.floors,
        total_area_m2=req.total_area_m2,
        pga_g=req.pga_g,
        strategy_id=req.strategy_id,
    )
    return result.model_dump()


@app.get("/api/v1/retrofit/portfolio")
async def get_retrofit_portfolio_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
    building_count: int = Query(default=1500, ge=10, le=50000),
) -> dict[str, Any]:
    """Evaluate district-wide portfolio retrofitting mitigation investment options."""
    from zemin.retrofit_engine import evaluate_portfolio_mitigation

    return evaluate_portfolio_mitigation(pga_g=pga_g, building_count=building_count)


@app.get("/api/v1/geotech/remediation-techniques")
async def get_remediation_techniques_endpoint() -> list[dict[str, Any]]:
    """Return catalog of geotechnical ground improvement techniques."""
    from zemin.soil_remediation import get_available_remediation_techniques

    return get_available_remediation_techniques()


@app.post("/api/v1/geotech/remediate-borehole")
async def remediate_borehole_endpoint(req: RemediateBoreholeRequest) -> dict[str, Any]:
    """Apply ground remediation to borehole and recalculate Vs30, FS_liq, and LPI."""
    from zemin.soil_remediation import apply_ground_remediation

    result = apply_ground_remediation(
        borehole_id=req.borehole_id,
        technique_id=req.technique_id,
        pga_g=req.pga_g,
    )
    return result.model_dump()


@app.get("/api/v1/sar/incident-board")
async def get_sar_incident_board_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return INSARAG / AFAD operational Urban Search & Rescue commander incident data."""
    from zemin.usar_command import get_usar_incident_board

    return get_usar_incident_board(pga_g=pga_g)


@app.get("/api/v1/sar/incident-geojson")
async def get_sar_incident_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return GeoJSON of USAR command posts and acoustic detection points."""
    from zemin.usar_command import get_usar_geojson

    return get_usar_geojson(pga_g=pga_g)


@app.get("/api/v1/shm/stations")
async def get_shm_stations_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> list[dict[str, Any]]:
    """Return list of instrumented critical structures with real-time SHM safety tags."""
    from zemin.shm_sensors import get_shm_stations

    stations = get_shm_stations(pga_g=pga_g)
    return [s.model_dump() for s in stations]


@app.get("/api/v1/shm/stations-geojson")
async def get_shm_stations_geojson_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return GeoJSON FeatureCollection of all SHM instrumented buildings."""
    from zemin.shm_sensors import get_shm_stations_geojson

    return get_shm_stations_geojson(pga_g=pga_g)


@app.get("/api/v1/shm/summary")
async def get_shm_summary_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return citywide structural health monitoring network summary."""
    from zemin.shm_sensors import get_shm_network_summary

    return get_shm_network_summary(pga_g=pga_g).model_dump()


@app.get("/api/v1/shm/telemetry/{station_id}")
async def get_shm_telemetry_endpoint(
    station_id: str,
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Return detailed real-time waveform telemetry and FFT power spectrum for a station."""
    from zemin.shm_sensors import get_shm_telemetry_detail

    detail = get_shm_telemetry_detail(station_id=station_id, pga_g=pga_g)
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail=f"SHM station '{station_id}' not found in instrumented network",
        )
    return detail.model_dump()


@app.get("/api/v1/geotech/stratigraphy/profile")
async def get_stratigraphy_profile_endpoint(
    lat: float = Query(default=36.202, ge=35.0, le=37.5),
    lon: float = Query(default=36.160, ge=35.0, le=37.5),
) -> dict[str, Any]:
    """Return continuous 3D geotechnical stratigraphy and site resonance period at coordinates."""
    from zemin.stratigraphy import interpolate_subsurface_profile

    try:
        return interpolate_subsurface_profile(lat=lat, lon=lon).model_dump()
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@app.get("/api/v1/geotech/stratigraphy/3d-fence")
async def get_stratigraphy_fence_endpoint() -> dict[str, Any]:
    """Return longitudinal 3D fence profile diagram across the Antakya graben basin."""
    from zemin.stratigraphy import get_fence_diagram_transect

    return get_fence_diagram_transect().model_dump()


@app.get("/api/v1/shelter/optimization")
async def get_shelter_optimization_endpoint(
    pga_g: float = Query(default=1.05, ge=0.0, le=3.0),
) -> dict[str, Any]:
    """Run capacitated multi-criteria emergency shelter allocation algorithm."""
    from zemin.shelter_allocation import solve_shelter_allocation

    return solve_shelter_allocation(pga_g=pga_g).model_dump()



