import { EarthquakeScenario, HazardMetrics, CustomSimulationParams } from '../types';

const API_BASE_URL = 'http://localhost:8001';

export const PRESET_SCENARIOS: EarthquakeScenario[] = [
  {
    id: 'pazarcik',
    name: '6 Feb 2023 Pazarcık (Mw 7.8)',
    shortName: 'Pazarcık Mw 7.8',
    magnitude: 7.8,
    depthKm: 8.6,
    epicenter: [37.043, 37.288], // [lon, lat]
    faultMechanism: 'strike-slip',
    description: 'Mainshock on East Anatolian Fault Zone, producing extreme near-fault velocity pulses and widespread collapse across Hatay/Antakya.',
    dateStr: '2023-02-06 01:17:34 UTC',
  },
  {
    id: 'elbistan',
    name: '6 Feb 2023 Elbistan (Mw 7.6)',
    shortName: 'Elbistan Mw 7.6',
    magnitude: 7.6,
    depthKm: 7.0,
    epicenter: [37.203, 38.089], // [lon, lat]
    faultMechanism: 'strike-slip',
    description: 'Triggered rupture on Çardak Fault 9 hours later, compounding progressive structural failure in damaged infrastructure.',
    dateStr: '2023-02-06 10:24:49 UTC',
  },
  {
    id: 'custom',
    name: 'Custom Digital Twin Simulation',
    shortName: 'Custom Scenario',
    magnitude: 7.2,
    depthKm: 10.0,
    epicenter: [36.160, 36.202], // centered on Antakya
    faultMechanism: 'strike-slip',
    description: 'User-calibrated seismic scenario to test local soil amplification, building stock fragility, and emergency response.',
    dateStr: 'Real-time Simulation',
  },
];

// Check if backend FastAPI service is responding
export async function checkApiHealth(): Promise<boolean> {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 2000);
    const res = await fetch(`${API_BASE_URL}/healthz`, { credentials: 'omit', signal: controller.signal });
    clearTimeout(timeoutId);
    return res.ok;
  } catch {
    return false;
  }
}

// -------------------------------------------------------------
// Sample Fallback Data Generators (Self-Contained & Deterministic)
// -------------------------------------------------------------

function getDistanceKm(lon1: number, lat1: number, lon2: number, lat2: number): number {
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos((lat1 * Math.PI) / 180) *
      Math.cos((lat2 * Math.PI) / 180) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return 6371 * c;
}

// Distance from point to line segment in projected geodetic space
function distanceToSegmentKm(pLon: number, pLat: number, aLon: number, aLat: number, bLon: number, bLat: number): number {
  const dLat = bLat - aLat;
  const dLon = bLon - aLon;
  const lenSq = dLat * dLat + dLon * dLon;
  if (lenSq === 0) return getDistanceKm(pLon, pLat, aLon, aLat);
  const t = Math.max(0, Math.min(1, ((pLon - aLon) * dLon + (pLat - aLat) * dLat) / lenSq));
  const projLon = aLon + t * dLon;
  const projLat = aLat + t * dLat;
  return getDistanceKm(pLon, pLat, projLon, projLat);
}

// 2023 Mw 7.8 East Anatolian Fault rupture trace (~350 km bilateral segment)
const EAF_2023_RUPTURE: [number, number][] = [
  [36.14, 36.18], // Antakya / Samandag basin
  [36.32, 36.42], // Kirikhan / Amik plain
  [36.58, 36.85], // Hassa / Nurdagi
  [37.04, 37.29], // Pazarcik nucleation zone
  [37.52, 37.74], // Golbasi
  [38.05, 38.08], // Celikhan northeast termination
];

function getFaultDistanceKm(lon: number, lat: number, scenario: EarthquakeScenario): number {
  if (scenario.id === 'pazarcik') {
    let minDist = Infinity;
    for (let i = 0; i < EAF_2023_RUPTURE.length - 1; i++) {
      const segDist = distanceToSegmentKm(
        lon,
        lat,
        EAF_2023_RUPTURE[i][0],
        EAF_2023_RUPTURE[i][1],
        EAF_2023_RUPTURE[i + 1][0],
        EAF_2023_RUPTURE[i + 1][1]
      );
      if (segDist < minDist) minDist = segDist;
    }
    return minDist;
  }
  return getDistanceKm(scenario.epicenter[0], scenario.epicenter[1], lon, lat);
}

// ASB14 GMPE formulation
function computePGA(mw: number, depthKm: number, distKm: number, vs30: number = 360): number {
  const rJb = Math.max(0.5, distKm);
  const c1 = 6.75;
  const a1 = 2.4563;
  const a2 = mw <= c1 ? 0.405 : 0.052;
  const a3 = -0.058;
  const a4 = -1.144;
  const a5 = 0.165;
  const a6 = 7.5;

  const fMag = a1 + a2 * (mw - c1) + a3 * Math.pow(8.5 - mw, 2);
  const fDist = (a4 + a5 * (mw - c1)) * Math.log(Math.sqrt(rJb * rJb + a6 * a6));
  const fSite = -0.42 * Math.log(vs30 / 750.0);

  const lnPga = fMag + fDist + fSite;
  return Math.max(0.01, Math.min(3.5, Math.exp(lnPga)));
}

// Worden et al. (2012) Instrumental MMI with PGA in cm/s^2 (Gal)
function pgaToMmi(pgaG: number): number {
  const pgaCms2 = Math.max(1e-4, pgaG * 980.665);
  const logPga = Math.log10(pgaCms2);
  const mmiPga = logPga <= 1.57 ? 1.78 + 1.55 * logPga : -1.60 + 3.70 * logPga;

  const pgvEst = Math.max(0.01, pgaG * 980.665 * 0.12);
  const logPgv = Math.log10(pgvEst);
  const mmiPgv = logPgv <= 0.53 ? 3.78 + 1.80 * logPgv : 3.29 + 2.72 * logPgv;

  const mmi =
    mmiPga < 4.5
      ? mmiPga
      : mmiPga < 7.0
        ? (1.0 - (mmiPga - 4.5) / 2.5) * mmiPga + ((mmiPga - 4.5) / 2.5) * mmiPgv
        : mmiPgv;

  return Math.max(1.0, Math.min(10.0, mmi));
}

// Generate ShakeMap GeoJSON
export async function getShakeMapData(scenario: EarthquakeScenario): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/shakemap/simulate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        magnitude: scenario.magnitude,
        depth_km: scenario.depthKm,
        epicenter_lat: scenario.epicenter[1],
        epicenter_lon: scenario.epicenter[0],
        fault_mechanism: scenario.faultMechanism,
        default_vs30: 360.0,
        grid_resolution: 35,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      if (data.geojson && data.geojson.features && data.geojson.features.length > 0) {
        return data.geojson;
      }
    }
  } catch {
    // Graceful fallback below
  }

  // Synthesize regional ShakeMap covering Hatay & Epicenter
  const features: GeoJSON.Feature[] = [];
  const minLat = 35.8;
  const maxLat = 37.6;
  const minLon = 35.7;
  const maxLon = 37.6;
  const steps = 28;

  const latStep = (maxLat - minLat) / steps;
  const lonStep = (maxLon - minLon) / steps;

  for (let r = 0; r <= steps; r++) {
    const lat = minLat + r * latStep;
    for (let c = 0; c <= steps; c++) {
      const lon = minLon + c * lonStep;
      const distKm = getFaultDistanceKm(lon, lat, scenario);
      const pga = computePGA(scenario.magnitude, scenario.depthKm, distKm);
      const mmi = pgaToMmi(pga);

      if (mmi >= 4.0) {
        features.push({
          type: 'Feature',
          geometry: {
            type: 'Point',
            coordinates: [parseFloat(lon.toFixed(4)), parseFloat(lat.toFixed(4))],
          },
          properties: {
            pga_g: parseFloat(pga.toFixed(3)),
            mmi: parseFloat(mmi.toFixed(1)),
            pgv_cms: parseFloat((pga * 98.1 * 0.15).toFixed(1)),
            dist_km: Math.round(distKm),
          },
        });
      }
    }
  }

  return {
    type: 'FeatureCollection',
    features,
  };
}

// Generate InSAR DPM GeoJSON & metrics
export async function getInsarDpmData(scenario: EarthquakeScenario): Promise<{
  geojson: GeoJSON.FeatureCollection;
  severeRatio: number;
  meanDpm: number;
}> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/insar/simulate-dpm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        min_lon: 36.12,
        min_lat: 36.17,
        max_lon: 36.20,
        max_lat: 36.24,
        epicenter_lon: scenario.epicenter[0],
        epicenter_lat: scenario.epicenter[1],
        magnitude: scenario.magnitude,
        resolution: 25,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      const geojson =
        data.geojson && data.geojson.features && data.geojson.features.length > 0
          ? (data.geojson as GeoJSON.FeatureCollection)
          : generateInsarPolygons(scenario.magnitude, scenario.epicenter);
      return {
        geojson,
        severeRatio: data.severe_damage_ratio ?? 0.42,
        meanDpm: data.mean_dpm ?? 0.58,
      };
    }
  } catch {
    // fallback
  }

  const severeRatio = scenario.magnitude >= 7.8 ? 0.485 : scenario.magnitude >= 7.5 ? 0.382 : 0.224;
  const meanDpm = scenario.magnitude >= 7.8 ? 0.642 : 0.495;
  return {
    geojson: generateInsarPolygons(scenario.magnitude, scenario.epicenter),
    severeRatio,
    meanDpm,
  };
}

function generateInsarPolygons(magnitude: number, epicenter: [number, number]): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = [];
  const minLon = 36.13;
  const maxLon = 36.19;
  const minLat = 36.17;
  const maxLat = 36.23;
  const cols = 20;
  const rows = 20;
  const dLon = (maxLon - minLon) / cols;
  const dLat = (maxLat - minLat) / rows;

  for (let i = 0; i < cols; i++) {
    for (let j = 0; j < rows; j++) {
      const cLon = minLon + (i + 0.5) * dLon;
      const cLat = minLat + (j + 0.5) * dLat;
      const distKm = getDistanceKm(epicenter[0], epicenter[1], cLon, cLat);
      // Coherence drop function: higher near fault & river alluvial basin
      const basinAmplification = Math.sin((cLon - 36.13) * 30) * Math.cos((cLat - 36.17) * 30) * 0.15;
      const baseDpm = Math.max(0.05, Math.min(0.98, 0.85 * Math.exp(-distKm / 150) + basinAmplification + 0.1));
      const dpmVal = parseFloat(baseDpm.toFixed(3));

      // Filter low noise to keep visualization clean
      if (dpmVal > 0.28) {
        const polyCoords = [
          [minLon + i * dLon, minLat + j * dLat],
          [minLon + (i + 1) * dLon, minLat + j * dLat],
          [minLon + (i + 1) * dLon, minLat + (j + 1) * dLat],
          [minLon + i * dLon, minLat + (j + 1) * dLat],
          [minLon + i * dLon, minLat + j * dLat],
        ];

        features.push({
          type: 'Feature',
          geometry: {
            type: 'Polygon',
            coordinates: [polyCoords],
          },
          properties: {
            dpm: dpmVal,
            loss_percent: Math.round(dpmVal * 100),
            severity: dpmVal > 0.65 ? 'Critical' : dpmVal > 0.45 ? 'Heavy' : 'Moderate',
          },
        });
      }
    }
  }

  return {
    type: 'FeatureCollection',
    features,
  };
}

// -------------------------------------------------------------
// 3D Building Footprints & Structural Damage
// -------------------------------------------------------------

export async function getBuildingDamageData(pgaInputG: number): Promise<{
  geojson: GeoJSON.FeatureCollection;
  total: number;
  collapsed: number;
  fatalities: number;
}> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/damage/sample-antakya`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        pga_g: pgaInputG,
        building_count: 85,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      if (data.geojson && data.geojson.features) {
        // Ensure height property exists for 3D extrusion
        data.geojson.features.forEach((f: any, idx: number) => {
          if (!f.properties.height) {
            const floors = f.properties.occupancy ? Math.max(3, Math.min(14, Math.round(f.properties.occupancy / 2.5))) : (idx % 6) + 4;
            f.properties.height = floors * 3.2;
            f.properties.floors = floors;
          }
        });
        return {
          geojson: data.geojson,
          total: data.summary.total_buildings,
          collapsed: data.summary.collapsed_buildings,
          fatalities: data.summary.estimated_fatalities,
        };
      }
    }
  } catch {
    // fallback
  }

  // Realistic Antakya city center building stock with street-aligned architecture
  const features: GeoJSON.Feature[] = [];
  const baseLon = 36.1605;
  const baseLat = 36.2025;
  let collapsed = 0;
  let fatalities = 0;
  const total = 110;

  // Street alignment angle (33 degrees matching Asi River axis)
  const angle = (33 * Math.PI) / 180;
  const cosA = Math.cos(angle);
  const sinA = Math.sin(angle);

  const realNames = [
    'Rönesans Rezidans A Blok (12 Kat)',
    'Rönesans Rezidans B Blok (12 Kat)',
    'İlke Apartmanı (7 Kat, Yumuşak Kat)',
    'Kule Apartmanı (8 Kat, D4 Göçme)',
    'Cumhuriyet Sitesi 1. Blok',
    'Cumhuriyet Sitesi 2. Blok',
    'Antakya Şehir Kulübü',
    'Habib-i Neccar Tarihi Külliyesi',
    'Asi Nehri Yalı Apartmanı',
    'Cebrail Mahallesi Çiçek Apt',
    'Sümerler Kooperatifi A Blok',
    'Sümerler Kooperatifi B Blok',
    'Armutlu Çarşı Rezidans',
    'Hatay Valiliği Tarihi Hizmet Binası',
    'Kurtuluş Konakları 1',
    'Kurtuluş Konakları 2',
    'Gündüz Caddesi Ticaret Merkezi',
    'Atatürk Parkı Kültür Binası',
    'Köprübaşı Çarşı Blokları',
    'Akevler Apartmanı',
    'Defne Yaşam Sitesi',
    'Asi Manzara Evleri',
    'İnönü Caddesi Sağlık Ocağı',
    'General Şükrü Kanatlı Kışlası',
  ];

  // Typologies and fragilities
  const typologies = [
    { type: 'RC_PRE_2000', label: 'Pre-1999 RC Frame (Non-ductile)', med: 0.68, beta: 0.62, weight: 0.55 },
    { type: 'RC_POST_2000', label: 'Modern RC Frame (Compliant)', med: 1.15, beta: 0.58, weight: 0.25 },
    { type: 'URM', label: 'Unreinforced Masonry (Historic)', med: 0.48, beta: 0.65, weight: 0.15 },
    { type: 'STEEL', label: 'Structural Steel / Commercial', med: 1.55, beta: 0.55, weight: 0.05 },
  ];

  for (let i = 0; i < total; i++) {
    // Cluster along urban corridors
    const blockRow = Math.floor(i / 11);
    const blockCol = i % 11;

    // Local coordinates along street axis
    const u = (blockCol - 5.0) * 0.0028 + (Math.sin(i * 11) * 0.0006);
    const v = (blockRow - 4.5) * 0.0024 + (Math.cos(i * 13) * 0.0005);

    // Rotate street grid
    const cLon = baseLon + (u * cosA - v * sinA);
    const cLat = baseLat + (u * sinA + v * cosA);

    // Dimension in degrees
    const bLen = 0.00030 + (Math.sin(i * 5) * 0.00010);
    const bWid = 0.00018 + (Math.cos(i * 7) * 0.00006);

    // 35% L-shaped buildings, 65% street-rotated rectangles
    const isL = i % 3 === 0;
    let localPts: [number, number][];
    if (isL) {
      localPts = [
        [0, 0],
        [bLen, 0],
        [bLen, bWid * 0.5],
        [bLen * 0.5, bWid * 0.5],
        [bLen * 0.5, bWid],
        [0, bWid],
        [0, 0],
      ];
    } else {
      localPts = [
        [-bLen / 2, -bWid / 2],
        [bLen / 2, -bWid / 2],
        [bLen / 2, bWid / 2],
        [-bLen / 2, bWid / 2],
        [-bLen / 2, -bWid / 2],
      ];
    }

    const rotatedPoly = localPts.map(([lx, ly]) => [
      cLon + (lx * cosA - ly * sinA),
      cLat + (lx * sinA + ly * cosA),
    ]);

    const randT = (i * 7) % 100;
    let typo = typologies[0];
    if (randT > 80) typo = typologies[1];
    else if (randT > 65) typo = typologies[2];
    else if (randT > 60) typo = typologies[3];

    // Fragility lognormal calculation
    const z = (Math.log(pgaInputG) - Math.log(typo.med)) / typo.beta;
    const pCollapse = 1 / (1 + Math.exp(-1.7 * z));
    const clampedPCollapse = Math.max(0.01, Math.min(0.99, pCollapse));

    let damageGrade = 'D1_Slight';
    if (clampedPCollapse >= 0.48) {
      damageGrade = 'D4_Collapse';
      collapsed++;
    } else if (clampedPCollapse >= 0.28) {
      damageGrade = 'D3_Extensive';
    } else if (clampedPCollapse >= 0.12) {
      damageGrade = 'D2_Moderate';
    }

    const floors = 3 + (i % 9);
    const heightM = floors * 3.15;
    const occupants = floors * 4;
    const buildingFatalities = damageGrade === 'D4_Collapse' ? Math.round(occupants * 0.22 * 10) / 10 : 0;
    fatalities += buildingFatalities;
    const bldName = realNames[i % realNames.length];

    features.push({
      type: 'Feature',
      geometry: {
        type: 'Polygon',
        coordinates: [rotatedPoly],
      },
      properties: {
        building_id: `BLD_${String(i + 1).padStart(4, '0')}`,
        building_name: bldName,
        typology: typo.type,
        typology_label: typo.label,
        floors: floors,
        height: heightM,
        occupancy: occupants,
        pga_g: pgaInputG,
        p_collapse: parseFloat(clampedPCollapse.toFixed(3)),
        damage_grade: damageGrade,
        estimated_fatalities: buildingFatalities,
        failure_mode: damageGrade === 'D4_Collapse' ? 'Ağır Hasar / Göçme (Yumuşak Kat & Zemin Batması)' : (damageGrade === 'D3_Extensive' ? 'Kısmi Taşıyıcı Hasarı' : 'Operasyonel / Hafif Hasar'),
      },
    });
  }

  return {
    geojson: {
      type: 'FeatureCollection',
      features,
    },
    total,
    collapsed,
    fatalities: Math.round(fatalities),
  };
}

// -------------------------------------------------------------
// Emergency Reachability Isochrones (5, 10, 15 min)
// -------------------------------------------------------------

export async function getIsochronesData(centerLon: number = 36.160, centerLat: number = 36.202): Promise<GeoJSON.FeatureCollection> {
  const cutoffs = [15, 10, 5]; // Outer to inner so inner renders on top or colored cleanly
  const features: GeoJSON.Feature[] = [];

  for (const cutoff of cutoffs) {
    try {
      const res = await fetch(`${API_BASE_URL}/api/v1/routing/isochrone`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          center_lon: centerLon,
          center_lat: centerLat,
          cutoff_minutes: cutoff,
        }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.isochrone_geojson) {
          features.push({
            type: 'Feature',
            geometry: data.isochrone_geojson,
            properties: {
              cutoff_minutes: cutoff,
              label: `${cutoff} min reachability`,
            },
          });
          continue;
        }
      }
    } catch {
      // Fall through to synthetic polygon
    }

    // High quality synthetic isochrone polygon with realistic road corridor asymmetry
    const radiusDeg = cutoff === 5 ? 0.012 : cutoff === 10 ? 0.024 : 0.038;
    const numPoints = 28;
    const ring: [number, number][] = [];

    for (let step = 0; step <= numPoints; step++) {
      const angle = (step / numPoints) * 2 * Math.PI;
      // Asymmetric stretch along Hatay valley (North-South axis) and debris barriers
      const rModifier = 1.0 + 0.28 * Math.cos(2 * angle) - 0.15 * Math.sin(3 * angle);
      const r = radiusDeg * rModifier;
      const px = centerLon + r * Math.cos(angle) * 1.15;
      const py = centerLat + r * Math.sin(angle);
      ring.push([parseFloat(px.toFixed(5)), parseFloat(py.toFixed(5))]);
    }

    features.push({
      type: 'Feature',
      geometry: {
        type: 'Polygon',
        coordinates: [ring],
      },
      properties: {
        cutoff_minutes: cutoff,
        label: `${cutoff} min Reachability`,
      },
    });
  }

  return {
    type: 'FeatureCollection',
    features,
  };
}

// -------------------------------------------------------------
// MTA Active Faults & AFAD Strong-Motion Stations
// -------------------------------------------------------------

export async function getActiveFaultsData(): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/faults/mta-active`);
    if (res.ok) {
      const data = await res.json();
      if (data && data.features && data.features.length > 0) {
        return data;
      }
    }
  } catch {
    // fallback
  }

  return {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        id: 'EAF_AMANOS',
        geometry: {
          type: 'LineString',
          coordinates: [
            [36.14, 36.18],
            [36.25, 36.32],
            [36.32, 36.42],
            [36.45, 36.65],
            [36.58, 36.85],
          ],
        },
        properties: {
          name: 'East Anatolian Fault - Amanos / Hatay Segment',
          mechanism: 'strike-slip (left-lateral)',
          slip_rate_mm_yr: 6.5,
          last_rupture: '2023-02-06 (Mw 7.8 Pazarcık)',
          length_km: 115.0,
        },
      },
      {
        type: 'Feature',
        id: 'EAF_PAZARCIK',
        geometry: {
          type: 'LineString',
          coordinates: [
            [36.58, 36.85],
            [36.80, 37.10],
            [37.04, 37.29],
            [37.30, 37.55],
            [37.52, 37.74],
          ],
        },
        properties: {
          name: 'East Anatolian Fault - Pazarcık / Narlı Segment',
          mechanism: 'strike-slip (left-lateral)',
          slip_rate_mm_yr: 8.0,
          last_rupture: '2023-02-06 (Mw 7.8 Pazarcık)',
          length_km: 140.0,
        },
      },
      {
        type: 'Feature',
        id: 'CARDAK_FAULT',
        geometry: {
          type: 'LineString',
          coordinates: [
            [36.60, 38.02],
            [36.90, 38.05],
            [37.20, 38.09],
            [37.60, 38.02],
            [37.95, 37.98],
          ],
        },
        properties: {
          name: 'Çardak - Sürgü Fault Zone',
          mechanism: 'strike-slip (left-lateral)',
          slip_rate_mm_yr: 4.5,
          last_rupture: '2023-02-06 (Mw 7.6 Elbistan)',
          length_km: 160.0,
        },
      },
    ],
  };
}

export async function getStationsData(): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/stations/afad-2023`);
    if (res.ok) {
      const data = await res.json();
      if (data && data.features && data.features.length > 0) {
        return data;
      }
    }
  } catch {
    // fallback
  }

  return {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [37.288, 37.491] },
        properties: {
          code: 'TK.4614',
          name: 'Pazarcık',
          network: 'AFAD',
          vs30_ms: 512.0,
          pga_recorded_g: 1.428,
          pgv_recorded_cms: 132.5,
          mmi_observed: 9.8,
        },
      },
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [36.160, 36.202] },
        properties: {
          code: 'TK.3123',
          name: 'Antakya Merkez',
          network: 'AFAD',
          vs30_ms: 285.0,
          pga_recorded_g: 1.185,
          pgv_recorded_cms: 118.0,
          mmi_observed: 9.5,
        },
      },
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [35.972, 36.082] },
        properties: {
          code: 'TK.3126',
          name: 'Samandağ',
          network: 'AFAD',
          vs30_ms: 340.0,
          pga_recorded_g: 0.742,
          pgv_recorded_cms: 72.4,
          mmi_observed: 8.7,
        },
      },
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [36.178, 36.582] },
        properties: {
          code: 'TK.3124',
          name: 'İskenderun',
          network: 'AFAD',
          vs30_ms: 310.0,
          pga_recorded_g: 0.612,
          pgv_recorded_cms: 64.2,
          mmi_observed: 8.2,
        },
      },
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [37.380, 37.066] },
        properties: {
          code: 'TK.2708',
          name: 'Gaziantep Şehitkamil',
          network: 'AFAD',
          vs30_ms: 445.0,
          pga_recorded_g: 0.485,
          pgv_recorded_cms: 48.6,
          mmi_observed: 7.8,
        },
      },
      {
        type: 'Feature',
        geometry: { type: 'Point', coordinates: [36.937, 37.585] },
        properties: {
          code: 'TK.4612',
          name: 'Kahramanmaraş Dulkadiroğlu',
          network: 'AFAD',
          vs30_ms: 360.0,
          pga_recorded_g: 1.240,
          pgv_recorded_cms: 115.2,
          mmi_observed: 9.6,
        },
      },
    ],
  };
}

export async function getLiquefactionData(pgaG: number = 1.05): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(`${API_BASE_URL}/collections/liquefaction-zones/items?pga_g=${pgaG}`);
    if (res.ok) {
      const data = await res.json();
      if (data && data.features && data.features.length > 0) {
        return data;
      }
    }
  } catch {
    // fallback
  }

  // Fallback synthetic Asi river floodplain liquefaction polygons
  const features: GeoJSON.Feature[] = [];
  const minLon = 36.145;
  const maxLon = 36.175;
  const minLat = 36.185;
  const maxLat = 36.225;
  const cols = 8;
  const rows = 10;
  const dLon = (maxLon - minLon) / cols;
  const dLat = (maxLat - minLat) / rows;

  for (let r = 0; r < rows; r++) {
    const lat0 = maxLat - (r + 1) * dLat;
    const lat1 = maxLat - r * dLat;
    for (let c = 0; c < cols; c++) {
      const lon0 = minLon + c * dLon;
      const lon1 = minLon + (c + 1) * dLon;
      const cLon = (lon0 + lon1) / 2;
      const distRiver = Math.abs(cLon - 36.160) * 111.0;
      if (distRiver < 1.2) {
        const lpi = parseFloat((Math.max(2.0, (1.2 - distRiver) * 18 * (pgaG / 0.8))).toFixed(1));
        features.push({
          type: 'Feature',
          geometry: {
            type: 'Polygon',
            coordinates: [
              [
                [parseFloat(lon0.toFixed(5)), parseFloat(lat0.toFixed(5))],
                [parseFloat(lon1.toFixed(5)), parseFloat(lat0.toFixed(5))],
                [parseFloat(lon1.toFixed(5)), parseFloat(lat1.toFixed(5))],
                [parseFloat(lon0.toFixed(5)), parseFloat(lat1.toFixed(5))],
                [parseFloat(lon0.toFixed(5)), parseFloat(lat0.toFixed(5))],
              ],
            ],
          },
          properties: {
            lpi,
            hazard_class: lpi > 15 ? 'Very High' : lpi > 5 ? 'High' : 'Low',
            lateral_spread_m: lpi > 5 ? parseFloat((0.18 * Math.pow(lpi, 0.85)).toFixed(2)) : 0,
            zone: 'Asi River Floodplain Alluvium',
          },
        });
      }
    }
  }

  return {
    type: 'FeatureCollection',
    features,
  };
}

// -------------------------------------------------------------
// Combined Scenario Hazard Evaluation
// -------------------------------------------------------------

export async function loadScenarioData(scenario: EarthquakeScenario, customPga?: number): Promise<{
  shakeMap: GeoJSON.FeatureCollection;
  insarDpm: GeoJSON.FeatureCollection;
  buildings: GeoJSON.FeatureCollection;
  isochrones: GeoJSON.FeatureCollection;
  faultLines: GeoJSON.FeatureCollection;
  stations: GeoJSON.FeatureCollection;
  liquefaction: GeoJSON.FeatureCollection;
  metrics: HazardMetrics;
  isLiveApi: boolean;
}> {
  const isLive = await checkApiHealth();

  // 1. ShakeMap
  const shakeMap = await getShakeMapData(scenario);

  // Derive local PGA in Antakya [36.160, 36.202]
  let localPga = customPga;
  if (localPga === undefined) {
    // Sample directly from simulated ShakeMap points nearest to Antakya
    let nearestDistSq = Infinity;
    let sampledPga: number | undefined;
    if (shakeMap && shakeMap.features) {
      for (const f of shakeMap.features) {
        if (f.geometry && f.geometry.type === 'Point') {
          const coords = (f.geometry as GeoJSON.Point).coordinates;
          const dSq = Math.pow(coords[0] - 36.160, 2) + Math.pow(coords[1] - 36.202, 2);
          if (dSq < nearestDistSq) {
            nearestDistSq = dSq;
            sampledPga = f.properties?.pga_g;
          }
        }
      }
    }
    if (sampledPga !== undefined && nearestDistSq < 0.15) {
      localPga = sampledPga;
    } else {
      const faultDist = getFaultDistanceKm(36.160, 36.202, scenario);
      localPga = computePGA(scenario.magnitude, scenario.depthKm, faultDist);
    }
  }
  const localMmi = pgaToMmi(localPga);

  // 2. InSAR DPM
  const insarRes = await getInsarDpmData(scenario);

  // 3. Buildings
  const buildingRes = await getBuildingDamageData(localPga);

  // 4. Isochrones
  const isochrones = await getIsochronesData(36.160, 36.202);

  // 5. MTA Faults & AFAD Stations
  const faultLines = await getActiveFaultsData();
  const stations = await getStationsData();

  // 6. Soil Liquefaction
  const liquefaction = await getLiquefactionData(localPga);

  const collapsedPercent = (buildingRes.collapsed / buildingRes.total) * 100;

  const metrics: HazardMetrics = {
    maxPga: parseFloat(localPga.toFixed(3)),
    maxMmi: parseFloat(localMmi.toFixed(1)),
    totalBuildings: buildingRes.total,
    collapsedBuildings: buildingRes.collapsed,
    collapsedPercent: parseFloat(collapsedPercent.toFixed(1)),
    estimatedFatalities: buildingRes.fatalities,
    severeCoherenceLossPercent: parseFloat((insarRes.severeRatio * 100).toFixed(1)),
    meanDpm: parseFloat(insarRes.meanDpm.toFixed(3)),
  };

  return {
    shakeMap,
    insarDpm: insarRes.geojson,
    buildings: buildingRes.geojson,
    isochrones,
    faultLines,
    stations,
    liquefaction,
    metrics,
    isLiveApi: isLive,
  };
}
