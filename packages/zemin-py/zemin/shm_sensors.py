"""Structural Health Monitoring (SHM) & IoT Accelerometer Network Engine.

Simulates real-time structural sensor telemetry across instrumented critical infrastructure:
- Modal frequency shift identification (f0 baseline -> f1 post-earthquake)
- Structural stiffness degradation: K_post / K_pre = (f1 / f0)^2
- Peak Floor Acceleration (PFA) and roof amplification factor
- Maximum Inter-Story Drift Ratio (IDR %) from spectral displacement
- Automated TBDY-2018 / ATC-20 rapid safety tagging:
    GREEN (Safe / Occupiable)
    YELLOW (Restricted Use / Moderate Damage)
    RED (Unsafe / Heavy Damage / Evacuate)
- Real-time acceleration waveforms and FFT power spectral density (PSD)
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, Field


class ShmStation(BaseModel):
    station_id: str
    name: str
    structure_type: str
    floors: int
    coordinates: list[float] = Field(..., description="[lon, lat]")
    sensor_model: str
    baseline_frequency_hz: float
    current_frequency_hz: float
    frequency_drop_pct: float
    stiffness_retention_pct: float
    ground_pga_g: float
    roof_pfa_g: float
    roof_amplification_factor: float
    max_idr_pct: float
    safety_tag: Literal["GREEN_TAG", "YELLOW_TAG", "RED_TAG"]
    status_tr: str
    requires_evacuation: bool
    last_telemetry_timestamp: str


class ShmWaveformSample(BaseModel):
    time_sec: float
    ground_acc_g: float
    roof_acc_g: float


class ShmFftPoint(BaseModel):
    frequency_hz: float
    baseline_psd: float
    current_psd: float


class ShmTelemetryDetail(BaseModel):
    station: ShmStation
    waveform: list[ShmWaveformSample]
    fft_spectrum: list[ShmFftPoint]
    engineering_notes: list[str]


class ShmNetworkSummary(BaseModel):
    total_instrumented_structures: int
    green_tag_count: int
    yellow_tag_count: int
    red_tag_count: int
    avg_frequency_drop_pct: float
    highest_pfa_station: str
    highest_pfa_value_g: float
    network_health_pct: float


def _compute_shm_station(
    station_id: str,
    name: str,
    structure_type: str,
    floors: int,
    lon: float,
    lat: float,
    sensor_model: str,
    f0: float,
    pga_g: float,
) -> ShmStation:
    """Compute physical response and safety tag for an instrumented structure."""
    effective_pga = max(0.02, pga_g)
    is_isolated = "İzolatör" in name or "Sismik İzolatör" in structure_type
    is_bridge = "Köprü" in name or "Köprüsü" in name

    # 1. Structural degradation and frequency shift based on typology
    if is_isolated:
        # Base isolators protect superstructure from inelastic degradation
        damage_factor = min(0.12, 0.06 * math.pow(effective_pga / 1.0, 1.2))
        amplification = 0.45 + 0.12 * min(1.0, effective_pga)
    elif is_bridge:
        damage_factor = min(0.55, 0.32 * math.pow(effective_pga / 0.85, 1.3))
        amplification = 1.05 + 0.15 * min(1.0, effective_pga)
    else:
        damage_factor = min(0.68, 0.38 * math.pow(effective_pga / 0.85, 1.3))
        amplification = 1.18 + 0.07 * min(floors, 12)

    f1 = f0 * math.sqrt(max(0.20, 1.0 - damage_factor))
    f_drop_pct = round(((f0 - f1) / f0) * 100.0, 1)
    stiffness_pct = round(math.pow(f1 / f0, 2.0) * 100.0, 1)
    roof_pfa = round(effective_pga * amplification, 3)

    # 2. TBDY-2018 Design Spectrum Displacement Formulation (with spectral plateau)
    # Characteristic periods for soft basin soil (ZD/ZE): TA = 0.15s, TB = 0.40s, TL = 6.0s
    t_a, t_b, t_l = 0.15, 0.40, 6.0
    t_curr = 1.0 / max(0.1, f1)

    if t_curr < t_a:
        sa_norm = 1.0 + 1.5 * (t_curr / t_a)
    elif t_curr <= t_b:
        sa_norm = 2.5
    elif t_curr <= t_l:
        sa_norm = 2.5 * (t_b / t_curr)
    else:
        sa_norm = 2.5 * (t_b * t_l) / (t_curr * t_curr)

    sa_g = effective_pga * sa_norm
    # Spectral displacement Sd = (T^2 / (4*pi^2)) * Sa * g
    sd_m = (math.pow(t_curr, 2.0) / (4.0 * math.pow(math.pi, 2.0))) * (sa_g * 9.81)

    # 3. Maximum Inter-Story Drift Ratio (IDR %) estimation
    if is_isolated:
        # In base-isolated buildings, ~90% of displacement occurs at isolation plane
        superstructure_drift_m = sd_m * 0.10
        total_height_m = floors * 3.2
        idr_pct = round(max(0.04, min(0.38, (superstructure_drift_m / total_height_m) * 100.0)), 2)
    elif is_bridge:
        idr_pct = round(max(0.05, min(2.5, (sd_m * 0.25 / 6.5) * 100.0)), 2)
    else:
        interstory_drift_m = (sd_m / floors) * 1.25
        idr_pct = round(max(0.06, min(3.2, (interstory_drift_m / 3.2) * 100.0)), 2)

    # 4. TBDY-2018 / ATC-20 Post-Earthquake Rapid Safety Tagging
    if is_isolated and idr_pct < 0.50:
        safety_tag: Literal["GREEN_TAG", "YELLOW_TAG", "RED_TAG"] = "GREEN_TAG"
        status_tr = "GÜVENLİ (İzolatör Korumalı - Sıfır Yapısal Hasar)"
        requires_evacuation = False
    elif idr_pct < 0.50 and f_drop_pct < 18.0:
        safety_tag = "GREEN_TAG"
        status_tr = "GÜVENLİ (Yeşil Etiket - Hasarsız / Hemen Kullanılabilir)"
        requires_evacuation = False
    elif idr_pct < 1.25 and f_drop_pct < 35.0:
        safety_tag = "YELLOW_TAG"
        status_tr = "SINIRLI GİRİŞ (Sarı Etiket - Belirgin Çatlaklar / Tahkik Gerekli)"
        requires_evacuation = False
    else:
        safety_tag = "RED_TAG"
        status_tr = "ACİL BOŞALT (Kırmızı Etiket - Ağır Hasar / Göçme Riski)"
        requires_evacuation = True

    return ShmStation(
        station_id=station_id,
        name=name,
        structure_type=structure_type,
        floors=floors,
        coordinates=[lon, lat],
        sensor_model=sensor_model,
        baseline_frequency_hz=round(f0, 2),
        current_frequency_hz=round(f1, 2),
        frequency_drop_pct=f_drop_pct,
        stiffness_retention_pct=stiffness_pct,
        ground_pga_g=round(effective_pga, 3),
        roof_pfa_g=roof_pfa,
        roof_amplification_factor=round(amplification, 2),
        max_idr_pct=idr_pct,
        safety_tag=safety_tag,
        status_tr=status_tr,
        requires_evacuation=requires_evacuation,
        last_telemetry_timestamp="2026-11-06T09:30:00Z",
    )


RAW_SHM_STATIONS: list[dict[str, Any]] = [
    {
        "station_id": "SHM-01",
        "name": "MKÜ Araştırma ve Uygulama Hastanesi (Sismik İzolatörlü Blok)",
        "structure_type": "Kurşun Çekirdekli Kauçuk İzolatörlü (LRB) Betonarme Karkas",
        "floors": 8,
        "lon": 36.185,
        "lat": 36.326,
        "sensor_model": "Syscom MR3003C Triaxial 24-bit MEMS",
        "f0": 0.45,
    },
    {
        "station_id": "SHM-02",
        "name": "Antakya Yeni Devlet Hastanesi (Ana Acil Servis)",
        "structure_type": "Betonarme Perdeli-Çerçeveli Sistem",
        "floors": 6,
        "lon": 36.142,
        "lat": 36.216,
        "sensor_model": "Güralp 5TDE Strong Motion Accelerograph",
        "f0": 1.25,
    },
    {
        "station_id": "SHM-03",
        "name": "Hatay Valiliği Afet Kriz Koordinasyon Merkezi",
        "structure_type": "Çelik Çaprazlı Çerçeve (CBF)",
        "floors": 4,
        "lon": 36.160,
        "lat": 36.205,
        "sensor_model": "Kinemetrics EpiSensor Triaxial ES-T",
        "f0": 1.80,
    },
    {
        "station_id": "SHM-04",
        "name": "Tarihi Roma Taş Köprüsü (Asi Nehri Geçişi)",
        "structure_type": "Tarihi Kesme Taş Kemer Köprü",
        "floors": 1,
        "lon": 36.159,
        "lat": 36.202,
        "sensor_model": "GeoSIG AC-73 Force Balance Accelerometer",
        "f0": 3.40,
    },
    {
        "station_id": "SHM-05",
        "name": "Hatay Stadyumu & Spor Kompleksi Çatısı",
        "structure_type": "Uzay Kafes Çelik Taşıyıcı Sistem",
        "floors": 3,
        "lon": 36.172,
        "lat": 36.248,
        "sensor_model": "Syscom ROCK 3-Channel Wireless",
        "f0": 0.85,
    },
    {
        "station_id": "SHM-06",
        "name": "Cebrail Konut Kuleleri (A Blok)",
        "structure_type": "Yüksek Katlı Betonarme Çerçeve (2002 Öncesi)",
        "floors": 12,
        "lon": 36.153,
        "lat": 36.209,
        "sensor_model": "Kinemetrics Basalt 24-bit Recorder",
        "f0": 0.72,
    },
    {
        "station_id": "SHM-07",
        "name": "Antakya Merkez Su Deposu & Pompa Kulesi",
        "structure_type": "Silindirik Betonarme Sıvı Deposu",
        "floors": 2,
        "lon": 36.166,
        "lat": 36.195,
        "sensor_model": "Güralp Minimus 32-bit Digitizer",
        "f0": 2.60,
    },
    {
        "station_id": "SHM-08",
        "name": "Habib-i Neccar Kültür ve Araştırma Merkezi",
        "structure_type": "Karma Yığma Taş ve Betonarme Takviyeli",
        "floors": 3,
        "lon": 36.163,
        "lat": 36.204,
        "sensor_model": "GeoSIG GMSplus Seismic Recorder",
        "f0": 2.10,
    },
]

ISTANBUL_SHM_STATIONS: list[dict[str, Any]] = [
    {
        "station_id": "IST-SHM-01",
        "name": "15 Temmuz Şehitler Köprüsü (Asma Köprü Kule & Tabliye)",
        "structure_type": "Çelik Asma Köprü",
        "floors": 1,
        "lon": 29.034,
        "lat": 41.045,
        "sensor_model": "Kinemetrics EpiSensor Optical Array",
        "f0": 0.22,
    },
    {
        "station_id": "IST-SHM-02",
        "name": "Bakırköy Dr. Sadi Konuk Hastanesi (Sismik İzolatörlü Blok)",
        "structure_type": "Kurşun Çekirdekli Kauçuk İzolatörlü (LRB) Betonarme",
        "floors": 9,
        "lon": 28.864,
        "lat": 40.994,
        "sensor_model": "Syscom MR3003C Triaxial 24-bit",
        "f0": 0.42,
    },
    {
        "station_id": "IST-SHM-03",
        "name": "Zeytinburnu Kıyı Konut Kuleleri (1999 Öncesi RC)",
        "structure_type": "Yüksek Katlı Betonarme Çerçeve",
        "floors": 14,
        "lon": 28.901,
        "lat": 40.988,
        "sensor_model": "Güralp 5TDE Accelerograph",
        "f0": 0.65,
    },
    {
        "station_id": "IST-SHM-04",
        "name": "Avcılar Sahil E-5 Viyadük & Geçiş Köprüsü",
        "structure_type": "Öngerilmeli Betonarme Viyadük",
        "floors": 1,
        "lon": 28.724,
        "lat": 40.982,
        "sensor_model": "GeoSIG AC-73 Structural Array",
        "f0": 1.45,
    },
    {
        "station_id": "IST-SHM-05",
        "name": "Marmaray Yenikapı Transfer İstasyonu Kabuğu",
        "structure_type": "Derin Diyafram Duvar & Çelik Çatı",
        "floors": 3,
        "lon": 28.952,
        "lat": 41.005,
        "sensor_model": "Kinemetrics Basalt 24-bit",
        "f0": 1.90,
    },
]


def _shm_specs_for_region(region: str) -> list[dict[str, Any]]:
    key = region.strip().lower()
    if key == "istanbul":
        return ISTANBUL_SHM_STATIONS
    if key == "all":
        return [*RAW_SHM_STATIONS, *ISTANBUL_SHM_STATIONS]
    return RAW_SHM_STATIONS


def get_shm_stations(pga_g: float = 1.05, region: str = "antakya") -> list[ShmStation]:
    """Return instrumented SHM stations with live computed states for a target region."""
    return [
        _compute_shm_station(
            station_id=raw["station_id"],
            name=raw["name"],
            structure_type=raw["structure_type"],
            floors=raw["floors"],
            lon=raw["lon"],
            lat=raw["lat"],
            sensor_model=raw["sensor_model"],
            f0=raw["f0"],
            pga_g=pga_g,
        )
        for raw in _shm_specs_for_region(region)
    ]


def get_shm_network_summary(pga_g: float = 1.05, region: str = "antakya") -> ShmNetworkSummary:
    """Return citywide structural health monitoring telemetry summary."""
    stations = get_shm_stations(pga_g, region=region)
    green = sum(1 for s in stations if s.safety_tag == "GREEN_TAG")
    yellow = sum(1 for s in stations if s.safety_tag == "YELLOW_TAG")
    red = sum(1 for s in stations if s.safety_tag == "RED_TAG")
    avg_drop = sum(s.frequency_drop_pct for s in stations) / max(1, len(stations))

    highest = max(stations, key=lambda s: s.roof_pfa_g)

    return ShmNetworkSummary(
        total_instrumented_structures=len(stations),
        green_tag_count=green,
        yellow_tag_count=yellow,
        red_tag_count=red,
        avg_frequency_drop_pct=round(avg_drop, 1),
        highest_pfa_station=highest.name,
        highest_pfa_value_g=highest.roof_pfa_g,
        network_health_pct=round((green * 100.0 + yellow * 50.0) / max(1, len(stations)), 1),
    )


def get_shm_telemetry_detail(
    station_id: str, pga_g: float = 1.05, region: str = "all"
) -> ShmTelemetryDetail | None:
    """Generate time-series acceleration records and FFT power spectrum for a station."""
    stations = get_shm_stations(pga_g, region=region)
    station = next((s for s in stations if s.station_id == station_id), None)
    if station is None:
        return None

    waveform: list[ShmWaveformSample] = []
    duration_sec = 40.0
    num_samples = 100
    pga = station.ground_pga_g
    pfa = station.roof_pfa_g
    f_res = station.current_frequency_hz

    for i in range(num_samples):
        t = (i / (num_samples - 1)) * duration_sec
        envelope = math.pow(t / 10.0, 1.8) * math.exp(-0.28 * t) if t > 0 else 0.0
        ground = pga * envelope * (
            0.65 * math.sin(2.0 * math.pi * 1.5 * t)
            + 0.35 * math.sin(2.0 * math.pi * 3.2 * t + 0.4)
            + 0.15 * math.sin(2.0 * math.pi * 0.7 * t + 1.1)
        )
        phase_lag = 0.5 * math.pi
        roof = pfa * envelope * (
            0.85 * math.sin(2.0 * math.pi * f_res * t - phase_lag)
            + 0.25 * math.sin(2.0 * math.pi * 2.8 * f_res * t)
        )
        waveform.append(
            ShmWaveformSample(
                time_sec=round(t, 2),
                ground_acc_g=round(ground, 4),
                roof_acc_g=round(roof, 4),
            )
        )

    fft_spectrum: list[ShmFftPoint] = []
    f0 = station.baseline_frequency_hz
    f1 = station.current_frequency_hz
    freq_steps = 60
    max_freq = 6.0

    for i in range(freq_steps):
        f = (i / (freq_steps - 1)) * max_freq
        damping = 0.05
        term_f0 = math.pow(1.0 - math.pow(f / max(0.1, f0), 2.0), 2.0)
        term_f0_damp = math.pow(2.0 * damping * (f / max(0.1, f0)), 2.0)
        psd_baseline = 1.0 / (term_f0 + term_f0_damp)

        term_f1 = math.pow(1.0 - math.pow(f / max(0.1, f1), 2.0), 2.0)
        term_f1_damp = math.pow(2.0 * (damping * 1.8) * (f / max(0.1, f1)), 2.0)
        psd_current = 0.85 / (term_f1 + term_f1_damp)

        fft_spectrum.append(
            ShmFftPoint(
                frequency_hz=round(f, 2),
                baseline_psd=round(min(50.0, psd_baseline), 2),
                current_psd=round(min(50.0, psd_current), 2),
            )
        )

    notes = [
        f"Sensör Verisi: {station.sensor_model} üç-eksenli MEMS ivmeölçer.",
        (
            f"Doğal Frekans Kayması: İlk mod {station.baseline_frequency_hz} Hz'den "
            f"{station.current_frequency_hz} Hz'e geriledi (%{station.frequency_drop_pct} değişim)."
        ),
        f"Yapısal Rijitlik: Efektif rijitlik %{station.stiffness_retention_pct} seviyesinde.",
        (
            f"Maksimum Göreli Kat Ötelemesi (IDR): %{station.max_idr_pct} "
            "(TBDY-2018 kontrollü hasar sınırı: %0.8, göçme sınırı: %1.5)."
        ),
        f"TBDY-2018 / AFAD Değerlendirmesi: {station.status_tr}.",
    ]

    return ShmTelemetryDetail(
        station=station,
        waveform=waveform,
        fft_spectrum=fft_spectrum,
        engineering_notes=notes,
    )


def get_shm_stations_geojson(pga_g: float = 1.05, region: str = "antakya") -> dict[str, Any]:
    """Generate GeoJSON FeatureCollection of all SHM instrumented buildings."""
    stations = get_shm_stations(pga_g, region=region)
    features: list[dict[str, Any]] = []

    for st in stations:
        color = (
            "#10b981"
            if st.safety_tag == "GREEN_TAG"
            else ("#f59e0b" if st.safety_tag == "YELLOW_TAG" else "#ef4444")
        )
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": st.coordinates,
            },
            "properties": {
                "station_id": st.station_id,
                "name": st.name,
                "structure_type": st.structure_type,
                "floors": st.floors,
                "safety_tag": st.safety_tag,
                "status_tr": st.status_tr,
                "baseline_frequency_hz": st.baseline_frequency_hz,
                "current_frequency_hz": st.current_frequency_hz,
                "frequency_drop_pct": st.frequency_drop_pct,
                "stiffness_retention_pct": st.stiffness_retention_pct,
                "roof_pfa_g": st.roof_pfa_g,
                "ground_pga_g": st.ground_pga_g,
                "max_idr_pct": st.max_idr_pct,
                "requires_evacuation": st.requires_evacuation,
                "marker_color": color,
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
    }
