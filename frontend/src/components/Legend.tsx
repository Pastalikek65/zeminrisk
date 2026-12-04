import React, { useState } from 'react';
import { Info, ChevronDown, ChevronUp } from 'lucide-react';
import { LayerVisibility } from '../types';
import { DataOriginKind, getLayerOrigin, PROVENANCE_META } from '../utils/provenance';

interface LegendProps {
  visibility: LayerVisibility;
  isLiveApi?: boolean;
  activeRegion?: 'antakya' | 'istanbul';
}

const OriginTag: React.FC<{ kind: DataOriginKind; title?: string }> = ({ kind, title }) => {
  const meta = PROVENANCE_META[kind];
  return (
    <span
      title={title ?? meta.description}
      style={{
        color: meta.color,
        backgroundColor: meta.bg,
        border: `1px solid ${meta.border}`,
      }}
      className="ml-1.5 px-1.5 py-0.5 rounded text-[9px] font-extrabold tracking-wide inline-block"
    >
      {meta.shortLabel}
    </span>
  );
};

export const Legend: React.FC<LegendProps> = ({
  visibility,
  isLiveApi = false,
  activeRegion = 'antakya',
}) => {
  const [collapsed, setCollapsed] = useState(false);

  const originFor = (key: keyof LayerVisibility) => getLayerOrigin(key, isLiveApi, activeRegion);

  return (
    <div className={`gis-legend-card ${collapsed ? 'legend-collapsed' : ''}`}>
      <div className="legend-header" onClick={() => setCollapsed(!collapsed)}>
        <div className="flex items-center gap-1.5">
          <Info size={14} className="text-cyan-400" />
          <span className="text-xs font-semibold uppercase tracking-wider text-gray-300">
            Map Legend
          </span>
        </div>
        <button className="legend-toggle-btn">
          {collapsed ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>
      </div>

      {!collapsed && (
        <div className="legend-body">
          {/* Data-origin key */}
          <div className="legend-section">
            <div className="legend-section-title">Veri Kaynağı Sınıflandırması</div>
            <div className="legend-items">
              {(['measured', 'model', 'synthetic'] as const).map((kind) => {
                const meta = PROVENANCE_META[kind];
                return (
                  <div key={kind} className="legend-item">
                    <span
                      className="legend-swatch"
                      style={{ background: meta.color, borderRadius: '50%' }}
                    ></span>
                    <span className="legend-text">
                      <b style={{ color: meta.color }}>{meta.label}:</b>{' '}
                      {kind === 'measured'
                        ? 'İstasyon / Fay / Uydu'
                        : kind === 'model'
                          ? 'GMPE / Kırılganlık / Ağ'
                          : 'Tatbikat / Çevrimdışı'}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Building Damage Grade Legend */}
          {visibility.buildings3d && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>3D Building Damage (EMS-98)</span>
                <OriginTag kind={originFor('buildings3d').kind} title={originFor('buildings3d').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#10b981' }}></span>
                  <span className="legend-text">D1: Slight Damage</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#eab308' }}></span>
                  <span className="legend-text">D2: Moderate Damage</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#f97316' }}></span>
                  <span className="legend-text">D3: Heavy / Extensive</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#ef4444' }}></span>
                  <span className="legend-text">D4: Collapse / Destruction</span>
                </div>
              </div>
            </div>
          )}

          {/* ShakeMap Legend */}
          {visibility.shakemap && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Ground Shaking (PGA / MMI)</span>
                <OriginTag kind={originFor('shakemap').kind} title={originFor('shakemap').sourceNote} />
              </div>
              <div className="shakemap-ramp-bar">
                <div className="ramp-gradient"></div>
              </div>
              <div className="ramp-labels text-xs font-mono">
                <span>0.1g (V)</span>
                <span>0.3g (VII)</span>
                <span>0.6g+ (IX+)</span>
              </div>
            </div>
          )}

          {/* InSAR DPM Legend */}
          {visibility.insar && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>InSAR Coherence Loss (DPM)</span>
                <OriginTag kind={originFor('insar').kind} title={originFor('insar').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#a855f7', opacity: 0.6 }}></span>
                  <span className="legend-text">High Coherence Loss (&gt; 0.65)</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#6366f1', opacity: 0.4 }}></span>
                  <span className="legend-text">Moderate Loss (0.35 - 0.65)</span>
                </div>
              </div>
            </div>
          )}

          {/* Isochrone Legend */}
          {visibility.isochrones && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Emergency Reachability</span>
                <OriginTag kind={originFor('isochrones').kind} title={originFor('isochrones').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-line" style={{ borderColor: '#06b6d4' }}></span>
                  <span className="legend-text">&le; 5 min response</span>
                </div>
                <div className="legend-item">
                  <span className="legend-line" style={{ borderColor: '#f59e0b' }}></span>
                  <span className="legend-text">5 - 10 min response</span>
                </div>
                <div className="legend-item">
                  <span className="legend-line" style={{ borderColor: '#8b5cf6' }}></span>
                  <span className="legend-text">10 - 15 min response</span>
                </div>
              </div>
            </div>
          )}

          {/* Fault Line Legend */}
          {visibility.faults && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Active Fault Traces</span>
                <OriginTag kind={originFor('faults').kind} title={originFor('faults').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-line" style={{ borderColor: '#ff2d55', borderWidth: '3px' }}></span>
                  <span className="legend-text">GEM / MTA Active Rupture Segment</span>
                </div>
              </div>
            </div>
          )}

          {/* Stations Legend */}
          {visibility.stations && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Strong-Motion Network</span>
                <OriginTag kind={originFor('stations').kind} title={originFor('stations').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span
                    className="legend-swatch"
                    style={{ background: '#0891b2', borderRadius: '50%', border: '1.5px solid #fff' }}
                  ></span>
                  <span className="legend-text">AFAD / KOERI Seismometer Station</span>
                </div>
              </div>
            </div>
          )}

          {/* Liquefaction Legend */}
          {visibility.liquefaction && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Soil Liquefaction (LPI)</span>
                <OriginTag kind={originFor('liquefaction').kind} title={originFor('liquefaction').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#ef4444', opacity: 0.65 }}></span>
                  <span className="legend-text">Very High (LPI &gt; 15, Spread &gt; 1m)</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#f59e0b', opacity: 0.5 }}></span>
                  <span className="legend-text">High Susceptibility (5 &lt; LPI &le; 15)</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#14b8a6', opacity: 0.35 }}></span>
                  <span className="legend-text">Low / Non-Liquefiable (LPI &le; 5)</span>
                </div>
              </div>
            </div>
          )}

          {/* Critical Facilities Legend */}
          {visibility.criticalInfrastructure && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Kritik Tesisler & Köprüler</span>
                <OriginTag kind={originFor('criticalInfrastructure').kind} title={originFor('criticalInfrastructure').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#10b981', borderRadius: '50%' }}></span>
                  <span className="legend-text">Operasyonel Tesis</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#f59e0b', borderRadius: '50%' }}></span>
                  <span className="legend-text">Kısmi Hasarlı / Kesintili</span>
                </div>
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#ef4444', borderRadius: '50%' }}></span>
                  <span className="legend-text">Kritik Hasar / Devre Dışı</span>
                </div>
              </div>
            </div>
          )}

          {/* Boreholes Legend */}
          {visibility.boreholes && (
            <div className="legend-section">
              <div className="legend-section-title flex items-center justify-between">
                <span>Jeoteknik Sondajlar</span>
                <OriginTag kind="synthetic" title={originFor('boreholes').sourceNote} />
              </div>
              <div className="legend-items">
                <div className="legend-item">
                  <span className="legend-swatch" style={{ background: '#14b8a6', borderRadius: '50%', border: '2px solid #ffffff' }}></span>
                  <span className="legend-text">SK-01..06 Sondaj Kuyusu (30m)</span>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
