"""INSARAG / AFAD Urban Search & Rescue (USAR) Incident Commander Board.

Provides real-time operational search and rescue status across Antakya municipal sectors:
- Heavy and Medium USAR squad deployments (AFAD, Zonguldak Miners, JAK, International)
- Live trapped victim acoustic geophone detections and rescue counts
- Thermal aerial drone reconnaissance coverage
- Crane & heavy breaching equipment coordination
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class UsarSquad(BaseModel):
    squad_id: str
    name: str
    organization: str  # "AFAD", "TTK_MINERS", "JANDARMA_JAK", "INSARAG_HEAVY", "NGO"
    personnel_count: int
    k9_dogs_count: int
    equipment_tier: str  # "HEAVY", "MEDIUM", "LIGHT"
    assigned_sector_id: str
    status: str  # "ACTIVE_SEARCH", "EXTRACTION_UNDERWAY", "STANDBY_ROTATION"
    contact_callsign: str


class UsarSectorOperations(BaseModel):
    sector_id: str
    name: str
    coordinates: list[float]  # [lon, lat]
    collapsed_structures: int
    confirmed_acoustic_signals: int
    rescued_alive_count: int
    hospitalized_injuries_count: int
    deceased_recovered_count: int
    drone_thermal_coverage_pct: float
    active_squad_names: list[str]
    cranes_on_site: int
    priority_level: str  # "IMMEDIATE_LIFE_SAFETY", "ACTIVE_BREACHING", "SECONDARY_SEARCH"


def get_usar_incident_board(pga_g: float = 1.05) -> dict[str, Any]:
    """Return live incident commander operational board data."""
    # Scale operational figures realistically by PGA intensity
    scale = max(0.2, min(2.5, pga_g / 1.05))

    sectors: list[UsarSectorOperations] = [
        UsarSectorOperations(
            sector_id="USAR-SEC-1",
            name="Cebrail Mahallesi - Merkez Sektör",
            coordinates=[36.152, 36.208],
            collapsed_structures=int(42 * scale),
            confirmed_acoustic_signals=max(1, int(14 * scale)),
            rescued_alive_count=int(28 * scale),
            hospitalized_injuries_count=int(45 * scale),
            deceased_recovered_count=int(19 * scale),
            drone_thermal_coverage_pct=92.0,
            active_squad_names=[
                "AFAD Ağır Arama-Kurtarma Taburu",
                "TTK Zonguldak Madenciler Birliği",
                "Jandarma Arama Kurtarma (JAK)",
            ],
            cranes_on_site=6,
            priority_level="IMMEDIATE_LIFE_SAFETY",
        ),
        UsarSectorOperations(
            sector_id="USAR-SEC-2",
            name="Emek - Cumhuriyet Caddesi Koridoru",
            coordinates=[36.148, 36.202],
            collapsed_structures=int(34 * scale),
            confirmed_acoustic_signals=max(1, int(9 * scale)),
            rescued_alive_count=int(18 * scale),
            hospitalized_injuries_count=int(32 * scale),
            deceased_recovered_count=int(14 * scale),
            drone_thermal_coverage_pct=85.0,
            active_squad_names=[
                "AKUT Arama Kurtarma Derneği",
                "Fransa INSARAG Ağır Ekip (FR-01)",
            ],
            cranes_on_site=4,
            priority_level="ACTIVE_BREACHING",
        ),
        UsarSectorOperations(
            sector_id="USAR-SEC-3",
            name="Odabaşı - Güzelburç Aksı",
            coordinates=[36.158, 36.228],
            collapsed_structures=int(26 * scale),
            confirmed_acoustic_signals=max(0, int(6 * scale)),
            rescued_alive_count=int(12 * scale),
            hospitalized_injuries_count=int(24 * scale),
            deceased_recovered_count=int(9 * scale),
            drone_thermal_coverage_pct=78.0,
            active_squad_names=[
                "İHH Arama Kurtarma",
                "İspanya UME Ağır İstihkam Ekibi",
            ],
            cranes_on_site=3,
            priority_level="ACTIVE_BREACHING",
        ),
        UsarSectorOperations(
            sector_id="USAR-SEC-4",
            name="Kurtuluş Tarihi Merkez & Habib-i Neccar",
            coordinates=[36.162, 36.204],
            collapsed_structures=int(16 * scale),
            confirmed_acoustic_signals=max(0, int(3 * scale)),
            rescued_alive_count=int(7 * scale),
            hospitalized_injuries_count=int(15 * scale),
            deceased_recovered_count=int(6 * scale),
            drone_thermal_coverage_pct=95.0,
            active_squad_names=[
                "MEB AKUB Gönüllüleri",
                "Hatay Büyükşehir İtfaiye Arama Ekibi",
            ],
            cranes_on_site=2,
            priority_level="SECONDARY_SEARCH",
        ),
    ]

    squads: list[UsarSquad] = [
        UsarSquad(
            squad_id="SQD-01",
            name="TTK Zonguldak Madenciler (Domuzdamı Tahkimat Birliği)",
            organization="TTK_MINERS",
            personnel_count=65,
            k9_dogs_count=0,
            equipment_tier="HEAVY",
            assigned_sector_id="USAR-SEC-1",
            status="EXTRACTION_UNDERWAY",
            contact_callsign="MADEN-KOR-01",
        ),
        UsarSquad(
            squad_id="SQD-02",
            name="AFAD Ankara Ağır Kurtarma Taburu",
            organization="AFAD",
            personnel_count=48,
            k9_dogs_count=4,
            equipment_tier="HEAVY",
            assigned_sector_id="USAR-SEC-1",
            status="ACTIVE_SEARCH",
            contact_callsign="AFAD-HVT-04",
        ),
        UsarSquad(
            squad_id="SQD-03",
            name="Jandarma Arama Kurtarma (JAK)",
            organization="JANDARMA_JAK",
            personnel_count=36,
            k9_dogs_count=6,
            equipment_tier="HEAVY",
            assigned_sector_id="USAR-SEC-2",
            status="ACTIVE_SEARCH",
            contact_callsign="JAK-KARTAL",
        ),
        UsarSquad(
            squad_id="SQD-04",
            name="AKUT Hatay Görev Grubu",
            organization="NGO",
            personnel_count=32,
            k9_dogs_count=2,
            equipment_tier="MEDIUM",
            assigned_sector_id="USAR-SEC-2",
            status="EXTRACTION_UNDERWAY",
            contact_callsign="AKUT-YONETIM",
        ),
        UsarSquad(
            squad_id="SQD-05",
            name="Fransa Sécurité Civile (INSARAG Certified)",
            organization="INSARAG_HEAVY",
            personnel_count=52,
            k9_dogs_count=4,
            equipment_tier="HEAVY",
            assigned_sector_id="USAR-SEC-2",
            status="ACTIVE_SEARCH",
            contact_callsign="RESCUE-FR-01",
        ),
    ]

    total_alive = sum(s.rescued_alive_count for s in sectors)
    total_injuries = sum(s.hospitalized_injuries_count for s in sectors)
    total_signals = sum(s.confirmed_acoustic_signals for s in sectors)
    total_cranes = sum(s.cranes_on_site for s in sectors)
    total_personnel = sum(sq.personnel_count for sq in squads)
    total_k9 = sum(sq.k9_dogs_count for sq in squads)

    return {
        "operation_name": "Antakya Deprem Acil Müdahale ve Enkaz Kurtarma Operasyonu",
        "scenario_pga_g": pga_g,
        "executive_kpis": {
            "total_rescued_alive": total_alive,
            "total_hospitalized_injuries": total_injuries,
            "confirmed_acoustic_pings_pending": total_signals,
            "total_heavy_cranes_deployed": total_cranes,
            "total_field_personnel": total_personnel,
            "total_k9_search_dogs": total_k9,
            "avg_drone_recon_coverage_pct": round(
                sum(s.drone_thermal_coverage_pct for s in sectors) / len(sectors), 1
            ),
        },
        "sectors": [s.model_dump() for s in sectors],
        "squads": [sq.model_dump() for sq in squads],
    }


def get_usar_geojson(pga_g: float = 1.05) -> dict[str, Any]:
    """Return GeoJSON FeatureCollection of USAR command posts and acoustic detection zones."""
    board = get_usar_incident_board(pga_g)
    features: list[dict[str, Any]] = []

    # Sector Command Post Points
    for sec in board["sectors"]:
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": sec["coordinates"],
            },
            "properties": {
                "id": sec["sector_id"],
                "name": sec["name"],
                "type": "SECTOR_HQ",
                "priority": sec["priority_level"],
                "collapsed_structures": sec["collapsed_structures"],
                "acoustic_signals": sec["confirmed_acoustic_signals"],
                "rescued_alive": sec["rescued_alive_count"],
                "cranes": sec["cranes_on_site"],
                "coverage_pct": sec["drone_thermal_coverage_pct"],
                "marker_color": (
                    "#ef4444"
                    if sec["priority_level"] == "IMMEDIATE_LIFE_SAFETY"
                    else "#f59e0b"
                ),
            },
        })

    # Individual Acoustic Geophone Hit Points (Sonar targets for live rescue)
    geophone_locations = [
        {
            "id": "GEO-01",
            "name": "Cebrail Ses Alımı #1",
            "lon": 36.1528,
            "lat": 36.2084,
            "depth_m": 4.2,
            "sector": "Cebrail",
        },
        {
            "id": "GEO-02",
            "name": "Cebrail Ses Alımı #2",
            "lon": 36.1515,
            "lat": 36.2076,
            "depth_m": 2.8,
            "sector": "Cebrail",
        },
        {
            "id": "GEO-03",
            "name": "Emek Koridoru Dinleme #1",
            "lon": 36.1475,
            "lat": 36.2015,
            "depth_m": 3.5,
            "sector": "Emek",
        },
        {
            "id": "GEO-04",
            "name": "Odabaşı Enkaz Dinleme",
            "lon": 36.1576,
            "lat": 36.2275,
            "depth_m": 5.1,
            "sector": "Odabaşı",
        },
    ]

    for geo in geophone_locations:
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [geo["lon"], geo["lat"]],
            },
            "properties": {
                "id": geo["id"],
                "name": geo["name"],
                "type": "ACOUSTIC_SIGNAL",
                "depth_m": geo["depth_m"],
                "sector": geo["sector"],
                "status": "CANLI_SES_TESPITI",
                "marker_color": "#06b6d4",
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }
