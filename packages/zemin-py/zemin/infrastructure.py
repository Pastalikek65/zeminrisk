"""Critical Municipal Infrastructure and Lifelines Service.

Maintains geocoded inventories of emergency hospitals, fire departments,
Asi river bridges, and disaster assembly centers in Antakya / Hatay,
evaluating live operational status under earthquake shaking.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from zemin.site_characterization import REAL_DATA_DIR


class CriticalFacility(BaseModel):
    id: str
    name: str
    facility_type: Literal["hospital", "fire_station", "bridge", "shelter", "crisis_center"]
    lat: float
    lon: float
    capacity: int = Field(description="Beds, vehicles, or displaced persons capacity")
    seismic_design_code: str = Field(description="e.g. 2018-TBDY, 2007-DBYBHY, Pre-1999")
    has_seismic_isolation: bool = False
    vulnerability_index: float = Field(ge=0.0, le=1.0)
    pga_damage_threshold_g: float = Field(description="PGA at which operational disruption starts")


CRITICAL_FACILITIES: list[CriticalFacility] = [
    CriticalFacility(
        id="FAC-HOSP-01",
        name="Hatay Eğitim ve Araştırma Sahra & Ek Hizmet Hastanesi",
        facility_type="hospital",
        lat=36.2165,
        lon=36.1428,
        capacity=450,
        seismic_design_code="2018-TBDY",
        has_seismic_isolation=True,
        vulnerability_index=0.15,
        pga_damage_threshold_g=1.20,
    ),
    CriticalFacility(
        id="FAC-HOSP-02",
        name="Mustafa Kemal Üniversitesi Sağlık ve Uygulama Hastanesi",
        facility_type="hospital",
        lat=36.3260,
        lon=36.1950,
        capacity=600,
        seismic_design_code="2007-DBYBHY",
        has_seismic_isolation=False,
        vulnerability_index=0.45,
        pga_damage_threshold_g=0.75,
    ),
    CriticalFacility(
        id="FAC-HOSP-03",
        name="Antakya Devlet Hastanesi Tarihi Merkez Poliklinikleri",
        facility_type="hospital",
        lat=36.2080,
        lon=36.1610,
        capacity=120,
        seismic_design_code="Pre-1999",
        has_seismic_isolation=False,
        vulnerability_index=0.85,
        pga_damage_threshold_g=0.40,
    ),
    CriticalFacility(
        id="FAC-FIRE-01",
        name="Hatay İtfaiye Daire Başkanlığı Ana İstasyonu",
        facility_type="fire_station",
        lat=36.2120,
        lon=36.1520,
        capacity=18,
        seismic_design_code="2007-DBYBHY",
        has_seismic_isolation=False,
        vulnerability_index=0.35,
        pga_damage_threshold_g=0.80,
    ),
    CriticalFacility(
        id="FAC-FIRE-02",
        name="Sümerler İtfaiye Müfreze İstasyonu",
        facility_type="fire_station",
        lat=36.1950,
        lon=36.1490,
        capacity=8,
        seismic_design_code="Pre-1999",
        has_seismic_isolation=False,
        vulnerability_index=0.65,
        pga_damage_threshold_g=0.55,
    ),
    CriticalFacility(
        id="FAC-CRISIS-01",
        name="AFAD Hatay İl Afet ve Acil Durum Yönetim Merkezi",
        facility_type="crisis_center",
        lat=36.2250,
        lon=36.1680,
        capacity=200,
        seismic_design_code="2018-TBDY",
        has_seismic_isolation=True,
        vulnerability_index=0.10,
        pga_damage_threshold_g=1.40,
    ),
    CriticalFacility(
        id="FAC-CRISIS-02",
        name="Türk Kızılay Hatay Bölge Afet Lojistik Deposu",
        facility_type="crisis_center",
        lat=36.2350,
        lon=36.1750,
        capacity=1500,
        seismic_design_code="2007-DBYBHY",
        has_seismic_isolation=False,
        vulnerability_index=0.30,
        pga_damage_threshold_g=0.90,
    ),
    CriticalFacility(
        id="FAC-BRG-01",
        name="Asi Nehri Cumhuriyet Ana Ulaşım Köprüsü",
        facility_type="bridge",
        lat=36.2045,
        lon=36.1592,
        capacity=4,  # Lanes
        seismic_design_code="2007-DBYBHY",
        has_seismic_isolation=False,
        vulnerability_index=0.55,
        pga_damage_threshold_g=0.70,
    ),
    CriticalFacility(
        id="FAC-BRG-02",
        name="Tarihi Antakya Taş Köprü Aksı",
        facility_type="bridge",
        lat=36.2020,
        lon=36.1605,
        capacity=2,
        seismic_design_code="Pre-1999",
        has_seismic_isolation=False,
        vulnerability_index=0.80,
        pga_damage_threshold_g=0.45,
    ),
    CriticalFacility(
        id="FAC-BRG-03",
        name="Kanatlı Viyadük ve Köprü Geçişi",
        facility_type="bridge",
        lat=36.1985,
        lon=36.1565,
        capacity=4,
        seismic_design_code="2007-DBYBHY",
        has_seismic_isolation=False,
        vulnerability_index=0.40,
        pga_damage_threshold_g=0.85,
    ),
    CriticalFacility(
        id="FAC-SHELTER-01",
        name="Atatürk Parkı Acil Toplanma ve Sahra Çadır Alanı",
        facility_type="shelter",
        lat=36.2005,
        lon=36.1550,
        capacity=8500,
        seismic_design_code="Açık Alan / Tahsisli",
        has_seismic_isolation=False,
        vulnerability_index=0.05,
        pga_damage_threshold_g=2.50,
    ),
    CriticalFacility(
        id="FAC-SHELTER-02",
        name="Antakya Fuar ve Şenlik Alanı Konteyner Kenti",
        facility_type="shelter",
        lat=36.2280,
        lon=36.1620,
        capacity=14000,
        seismic_design_code="Altyapılı Konteyner Alanı",
        has_seismic_isolation=False,
        vulnerability_index=0.10,
        pga_damage_threshold_g=2.20,
    ),
]


def _dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    kx = 111_320.0 * max(0.2, math.cos(math.radians(lat1)))
    ky = 110_574.0
    return math.hypot((lon2 - lon1) * kx, (lat2 - lat1) * ky)


def _load_osm_facilities_for_region(
    region: str,
    existing: list[CriticalFacility] | None = None,
    data_dir: Path | None = None,
) -> list[CriticalFacility]:
    parquet_path = (data_dir or REAL_DATA_DIR) / f"{region.lower()}_facilities_osm.parquet"
    if not parquet_path.exists():
        return []

    import geopandas as gpd

    gdf = gpd.read_parquet(parquet_path)
    loaded: list[CriticalFacility] = []
    anchors = list(existing or [])
    valid_types: dict[
        str, Literal["hospital", "fire_station", "bridge", "shelter", "crisis_center"]
    ] = {
        "hospital": "hospital",
        "fire_station": "fire_station",
        "bridge": "bridge",
        "shelter": "shelter",
        "crisis_center": "crisis_center",
    }

    for row in gdf.itertuples():
        ftype_raw = str(getattr(row, "facility_type", "shelter"))
        ftype = valid_types.get(ftype_raw, "shelter")
        lat = float(getattr(row, "lat", 0.0))
        lon = float(getattr(row, "lon", 0.0))
        if any(
            _dist_m(lat, lon, a.lat, a.lon) < 150.0 and a.facility_type == ftype
            for a in anchors
        ):
            continue
        is_iso = bool(getattr(row, "has_seismic_isolation", False))
        vuln = 0.15 if is_iso else (0.10 if ftype == "shelter" else 0.55)
        fac = CriticalFacility(
            id=str(getattr(row, "id", f"OSM_FAC_{len(loaded)}")),
            name=str(getattr(row, "name", "Kritik Tesis")),
            facility_type=ftype,
            lat=lat,
            lon=lon,
            capacity=int(getattr(row, "capacity", 200)),
            seismic_design_code=str(getattr(row, "seismic_design_code", "DBYBHY-2007")),
            has_seismic_isolation=is_iso,
            vulnerability_index=vuln,
            pga_damage_threshold_g=float(getattr(row, "pga_damage_threshold_g", 0.70)),
        )
        loaded.append(fac)
        anchors.append(fac)
    return loaded


CRITICAL_FACILITIES.extend(_load_osm_facilities_for_region("antakya", existing=CRITICAL_FACILITIES))
ISTANBUL_CRITICAL_FACILITIES: list[CriticalFacility] = _load_osm_facilities_for_region("istanbul")


def evaluate_facility_status(
    facility: CriticalFacility, current_pga_g: float
) -> tuple[str, str, float]:
    """Evaluate operational status, damage grade, and disruption probability."""
    ratio = current_pga_g / facility.pga_damage_threshold_g
    if ratio < 0.70:
        return "Operasyonel", "status-online", round(ratio * 0.2, 2)
    elif ratio < 1.15:
        prob = min(0.85, 0.2 + (ratio - 0.70) * 1.5)
        return "Kısmi Hasarlı / Kesintili", "status-warning", round(prob, 2)
    else:
        prob = min(0.99, 0.85 + (ratio - 1.15) * 0.4)
        return "Kritik Hasar / Devre Dışı", "status-critical", round(prob, 2)


def get_critical_infrastructure_geojson(
    current_pga_g: float = 1.05,
    region: str = "antakya",
) -> dict[str, Any]:
    """Return critical infrastructure as GeoJSON FeatureCollection with live status."""
    facilities = (
        ISTANBUL_CRITICAL_FACILITIES
        if region.lower().strip() == "istanbul" and ISTANBUL_CRITICAL_FACILITIES
        else CRITICAL_FACILITIES
    )
    features = []
    for fac in facilities:
        status_label, badge_class, disruption_prob = evaluate_facility_status(fac, current_pga_g)
        features.append(
            {
                "type": "Feature",
                "id": fac.id,
                "geometry": {
                    "type": "Point",
                    "coordinates": [fac.lon, fac.lat],
                },
                "properties": {
                    "facility_id": fac.id,
                    "name": fac.name,
                    "facility_type": fac.facility_type,
                    "capacity": fac.capacity,
                    "seismic_design_code": fac.seismic_design_code,
                    "has_seismic_isolation": fac.has_seismic_isolation,
                    "vulnerability_index": fac.vulnerability_index,
                    "pga_damage_threshold_g": fac.pga_damage_threshold_g,
                    "current_pga_g": current_pga_g,
                    "status_label": status_label,
                    "badge_class": badge_class,
                    "disruption_probability": disruption_prob,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "metadata": {
            "total_facilities": len(facilities),
            "current_scenario_pga_g": current_pga_g,
            "region": region.lower().strip(),
        },
        "features": features,
    }
