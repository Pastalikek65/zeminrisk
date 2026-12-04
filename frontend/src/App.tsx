import React, { useEffect, useRef, useState, useCallback, lazy, Suspense } from 'react';
import maplibregl, {
  Map as MapLibreMap,
  NavigationControl,
  ScaleControl,
  FullscreenControl,
  Popup,
} from 'maplibre-gl';
import { Header } from './components/Header';
import { MetricsPanel } from './components/MetricsPanel';
import { LayerControls } from './components/LayerControls';
import { ScenarioSelector } from './components/ScenarioSelector';
import { Legend } from './components/Legend';
import { GisToolbox, GisToolMode } from './components/GisToolbox';

const CustomSimulationModal = lazy(() =>
  import('./components/CustomSimulationModal').then((m) => ({ default: m.CustomSimulationModal }))
);
const ResponseSpectrumModal = lazy(() =>
  import('./components/ResponseSpectrumModal').then((m) => ({ default: m.ResponseSpectrumModal }))
);
const BuildingDossierModal = lazy(() =>
  import('./components/BuildingDossierModal').then((m) => ({ default: m.BuildingDossierModal }))
);
const ExecutiveReportModal = lazy(() =>
  import('./components/ExecutiveReportModal').then((m) => ({ default: m.ExecutiveReportModal }))
);
const BuildingInventoryDrawer = lazy(() =>
  import('./components/BuildingInventoryDrawer').then((m) => ({
    default: m.BuildingInventoryDrawer,
  }))
);
const TransectProfileModal = lazy(() =>
  import('./components/TransectProfileModal').then((m) => ({ default: m.TransectProfileModal }))
);
const BoreholeModal = lazy(() =>
  import('./components/BoreholeModal').then((m) => ({ default: m.BoreholeModal }))
);
const WavePropagationPlayer = lazy(() =>
  import('./components/WavePropagationPlayer').then((m) => ({ default: m.WavePropagationPlayer }))
);
const EvacuationRouteDrawer = lazy(() =>
  import('./components/EvacuationRouteDrawer').then((m) => ({ default: m.EvacuationRouteDrawer }))
);
const LiveSeismicDrawer = lazy(() =>
  import('./components/LiveSeismicDrawer').then((m) => ({ default: m.LiveSeismicDrawer }))
);
const ExportDataModal = lazy(() =>
  import('./components/ExportDataModal').then((m) => ({ default: m.ExportDataModal }))
);
const ScenarioCompareModal = lazy(() =>
  import('./components/ScenarioCompareModal').then((m) => ({ default: m.ScenarioCompareModal }))
);
const DebrisLogisticsModal = lazy(() =>
  import('./components/DebrisLogisticsModal').then((m) => ({ default: m.DebrisLogisticsModal }))
);
const SecondaryHazardsModal = lazy(() =>
  import('./components/SecondaryHazardsModal').then((m) => ({ default: m.SecondaryHazardsModal }))
);
const CinematicTourWidget = lazy(() =>
  import('./components/CinematicTourWidget').then((m) => ({ default: m.CinematicTourWidget }))
);
const RetrofitModal = lazy(() =>
  import('./components/RetrofitModal').then((m) => ({ default: m.RetrofitModal }))
);
const SoilRemediationModal = lazy(() =>
  import('./components/SoilRemediationModal').then((m) => ({ default: m.SoilRemediationModal }))
);
const UsarCommanderModal = lazy(() =>
  import('./components/UsarCommanderModal').then((m) => ({ default: m.UsarCommanderModal }))
);
const ShmSensorsModal = lazy(() =>
  import('./components/ShmSensorsModal').then((m) => ({ default: m.ShmSensorsModal }))
);
const StratigraphyModal = lazy(() =>
  import('./components/StratigraphyModal').then((m) => ({ default: m.StratigraphyModal }))
);
const ShelterAllocationModal = lazy(() =>
  import('./components/ShelterAllocationModal').then((m) => ({ default: m.ShelterAllocationModal }))
);
const FieldInspectionModal = lazy(() =>
  import('./components/FieldInspectionModal').then((m) => ({ default: m.FieldInspectionModal }))
);
const ValidationModal = lazy(() =>
  import('./components/ValidationModal').then((m) => ({ default: m.ValidationModal }))
);
import {
  EarthquakeScenario,
  HazardMetrics,
  LayerVisibility,
  CustomSimulationParams,
  BuildingInventoryItem,
  WavePropagationState,
  LiveSeismicEvent,
  DataProvenanceResponse,
  RealEvacuationRouteResponse,
  CityScaleState,
  PinnedScenarioSnapshot,
  AftershockSequenceResponse,
} from './types';
import {
  PRESET_SCENARIOS,
  loadScenarioData,
  fetchDataProvenance,
  fetchRealEvacuationRoute,
  fetchCityBuildingDetail,
  fetchCityOpsLayer,
  isTauriDesktop,
  resolveLocalDemTileUrl,
  resolveTileUrlTemplate,
  runAftershockSequence,
  subscribeApiErrors,
} from './services/api';
import { computeScenarioDelta, escapeHtml } from './utils/structural';
import { PROVENANCE_META, renderOriginBadgeHtml } from './utils/provenance';
import {
  AlertCircle,
  Building,
  Activity,
  Compass,
  Download,
  TrendingUp,
  X,
  Zap,
  Pin,
} from 'lucide-react';
import { COMPREHENSIVE_BASEMAP_STYLE, BasemapMode } from './services/basemaps';
import { BasemapSwitcher } from './components/BasemapSwitcher';
import './App.css';

// Haversine distance in meters
function computeDistanceMeters(p1: [number, number], p2: [number, number]): number {
  const R = 6371000;
  const dLat = ((p2[1] - p1[1]) * Math.PI) / 180;
  const dLon = ((p2[0] - p1[0]) * Math.PI) / 180;
  const lat1 = (p1[1] * Math.PI) / 180;
  const lat2 = (p2[1] * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.sin(dLon / 2) * Math.sin(dLon / 2) * Math.cos(lat1) * Math.cos(lat2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return R * c;
}

// Planar polygon area in m²
function computePolygonAreaM2(points: Array<[number, number]>): number {
  if (points.length < 3) return 0;
  const avgLat = (points.reduce((sum, p) => sum + p[1], 0) / points.length) * (Math.PI / 180);
  const kx = 111320 * Math.cos(avgLat);
  const ky = 110540;

  let area = 0;
  for (let i = 0; i < points.length; i++) {
    const j = (i + 1) % points.length;
    const xi = points[i][0] * kx;
    const yi = points[i][1] * ky;
    const xj = points[j][0] * kx;
    const yj = points[j][1] * ky;
    area += xi * yj - xj * yi;
  }
  return Math.abs(area) / 2;
}

// Generate circular polygon for wavefront visualization
function createGeoCircle(center: [number, number], radiusKm: number, steps: number = 48): number[][] {
  const coords: number[][] = [];
  const dLon = radiusKm / 89.0;
  const dLat = radiusKm / 111.0;
  for (let i = 0; i <= steps; i++) {
    const theta = (i / steps) * 2 * Math.PI;
    coords.push([
      center[0] + dLon * Math.cos(theta),
      center[1] + dLat * Math.sin(theta),
    ]);
  }
  return coords;
}

export const App: React.FC = () => {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const popupRef = useRef<Popup | null>(null);

  // Application State
  const [activeScenario, setActiveScenario] = useState<EarthquakeScenario>(PRESET_SCENARIOS[0]);
  const [basemapMode, setBasemapMode] = useState<BasemapMode>(() =>
    isTauriDesktop() || (typeof navigator !== 'undefined' && !navigator.onLine)
      ? 'offline'
      : 'hybrid'
  );
  const [isLiveApi, setIsLiveApi] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [metrics, setMetrics] = useState<HazardMetrics | null>(null);

  // Modals & Panels
  const [isCustomModalOpen, setIsCustomModalOpen] = useState<boolean>(false);
  const [isSpectrumModalOpen, setIsSpectrumModalOpen] = useState<boolean>(false);
  const [isReportModalOpen, setIsReportModalOpen] = useState<boolean>(false);
  const [isInventoryDrawerOpen, setIsInventoryDrawerOpen] = useState<boolean>(false);
  const [isTransectModalOpen, setIsTransectModalOpen] = useState<boolean>(false);
  const [isEvacuationDrawerOpen, setIsEvacuationDrawerOpen] = useState<boolean>(false);
  const [isWavePlayerOpen, setIsWavePlayerOpen] = useState<boolean>(false);
  const [isLiveSeismicOpen, setIsLiveSeismicOpen] = useState<boolean>(false);
  const [isExportModalOpen, setIsExportModalOpen] = useState<boolean>(false);
  const [isCompareModalOpen, setIsCompareModalOpen] = useState<boolean>(false);
  const [is3dTerrainActive, setIs3dTerrainActive] = useState<boolean>(false);
  const [isDebrisModalOpen, setIsDebrisModalOpen] = useState<boolean>(false);
  const [isSecondaryHazardsOpen, setIsSecondaryHazardsOpen] = useState<boolean>(false);
  const [isCinematicTourActive, setIsCinematicTourActive] = useState<boolean>(false);
  const [isRetrofitModalOpen, setIsRetrofitModalOpen] = useState<boolean>(false);
  const [isRemediationModalOpen, setIsRemediationModalOpen] = useState<boolean>(false);
  const [isUsarModalOpen, setIsUsarModalOpen] = useState<boolean>(false);
  const [isShmModalOpen, setIsShmModalOpen] = useState<boolean>(false);
  const [isStratigraphyModalOpen, setIsStratigraphyModalOpen] = useState<boolean>(false);
  const [isShelterModalOpen, setIsShelterModalOpen] = useState<boolean>(false);
  const [isFieldInspectionOpen, setIsFieldInspectionOpen] = useState<boolean>(false);
  const [isValidationModalOpen, setIsValidationModalOpen] = useState<boolean>(false);
  const [apiErrorToast, setApiErrorToast] = useState<string | null>(null);
  const [wave3Overlay, setWave3Overlay] = useState<{
    title: string;
    kind: string;
    count: number;
  } | null>(null);
  const [dataProvenance, setDataProvenance] = useState<DataProvenanceResponse | null>(null);
  const [cityScaleState, setCityScaleState] = useState<CityScaleState | null>(null);
  const [pinnedScenario, setPinnedScenario] = useState<PinnedScenarioSnapshot | null>(null);
  const [aftershockInfo, setAftershockInfo] = useState<AftershockSequenceResponse | null>(null);
  const [isRunningAftershock, setIsRunningAftershock] = useState<boolean>(false);

  // Selected Entities
  const [selectedBuilding, setSelectedBuilding] = useState<BuildingInventoryItem | null>(null);
  const [buildingsList, setBuildingsList] = useState<BuildingInventoryItem[]>([]);
  const [selectedBoreholeId, setSelectedBoreholeId] = useState<string | null>(null);

  // GIS Measurement Tool State
  const [gisToolMode, setGisToolMode] = useState<GisToolMode>('none');
  const gisToolModeRef = useRef<GisToolMode>('none');
  const [measureCoords, setMeasureCoords] = useState<Array<[number, number]>>([]);
  const [measureResult, setMeasureResult] = useState<string | null>(null);

  useEffect(() => {
    gisToolModeRef.current = gisToolMode;
  }, [gisToolMode]);

  useEffect(() => {
    let dismissTimer: number | undefined;
    const unsub = subscribeApiErrors((msg) => {
      setApiErrorToast(msg);
      if (dismissTimer) window.clearTimeout(dismissTimer);
      dismissTimer = window.setTimeout(() => setApiErrorToast(null), 6000);
    });
    return () => {
      unsub();
      if (dismissTimer) window.clearTimeout(dismissTimer);
    };
  }, []);

  const [spectrumData, setSpectrumData] = useState<{
    title: string;
    pga: number;
    highlightPeriod?: number;
  }>({
    title: 'Antakya Central Basin',
    pga: 1.05,
    highlightPeriod: 0.5,
  });

  const [currentCoords, setCurrentCoords] = useState<{ lat: number; lng: number }>({
    lat: 36.202,
    lng: 36.16,
  });

  const [layersVisibility, setLayersVisibility] = useState<LayerVisibility>({
    shakemap: true,
    insar: true,
    buildings3d: true,
    isochrones: true,
    faults: true,
    stations: true,
    liquefaction: true,
    criticalInfrastructure: true,
    boreholes: true,
    utilities: true,
    usarOperations: true,
    shmSensors: true,
    opsRoadBlockage: false,
    opsIsolatedZones: false,
    opsSarSectors: false,
    opsShelters: false,
  });

  const activeRegion: 'antakya' | 'istanbul' =
    cityScaleState?.region ??
    activeScenario.region ??
    (activeScenario.id === 'marmara' ? 'istanbul' : 'antakya');

  const currentDataRef = useRef<{
    shakeMap?: GeoJSON.FeatureCollection;
    insarDpm?: GeoJSON.FeatureCollection;
  }>({});

  const buildingsListRef = useRef<BuildingInventoryItem[]>(buildingsList);
  const cityScaleStateRef = useRef<CityScaleState | null>(cityScaleState);
  const maxPgaRef = useRef<number>(metrics?.maxPga ?? 1.05);
  const isLiveApiRef = useRef<boolean>(isLiveApi);
  const wave3OverlayKindRef = useRef<string | null>(null);

  useEffect(() => {
    buildingsListRef.current = buildingsList;
  }, [buildingsList]);

  useEffect(() => {
    cityScaleStateRef.current = cityScaleState;
  }, [cityScaleState]);

  useEffect(() => {
    maxPgaRef.current = metrics?.maxPga ?? 1.05;
  }, [metrics?.maxPga]);

  useEffect(() => {
    isLiveApiRef.current = isLiveApi;
  }, [isLiveApi]);

  useEffect(() => {
    wave3OverlayKindRef.current = wave3Overlay?.kind ?? null;
  }, [wave3Overlay]);

  const openBuildingDossierById = useCallback(async (buildingId: string) => {
    const match = buildingsListRef.current.find((b) => b.id === buildingId);
    if (match) {
      if (popupRef.current) popupRef.current.remove();
      setSelectedBuilding(match);
      return;
    }
    const cs = cityScaleStateRef.current;
    if (cs) {
      const remote = await fetchCityBuildingDetail(cs.region, buildingId, cs.scenarioId);
      if (remote) {
        if (popupRef.current) popupRef.current.remove();
        setSelectedBuilding(remote);
      }
    }
  }, []);

  useEffect(() => {
    fetchDataProvenance().then((prov) => {
      if (prov) setDataProvenance(prov);
    });
  }, []);

  // Layer toggling
  const handleToggleLayer = (key: keyof LayerVisibility) => {
    setLayersVisibility((prev) => {
      const next = { ...prev, [key]: !prev[key] };
      applyLayerVisibility(next);
      return next;
    });
  };

  const handleToggleAllLayers = (enable: boolean) => {
    const updated: LayerVisibility = {
      shakemap: enable,
      insar: enable,
      buildings3d: enable,
      isochrones: enable,
      faults: enable,
      stations: enable,
      liquefaction: enable,
      criticalInfrastructure: enable,
      boreholes: enable,
      utilities: enable,
      usarOperations: enable,
      shmSensors: enable,
      opsRoadBlockage: enable,
      opsIsolatedZones: enable,
      opsSarSectors: enable,
      opsShelters: enable,
    };
    setLayersVisibility(updated);
    applyLayerVisibility(updated);
  };

  // Sync visibility with MapLibre layers
  const applyLayerVisibility = (vis: LayerVisibility) => {
    const map = mapRef.current;
    if (!map) return;

    const setVis = (layerId: string, visible: boolean) => {
      if (map.getLayer(layerId)) {
        map.setLayoutProperty(layerId, 'visibility', visible ? 'visible' : 'none');
      }
    };

    const hasMvtSource = Boolean(map.getSource('buildings-mvt-source'));
    setVis('shakemap-points', vis.shakemap);
    setVis('shakemap-labels', vis.shakemap);
    setVis('insar-fill', vis.insar);
    setVis('buildings-3d', vis.buildings3d && !hasMvtSource);
    setVis('buildings-mvt-3d', vis.buildings3d && hasMvtSource);
    setVis('buildings-overview-fill', vis.buildings3d && hasMvtSource);
    setVis('isochrones-fill', vis.isochrones);
    setVis('isochrones-line', vis.isochrones);
    setVis('faults-line', vis.faults);
    setVis('faults-glow', vis.faults);
    setVis('stations-circles', vis.stations);
    setVis('stations-pulse', vis.stations);
    setVis('liquefaction-fill', vis.liquefaction);
    setVis('critical-facilities-glow', vis.criticalInfrastructure);
    setVis('critical-facilities-circle', vis.criticalInfrastructure);
    setVis('critical-facilities-labels', vis.criticalInfrastructure);
    setVis('boreholes-glow', vis.boreholes);
    setVis('boreholes-circle', vis.boreholes);
    setVis('boreholes-labels', vis.boreholes);
    setVis('utilities-glow', vis.utilities);
    setVis('utilities-line', vis.utilities);
    setVis('usar-ops-pulse', vis.usarOperations ?? true);
    setVis('usar-ops-circle', vis.usarOperations ?? true);
    setVis('usar-ops-labels', vis.usarOperations ?? true);
    setVis('shm-sensors-glow', vis.shmSensors ?? true);
    setVis('shm-sensors-circle', vis.shmSensors ?? true);
    setVis('shm-sensors-labels', vis.shmSensors ?? true);
    setVis('ops-road-blockage-line', vis.opsRoadBlockage ?? false);
    setVis('ops-isolated-zones-fill', vis.opsIsolatedZones ?? false);
    setVis('ops-isolated-zones-line', vis.opsIsolatedZones ?? false);
    setVis('ops-sar-sectors-fill', vis.opsSarSectors ?? false);
    setVis('ops-sar-sectors-line', vis.opsSarSectors ?? false);
    setVis('ops-shelters-circle', vis.opsShelters ?? false);
    setVis('ops-shelters-labels', vis.opsShelters ?? false);
  };

  // Populate data into MapLibre
  const updateMapData = useCallback(
    (data: {
      shakeMap: GeoJSON.FeatureCollection;
      insarDpm: GeoJSON.FeatureCollection;
      buildings: GeoJSON.FeatureCollection;
      criticalInfrastructure: GeoJSON.FeatureCollection;
      boreholes: GeoJSON.FeatureCollection;
      utilities: GeoJSON.FeatureCollection;
      usarOperations: GeoJSON.FeatureCollection;
      shmSensors: GeoJSON.FeatureCollection;
      isochrones: GeoJSON.FeatureCollection;
      faultLines: GeoJSON.FeatureCollection;
      stations: GeoJSON.FeatureCollection;
      liquefaction: GeoJSON.FeatureCollection;
    }) => {
      const map = mapRef.current;
      if (!map) return;

      const setSourceData = (sourceId: string, geojson: GeoJSON.FeatureCollection) => {
        const src = map.getSource(sourceId) as maplibregl.GeoJSONSource | undefined;
        if (src) {
          src.setData(geojson);
        }
      };

      setSourceData('shakemap-source', data.shakeMap);
      setSourceData('insar-source', data.insarDpm);
      setSourceData('buildings-source', data.buildings);
      setSourceData('critical-facilities-source', data.criticalInfrastructure);
      setSourceData('boreholes-source', data.boreholes);
      setSourceData('utilities-source', data.utilities);
      setSourceData('usar-operations-source', data.usarOperations);
      setSourceData('shm-sensors-source', data.shmSensors);
      setSourceData('isochrones-source', data.isochrones);
      setSourceData('faults-source', data.faultLines);
      setSourceData('stations-source', data.stations);
      setSourceData('liquefaction-source', data.liquefaction);

      currentDataRef.current = {
        shakeMap: data.shakeMap,
        insarDpm: data.insarDpm,
      };
    },
    []
  );

  const syncCityVectorTiles = useCallback(
    (cityScale: CityScaleState | null, visible: boolean) => {
      const map = mapRef.current;
      if (!map) return;

      for (const layerId of ['buildings-mvt-3d', 'buildings-overview-fill']) {
        if (map.getLayer(layerId)) {
          map.removeLayer(layerId);
        }
      }
      if (map.getSource('buildings-mvt-source')) {
        map.removeSource('buildings-mvt-source');
      }

      if (!cityScale) {
        if (map.getLayer('buildings-3d')) {
          map.setLayoutProperty('buildings-3d', 'visibility', visible ? 'visible' : 'none');
        }
        return;
      }

      if (map.getLayer('buildings-3d')) {
        map.setLayoutProperty('buildings-3d', 'visibility', 'none');
      }

      const beforeId = map.getLayer('critical-facilities-glow')
        ? 'critical-facilities-glow'
        : undefined;

      map.addSource('buildings-mvt-source', {
        type: 'vector',
        tiles: [cityScale.tileUrlTemplate],
        minzoom: 8,
        maxzoom: 16,
      });

      map.addLayer(
        {
          id: 'buildings-overview-fill',
          type: 'fill',
          source: 'buildings-mvt-source',
          'source-layer': 'buildings_overview',
          maxzoom: 13.5,
          layout: {
            visibility: visible ? 'visible' : 'none',
          },
          paint: {
            'fill-color': [
              'interpolate',
              ['linear'],
              ['coalesce', ['get', 'collapse_rate'], 0],
              0.0,
              '#10b981',
              0.12,
              '#eab308',
              0.3,
              '#f97316',
              0.55,
              '#ef4444',
            ],
            'fill-opacity': 0.62,
          },
        },
        beforeId
      );

      map.addLayer(
        {
          id: 'buildings-mvt-3d',
          type: 'fill-extrusion',
          source: 'buildings-mvt-source',
          'source-layer': 'buildings',
          minzoom: 13,
          layout: {
            visibility: visible ? 'visible' : 'none',
          },
          paint: {
            'fill-extrusion-color': [
              'match',
              ['get', 'damage_grade'],
              4,
              '#ef4444',
              3,
              '#f97316',
              2,
              '#eab308',
              1,
              '#10b981',
              '#38bdf8',
            ],
            'fill-extrusion-height': ['coalesce', ['get', 'height'], 9],
            'fill-extrusion-base': 0,
            'fill-extrusion-opacity': 0.9,
          },
        },
        beforeId
      );
    },
    []
  );

  // Load Scenario Data
  const runScenario = useCallback(
    async (scenario: EarthquakeScenario, customPga?: number) => {
      setLoading(true);
      setAftershockInfo(null);
      try {
        const result = await loadScenarioData(scenario, customPga);
        setMetrics(result.metrics);
        setIsLiveApi(result.isLiveApi);
        setBuildingsList(result.buildingList);
        setCityScaleState(result.cityScale);
        syncCityVectorTiles(result.cityScale, true);

        updateMapData({
          shakeMap: result.shakeMap,
          insarDpm: result.insarDpm,
          buildings: result.buildings,
          criticalInfrastructure: result.criticalInfrastructure,
          boreholes: result.boreholes,
          utilities: result.utilities,
          usarOperations: result.usarOperations,
          shmSensors: result.shmSensors,
          isochrones: result.isochrones,
          faultLines: result.faultLines,
          stations: result.stations,
          liquefaction: result.liquefaction,
        });
      } catch (err) {
        console.error('Error running scenario:', err);
      } finally {
        setLoading(false);
      }
    },
    [updateMapData, syncCityVectorTiles]
  );

  const basemapModeRef = useRef<BasemapMode>(basemapMode);
  basemapModeRef.current = basemapMode;

  const applyBasemapLayers = useCallback((map: MapLibreMap, mode: BasemapMode) => {
    try {
      if (map.getLayer('layer-base-dark')) {
        map.setLayoutProperty('layer-base-dark', 'visibility', mode === 'dark' ? 'visible' : 'none');
      }
      if (map.getLayer('layer-base-topo')) {
        map.setLayoutProperty('layer-base-topo', 'visibility', mode === 'topo' ? 'visible' : 'none');
      }
      if (map.getLayer('layer-base-satellite')) {
        map.setLayoutProperty(
          'layer-base-satellite',
          'visibility',
          mode === 'satellite' || mode === 'hybrid' ? 'visible' : 'none'
        );
      }
      if (map.getLayer('layer-base-roads')) {
        map.setLayoutProperty('layer-base-roads', 'visibility', mode === 'hybrid' ? 'visible' : 'none');
      }
      if (map.getLayer('layer-base-labels')) {
        map.setLayoutProperty('layer-base-labels', 'visibility', mode === 'hybrid' ? 'visible' : 'none');
      }
    } catch (err) {
      console.warn('Basemap layer toggle error', err);
    }
  }, []);

  const handleBasemapChange = useCallback(
    (mode: BasemapMode) => {
      setBasemapMode(mode);
      const map = mapRef.current;
      if (map) {
        applyBasemapLayers(map, mode);
      }
    },
    [applyBasemapLayers]
  );

  useEffect(() => {
    const onOffline = () => handleBasemapChange('offline');
    window.addEventListener('offline', onOffline);
    return () => window.removeEventListener('offline', onOffline);
  }, [handleBasemapChange]);

  // Update measurement graphics
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const src = map.getSource('measurement-source') as maplibregl.GeoJSONSource | undefined;
    if (!src) return;

    if (measureCoords.length === 0 || gisToolMode === 'none') {
      src.setData({ type: 'FeatureCollection', features: [] });
      setMeasureResult(null);
      return;
    }

    const features: GeoJSON.Feature[] = [];
    measureCoords.forEach((pt, idx) => {
      features.push({
        type: 'Feature',
        geometry: { type: 'Point', coordinates: pt },
        properties: { label: `${idx + 1}` },
      });
    });

    if (gisToolMode === 'distance') {
      if (measureCoords.length >= 2) {
        features.push({
          type: 'Feature',
          geometry: { type: 'LineString', coordinates: measureCoords },
          properties: {},
        });

        let totalDist = 0;
        for (let i = 0; i < measureCoords.length - 1; i++) {
          totalDist += computeDistanceMeters(measureCoords[i], measureCoords[i + 1]);
        }
        if (totalDist >= 1000) {
          setMeasureResult(`${(totalDist / 1000).toFixed(2)} km`);
        } else {
          setMeasureResult(`${Math.round(totalDist)} m`);
        }
      } else {
        setMeasureResult('İkinci noktayı seçin...');
      }
    } else if (gisToolMode === 'area') {
      if (measureCoords.length >= 3) {
        const closed = [...measureCoords, measureCoords[0]];
        features.push({
          type: 'Feature',
          geometry: { type: 'Polygon', coordinates: [closed] },
          properties: {},
        });

        const areaM2 = computePolygonAreaM2(measureCoords);
        if (areaM2 >= 10000) {
          setMeasureResult(`${(areaM2 / 10000).toFixed(2)} hektar (${Math.round(areaM2).toLocaleString('tr-TR')} m²)`);
        } else {
          setMeasureResult(`${Math.round(areaM2).toLocaleString('tr-TR')} m²`);
        }
      } else {
        setMeasureResult(`${measureCoords.length} / 3 nokta (en az 3 köşe gerekli)`);
      }
    } else if (gisToolMode === 'fault') {
      if (measureCoords.length >= 2) {
        features.push({
          type: 'Feature',
          geometry: { type: 'LineString', coordinates: measureCoords },
          properties: { kind: 'custom_fault' },
        });
        let totalDist = 0;
        for (let i = 0; i < measureCoords.length - 1; i++) {
          totalDist += computeDistanceMeters(measureCoords[i], measureCoords[i + 1]);
        }
        setMeasureResult(`Fay İzi: ${(totalDist / 1000).toFixed(2)} km (${measureCoords.length} nokta)`);
      } else {
        setMeasureResult(`${measureCoords.length} / 2 fay noktası seçin...`);
      }
    }

    src.setData({ type: 'FeatureCollection', features });
  }, [measureCoords, gisToolMode]);

  // Update 4D Wavefront graphics on map
  const handleWaveStateUpdate = useCallback((state: WavePropagationState) => {
    const map = mapRef.current;
    if (!map) return;
    const src = map.getSource('wavefronts-source') as maplibregl.GeoJSONSource | undefined;
    if (!src) return;

    const features: GeoJSON.Feature[] = [];

    // Rupture front tip point
    if (state.is_rupture_active) {
      features.push({
        type: 'Feature',
        geometry: {
          type: 'Point',
          coordinates: [state.rupture_front_lon, state.rupture_front_lat],
        },
        properties: { type: 'rupture_front', label: `Fay Kırılma Ucu (${state.rupture_length_km} km)` },
      });
    }

    // Expanding wavefront rings
    state.wavefronts.forEach((wf) => {
      if (wf.radius_km > 0.5) {
        const ring = createGeoCircle([wf.center_lon, wf.center_lat], wf.radius_km);
        features.push({
          type: 'Feature',
          geometry: { type: 'Polygon', coordinates: [ring] },
          properties: { wave_type: wf.wave_type },
        });
      }
    });

    src.setData({ type: 'FeatureCollection', features });
  }, []);

  // Update Real OSM Evacuation Route on map
  const handleApplyEvacuationRoute = useCallback(
    async (params: {
      originId: string;
      destId: string;
      debrisCleared: boolean;
      originCoords: [number, number];
      destCoords: [number, number];
      routeResult: RealEvacuationRouteResponse | null;
    }) => {
      const map = mapRef.current;
      if (!map) return;
      const src = map.getSource('evacuation-route-source') as maplibregl.GeoJSONSource | undefined;
      if (!src) return;

      const region: 'antakya' | 'istanbul' =
        activeScenario.id === 'marmara' ? 'istanbul' : 'antakya';

      const res =
        params.routeResult ||
        (await fetchRealEvacuationRoute({
          origin_lon: params.originCoords[0],
          origin_lat: params.originCoords[1],
          dest_lon: params.destCoords[0],
          dest_lat: params.destCoords[1],
          pga_g: metrics?.maxPga ?? 1.05,
          debris_cleared: params.debrisCleared,
          region,
        }));

      const features: GeoJSON.Feature[] = [];
      if (res) {
        features.push(res.route_geojson);
        if (!params.debrisCleared && res.blocked_segments_geojson?.features) {
          features.push(...res.blocked_segments_geojson.features);
        }
      } else {
        features.push({
          type: 'Feature',
          geometry: {
            type: 'LineString',
            coordinates: [params.originCoords, params.destCoords],
          },
          properties: {
            feature_kind: 'evacuation_route',
            status: params.debrisCleared ? 'cleared' : 'detour',
          },
        });
      }

      src.setData({ type: 'FeatureCollection', features });

      map.flyTo({
        center: [
          (params.originCoords[0] + params.destCoords[0]) / 2,
          (params.originCoords[1] + params.destCoords[1]) / 2,
        ],
        zoom: 14.3,
        pitch: 50,
        speed: 1.2,
      });
    },
    [activeScenario.id, metrics?.maxPga]
  );

  // Live Seismic Event Simulator Trigger
  const handleLiveEventSelect = useCallback(
    (ev: LiveSeismicEvent) => {
      const matchingPreset = PRESET_SCENARIOS.find(
        (s) => s.name.toLowerCase().includes(ev.title.toLowerCase())
      );
      if (matchingPreset) {
        setActiveScenario(matchingPreset);
        runScenario(matchingPreset, ev.expected_antakya_pga_g);
      } else {
        const customScen: EarthquakeScenario = {
          id: 'custom',
          name: ev.title,
          shortName: `M${ev.magnitude.toFixed(1)} ${ev.region.split(' ')[0]}`,
          magnitude: ev.magnitude,
          depthKm: ev.depth_km,
          epicenter: [ev.longitude, ev.latitude],
          faultMechanism: 'strike-slip',
          description: `${ev.source} - ${ev.region}. Antakya Uzak Alan İvmesi: ${ev.expected_antakya_pga_g}g`,
        };
        setActiveScenario(customScen);
        runScenario(
          customScen,
          ev.distance_to_antakya_km > 80 ? undefined : ev.expected_antakya_pga_g
        );
      }
      if (mapRef.current) {
        mapRef.current.flyTo({
          center: [ev.longitude, ev.latitude],
          zoom: ev.distance_to_antakya_km > 80 ? 10.5 : 13.5,
          pitch: 45,
          speed: 1.25,
        });
      }
      setIsLiveSeismicOpen(false);
    },
    [runScenario]
  );

  // Scenario Selection by ID from Comparison Matrix
  const handleSelectScenarioById = useCallback(
    (scId: string) => {
      let targetSc = PRESET_SCENARIOS.find((s) => s.id === scId);
      if (!targetSc) {
        if (scId === 'pazarcik-77') {
          targetSc = PRESET_SCENARIOS.find((s) => s.id === 'pazarcik');
        } else if (scId === 'elbistan-76') {
          targetSc = PRESET_SCENARIOS.find((s) => s.id === 'elbistan');
        } else if (scId === 'defne-64') {
          targetSc = PRESET_SCENARIOS.find((s) => s.id === 'defne');
        } else if (scId === 'samandag-68') {
          targetSc = PRESET_SCENARIOS.find((s) => s.id === 'custom');
        }
      }
      if (targetSc) {
        setActiveScenario(targetSc);
        runScenario(targetSc);
      }
    },
    [runScenario]
  );

  // Toggle 3D Terrain & Hillshading using local offline 30m DEM Terrarium tiles
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    try {
      const demSrc = map.getSource('terrain-dem-source') as
        | (maplibregl.RasterDEMTileSource & { setTiles?: (tiles: string[]) => void })
        | undefined;
      if (demSrc) {
        demSrc.setTiles?.([resolveLocalDemTileUrl(activeRegion)]);
        if (is3dTerrainActive) {
          (map as any).setTerrain({ source: 'terrain-dem-source', exaggeration: 1.5 });
          if (map.getLayer('terrain-hillshade')) {
            map.setLayoutProperty('terrain-hillshade', 'visibility', 'visible');
          }
        } else {
          (map as any).setTerrain(null);
          if (map.getLayer('terrain-hillshade')) {
            map.setLayoutProperty('terrain-hillshade', 'visibility', 'none');
          }
        }
      }
    } catch (e) {
      console.warn('Failed to toggle terrain:', e);
    }
  }, [is3dTerrainActive, activeRegion]);

  // Fetch & sync live Modül B-E operational overlays whenever toggled on or scenario changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const specs: Array<{
      enabled: boolean;
      layerName: 'road_blockage' | 'isolated_zones' | 'sar_sectors' | 'shelters';
      sourceId: string;
    }> = [
      {
        enabled: Boolean(layersVisibility.opsRoadBlockage),
        layerName: 'road_blockage',
        sourceId: 'ops-road-blockage-source',
      },
      {
        enabled: Boolean(layersVisibility.opsIsolatedZones),
        layerName: 'isolated_zones',
        sourceId: 'ops-isolated-zones-source',
      },
      {
        enabled: Boolean(layersVisibility.opsSarSectors),
        layerName: 'sar_sectors',
        sourceId: 'ops-sar-sectors-source',
      },
      {
        enabled: Boolean(layersVisibility.opsShelters),
        layerName: 'shelters',
        sourceId: 'ops-shelters-source',
      },
    ];

    const anyEnabled = specs.some((s) => s.enabled);
    if (!anyEnabled) return;

    let cancelled = false;
    specs.forEach((spec) => {
      if (!spec.enabled) return;
      const src = map.getSource(spec.sourceId) as maplibregl.GeoJSONSource | undefined;
      if (!src) return;
      fetchCityOpsLayer(
        activeRegion,
        spec.layerName,
        activeScenario.magnitude,
        activeScenario.occupancy ?? 'NIGHT'
      ).then((geojson) => {
        if (!cancelled) {
          src.setData(geojson);
        }
      });
    });

    return () => {
      cancelled = true;
    };
  }, [
    layersVisibility.opsRoadBlockage,
    layersVisibility.opsIsolatedZones,
    layersVisibility.opsSarSectors,
    layersVisibility.opsShelters,
    activeRegion,
    activeScenario.magnitude,
    activeScenario.occupancy,
  ]);

  // Initialize MapLibre
  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: mapContainerRef.current,
      style: COMPREHENSIVE_BASEMAP_STYLE,
      center: [36.16, 36.202],
      zoom: 14.2,
      pitch: 58,
      bearing: -24,
      antialias: true,
      maxPitch: 85,
    });

    map.addControl(new NavigationControl({ visualizePitch: true }), 'bottom-right');
    map.addControl(new ScaleControl({ maxWidth: 120, unit: 'metric' }), 'bottom-left');
    map.addControl(new FullscreenControl(), 'bottom-right');

    map.on('mousemove', (e) => {
      setCurrentCoords({
        lat: e.lngLat.lat,
        lng: e.lngLat.lng,
      });
    });

    map.on('load', () => {
      // 1. InSAR DPM Source & Layer
      map.addSource('insar-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'insar-fill',
        type: 'fill',
        source: 'insar-source',
        paint: {
          'fill-color': [
            'interpolate',
            ['linear'],
            ['get', 'dpm'],
            0.25,
            'rgba(99, 102, 241, 0.2)',
            0.45,
            'rgba(168, 85, 247, 0.45)',
            0.7,
            'rgba(236, 72, 153, 0.7)',
          ],
          'fill-outline-color': 'rgba(168, 85, 247, 0.35)',
        },
      });

      // 2. Isochrones Source & Layers
      map.addSource('isochrones-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'isochrones-fill',
        type: 'fill',
        source: 'isochrones-source',
        paint: {
          'fill-color': [
            'match',
            ['get', 'cutoff_minutes'],
            5,
            'rgba(6, 182, 212, 0.22)',
            10,
            'rgba(245, 158, 11, 0.16)',
            15,
            'rgba(139, 92, 246, 0.10)',
            'rgba(6, 182, 212, 0.15)',
          ],
        },
      });

      map.addLayer({
        id: 'isochrones-line',
        type: 'line',
        source: 'isochrones-source',
        paint: {
          'line-color': [
            'match',
            ['get', 'cutoff_minutes'],
            5,
            '#06b6d4',
            10,
            '#f59e0b',
            15,
            '#8b5cf6',
            '#06b6d4',
          ],
          'line-width': 2.2,
          'line-dasharray': [3, 1],
        },
      });

      // 3. ShakeMap Ground Motion Field Points
      map.addSource('shakemap-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'shakemap-points',
        type: 'circle',
        source: 'shakemap-source',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 6, 4, 9, 7, 14, 12],
          'circle-color': [
            'interpolate',
            ['linear'],
            ['get', 'mmi'],
            4.0,
            '#10b981',
            5.5,
            '#eab308',
            7.0,
            '#f97316',
            8.5,
            '#ef4444',
            10.0,
            '#881337',
          ],
          'circle-stroke-width': 1.5,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.85,
        },
      });

      // 4. 3D Building Footprints (Extruded & Street Aligned)
      map.addSource('buildings-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'buildings-3d',
        type: 'fill-extrusion',
        source: 'buildings-source',
        paint: {
          'fill-extrusion-color': [
            'match',
            ['get', 'damage_grade'],
            'D4_Collapse',
            '#ef4444',
            'D3_Extensive',
            '#f97316',
            'D2_Moderate',
            '#eab308',
            'D1_Slight',
            '#10b981',
            '#38bdf8',
          ],
          'fill-extrusion-height': ['get', 'height'],
          'fill-extrusion-base': 0,
          'fill-extrusion-opacity': 0.9,
        },
      });

      // Interactive Click Popup for Buildings (both GeoJSON fallback & MVT vector tiles)
      const handleBuildingLayerClick = (e: maplibregl.MapLayerMouseEvent) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const feat = e.features[0];
        const props = (feat.properties || {}) as Record<string, unknown>;
        const coordinates = e.lngLat;

        const gradeLabel = String(props.damage_label || props.damage_grade || 'D0_None');
        const collapseProb = Number(props.collapse_prob ?? props.p_collapse ?? 0);
        const gradeClass =
          gradeLabel === 'D4_Collapse'
            ? 'badge-catastrophic'
            : gradeLabel === 'D3_Extensive'
            ? 'badge-severe'
            : gradeLabel === 'D2_Moderate'
            ? 'badge-warning'
            : 'status-online';

        const bldId = props.building_id ? `BLD_${String(props.building_id)}` : 'BLD_0001';
        const areaText = props.footprint_area_m2
          ? ` (${Math.round(Number(props.footprint_area_m2))} m²)`
          : '';
        const vs30Text = props.vs30_ms
          ? `${Math.round(Number(props.vs30_ms))} m/s (${escapeHtml(props.soil_class || 'ZD')})`
          : escapeHtml(props.soil_class || 'ZD');

        const originBadge = renderOriginBadgeHtml(
          isLiveApiRef.current ? 'model' : 'synthetic',
          isLiveApiRef.current ? 'Overture/OSM + Rust ESRM20' : 'Çevrimdışı Sentetik Mod'
        );

        const content = `
          ${originBadge}
          <div class="popup-bld-header">
            <span class="popup-bld-id font-bold text-amber-300">${escapeHtml(props.building_name || `Bina #${props.building_id}` || 'Bina Ayak İzi')}</span>
            <span class="hazard-badge ${gradeClass}">${escapeHtml(gradeLabel)}</span>
          </div>
          <div class="popup-row">
            <span>Hasar Modu:</span>
            <span class="popup-val text-xs text-rose-300 font-semibold">${escapeHtml(props.primary_failure_mode || props.failure_mode || gradeLabel)}</span>
          </div>
          <div class="popup-row">
            <span>Yapı Tipi / Taban:</span>
            <span class="popup-val">${escapeHtml(props.typology_label || props.typology || 'Betonarme Çerçeve')}${escapeHtml(areaText)}</span>
          </div>
          <div class="popup-row">
            <span>Yükseklik & Kat:</span>
            <span class="popup-val font-mono">${escapeHtml(props.height ?? '--')}m (${escapeHtml(props.floors ?? '--')} kat)${props.osm_id ? ` • OSM #${escapeHtml(props.osm_id)}` : ''}</span>
          </div>
          <div class="popup-row">
            <span>Zemin Vs30 / LPI:</span>
            <span class="popup-val font-mono text-teal-300">${vs30Text} • LPI ${escapeHtml(props.lpi ?? 0)}</span>
          </div>
          <div class="popup-row">
            <span>Zemin İvmesi (PGA):</span>
            <span class="popup-val font-mono text-cyan-300">${Number(props.pga_g ?? 0).toFixed(3)} g</span>
          </div>
          <div class="popup-row">
            <span>Göçme Riski:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${(collapseProb * 100).toFixed(1)}%</span>
          </div>
          <div class="popup-row">
            <span>Tahmini Can Kaybı:</span>
            <span class="popup-val font-mono text-red-500 font-bold">${escapeHtml(props.estimated_fatalities ?? '--')}</span>
          </div>
          <button
            type="button"
            data-action="open-dossier"
            style="width: 100%; margin-top: 8px; padding: 6px 10px; background: #0891b2; color: #fff; font-size: 11px; font-weight: 700; border-radius: 6px; border: none; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 6px;"
          >
            🔍 Detaylı Mühendislik Karnesi (TBDY-2018)
          </button>
        `;

        if (popupRef.current) popupRef.current.remove();
        popupRef.current = new Popup({ offset: 15, maxWidth: '320px' })
          .setLngLat(coordinates)
          .setHTML(content)
          .addTo(map);
        popupRef.current
          .getElement()
          ?.querySelector('[data-action="open-dossier"]')
          ?.addEventListener('click', () => {
            void openBuildingDossierById(bldId);
          });
      };

      for (const layerId of ['buildings-3d', 'buildings-mvt-3d']) {
        map.on('click', layerId, handleBuildingLayerClick);
        map.on('mouseenter', layerId, () => {
          map.getCanvas().style.cursor = 'pointer';
        });
        map.on('mouseleave', layerId, () => {
          map.getCanvas().style.cursor = '';
        });
      }

      // 5. Critical Infrastructure Facilities & Lifelines
      map.addSource('critical-facilities-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'critical-facilities-glow',
        type: 'circle',
        source: 'critical-facilities-source',
        paint: {
          'circle-radius': 14,
          'circle-color': [
            'match',
            ['get', 'badge_class'],
            'status-online',
            '#10b981',
            'status-warning',
            '#f59e0b',
            '#ef4444',
          ],
          'circle-opacity': 0.35,
          'circle-blur': 0.8,
        },
      });

      map.addLayer({
        id: 'critical-facilities-circle',
        type: 'circle',
        source: 'critical-facilities-source',
        paint: {
          'circle-radius': 8,
          'circle-color': [
            'match',
            ['get', 'badge_class'],
            'status-online',
            '#10b981',
            'status-warning',
            '#f59e0b',
            '#ef4444',
          ],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.95,
        },
      });

      map.addLayer({
        id: 'critical-facilities-labels',
        type: 'symbol',
        source: 'critical-facilities-source',
        layout: {
          'text-field': ['get', 'name'],
          'text-size': 11,
          'text-offset': [0, 1.4],
          'text-anchor': 'top',
        },
        paint: {
          'text-color': '#ffffff',
          'text-halo-color': '#0f172a',
          'text-halo-width': 2.0,
        },
      });

      // Click on Critical Infrastructure
      map.on('click', 'critical-facilities-circle', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const coords = e.lngLat;

        const originBadge = renderOriginBadgeHtml(
          isLiveApiRef.current ? 'model' : 'synthetic',
          isLiveApiRef.current ? 'Tesis Konumu + ASB14 Kesinti Modeli' : 'Çevrimdışı Örnek Tesis'
        );

        const content = `
          ${originBadge}
          <div class="popup-bld-header">
            <span class="popup-bld-id text-cyan-300 font-bold">${escapeHtml(props.name)}</span>
            <span class="hazard-badge ${escapeHtml(props.badge_class)}">${escapeHtml(props.status_label)}</span>
          </div>
          <div class="popup-row">
            <span>Tesis Tipi:</span>
            <span class="popup-val uppercase font-semibold text-slate-200">${escapeHtml(props.facility_type)}</span>
          </div>
          <div class="popup-row">
            <span>Kapasite:</span>
            <span class="popup-val font-mono text-cyan-400 font-bold">${escapeHtml(props.capacity)}</span>
          </div>
          <div class="popup-row">
            <span>Tasarım Standardı:</span>
            <span class="popup-val">${escapeHtml(props.seismic_design_code)}</span>
          </div>
          <div class="popup-row">
            <span>Sismik İzolasyon:</span>
            <span class="popup-val ${props.has_seismic_isolation ? 'text-emerald-400 font-bold' : 'text-slate-400'}">
              ${props.has_seismic_isolation ? 'Mevcut (Kauçuk/LRB)' : 'Yok'}
            </span>
          </div>
          <div class="popup-row">
            <span>Kesinti Riski:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${((Number(props.disruption_probability) || 0) * 100).toFixed(0)}%</span>
          </div>
        `;

        if (popupRef.current) popupRef.current.remove();
        popupRef.current = new Popup({ offset: 12, maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(content)
          .addTo(map);
      });

      // 6. Geotechnical Boreholes (Sondajlar)
      map.addSource('boreholes-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'boreholes-glow',
        type: 'circle',
        source: 'boreholes-source',
        paint: {
          'circle-radius': 13,
          'circle-color': '#14b8a6',
          'circle-opacity': 0.35,
          'circle-blur': 0.8,
        },
      });

      map.addLayer({
        id: 'boreholes-circle',
        type: 'circle',
        source: 'boreholes-source',
        paint: {
          'circle-radius': 7,
          'circle-color': '#0d9488',
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.95,
        },
      });

      map.addLayer({
        id: 'boreholes-labels',
        type: 'symbol',
        source: 'boreholes-source',
        layout: {
          'text-field': ['get', 'borehole_id'],
          'text-size': 10,
          'text-offset': [0, 1.3],
          'text-anchor': 'top',
        },
        paint: {
          'text-color': '#5eead4',
          'text-halo-color': '#0f172a',
          'text-halo-width': 2.0,
        },
      });

      // 11. Underground Utility Lifelines Network (Water & Gas Pipelines)
      map.addSource('utilities-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'utilities-glow',
        type: 'line',
        source: 'utilities-source',
        paint: {
          'line-color': ['get', 'color'],
          'line-width': 8,
          'line-opacity': 0.35,
          'line-blur': 4,
        },
      });

      map.addLayer({
        id: 'utilities-line',
        type: 'line',
        source: 'utilities-source',
        paint: {
          'line-color': ['get', 'color'],
          'line-width': 3.5,
          'line-dasharray': [
            'case',
            ['==', ['get', 'network_type'], 'natural_gas'],
            ['literal', [2, 1]],
            ['literal', [1, 0]],
          ],
        },
      });

      // Click on Utility Pipeline
      map.on('click', 'utilities-line', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const safeColor = escapeHtml(props.color || '#38bdf8');
        const coords = e.lngLat;
        new Popup({ className: 'custom-popup', maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              ${renderOriginBadgeHtml('synthetic', 'Parametrik Belediye Şebekesi (ALA-2001)')}
              <div style="font-size: 11px; font-weight: 800; color: ${safeColor}; text-transform: uppercase;">
                ${props.network_type === 'natural_gas' ? 'DOĞALGAZ ŞEBEKESİ' : 'İÇME SUYU İSALE HATTI'}
              </div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${escapeHtml(props.name)}</div>
              <div style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                Malzeme: <b style="color: #cbd5e1;">${escapeHtml(props.material)} (Ø${escapeHtml(props.diameter_mm)}mm)</b><br/>
                Uzunluk: <b style="color: #cbd5e1;">${escapeHtml(props.length_km)} km</b><br/>
                Beklenen Kırılma: <b style="color: #ef4444;">${escapeHtml(props.expected_breaks)} kırık</b><br/>
                Durum: <b style="color: ${safeColor};">${escapeHtml(props.operational_status)}</b>
              </div>
            </div>`
          )
          .addTo(map);
      });

      // 12. INSARAG / AFAD USAR Operations Source & Layers
      map.addSource('usar-operations-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'usar-ops-pulse',
        type: 'circle',
        source: 'usar-operations-source',
        paint: {
          'circle-radius': 16,
          'circle-color': ['get', 'marker_color'],
          'circle-opacity': 0.3,
          'circle-blur': 0.7,
        },
      });

      map.addLayer({
        id: 'usar-ops-circle',
        type: 'circle',
        source: 'usar-operations-source',
        paint: {
          'circle-radius': 8,
          'circle-color': ['get', 'marker_color'],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.95,
        },
      });

      map.addLayer({
        id: 'usar-ops-labels',
        type: 'symbol',
        source: 'usar-operations-source',
        layout: {
          'text-field': ['get', 'name'],
          'text-size': 10,
          'text-offset': [0, 1.4],
          'text-anchor': 'top',
        },
        paint: {
          'text-color': '#ffffff',
          'text-halo-color': '#0f172a',
          'text-halo-width': 2.0,
        },
      });

      // Click on USAR Operations Point
      map.on('click', 'usar-ops-circle', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const safeMarkerColor = escapeHtml(props.marker_color || '#f87171');
        const coords = e.lngLat;
        new Popup({ className: 'custom-popup', maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              ${renderOriginBadgeHtml('synthetic', 'Simüle USAR & Akustik Tatbikat Verisi')}
              <div style="font-size: 11px; font-weight: 800; color: ${safeMarkerColor}; text-transform: uppercase;">
                ${props.type === 'ACOUSTIC_SIGNAL' ? '🚨 AKUSTİK GEOPHONE SES TESPİTİ' : '🏢 USAR SEKTÖR KOMUTA MERKEZİ'}
              </div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${escapeHtml(props.name)}</div>
              <div style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                ${
                  props.type === 'ACOUSTIC_SIGNAL'
                    ? `Enkaz Derinliği: <b style="color: #38bdf8;">${escapeHtml(props.depth_m)}m</b><br/>
                       Sektör: <b style="color: #fff;">${escapeHtml(props.sector)}</b><br/>
                       Durum: <b style="color: #34d399;">Canlı Sinyal Teyitli</b>`
                    : `Öncelik: <b style="color: ${safeMarkerColor};">${escapeHtml(props.priority)}</b><br/>
                       Yıkılan Bina: <b style="color: #f87171;">${escapeHtml(props.collapsed_structures)}</b><br/>
                       Sağ Kurtarılan: <b style="color: #34d399;">${escapeHtml(props.rescued_alive)} kişi</b><br/>
                       Sahadaki Vinç: <b style="color: #fbbf24;">${escapeHtml(props.cranes)} adet</b>`
                }
              </div>
            </div>`
          )
          .addTo(map);
      });

      // 13. Structural Health Monitoring (SHM) IoT Sensors Source & Layers
      map.addSource('shm-sensors-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'shm-sensors-glow',
        type: 'circle',
        source: 'shm-sensors-source',
        paint: {
          'circle-radius': 14,
          'circle-color': ['get', 'marker_color'],
          'circle-opacity': 0.35,
          'circle-blur': 0.8,
        },
      });

      map.addLayer({
        id: 'shm-sensors-circle',
        type: 'circle',
        source: 'shm-sensors-source',
        paint: {
          'circle-radius': 7.5,
          'circle-color': ['get', 'marker_color'],
          'circle-stroke-width': 2.5,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.95,
        },
      });

      map.addLayer({
        id: 'shm-sensors-labels',
        type: 'symbol',
        source: 'shm-sensors-source',
        layout: {
          'text-field': ['get', 'station_id'],
          'text-size': 10,
          'text-offset': [0, 1.3],
          'text-anchor': 'top',
        },
        paint: {
          'text-color': '#ffffff',
          'text-halo-color': '#0f172a',
          'text-halo-width': 2.0,
        },
      });

      // Click on SHM Sensor
      map.on('click', 'shm-sensors-circle', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const safeMarkerColor = escapeHtml(props.marker_color || '#38bdf8');
        const coords = e.lngLat;
        new Popup({ className: 'custom-popup', maxWidth: '320px' })
          .setLngLat(coords)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              ${renderOriginBadgeHtml('synthetic', 'Simüle SHM IoT İvmeölçer Telemetrisi')}
              <div style="font-size: 11px; font-weight: 800; color: ${safeMarkerColor}; text-transform: uppercase;">
                📶 SHM IOT İVMEÖLÇER İSTASYONU
              </div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${escapeHtml(props.station_id)}: ${escapeHtml(props.name)}</div>
              <div style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                Tip: <b style="color: #cbd5e1;">${escapeHtml(props.structure_type)} (${escapeHtml(props.floors)} Kat)</b><br/>
                Güvenlik Etiketi: <b style="color: ${safeMarkerColor};">${escapeHtml(props.status_tr)}</b><br/>
                Frekans Kayması: <b style="color: #fbbf24;">-${escapeHtml(props.frequency_drop_pct)}%</b> (${escapeHtml(props.baseline_frequency_hz)}Hz → ${escapeHtml(props.current_frequency_hz)}Hz)<br/>
                Rijitlik Koruma: <b style="color: #38bdf8;">%${escapeHtml(props.stiffness_retention_pct)}</b><br/>
                Çatı PFA / Zemin PGA: <b style="color: #fff;">${escapeHtml(props.roof_pfa_g)}g / ${escapeHtml(props.ground_pga_g)}g</b><br/>
                Maksimum Öteleme (IDR): <b style="color: ${Number(props.max_idr_pct) >= 1.2 ? '#f87171' : '#34d399'};">%${escapeHtml(props.max_idr_pct)}</b>
              </div>
            </div>`
          )
          .addTo(map);
      });

      // Click on Borehole
      map.on('click', 'boreholes-circle', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const coords = e.lngLat;
        const bhId = String(props.borehole_id || '');

        const originBadge = renderOriginBadgeHtml('synthetic', 'Parametrik Sondaj Logu (SK)');

        const content = `
          ${originBadge}
          <div class="popup-bld-header">
            <span class="popup-bld-id text-teal-300 font-bold">${escapeHtml(bhId)}: ${escapeHtml(props.name)}</span>
            <span class="hazard-badge status-online">Zemin: ${escapeHtml(props.tbdy_site_class)}</span>
          </div>
          <div class="popup-row">
            <span>Vs30 Dalgası Hızı:</span>
            <span class="popup-val font-mono text-cyan-400 font-bold">${escapeHtml(props.vs30_ms)} m/s</span>
          </div>
          <div class="popup-row">
            <span>YASS (Yeraltı Suyu):</span>
            <span class="popup-val font-mono text-teal-300">-${escapeHtml(props.groundwater_table_m)} m</span>
          </div>
          <div class="popup-row">
            <span>Iwasaki LPI Skoru:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${escapeHtml(props.lpi_score)}</span>
          </div>
          <div class="popup-row">
            <span>Sıvılaşma Tehlikesi:</span>
            <span class="popup-val text-xs text-amber-300">${escapeHtml(props.lpi_hazard_category)}</span>
          </div>
          <button
            type="button"
            data-action="open-borehole"
            style="width: 100%; margin-top: 8px; padding: 6px 10px; background: #0d9488; color: #fff; font-size: 11px; font-weight: 700; border-radius: 6px; border: none; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 6px;"
          >
            🔍 Zemin Logu & Stratigrafiyi Aç
          </button>
        `;

        if (popupRef.current) popupRef.current.remove();
        popupRef.current = new Popup({ offset: 12, maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(content)
          .addTo(map);
        popupRef.current
          .getElement()
          ?.querySelector('[data-action="open-borehole"]')
          ?.addEventListener('click', () => {
            popupRef.current?.remove();
            if (bhId) setSelectedBoreholeId(bhId);
          });
      });

      // 7. 4D Seismic Wavefronts Source & Layers
      map.addSource('wavefronts-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'wavefronts-fill',
        type: 'fill',
        source: 'wavefronts-source',
        filter: ['==', '$type', 'Polygon'],
        paint: {
          'fill-color': [
            'match',
            ['get', 'wave_type'],
            'P-Wave (Boyuna Basınç Dalgası)', 'rgba(6, 182, 212, 0.08)',
            'S-Wave (Enine Yıkıcı Kesme Dalgası)', 'rgba(244, 63, 94, 0.16)',
            'rgba(168, 85, 247, 0.10)',
          ],
        },
      });

      map.addLayer({
        id: 'wavefronts-line',
        type: 'line',
        source: 'wavefronts-source',
        filter: ['==', '$type', 'Polygon'],
        paint: {
          'line-color': [
            'match',
            ['get', 'wave_type'],
            'P-Wave (Boyuna Basınç Dalgası)', '#06b6d4',
            'S-Wave (Enine Yıkıcı Kesme Dalgası)', '#f43f5e',
            '#a855f7',
          ],
          'line-width': 2.5,
          'line-dasharray': [4, 2],
        },
      });

      // 8. Evacuation Route Network Source & Layers
      map.addSource('evacuation-route-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'evacuation-route-glow',
        type: 'line',
        source: 'evacuation-route-source',
        filter: ['all', ['==', '$type', 'LineString'], ['!=', ['get', 'feature_kind'], 'blocked_segment']],
        paint: {
          'line-color': '#10b981',
          'line-width': 8,
          'line-opacity': 0.4,
          'line-blur': 3,
        },
      });

      map.addLayer({
        id: 'evacuation-route-line',
        type: 'line',
        source: 'evacuation-route-source',
        filter: ['all', ['==', '$type', 'LineString'], ['!=', ['get', 'feature_kind'], 'blocked_segment']],
        paint: {
          'line-color': '#34d399',
          'line-width': 4,
        },
      });

      map.addLayer({
        id: 'evacuation-blocked-lines',
        type: 'line',
        source: 'evacuation-route-source',
        filter: ['==', ['get', 'feature_kind'], 'blocked_segment'],
        paint: {
          'line-color': '#ef4444',
          'line-width': 3.5,
          'line-dasharray': [2, 1.5],
          'line-opacity': 0.85,
        },
      });

      map.addLayer({
        id: 'evacuation-route-obstacles',
        type: 'circle',
        source: 'evacuation-route-source',
        filter: ['==', '$type', 'Point'],
        paint: {
          'circle-radius': 7,
          'circle-color': '#ef4444',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#ffffff',
        },
      });

      // 3D Terrain DEM & Hillshade Source (Offline Local 30m Copernicus DEM Terrarium)
      try {
        map.addSource('terrain-dem-source', {
          type: 'raster-dem',
          tiles: [resolveLocalDemTileUrl('antakya')],
          tileSize: 256,
          encoding: 'terrarium',
          maxzoom: 15,
        });

        map.addLayer({
          id: 'terrain-hillshade',
          type: 'hillshade',
          source: 'terrain-dem-source',
          layout: { visibility: 'none' },
          paint: {
            'hillshade-exaggeration': 0.7,
            'hillshade-shadow-color': '#090d16',
            'hillshade-highlight-color': '#ffffff',
          },
        });
      } catch (err) {
        console.warn('Terrain DEM initialization deferred:', err);
      }

      // Live Modül B-E Operational Map Overlays (starts hidden until toggled)
      map.addSource('ops-isolated-zones-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      map.addLayer({
        id: 'ops-isolated-zones-fill',
        type: 'fill',
        source: 'ops-isolated-zones-source',
        layout: { visibility: 'none' },
        paint: {
          'fill-color': 'rgba(168, 85, 247, 0.32)',
          'fill-outline-color': '#c084fc',
        },
      });
      map.addLayer({
        id: 'ops-isolated-zones-line',
        type: 'line',
        source: 'ops-isolated-zones-source',
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#c084fc',
          'line-width': 2.0,
          'line-dasharray': [2, 1],
        },
      });

      map.addSource('ops-sar-sectors-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      map.addLayer({
        id: 'ops-sar-sectors-fill',
        type: 'fill',
        source: 'ops-sar-sectors-source',
        layout: { visibility: 'none' },
        paint: {
          'fill-color': [
            'interpolate',
            ['linear'],
            ['coalesce', ['get', 'urgency_score'], 0],
            0.0,
            'rgba(245, 158, 11, 0.25)',
            20.0,
            'rgba(239, 68, 68, 0.55)',
          ],
          'fill-outline-color': '#f59e0b',
        },
      });
      map.addLayer({
        id: 'ops-sar-sectors-line',
        type: 'line',
        source: 'ops-sar-sectors-source',
        layout: { visibility: 'none' },
        paint: {
          'line-color': '#fbbf24',
          'line-width': 2.2,
        },
      });

      map.addSource('ops-road-blockage-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      map.addLayer({
        id: 'ops-road-blockage-line',
        type: 'line',
        source: 'ops-road-blockage-source',
        layout: { visibility: 'none' },
        paint: {
          'line-color': [
            'interpolate',
            ['linear'],
            ['coalesce', ['get', 'p_fail'], 0.3],
            0.3,
            '#f97316',
            0.65,
            '#ef4444',
          ],
          'line-width': 3.5,
          'line-opacity': 0.9,
        },
      });

      map.addSource('ops-shelters-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });
      map.addLayer({
        id: 'ops-shelters-circle',
        type: 'circle',
        source: 'ops-shelters-source',
        layout: { visibility: 'none' },
        paint: {
          'circle-radius': 8,
          'circle-color': [
            'interpolate',
            ['linear'],
            ['coalesce', ['get', 'occupancy_pct'], 0],
            0,
            '#10b981',
            75,
            '#f59e0b',
            95,
            '#ef4444',
          ],
          'circle-stroke-width': 2,
          'circle-stroke-color': '#ffffff',
        },
      });
      map.addLayer({
        id: 'ops-shelters-labels',
        type: 'symbol',
        source: 'ops-shelters-source',
        layout: {
          visibility: 'none',
          'text-field': ['get', 'name'],
          'text-size': 10,
          'text-offset': [0, 1.3],
          'text-anchor': 'top',
        },
        paint: {
          'text-color': '#6ee7b7',
          'text-halo-color': '#0f172a',
          'text-halo-width': 2.0,
        },
      });

      map.on('click', 'ops-shelters-circle', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const p = (e.features[0].properties || {}) as Record<string, unknown>;
        new Popup({ className: 'custom-popup', maxWidth: '300px' })
          .setLngLat(e.lngLat)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              ${renderOriginBadgeHtml(
                isLiveApiRef.current ? 'model' : 'synthetic',
                'Modül C Kapasite & Yerleşim Modeli'
              )}
              <div style="font-size: 11px; font-weight: 800; color: #34d399;">MODÜL C BARINMA ALANI</div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${escapeHtml(p.name)}</div>
              <div style="font-size: 11px; color: #cbd5e1; line-height: 1.5;">
                Yerleşen / Kapasite: <b>${escapeHtml(p.assigned_persons)} / ${escapeHtml(p.capacity_persons)}</b><br/>
                Doluluk: <b>%${escapeHtml(p.occupancy_pct)}</b> • Durum: <b>${escapeHtml(p.status)}</b>
              </div>
            </div>`
          )
          .addTo(map);
      });

      map.on('click', 'ops-sar-sectors-fill', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const p = (e.features[0].properties || {}) as Record<string, unknown>;
        new Popup({ className: 'custom-popup', maxWidth: '300px' })
          .setLngLat(e.lngLat)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              ${renderOriginBadgeHtml(
                isLiveApiRef.current ? 'model' : 'synthetic',
                'Modül D SAR Altın Saat Optimizasyonu'
              )}
              <div style="font-size: 11px; font-weight: 800; color: #fbbf24;">MODÜL D SAR SEKTÖR #${escapeHtml(p.priority_rank)}</div>
              <div style="font-size: 11px; color: #cbd5e1; line-height: 1.5; margin-top: 4px;">
                Tahmini Enkaz Altı: <b>${escapeHtml(p.trapped_persons_est)} kişi</b><br/>
                Erişim Modu: <b>${escapeHtml(p.access_mode)}</b><br/>
                Gereken Tim / Vinç: <b>${escapeHtml(p.required_heavy_teams)} tim / ${escapeHtml(p.required_cranes)} vinç</b>
              </div>
            </div>`
          )
          .addTo(map);
      });

      // Wave 3 Dynamic Overlay Layer (Validation error map, Tsunami, FFE, Landslide, Knapsack)
      map.addSource('wave3-overlay-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'wave3-overlay-fill',
        type: 'fill',
        source: 'wave3-overlay-source',
        filter: ['==', '$type', 'Polygon'],
        paint: {
          'fill-color': ['coalesce', ['get', 'color'], '#f59e0b'],
          'fill-opacity': 0.42,
          'fill-outline-color': '#ffffff',
        },
      });

      map.addLayer({
        id: 'wave3-overlay-line',
        type: 'line',
        source: 'wave3-overlay-source',
        filter: ['==', '$type', 'LineString'],
        paint: {
          'line-color': ['coalesce', ['get', 'color'], '#38bdf8'],
          'line-width': 2.5,
        },
      });

      map.addLayer({
        id: 'wave3-overlay-circle',
        type: 'circle',
        source: 'wave3-overlay-source',
        filter: ['==', '$type', 'Point'],
        paint: {
          'circle-radius': 8,
          'circle-color': ['coalesce', ['get', 'color'], '#10b981'],
          'circle-stroke-width': 2,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.9,
        },
      });

      const handleWave3OverlayClick = (e: maplibregl.MapLayerMouseEvent) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const p = (e.features[0].properties || {}) as Record<string, unknown>;
        const rows = Object.entries(p)
          .slice(0, 6)
          .map(([k, v]) => `<div>${escapeHtml(k)}: <b>${escapeHtml(v)}</b></div>`)
          .join('');
        const isValOverlay = wave3OverlayKindRef.current === 'validation';
        const overlayBadge = renderOriginBadgeHtml(
          isValOverlay ? 'measured' : isLiveApiRef.current ? 'model' : 'synthetic',
          isValOverlay
            ? 'Zenodo Saha Gözlemi + Model Kıyaslaması'
            : 'Çoklu Tehlike / Güçlendirme Model Çıktısı'
        );
        if (popupRef.current) popupRef.current.remove();
        popupRef.current = new Popup({ offset: 10, maxWidth: '280px' })
          .setLngLat(e.lngLat)
          .setHTML(`<div style="font-family:sans-serif;font-size:11px;line-height:1.5">${overlayBadge}${rows}</div>`)
          .addTo(map);
      };
      map.on('click', 'wave3-overlay-fill', handleWave3OverlayClick);
      map.on('click', 'wave3-overlay-line', handleWave3OverlayClick);
      map.on('click', 'wave3-overlay-circle', handleWave3OverlayClick);

      applyBasemapLayers(map, basemapModeRef.current);

      // 9. MTA Active Fault Lines
      map.addSource('faults-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'faults-glow',
        type: 'line',
        source: 'faults-source',
        paint: {
          'line-color': '#ef4444',
          'line-width': 8,
          'line-opacity': 0.35,
          'line-blur': 3,
        },
      });

      map.addLayer({
        id: 'faults-line',
        type: 'line',
        source: 'faults-source',
        paint: {
          'line-color': '#ff2d55',
          'line-width': 3.2,
          'line-opacity': 0.95,
        },
      });

      // 10. AFAD Strong-Motion Stations
      map.addSource('stations-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'stations-pulse',
        type: 'circle',
        source: 'stations-source',
        paint: {
          'circle-radius': 14,
          'circle-color': '#06b6d4',
          'circle-opacity': 0.25,
        },
      });

      map.addLayer({
        id: 'stations-circles',
        type: 'circle',
        source: 'stations-source',
        paint: {
          'circle-radius': 7,
          'circle-color': '#0891b2',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#ffffff',
          'circle-opacity': 0.95,
        },
      });

      map.on('click', 'stations-circles', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const coords = e.lngLat;
        const rawName = String(props.name || props.code || 'İstasyon');
        const recPga = Number(props.pga_recorded_g || 0);
        const originBadge = renderOriginBadgeHtml(
          isLiveApiRef.current ? 'measured' : 'synthetic',
          isLiveApiRef.current ? 'AFAD/KOERI USGS us6000jllz Kaydı' : 'Çevrimdışı Örnek İstasyon'
        );

        const content = `
          ${originBadge}
          <div class="popup-bld-header">
            <span class="popup-bld-id text-cyan-300 font-bold">${escapeHtml(props.code || 'ST')} • ${escapeHtml(rawName)}</span>
            <span class="hazard-badge status-online">${escapeHtml(props.network || 'AFAD')}</span>
          </div>
          <div class="popup-row">
            <span>Kaydedilen PGA:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${recPga.toFixed(3)} g</span>
          </div>
          <div class="popup-row">
            <span>Kaydedilen PGV:</span>
            <span class="popup-val font-mono text-amber-300">${Number(props.pgv_recorded_cms || 0).toFixed(1)} cm/s</span>
          </div>
          <div class="popup-row">
            <span>Gözlenen Şiddet (MMI):</span>
            <span class="popup-val font-mono text-white">${escapeHtml(props.mmi_observed ?? '--')}</span>
          </div>
          <div class="popup-row">
            <span>İstasyon Vs30:</span>
            <span class="popup-val font-mono text-teal-300">${escapeHtml(props.vs30_ms ?? 360)} m/s</span>
          </div>
          <button
            type="button"
            data-action="open-spectrum"
            style="width: 100%; margin-top: 8px; padding: 6px 10px; background: #0891b2; color: #fff; font-size: 11px; font-weight: 700; border-radius: 6px; border: none; cursor: pointer;"
          >
            📈 İstasyon Tepki Spektrumu Sa(T)
          </button>
        `;
        if (popupRef.current) popupRef.current.remove();
        popupRef.current = new Popup({ offset: 12, maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(content)
          .addTo(map);
        popupRef.current
          .getElement()
          ?.querySelector('[data-action="open-spectrum"]')
          ?.addEventListener('click', () => {
            popupRef.current?.remove();
            setSpectrumData({
              title: rawName,
              pga: recPga > 0 ? recPga : maxPgaRef.current,
              highlightPeriod: 0.5,
            });
            setIsSpectrumModalOpen(true);
          });
      });

      map.on('click', 'faults-line', (e) => {
        if (gisToolModeRef.current !== 'none') return;
        if (!e.features || e.features.length === 0) return;
        const props = (e.features[0].properties || {}) as Record<string, unknown>;
        const coords = e.lngLat;
        const originBadge = renderOriginBadgeHtml(
          isLiveApiRef.current ? 'measured' : 'synthetic',
          isLiveApiRef.current ? 'GEM Harmonized / MTA Diri Fay Kataloğu' : 'Çevrimdışı Örnek Fay'
        );

        const content = `
          ${originBadge}
          <div class="popup-bld-header">
            <span class="popup-bld-id text-rose-300 font-bold">${escapeHtml(props.name || 'Aktif Fay Segmenti')}</span>
            <span class="hazard-badge badge-severe">GEM / MTA</span>
          </div>
          <div class="popup-row">
            <span>Kırılma Mekanizması:</span>
            <span class="popup-val text-slate-200">${escapeHtml(props.mechanism || 'Strike-Slip')}</span>
          </div>
          <div class="popup-row">
            <span>Kayma Hızı:</span>
            <span class="popup-val font-mono text-amber-300">${escapeHtml(props.slip_rate_mm_yr ?? '--')} mm/yıl</span>
          </div>
          <div class="popup-row">
            <span>Segment Uzunluğu:</span>
            <span class="popup-val font-mono text-cyan-300">${escapeHtml(props.length_km ?? '--')} km</span>
          </div>
          <div class="popup-row">
            <span>Aktivite / Katalog:</span>
            <span class="popup-val text-xs text-slate-300">${escapeHtml(props.last_rupture || 'Holocene')}</span>
          </div>
        `;
        if (popupRef.current) popupRef.current.remove();
        popupRef.current = new Popup({ offset: 12, maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(content)
          .addTo(map);
      });

      map.on('mouseenter', 'stations-circles', () => { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', 'stations-circles', () => { map.getCanvas().style.cursor = ''; });
      map.on('mouseenter', 'faults-line', () => { map.getCanvas().style.cursor = 'pointer'; });
      map.on('mouseleave', 'faults-line', () => { map.getCanvas().style.cursor = ''; });

      // 11. Soil Liquefaction Susceptibility
      map.addSource('liquefaction-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'liquefaction-fill',
        type: 'fill',
        source: 'liquefaction-source',
        paint: {
          'fill-color': [
            'interpolate',
            ['linear'],
            ['get', 'lpi'],
            2.0,
            'rgba(20, 184, 166, 0.22)',
            8.0,
            'rgba(245, 158, 11, 0.40)',
            15.0,
            'rgba(239, 68, 68, 0.65)',
          ],
          'fill-outline-color': 'rgba(20, 184, 166, 0.45)',
        },
      });

      // 12. GIS Measurement Graphics Source & Layers
      map.addSource('measurement-source', {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'measurement-fill',
        type: 'fill',
        source: 'measurement-source',
        filter: ['==', '$type', 'Polygon'],
        paint: {
          'fill-color': 'rgba(6, 182, 212, 0.25)',
          'fill-outline-color': '#06b6d4',
        },
      });

      map.addLayer({
        id: 'measurement-line',
        type: 'line',
        source: 'measurement-source',
        filter: ['==', '$type', 'LineString'],
        paint: {
          'line-color': ['case', ['==', ['get', 'kind'], 'custom_fault'], '#f43f5e', '#06b6d4'],
          'line-width': 3.5,
          'line-dasharray': [2, 1],
        },
      });

      map.addLayer({
        id: 'measurement-points',
        type: 'circle',
        source: 'measurement-source',
        filter: ['==', '$type', 'Point'],
        paint: {
          'circle-radius': 5,
          'circle-color': '#ffffff',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#06b6d4',
        },
      });

      map.on('click', (e) => {
        setGisToolMode((currMode) => {
          if (currMode === 'distance' || currMode === 'area' || currMode === 'fault') {
            const newPt: [number, number] = [e.lngLat.lng, e.lngLat.lat];
            setMeasureCoords((prev) => [...prev, newPt]);
          }
          return currMode;
        });
      });

      runScenario(PRESET_SCENARIOS[0]);
    });

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, [runScenario, applyBasemapLayers]);

  // Handle Scenario Selection
  const handleSelectScenario = (id: string) => {
    const target = PRESET_SCENARIOS.find((s) => s.id === id);
    if (!target) return;
    setActiveScenario(target);
    runScenario(target);

    if (mapRef.current) {
      if (id === 'pazarcik') {
        mapRef.current.flyTo({
          center: [36.16, 36.202],
          zoom: 13.8,
          pitch: 55,
          bearing: -15,
          speed: 1.2,
        });
      } else if (id === 'elbistan') {
        mapRef.current.flyTo({
          center: [36.165, 36.205],
          zoom: 13.2,
          pitch: 45,
          bearing: 10,
          speed: 1.2,
        });
      } else if (id === 'defne') {
        mapRef.current.flyTo({
          center: [36.13, 36.12],
          zoom: 14.0,
          pitch: 55,
          bearing: -5,
          speed: 1.2,
        });
      } else if (id === 'marmara') {
        mapRef.current.flyTo({
          center: [28.877, 40.980],
          zoom: 14.6,
          pitch: 56,
          bearing: -12,
          speed: 1.2,
        });
      }
    }
  };

  // Handle Custom Simulation Execution
  const handleRunCustomSimulation = (params: CustomSimulationParams) => {
    const customScenario: EarthquakeScenario = {
      id: 'custom',
      name: `Özel Simülasyon (Mw ${params.magnitude.toFixed(1)})`,
      shortName: `Özel Mw ${params.magnitude.toFixed(1)}`,
      magnitude: params.magnitude,
      depthKm: params.depthKm,
      epicenter: [params.epicenterLon, params.epicenterLat],
      faultMechanism: params.faultMechanism,
      description: `Kullanıcı tanımlı senaryo (Bölge: ${(params.region ?? 'antakya').toUpperCase()}, Derinlik ${params.depthKm}km, Vs30 ${params.vs30}m/s).`,
      dateStr: 'Özel Simülasyon',
      region: params.region,
      fastMode: params.fastMode,
      occupancy: params.occupancy,
      useCsm: params.useCsm,
      enableDirectivity: params.enableDirectivity,
      topoSt: params.topoSt,
      krigingPgaMultiplier: params.krigingPgaMultiplier,
      lpiDefault: params.lpiDefault,
      faultTrace: params.faultTrace,
    };
    setActiveScenario(customScenario);
    runScenario(customScenario);

    if (mapRef.current) {
      mapRef.current.flyTo({
        center: [params.epicenterLon, params.epicenterLat],
        zoom: 13.5,
        pitch: 50,
        bearing: -10,
        speed: 1.2,
      });
    }
  };

  const handleSimulateCustomFault = () => {
    if (measureCoords.length < 2) return;
    const avgLon = measureCoords.reduce((s, p) => s + p[0], 0) / measureCoords.length;
    const avgLat = measureCoords.reduce((s, p) => s + p[1], 0) / measureCoords.length;
    const customFaultScenario: EarthquakeScenario = {
      id: 'custom',
      name: `Özel Fay Kırılması (Mw ${activeScenario.magnitude.toFixed(1)})`,
      shortName: `Özel Fay Mw ${activeScenario.magnitude.toFixed(1)}`,
      magnitude: activeScenario.magnitude,
      depthKm: activeScenario.depthKm,
      epicenter: [avgLon, avgLat],
      faultMechanism: activeScenario.faultMechanism,
      description: `Haritadan çizilen ${measureCoords.length} noktalı fay kırılma senaryosu (Directivity aktif).`,
      dateStr: 'Özel Fay İzi',
      region: activeRegion,
      fastMode: activeScenario.fastMode ?? true,
      occupancy: activeScenario.occupancy ?? 'NIGHT',
      enableDirectivity: true,
      faultTrace: measureCoords,
    };
    setActiveScenario(customFaultScenario);
    runScenario(customFaultScenario);
    setGisToolMode('none');
  };

  const handleRunAftershock = async () => {
    if (!cityScaleState || isRunningAftershock) return;
    setIsRunningAftershock(true);
    try {
      const afterMag = Math.max(5.0, Number((activeScenario.magnitude - 1.0).toFixed(1)));
      const res = await runAftershockSequence({
        region: cityScaleState.region,
        base_scenario_id: cityScaleState.scenarioId,
        aftershock_mag: afterMag,
        fault_trace: activeScenario.faultTrace,
        occupancy: activeScenario.occupancy ?? 'NIGHT',
        enable_directivity: true,
      });
      if (!res) return;
      setAftershockInfo(res);
      const nextState: CityScaleState = {
        ...cityScaleState,
        scenarioId: res.aftershock_scenario_id,
        tileUrlTemplate: resolveTileUrlTemplate(
          cityScaleState.region,
          res.aftershock_scenario_id,
          res.tile_url_template
        ),
        collapsedBuildings: Math.round(res.post_collapse_count),
      };
      setCityScaleState(nextState);
      syncCityVectorTiles(nextState, layersVisibility.buildings3d);
      setMetrics((prev) => {
        if (!prev) return prev;
        const nextCollapsed = Math.round(res.post_collapse_count);
        const nextFatal = Math.round(prev.estimatedFatalities + res.incremental_fatalities);
        return {
          ...prev,
          collapsedBuildings: nextCollapsed,
          collapsedPercent:
            prev.totalBuildings > 0
              ? Number(((nextCollapsed / prev.totalBuildings) * 100).toFixed(1))
              : prev.collapsedPercent,
          estimatedFatalities: nextFatal,
        };
      });
    } finally {
      setIsRunningAftershock(false);
    }
  };

  const handleTogglePinScenario = () => {
    if (pinnedScenario) {
      setPinnedScenario(null);
      return;
    }
    if (!metrics) return;
    setPinnedScenario({
      label: activeScenario.shortName,
      scenarioId: cityScaleState?.scenarioId ?? activeScenario.id,
      collapsedBuildings: metrics.collapsedBuildings,
      estimatedFatalities: metrics.estimatedFatalities,
      maxPga: metrics.maxPga,
    });
  };

  const handleSelectBuildingFromInventory = (bld: BuildingInventoryItem) => {
    if (mapRef.current) {
      mapRef.current.flyTo({
        center: bld.coordinates,
        zoom: 16.5,
        pitch: 65,
        bearing: 33,
        speed: 1.4,
      });
    }
    setSelectedBuilding(bld);
  };

  const handleCameraPreset = (preset: 'antakya-3d' | 'istanbul-3d' | 'regional' | 'hospital') => {
    if (!mapRef.current) return;
    if (preset === 'antakya-3d') {
      mapRef.current.flyTo({
        center: [36.16, 36.202],
        zoom: 14.5,
        pitch: 62,
        bearing: -25,
        speed: 1.4,
      });
    } else if (preset === 'istanbul-3d') {
      mapRef.current.flyTo({
        center: [28.978, 41.008],
        zoom: 14.5,
        pitch: 55,
        bearing: -15,
        speed: 1.4,
      });
    } else if (preset === 'regional') {
      mapRef.current.flyTo({
        center: [36.5, 36.8],
        zoom: 8.4,
        pitch: 0,
        bearing: 0,
        speed: 1.4,
      });
    } else if (preset === 'hospital') {
      mapRef.current.flyTo({
        center: [36.1428, 36.2165],
        zoom: 15.6,
        pitch: 50,
        bearing: 40,
        speed: 1.4,
      });
    }
  };

  const handleExportGeoJSON = () => {
    const data = currentDataRef.current.shakeMap;
    if (!data || !data.features || data.features.length === 0) {
      alert('Dışa aktarılacak ShakeMap verisi bulunamadı.');
      return;
    }
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/geo+json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `zeminrisk_${activeScenario.id}_shakemap.geojson`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleShowWave3Overlay = (
    geojson: GeoJSON.FeatureCollection,
    title: string,
    kind: string
  ) => {
    const map = mapRef.current;
    if (!map) return;
    const src = map.getSource('wave3-overlay-source') as maplibregl.GeoJSONSource | undefined;
    if (src) {
      src.setData(geojson);
      setWave3Overlay({ title, kind, count: geojson.features?.length ?? 0 });
      let minLon = Infinity;
      let minLat = Infinity;
      let maxLon = -Infinity;
      let maxLat = -Infinity;
      const expand = (pt: number[]) => {
        if (pt.length < 2) return;
        const [lon, lat] = pt;
        if (lon < minLon) minLon = lon;
        if (lon > maxLon) maxLon = lon;
        if (lat < minLat) minLat = lat;
        if (lat > maxLat) maxLat = lat;
      };
      for (const feat of geojson.features || []) {
        const g = feat.geometry;
        if (!g) continue;
        if (g.type === 'Point') expand(g.coordinates);
        else if (g.type === 'LineString') g.coordinates.forEach(expand);
        else if (g.type === 'Polygon') g.coordinates[0]?.forEach(expand);
      }
      if (Number.isFinite(minLon) && Number.isFinite(minLat)) {
        map.fitBounds(
          [
            [minLon, minLat],
            [maxLon, maxLat],
          ],
          { padding: 80, maxZoom: 14.5, duration: 900 }
        );
      }
    }
  };

  const handleClearWave3Overlay = () => {
    const map = mapRef.current;
    const src = map?.getSource('wave3-overlay-source') as maplibregl.GeoJSONSource | undefined;
    if (src) {
      src.setData({ type: 'FeatureCollection', features: [] });
    }
    setWave3Overlay(null);
  };

  return (
    <div className="app-container">
      {/* 1. Header Bar */}
      <Header
        currentCoordinates={currentCoords}
        isLiveApi={isLiveApi}
        activeScenarioName={activeScenario.name}
        activeRegion={activeRegion}
        provenance={dataProvenance}
        onOpenCustomSim={() => setIsCustomModalOpen(true)}
        onOpenValidation={() => setIsValidationModalOpen(true)}
        onOpenInventory={() => setIsInventoryDrawerOpen(true)}
        onOpenReport={() => setIsReportModalOpen(true)}
        onToggleGisTools={() => {
          setGisToolMode((curr) => (curr === 'none' ? 'distance' : 'none'));
          setMeasureCoords([]);
        }}
        isGisToolsActive={gisToolMode !== 'none'}
        onToggleWavePlayer={() => setIsWavePlayerOpen(!isWavePlayerOpen)}
        isWavePlayerActive={isWavePlayerOpen}
        onOpenEvacuation={() => setIsEvacuationDrawerOpen(true)}
        onOpenLiveSeismic={() => setIsLiveSeismicOpen(true)}
        onOpenCompare={() => setIsCompareModalOpen(true)}
        onOpenExport={() => setIsExportModalOpen(true)}
        onToggleTerrain={() => setIs3dTerrainActive((prev) => !prev)}
        isTerrainActive={is3dTerrainActive}
        onOpenDebrisLogistics={() => setIsDebrisModalOpen(true)}
        onOpenSecondaryHazards={() => setIsSecondaryHazardsOpen(true)}
        onToggleCinematicTour={() => setIsCinematicTourActive((prev) => !prev)}
        isCinematicTourActive={isCinematicTourActive}
        onOpenRetrofit={() => setIsRetrofitModalOpen(true)}
        onOpenRemediation={() => setIsRemediationModalOpen(true)}
        onOpenUsar={() => setIsUsarModalOpen(true)}
        onOpenShm={() => setIsShmModalOpen(true)}
        onOpenStratigraphy={() => setIsStratigraphyModalOpen(true)}
        onOpenShelterAllocation={() => setIsShelterModalOpen(true)}
        onOpenFieldInspection={() => setIsFieldInspectionOpen(true)}
      />

      {/* 2. Top-Center Live Metrics Panel */}
      <MetricsPanel metrics={metrics} loading={loading} />

      {/* 2b. Compact Wave 3 Command Strip (Epistemic P16-P84, Scenario Delta Pin, 1-Click Artçı, Overlay Chip) */}
      {(metrics || wave3Overlay) && (
        <div className="fixed top-[178px] left-1/2 -translate-x-1/2 z-20 flex flex-wrap items-center gap-2 px-3 py-1 rounded-xl bg-slate-900/90 border border-slate-700/80 backdrop-blur-md shadow-xl text-[11px] text-slate-200 max-w-[95vw]">
          {metrics && metrics.collapseP16 !== undefined && metrics.collapseP84 !== undefined && (
            <span className="font-mono text-cyan-300 px-1.5 py-0.5 rounded bg-cyan-950/60 border border-cyan-800/50">
              P16–P84 Göçme: {Math.round(metrics.collapseP16).toLocaleString('tr-TR')}–
              {Math.round(metrics.collapseP84).toLocaleString('tr-TR')}
            </span>
          )}
          {metrics && (
            <button
              onClick={handleTogglePinScenario}
              className={`px-2 py-0.5 rounded font-semibold flex items-center gap-1 transition-colors ${
                pinnedScenario
                  ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                  : 'bg-slate-800 hover:bg-slate-700 text-slate-300'
              }`}
              title="Mevcut senaryoyu referans (baseline) olarak sabitle ve yeni senaryolarla farkı (Δ) gör"
            >
              <Pin className="w-3 h-3" />
              <span>{pinnedScenario ? `Ref: ${pinnedScenario.label} (Kaldır)` : 'Baseline Sabitle'}</span>
            </button>
          )}
          {metrics && pinnedScenario && (() => {
            const delta = computeScenarioDelta(
              {
                collapsed: metrics.collapsedBuildings,
                fatalities: metrics.estimatedFatalities,
                maxPga: metrics.maxPga,
              },
              {
                collapsed: pinnedScenario.collapsedBuildings,
                fatalities: pinnedScenario.estimatedFatalities,
                maxPga: pinnedScenario.maxPga,
              }
            );
            const signC = delta.deltaCollapsed >= 0 ? '+' : '';
            const signF = delta.deltaFatalities >= 0 ? '+' : '';
            return (
              <span className="font-mono text-amber-300">
                Δ Göçme: {signC}{delta.deltaCollapsed.toLocaleString('tr-TR')} • Δ Can: {signF}{delta.deltaFatalities.toLocaleString('tr-TR')}
              </span>
            );
          })()}
          {cityScaleState && (
            <button
              onClick={handleRunAftershock}
              disabled={isRunningAftershock}
              className="px-2 py-0.5 rounded bg-rose-600/80 hover:bg-rose-500 text-white font-semibold flex items-center gap-1 disabled:opacity-50 transition-colors"
              title="Aktif senaryonun hasar matrisi üzerine Markov artçı sarsıntı zinciri uygula"
            >
              <Zap className="w-3 h-3" />
              <span>
                {isRunningAftershock
                  ? 'Artçı Hesaplanıyor...'
                  : `1-Tık Artçı (Mw ${Math.max(5.0, activeScenario.magnitude - 1.0).toFixed(1)})`}
              </span>
            </button>
          )}
          {aftershockInfo && (
            <span className="font-mono text-rose-300">
              +{Math.round(aftershockInfo.incremental_collapse_count)} ek göçme ({aftershockInfo.compute_ms} ms)
            </span>
          )}
          {wave3Overlay && (
            <span className="flex items-center gap-1.5 px-2 py-0.5 rounded bg-emerald-950/70 border border-emerald-500/40 text-emerald-200 font-semibold">
              <span>
                Katman: {wave3Overlay.title} ({wave3Overlay.count})
              </span>
              <button
                type="button"
                onClick={handleClearWave3Overlay}
                className="text-emerald-300 hover:text-white underline ml-1"
              >
                Katmanı Kapat
              </button>
            </span>
          )}
        </div>
      )}

      {/* 3. Floating Left Panel: Layer Controls & Scenario Selector */}
      <aside className="gis-floating-left">
        <ScenarioSelector
          scenarios={PRESET_SCENARIOS}
          activeScenarioId={activeScenario.id}
          onSelectScenario={handleSelectScenario}
          onOpenCustomModal={() => setIsCustomModalOpen(true)}
          loading={loading}
        />

        <LayerControls
          visibility={layersVisibility}
          onToggle={handleToggleLayer}
          onToggleAll={handleToggleAllLayers}
          isLiveApi={isLiveApi}
          activeRegion={activeRegion}
        />
      </aside>

      {/* 4. Floating Right Panel: Basemap Switcher & Legend & GIS Toolbox */}
      <aside className="gis-floating-right">
        <BasemapSwitcher currentMode={basemapMode} onModeChange={handleBasemapChange} />
        <Legend
          visibility={layersVisibility}
          isLiveApi={isLiveApi}
          activeRegion={activeRegion}
        />
        {gisToolMode !== 'none' && (
          <GisToolbox
            activeTool={gisToolMode}
            onSelectTool={(tool) => {
              setGisToolMode(tool);
              setMeasureCoords([]);
            }}
            measurementResult={measureResult}
            onClear={() => setMeasureCoords([])}
            onOpenTransectModal={() => setIsTransectModalOpen(true)}
            onSimulateCustomFault={handleSimulateCustomFault}
            faultVertexCount={measureCoords.length}
          />
        )}
      </aside>

      {/* 5. Camera View Presets */}
      <div className="camera-controls">
        <button
          className="cam-btn"
          onClick={() => handleCameraPreset('antakya-3d')}
          title="Antakya 3D kentsel görünümü"
        >
          <Building size={14} className="text-cyan-400" />
          <span>Antakya 3D</span>
        </button>
        <button
          className="cam-btn"
          onClick={() => handleCameraPreset('istanbul-3d')}
          title="İstanbul 3D kentsel görünümü (1,34M Bina)"
        >
          <Building size={14} className="text-rose-400" />
          <span>İstanbul 3D</span>
        </button>
        <button
          className="cam-btn"
          onClick={() => handleCameraPreset('regional')}
          title="Bölgesel Doğu Anadolu Fayı ShakeMap görünümü"
        >
          <Activity size={14} className="text-amber-400" />
          <span>Bölgesel Harita</span>
        </button>
        <button
          className="cam-btn"
          onClick={() => handleCameraPreset('hospital')}
          title="Acil Sahra Hastanesi ve İtfaiye Merkezi Odaklanması"
        >
          <Compass size={14} className="text-purple-400" />
          <span>Sahra Hastanesi</span>
        </button>
        <button
          className="cam-btn"
          onClick={() => {
            setSpectrumData({
              title: 'Antakya Asi Havzası',
              pga: metrics?.maxPga ?? 1.05,
              highlightPeriod: 0.5,
            });
            setIsSpectrumModalOpen(true);
          }}
          title="TBDY-2018 Tepki Spektrumu Sa(T)"
        >
          <TrendingUp size={14} className="text-rose-400" />
          <span>TBDY-2018 Spektrum</span>
        </button>
        <button
          className="cam-btn"
          onClick={() => setIsTransectModalOpen(true)}
          title="Antakya Havzası Jeolojik ve Topoğrafik Arazi Kesiti"
        >
          <Activity size={14} className="text-cyan-400" />
          <span>Zemin Kesiti</span>
        </button>
        <button
          className="cam-btn"
          onClick={handleExportGeoJSON}
          title="Kalibre Edilmiş ShakeMap GeoJSON İndir"
        >
          <Download size={14} className="text-emerald-400" />
          <span>GeoJSON İndir</span>
        </button>
      </div>

      {/* 5b. Persistent Map Data-Origin Status Strip */}
      <div
        className="fixed bottom-3 left-1/2 -translate-x-1/2 z-20 hidden sm:flex items-center gap-2 px-3 py-1 rounded-full bg-slate-950/90 border border-slate-700/80 backdrop-blur-md shadow-xl text-[10px] text-slate-300"
        title="Harita üzerindeki her katman gerçek ölçüm, fiziksel model tahmini veya sentetik veri olarak işaretlenmiştir"
      >
        {(['measured', 'model', 'synthetic'] as const).map((kind) => {
          const meta = PROVENANCE_META[kind];
          return (
            <span
              key={kind}
              style={{
                color: meta.color,
                backgroundColor: meta.bg,
                border: `1px solid ${meta.border}`,
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-extrabold tracking-wide"
              title={meta.description}
            >
              <span>{meta.label}</span>
            </span>
          );
        })}
        <span className="text-slate-500">•</span>
        <span className={isLiveApi ? 'text-emerald-300 font-semibold' : 'text-amber-300 font-semibold'}>
          {isLiveApi ? 'Canlı API (Ölçüm + Model)' : 'Çevrimdışı Sentetik Mod'}
        </span>
      </div>

      {/* Modals & Drawers (Code-split via React.lazy) */}
      <Suspense fallback={null}>
        {/* 6. Custom Simulation Modal */}
        {isCustomModalOpen && (
          <CustomSimulationModal
            isOpen={isCustomModalOpen}
            onClose={() => setIsCustomModalOpen(false)}
            onRunSimulation={handleRunCustomSimulation}
            initialParams={{
              region: activeRegion,
              magnitude: activeScenario.magnitude,
              depthKm: activeScenario.depthKm,
              epicenterLat: activeScenario.epicenter[1],
              epicenterLon: activeScenario.epicenter[0],
            }}
          />
        )}

        {/* 7. Response Spectrum Modal */}
        {isSpectrumModalOpen && (
          <ResponseSpectrumModal
            isOpen={isSpectrumModalOpen}
            onClose={() => setIsSpectrumModalOpen(false)}
            title={spectrumData.title}
            pga={spectrumData.pga}
            highlightPeriod={spectrumData.highlightPeriod}
            scenario={activeScenario}
            coords={currentCoords}
          />
        )}

        {/* 8. Building Dossier Modal (TBDY-2018 Engineering Report) */}
        {selectedBuilding && (
          <BuildingDossierModal
            building={selectedBuilding}
            onClose={() => setSelectedBuilding(null)}
            isLiveApi={isLiveApi}
            scenarioId={cityScaleState?.scenarioId}
          />
        )}

        {/* 9. Municipal & AFAD Executive Disaster Report Modal */}
        {isReportModalOpen && (
          <ExecutiveReportModal
            pgaG={metrics?.maxPga ?? 1.05}
            scenarioName={activeScenario.name}
            activeRegion={activeRegion}
            magnitude={activeScenario.magnitude}
            onClose={() => setIsReportModalOpen(false)}
          />
        )}

        {/* 10. Building Inventory & Search/Filter Drawer */}
        {isInventoryDrawerOpen && (
          <BuildingInventoryDrawer
            isOpen={isInventoryDrawerOpen}
            onClose={() => setIsInventoryDrawerOpen(false)}
            buildings={buildingsList}
            onSelectBuilding={handleSelectBuildingFromInventory}
            region={cityScaleState?.region}
            scenarioId={cityScaleState?.scenarioId}
            totalCityBuildings={cityScaleState?.totalBuildings ?? metrics?.totalBuildings}
            isLiveApi={isLiveApi}
          />
        )}

        {/* 11. Topographic & Geotechnical Transect Modal */}
        {isTransectModalOpen && (
          <TransectProfileModal
            onClose={() => setIsTransectModalOpen(false)}
            customCoords={measureCoords.length >= 2 ? measureCoords : undefined}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
          />
        )}

        {/* 12. Geotechnical Borehole Log Modal */}
        {selectedBoreholeId && (
          <BoreholeModal
            boreholeId={selectedBoreholeId}
            pgaG={metrics?.maxPga ?? 1.05}
            onClose={() => setSelectedBoreholeId(null)}
          />
        )}

        {/* 13. 4D Dynamic Seismic Wave Propagation & Seismogram Player */}
        {isWavePlayerOpen && (
          <WavePropagationPlayer
            pgaG={metrics?.maxPga ?? 1.05}
            epicenter={activeScenario.epicenter}
            activeRegion={activeRegion}
            onWaveStateUpdate={handleWaveStateUpdate}
            onClose={() => setIsWavePlayerOpen(false)}
          />
        )}

        {/* 14. Emergency Evacuation Route Drawer & Debris Clearance Simulator */}
        {isEvacuationDrawerOpen && (
          <EvacuationRouteDrawer
            isOpen={isEvacuationDrawerOpen}
            onClose={() => setIsEvacuationDrawerOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            onApplyRoute={handleApplyEvacuationRoute}
          />
        )}

        {/* 15. Real-Time Seismicity & Early Warning Drawer */}
        {isLiveSeismicOpen && (
          <LiveSeismicDrawer
            isOpen={isLiveSeismicOpen}
            onClose={() => setIsLiveSeismicOpen(false)}
            activeRegion={activeRegion}
            onSelectEventForSimulation={handleLiveEventSelect}
          />
        )}

        {/* 16. Comprehensive GIS Data Export Hub Modal */}
        {isExportModalOpen && (
          <ExportDataModal
            isOpen={isExportModalOpen}
            onClose={() => setIsExportModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            magnitude={activeScenario.magnitude}
            scenarioId={cityScaleState?.scenarioId}
            isLiveApi={isLiveApi}
          />
        )}

        {/* 17. Multi-Scenario Benchmark Sensitivity Comparison Modal */}
        {isCompareModalOpen && (
          <ScenarioCompareModal
            isOpen={isCompareModalOpen}
            onClose={() => setIsCompareModalOpen(false)}
            activeRegion={activeRegion}
            onSelectScenario={handleSelectScenarioById}
          />
        )}

        {/* 18. Debris Removal Logistics & Fleet Dispatch Modal */}
        {isDebrisModalOpen && (
          <DebrisLogisticsModal
            isOpen={isDebrisModalOpen}
            onClose={() => setIsDebrisModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            magnitude={activeScenario.magnitude}
          />
        )}

        {/* 19. Multi-Hazard Secondary Cascades: Fire & Flood Inundation Modal */}
        {isSecondaryHazardsOpen && (
          <SecondaryHazardsModal
            isOpen={isSecondaryHazardsOpen}
            onClose={() => setIsSecondaryHazardsOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            scenarioId={cityScaleState?.scenarioId ?? 'default'}
            onShowOnMap={handleShowWave3Overlay}
          />
        )}

        {/* 20. 3D Cinematic Inspection Flight Tour HUD */}
        {isCinematicTourActive && (
          <CinematicTourWidget
            map={mapRef.current}
            isOpen={isCinematicTourActive}
            onClose={() => setIsCinematicTourActive(false)}
          />
        )}

        {/* 21. Structural Retrofit & Urban Mitigation ROI Decision Engine */}
        {isRetrofitModalOpen && (
          <RetrofitModal
            isOpen={isRetrofitModalOpen}
            onClose={() => setIsRetrofitModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            scenarioId={cityScaleState?.scenarioId ?? 'default'}
            onShowOnMap={handleShowWave3Overlay}
          />
        )}

        {/* 22. Geotechnical Ground Improvement & Soil Remediation Simulator */}
        {isRemediationModalOpen && (
          <SoilRemediationModal
            isOpen={isRemediationModalOpen}
            onClose={() => setIsRemediationModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
          />
        )}

        {/* 23. INSARAG / AFAD USAR Incident Commander Board */}
        {isUsarModalOpen && (
          <UsarCommanderModal
            isOpen={isUsarModalOpen}
            onClose={() => setIsUsarModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            magnitude={activeScenario.magnitude}
          />
        )}

        {/* 24. Structural Health Monitoring (SHM) & IoT Sensor Telemetry */}
        {isShmModalOpen && (
          <ShmSensorsModal
            isOpen={isShmModalOpen}
            onClose={() => setIsShmModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
          />
        )}

        {/* 25. 3D Geotechnical Subsurface Stratigraphy & Bedrock Resonance */}
        {isStratigraphyModalOpen && (
          <StratigraphyModal
            isOpen={isStratigraphyModalOpen}
            onClose={() => setIsStratigraphyModalOpen(false)}
            currentLat={currentCoords.lat}
            currentLon={currentCoords.lng}
            activeRegion={activeRegion}
          />
        )}

        {/* 26. Emergency Evacuation & Shelter Allocation Operations Research */}
        {isShelterModalOpen && (
          <ShelterAllocationModal
            isOpen={isShelterModalOpen}
            onClose={() => setIsShelterModalOpen(false)}
            currentPga={metrics?.maxPga ?? 1.05}
            activeRegion={activeRegion}
            magnitude={activeScenario.magnitude}
          />
        )}

        {/* 27. ATC-20 Field Inspection & Bayesian Calibration */}
        {isFieldInspectionOpen && (
          <FieldInspectionModal
            isOpen={isFieldInspectionOpen}
            onClose={() => setIsFieldInspectionOpen(false)}
            activeRegion={activeRegion}
          />
        )}

        {/* 28. Antakya 2023 Empirical Damage Validation Benchmark */}
        {isValidationModalOpen && (
          <ValidationModal
            isOpen={isValidationModalOpen}
            onClose={() => setIsValidationModalOpen(false)}
            onShowOnMap={handleShowWave3Overlay}
          />
        )}
      </Suspense>

      {/* Non-intrusive API Error Toast */}
      {apiErrorToast && (
        <div
          role="alert"
          className="fixed bottom-5 right-5 z-50 flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-rose-950/95 border border-rose-500/60 text-rose-100 text-xs shadow-2xl backdrop-blur-md"
        >
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{apiErrorToast}</span>
          <button
            type="button"
            onClick={() => setApiErrorToast(null)}
            className="p-0.5 rounded hover:bg-rose-900/80 text-rose-300"
            aria-label="Hata bildirimini kapat"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* 27. Interactive MapLibre WebGL Viewport */}
      <div ref={mapContainerRef} className="map-viewport" />
    </div>
  );
};

export default App;
