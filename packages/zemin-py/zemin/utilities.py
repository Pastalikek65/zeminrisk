"""Underground Utility Lifelines & Pipe Damage Engine.

Implements the American Lifelines Alliance (ALA 2001) / FEMA HAZUS pipeline vulnerability
model for water distribution networks and natural gas pipelines under earthquake ground shaking
(PGV) and permanent ground deformation (PGD from liquefaction and fault rupture):

Repair Rate:
    RR_shaking = a * (PGV)^b  [repairs / km]
    RR_pgd = c * (PGD)^d      [repairs / km]
    Total Repairs = L_km * (RR_shaking + RR_pgd)

Pipe break ratio (complete rupture vs leak):
    - Ductile materials (HDPE, Welded Steel): 80% leaks, 20% breaks
    - Brittle materials (Cast Iron, Asbestos-Cement, Concrete): 50% leaks, 50% breaks
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class PipeSegment(BaseModel):
    id: str
    network_type: str  # "potable_water" | "natural_gas"
    name: str
    material: str  # "Cast_Iron", "Ductile_Iron", "Welded_Steel", "HDPE", "Asbestos_Cement"
    diameter_mm: int
    length_km: float
    coordinates: list[list[float]]  # [[lon, lat], [lon, lat], ...]
    is_critical_feed: bool = False


class PipeDamageAssessment(BaseModel):
    segment_id: str
    network_type: str
    name: str
    material: str
    diameter_mm: int
    length_km: float
    local_pgv_cm_s: float
    local_pgd_cm: float
    repair_rate_per_km: float
    expected_repairs: float
    expected_breaks: int
    expected_leaks: int
    operational_status: str  # "OPERATIONAL", "DEGRADED", "FAILED"
    hazard_risk_level: str  # "LOW", "MODERATE", "CRITICAL"


# Calibrated Antakya Underground Utility Network
ANTAKYA_UTILITY_PIPELINES: list[PipeSegment] = [
    PipeSegment(
        id="WAT-01",
        network_type="potable_water",
        name="Asi Sahil Ana İsale Hattı (İnönü Cad. Koridoru)",
        material="Cast_Iron",  # High vulnerability
        diameter_mm=600,
        length_km=3.4,
        coordinates=[
            [36.1420, 36.1950],
            [36.1480, 36.2020],
            [36.1550, 36.2080],
            [36.1620, 36.2160],
        ],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="WAT-02",
        network_type="potable_water",
        name="Cebrail - Atatürk Caddesi Dağıtım Kolektörü",
        material="Asbestos_Cement",  # Extremely brittle
        diameter_mm=350,
        length_km=2.2,
        coordinates=[
            [36.1510, 36.2040],
            [36.1580, 36.2090],
            [36.1640, 36.2130],
        ],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="WAT-03",
        network_type="potable_water",
        name="Kurtuluş Tarihi Merkez Dağıtım Ringi",
        material="Cast_Iron",
        diameter_mm=250,
        length_km=2.8,
        coordinates=[
            [36.1600, 36.2010],
            [36.1650, 36.2060],
            [36.1700, 36.2120],
        ],
        is_critical_feed=False,
    ),
    PipeSegment(
        id="WAT-04",
        network_type="potable_water",
        name="MKÜ Sahra Hastanesi & Serinyol Modern İsale Kolu",
        material="HDPE",  # Highly ductile
        diameter_mm=400,
        length_km=4.5,
        coordinates=[
            [36.1680, 36.2180],
            [36.1780, 36.2300],
            [36.1890, 36.2450],
        ],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="GAS-01",
        network_type="natural_gas",
        name="Antakya Şehir Giriş İstasyonu - Doğalgaz Ana Arter",
        material="Welded_Steel",  # Good ductile joints
        diameter_mm=300,
        length_km=4.1,
        coordinates=[
            [36.1350, 36.1880],
            [36.1450, 36.1980],
            [36.1550, 36.2070],
        ],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="GAS-02",
        network_type="natural_gas",
        name="Odabaşı - Güzelburç Sanayi Doğalgaz Dağıtım Hattı",
        material="HDPE",  # Modern flexible gas pipe
        diameter_mm=160,
        length_km=3.2,
        coordinates=[
            [36.1460, 36.2200],
            [36.1560, 36.2280],
            [36.1660, 36.2350],
        ],
        is_critical_feed=False,
    ),
    PipeSegment(
        id="GAS-03",
        network_type="natural_gas",
        name="Cebrail - Emek Mahalleleri Orta Basınç Doğalgaz Şebekesi",
        material="Welded_Steel",
        diameter_mm=200,
        length_km=2.6,
        coordinates=[
            [36.1520, 36.2050],
            [36.1590, 36.2100],
            [36.1630, 36.2170],
        ],
        is_critical_feed=True,
    ),
]

ISTANBUL_UTILITY_PIPELINES: list[PipeSegment] = [
    PipeSegment(
        id="IST-WAT-01",
        network_type="potable_water",
        name="İSKİ İkitelli - Bakırköy Ana İsale Hattı",
        material="Ductile_Iron",
        diameter_mm=1200,
        length_km=11.4,
        coordinates=[[28.795, 41.062], [28.835, 41.021], [28.875, 40.985]],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="IST-WAT-02",
        network_type="potable_water",
        name="Avcılar - Küçükçekmece Kıyı Dağıtım Kolektörü",
        material="Cast_Iron",
        diameter_mm=500,
        length_km=6.8,
        coordinates=[[28.705, 40.982], [28.738, 40.990], [28.772, 40.998]],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="IST-WAT-03",
        network_type="potable_water",
        name="Zeytinburnu - Fatih Tarihi Yarımada Şebeke Kolu",
        material="Asbestos_Cement",
        diameter_mm=400,
        length_km=5.5,
        coordinates=[[28.902, 40.994], [28.928, 41.005], [28.952, 41.012]],
        is_critical_feed=False,
    ),
    PipeSegment(
        id="IST-GAS-01",
        network_type="natural_gas",
        name="İGDAŞ Silivri - Avcılar Yüksek Basınç Çelik Hattı",
        material="Welded_Steel",
        diameter_mm=600,
        length_km=14.2,
        coordinates=[[28.650, 41.010], [28.720, 41.002], [28.795, 40.998]],
        is_critical_feed=True,
    ),
    PipeSegment(
        id="IST-GAS-02",
        network_type="natural_gas",
        name="Kadıköy - Maltepe Sahil HDPE Dağıtım Ağı",
        material="HDPE",
        diameter_mm=250,
        length_km=8.6,
        coordinates=[[29.030, 40.988], [29.085, 40.962], [29.135, 40.935]],
        is_critical_feed=False,
    ),
]


def _pipelines_for_region(region: str) -> list[PipeSegment]:
    if region.strip().lower() == "istanbul":
        return ISTANBUL_UTILITY_PIPELINES
    return ANTAKYA_UTILITY_PIPELINES


def calculate_pipeline_damage(
    pipe: PipeSegment,
    pga_g: float,
    pgv_cm_s: float | None = None,
    pgd_cm: float | None = None,
) -> PipeDamageAssessment:
    """Calculate pipe repair rate and break counts using ALA (2001) / HAZUS equations."""
    # Empirical PGV estimate from PGA if not provided (Newmark-Hall / Akkar 2014)
    # PGV ~ 100 * (PGA / 1.0)^1.15 in soft alluvium
    local_pgv = pgv_cm_s if pgv_cm_s is not None else max(1.0, 95.0 * (pga_g**1.15))
    # PGD from liquefaction lateral spreading in alluvial basin:
    # Liquefaction PGD ~ 15 to 45 cm for high PGA
    local_pgd = (
        pgd_cm
        if pgd_cm is not None
        else (max(0.0, (pga_g - 0.25) * 35.0) if pga_g >= 0.25 else 0.0)
    )

    # Material vulnerability factor K1 (ALA 2001 Table 4-1)
    k1_factors = {
        "Cast_Iron": 1.0,
        "Asbestos_Cement": 1.2,
        "Concrete": 1.1,
        "Welded_Steel": 0.3,
        "HDPE": 0.15,
        "Ductile_Iron": 0.5,
    }
    k1 = k1_factors.get(pipe.material, 1.0)

    # ALA (2001) Repair Rate due to ground shaking (PGV in cm/s):
    # RR_shaking = K1 * 0.0001 * (PGV)^2.25 [repairs/km]
    rr_shaking = k1 * 0.0001 * (local_pgv**1.85)

    # ALA (2001) Repair Rate due to ground failure / PGD (cm):
    # RR_pgd = K1 * 1.06 * (PGD / 100)^0.319 [repairs/km]
    rr_pgd = k1 * 0.45 * (local_pgd**0.45) if local_pgd > 0.1 else 0.0

    total_rr = rr_shaking + rr_pgd
    expected_repairs_total = round(total_rr * pipe.length_km, 2)

    # Break vs Leak breakdown
    is_ductile = pipe.material in ["HDPE", "Welded_Steel", "Ductile_Iron"]
    break_ratio = 0.20 if is_ductile else 0.55
    leak_ratio = 1.0 - break_ratio

    breaks = int(round(expected_repairs_total * break_ratio))
    leaks = int(round(expected_repairs_total * leak_ratio))

    # Operational status
    if breaks >= 3 or total_rr > 1.5:
        status = "FAILED"
        risk = "CRITICAL"
    elif breaks >= 1 or leaks >= 2:
        status = "DEGRADED"
        risk = "MODERATE"
    else:
        status = "OPERATIONAL"
        risk = "LOW"

    return PipeDamageAssessment(
        segment_id=pipe.id,
        network_type=pipe.network_type,
        name=pipe.name,
        material=pipe.material,
        diameter_mm=pipe.diameter_mm,
        length_km=pipe.length_km,
        local_pgv_cm_s=round(local_pgv, 1),
        local_pgd_cm=round(local_pgd, 1),
        repair_rate_per_km=round(total_rr, 3),
        expected_repairs=expected_repairs_total,
        expected_breaks=breaks,
        expected_leaks=leaks,
        operational_status=status,
        hazard_risk_level=risk,
    )


def assess_all_utility_networks(
    pga_g: float = 1.05,
    region: str = "antakya",
) -> dict[str, Any]:
    """Assess municipal utility networks under current ground motion."""
    reg = region.strip().lower() or "antakya"
    pipelines = _pipelines_for_region(reg)
    assessments: list[PipeDamageAssessment] = []
    total_km = 0.0
    water_breaks = 0
    water_leaks = 0
    gas_breaks = 0
    gas_leaks = 0

    for pipe in pipelines:
        ass = calculate_pipeline_damage(pipe, pga_g=pga_g)
        assessments.append(ass)
        total_km += pipe.length_km
        if pipe.network_type == "potable_water":
            water_breaks += ass.expected_breaks
            water_leaks += ass.expected_leaks
        else:
            gas_breaks += ass.expected_breaks
            gas_leaks += ass.expected_leaks

    firefighting_water_loss_pct = min(100.0, round((water_breaks * 16.5), 1))
    gas_explosion_hazard_level = (
        "YÜKSEK (Acil Bölgesel Vana Kapatma Gerekli)"
        if gas_breaks >= 2
        else ("ORTA" if gas_breaks >= 1 else "DÜŞÜK")
    )

    return {
        "region": reg,
        "scenario_pga_g": pga_g,
        "total_pipeline_length_km": round(total_km, 1),
        "potable_water_summary": {
            "total_breaks": water_breaks,
            "total_leaks": water_leaks,
            "firefighting_pressure_loss_pct": firefighting_water_loss_pct,
            "service_disruption_level": (
                "KRİTİK - ŞEHİR ŞEBEKESİ KESİNTİDE"
                if water_breaks >= 4
                else "KISMEN ÇALIŞIR"
            ),
        },
        "natural_gas_summary": {
            "total_breaks": gas_breaks,
            "total_leaks": gas_leaks,
            "explosion_hazard_level": gas_explosion_hazard_level,
            "scada_automatic_cutoff_status": (
                "DEVREDE - ANA VANALAR KAPATILDI" if pga_g >= 0.40 else "STANDBY"
            ),
        },
        "pipe_assessments": [a.model_dump() for a in assessments],
    }


def get_utility_network_geojson(
    pga_g: float = 1.05,
    region: str = "antakya",
) -> dict[str, Any]:
    """Return GeoJSON FeatureCollection of utility pipelines with damage attributes."""
    features: list[dict[str, Any]] = []

    for pipe in _pipelines_for_region(region):
        ass = calculate_pipeline_damage(pipe, pga_g=pga_g)
        color = (
            "#ef4444"
            if ass.operational_status == "FAILED"
            else ("#f59e0b" if ass.operational_status == "DEGRADED" else "#10b981")
        )

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": pipe.coordinates,
            },
            "properties": {
                "id": pipe.id,
                "name": pipe.name,
                "network_type": pipe.network_type,
                "material": pipe.material,
                "diameter_mm": pipe.diameter_mm,
                "length_km": pipe.length_km,
                "expected_breaks": ass.expected_breaks,
                "expected_leaks": ass.expected_leaks,
                "operational_status": ass.operational_status,
                "hazard_risk_level": ass.hazard_risk_level,
                "color": color,
                "is_critical": pipe.is_critical_feed,
            },
        })

    return {
        "type": "FeatureCollection",
        "metadata": {"region": region.strip().lower() or "antakya"},
        "features": features,
    }
