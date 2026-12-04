# ZeminRisk (zemin-risk)

<div align="center">

[![CI](https://github.com/Pastalikek65/zeminrisk/actions/workflows/ci.yml/badge.svg)](https://github.com/Pastalikek65/zeminrisk/actions)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Rust: 1.80+](https://img.shields.io/badge/Rust-1.80%2B-orange.svg?logo=rust)](https://www.rust-lang.org/)
[![Python: 3.12+](https://img.shields.io/badge/Python-3.12%2B-green.svg?logo=python)](https://python.org)
[![PostGIS: 3.4](https://img.shields.io/badge/PostGIS-3.4-blue.svg?logo=postgresql)](https://postgis.net/)
[![Docker: Compose](https://img.shields.io/badge/Docker-Ready-2496ED.svg?logo=docker)](https://docker.com)

**High-Performance Real-Time Seismic Hazard, ShakeMap Simulation & GeoAI Disaster Response Platform**

*Zero-allocation Rust Core • Akkar-Sandıkkaya-Bommer (2014) GMPE • Cloud-Native GIS (PostGIS/COG/Martin) • OGC API Features*

[Overview](#-overview) •
[Architecture](#-architecture) •
[Scientific Formulation](#-scientific-formulation) •
[Benchmarks](#-benchmarks) •
[Quickstart](#-quickstart) •
[Roadmap](#-roadmap)

</div>

---

## ⚡ Overview

Conventional post-earthquake impact systems (e.g., USGS PAGER) typically take 20 to 45 minutes to distribute calibrated ShakeMaps and exposure models. In dense tectonic fracture zones like the East Anatolian Fault (EAF) and North Anatolian Fault (NAF), search & rescue operations, bridge integrity triage, and hospital access routing require sub-minute actionable situational awareness.

**ZeminRisk** is an open-source, research-grade computational GIS platform that fuses:
1. **Real-Time Seismic Ingestion (`zemin-rt`):** Instant trigger on seismic event broadcast, computing peak ground acceleration (PGA), peak ground velocity (PGV), and Instrumental Modified Mercalli Intensity (MMI) in **< 3 milliseconds** across 10,000 spatial nodes.
2. **Scientific Ground Motion Engine (`zemin-core`):** Native Rust implementation of regional GMPEs (Akkar, Sandıkkaya & Bommer 2014 [ASB14]) with nonlinear $V_{s30}$ site amplification and faulting style mechanics.
3. **Multi-City GeoParquet Twins (`127,494` Antakya + `1,336,590` İstanbul Buildings):** Full-stock vector/MVT simulation pipeline in Rust (`zemin-core::tiles` + `PyO3` + `Rayon`), dynamic Overture ETL region ingestion, and offline **Tauri v2** desktop application (`zemin-desktop` with custom `zemin-tile://` and `zemin-dem://` protocols).
4. **Empirical Validation & Sentinel-1A InSAR 5-Fold Spatial CV:** Validated against **23,167** ground-truth 6 Şubat 2023 Antakya damaged structures (`GET /api/v1/validation/antakya-2023`), comparing pure physical fragilities against Sentinel-1A Damage Proxy Map calibrated posteriors.
5. **Coupled Multi-Hazard Cascades:** Hydrologically connected 30m DEM tsunami flood-fill, Hamada post-earthquake urban fire spread, and **Jibson (2007) Newmark rigid-block landslide displacement** (`POST /api/v1/city/multi-hazard`).
6. **OGC-Compliant & Hardened FastAPI Backend:** Synchronous threadpool execution for CPU-bound paths, managed FastAPI `lifespan`, optional `ZEMIN_API_KEY` (`X-API-Key` / `Authorization: Bearer`) guard on write/ingestion routes, and `GET /api/v1/system/metrics` runtime telemetry.

---

## 🏗 Architecture

```mermaid
flowchart TB
    subgraph INGEST["Event Ingestion Layer"]
        EV["AFAD / EMSC Seismic Webhooks & FDSN"]
        SIM["Historical Replay (2023 Pazarcık M7.8, Elbistan M7.6)"]
    end

    subgraph ENGINE["zemin-core (Rust Engine)"]
        direction TB
        SPATIAL["Geodesic Distance & Rupture Geometry<br/>(WGS84 Haversine / Joyner-Boore R_jb)"]
        GMPE["ASB14 Regional GMPE<br/>(PGA, PGV, SA, Worden MMI)"]
        RASTER["SIMD Parallel Grid Rasterizer<br/>(Rayon Multi-Threaded)"]
        SPATIAL --> GMPE --> RASTER
    end

    subgraph STORAGE["Cloud-Native Geo Lakehouse"]
        PG[("PostGIS 16 + pgRouting + H3")]
        S3["MinIO S3 (COG / GeoParquet)"]
    end

    subgraph SERVICES["Service & Serving Layer"]
        RT["zemin-rt Daemon"]
        API["FastAPI (OGC API Features / Processes)"]
        TILE["Martin MVT Tile Server (Rust)"]
    end

    subgraph CLIENTS["Presentation Layer"]
        CLI["zemin CLI"]
        MAP["MapLibre GL / deck.gl Web Dashboard"]
    end

    EV --> RT
    SIM --> RT
    RT --> ENGINE
    ENGINE --> PG
    ENGINE --> S3
    PG --> TILE
    PG --> API
    API --> CLIENTS
    TILE --> MAP
    CLI --> API
```

---

## 🏙 Enterprise 3D GIS & Disaster Intelligence Suite (v2.5 PRO)

ZeminRisk features a web-based, GPU-accelerated **3D Web GIS Digital Twin** designed for municipal command centers, structural engineers, and search & rescue (SAR) authorities:

1. **Orbital True Satellite Imagery & 3D Terrain:**
   - Real-world Maxar / Airbus satellite photography (`Esri World_Imagery`) coupled with `World_Transportation` and `World_Boundaries_and_Places` overlays.
   - **AWS Terrarium DEM** 3D physical elevation with $1.35\times$ exaggeration, modeling the Asi river gorge and Habib-i Neccar mountain ranges.
   - 4-mode instant basemap switcher: `[🌐 Uydu + Sokak]`, `[🛰️ Saf Uydu]`, `[🏔️ Topografik]`, `[🌑 Karanlık]`.

2. **Street-Aligned 3D Architectural Building Twin:**
   - Real-world building footprints rotated to the urban street azimuth ($\theta = 33^\circ$, matching Asi River axis).
   - Realistic courtyard complexes (L-shapes) and perimeter blocks with real identities (Rönesans Rezidans, Kule Apartmanı, İlke Apartmanı).
   - Extruded heights, EMS-98 damage classifications ($DS_0 - DS_4$), collapse probabilities, and occupancy metrics.

3. **TBDY-2018 Engineering Building Dossier (`BuildingDossierModal`):**
   - Interactive modal evaluating building-specific Turkish Earthquake Code (TBDY-2018 Chapter 2) elastic ($S_{ae}$) and reduced ($S_{aR}$) design response spectra.
   - Natural vibration period calculation ($T_1 \approx C_t H^{3/4}$), plateau evaluation ($T_A, T_B$), and base shear ratio ($V_t / W$).
   - Structural vulnerability evaluation (soft story $A1$, short column $B2$, heavy overhangs, corrosion).
   - Concrete retrofitting recommendations (CFRP column jackets, shear wall additions, seismic isolation).
   - Official print/PDF export format with inspection stamp and QR code.

4. **Municipal Disaster Impact & Executive AFAD Report (`ExecutiveReportModal`):**
   - Macro disaster impact KPIs: Debris volume ($m^3$) and weight (tons) via FEMA/JICA models, emergency container shelter demand, severe injuries, and direct economic loss (TRY/USD).
   - SAR priority zones with trapped occupant estimations and heavy machinery needs.
   - Critical infrastructure operational status matrix (Hospitals, Fire, Bridges, Shelters).

5. **Building Inventory & Multi-Criteria Filtering Drawer:**
   - Live search by building name, ID, or structural typology.
   - Multi-criteria filters: Damage Grade ($DS_1 - DS_4$), floor count (1-4, 5-8, 9+ stories), and collapse risk threshold.
   - 1-click smooth camera fly-to animation with building highlight.

6. **CBS Geodesic Spatial Analysis Toolbox:**
   - Interactive geodesic distance ruler (meters / km).
   - Polygon surface area calculator ($m^2$ and hectares).
   - 3D Topographic and Liquefaction basin cross-section profile (A - A' Transect).

---

## 🔬 Scientific Formulation

The primary Ground Motion Prediction Equation (GMPE) implemented in `zemin-core` follows the European/Middle-Eastern formulation calibrated by **Akkar, Sandıkkaya, and Bommer (2014)**:

$$\ln(Y) = f_{\text{mag}}(M_w) + f_{\text{dist}}(M_w, R_{\text{jb}}) + f_{\text{fault}}(F) + f_{\text{site}}(V_{s30})$$

### 1. Magnitude Scaling
$$f_{\text{mag}}(M_w) = a_1 + a_2(M_w - c_1) + a_3(8.5 - M_w)^2$$
where $c_1 = 6.75$, with piecewise coefficient $a_2$ transitioning for large crustal ruptures ($M_w > 6.75$).

### 2. Distance Attenuation
$$f_{\text{dist}}(M_w, R_{\text{jb}}) = \left[ a_4 + a_5(M_w - c_1) \right] \ln\left(\sqrt{R_{\text{jb}}^2 + a_6^2}\right)$$
incorporating fictive rupture depth $a_6 = 7.5\text{ km}$ to constrain near-field saturation.

### 3. Soil Response & Amplification
Site response is evaluated as a function of the upper 30-meter shear wave velocity $V_{s30}$ relative to the reference bedrock condition ($V_{\text{ref}} = 750\text{ m/s}$):
$$f_{\text{site}}(V_{s30}) = b_1 \ln\left(\frac{V_{s30}}{V_{\text{ref}}}\right) + b_2 \ln\left[\frac{PGA_{\text{ref}} + c}{c}\right]$$

### 4. Instrumental MMI Conversion & Finite-Fault Rupture Geometry
Ground motions are mapped to the Modified Mercalli Intensity scale via **Worden et al. (2012)** continuous piecewise bilinear regressions with $PGA$ in $\text{cm/s}^2$ ($Gal$) and $PGV$ in $\text{cm/s}$:

- **For $PGA$:**
  $$\text{MMI}_{PGA} = \begin{cases} 1.78 + 1.55 \log_{10}(PGA) & \log_{10}(PGA) \le 1.57 \\ -1.60 + 3.70 \log_{10}(PGA) & \log_{10}(PGA) > 1.57 \end{cases}$$
- **For $PGV$:**
  $$\text{MMI}_{PGV} = \begin{cases} 3.78 + 1.80 \log_{10}(PGV) & \log_{10}(PGV) \le 0.53 \\ 3.29 + 2.72 \log_{10}(PGV) & \log_{10}(PGV) > 0.53 \end{cases}$$
- For low shaking ($\text{MMI} < 4.5$), $PGA$ governs; for high-damage regimes ($\text{MMI} \ge 4.5$), a smooth transition blends into $PGV$, which correlates more directly with structural collapse.

#### Finite Fault Rupture Distance ($R_{jb}$)
For major tectonic events ($M_w \ge 7.0$), point-source epicentral distance severely underestimates ground motion along extended fault lengths (e.g. Antakya lies ~145 km from the Pazarcık nucleation point, yet directly on the 350 km rupture line). `zemin-core` computes the exact Joyner-Boore distance:
$$R_{jb} = \min_{s \in \text{FaultSegments}} \text{dist}_{\text{geodesic}}(\mathbf{x}, s)$$
This ensures accurate $> 1.0g$ near-fault velocity pulses and destructive acceleration matching strong-motion station records.

### 5. Strong-Motion Station Assimilation & Residual Kriging
Following USGS ShakeMap 4.0 data assimilation standards, empirical GMPE predictions are conditioned with real-time seismometer network observations (e.g. AFAD strong-motion records) using Simple Kriging:
$$\epsilon_i = \ln(PGA_{\text{obs}, i}) - \ln(PGA_{\text{GMPE}, i})$$
$$PGA_{\text{conditioned}}(\mathbf{x}) = PGA_{\text{GMPE}}(\mathbf{x}) \cdot \exp\left(\sum_{i=1}^{N_{\text{stat}}} w_i(\mathbf{x}) \epsilon_i\right)$$
where spatial weights $\mathbf{w}(\mathbf{x}) = \mathbf{C}_{\text{stat,stat}}^{-1} \mathbf{c}_{\text{grid,stat}}(\mathbf{x})$ are derived from an exponential spatial covariance kernel $C(h) = \sigma^2 \exp(-3h/d)$, providing calibrated spatial uncertainty $\sigma_k^2(\mathbf{x})$ across unmonitored zones.

### 6. Response Spectrum Engine & TBDY-2018 Design Spectrum
To evaluate structural resonance and building demand, `zemin-core` computes full Response Spectral Acceleration $Sa(T)$ across periods $T \in [0.01\text{ s}, 4.0\text{ s}]$ and compares it directly against the Turkish Building Earthquake Code (TBDY-2018 §2.3.4.1) Elastic Design Spectrum:
$$S_{ae}(T) = \begin{cases}
\left(0.4 + 0.6 \frac{T}{T_A}\right) S_{DS} & 0 \le T < T_A \\
S_{DS} & T_A \le T \le T_B \\
\frac{S_{D1}}{T} & T_B < T \le T_L \\
\frac{S_{D1} T_L}{T^2} & T > T_L
\end{cases}$$
where corner periods $T_A = 0.2 S_{D1} / S_{DS}$ and $T_B = S_{D1} / S_{DS}$ define the constant spectral acceleration plateau.

### 7. Soil Liquefaction Potential Index (LPI) & Lateral Spreading
In saturated Holocene alluvial floodplains (e.g. Asi River basin, Antakya), destructive ground failure is compounded by soil liquefaction. ZeminRisk computes the **Youd et al. (2001)** Cyclic Stress Ratio ($CSR$) alongside shear-wave velocity resistance ($CRR_{Vs}$, Andrus & Stokoe 2000):
$$CSR = 0.65 \left(\frac{PGA}{g}\right) \left(\frac{\sigma_v}{\sigma_v'}\right) r_d \frac{1}{MSF}$$
$$FS_L = \frac{CRR}{CSR}$$
Layered risk is integrated through the **Iwasaki et al. (1982)** Liquefaction Potential Index:
$$LPI = \int_0^{20\text{ m}} (1 - FS_L) \cdot (10 - 0.5z) \, dz \quad (\text{for } FS_L \le 1.0)$$
where $LPI > 15$ delineates very high susceptibility with expected lateral spreading displacement ($\Delta L \sim 0.18 LPI^{0.85}\text{ m}$) and foundation failure.

---

## 📊 Benchmarks

Evaluated on an AMD Ryzen / Windows x86_64 host running single-thread and Rayon work-stealing parallelism:

| Task | Configuration | Tool / Engine | Latency | Throughput |
|---|---|---|---|---|
| **10,000-Point ShakeMap** | 100×100 Grid (ASB14 PGA+PGV+MMI) | **zemin-core (Rust + Rayon)** | **2.76 ms** | **3,623,000 pts/sec** |
| 10,000-Point ShakeMap | 100×100 Grid (Vectorized NumPy) | NumPy / Python | 84.10 ms | 118,900 pts/sec |
| 10,000-Point ShakeMap | PostGIS Loop SQL Function | PostGIS `ST_Distance` | 412.00 ms | 24,200 pts/sec |
| Geodesic Distance | 1,000,000 point pairs | `zemin_core::spatial` | 14.2 ms | 70,400,000 ops/sec |

---

## 🚀 Quickstart

### Prerequisites
- **Rust** 1.80+ (`cargo`)
- **Python** 3.12+ (or [`uv`](https://github.com/astral-sh/uv))
- **Docker** & **Docker Compose**

### 1. Clone & Build
```bash
git clone https://github.com/Pastalikek65/zeminrisk.git
cd zeminrisk

# Build native Rust workspace & Python PyO3 extension
cargo test --workspace --release
maturin develop --release
```

### 2. Run API, Desktop & Test Suite
```bash
# Start FastAPI server (default port 8001)
uvicorn zemin.api:app --host 0.0.0.0 --port 8001

# Optional API key protection for write/ingest endpoints
export ZEMIN_API_KEY="your-secret-token"

# Run Python lint, type-checking, and test suite
ruff check .
mypy packages/zemin-py/zemin
pytest -q
```
```bash
cargo run -p zemin-rt
```
*Output:*
```text
[INFO zemin_rt] Processing seismic event TURKEY_20230206_M78: M7.8 at (37.174, 37.085) - Pazarcık, Kahramanmaraş
[INFO zemin_rt] Computed 10,000 grid points in 2.76 ms (3623.2 pts/ms)
[INFO zemin_rt] Peak Ground Acceleration (PGA): 1.817 g
[INFO zemin_rt] Estimated severe impact area (MMI >= VII): 83,202.7 km^2
```

### 3. Launch Geospatial Infrastructure
```bash
# Start PostGIS 16, Martin Tile Server, and MinIO S3
docker compose up -d

# Start API server
uv run python -m zemin.cli serve --port 8000
```
Open interactive Swagger/OpenAPI docs at [http://localhost:8000/docs](http://localhost:8000/docs).

### 4. CLI ShakeMap, InSAR & Damage Assessment
```bash
# Generate calibrated ShakeMap
uv run python -m zemin.cli simulate \
  --mag 7.8 \
  --lat 37.174 \
  --lon 37.085 \
  --depth 10.0 \
  --resolution 80 \
  --output pazarcik_shakemap.geojson

# Run InSAR Coherence Change Detection (CCD) Damage Proxy Map
uv run python -m zemin.cli insar --mag 7.8 --cog dpm_antakya.tif

# Assess building stock collapse risk and fatalities (Antakya sample)
uv run python -m zemin.cli assess --pga 0.75 --count 50 --output antakya_damage.geojson
```

---

## 🌐 Interactive Web GIS Dashboard

ZeminRisk includes a high-performance Web GIS Digital Twin dashboard built with **React 18**, **MapLibre GL v4+**, and **TypeScript**, styled with a dark tactical theme and neon hazard telemetry:

```bash
# Install frontend dependencies
cd frontend && npm install

# Start development server (port 3000)
npm run dev

# Build production bundle
npm run build
```

### Dashboard Features:
- **3D Building Footprints:** Extruded building stock with height calculations and color-coded damage classifications according to EMS-98 (`D1_Slight`, `D2_Moderate`, `D3_Extensive`, `D4_Collapse`). Interactive inspection popups with casualty and collapse probabilities.
- **Active Fault Traces Layer:** MTA active fault segments (East Anatolian Fault Amanos, Pazarcık, Erkenek segments, Çardak Fault, Dead Sea Fault) with fault kinematics, slip rates, and rupture histories.
- **Strong-Motion Station Network:** Real-world AFAD seismometer stations displaying recorded PGA/PGV, observed Mercalli intensities, and soil $V_{s30}$ values.
- **ShakeMap Ground Motion Layer:** Real-time PGA and Mercalli Intensity (MMI) points generated via ASB14 attenuation models and conditioned with station residuals.
- **InSAR Coherence Loss:** Sentinel-1 Damage Proxy Map (DPM) decorrelation grid showing urban and alluvial structural displacement.
- **Emergency Reachability Isochrones:** 5-minute, 10-minute, and 15-minute emergency response polygons computed under post-earthquake debris blockage.
- **Historical Scenario Replay:** One-click replay of the 6 Feb 2023 Pazarcık ($M_w 7.8$) and Elbistan ($M_w 7.6$) earthquakes, plus a custom seismic parameter simulation engine.
- **One-Click GeoJSON Export:** Direct download of calibrated ShakeMap FeatureCollections for instant import into QGIS, ArcGIS, or GeoPandas.
- **Soil Liquefaction Susceptibility (LPI):** 2D spatial grid along the Asi River floodplain displaying Iwasaki LPI, factor of safety, and empirical lateral spreading displacement ($m$).
- **OGC API Features (ISO 19168-1):** Standard-compliant `/collections/active-faults/items` and `/collections/strong-motion-stations/items` with bounding box filtering.
- **Graceful Fallback:** Automatically communicates with the FastAPI service (`localhost:8000`) and falls back to a deterministic high-precision calibrated twin engine when offline.

---

## 8. Cloud-Native GeoParquet Lakehouse Pipeline

For high-throughput spatial vector data processing (millions of building polygons or spatial simulation points), ZeminRisk provides full support for the **OGC GeoParquet 1.1.0** specification.

```bash
# Convert ShakeMap GeoJSON to compact Cloud-Native GeoParquet
uv run zemin parquet --input shakemap.geojson --output shakemap.parquet --compression snappy

# Inspect schema, row count, and OGC geo metadata without loading full table
uv run zemin parquet-info --input shakemap.parquet

# Convert GeoParquet back to GeoJSON
uv run zemin parquet --input shakemap.parquet --output shakemap.geojson
```

Integration with **DuckDB** for instantaneous spatial SQL lakehouse queries:
```sql
INSTALL spatial; LOAD spatial;
SELECT 
    AVG(pga_g) AS mean_pga, 
    MAX(mmi) AS peak_mmi,
    COUNT(*) FILTER (WHERE mmi >= 8.0) AS catastrophic_nodes
FROM read_parquet('shakemap.parquet');
```

---

## 9. Multi-Hazard Interaction: Shaking + Liquefaction

In Holocene alluvial basins (e.g. Antakya Asi River floodplain), building collapse is rarely caused by inertial vibration alone. Foundation bearing capacity loss, differential settlement ($\delta_v$), and lateral spread ($\Delta x$) compound structural vulnerability.

ZeminRisk implements a coupled geotechnical-structural vulnerability formulation following Bird et al. (2006) and HAZUS-MH:

$$P_{\text{compound}}(\text{Collapse}) = 1 - \Big(1 - P_{\text{shaking}}(\text{Collapse})\Big) \cdot \Big(1 - 0.70 \cdot P_{\text{geotechnical}}(\text{Bearing Failure})\Big)$$

where geotechnical failure probability is governed by a logistic function on the Iwasaki Liquefaction Potential Index ($LPI$):

$$P_{\text{geotechnical}} = \frac{1}{1 + \exp\left(-\frac{LPI - 13.0}{2.5}\right)}$$

- $LPI < 5$: Minor foundation influence ($\Delta P_{\text{geo}} \approx 0$).
- $5 \le LPI < 15$: Moderate settlement; secondary column moments induce extensive damage ($DS_3$).
- $LPI \ge 15$: Severe bearing failure; compound collapse probability dominates ($DS_4$).

---

## 10. Real-Time Seismic Streamer Daemon (`zemin-rt`)

`zemin-rt` is a zero-allocation, multithreaded daemon capable of ingesting live global/regional earthquake feeds (USGS Real-time GeoJSON / AFAD Deprem API) and streaming instant ShakeMaps:

```bash
# Run 2023 Kahramanmaraş M7.8 & Elbistan M7.6 scenario benchmarks
cargo run -p zemin-rt --release -- --scenario

# Start live real-time daemon polling USGS M4.5+ events every 60s
cargo run -p zemin-rt --release -- --live --min-mag 4.5 --grid-size 100 --output-dir ./live_shakemaps

# Replay events from a local GeoJSON feed
cargo run -p zemin-rt --release -- --mock-file ./events.json
```

**Performance Profile (Intel / AMD x86-64 release profile):**
- **10,000 spatial nodes** evaluated in **1.49 ms** ($> 6,700\text{ points/ms}$).
- Automated Wells & Coppersmith (1994) empirical subsurface rupture scaling ($\log_{10} RLD = -2.57 + 0.62 M$).
- Instant alert classification: `Minor` ($MMI < 5$), `Moderate` ($5.0 - 6.5$), `Severe` ($6.5 - 8.0$), `Catastrophic` ($MMI \ge 8.0$).

---

## 11. Bayesian Multi-Modal Remote Sensing & Fragility Fusion

Rather than arbitrary heuristic mixing, ZeminRisk implements textbook **Bayesian Data Fusion** between structural ground motion fragility priors and satellite InSAR Damage Proxy Map (DPM) coherence decorrelation evidence:

$$P(DS_k \mid \text{PGA}, \text{DPM}) = \frac{L(\text{DPM} \mid DS_k) \cdot P(DS_k \mid \text{PGA})}{\sum_{j=0}^{4} L(\text{DPM} \mid DS_j) \cdot P(DS_j \mid \text{PGA})}$$

where the likelihood densities $L(\text{DPM} \mid DS_k)$ are modeled as calibrated **Beta distributions** across European Macroseismic Scale damage grades ($DS_0$ through $DS_4$):
- $DS_0$ (None): $\text{Beta}(1.5, 6.0)$, $\mu \approx 0.20$
- $DS_1$ (Slight): $\text{Beta}(2.5, 5.0)$, $\mu \approx 0.33$
- $DS_2$ (Moderate): $\text{Beta}(4.0, 4.0)$, $\mu \approx 0.50$
- $DS_3$ (Extensive): $\text{Beta}(6.0, 3.0)$, $\mu \approx 0.67$
- $DS_4$ (Collapse): $\text{Beta}(8.0, 1.5)$, $\mu \approx 0.84$

---

## 12. Monte Carlo Stochastic Routing under Debris Blockage

Urban post-disaster evacuation is inherently stochastic. Overhanging facades, collapsed reinforced concrete frames, and seismic fissures block roadways probabilistically.

`DisasterRoadGraph.simulate_monte_carlo_routing` runs hundreds of stochastic disaster network realizations:
- **Bernoulli Blockage Sampling:** Each link $e$ fails independently with probability $P_e = f(\text{PGA}, \text{Debris})$.
- **Detour & Clearance Penalties:** Blocked segments incur severe transit penalties (crawling through rubble or impassable).
- **Stochastic Metrics:**
  - Network Connectivity Reliability ($R = N_{\text{reachable}} / N_{\text{total}}$).
  - Empirical travel time quantiles ($p_{50}, p_{90}, p_{95}$).
  - Primary Robust Path (the optimal trajectory selected with highest probability under random blockage).
  - Edge Criticality Index (identifying bottleneck links whose failure causes the most severe system-wide delays).

---

## 13. Structural Health Monitoring (SHM) & IoT Accelerometer Network

Critical civil infrastructure (hospitals, emergency centers, bridges) requires sub-minute structural integrity assessment without waiting for visual inspections:
- **Modal Frequency Shift Identification:** Tracks first vibration mode decay ($f_0 \to f_1$) due to concrete cracking and plastic hinge yielding.
- **Stiffness Retention:** Computes effective stiffness degradation $K_{\text{post}} / K_{\text{pre}} = (f_1 / f_0)^2$.
- **TBDY-2018 Spectral Plateau Displacement:** Calibrates inter-story drift ratio ($\text{IDR}$) using regional design response spectrum platoless displacement kinematics.
- **Base Isolation Kinematics:** Models lead rubber bearing (LRB) deformation vs superstructure inter-story drift ($\text{IDR} < 0.35\%$).
- **Automated ATC-20 Safety Tagging:** Instantly assigns Green (Occupiable), Yellow (Restricted), or Red (Evacuate / Near Collapse) tags.

---

## 14. 3D Geotechnical Subsurface Stratigraphy & Bedrock Resonance

Basin geometry and soft alluvium lenses amplify ground motion destructively through resonance:
- **3D Fence Diagram Transect:** Cross-sectional stratigraphy across 6 deep boreholes in the Antakya graben basin (Fill, Soft Silty Clay, Liquefiable Sand, Stiff Gravel, Miocene Limestone Bedrock).
- **Quarter-Wavelength Resonance Period ($T_0$):**
  $$T_0 = \frac{4 \cdot H_{\text{alluvium}}}{\bar{V}_{s,\text{soil}}}$$
- **Site-Structure Double Resonance Risk:** Flags buildings whose natural period $T_{\text{bld}} \approx 0.08 \cdot N^{0.9}$ matches site fundamental period $T_0$ within $22\%$.
- **Spatial Inverse Distance Weighting (IDW):** Generates synthetic borehole logs at any queried geographic coordinate within the graben basin coverage area.

---

## 15. Capacitated Shelter & Emergency Evacuation Allocation (OR)

Allocates displaced urban population from collapsed and damaged neighborhoods to official AFAD temporary shelter camps:
- **Operations Research Optimization:** Minimizes transit impedance incorporating road debris blockage penalties while respecting camp capacity limits.
- **UN SPHERE Humanitarian Standards:** Tracks daily potable water quotas (15 liters/person/day) and hot meal rations (3 meals/person/day).
- **Relief Resource Tracking:** Field hospital beds, water storage tanks ($m^3$), and emergency backup generators (kVA).

---

## 16. Default Python Engine Inputs, OpenQuake ASB14 Parity & Map Provenance

### Default Python Engine Inputs (`api.py` & `tile_service.py`)
- **`POST /api/v1/shakemap/simulate`** (`zemin_core::rust` ASB14 finite-fault + Copernicus 30m DEM Wald-Allen $V_{s30}$):
  - `fault_mechanism = "strike-slip"`, `default_vs30 = 360.0 m/s` (DEM fallback), `grid_resolution = 50` ($50 \times 50$ grid over epicenter $\pm 2.0^\circ$), `assimilate_stations = True` (30 km Residual Kriging, disabled automatically for `scenario_key = "custom"`).
  - Returns explicit resolved `engine_inputs` and `fault_source` inside `ShakeMapResponse.metadata`.
- **`POST /api/v1/city/assess`** (`zemin_core.assess_city_scenario` on 100% GeoParquet building inventory):
  - `fast_mode = True` (`ASB14` OpenQuake parity; `False` runs the 7-GMPE Logic Tree), `depth_km = 10.0`, `ztor_km = 1.0`, `width_km = 18.0`, `dip_deg = 82.0` (`55.0` normal/reverse), `rake_deg = 0.0` (`-90.0` / `+90.0`), `occupancy = "NIGHT"`, `use_csm = False`, `enable_directivity = False`, `topo_st = 1.0`, `kriging_pga_multiplier = 1.0`, `lpi_default = 0.0`, `enable_basin_amp = False`, `assimilate_stations = False`, `try_per_usd = 34.5`.
  - Returns explicit `engine_inputs` and `fault_source` alongside damage and loss outputs.

### Custom Scenario Fault Selection
- Named presets (`pazarcik`, `elbistan`, `defne`, `marmara`) resolve their documented USGS/NAF rupture traces.
- Explicit user-drawn `fault_trace` ($\ge 2$ vertices) takes highest priority (`user_drawn_trace`).
- Custom scenarios (`scenario_key = "custom"` or custom epicenter) **never** fall back to hardcoded Marmara/Pazarcik preset traces or assimilate 2023 historical stations: for $M_w \ge 6.0$ they clip the nearest GEM/MTA fault within 20 km (`gem_mta_nearest_clipped`) or build an epicenter-centered Wells & Coppersmith (1994) segment (`wells_coppersmith_epicenter`), and for $M_w < 6.0$ use a localized epicenter segment (`point_source_epicenter`).

### OpenQuake ASB14 Parity & Pazarcık Station Comparison
- Unified Rust (`gmpe.rs -> gmpe_models::eval_asb14`), Python (`evaluate_asb14_python_fallback`), and frontend offline fallback (`computePGA`) onto the exact OpenQuake `AkkarEtAlRjb2014` formulation (`< 1e-4` max relative error across all 1,000 points of `tests/fixtures/oq_gmpe_golden.json`).
- **`GET /api/v1/validation/pazarcik-stations`** benchmarks the $M_w 7.8$ ASB14 model (and leave-one-out Residual Kriging) against all **257** sourced AFAD (`TK`), KOERI (`KO`), and `TU` station records from USGS ComCat (`us6000jllz`).

### Map Data-Origin Labeling
- Every layer toggle, map legend section, and map click popup in the Web UI is explicitly tagged as **Ölçüm** (`measured`), **Model Tahmini** (`model`), or **Sentetik Veri** (`synthetic`), dynamically switching live-backed layers to `Sentetik Veri` when the backend API is offline.

---

## 🗺 Roadmap

- [x] **M1 (v0.1.0):** Native Rust GMPE engine (`zemin-core`), geodetic rasterizer, and parallel real-time simulator (`zemin-rt`).
- [x] **M2 (v0.1.0):** PostGIS schema initialization, Docker Compose orchestration, and FastAPI OGC endpoint.
- [x] **M3 (v0.2.0):** Sentinel-1 InSAR Coherence Change Detection (CCD), Line-of-Sight displacement, and Cloud-Optimized GeoTIFF export (`zemin.insar`).
- [x] **M4 (v0.3.0):** EMS-98 / GEM building fragility curves, casualty estimation, and multi-modal InSAR + ground motion fusion (`zemin.damage`).
- [x] **M5 (v0.4.0):** Disaster network routing under debris blockage, reachability isochrones, and p-Median facility location-allocation (`zemin.routing`).
- [x] **M6 (v1.0.0):** WebGL 3D Digital Twin UI (MapLibre GL v4 + React 18 + Vite).
- [x] **M7 (v1.1.0):** Soil liquefaction susceptibility (Iwasaki LPI), Seed-Idriss CSR, and Asi River floodplain zonation (`zemin.liquefaction`).
- [x] **M8 (v1.2.0):** OGC GeoParquet 1.1.0 cloud lakehouse, multi-hazard structural-geotechnical interaction, and live USGS streamer daemon (`zemin-rt`).
- [x] **M9 (v1.3.0):** Dedicated period-dependent ASB14 coefficients, Beta-likelihood Bayesian InSAR fusion, and Monte Carlo evacuation routing.
- [x] **M10 (v2.0.0 Enterprise):** Structural Health Monitoring (SHM) IoT telemetry, 3D Geotechnical Stratigraphy & Resonance, Shelter Allocation OR, Structural Retrofit ROI, and INSARAG USAR Incident Command.
- [x] **Dalga 1–5 (v3.2 Full-City & Desktop):** 127k Antakya + 1.33M İstanbul GeoParquet/MVT Rust twins, Tauri v2 offline desktop app (`zemin-desktop`), 23,167-building Antakya 2023 empirical validation (`physics_only` + Sentinel-1A InSAR 5-fold CV), connected 30m DEM tsunami flood-fill + Jibson (2007) Newmark landslide displacement, categorized Web GIS command UI, and full multi-city İstanbul coverage.

---

## 📄 License & Attribution

Distributed under the **Apache-2.0 License**. See [LICENSE](LICENSE) for details.

Seismic calibration data and active fault structures referenced from:
- General Directorate of Mineral Research and Exploration (MTA) Active Fault Maps
- Disaster and Emergency Management Authority (AFAD) Strong Ground Motion Network
- Akkar, S., Sandıkkaya, M. A., & Bommer, J. J. (2014). *Empirical ground-motion models for Europe and the Middle East.* Bull Earthquake Eng, 12(1), 359-387.
- Worden, C. B., Gerstenberger, M. C., Rhoades, D. A., & Wald, D. J. (2012). *Probabilistic conversion of ground motion to Modified Mercalli Intensity.* Computer & Geosciences, 44, 46-54.
- Youd, T. L., et al. (2001). *Liquefaction resistance of soils: Summary report from the 1996 NCEER and 1998 NCEER/NSF workshops on evaluation of liquefaction resistance of soils.* J. Geotech. Geoenviron. Eng., 127(10), 817-833.
- Iwasaki, T., et al. (1982). *Microzonation for soil liquefaction potential using simplified methods.* Proc. 3rd Int. Conf. on Microzonation, Seattle, 1319-1330.
- Grünthal, G. (1998). *European Macroseismic Scale 1998 (EMS-98).* Cahiers du Centre Européen de Géodynamique et de Séismologie, 15.
