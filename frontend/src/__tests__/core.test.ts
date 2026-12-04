import { describe, it, expect, afterEach } from 'vitest';
import {
  computeScenarioDelta,
  computeTraceLengthKm,
  computeVirtualWindow,
  escapeHtml,
  resolveStructuralParams,
} from '../utils/structural';
import {
  buildApiHeaders,
  computePGA,
  getExportDownloadUrl,
  getFaultDistanceKm,
  resolveLocalDemTileUrl,
  resolveTileUrlTemplate,
  setApiKey,
} from '../services/api';
import { getLayerOrigin } from '../utils/provenance';

describe('resolveStructuralParams (14 ESRM20 + penalties)', () => {
  it('resolves steel, masonry, and ductile RC frames accurately', () => {
    expect(resolveStructuralParams('S_LFM_CDM_H1-3')).toEqual({
      rFactor: 8.0,
      structuralSystem: 'steel_frame',
    });
    expect(resolveStructuralParams('MUR_LWAL_CDN_H1-2')).toEqual({
      rFactor: 2.5,
      structuralSystem: 'masonry',
    });
    expect(resolveStructuralParams('CR_LDUAL_CDH_H8+')).toEqual({
      rFactor: 7.0,
      structuralSystem: 'rc_frame',
    });
    expect(resolveStructuralParams('CR_LFINF_CDL_H4-7')).toEqual({
      rFactor: 4.0,
      structuralSystem: 'rc_frame',
    });
  });

  it('applies soft-story and pre-1999 seismic code penalties with >=2.0 floor', () => {
    const softPenalty = resolveStructuralParams('CR_LDUAL_CDH_H4-7', {
      hasSoftStory: true,
    });
    expect(softPenalty.rFactor).toBe(5.25);

    const legacyAndSoft = resolveStructuralParams('CR_LFINF_CDL_H4-7', {
      hasSoftStory: true,
      yearBuilt: 1994,
    });
    expect(legacyAndSoft.rFactor).toBe(2.55);

    const floorClamped = resolveStructuralParams('MUR_LWAL_CDN_H1-2', {
      hasSoftStory: true,
      yearBuilt: 1980,
    });
    expect(floorClamped.rFactor).toBe(2.0);
  });
});

describe('resolveTileUrlTemplate & resolveLocalDemTileUrl', () => {
  afterEach(() => {
    delete (globalThis as { window?: unknown }).window;
    delete (globalThis as { navigator?: unknown }).navigator;
  });

  it('resolves relative and absolute HTTP tile templates in browser mode', () => {
    expect(
      resolveTileUrlTemplate('istanbul', 'sc_m75', '/api/v1/tiles/istanbul/sc_m75/{z}/{x}/{y}.mvt')
    ).toBe('http://localhost:8001/api/v1/tiles/istanbul/sc_m75/{z}/{x}/{y}.mvt');

    expect(
      resolveTileUrlTemplate('antakya', 'sc_m78', 'https://tiles.example.org/{z}/{x}/{y}.mvt')
    ).toBe('https://tiles.example.org/{z}/{x}/{y}.mvt');
  });

  it('switches to http://zemin-tile.localhost in Windows Tauri desktop shell', () => {
    (globalThis as { window?: unknown }).window = { __TAURI_INTERNALS__: { invoke: async () => null } };
    Object.defineProperty(globalThis, 'navigator', {
      configurable: true,
      value: { userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)' },
    });

    expect(resolveTileUrlTemplate('istanbul', 'desktop_m75')).toBe(
      'http://zemin-tile.localhost/istanbul/desktop_m75/{z}/{x}/{y}.mvt'
    );
  });

  it('builds local offline 30m DEM Terrarium URLs per city region', () => {
    expect(resolveLocalDemTileUrl('antakya')).toBe(
      'http://localhost:8001/api/v1/tiles/dem/antakya/{z}/{x}/{y}.png'
    );
    expect(resolveLocalDemTileUrl('istanbul')).toBe(
      'http://localhost:8001/api/v1/tiles/dem/istanbul/{z}/{x}/{y}.png'
    );
  });
});

describe('computeVirtualWindow across 1,336,590 Istanbul inventory rows', () => {
  it('computes bounded visible slice and spacers cleanly at scale', () => {
    const win = computeVirtualWindow({
      totalItems: 1_336_590,
      scrollTop: 530_000,
      viewportHeight: 530,
      itemHeight: 106,
      overscan: 6,
    });
    expect(win.startIndex).toBe(4994);
    expect(win.endIndex).toBe(5011);
    expect(win.topSpacerPx).toBe(4994 * 106);
    expect(win.bottomSpacerPx).toBe((1_336_590 - 5011) * 106);
    expect(win.totalHeightPx).toBe(1_336_590 * 106);
  });
});

describe('Wave 3 fault geometry and scenario delta helpers', () => {
  it('computes Haversine trace length across custom fault vertices', () => {
    expect(computeTraceLengthKm([[36.15, 36.2]])).toBe(0);
    const lenKm = computeTraceLengthKm([
      [36.05, 36.05],
      [36.16, 36.2],
    ]);
    expect(lenKm).toBeGreaterThan(18);
    expect(lenKm).toBeLessThan(22);
  });

  it('computes deterministic scenario delta comparison metrics', () => {
    expect(
      computeScenarioDelta(
        { collapsed: 14820, fatalities: 2410, maxPga: 1.12 },
        { collapsed: 12100, fatalities: 1900, maxPga: 0.98 }
      )
    ).toEqual({
      deltaCollapsed: 2720,
      deltaFatalities: 510,
      deltaPga: 0.14,
    });
  });

  it('escapes untrusted HTML/XSS payloads safely for MapLibre popups', () => {
    expect(escapeHtml(null)).toBe('');
    expect(escapeHtml(undefined)).toBe('');
    expect(escapeHtml('<script>alert("xss")</script>')).toBe(
      '&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;'
    );
    expect(escapeHtml("O'Reilly & Co.")).toBe('O&#39;Reilly &amp; Co.');
  });

  it('builds and updates X-API-Key header from storage and forwards region & scenario_id to export URLs', () => {
    const store: Record<string, string> = {};
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: {
        getItem: (k: string) => store[k] ?? null,
        setItem: (k: string, v: string) => {
          store[k] = v;
        },
        removeItem: (k: string) => {
          delete store[k];
        },
      },
    });
    setApiKey('demo-key-123');
    expect(buildApiHeaders(true)).toEqual({
      'Content-Type': 'application/json',
      'X-API-Key': 'demo-key-123',
    });
    setApiKey(null);
    expect(buildApiHeaders(false)).toEqual({});
    delete (globalThis as { localStorage?: unknown }).localStorage;

    expect(getExportDownloadUrl('boreholes', 0.9, 'istanbul')).toBe(
      'http://localhost:8001/api/v1/export/boreholes.geojson?region=istanbul'
    );
    expect(getExportDownloadUrl('zip', 0.9, 'istanbul')).toBe(
      'http://localhost:8001/api/v1/export/scenario-pack.zip?pga_g=0.9&region=istanbul'
    );
    expect(getExportDownloadUrl('zip', 0.9, 'antakya', 'antakya_123456')).toBe(
      'http://localhost:8001/api/v1/export/scenario-pack.zip?pga_g=0.9&region=antakya&scenario_id=antakya_123456'
    );
    expect(getExportDownloadUrl('damage', 0.9, 'antakya', 'antakya_123456')).toBe(
      'http://localhost:8001/api/v1/export/damage.geojson?pga_g=0.9&region=antakya&scenario_id=antakya_123456'
    );
    expect(getExportDownloadUrl('csv', 0.9, 'antakya', 'antakya_123456')).toBe(
      'http://localhost:8001/api/v1/export/disaster-summary.csv?pga_g=0.9&region=antakya&scenario_id=antakya_123456'
    );
  });
});

describe('OpenQuake ASB14 parity, custom fault distance & map provenance labels', () => {
  it('matches OpenQuake AkkarEtAlRjb2014 PGA reference within < 1e-3', () => {
    // OpenQuake oq_gmpe_golden.json point 0: Mw=6.177, Rjb=1.478, Vs30=252.6, normal -> 0.306817 g
    const pga = computePGA(6.177, 10.0, 1.478, 252.6, 'normal');
    expect(Math.abs(pga - 0.306817) / 0.306817).toBeLessThan(1e-3);
  });

  it('uses explicit custom faultTrace when computing R_jb fault distance', () => {
    const dist = getFaultDistanceKm(29.0, 41.0, {
      id: 'custom',
      name: 'Özel Senaryo',
      shortName: 'Özel',
      magnitude: 7.0,
      depthKm: 10.0,
      epicenter: [28.0, 40.5],
      faultMechanism: 'strike-slip',
      description: 'Test custom fault trace',
      faultTrace: [
        [28.95, 41.0],
        [29.05, 41.0],
      ],
    });
    expect(dist).toBeLessThan(0.5);
  });

  it('classifies map layers accurately into measured, model, and synthetic', () => {
    expect(getLayerOrigin('stations', true, 'antakya').kind).toBe('measured');
    expect(getLayerOrigin('faults', true, 'istanbul').kind).toBe('measured');
    expect(getLayerOrigin('insar', true, 'antakya').kind).toBe('measured');
    expect(getLayerOrigin('insar', true, 'istanbul').kind).toBe('synthetic');
    expect(getLayerOrigin('shakemap', true, 'antakya').kind).toBe('model');
    expect(getLayerOrigin('buildings3d', true, 'istanbul').kind).toBe('model');
    expect(getLayerOrigin('boreholes', true, 'antakya').kind).toBe('synthetic');
    expect(getLayerOrigin('stations', false, 'antakya').kind).toBe('synthetic');
  });
});
