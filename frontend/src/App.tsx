import React, { useEffect, useRef, useState, useCallback } from 'react';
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
import { CustomSimulationModal } from './components/CustomSimulationModal';
import { ResponseSpectrumModal } from './components/ResponseSpectrumModal';
import { Legend } from './components/Legend';
import { BuildingDossierModal } from './components/BuildingDossierModal';
import { ExecutiveReportModal } from './components/ExecutiveReportModal';
import { BuildingInventoryDrawer } from './components/BuildingInventoryDrawer';
import { GisToolbox, GisToolMode } from './components/GisToolbox';
import { TransectProfileModal } from './components/TransectProfileModal';
import { BoreholeModal } from './components/BoreholeModal';
import { WavePropagationPlayer } from './components/WavePropagationPlayer';
import { EvacuationRouteDrawer } from './components/EvacuationRouteDrawer';
import { LiveSeismicDrawer } from './components/LiveSeismicDrawer';
import { ExportDataModal } from './components/ExportDataModal';
import { ScenarioCompareModal } from './components/ScenarioCompareModal';
import { DebrisLogisticsModal } from './components/DebrisLogisticsModal';
import { SecondaryHazardsModal } from './components/SecondaryHazardsModal';
import { CinematicTourWidget } from './components/CinematicTourWidget';
import { RetrofitModal } from './components/RetrofitModal';
import { SoilRemediationModal } from './components/SoilRemediationModal';
import { UsarCommanderModal } from './components/UsarCommanderModal';
import { ShmSensorsModal } from './components/ShmSensorsModal';
import { StratigraphyModal } from './components/StratigraphyModal';
import { ShelterAllocationModal } from './components/ShelterAllocationModal';
import {
  PRESET_SCENARIOS,
  loadScenarioData,
  checkApiHealth,
} from './services/api';
import {
  EarthquakeScenario,
  HazardMetrics,
  LayerVisibility,
  CustomSimulationParams,
  BuildingInventoryItem,
  WavePropagationState,
  LiveSeismicEvent,
} from './types';
import {
  Building,
  Activity,
  Compass,
  Download,
  TrendingUp,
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
  const [basemapMode, setBasemapMode] = useState<BasemapMode>('hybrid');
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

  // Selected Entities
  const [selectedBuilding, setSelectedBuilding] = useState<BuildingInventoryItem | null>(null);
  const [buildingsList, setBuildingsList] = useState<BuildingInventoryItem[]>([]);
  const [selectedBoreholeId, setSelectedBoreholeId] = useState<string | null>(null);

  // GIS Measurement Tool State
  const [gisToolMode, setGisToolMode] = useState<GisToolMode>('none');
  const [measureCoords, setMeasureCoords] = useState<Array<[number, number]>>([]);
  const [measureResult, setMeasureResult] = useState<string | null>(null);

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
  });

  const currentDataRef = useRef<{
    shakeMap?: GeoJSON.FeatureCollection;
    insarDpm?: GeoJSON.FeatureCollection;
  }>({});

  // Global callbacks for popup clicks
  useEffect(() => {
    (window as any).openBuildingDossierById = (buildingId: string) => {
      const match = buildingsList.find((b) => b.id === buildingId);
      if (match) {
        if (popupRef.current) popupRef.current.remove();
        setSelectedBuilding(match);
      }
    };
    (window as any).openBoreholeById = (bhId: string) => {
      if (popupRef.current) popupRef.current.remove();
      setSelectedBoreholeId(bhId);
    };
    return () => {
      delete (window as any).openBuildingDossierById;
      delete (window as any).openBoreholeById;
    };
  }, [buildingsList]);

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

    setVis('shakemap-points', vis.shakemap);
    setVis('shakemap-labels', vis.shakemap);
    setVis('insar-fill', vis.insar);
    setVis('buildings-3d', vis.buildings3d);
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

  // Load Scenario Data
  const runScenario = useCallback(
    async (scenario: EarthquakeScenario, customPga?: number) => {
      setLoading(true);
      try {
        const result = await loadScenarioData(scenario, customPga);
        setMetrics(result.metrics);
        setIsLiveApi(result.isLiveApi);
        setBuildingsList(result.buildingList);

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
    [updateMapData]
  );

  const handleBasemapChange = useCallback((mode: BasemapMode) => {
    setBasemapMode(mode);
    const map = mapRef.current;
    if (!map) return;
    try {
      map.setLayoutProperty('layer-base-dark', 'visibility', mode === 'dark' ? 'visible' : 'none');
      map.setLayoutProperty('layer-base-topo', 'visibility', mode === 'topo' ? 'visible' : 'none');
      map.setLayoutProperty(
        'layer-base-satellite',
        'visibility',
        mode === 'satellite' || mode === 'hybrid' ? 'visible' : 'none'
      );
      map.setLayoutProperty('layer-base-roads', 'visibility', mode === 'hybrid' ? 'visible' : 'none');
      map.setLayoutProperty('layer-base-labels', 'visibility', mode === 'hybrid' ? 'visible' : 'none');
    } catch (err) {
      console.warn('Basemap layer toggle error', err);
    }
  }, []);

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

  // Update Evacuation Route on map
  const handleApplyEvacuationRoute = useCallback(
    (params: { originId: string; destId: string; debrisCleared: boolean }) => {
      const map = mapRef.current;
      if (!map) return;
      const src = map.getSource('evacuation-route-source') as maplibregl.GeoJSONSource | undefined;
      if (!src) return;

      const originCoords: [number, number] =
        params.originId === 'odabasi'
          ? [36.148, 36.225]
          : params.originId === 'kurtulus'
          ? [36.163, 36.204]
          : [36.154, 36.211];

      const destCoords: [number, number] =
        params.destId === 'park'
          ? [36.155, 36.2005]
          : params.destId === 'fuar'
          ? [36.162, 36.228]
          : [36.1428, 36.2165];

      // Waypoints along Antakya street network
      const mid1: [number, number] = [
        (originCoords[0] + destCoords[0]) / 2 + (params.debrisCleared ? 0.0 : 0.004),
        originCoords[1] + (destCoords[1] - originCoords[1]) * 0.4,
      ];
      const mid2: [number, number] = [
        destCoords[0] + 0.002,
        originCoords[1] + (destCoords[1] - originCoords[1]) * 0.75,
      ];

      const routeLine: Array<[number, number]> = [originCoords, mid1, mid2, destCoords];

      const features: GeoJSON.Feature[] = [
        {
          type: 'Feature',
          geometry: { type: 'LineString', coordinates: routeLine },
          properties: { status: params.debrisCleared ? 'cleared' : 'detour' },
        },
      ];

      // Obstacle marker if not cleared
      if (!params.debrisCleared) {
        features.push({
          type: 'Feature',
          geometry: { type: 'Point', coordinates: [(originCoords[0] + destCoords[0]) / 2, (originCoords[1] + destCoords[1]) / 2] },
          properties: { type: 'obstacle', label: 'Enkaz Nedeniyle Kapalı Aks' },
        });
      }

      src.setData({ type: 'FeatureCollection', features });

      // Fly to route
      map.flyTo({
        center: [(originCoords[0] + destCoords[0]) / 2, (originCoords[1] + destCoords[1]) / 2],
        zoom: 14.2,
        pitch: 50,
        speed: 1.2,
      });
    },
    []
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
          description: `${ev.source} - ${ev.region}. Beklenen Antakya İvmesi: ${ev.expected_antakya_pga_g}g`,
        };
        setActiveScenario(customScen);
        runScenario(customScen, ev.expected_antakya_pga_g);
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

  // Toggle 3D Terrain & Hillshading
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    try {
      if (map.getSource('terrain-dem-source')) {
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
  }, [is3dTerrainActive]);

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

      // Interactive Click Popup for Buildings
      map.on('click', 'buildings-3d', (e) => {
        if (!e.features || e.features.length === 0) return;
        const feat = e.features[0];
        const props = feat.properties as any;
        const coordinates = e.lngLat;

        const gradeClass =
          props.damage_grade === 'D4_Collapse'
            ? 'badge-catastrophic'
            : props.damage_grade === 'D3_Extensive'
            ? 'badge-severe'
            : props.damage_grade === 'D2_Moderate'
            ? 'badge-warning'
            : 'status-online';

        const content = `
          <div class="popup-bld-header">
            <span class="popup-bld-id font-bold text-amber-300">${props.building_name || props.building_id || 'Bina Ayak İzi'}</span>
            <span class="hazard-badge ${gradeClass}">${props.damage_grade || 'Unknown'}</span>
          </div>
          <div class="popup-row">
            <span>Hasar Modu:</span>
            <span class="popup-val text-xs text-rose-300 font-semibold">${props.failure_mode || 'Ağır Hasar'}</span>
          </div>
          <div class="popup-row">
            <span>Yapı Tipi:</span>
            <span class="popup-val">${props.typology_label || props.typology || 'Betonarme Çerçeve'}</span>
          </div>
          <div class="popup-row">
            <span>Yükseklik:</span>
            <span class="popup-val font-mono">${props.height}m (${props.floors} kat)</span>
          </div>
          <div class="popup-row">
            <span>Nüfus:</span>
            <span class="popup-val">${props.occupancy} kişi</span>
          </div>
          <div class="popup-row">
            <span>Zemin İvmesi:</span>
            <span class="popup-val font-mono text-cyan-300">${props.pga_g} g</span>
          </div>
          <div class="popup-row">
            <span>Göçme Riski:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${((props.p_collapse || 0) * 100).toFixed(1)}%</span>
          </div>
          <div class="popup-row">
            <span>Tahmini Can Kaybı:</span>
            <span class="popup-val font-mono text-red-500 font-bold">${props.estimated_fatalities}</span>
          </div>
          <button
            onclick="window.openBuildingDossierById('${props.building_id}')"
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
      });

      map.on('mouseenter', 'buildings-3d', () => {
        map.getCanvas().style.cursor = 'pointer';
      });
      map.on('mouseleave', 'buildings-3d', () => {
        map.getCanvas().style.cursor = '';
      });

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
        if (!e.features || e.features.length === 0) return;
        const props = e.features[0].properties as any;
        const coords = e.lngLat;

        const content = `
          <div class="popup-bld-header">
            <span class="popup-bld-id text-cyan-300 font-bold">${props.name}</span>
            <span class="hazard-badge ${props.badge_class}">${props.status_label}</span>
          </div>
          <div class="popup-row">
            <span>Tesis Tipi:</span>
            <span class="popup-val uppercase font-semibold text-slate-200">${props.facility_type}</span>
          </div>
          <div class="popup-row">
            <span>Kapasite:</span>
            <span class="popup-val font-mono text-cyan-400 font-bold">${props.capacity}</span>
          </div>
          <div class="popup-row">
            <span>Tasarım Standardı:</span>
            <span class="popup-val">${props.seismic_design_code}</span>
          </div>
          <div class="popup-row">
            <span>Sismik İzolasyon:</span>
            <span class="popup-val ${props.has_seismic_isolation ? 'text-emerald-400 font-bold' : 'text-slate-400'}">
              ${props.has_seismic_isolation ? 'Mevcut (Kauçuk/LRB)' : 'Yok'}
            </span>
          </div>
          <div class="popup-row">
            <span>Kesinti Riski:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${((props.disruption_probability || 0) * 100).toFixed(0)}%</span>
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
        if (!e.features || e.features.length === 0) return;
        const props = e.features[0].properties as any;
        const coords = e.lngLat;
        new Popup({ className: 'custom-popup', maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              <div style="font-size: 11px; font-weight: 800; color: ${props.color}; text-transform: uppercase;">
                ${props.network_type === 'natural_gas' ? 'DOĞALGAZ ŞEBEKESİ' : 'İÇME SUYU İSALE HATTI'}
              </div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${props.name}</div>
              <div style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                Malzeme: <b style="color: #cbd5e1;">${props.material} (Ø${props.diameter_mm}mm)</b><br/>
                Uzunluk: <b style="color: #cbd5e1;">${props.length_km} km</b><br/>
                Beklenen Kırılma: <b style="color: #ef4444;">${props.expected_breaks} kırık</b><br/>
                Durum: <b style="color: ${props.color};">${props.operational_status}</b>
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
        if (!e.features || e.features.length === 0) return;
        const props = e.features[0].properties as any;
        const coords = e.lngLat;
        new Popup({ className: 'custom-popup', maxWidth: '300px' })
          .setLngLat(coords)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              <div style="font-size: 11px; font-weight: 800; color: ${props.marker_color}; text-transform: uppercase;">
                ${props.type === 'ACOUSTIC_SIGNAL' ? '🚨 AKUSTİK GEOPHONE SES TESPİTİ' : '🏢 USAR SEKTÖR KOMUTA MERKEZİ'}
              </div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${props.name}</div>
              <div style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                ${
                  props.type === 'ACOUSTIC_SIGNAL'
                    ? `Enkaz Derinliği: <b style="color: #38bdf8;">${props.depth_m}m</b><br/>
                       Sektör: <b style="color: #fff;">${props.sector}</b><br/>
                       Durum: <b style="color: #34d399;">Canlı Sinyal Teyitli</b>`
                    : `Öncelik: <b style="color: ${props.marker_color};">${props.priority}</b><br/>
                       Yıkılan Bina: <b style="color: #f87171;">${props.collapsed_structures}</b><br/>
                       Sağ Kurtarılan: <b style="color: #34d399;">${props.rescued_alive} kişi</b><br/>
                       Sahadaki Vinç: <b style="color: #fbbf24;">${props.cranes} adet</b>`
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
        if (!e.features || e.features.length === 0) return;
        const props = e.features[0].properties as any;
        const coords = e.lngLat;
        new Popup({ className: 'custom-popup', maxWidth: '320px' })
          .setLngLat(coords)
          .setHTML(
            `<div style="font-family: sans-serif; padding: 4px;">
              <div style="font-size: 11px; font-weight: 800; color: ${props.marker_color}; text-transform: uppercase;">
                📶 SHM IOT İVMEÖLÇER İSTASYONU
              </div>
              <div style="font-size: 13px; font-weight: 700; color: #fff; margin: 2px 0 6px 0;">${props.station_id}: ${props.name}</div>
              <div style="font-size: 11px; color: #94a3b8; line-height: 1.5;">
                Tip: <b style="color: #cbd5e1;">${props.structure_type} (${props.floors} Kat)</b><br/>
                Güvenlik Etiketi: <b style="color: ${props.marker_color};">${props.status_tr}</b><br/>
                Frekans Kayması: <b style="color: #fbbf24;">-${props.frequency_drop_pct}%</b> (${props.baseline_frequency_hz}Hz → ${props.current_frequency_hz}Hz)<br/>
                Rijitlik Koruma: <b style="color: #38bdf8;">%${props.stiffness_retention_pct}</b><br/>
                Çatı PFA / Zemin PGA: <b style="color: #fff;">${props.roof_pfa_g}g / ${props.ground_pga_g}g</b><br/>
                Maksimum Öteleme (IDR): <b style="color: ${props.max_idr_pct >= 1.2 ? '#f87171' : '#34d399'};">%${props.max_idr_pct}</b>
              </div>
            </div>`
          )
          .addTo(map);
      });

      // Click on Borehole
      map.on('click', 'boreholes-circle', (e) => {
        if (!e.features || e.features.length === 0) return;
        const props = e.features[0].properties as any;
        const coords = e.lngLat;

        const content = `
          <div class="popup-bld-header">
            <span class="popup-bld-id text-teal-300 font-bold">${props.borehole_id}: ${props.name}</span>
            <span class="hazard-badge status-online">Zemin: ${props.tbdy_site_class}</span>
          </div>
          <div class="popup-row">
            <span>Vs30 Dalgası Hızı:</span>
            <span class="popup-val font-mono text-cyan-400 font-bold">${props.vs30_ms} m/s</span>
          </div>
          <div class="popup-row">
            <span>YASS (Yeraltı Suyu):</span>
            <span class="popup-val font-mono text-teal-300">-${props.groundwater_table_m} m</span>
          </div>
          <div class="popup-row">
            <span>Iwasaki LPI Skoru:</span>
            <span class="popup-val font-mono text-rose-400 font-bold">${props.lpi_score}</span>
          </div>
          <div class="popup-row">
            <span>Sıvılaşma Tehlikesi:</span>
            <span class="popup-val text-xs text-amber-300">${props.lpi_hazard_category}</span>
          </div>
          <button
            onclick="window.openBoreholeById('${props.borehole_id}')"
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
        filter: ['==', '$type', 'LineString'],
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
        filter: ['==', '$type', 'LineString'],
        paint: {
          'line-color': '#34d399',
          'line-width': 4,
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

      // 3D Terrain DEM & Hillshade Source
      try {
        map.addSource('terrain-dem-source', {
          type: 'raster-dem',
          tiles: ['https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png'],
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
          'line-color': '#06b6d4',
          'line-width': 3,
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
          if (currMode === 'distance' || currMode === 'area') {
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
  }, [runScenario]);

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
      description: `Kullanıcı tanımlı senaryo (Derinlik ${params.depthKm}km, Vs30 ${params.vs30}m/s).`,
      dateStr: 'Özel Simülasyon',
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

  const handleCameraPreset = (preset: 'antakya-3d' | 'regional' | 'hospital') => {
    if (!mapRef.current) return;
    if (preset === 'antakya-3d') {
      mapRef.current.flyTo({
        center: [36.16, 36.202],
        zoom: 14.5,
        pitch: 62,
        bearing: -25,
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

  return (
    <div className="app-container">
      {/* 1. Header Bar */}
      <Header
        currentCoordinates={currentCoords}
        isLiveApi={isLiveApi}
        activeScenarioName={activeScenario.name}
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
      />

      {/* 2. Top-Center Live Metrics Panel */}
      <MetricsPanel metrics={metrics} loading={loading} />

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
        />
      </aside>

      {/* 4. Floating Right Panel: Basemap Switcher & Legend & GIS Toolbox */}
      <aside className="gis-floating-right">
        <BasemapSwitcher currentMode={basemapMode} onModeChange={handleBasemapChange} />
        <Legend visibility={layersVisibility} />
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

      {/* 6. Custom Simulation Modal */}
      <CustomSimulationModal
        isOpen={isCustomModalOpen}
        onClose={() => setIsCustomModalOpen(false)}
        onRunSimulation={handleRunCustomSimulation}
      />

      {/* 7. Response Spectrum Modal */}
      <ResponseSpectrumModal
        isOpen={isSpectrumModalOpen}
        onClose={() => setIsSpectrumModalOpen(false)}
        title={spectrumData.title}
        pga={spectrumData.pga}
        highlightPeriod={spectrumData.highlightPeriod}
      />

      {/* 8. Building Dossier Modal (TBDY-2018 Engineering Report) */}
      <BuildingDossierModal
        building={selectedBuilding}
        onClose={() => setSelectedBuilding(null)}
      />

      {/* 9. Municipal & AFAD Executive Disaster Report Modal */}
      {isReportModalOpen && (
        <ExecutiveReportModal
          pgaG={metrics?.maxPga ?? 1.05}
          scenarioName={activeScenario.name}
          onClose={() => setIsReportModalOpen(false)}
        />
      )}

      {/* 10. Building Inventory & Search/Filter Drawer */}
      <BuildingInventoryDrawer
        isOpen={isInventoryDrawerOpen}
        onClose={() => setIsInventoryDrawerOpen(false)}
        buildings={buildingsList}
        onSelectBuilding={handleSelectBuildingFromInventory}
      />

      {/* 11. Topographic & Geotechnical Transect Modal */}
      {isTransectModalOpen && (
        <TransectProfileModal onClose={() => setIsTransectModalOpen(false)} />
      )}

      {/* 12. Geotechnical Borehole Log Modal */}
      <BoreholeModal
        boreholeId={selectedBoreholeId}
        pgaG={metrics?.maxPga ?? 1.05}
        onClose={() => setSelectedBoreholeId(null)}
      />

      {/* 13. 4D Dynamic Seismic Wave Propagation & Seismogram Player */}
      {isWavePlayerOpen && (
        <WavePropagationPlayer
          pgaG={metrics?.maxPga ?? 1.05}
          epicenter={activeScenario.epicenter}
          onWaveStateUpdate={handleWaveStateUpdate}
          onClose={() => setIsWavePlayerOpen(false)}
        />
      )}

      {/* 14. Emergency Evacuation Route Drawer & Debris Clearance Simulator */}
      <EvacuationRouteDrawer
        isOpen={isEvacuationDrawerOpen}
        onClose={() => setIsEvacuationDrawerOpen(false)}
        onApplyRoute={handleApplyEvacuationRoute}
      />

      {/* 15. Real-Time Seismicity & Early Warning Drawer */}
      <LiveSeismicDrawer
        isOpen={isLiveSeismicOpen}
        onClose={() => setIsLiveSeismicOpen(false)}
        onSelectEventForSimulation={handleLiveEventSelect}
      />

      {/* 16. Comprehensive GIS Data Export Hub Modal */}
      <ExportDataModal
        isOpen={isExportModalOpen}
        onClose={() => setIsExportModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 17. Multi-Scenario Benchmark Sensitivity Comparison Modal */}
      <ScenarioCompareModal
        isOpen={isCompareModalOpen}
        onClose={() => setIsCompareModalOpen(false)}
        onSelectScenario={handleSelectScenarioById}
      />

      {/* 18. Debris Removal Logistics & Fleet Dispatch Modal */}
      <DebrisLogisticsModal
        isOpen={isDebrisModalOpen}
        onClose={() => setIsDebrisModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 19. Multi-Hazard Secondary Cascades: Fire & Flood Inundation Modal */}
      <SecondaryHazardsModal
        isOpen={isSecondaryHazardsOpen}
        onClose={() => setIsSecondaryHazardsOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 20. 3D Cinematic Inspection Flight Tour HUD */}
      <CinematicTourWidget
        map={mapRef.current}
        isOpen={isCinematicTourActive}
        onClose={() => setIsCinematicTourActive(false)}
      />

      {/* 21. Structural Retrofit & Urban Mitigation ROI Decision Engine */}
      <RetrofitModal
        isOpen={isRetrofitModalOpen}
        onClose={() => setIsRetrofitModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 22. Geotechnical Ground Improvement & Soil Remediation Simulator */}
      <SoilRemediationModal
        isOpen={isRemediationModalOpen}
        onClose={() => setIsRemediationModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 23. INSARAG / AFAD USAR Incident Commander Board */}
      <UsarCommanderModal
        isOpen={isUsarModalOpen}
        onClose={() => setIsUsarModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 24. Structural Health Monitoring (SHM) & IoT Sensor Telemetry */}
      <ShmSensorsModal
        isOpen={isShmModalOpen}
        onClose={() => setIsShmModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 25. 3D Geotechnical Subsurface Stratigraphy & Bedrock Resonance */}
      <StratigraphyModal
        isOpen={isStratigraphyModalOpen}
        onClose={() => setIsStratigraphyModalOpen(false)}
        currentLat={currentCoords.lat}
        currentLon={currentCoords.lng}
      />

      {/* 26. Emergency Evacuation & Shelter Allocation Operations Research */}
      <ShelterAllocationModal
        isOpen={isShelterModalOpen}
        onClose={() => setIsShelterModalOpen(false)}
        currentPga={metrics?.maxPga ?? 1.05}
      />

      {/* 27. Interactive MapLibre WebGL Viewport */}
      <div ref={mapContainerRef} className="map-viewport" />
    </div>
  );
};

export default App;
