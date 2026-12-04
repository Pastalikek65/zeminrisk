"""4D Dynamic Seismic Wave Propagation & Synthetic Seismogram Engine.

Simulates kinematic rupture progression along fault strike, expanding P, S,
and Surface wavefronts, and generates calibrated strong-motion waveforms (a(t), v(t), d(t)).
"""

import math

from pydantic import BaseModel


class WavefrontCircle(BaseModel):
    wave_type: str  # "P-Wave", "S-Wave", "Surface-Wave"
    radius_km: float
    current_velocity_km_s: float
    center_lon: float
    center_lat: float


class WaveformSample(BaseModel):
    time_sec: float
    accel_gal: float
    velocity_cm_s: float
    displacement_cm: float


class WavePropagationState(BaseModel):
    elapsed_time_sec: float
    max_duration_sec: float
    rupture_front_lon: float
    rupture_front_lat: float
    rupture_length_km: float
    is_rupture_active: bool
    wavefronts: list[WavefrontCircle]
    instantaneous_station_accel_gal: float
    instantaneous_station_velocity_cms: float
    waveform_trace: list[WaveformSample]


def generate_synthetic_station_waveform(
    duration_sec: float = 90.0,
    dt: float = 0.5,
    pga_g: float = 1.05,
    distance_km: float = 145.0,
) -> list[WaveformSample]:
    """Generate calibrated 3-phase accelerogram trace at Antakya station."""
    p_arrival = distance_km / 6.0  # ~24.2 s
    s_arrival = distance_km / 3.5  # ~41.4 s
    surface_arrival = distance_km / 2.9  # ~50.0 s

    samples: list[WaveformSample] = []
    t = 0.0
    pga_gal = pga_g * 981.0

    while t <= duration_sec:
        accel = 0.0
        accel += 1.5 * math.sin(2.0 * math.pi * 3.5 * t)

        # 1. P-wave package (High frequency, lower amplitude)
        if p_arrival <= t < s_arrival:
            tau_p = t - p_arrival
            envelope_p = math.exp(-0.15 * tau_p) * (tau_p / 3.0)
            accel += 0.18 * pga_gal * envelope_p * math.sin(2.0 * math.pi * 4.5 * tau_p)

        # 2. S-wave & Near-Field Directivity Pulse (Large velocity pulse & peak shaking)
        if t >= s_arrival:
            tau_s = t - s_arrival
            pulse_envelope = math.exp(-0.09 * tau_s) * (
                math.sin(math.pi * min(1.0, tau_s / 6.0)) ** 2
            )
            pulse_freq = 0.8  # Hz (soil resonant frequency in Asi basin)
            accel += pga_gal * pulse_envelope * math.cos(2.0 * math.pi * pulse_freq * tau_s)
            accel += (
                0.35 * pga_gal * math.exp(-0.12 * tau_s) * math.sin(2.0 * math.pi * 2.8 * tau_s)
            )

        # 3. Surface Waves (Dispersive, long period coda)
        if t >= surface_arrival:
            tau_surf = t - surface_arrival
            surf_envelope = 0.40 * pga_gal * math.exp(-0.06 * tau_surf)
            accel += surf_envelope * math.sin(2.0 * math.pi * 0.4 * tau_surf + 0.5)

        vel = (accel / (2.0 * math.pi * 1.2)) * 0.95
        disp = (vel / (2.0 * math.pi * 0.8)) * 0.85

        samples.append(
            WaveformSample(
                time_sec=round(t, 2),
                accel_gal=round(accel, 2),
                velocity_cm_s=round(vel, 2),
                displacement_cm=round(disp, 2),
            )
        )
        t += dt

    return samples


def compute_wave_propagation_state(
    elapsed_time_sec: float,
    epicenter_lon: float = 37.043,
    epicenter_lat: float = 37.288,
    target_lon: float = 36.160,
    target_lat: float = 36.202,
    pga_g: float = 1.05,
    region: str = "antakya",
) -> WavePropagationState:
    """Compute moving rupture front and expanding wavefront circles at elapsed time t."""
    if region.strip().lower() == "istanbul":
        if epicenter_lon == 37.043 and epicenter_lat == 37.288:
            epicenter_lon, epicenter_lat = 28.680, 40.810
        if target_lon == 36.160 and target_lat == 36.202:
            target_lon, target_lat = 28.978, 41.008
    dist_km = max(
        15.0,
        math.hypot((epicenter_lon - target_lon) * 89.0, (epicenter_lat - target_lat) * 111.0),
    )
    t = max(0.0, min(90.0, elapsed_time_sec))

    v_rupture = 2.8  # km/s
    rupture_dist_km = min(280.0, v_rupture * t)
    is_active = t <= 55.0

    dx_km = -rupture_dist_km * math.cos(math.radians(35))
    dy_km = -rupture_dist_km * math.sin(math.radians(35))
    rupture_lon = round(epicenter_lon + (dx_km / 89.0), 4)
    rupture_lat = round(epicenter_lat + (dy_km / 111.0), 4)

    v_p = 6.0  # km/s
    v_s = 3.5  # km/s
    v_surf = 2.9  # km/s

    r_p = round(v_p * t, 1)
    r_s = round(max(0.0, v_s * max(0.0, t - 2.0)), 1)
    r_surf = round(max(0.0, v_surf * max(0.0, t - 5.0)), 1)

    wavefronts = [
        WavefrontCircle(
            wave_type="P-Wave (Boyuna Basınç Dalgaları)",
            radius_km=r_p,
            current_velocity_km_s=v_p,
            center_lon=epicenter_lon,
            center_lat=epicenter_lat,
        ),
        WavefrontCircle(
            wave_type="S-Wave (Enine Yıkıcı Kesme Dalgaları)",
            radius_km=r_s,
            current_velocity_km_s=v_s,
            center_lon=rupture_lon if is_active else epicenter_lon,
            center_lat=rupture_lat if is_active else epicenter_lat,
        ),
        WavefrontCircle(
            wave_type="Surface Wave (Rayleigh / Love Yüzey Dalgaları)",
            radius_km=r_surf,
            current_velocity_km_s=v_surf,
            center_lon=epicenter_lon,
            center_lat=epicenter_lat,
        ),
    ]

    trace = generate_synthetic_station_waveform(
        duration_sec=90.0, dt=0.5, pga_g=pga_g, distance_km=dist_km
    )
    idx = min(len(trace) - 1, int(t / 0.5))
    curr_sample = trace[idx]

    return WavePropagationState(
        elapsed_time_sec=t,
        max_duration_sec=90.0,
        rupture_front_lon=rupture_lon,
        rupture_front_lat=rupture_lat,
        rupture_length_km=round(rupture_dist_km, 1),
        is_rupture_active=is_active,
        wavefronts=wavefronts,
        instantaneous_station_accel_gal=curr_sample.accel_gal,
        instantaneous_station_velocity_cms=curr_sample.velocity_cm_s,
        waveform_trace=trace,
    )
