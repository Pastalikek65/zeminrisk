import { escapeHtml } from './structural';

export type DataOriginKind = 'measured' | 'model' | 'synthetic';

export interface ProvenanceBadgeMeta {
  kind: DataOriginKind;
  label: string;
  shortLabel: string;
  color: string;
  bg: string;
  border: string;
  description: string;
}

export const PROVENANCE_META: Record<DataOriginKind, ProvenanceBadgeMeta> = {
  measured: {
    kind: 'measured',
    label: 'Ölçüm',
    shortLabel: 'ÖLÇÜM',
    color: '#34d399',
    bg: 'rgba(16, 185, 129, 0.16)',
    border: 'rgba(16, 185, 129, 0.45)',
    description: 'Gerçek saha, sismometre istasyonu, aktif fay kataloğu veya Sentinel-1A uydu kaydı',
  },
  model: {
    kind: 'model',
    label: 'Model Tahmini',
    shortLabel: 'MODEL TAHMİNİ',
    color: '#38bdf8',
    bg: 'rgba(56, 189, 248, 0.16)',
    border: 'rgba(56, 189, 248, 0.45)',
    description: 'ASB14/GMPE, Eurocode-8/ESRM20 kırılganlık, Youd/Iwasaki LPI veya yol ağı simülasyonu',
  },
  synthetic: {
    kind: 'synthetic',
    label: 'Sentetik Veri',
    shortLabel: 'SENTETİK',
    color: '#fbbf24',
    bg: 'rgba(245, 158, 11, 0.16)',
    border: 'rgba(245, 158, 11, 0.45)',
    description: 'Parametrik/simüle edilmiş tatbikat katmanı veya API bağlantısız çevrimdışı yedek veri',
  },
};

export interface LayerOriginInfo {
  kind: DataOriginKind;
  sourceNote: string;
}

export function getLayerOrigin(
  layerKey: string,
  isLiveApi: boolean,
  activeRegion: 'antakya' | 'istanbul' = 'antakya'
): LayerOriginInfo {
  if (layerKey === 'stations') {
    return isLiveApi
      ? { kind: 'measured', sourceNote: 'AFAD (TK) & KOERI (KO) USGS ShakeMap us6000jllz kayıtları' }
      : { kind: 'synthetic', sourceNote: 'Çevrimdışı örnek istasyon verisi (Canlı API kapalı)' };
  }
  if (layerKey === 'faults') {
    return isLiveApi
      ? { kind: 'measured', sourceNote: 'GEM Harmonized / MTA Türkiye Diri Fay Kataloğu' }
      : { kind: 'synthetic', sourceNote: 'Çevrimdışı sadeleştirilmiş fay izleri (Canlı API kapalı)' };
  }
  if (layerKey === 'insar') {
    return isLiveApi && activeRegion === 'antakya'
      ? { kind: 'measured', sourceNote: 'ESA Sentinel-1A IW GRD Antakya Hasar Vekili (DPM)' }
      : { kind: 'synthetic', sourceNote: 'Parametrik InSAR koherans kaybı önizlemesi' };
  }
  if (
    layerKey === 'boreholes' ||
    layerKey === 'utilities' ||
    layerKey === 'usarOperations' ||
    layerKey === 'shmSensors'
  ) {
    return {
      kind: 'synthetic',
      sourceNote: 'Parametrik/sentetik geoteknik, altyapı veya tatbikat sensör katmanı',
    };
  }
  if (!isLiveApi) {
    return {
      kind: 'synthetic',
      sourceNote: 'Çevrimdışı tarayıcı yedek modellemesi (Canlı API kapalı)',
    };
  }
  if (layerKey === 'buildings3d') {
    return {
      kind: 'model',
      sourceNote: 'Overture/OSM bina geometrileri + Rust ESRM20 kırılganlık tahmini',
    };
  }
  if (layerKey === 'criticalInfrastructure') {
    return {
      kind: 'model',
      sourceNote: 'Bilinen tesis konumları + ASB14 PGA bazlı kesinti olasılığı modeli',
    };
  }
  return {
    kind: 'model',
    sourceNote: 'Rust/Python fiziksel sismik tehlike ve lojistik model tahmini',
  };
}

export function renderOriginBadgeHtml(kind: DataOriginKind, sourceDetail?: string): string {
  const meta = PROVENANCE_META[kind];
  const detail = sourceDetail
    ? `<span style="color:#94a3b8;font-size:10px;margin-left:6px;">${escapeHtml(sourceDetail)}</span>`
    : '';
  return `<div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;margin-bottom:6px;padding-bottom:5px;border-bottom:1px solid rgba(148,163,184,0.2);">
    <span style="display:inline-flex;align-items:center;gap:4px;padding:1px 6px;border-radius:4px;font-size:9px;font-weight:800;letter-spacing:0.04em;color:${meta.color};background:${meta.bg};border:1px solid ${meta.border};">${meta.shortLabel}</span>${detail}
  </div>`;
}
