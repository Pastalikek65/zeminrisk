import {
  EarthquakeScenario,
  HazardMetrics,
  CustomSimulationParams,
  BuildingInventoryItem,
  CriticalFacility,
  ExecutiveReportData,
  Tbdy2018SpectrumResponse,
  BoreholeLog,
  WavePropagationState,
  LiveSeismicEvent,
  ScenarioComparisonItem,
  DebrisLogisticsResponse,
  SecondaryHazardsResponse,
  UtilityNetworkSummary,
  RetrofitStrategyData,
  BuildingRetrofitAnalysisData,
  PortfolioMitigationResponse,
  SoilRemediationTechniqueData,
  RemediatedBoreholeData,
  UsarIncidentBoardData,
  ShmStationData,
  ShmTelemetryDetailData,
  ShmNetworkSummaryData,
  SyntheticBoreholeProfileData,
  FenceDiagramResultData,
  ShelterOptimizationPlanData,
  RealEvacuationRouteResponse,
  TopographicTransectResponse,
  ServerResponseSpectrumResponse,
  DataProvenanceResponse,
  CityScaleAssessResponse,
  CityBuildingQueryParams,
  CityBuildingsQueryResponse,
  CityScaleState,
  AftershockSequenceResponse,
  RetrofitOptimizeResponse,
  CityMultiHazardResponse,
  FieldInspectionRecord,
  FieldCalibrationResponse,
  ValidationResponse,
  MultiEvent2023BenchmarkResponse,
  CityRegionDescriptor,
  CityIngestJobStatus,
} from '../types';

const _viteEnv = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;
export const API_BASE_URL = _viteEnv?.VITE_API_BASE_URL || 'http://localhost:8001';

export function getApiKey(): string | null {
  const fromEnv = _viteEnv?.VITE_API_KEY?.trim();
  if (fromEnv) return fromEnv;
  if (typeof globalThis !== 'undefined' && 'localStorage' in globalThis) {
    try {
      const stored = globalThis.localStorage?.getItem('zemin_api_key')?.trim();
      if (stored) return stored;
    } catch {
      // ignore storage restrictions
    }
  }
  return null;
}

export function setApiKey(key: string | null): void {
  if (typeof globalThis === 'undefined' || !('localStorage' in globalThis)) {
    return;
  }
  try {
    const trimmed = key?.trim() || '';
    if (trimmed) {
      globalThis.localStorage?.setItem('zemin_api_key', trimmed);
    } else {
      globalThis.localStorage?.removeItem('zemin_api_key');
    }
  } catch {
    // ignore storage restrictions
  }
}

export function buildApiHeaders(includeJson: boolean = true): Record<string, string> {
  const headers: Record<string, string> = {};
  if (includeJson) {
    headers['Content-Type'] = 'application/json';
  }
  const apiKey = getApiKey();
  if (apiKey) {
    headers['X-API-Key'] = apiKey;
  }
  return headers;
}

type ApiErrorListener = (message: string) => void;
const _apiErrorListeners = new Set<ApiErrorListener>();

export function subscribeApiErrors(listener: ApiErrorListener): () => void {
  _apiErrorListeners.add(listener);
  return () => {
    _apiErrorListeners.delete(listener);
  };
}

export function notifyApiError(message: string): void {
  _apiErrorListeners.forEach((cb) => {
    try {
      cb(message);
    } catch {
      // ignore subscriber errors
    }
  });
}

export function isTauriDesktop(): boolean {
  return (
    typeof window !== 'undefined' &&
    Boolean((window as unknown as { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__)
  );
}

async function tauriInvoke<T>(cmd: string, args: Record<string, unknown> = {}): Promise<T | null> {
  const internals = (
    window as unknown as {
      __TAURI_INTERNALS__?: { invoke: (c: string, a: Record<string, unknown>) => Promise<T> };
    }
  ).__TAURI_INTERNALS__;
  if (!internals?.invoke) return null;
  return internals.invoke(cmd, args);
}

export function resolveTileUrlTemplate(
  region: 'antakya' | 'istanbul',
  scenarioId: string,
  apiTemplate?: string
): string {
  if (isTauriDesktop()) {
    const isWin = typeof navigator !== 'undefined' && /Windows/i.test(navigator.userAgent);
    return isWin
      ? `http://zemin-tile.localhost/${region}/${scenarioId}/{z}/{x}/{y}.mvt`
      : `zemin-tile://localhost/${region}/${scenarioId}/{z}/{x}/{y}.mvt`;
  }
  const path = apiTemplate || `/api/v1/tiles/${region}/${scenarioId}/{z}/{x}/{y}.mvt`;
  return path.startsWith('http') ? path : `${API_BASE_URL}${path}`;
}

export function resolveLocalDemTileUrl(region: 'antakya' | 'istanbul'): string {
  return `${API_BASE_URL}/api/v1/tiles/dem/${region}/{z}/{x}/{y}.png`;
}

interface TauriBuildingRow {
  id: string;
  building_id: number;
  typology: string;
  floors: number;
  height_m: number;
  area_m2: number;
  vs30: number;
  soft_story: boolean;
  lon: number;
  lat: number;
  pga_g: number;
  p_collapse: number;
  damage_grade: number;
  damage_label: string;
}

function normalizeTauriBuildingRow(row: TauriBuildingRow): BuildingInventoryItem {
  const cprob = Number(row.p_collapse ?? 0);
  const dmg = row.damage_label || 'D0_None';
  return {
    id: row.id || `BLD_${row.building_id}`,
    name: `${row.typology} (${row.floors} Kat)`,
    typology: row.typology,
    typology_label: row.typology,
    floors: row.floors,
    height: Number((row.height_m ?? row.floors * 3.1).toFixed(1)),
    occupancy: Math.max(2, row.floors * 4),
    pga_g: Number((row.pga_g ?? 0).toFixed(3)),
    p_collapse: Number(cprob.toFixed(4)),
    p_extensive: Number(Math.min(1, cprob * 1.45).toFixed(4)),
    estimated_fatalities: Number((cprob * Math.max(2, row.floors * 4) * 0.14).toFixed(2)),
    damage_grade: dmg,
    failure_mode: row.soft_story ? 'Soft Story Shear Failure' : 'Flexural / Ductile Damage',
    coordinates: [row.lon, row.lat],
    soil_class: row.vs30 >= 360 ? 'ZC' : row.vs30 >= 180 ? 'ZD' : 'ZE',
    has_soft_story: row.soft_story,
    footprint_area_m2: row.area_m2,
    vs30_ms: row.vs30,
    data_source: 'Tauri Offline zemin-core',
  };
}

export async function runCityScaleAssessment(
  region: 'antakya' | 'istanbul',
  scenario: EarthquakeScenario
): Promise<CityScaleAssessResponse | null> {
  const payload = {
    region,
    scenario_key: scenario.id,
    magnitude: scenario.magnitude,
    depth_km: scenario.depthKm,
    epicenter_lon: scenario.epicenter[0],
    epicenter_lat: scenario.epicenter[1],
    fault_mechanism: scenario.faultMechanism,
    fault_trace: scenario.faultTrace,
    fast_mode: scenario.fastMode ?? true,
    occupancy: scenario.occupancy ?? 'NIGHT',
    use_csm: scenario.useCsm ?? false,
    enable_directivity: scenario.enableDirectivity ?? false,
    topo_st: scenario.topoSt ?? 1.0,
    kriging_pga_multiplier: scenario.krigingPgaMultiplier ?? 1.0,
    lpi_default: scenario.lpiDefault ?? 0.0,
  };

  if (isTauriDesktop()) {
    try {
      const desktopRes = await tauriInvoke<CityScaleAssessResponse>('cmd_assess_city_scenario', {
        req: payload,
      });
      if (desktopRes && desktopRes.total_buildings > 0) {
        return desktopRes;
      }
    } catch {
      // fall through to HTTP if desktop command unavailable
    }
  }

  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/assess`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      return (await res.json()) as CityScaleAssessResponse;
    }
    notifyApiError(`Şehir ölçekli analiz başarısız (HTTP ${res.status})`);
  } catch {
    // offline fallback
  }
  return null;
}

export async function queryCityBuildings(
  region: 'antakya' | 'istanbul',
  params: CityBuildingQueryParams = {}
): Promise<CityBuildingsQueryResponse | null> {
  const qs = new URLSearchParams();
  if (params.scenario_id) qs.set('scenario_id', params.scenario_id);
  if (params.bbox) qs.set('bbox', params.bbox);
  if (params.damage_grade && params.damage_grade !== 'all') {
    qs.set('damage_grade', params.damage_grade);
  }
  if (params.min_floors !== undefined) qs.set('min_floors', String(params.min_floors));
  if (params.max_floors !== undefined) qs.set('max_floors', String(params.max_floors));
  if (params.search && params.search.trim()) qs.set('search', params.search.trim());
  qs.set('limit', String(params.limit ?? 100));
  qs.set('offset', String(params.offset ?? 0));

  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/${region}/buildings/query?${qs.toString()}`);
    if (res.ok) {
      return (await res.json()) as CityBuildingsQueryResponse;
    }
  } catch {
    // try Tauri offline IPC below
  }

  if (isTauriDesktop()) {
    try {
      const gradeNumMap: Record<string, number> = {
        D0_None: 0,
        D1_Slight: 1,
        D2_Moderate: 2,
        D3_Extensive: 3,
        D4_Collapse: 4,
      };
      const gradeVal =
        params.damage_grade && params.damage_grade !== 'all'
          ? gradeNumMap[params.damage_grade]
          : undefined;
      const bboxArr = params.bbox
        ? params.bbox.split(',').map((v) => Number(v.trim()))
        : undefined;
      const page = await tauriInvoke<{
        region: 'antakya' | 'istanbul';
        scenario_id: string;
        total_city_buildings: number;
        total_matched: number;
        offset: number;
        limit: number;
        items: TauriBuildingRow[];
      }>('cmd_query_city_buildings', {
        req: {
          region,
          scenario_id: params.scenario_id || 'default',
          bbox: bboxArr && bboxArr.length === 4 ? bboxArr : undefined,
          min_grade: gradeVal,
          max_grade: gradeVal,
          min_floors: params.min_floors,
          limit: params.limit ?? 100,
          offset: params.offset ?? 0,
        },
      });
      if (page) {
        return {
          region: page.region,
          scenario_id: page.scenario_id,
          total_city_buildings: page.total_city_buildings,
          total_matched: page.total_matched,
          offset: page.offset,
          limit: page.limit,
          query_ms: 1.0,
          items: page.items.map(normalizeTauriBuildingRow),
        };
      }
    } catch {
      // ignore Tauri error
    }
  }
  return null;
}

export async function fetchCityBuildingDetail(
  region: 'antakya' | 'istanbul',
  buildingId: string | number,
  scenarioId: string = 'default'
): Promise<BuildingInventoryItem | null> {
  try {
    const qs = new URLSearchParams({ scenario_id: scenarioId });
    const res = await fetch(
      `${API_BASE_URL}/api/v1/city/${region}/buildings/${encodeURIComponent(String(buildingId))}?${qs.toString()}`
    );
    if (res.ok) {
      return (await res.json()) as BuildingInventoryItem;
    }
  } catch {
    // try Tauri offline IPC below
  }

  if (isTauriDesktop()) {
    try {
      const numericId = Number(String(buildingId).replace(/^BLD_/i, ''));
      if (Number.isFinite(numericId)) {
        const row = await tauriInvoke<TauriBuildingRow | null>('cmd_get_building_detail', {
          region,
          scenarioId,
          buildingId: numericId,
        });
        if (row) {
          return normalizeTauriBuildingRow(row);
        }
      }
    } catch {
      // ignore Tauri error
    }
  }
  return null;
}

export type CityOpsLayerName = 'road_blockage' | 'isolated_zones' | 'sar_sectors' | 'shelters';

export async function fetchCityOpsLayer(
  region: 'antakya' | 'istanbul',
  layerName: CityOpsLayerName,
  magnitude: number = 7.5,
  occupancy: string = 'NIGHT'
): Promise<GeoJSON.FeatureCollection> {
  try {
    const qs = new URLSearchParams({
      magnitude: magnitude.toFixed(2),
      occupancy,
    });
    const res = await fetch(
      `${API_BASE_URL}/api/v1/city/operations/${region}/layers/${layerName}?${qs.toString()}`
    );
    if (res.ok) {
      return (await res.json()) as GeoJSON.FeatureCollection;
    }
  } catch {
    // offline fallback
  }
  return { type: 'FeatureCollection', features: [] };
}

export function getCityExportDownloadUrl(
  kind: 'gpkg' | 'sitrep' | 'pmtiles',
  opts: {
    region: string;
    magnitude: number;
    occupancy?: string;
    scenarioId?: string;
    maxBuildings?: number;
  }
): string {
  const qs = new URLSearchParams({
    region: opts.region,
  });
  if (kind === 'pmtiles') {
    qs.set('scenario_id', opts.scenarioId || 'default');
    return `${API_BASE_URL}/api/v1/city/export/pmtiles/download?${qs.toString()}`;
  }
  qs.set('magnitude', opts.magnitude.toFixed(2));
  if (opts.occupancy) qs.set('occupancy', opts.occupancy);
  if (kind === 'gpkg' && opts.maxBuildings) {
    qs.set('max_buildings', String(opts.maxBuildings));
  }
  return `${API_BASE_URL}/api/v1/city/export/${kind}/download?${qs.toString()}`;
}

export const PRESET_SCENARIOS: EarthquakeScenario[] = [
  {
    id: 'pazarcik',
    name: '6 Şubat 2023 Pazarcık Depremi (Mw 7.8)',
    shortName: 'Pazarcık Mw 7.8',
    magnitude: 7.8,
    depthKm: 8.6,
    epicenter: [37.043, 37.288], // [lon, lat]
    faultMechanism: 'strike-slip',
    description: 'Doğu Anadolu Fay Zonu sol-yanal ana kırılması; Antakya Asi havzasında aşırı ivme darbeleri, zemin büyütmesi ve yaygın göçme.',
    dateStr: '06.02.2023 04:17 UTC+3',
  },
  {
    id: 'elbistan',
    name: '6 Şubat 2023 Elbistan Depremi (Mw 7.6)',
    shortName: 'Elbistan Mw 7.6',
    magnitude: 7.6,
    depthKm: 7.0,
    epicenter: [37.203, 38.089], // [lon, lat]
    faultMechanism: 'strike-slip',
    description: '9 saat sonra Çardak fayı üzerinde tetiklenen ikinci büyük ana şok; süper-kesme yırtılma hızı ve hasarlı yapılarda nihai çöküş.',
    dateStr: '06.02.2023 13:24 UTC+3',
  },
  {
    id: 'defne',
    name: '20 Şubat 2023 Defne / Hatay Depremi (Mw 6.4)',
    shortName: 'Defne Mw 6.4',
    magnitude: 6.4,
    depthKm: 16.0,
    epicenter: [36.126, 36.084],
    faultMechanism: 'strike-slip',
    description: 'Hatay merkezinin doğrudan altındaki sığ odaklı deprem; Antakya grabeni güney sınır fayında gerçekleşen doğrudan darbe.',
    dateStr: '20.02.2023 20:04 UTC+3',
  },
  {
    id: 'marmara',
    name: 'Beklenen Büyük Marmara Depremi (Mw 7.5)',
    shortName: 'Marmara Mw 7.5',
    magnitude: 7.5,
    depthKm: 10.0,
    epicenter: [28.320, 40.850],
    faultMechanism: 'strike-slip',
    description: 'Kuzey Anadolu Fayı Kumburgaz sismik boşluğu kırılma modeli simülasyonu; kıyı ve havza sıvılaşma analizi.',
    dateStr: 'Tasarım / Gelecek Senaryosu',
  },
  {
    id: 'custom',
    name: 'Özel Dijital İkiz Simülasyonu',
    shortName: 'Özel Simülasyon',
    magnitude: 7.2,
    depthKm: 10.0,
    epicenter: [36.160, 36.202],
    faultMechanism: 'strike-slip',
    description: 'Kullanıcı tanımlı sismik parametreler ile Antakya zemin büyütmesi, yapı kırılganlığı ve tahliye koridor testi.',
    dateStr: 'Gerçek Zamanlı Simülasyon',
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

export function getFaultDistanceKm(lon: number, lat: number, scenario: EarthquakeScenario): number {
  const trace =
    scenario.faultTrace && scenario.faultTrace.length >= 2
      ? scenario.faultTrace
      : scenario.id === 'pazarcik'
        ? EAF_2023_RUPTURE
        : null;

  if (trace && trace.length >= 2) {
    let minDist = Infinity;
    for (let i = 0; i < trace.length - 1; i++) {
      const segDist = distanceToSegmentKm(
        lon,
        lat,
        trace[i][0],
        trace[i][1],
        trace[i + 1][0],
        trace[i + 1][1]
      );
      if (segDist < minDist) minDist = segDist;
    }
    return minDist;
  }
  return getDistanceKm(scenario.epicenter[0], scenario.epicenter[1], lon, lat);
}

// ASB14 GMPE formulation (OpenQuake AkkarEtAlRjb2014 parity)
export function computePGA(
  mw: number,
  _depthKm: number,
  distKm: number,
  vs30: number = 360,
  mechanism: string = 'strike-slip'
): number {
  const m = Math.max(1.0, Math.min(10.0, mw));
  const rJb = Math.max(0.0, distKm);
  const mech = mechanism.trim().toLowerCase();
  const isNormal = mech === 'normal';
  const isReverse = mech === 'reverse' || mech === 'thrust';

  const c1 = 6.75;
  const a1 = 1.85329;
  const a2 = 0.0029;
  const a3 = -0.02807;
  const a4 = -1.23452;
  const a5 = 0.2529;
  const a6 = 7.5;
  const a7 = -0.5096;
  const a8 = -0.1091;
  const a9 = 0.0937;
  const vref = 750.0;
  const vcon = 1000.0;
  const cNl = 2.5;
  const nNl = 3.2;
  const b1 = -0.41997;
  const b2 = -0.28846;

  const dm = m - c1;
  const slope = m <= c1 ? a2 : a7;
  const fMag = a1 + slope * dm + a3 * Math.pow(8.5 - m, 2);
  const fDist = (a4 + a5 * dm) * Math.log(Math.sqrt(rJb * rJb + a6 * a6));
  const fFault = isNormal ? a8 : isReverse ? a9 : 0.0;
  const lnRef = fMag + fDist + fFault;
  const pgaRef = Math.exp(lnRef);

  const vs = Math.max(100.0, Math.min(vcon, vs30));
  const vsRatio = vs / vref;
  const siteLin = b1 * Math.log(vsRatio);
  let siteNl = 0.0;
  if (vs <= vref) {
    const vrN = Math.pow(vsRatio, nNl);
    siteNl = b2 * Math.log((pgaRef + cNl * vrN) / ((pgaRef + cNl) * vrN));
  }

  return Math.max(1e-5, Math.min(5.0, Math.exp(lnRef + siteLin + siteNl)));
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
      headers: buildApiHeaders(true),
      body: JSON.stringify({
        magnitude: scenario.magnitude,
        depth_km: scenario.depthKm,
        epicenter_lat: scenario.epicenter[1],
        epicenter_lon: scenario.epicenter[0],
        fault_mechanism: scenario.faultMechanism,
        scenario_key: scenario.id,
        fault_trace: scenario.faultTrace ?? null,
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

export async function getBuildingDamageData(
  pgaInputG: number,
  region: 'antakya' | 'istanbul' = 'antakya'
): Promise<{
  geojson: GeoJSON.FeatureCollection;
  total: number;
  collapsed: number;
  fatalities: number;
  buildingList: BuildingInventoryItem[];
}> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/damage/real-buildings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        region,
        pga_g: pgaInputG,
        max_buildings: 500,
        include_insar: true,
      }),
    });
    if (res.ok) {
      const data = await res.json();
      if (data.geojson && data.geojson.features) {
        data.geojson.features.forEach((f: any, idx: number) => {
          if (!f.properties.height) {
            const floors = f.properties.occupancy
              ? Math.max(3, Math.min(14, Math.round(f.properties.occupancy / 2.5)))
              : (idx % 6) + 4;
            f.properties.height = floors * 3.2;
            f.properties.floors = floors;
          }
        });

        const bldList: BuildingInventoryItem[] = data.geojson.features.map((f: any) => {
          const p = f.properties;
          const fallbackCoord: [number, number] =
            f.geometry?.type === 'Polygon' ? f.geometry.coordinates[0][0] : [36.16, 36.202];
          const coords: [number, number] =
            typeof p.centroid_lon === 'number' && typeof p.centroid_lat === 'number'
              ? [p.centroid_lon, p.centroid_lat]
              : fallbackCoord;
          return {
            id: p.building_id || 'BLD_0001',
            name: p.building_name || 'Antakya Konut Yapısı',
            typology: p.typology || 'RC_PRE_2000',
            typology_label: p.typology_label || 'Betonarme Çerçeve',
            floors: p.floors || 5,
            height: p.height || 16,
            occupancy: p.occupancy || 20,
            pga_g: p.pga_g ?? pgaInputG,
            p_collapse: p.p_collapse ?? 0.15,
            p_extensive: p.p_extensive ?? 0.35,
            estimated_fatalities: p.estimated_fatalities ?? 0,
            damage_grade: p.damage_grade || 'D2_Moderate',
            failure_mode: p.primary_failure_mode || p.failure_mode || 'Kısmi Taşıyıcı Hasarı',
            coordinates: coords,
            soil_class: p.soil_class || 'ZD',
            year_built: p.year_built || 1999,
            has_soft_story: Boolean(p.has_soft_story),
            has_short_column: Boolean(p.has_short_column),
            osm_id: p.osm_id,
            footprint_area_m2: p.footprint_area_m2,
            vs30_ms: p.vs30_ms,
            elevation_m: p.elevation_m,
            lpi: p.lpi,
            dpm_coherence_loss: p.dpm_coherence_loss,
            data_source: p.data_source || data.data_source,
          };
        });

        return {
          geojson: data.geojson,
          total: data.summary.total_buildings,
          collapsed: data.summary.collapsed_buildings,
          fatalities: data.summary.estimated_fatalities,
          buildingList: bldList,
        };
      }
    }
  } catch {
    // fallback below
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
    const bldId = `BLD_${String(i + 1).padStart(4, '0')}`;
    const soilClass = (i % 3 === 0) ? 'ZD' : (i % 3 === 1 ? 'ZE' : 'ZC');
    const yearBuilt = 1982 + ((i * 11) % 40);
    const hasSoftStory = (i % 3 === 0);
    const hasShortColumn = (i % 4 === 0);
    const failureDesc = damageGrade === 'D4_Collapse'
      ? 'Ağır Hasar / Göçme (Yumuşak Kat & Zemin Batması)'
      : (damageGrade === 'D3_Extensive' ? 'Kısmi Taşıyıcı Hasarı' : 'Operasyonel / Hafif Hasar');

    const feature: GeoJSON.Feature = {
      type: 'Feature',
      geometry: {
        type: 'Polygon',
        coordinates: [rotatedPoly],
      },
      properties: {
        building_id: bldId,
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
        failure_mode: failureDesc,
        centroid_lon: cLon,
        centroid_lat: cLat,
        soil_class: soilClass,
        year_built: yearBuilt,
        has_soft_story: hasSoftStory,
        has_short_column: hasShortColumn,
      },
    };

    features.push(feature);
  }

  const buildingList = features.map((f) => {
    const p = f.properties as any;
    return {
      id: p.building_id,
      name: p.building_name,
      typology: p.typology,
      typology_label: p.typology_label,
      floors: p.floors,
      height: p.height,
      occupancy: p.occupancy,
      pga_g: p.pga_g,
      p_collapse: p.p_collapse,
      p_extensive: parseFloat((p.p_collapse * 1.35).toFixed(3)),
      estimated_fatalities: p.estimated_fatalities,
      damage_grade: p.damage_grade,
      failure_mode: p.failure_mode,
      coordinates: [p.centroid_lon, p.centroid_lat] as [number, number],
      soil_class: p.soil_class,
      year_built: p.year_built,
      has_soft_story: p.has_soft_story,
      has_short_column: p.has_short_column,
    };
  });

  return {
    geojson: {
      type: 'FeatureCollection',
      features,
    },
    total,
    collapsed,
    fatalities: Math.round(fatalities),
    buildingList,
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
    const res = await fetch(`${API_BASE_URL}/api/v1/faults/mta-active?limit=500`);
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

export async function getStationsData(
  eventKey: string = 'pazarcik'
): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/stations/afad-2023?event=${encodeURIComponent(eventKey)}`
    );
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

export async function getLiquefactionData(
  pgaG: number = 1.05,
  region: string = 'antakya',
  magnitude: number = 7.8
): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/collections/liquefaction-zones/items?pga_g=${pgaG}&magnitude=${magnitude}&region=${encodeURIComponent(region)}`
    );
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
// Critical Infrastructure and Emergency Lifelines
// -------------------------------------------------------------

export async function getCriticalInfrastructureData(
  pgaG: number = 1.05,
  region: 'antakya' | 'istanbul' = 'antakya'
): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/infrastructure/critical?current_pga_g=${pgaG}&region=${region}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }

  // Fallback critical facilities
  const rawFacilities: Array<{
    id: string;
    name: string;
    type: 'hospital' | 'fire_station' | 'bridge' | 'shelter' | 'crisis_center';
    lat: number;
    lon: number;
    capacity: number;
    code: string;
    isolated: boolean;
    thresh: number;
  }> = [
    { id: 'FAC-HOSP-01', name: 'Hatay Eğitim ve Araştırma Sahra Hastanesi', type: 'hospital', lat: 36.2165, lon: 36.1428, capacity: 450, code: '2018-TBDY', isolated: true, thresh: 1.20 },
    { id: 'FAC-HOSP-02', name: 'Mustafa Kemal Ünv. Sağlık ve Uygulama Hastanesi', type: 'hospital', lat: 36.3260, lon: 36.1950, capacity: 600, code: '2007-DBYBHY', isolated: false, thresh: 0.75 },
    { id: 'FAC-HOSP-03', name: 'Antakya Devlet Hastanesi Tarihi Merkez', type: 'hospital', lat: 36.2080, lon: 36.1610, capacity: 120, code: 'Pre-1999', isolated: false, thresh: 0.40 },
    { id: 'FAC-FIRE-01', name: 'Hatay İtfaiye Daire Başkanlığı Ana İstasyon', type: 'fire_station', lat: 36.2120, lon: 36.1520, capacity: 18, code: '2007-DBYBHY', isolated: false, thresh: 0.80 },
    { id: 'FAC-CRISIS-01', name: 'AFAD Hatay İl Afet ve Acil Durum Merkezi', type: 'crisis_center', lat: 36.2250, lon: 36.1680, capacity: 200, code: '2018-TBDY', isolated: true, thresh: 1.40 },
    { id: 'FAC-BRG-01', name: 'Asi Nehri Cumhuriyet Ana Ulaşım Köprüsü', type: 'bridge', lat: 36.2045, lon: 36.1592, capacity: 4, code: '2007-DBYBHY', isolated: false, thresh: 0.70 },
    { id: 'FAC-BRG-02', name: 'Tarihi Antakya Taş Köprü Aksı', type: 'bridge', lat: 36.2020, lon: 36.1605, capacity: 2, code: 'Pre-1999', isolated: false, thresh: 0.45 },
    { id: 'FAC-SHELTER-01', name: 'Atatürk Parkı Acil Sahra Toplanma Alanı', type: 'shelter', lat: 36.2005, lon: 36.1550, capacity: 8500, code: 'Açık Alan', isolated: false, thresh: 2.50 },
    { id: 'FAC-SHELTER-02', name: 'Antakya Fuar Alanı Konteyner Kenti', type: 'shelter', lat: 36.2280, lon: 36.1620, capacity: 14000, code: 'Konteyner Kenti', isolated: false, thresh: 2.20 },
  ];

  const features: GeoJSON.Feature[] = rawFacilities.map((f) => {
    const ratio = pgaG / f.thresh;
    let statusLabel = 'Operasyonel';
    let badgeClass = 'status-online';
    let prob = parseFloat((ratio * 0.2).toFixed(2));
    if (ratio >= 1.15) {
      statusLabel = 'Kritik Hasar / Devre Dışı';
      badgeClass = 'status-critical';
      prob = parseFloat(Math.min(0.99, 0.85 + (ratio - 1.15) * 0.4).toFixed(2));
    } else if (ratio >= 0.70) {
      statusLabel = 'Kısmi Hasarlı / Kesintili';
      badgeClass = 'status-warning';
      prob = parseFloat(Math.min(0.85, 0.2 + (ratio - 0.70) * 1.5).toFixed(2));
    }

    return {
      type: 'Feature',
      id: f.id,
      geometry: {
        type: 'Point',
        coordinates: [f.lon, f.lat],
      },
      properties: {
        facility_id: f.id,
        name: f.name,
        facility_type: f.type,
        capacity: f.capacity,
        seismic_design_code: f.code,
        has_seismic_isolation: f.isolated,
        pga_damage_threshold_g: f.thresh,
        current_pga_g: pgaG,
        status_label: statusLabel,
        badge_class: badgeClass,
        disruption_probability: prob,
      },
    };
  });

  return {
    type: 'FeatureCollection',
    features,
  };
}

// -------------------------------------------------------------
// TBDY-2018 Spectrum & Executive Municipal Report API
// -------------------------------------------------------------

export async function fetchTbdySpectrum(params: {
  ss?: number;
  s1?: number;
  site_class?: string;
  r_factor?: number;
  i_factor?: number;
  building_height_m?: number;
  structural_system?: string;
}): Promise<Tbdy2018SpectrumResponse> {
  const payload = {
    ss: params.ss ?? 1.50,
    s1: params.s1 ?? 0.45,
    site_class: params.site_class ?? 'ZD',
    r_factor: params.r_factor ?? 7.0,
    i_factor: params.i_factor ?? 1.0,
    building_height_m: params.building_height_m ?? 24.0,
    structural_system: params.structural_system ?? 'rc_frame',
  };

  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/spectrum/tbdy2018`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }

  // Fallback client calculation if backend is unreachable
  const sds = payload.ss * (payload.site_class === 'ZD' ? 1.25 : 1.0);
  const sd1 = payload.s1 * (payload.site_class === 'ZD' ? 1.85 : 1.4);
  const ta = 0.2 * (sd1 / sds);
  const tb = sd1 / sds;
  const t1 = 0.075 * Math.pow(payload.building_height_m, 0.75);

  const points = [];
  for (let t = 0; t <= 3.5; t += 0.05) {
    let sa_e = sds;
    if (t < ta) sa_e = (0.4 + 0.6 * (t / ta)) * sds;
    else if (t > tb) sa_e = sd1 / t;
    const ra = t > tb ? payload.r_factor : 1.0 + (payload.r_factor - 1) * (t / tb);
    points.push({ period_sec: parseFloat(t.toFixed(2)), sa_e: parseFloat(sa_e.toFixed(3)), sa_r: parseFloat((sa_e / ra).toFixed(3)) });
  }

  return {
    ss: payload.ss,
    s1: payload.s1,
    site_class: payload.site_class,
    fs: 1.25,
    f1: 1.85,
    sds: parseFloat(sds.toFixed(3)),
    sd1: parseFloat(sd1.toFixed(3)),
    ta: parseFloat(ta.toFixed(3)),
    tb: parseFloat(tb.toFixed(3)),
    tl: 6.0,
    r_factor: payload.r_factor,
    i_factor: payload.i_factor,
    building_period: parseFloat(t1.toFixed(3)),
    sa_elastic_demand: parseFloat((t1 <= tb ? sds : sd1 / t1).toFixed(3)),
    sa_reduced_design: parseFloat(((t1 <= tb ? sds : sd1 / t1) / payload.r_factor).toFixed(3)),
    base_shear_ratio: parseFloat(Math.max(0.04 * sds, (t1 <= tb ? sds : sd1 / t1) / payload.r_factor).toFixed(3)),
    points,
  };
}

export async function fetchExecutiveReport(
  pgaG: number = 1.05,
  scenarioName: string = '6 Şubat 2023 Pazarcık Depremi (Mw 7.8)',
  region?: 'antakya' | 'istanbul',
  magnitude?: number
): Promise<ExecutiveReportData> {
  if (region) {
    try {
      const qs = new URLSearchParams({
        magnitude: String(magnitude ?? (region === 'istanbul' ? 7.5 : 7.8)),
        scenario_name: scenarioName,
      });
      const panelRes = await fetch(
        `${API_BASE_URL}/api/v1/city/operations/${region}/panel/executive?${qs.toString()}`
      );
      if (panelRes.ok) {
        return await panelRes.json();
      }
    } catch {
      // fall through to legacy summary endpoint
    }
  }
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/report/executive-summary`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pga_g: pgaG, scenario_name: scenarioName }),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }

  // Fallback client-side report
  return {
    report_title: 'T.C. AFAD & HATAY BÜYÜKŞEHİR BELEDİYESİ AFET HASAR TESPİT RAPORU',
    scenario_name: scenarioName,
    generation_timestamp: new Date().toLocaleString('tr-TR'),
    total_buildings_analyzed: 120,
    damage_distribution: {
      D0_None: 15,
      D1_Slight: 35,
      D2_Moderate: 28,
      D3_Extensive: 22,
      D4_Collapse: 20,
    },
    collapse_rate_percent: 16.7,
    total_population_affected: 2840,
    estimated_fatalities: 184,
    estimated_severe_injuries: 644,
    estimated_displaced_persons: 1240,
    required_tents_containers: 295,
    debris_volume_m3: 184000,
    debris_weight_tons: 294400,
    road_blockage_km: 2.15,
    critical_facilities_summary: {
      total: 9,
      breakdown: { operational: 4, warning: 3, critical: 2 },
    },
    sar_priority_zones: [
      {
        zone_id: 'SAR-ZONE-01',
        name: 'Asi Nehri Batı Yakası (Cebrail & Odabaşı Aksı)',
        center: [36.155, 36.21],
        urgency_level: 'ACİL - SEVİYE 1 (KRİTİK)',
        collapsed_buildings: 11,
        estimated_trapped: 330,
        heavy_machinery_required: 32,
        recommended_action: 'Akustik dinleme, termal kamera ile canlı arama ve hidrolik kesici konuşlandırması.',
      },
      {
        zone_id: 'SAR-ZONE-02',
        name: 'Tarihi Antakya & Habib-i Neccar Yamaçları',
        center: [36.164, 36.2],
        urgency_level: 'ACİL - SEVİYE 1 (KRİTİK)',
        collapsed_buildings: 6,
        estimated_trapped: 165,
        heavy_machinery_required: 18,
        recommended_action: 'Dar sokaklar nedeniyle hafif arama kurtarma timleri ve mini ekskavatör sevki.',
      },
      {
        zone_id: 'SAR-ZONE-03',
        name: 'Sümerler & Armutlu Güneydoğu Bölgesi',
        center: [36.151, 36.192],
        urgency_level: 'YÜKSEK - SEVİYE 2',
        collapsed_buildings: 3,
        estimated_trapped: 85,
        heavy_machinery_required: 12,
        recommended_action: 'Gaz kaçağı kontrolü, ikincil yangın önleme ve çadır kente tahliye koridoru açma.',
      },
    ],
    direct_economic_loss_try: 845000000,
    direct_economic_loss_usd: 24700000,
  };
}

// -------------------------------------------------------------
// Geotechnical Boreholes & 4D Wave Propagation API
// -------------------------------------------------------------

export async function fetchBoreholes(
  pgaG: number = 1.05,
  region: 'antakya' | 'istanbul' = 'antakya'
): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/geotech/boreholes?current_pga_g=${pgaG}&region=${region}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }

  // Fallback calibrated boreholes
  const raw =
    region === 'istanbul'
      ? [
          { id: 'IST-01', name: 'Sondaj IST-01 (Avcılar / Ambarlı Sahil)', lat: 40.9775, lon: 28.7165, site: 'ZE', vs30: 196, lpi: 14.5, cat: 'Yüksek Sıvılaşma' },
          { id: 'IST-02', name: 'Sondaj IST-02 (Bakırköy / Ataköy Sahil)', lat: 40.9765, lon: 28.8690, site: 'ZD', vs30: 224, lpi: 11.2, cat: 'Yüksek Sıvılaşma' },
          { id: 'IST-03', name: 'Sondaj IST-03 (Zeytinburnu / Kazlıçeşme)', lat: 40.9895, lon: 28.9065, site: 'ZD', vs30: 238, lpi: 9.8, cat: 'Yüksek Sıvılaşma' },
          { id: 'IST-04', name: 'Sondaj IST-04 (Küçükçekmece Göl Havzası)', lat: 40.9960, lon: 28.7740, site: 'ZE', vs30: 168, lpi: 21.4, cat: 'Çok Yüksek Sıvılaşma' },
          { id: 'IST-05', name: 'Sondaj IST-05 (Maltepe / Dragos Sahil)', lat: 40.9245, lon: 29.1310, site: 'ZC', vs30: 365, lpi: 1.8, cat: 'Düşük Sıvılaşma' },
          { id: 'IST-06', name: 'Sondaj IST-06 (Tuzla Tersane / Aydınlı)', lat: 40.8220, lon: 29.2980, site: 'ZD', vs30: 268, lpi: 6.4, cat: 'Yüksek Sıvılaşma' },
        ]
      : [
          { id: 'SK-01', name: 'Sondaj SK-01 (Asi Taşkın Yatağı / Sümerler)', lat: 36.2025, lon: 36.1595, site: 'ZD', vs30: 215, lpi: 18.4, cat: 'Çok Yüksek Sıvılaşma' },
          { id: 'SK-02', name: 'Sondaj SK-02 (Cebrail / Rönesans Civarı)', lat: 36.2110, lon: 36.1540, site: 'ZE', vs30: 175, lpi: 22.1, cat: 'Çok Yüksek Sıvılaşma' },
          { id: 'SK-03', name: 'Sondaj SK-03 (Atatürk Parkı Sahra Alanı)', lat: 36.2005, lon: 36.1545, site: 'ZD', vs30: 245, lpi: 8.6, cat: 'Yüksek Sıvılaşma' },
          { id: 'SK-04', name: 'Sondaj SK-04 (Kurtuluş Caddesi & Tarihi Merkez)', lat: 36.2040, lon: 36.1630, site: 'ZC', vs30: 395, lpi: 2.1, cat: 'Düşük Sıvılaşma' },
          { id: 'SK-05', name: 'Sondaj SK-05 (Habib-i Neccar Dağ Yamacı)', lat: 36.1980, lon: 36.1720, site: 'ZA', vs30: 840, lpi: 0.0, cat: 'Sıvılaşma Riski Yok' },
          { id: 'SK-06', name: 'Sondaj SK-06 (Defne / Armutlu Girişi)', lat: 36.1920, lon: 36.1510, site: 'ZD', vs30: 210, lpi: 14.2, cat: 'Yüksek Sıvılaşma' },
        ];

  return {
    type: 'FeatureCollection',
    features: raw.map((b) => ({
      type: 'Feature',
      id: b.id,
      geometry: { type: 'Point', coordinates: [b.lon, b.lat] },
      properties: {
        borehole_id: b.id,
        name: b.name,
        tbdy_site_class: b.site,
        vs30_ms: b.vs30,
        lpi_score: b.lpi,
        lpi_hazard_category: b.cat,
        total_depth_m: 30.0,
      },
    })),
  };
}

export async function fetchBoreholeDetail(boreholeId: string, pgaG: number = 1.05): Promise<BoreholeLog> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/geotech/borehole/${boreholeId}?current_pga_g=${pgaG}`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }

  // Fallback single borehole detail
  return {
    id: boreholeId,
    name: `Sondaj ${boreholeId} (Antakya Asi Havzası)`,
    location_desc: 'Asi Nehri alüvyon taşkın ovası derin jeoteknik sondajı',
    lat: 36.2025,
    lon: 36.1595,
    elevation_m: 84.0,
    groundwater_table_m: 1.2,
    total_depth_m: 30.0,
    tbdy_site_class: 'ZD',
    vs30_ms: 215.0,
    lpi_score: 18.4,
    lpi_hazard_category: 'Çok Yüksek Sıvılaşma Riski (LPI > 15)',
    layers: [
      { depth_top_m: 0.0, depth_bottom_m: 2.0, soil_type: 'Nebati Toprak & Yüzeysel Dolgu', soil_symbol: 'ML', spt_n60: 8, vs_ms: 160, unit_weight_kn_m3: 17.5, is_saturated: false, is_liquefiable: false, fs_liq: 3.0 },
      { depth_top_m: 2.0, depth_bottom_m: 6.0, soil_type: 'Yumuşak Siltli Kil', soil_symbol: 'CL', spt_n60: 5, vs_ms: 140, unit_weight_kn_m3: 18.0, is_saturated: true, is_liquefiable: false, fs_liq: 3.0 },
      { depth_top_m: 6.0, depth_bottom_m: 14.0, soil_type: 'Gevşek Suya Doygun İnce Kum (Sıvılaşabilir)', soil_symbol: 'SP', spt_n60: 5, vs_ms: 130, unit_weight_kn_m3: 19.0, is_saturated: true, is_liquefiable: true, fs_liq: 0.42 },
      { depth_top_m: 14.0, depth_bottom_m: 22.0, soil_type: 'Orta Sıkı Çakıllı Kum', soil_symbol: 'SW', spt_n60: 14, vs_ms: 210, unit_weight_kn_m3: 19.5, is_saturated: true, is_liquefiable: false, fs_liq: 1.28 },
      { depth_top_m: 22.0, depth_bottom_m: 30.0, soil_type: 'Sıkı İri Çakıl Tabakası', soil_symbol: 'GW', spt_n60: 28, vs_ms: 380, unit_weight_kn_m3: 20.5, is_saturated: true, is_liquefiable: false, fs_liq: 2.80 },
    ],
  };
}

export async function fetchWavePropagationState(
  elapsedSec: number,
  pgaG: number = 1.05,
  epicenter: [number, number] = [37.043, 37.288],
  region: string = 'antakya'
): Promise<WavePropagationState> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/simulation/wavefront`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        elapsed_time_sec: elapsedSec,
        pga_g: pgaG,
        epicenter_lon: epicenter[0],
        epicenter_lat: epicenter[1],
        region,
      }),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }

  // Client-side fallback wave kinematics
  const t = Math.max(0, Math.min(90, elapsedSec));
  const rp = t * 6.0;
  const rs = Math.max(0, (t - 2.0) * 3.5);
  const rsurf = Math.max(0, (t - 5.0) * 2.9);

  const samples = [];
  for (let s = 0; s <= 90; s += 0.5) {
    const tau = s - 41.0;
    const accel = tau > 0 ? pgaG * 981 * Math.exp(-0.09 * tau) * Math.sin(2 * Math.PI * 0.8 * tau) : 10 * Math.sin(s);
    samples.push({ time_sec: s, accel_gal: parseFloat(accel.toFixed(1)), velocity_cm_s: parseFloat((accel / 7.5).toFixed(1)), displacement_cm: parseFloat((accel / 45).toFixed(1)) });
  }

  const curr = samples[Math.min(samples.length - 1, Math.floor(t / 0.5))];

  return {
    elapsed_time_sec: t,
    max_duration_sec: 90,
    rupture_front_lon: 37.043 - (t * 0.015),
    rupture_front_lat: 37.288 - (t * 0.012),
    rupture_length_km: Math.min(280, t * 2.8),
    is_rupture_active: t <= 55,
    wavefronts: [
      { wave_type: 'P-Wave (Boyuna Basınç Dalgası)', radius_km: rp, current_velocity_km_s: 6.0, center_lon: 37.043, center_lat: 37.288 },
      { wave_type: 'S-Wave (Enine Yıkıcı Kesme Dalgası)', radius_km: rs, current_velocity_km_s: 3.5, center_lon: 37.043, center_lat: 37.288 },
      { wave_type: 'Surface Wave (Yüzey Dalgası)', radius_km: rsurf, current_velocity_km_s: 2.9, center_lon: 37.043, center_lat: 37.288 },
    ],
    instantaneous_station_accel_gal: curr.accel_gal,
    instantaneous_station_velocity_cms: curr.velocity_cm_s,
    waveform_trace: samples,
  };
}

// -------------------------------------------------------------
// Combined Scenario Hazard Evaluation
// -------------------------------------------------------------

export async function loadScenarioData(scenario: EarthquakeScenario, customPga?: number): Promise<{
  shakeMap: GeoJSON.FeatureCollection;
  insarDpm: GeoJSON.FeatureCollection;
  buildings: GeoJSON.FeatureCollection;
  buildingList: BuildingInventoryItem[];
  criticalInfrastructure: GeoJSON.FeatureCollection;
  boreholes: GeoJSON.FeatureCollection;
  utilities: GeoJSON.FeatureCollection;
  usarOperations: GeoJSON.FeatureCollection;
  shmSensors: GeoJSON.FeatureCollection;
  isochrones: GeoJSON.FeatureCollection;
  faultLines: GeoJSON.FeatureCollection;
  stations: GeoJSON.FeatureCollection;
  liquefaction: GeoJSON.FeatureCollection;
  metrics: HazardMetrics;
  isLiveApi: boolean;
  cityScale: CityScaleState | null;
}> {
  const isLive = await checkApiHealth();
  const desktopMode = isTauriDesktop();
  const region: 'antakya' | 'istanbul' =
    scenario.region ?? (scenario.id === 'marmara' ? 'istanbul' : 'antakya');
  const stationEventKey =
    scenario.id === 'elbistan' ? 'elbistan' : scenario.id === 'defne' ? 'defne' : 'pazarcik';

  const targetCenter: [number, number] =
    scenario.id === 'marmara'
      ? [28.877, 40.980]
      : scenario.id === 'custom' &&
          getDistanceKm(scenario.epicenter[0], scenario.epicenter[1], 36.160, 36.202) > 80
        ? scenario.epicenter
        : [36.160, 36.202];

  // 1. ShakeMap + Full-City Rust Risk Engine (in parallel when live/desktop)
  const cityPromise: Promise<CityScaleAssessResponse | null> =
    isLive || desktopMode ? runCityScaleAssessment(region, scenario) : Promise.resolve(null);
  const shakeMap = await getShakeMapData(scenario);

  // Derive local PGA at target evaluation center [lon, lat]
  let localPga = customPga;
  if (localPga === undefined) {
    let nearestDistSq = Infinity;
    let sampledPga: number | undefined;
    if (shakeMap && shakeMap.features) {
      for (const f of shakeMap.features) {
        if (f.geometry && f.geometry.type === 'Point') {
          const coords = (f.geometry as GeoJSON.Point).coordinates;
          const dSq =
            Math.pow(coords[0] - targetCenter[0], 2) + Math.pow(coords[1] - targetCenter[1], 2);
          if (dSq < nearestDistSq) {
            nearestDistSq = dSq;
            sampledPga = f.properties?.pga_g;
          }
        }
      }
    }
    if (sampledPga !== undefined && nearestDistSq < 0.25) {
      localPga = sampledPga;
    } else {
      const faultDist = getFaultDistanceKm(targetCenter[0], targetCenter[1], scenario);
      localPga = computePGA(scenario.magnitude, scenario.depthKm, faultDist);
    }
  }
  const localMmi = pgaToMmi(localPga);

  // 2. InSAR DPM
  const insarRes = await getInsarDpmData(scenario);

  // 3. Full City Assessment (100% stock via Rust/MVT) + Fallback GeoJSON Buildings
  const cityResult = await cityPromise;
  let cityScale: CityScaleState | null = null;
  let buildingRes: {
    geojson: GeoJSON.FeatureCollection;
    total: number;
    collapsed: number;
    fatalities: number;
    buildingList?: BuildingInventoryItem[];
  };
  let initialCityList: BuildingInventoryItem[] = [];

  if (cityResult && cityResult.total_buildings > 0) {
    const tileTemplate = resolveTileUrlTemplate(
      cityResult.region,
      cityResult.scenario_id,
      cityResult.tile_url_template
    );
    cityScale = {
      region: cityResult.region,
      scenarioId: cityResult.scenario_id,
      tileUrlTemplate: tileTemplate,
      totalBuildings: cityResult.total_buildings,
      collapsedBuildings: Math.round(cityResult.collapsed_buildings),
      estimatedFatalities: cityResult.estimated_fatalities,
      economicLossUsd: cityResult.economic_loss_usd,
      collapseP16: cityResult.collapse_p16,
      collapseP84: cityResult.collapse_p84,
      fatalitiesP16: cityResult.fatalities_p16,
      fatalitiesP84: cityResult.fatalities_p84,
      lossUsdP16: cityResult.loss_usd_p16,
      lossUsdP84: cityResult.loss_usd_p84,
    };
    const paged = isLive
      ? await queryCityBuildings(cityResult.region, {
          scenario_id: cityResult.scenario_id,
          limit: 120,
          offset: 0,
        })
      : null;
    initialCityList = paged?.items || [];
    buildingRes = {
      geojson: { type: 'FeatureCollection', features: [] },
      total: cityResult.total_buildings,
      collapsed: Math.round(cityResult.collapsed_buildings),
      fatalities: cityResult.estimated_fatalities,
      buildingList: initialCityList,
    };
  } else {
    buildingRes = await getBuildingDamageData(localPga, region);
  }

  // 4. Critical Infrastructure
  const criticalInfrastructure = await getCriticalInfrastructureData(localPga, region);

  // 5. Geotechnical Boreholes
  const boreholes = await fetchBoreholes(localPga, region);

  // 5b. Underground Utility Lifelines Network (Water & Gas)
  const utilities = await fetchUtilitiesNetwork(localPga, region);

  // 5c. INSARAG / AFAD USAR Operations and Acoustic Pings
  const rawUsar = await getUsarIncidentGeoJson(localPga);
  const usarOperations: GeoJSON.FeatureCollection = rawUsar || {
    type: 'FeatureCollection',
    features: [],
  };

  // 5d. Structural Health Monitoring (SHM) IoT Sensors
  const rawShm = await getShmStationsGeoJson(localPga, region);
  const shmSensors: GeoJSON.FeatureCollection = rawShm || {
    type: 'FeatureCollection',
    features: [],
  };

  // 6. Isochrones
  const isochrones = await getIsochronesData(targetCenter[0], targetCenter[1]);

  // 7. GEM/MTA Faults & AFAD/KOERI Stations
  const faultLines = await getActiveFaultsData();
  const stations = await getStationsData(stationEventKey);

  // 8. Soil Liquefaction
  const liquefaction = await getLiquefactionData(localPga, region, scenario.magnitude);

  const effectiveMaxPga = cityResult && cityResult.max_pga_g > 0 ? cityResult.max_pga_g : localPga;
  const effectiveMmi = pgaToMmi(effectiveMaxPga);
  const collapsedPercent =
    buildingRes.total > 0 ? (buildingRes.collapsed / buildingRes.total) * 100 : 0;

  const metrics: HazardMetrics = {
    maxPga: parseFloat(effectiveMaxPga.toFixed(3)),
    maxMmi: parseFloat(effectiveMmi.toFixed(1)),
    totalBuildings: buildingRes.total,
    collapsedBuildings: buildingRes.collapsed,
    collapsedPercent: parseFloat(collapsedPercent.toFixed(1)),
    estimatedFatalities: buildingRes.fatalities,
    severeCoherenceLossPercent: parseFloat((insarRes.severeRatio * 100).toFixed(1)),
    meanDpm: parseFloat(insarRes.meanDpm.toFixed(3)),
    collapseP16: cityResult?.collapse_p16,
    collapseP84: cityResult?.collapse_p84,
    fatalitiesP16: cityResult?.fatalities_p16,
    fatalitiesP84: cityResult?.fatalities_p84,
    lossUsdP16: cityResult?.loss_usd_p16,
    lossUsdP84: cityResult?.loss_usd_p84,
  };

  return {
    shakeMap,
    insarDpm: insarRes.geojson,
    buildings: buildingRes.geojson,
    buildingList: (buildingRes as any).buildingList || initialCityList,
    criticalInfrastructure,
    boreholes,
    utilities,
    usarOperations,
    shmSensors,
    isochrones,
    faultLines,
    stations,
    liquefaction,
    metrics,
    isLiveApi: isLive || desktopMode,
    cityScale,
  };
}

export async function getLiveSeismicEvents(
  minMagnitude: number = 3.0,
  region: string = 'antakya'
): Promise<LiveSeismicEvent[]> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/seismic/live-events?min_magnitude=${minMagnitude}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      const data = await res.json();
      return data.events || [];
    }
  } catch {
    // fallback gracefully
  }
  return [];
}

export async function getScenarioComparisonMatrix(
  region: string = 'antakya'
): Promise<{
  benchmark_count: number;
  target_region: string;
  comparisons: ScenarioComparisonItem[];
}> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/scenarios/comparison-matrix?region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return {
    benchmark_count: 0,
    target_region: 'Antakya Havzası',
    comparisons: [],
  };
}

export function getExportDownloadUrl(
  type: 'damage' | 'boreholes' | 'facilities' | 'csv' | 'zip',
  pgaG: number = 1.05,
  region: string = 'antakya',
  scenarioId?: string
): string {
  const reg = encodeURIComponent(region);
  const sidParam = scenarioId ? `&scenario_id=${encodeURIComponent(scenarioId)}` : '';
  switch (type) {
    case 'damage':
      return `${API_BASE_URL}/api/v1/export/damage.geojson?pga_g=${pgaG}&region=${reg}${sidParam}`;
    case 'boreholes':
      return `${API_BASE_URL}/api/v1/export/boreholes.geojson?region=${reg}`;
    case 'facilities':
      return `${API_BASE_URL}/api/v1/export/critical-facilities.geojson?pga_g=${pgaG}&region=${reg}`;
    case 'csv':
      return `${API_BASE_URL}/api/v1/export/disaster-summary.csv?pga_g=${pgaG}&region=${reg}${sidParam}`;
    case 'zip':
      return `${API_BASE_URL}/api/v1/export/scenario-pack.zip?pga_g=${pgaG}&region=${reg}${sidParam}`;
  }
}

export async function fetchUtilitiesNetwork(
  pgaG: number = 1.05,
  region: string = 'antakya'
): Promise<GeoJSON.FeatureCollection> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/utilities/network?pga_g=${pgaG}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return {
    type: 'FeatureCollection',
    features: [
      {
        type: 'Feature',
        geometry: {
          type: 'LineString',
          coordinates: [
            [36.142, 36.195],
            [36.148, 36.202],
            [36.155, 36.208],
            [36.162, 36.216],
          ],
        },
        properties: {
          id: 'WAT-01',
          name: 'Asi Sahil Ana İsale Hattı',
          network_type: 'potable_water',
          expected_breaks: 2,
          operational_status: 'DEGRADED',
          color: '#f59e0b',
        },
      },
      {
        type: 'Feature',
        geometry: {
          type: 'LineString',
          coordinates: [
            [36.135, 36.188],
            [36.145, 36.198],
            [36.155, 36.207],
          ],
        },
        properties: {
          id: 'GAS-01',
          name: 'Antakya Doğalgaz Ana Arter',
          network_type: 'natural_gas',
          expected_breaks: 1,
          operational_status: 'OPERATIONAL',
          color: '#10b981',
        },
      },
    ],
  };
}

export async function getUtilitiesSummary(
  pgaG: number = 1.05,
  region: string = 'antakya'
): Promise<UtilityNetworkSummary | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/utilities/summary?pga_g=${pgaG}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getDebrisLogistics(
  pgaG: number = 1.05,
  region?: 'antakya' | 'istanbul',
  magnitude?: number
): Promise<DebrisLogisticsResponse | null> {
  if (region) {
    try {
      const mag = magnitude ?? (region === 'istanbul' ? 7.5 : 7.8);
      const panelRes = await fetch(
        `${API_BASE_URL}/api/v1/city/operations/${region}/panel/debris?magnitude=${mag}`
      );
      if (panelRes.ok) {
        return await panelRes.json();
      }
    } catch {
      // fall through
    }
  }
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/logistics/debris-dispatch?pga_g=${pgaG}`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getSecondaryHazards(
  pgaG: number = 1.05,
  windSpeed: number = 22.0,
  region: string = 'antakya'
): Promise<SecondaryHazardsResponse | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/hazards/secondary-cascade?pga_g=${pgaG}&wind_speed_km_h=${windSpeed}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getRetrofitStrategies(): Promise<RetrofitStrategyData[]> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/retrofit/strategies`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return [];
}

export async function evaluateBuildingRetrofit(params: {
  building_id: string;
  typology: string;
  floors: number;
  total_area_m2: number;
  pga_g: number;
  strategy_id: string;
}): Promise<BuildingRetrofitAnalysisData | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/retrofit/evaluate-building`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getRetrofitPortfolio(
  pgaG: number = 1.05,
  buildingCount: number = 1500
): Promise<PortfolioMitigationResponse | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/retrofit/portfolio?pga_g=${pgaG}&building_count=${buildingCount}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getRemediationTechniques(): Promise<SoilRemediationTechniqueData[]> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/geotech/remediation-techniques`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return [];
}

export async function applyGroundRemediation(params: {
  borehole_id: string;
  technique_id: string;
  pga_g: number;
}): Promise<RemediatedBoreholeData | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/geotech/remediate-borehole`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getUsarIncidentBoard(
  pgaG: number = 1.05,
  region?: 'antakya' | 'istanbul',
  magnitude?: number
): Promise<UsarIncidentBoardData | null> {
  if (region) {
    try {
      const mag = magnitude ?? (region === 'istanbul' ? 7.5 : 7.8);
      const panelRes = await fetch(
        `${API_BASE_URL}/api/v1/city/operations/${region}/panel/usar?magnitude=${mag}`
      );
      if (panelRes.ok) {
        return await panelRes.json();
      }
    } catch {
      // fall through
    }
  }
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/sar/incident-board?pga_g=${pgaG}`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getUsarIncidentGeoJson(
  pgaG: number = 1.05
): Promise<GeoJSON.FeatureCollection | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/sar/incident-geojson?pga_g=${pgaG}`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getShmStations(
  pgaG: number = 1.05,
  region: string = 'antakya'
): Promise<ShmStationData[]> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/shm/stations?pga_g=${pgaG}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return [];
}

export async function getShmStationsGeoJson(
  pgaG: number = 1.05,
  region: string = 'antakya'
): Promise<GeoJSON.FeatureCollection | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/shm/stations-geojson?pga_g=${pgaG}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getShmNetworkSummary(
  pgaG: number = 1.05,
  region: string = 'antakya'
): Promise<ShmNetworkSummaryData | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/shm/summary?pga_g=${pgaG}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export const getShmSummary = getShmNetworkSummary;

export async function getShmTelemetry(
  stationId: string,
  pgaG: number = 1.05,
  region: string = 'all'
): Promise<ShmTelemetryDetailData | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/shm/telemetry/${encodeURIComponent(stationId)}?pga_g=${pgaG}&region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getStratigraphyProfile(
  lat: number = 36.202,
  lon: number = 36.160,
  region?: string
): Promise<SyntheticBoreholeProfileData | null> {
  try {
    const regParam = region ? `&region=${encodeURIComponent(region)}` : '';
    const res = await fetch(
      `${API_BASE_URL}/api/v1/geotech/stratigraphy/profile?lat=${lat}&lon=${lon}${regParam}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getStratigraphyFence(
  region: string = 'antakya'
): Promise<FenceDiagramResultData | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/geotech/stratigraphy/3d-fence?region=${encodeURIComponent(region)}`
    );
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function getShelterOptimization(
  pgaG: number = 1.05,
  region?: 'antakya' | 'istanbul',
  magnitude?: number
): Promise<ShelterOptimizationPlanData | null> {
  if (region) {
    try {
      const mag = magnitude ?? (region === 'istanbul' ? 7.5 : 7.8);
      const panelRes = await fetch(
        `${API_BASE_URL}/api/v1/city/operations/${region}/panel/shelter?magnitude=${mag}`
      );
      if (panelRes.ok) {
        return await panelRes.json();
      }
    } catch {
      // fall through
    }
  }
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/shelter/optimization?pga_g=${pgaG}`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetchRealEvacuationRoute(params: {
  origin_lon: number;
  origin_lat: number;
  dest_lon: number;
  dest_lat: number;
  pga_g: number;
  debris_cleared: boolean;
  region?: 'antakya' | 'istanbul';
}): Promise<RealEvacuationRouteResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/routing/evacuate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        origin_lon: params.origin_lon,
        origin_lat: params.origin_lat,
        dest_lon: params.dest_lon,
        dest_lat: params.dest_lat,
        pga_g: params.pga_g,
        debris_cleared: params.debris_cleared,
        region: params.region ?? 'antakya',
        num_realizations: 80,
      }),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetchTopographicTransect(
  coords?: Array<[number, number]>,
  pgaG: number = 1.05,
  region: string = 'antakya'
): Promise<TopographicTransectResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/geotech/transect`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        coords: coords && coords.length >= 2 ? coords : null,
        num_points: 60,
        pga_g: pgaG,
        region,
      }),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetchServerResponseSpectrum(params: {
  magnitude: number;
  depth_km: number;
  lat: number;
  lon: number;
  epicenter_lat?: number;
  epicenter_lon?: number;
  vs30?: number;
}): Promise<ServerResponseSpectrumResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/shakemap/response-spectrum`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        magnitude: params.magnitude,
        depth_km: params.depth_km,
        lat: params.lat,
        lon: params.lon,
        epicenter_lat: params.epicenter_lat,
        epicenter_lon: params.epicenter_lon,
        vs30: params.vs30 ?? 360.0,
        s_ds: 1.5,
        s_d1: 0.45,
      }),
    });
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetchDataProvenance(): Promise<DataProvenanceResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/data/provenance`);
    if (res.ok) {
      return await res.json();
    }
  } catch {
    // fallback
  }
  return null;
}

export async function runAftershockSequence(params: {
  region: 'antakya' | 'istanbul';
  base_scenario_id: string;
  aftershock_mag: number;
  fault_trace?: Array<[number, number]>;
  occupancy?: 'NIGHT' | 'DAY' | 'COMMUTE';
  enable_directivity?: boolean;
}): Promise<AftershockSequenceResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/aftershock-sequence`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    });
    if (res.ok) {
      return (await res.json()) as AftershockSequenceResponse;
    }
  } catch {
    // fallback
  }
  return null;
}

export async function optimizeCityRetrofit(params: {
  region: 'antakya' | 'istanbul';
  scenario_id?: string;
  budget_usd: number;
  strategy: string;
  max_clusters?: number;
}): Promise<RetrofitOptimizeResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/retrofit-optimize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        region: params.region,
        scenario_id: params.scenario_id ?? 'default',
        budget_usd: params.budget_usd,
        strategy: params.strategy,
        max_clusters: params.max_clusters ?? 30,
      }),
    });
    if (res.ok) {
      return (await res.json()) as RetrofitOptimizeResponse;
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetchCityMultiHazard(params: {
  region: 'antakya' | 'istanbul';
  scenario_id?: string;
  tsunami_runup_m: number;
  wind_speed_kmh: number;
  wind_dir_deg?: number;
}): Promise<CityMultiHazardResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/multi-hazard`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        region: params.region,
        scenario_id: params.scenario_id ?? 'default',
        tsunami_runup_m: params.tsunami_runup_m,
        wind_speed_kmh: params.wind_speed_kmh,
        wind_dir_deg: params.wind_dir_deg ?? 270,
      }),
    });
    if (res.ok) {
      return (await res.json()) as CityMultiHazardResponse;
    }
    notifyApiError(`Çoklu tehlike hesabı başarısız (HTTP ${res.status})`);
  } catch {
    notifyApiError('Çoklu tehlike servisine ulaşılamadı');
  }
  return null;
}

export async function submitFieldInspection(
  params: {
    region: string;
    building_id: string;
    atc20_tag: 'GREEN' | 'YELLOW' | 'RED';
    observed_ds: number;
    inspector_id?: string;
    predicted_collapse_prob?: number;
    notes?: string;
  },
  onStatus?: (status: number) => void
): Promise<FieldInspectionRecord | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/field/inspections`, {
      method: 'POST',
      headers: buildApiHeaders(true),
      body: JSON.stringify(params),
    });
    onStatus?.(res.status);
    if (res.ok) {
      return (await res.json()) as FieldInspectionRecord;
    }
    notifyApiError(
      res.status === 401
        ? 'Saha denetimi kaydetmek için geçerli X-API-Key gerekli (HTTP 401)'
        : `Saha denetimi kaydedilemedi (HTTP ${res.status})`
    );
  } catch {
    notifyApiError('Saha denetim servisine bağlanılamadı');
  }
  return null;
}

export async function listFieldInspections(
  region?: string,
  limit: number = 50,
  onStatus?: (status: number) => void
): Promise<FieldInspectionRecord[]> {
  try {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (region) qs.set('region', region);
    const res = await fetch(`${API_BASE_URL}/api/v1/field/inspections?${qs.toString()}`, {
      headers: buildApiHeaders(false),
    });
    onStatus?.(res.status);
    if (res.ok) {
      const data = await res.json();
      return (data.items || []) as FieldInspectionRecord[];
    }
    if (res.status === 401) {
      notifyApiError('Saha kayıtlarına erişim için X-API-Key gerekli (HTTP 401)');
    }
  } catch {
    // fallback
  }
  return [];
}

export async function fetchFieldCalibration(
  region: string,
  onStatus?: (status: number) => void
): Promise<FieldCalibrationResponse | null> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/api/v1/field/calibration?region=${encodeURIComponent(region)}`,
      { headers: buildApiHeaders(false) }
    );
    onStatus?.(res.status);
    if (res.ok) {
      return (await res.json()) as FieldCalibrationResponse;
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetchAntakya2023Validation(
  threshold: number = 0.5,
  fastMode: boolean = true,
  refresh: boolean = false
): Promise<ValidationResponse | null> {
  try {
    const qs = new URLSearchParams({
      threshold: threshold.toFixed(2),
      fast_mode: String(fastMode),
      refresh: String(refresh),
    });
    const res = await fetch(`${API_BASE_URL}/api/v1/validation/antakya-2023?${qs.toString()}`);
    if (res.ok) {
      return (await res.json()) as ValidationResponse;
    }
    notifyApiError(`Doğrulama kıyaslaması alınamadı (HTTP ${res.status})`);
  } catch {
    notifyApiError('Doğrulama servisine ulaşılamadı');
  }
  return null;
}

export async function fetchCityRegions(): Promise<CityRegionDescriptor[]> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/regions`);
    if (res.ok) {
      const data = await res.json();
      return (data.regions || []) as CityRegionDescriptor[];
    }
  } catch {
    // fallback
  }
  return [];
}

export async function submitRegionIngest(params: {
  region: string;
  bbox?: [number, number, number, number];
}): Promise<CityIngestJobStatus | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/regions/ingest`, {
      method: 'POST',
      headers: buildApiHeaders(true),
      body: JSON.stringify(params),
    });
    if (res.ok) {
      return (await res.json()) as CityIngestJobStatus;
    }
    const errBody = await res.json().catch(() => null);
    notifyApiError(
      errBody?.detail
        ? `Bölge indirme hatası: ${errBody.detail}`
        : `Bölge indirme başlatılamadı (HTTP ${res.status})`
    );
  } catch {
    notifyApiError('Bölge indirme servisine ulaşılamadı');
  }
  return null;
}

export async function fetchCityJobStatus(jobId: string): Promise<CityIngestJobStatus | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/city/jobs/${encodeURIComponent(jobId)}`);
    if (res.ok) {
      return (await res.json()) as CityIngestJobStatus;
    }
  } catch {
    // fallback
  }
  return null;
}

export async function fetch2023MultiEventStationBenchmark(
  refresh: boolean = false
): Promise<MultiEvent2023BenchmarkResponse | null> {
  try {
    const qs = refresh ? '?refresh=true' : '';
    const res = await fetch(`${API_BASE_URL}/api/v1/validation/2023-stations${qs}`);
    if (res.ok) {
      return (await res.json()) as MultiEvent2023BenchmarkResponse;
    }
  } catch {
    // fallback
  }
  return null;
}

