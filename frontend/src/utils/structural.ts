import type { BuildingInventoryItem } from '../types';

export interface StructuralParams {
  rFactor: number;
  structuralSystem: 'rc_frame' | 'steel_frame' | 'masonry';
}

export function resolveStructuralParams(
  typology: string,
  opts?: { hasSoftStory?: boolean; yearBuilt?: number }
): StructuralParams {
  const t = (typology || '').toUpperCase();
  let rFactor = 5.0;
  let structuralSystem: 'rc_frame' | 'steel_frame' | 'masonry' = 'rc_frame';

  if (t.startsWith('MUR_') || t === 'URM') {
    rFactor = 2.5;
    structuralSystem = 'masonry';
  } else if (t.startsWith('W_')) {
    rFactor = 4.0;
    structuralSystem = 'masonry';
  } else if (t.startsWith('S_') || t === 'STEEL') {
    rFactor = 8.0;
    structuralSystem = 'steel_frame';
  } else if (t.startsWith('CR_LDUAL_CDH') || t === 'RC_POST_2000') {
    rFactor = 7.0;
    structuralSystem = 'rc_frame';
  } else if (t.startsWith('CR_LFINF_CDM') || t.startsWith('CR_LDUAL_CDM')) {
    rFactor = 5.5;
    structuralSystem = 'rc_frame';
  } else if (t.startsWith('CR_LFINF_CDL') || t === 'RC_PRE_2000') {
    rFactor = 4.0;
    structuralSystem = 'rc_frame';
  }

  if (opts?.hasSoftStory) {
    rFactor *= 0.75;
  }
  if (opts?.yearBuilt !== undefined && opts.yearBuilt > 0 && opts.yearBuilt < 1999) {
    rFactor *= 0.85;
  }

  return {
    rFactor: Number(Math.max(2.0, rFactor).toFixed(2)),
    structuralSystem,
  };
}

export function resolveTbdyHazard(building: BuildingInventoryItem): { ss: number; s1: number } {
  if (building.tbdy_ss && building.tbdy_s1) {
    return { ss: building.tbdy_ss, s1: building.tbdy_s1 };
  }
  const [lon, lat] = building.coordinates || [36.16, 36.2];
  if (lon >= 27.5 && lon <= 30.2 && lat >= 40.5 && lat <= 41.7) {
    const ss = Math.max(0.65, Math.min(1.55, 1.38 - (lat - 40.95) * 1.35));
    return { ss: Number(ss.toFixed(2)), s1: Number((ss * 0.3).toFixed(2)) };
  }
  return { ss: 1.48, s1: 0.44 };
}

export interface VirtualWindow {
  startIndex: number;
  endIndex: number;
  topSpacerPx: number;
  bottomSpacerPx: number;
  totalHeightPx: number;
}

export function computeVirtualWindow(params: {
  totalItems: number;
  scrollTop: number;
  viewportHeight: number;
  itemHeight: number;
  overscan?: number;
}): VirtualWindow {
  const { totalItems, scrollTop, viewportHeight, itemHeight, overscan = 6 } = params;
  const safeTotal = Math.max(0, totalItems);
  const safeHeight = Math.max(1, itemHeight);
  const visibleCount = Math.ceil(Math.max(0, viewportHeight) / safeHeight);
  const startIndex = Math.max(0, Math.floor(Math.max(0, scrollTop) / safeHeight) - overscan);
  const endIndex = Math.min(safeTotal, startIndex + visibleCount + overscan * 2);
  const topSpacerPx = startIndex * safeHeight;
  const bottomSpacerPx = Math.max(0, (safeTotal - endIndex) * safeHeight);
  return {
    startIndex,
    endIndex,
    topSpacerPx,
    bottomSpacerPx,
    totalHeightPx: safeTotal * safeHeight,
  };
}

export function computeTraceLengthKm(points: Array<[number, number]>): number {
  if (points.length < 2) return 0;
  let totalKm = 0;
  for (let i = 0; i < points.length - 1; i++) {
    const [lon1, lat1] = points[i];
    const [lon2, lat2] = points[i + 1];
    const rKm = 6371.0;
    const dLat = ((lat2 - lat1) * Math.PI) / 180;
    const dLon = ((lon2 - lon1) * Math.PI) / 180;
    const a =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos((lat1 * Math.PI) / 180) *
        Math.cos((lat2 * Math.PI) / 180) *
        Math.sin(dLon / 2) *
        Math.sin(dLon / 2);
    totalKm += rKm * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }
  return Number(totalKm.toFixed(2));
}

export function computeScenarioDelta(
  current: { collapsed: number; fatalities: number; maxPga: number },
  baseline: { collapsed: number; fatalities: number; maxPga: number }
): { deltaCollapsed: number; deltaFatalities: number; deltaPga: number } {
  return {
    deltaCollapsed: Math.round(current.collapsed - baseline.collapsed),
    deltaFatalities: Math.round(current.fatalities - baseline.fatalities),
    deltaPga: Number((current.maxPga - baseline.maxPga).toFixed(3)),
  };
}

const HTML_ESCAPE_MAP: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

export function escapeHtml(raw: unknown): string {
  if (raw === null || raw === undefined) return '';
  return String(raw).replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch] ?? ch);
}
