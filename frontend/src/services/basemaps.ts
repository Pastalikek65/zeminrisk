import type { StyleSpecification } from 'maplibre-gl';

export type BasemapMode = 'satellite' | 'hybrid' | 'topo' | 'dark';

export const COMPREHENSIVE_BASEMAP_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    'esri-satellite': {
      type: 'raster',
      tiles: [
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      ],
      tileSize: 256,
      attribution:
        '&copy; <a href="https://www.esri.com/">Esri</a>, Maxar, Earthstar Geographics, CNES/Airbus DS, USDA, USGS',
      maxzoom: 19,
    },
    'esri-roads': {
      type: 'raster',
      tiles: [
        'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}',
      ],
      tileSize: 256,
      maxzoom: 19,
    },
    'esri-labels': {
      type: 'raster',
      tiles: [
        'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}',
      ],
      tileSize: 256,
      maxzoom: 19,
    },
    'opentopo': {
      type: 'raster',
      tiles: [
        'https://tile.opentopomap.org/{z}/{x}/{y}.png',
      ],
      tileSize: 256,
      attribution:
        'Map data: &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, SRTM | Map style: &copy; <a href="https://opentopomap.org">OpenTopoMap</a>',
      maxzoom: 17,
    },
    'carto-dark': {
      type: 'raster',
      tiles: [
        'https://a.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png',
        'https://b.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png',
        'https://c.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png',
        'https://d.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}@2x.png',
      ],
      tileSize: 256,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
      maxzoom: 20,
    },
    'terrain-dem': {
      type: 'raster-dem',
      tiles: [
        'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png',
      ],
      encoding: 'terrarium',
      tileSize: 256,
      maxzoom: 15,
    },
  },
  layers: [
    // 1. Dark Basemap (Hidden by default)
    {
      id: 'layer-base-dark',
      type: 'raster',
      source: 'carto-dark',
      layout: { visibility: 'none' },
      minzoom: 0,
      maxzoom: 20,
    },
    // 2. Topographic Basemap (Hidden by default)
    {
      id: 'layer-base-topo',
      type: 'raster',
      source: 'opentopo',
      layout: { visibility: 'none' },
      minzoom: 0,
      maxzoom: 17,
    },
    // 3. High-Resolution True Satellite Imagery (Visible by default!)
    {
      id: 'layer-base-satellite',
      type: 'raster',
      source: 'esri-satellite',
      layout: { visibility: 'visible' },
      minzoom: 0,
      maxzoom: 19,
    },
    // 4. Satellite Transportation / Road Overlay (Visible by default in hybrid)
    {
      id: 'layer-base-roads',
      type: 'raster',
      source: 'esri-roads',
      layout: { visibility: 'visible' },
      paint: {
        'raster-opacity': 0.85,
      },
      minzoom: 6,
      maxzoom: 19,
    },
    // 5. Satellite Boundaries, City and Street Labels Overlay (Visible by default)
    {
      id: 'layer-base-labels',
      type: 'raster',
      source: 'esri-labels',
      layout: { visibility: 'visible' },
      paint: {
        'raster-opacity': 0.95,
      },
      minzoom: 4,
      maxzoom: 19,
    },
  ],
  terrain: {
    source: 'terrain-dem',
    exaggeration: 1.35,
  },
};

