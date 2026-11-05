import React, { useState, useEffect } from 'react';
import {
  Activity,
  Clock,
  Navigation,
  ShieldCheck,
  Database,
  Building,
  FileText,
  Ruler,
  Radio,
  Route,
} from 'lucide-react';

interface HeaderProps {
  currentCoordinates: { lat: number; lng: number };
  isLiveApi: boolean;
  activeScenarioName: string;
  onOpenInventory?: () => void;
  onOpenReport?: () => void;
  onToggleGisTools?: () => void;
  isGisToolsActive?: boolean;
  onToggleWavePlayer?: () => void;
  isWavePlayerActive?: boolean;
  onOpenEvacuation?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  currentCoordinates,
  isLiveApi,
  activeScenarioName,
  onOpenInventory,
  onOpenReport,
  onToggleGisTools,
  isGisToolsActive,
  onToggleWavePlayer,
  isWavePlayerActive,
  onOpenEvacuation,
}) => {
  const [utcTime, setUtcTime] = useState<string>('');

  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      const iso = now.toISOString().replace('T', ' ').substring(0, 19);
      setUtcTime(`${iso} UTC`);
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
    return () => clearInterval(interval);
  }, []);

  return (
    <header className="gis-header">
      <div className="header-brand">
        <div className="brand-logo-glow">
          <Activity className="icon-pulse text-cyan-400" size={26} />
        </div>
        <div>
          <div className="brand-title-wrap">
            <h1 className="brand-title">ZeminRisk</h1>
            <span className="brand-tag">v2.5 PRO GIS</span>
          </div>
          <p className="brand-subtitle">Seismic Hazard & 3D Digital Twin Platform</p>
        </div>
      </div>

      <div className="header-center-info flex items-center gap-3">
        <div className="scenario-chip">
          <span className="chip-indicator"></span>
          <span className="chip-label">Aktif Senaryo:</span>
          <span className="chip-value">{activeScenarioName}</span>
        </div>

        {/* Quick Enterprise Action Pills */}
        <div className="flex items-center gap-2">
          {onOpenInventory && (
            <button
              onClick={onOpenInventory}
              className="px-3 py-1.5 rounded-lg bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border border-slate-700 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md hover:border-cyan-500/50"
              title="Antakya Yapı Envanteri ve Hasar Filtreleri"
            >
              <Building className="w-3.5 h-3.5 text-cyan-400" />
              <span>Yapı Envanteri</span>
            </button>
          )}

          {onOpenReport && (
            <button
              onClick={onOpenReport}
              className="px-3 py-1.5 rounded-lg bg-rose-950/60 hover:bg-rose-900/80 text-rose-200 hover:text-white border border-rose-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-rose-950/40"
              title="Resmi AFAD ve Belediye Afet Değerlendirme Raporu"
            >
              <FileText className="w-3.5 h-3.5 text-rose-400" />
              <span>Afet Raporu</span>
            </button>
          )}

          {onToggleGisTools && (
            <button
              onClick={onToggleGisTools}
              className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md ${
                isGisToolsActive
                  ? 'bg-cyan-500 text-white border-cyan-400 shadow-cyan-500/30'
                  : 'bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border-slate-700'
              }`}
              title="Mesafe, Alan ve Zemin Kesiti Ölçüm Araçları"
            >
              <Ruler className="w-3.5 h-3.5 text-cyan-300" />
              <span>CBS Ölçüm</span>
            </button>
          )}

          {onToggleWavePlayer && (
            <button
              onClick={onToggleWavePlayer}
              className={`px-3 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md ${
                isWavePlayerActive
                  ? 'bg-rose-600 text-white border-rose-500 shadow-rose-600/30'
                  : 'bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border-slate-700'
              }`}
              title="4D Deprem Dalgası Yayılımı ve Canlı Sismogram Oynatıcısı"
            >
              <Radio className="w-3.5 h-3.5 text-rose-400" />
              <span>4D Dalga</span>
            </button>
          )}

          {onOpenEvacuation && (
            <button
              onClick={onOpenEvacuation}
              className="px-3 py-1.5 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/80 text-emerald-200 hover:text-white border border-emerald-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-emerald-950/40"
              title="Monte Carlo Acil Tahliye ve Enkaz Koridoru Planlayıcı"
            >
              <Route className="w-3.5 h-3.5 text-emerald-400" />
              <span>Tahliye Planı</span>
            </button>
          )}
        </div>
      </div>

      <div className="header-meta">
        {/* Live Coordinate readout */}
        <div className="meta-box coords-box" title="Center Coordinates">
          <Navigation size={14} className="meta-icon text-cyan-400" />
          <span className="coords-text font-mono">
            {currentCoordinates.lat.toFixed(4)}°N, {currentCoordinates.lng.toFixed(4)}°E
          </span>
        </div>

        {/* UTC Clock */}
        <div className="meta-box clock-box" title="Global Coordinated Time">
          <Clock size={14} className="meta-icon text-blue-400" />
          <span className="clock-text font-mono">{utcTime || 'Syncing...'}</span>
        </div>

        {/* System & API Status Badge */}
        <div className={`status-badge ${isLiveApi ? 'status-online' : 'status-fallback'}`}>
          <span className="status-dot"></span>
          {isLiveApi ? (
            <>
              <Database size={13} className="inline mr-1" />
              <span>LIVE API (OGC 8001)</span>
            </>
          ) : (
            <>
              <ShieldCheck size={13} className="inline mr-1" />
              <span>CALIBRATED TWIN</span>
            </>
          )}
        </div>
      </div>
    </header>
  );
};
