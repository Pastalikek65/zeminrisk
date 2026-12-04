import React from 'react';
import { LayerVisibility } from '../types';
import {
  Layers,
  Eye,
  EyeOff,
  Boxes,
  Activity,
  Satellite,
  Route,
  Zap,
  Radio,
  Droplets,
  HeartPulse,
  Disc,
  Network,
  Cpu,
} from 'lucide-react';
import { getLayerOrigin, PROVENANCE_META } from '../utils/provenance';

interface LayerControlsProps {
  visibility: LayerVisibility;
  onToggle: (layerKey: keyof LayerVisibility) => void;
  onToggleAll: (enable: boolean) => void;
  isLiveApi?: boolean;
  activeRegion?: 'antakya' | 'istanbul';
}

interface LayerDef {
  key: keyof LayerVisibility;
  name: string;
  desc: string;
  badgeClass: string;
  icon: React.ReactNode;
}

const LAYER_DEFS: LayerDef[] = [
  {
    key: 'shakemap',
    name: 'ShakeMap Ground Motion',
    desc: 'PGA & MMI Seismic Intensity Points',
    badgeClass: 'bg-amber-500/10 text-amber-400',
    icon: <Activity size={15} />,
  },
  {
    key: 'insar',
    name: 'InSAR Coherence Loss',
    desc: 'Damage Proxy Map (DPM 0.0 - 1.0)',
    badgeClass: 'bg-purple-500/10 text-purple-400',
    icon: <Satellite size={15} />,
  },
  {
    key: 'buildings3d',
    name: '3D Building Footprints',
    desc: 'Extruded & Classified (EMS-98 D1-D4)',
    badgeClass: 'bg-rose-500/10 text-rose-400',
    icon: <Boxes size={15} />,
  },
  {
    key: 'isochrones',
    name: 'Emergency Reachability',
    desc: '5m, 10m, 15m Post-Debris Isochrones',
    badgeClass: 'bg-emerald-500/10 text-emerald-400',
    icon: <Route size={15} />,
  },
  {
    key: 'faults',
    name: 'Active Fault Traces',
    desc: 'GEM / MTA Tectonic Rupture Lines',
    badgeClass: 'bg-red-500/10 text-red-400',
    icon: <Zap size={15} />,
  },
  {
    key: 'stations',
    name: 'Strong-Motion Stations',
    desc: 'AFAD / KOERI Recorded PGA/PGV Seismometers',
    badgeClass: 'bg-cyan-500/10 text-cyan-400',
    icon: <Radio size={15} />,
  },
  {
    key: 'liquefaction',
    name: 'Soil Liquefaction (LPI)',
    desc: 'Asi River Alluvial Floodplain & Lateral Spread',
    badgeClass: 'bg-teal-500/10 text-teal-400',
    icon: <Droplets size={15} />,
  },
  {
    key: 'criticalInfrastructure',
    name: 'Kritik Tesisler & Köprüler',
    desc: 'Hastaneler, İtfaiye, Asi Köprüleri & Toplanma',
    badgeClass: 'bg-rose-500/10 text-rose-400',
    icon: <HeartPulse size={15} />,
  },
  {
    key: 'boreholes',
    name: 'Zemin Sondajları (SK-01..06)',
    desc: 'SPT-N, Stratigrafi & FS_liq Profilleri',
    badgeClass: 'bg-teal-500/10 text-teal-400',
    icon: <Disc size={15} />,
  },
  {
    key: 'utilities',
    name: 'Yeraltı Şebekesi (Su/Gaz)',
    desc: 'ALA-2001 Boru Kırılma & Basınç Kaybı',
    badgeClass: 'bg-orange-500/10 text-orange-400',
    icon: <Network size={15} />,
  },
  {
    key: 'usarOperations',
    name: 'Arama Kurtarma (USAR & Akustik)',
    desc: 'Canlı Dinleme & Sektör Komuta Noktaları',
    badgeClass: 'bg-red-500/10 text-red-400',
    icon: <HeartPulse size={15} />,
  },
  {
    key: 'shmSensors',
    name: 'Yapı Sağlığı (SHM Sensörleri)',
    desc: 'Kritik Binalarda İvme & Hasar Etiketleri',
    badgeClass: 'bg-cyan-500/10 text-cyan-400',
    icon: <Cpu size={15} />,
  },
  {
    key: 'opsRoadBlockage',
    name: 'Yol Tıkanıklığı (Modül B)',
    desc: 'Enkaz & Köprü Hasarı Nedeniyle Kapalı Arterler',
    badgeClass: 'bg-rose-500/10 text-rose-400',
    icon: <Route size={15} />,
  },
  {
    key: 'opsIsolatedZones',
    name: 'İzole Mahalleler (Modül B)',
    desc: 'Ambulans & Müdahale Erişimi Kesilen H3 Hücreleri',
    badgeClass: 'bg-purple-500/10 text-purple-400',
    icon: <Boxes size={15} />,
  },
  {
    key: 'opsSarSectors',
    name: 'SAR Altın Saat Sektörleri (Modül D)',
    desc: 'Aciliyet Sıralı Arama-Kurtarma H3 Öncelik Alanları',
    badgeClass: 'bg-amber-500/10 text-amber-400',
    icon: <Activity size={15} />,
  },
  {
    key: 'opsShelters',
    name: 'Barınma & Doluluk (Modül C)',
    desc: 'Kapasite Kısıtlı Çadır/Konteyner Sahaları',
    badgeClass: 'bg-emerald-500/10 text-emerald-400',
    icon: <HeartPulse size={15} />,
  },
];

export const LayerControls: React.FC<LayerControlsProps> = ({
  visibility,
  onToggle,
  onToggleAll,
  isLiveApi = false,
  activeRegion = 'antakya',
}) => {
  const allEnabled = Object.values(visibility).every(Boolean);

  return (
    <div className="layer-controls-panel">
      <div className="layer-controls-header">
        <div className="flex items-center gap-2">
          <Layers className="text-cyan-400" size={17} />
          <span className="font-semibold text-sm tracking-wide text-gray-200">GIS Layers</span>
        </div>
        <button
          className="toggle-all-btn"
          onClick={() => onToggleAll(!allEnabled)}
          title={allEnabled ? 'Hide all layers' : 'Show all layers'}
        >
          {allEnabled ? 'Mute All' : 'Show All'}
        </button>
      </div>

      {/* Data-origin taxonomy summary strip */}
      <div className="flex flex-wrap items-center gap-1.5 px-3 py-1.5 border-b border-slate-800/80 text-[10px]">
        {(['measured', 'model', 'synthetic'] as const).map((kind) => {
          const meta = PROVENANCE_META[kind];
          return (
            <span
              key={kind}
              title={meta.description}
              style={{
                color: meta.color,
                backgroundColor: meta.bg,
                border: `1px solid ${meta.border}`,
              }}
              className="px-1.5 py-0.5 rounded font-bold tracking-wide"
            >
              {meta.shortLabel}
            </span>
          );
        })}
      </div>

      <div className="layers-list">
        {LAYER_DEFS.map((item) => {
          const origin = getLayerOrigin(item.key, isLiveApi, activeRegion);
          const meta = PROVENANCE_META[origin.kind];
          const isVisible = visibility[item.key];
          return (
            <div
              key={item.key}
              className={`layer-item ${isVisible ? 'layer-active' : 'layer-inactive'}`}
              onClick={() => onToggle(item.key)}
              title={origin.sourceNote}
            >
              <div className="layer-left">
                <div className={`layer-icon-badge ${item.badgeClass}`}>{item.icon}</div>
                <div className="layer-info">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="layer-name">{item.name}</span>
                    <span
                      style={{
                        color: meta.color,
                        backgroundColor: meta.bg,
                        border: `1px solid ${meta.border}`,
                      }}
                      className="text-[9px] leading-tight font-extrabold px-1.5 py-0.5 rounded tracking-wide"
                    >
                      {meta.shortLabel}
                    </span>
                  </div>
                  <div className="layer-meta-desc">{item.desc}</div>
                </div>
              </div>
              <button className="layer-visibility-toggle" aria-label={`Toggle ${item.name}`}>
                {isVisible ? (
                  <Eye size={16} className="text-cyan-400" />
                ) : (
                  <EyeOff size={16} className="text-gray-500" />
                )}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
