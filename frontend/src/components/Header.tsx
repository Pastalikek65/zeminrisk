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
  Download,
  Scale,
  Mountain,
  Truck,
  Flame,
  Video,
  Shield,
  Disc,
  HeartPulse,
  Cpu,
  Layers,
  Home,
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
  onOpenLiveSeismic?: () => void;
  onOpenCompare?: () => void;
  onOpenExport?: () => void;
  onToggleTerrain?: () => void;
  isTerrainActive?: boolean;
  onOpenDebrisLogistics?: () => void;
  onOpenSecondaryHazards?: () => void;
  onToggleCinematicTour?: () => void;
  isCinematicTourActive?: boolean;
  onOpenRetrofit?: () => void;
  onOpenRemediation?: () => void;
  onOpenUsar?: () => void;
  onOpenShm?: () => void;
  onOpenStratigraphy?: () => void;
  onOpenShelterAllocation?: () => void;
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
  onOpenLiveSeismic,
  onOpenCompare,
  onOpenExport,
  onToggleTerrain,
  isTerrainActive,
  onOpenDebrisLogistics,
  onOpenSecondaryHazards,
  onToggleCinematicTour,
  isCinematicTourActive,
  onOpenRetrofit,
  onOpenRemediation,
  onOpenUsar,
  onOpenShm,
  onOpenStratigraphy,
  onOpenShelterAllocation,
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
    <header className="header-container">
      <div className="header-brand">
        <div className="brand-logo">
          <Activity size={22} className="logo-icon text-cyan-400" />
        </div>
        <div className="brand-text">
          <h1 className="brand-title">
            ZEMIN<span className="text-cyan-400">RISK</span>
            <span className="version-pill">4D TWIN v3.2</span>
          </h1>
          <p className="brand-subtitle">
            Antakya Sismik & Geoteknik Dijital İkiz Platformu
          </p>
        </div>

        {/* Global Action Toolbar */}
        <div className="flex items-center gap-1.5 ml-4 border-l border-slate-700/80 pl-4 flex-wrap">
          {onOpenLiveSeismic && (
            <button
              onClick={onOpenLiveSeismic}
              className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 hover:text-white border border-rose-500/40 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-rose-950/40 relative"
              title="Canlı Sismik İzleme ve Erken Uyarı Akışı"
            >
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping inline-block" />
              <span>Canlı Sismik</span>
            </button>
          )}

          {onOpenInventory && (
            <button
              onClick={onOpenInventory}
              className="px-2.5 py-1.5 rounded-lg bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border border-slate-700 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md"
              title="Antakya Yapı Envanteri ve Hasar Filtreleri"
            >
              <Building className="w-3.5 h-3.5 text-cyan-400" />
              <span>Envanter</span>
            </button>
          )}

          {onOpenReport && (
            <button
              onClick={onOpenReport}
              className="px-2.5 py-1.5 rounded-lg bg-rose-950/60 hover:bg-rose-900/80 text-rose-200 hover:text-white border border-rose-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-rose-950/40"
              title="Resmi AFAD ve Belediye Afet Değerlendirme Raporu"
            >
              <FileText className="w-3.5 h-3.5 text-rose-400" />
              <span>Afet Raporu</span>
            </button>
          )}

          {onOpenCompare && (
            <button
              onClick={onOpenCompare}
              className="px-2.5 py-1.5 rounded-lg bg-amber-950/60 hover:bg-amber-900/80 text-amber-200 hover:text-white border border-amber-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md"
              title="4 Benchmark Deprem Senaryosunu Yan Yana Kıyasla"
            >
              <Scale className="w-3.5 h-3.5 text-amber-400" />
              <span>Kıyaslama</span>
            </button>
          )}

          {onOpenExport && (
            <button
              onClick={onOpenExport}
              className="px-2.5 py-1.5 rounded-lg bg-purple-950/60 hover:bg-purple-900/80 text-purple-200 hover:text-white border border-purple-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md"
              title="QGIS / ArcGIS GeoJSON ve CSV Veri İndirme Merkezi"
            >
              <Download className="w-3.5 h-3.5 text-purple-400" />
              <span>CBS İndir</span>
            </button>
          )}

          {onToggleTerrain && (
            <button
              onClick={onToggleTerrain}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md ${
                isTerrainActive
                  ? 'bg-emerald-600 text-white border-emerald-500 shadow-emerald-600/30'
                  : 'bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border-slate-700'
              }`}
              title="3D Yeryüzü Yükselti Modeli (DEM / Hillshade) Aç/Kapat"
            >
              <Mountain className="w-3.5 h-3.5 text-emerald-400" />
              <span>{isTerrainActive ? '3D Arazi: Açık' : '3D Arazi'}</span>
            </button>
          )}

          {onToggleGisTools && (
            <button
              onClick={onToggleGisTools}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md ${
                isGisToolsActive
                  ? 'bg-cyan-500 text-white border-cyan-400 shadow-cyan-500/30'
                  : 'bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border-slate-700'
              }`}
              title="Mesafe, Alan ve Zemin Kesiti Ölçüm Araçları"
            >
              <Ruler className="w-3.5 h-3.5 text-cyan-300" />
              <span>Ölçüm</span>
            </button>
          )}

          {onToggleWavePlayer && (
            <button
              onClick={onToggleWavePlayer}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md ${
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
              className="px-2.5 py-1.5 rounded-lg bg-emerald-950/60 hover:bg-emerald-900/80 text-emerald-200 hover:text-white border border-emerald-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-emerald-950/40"
              title="Monte Carlo Acil Tahliye ve Enkaz Koridoru Planlayıcı"
            >
              <Route className="w-3.5 h-3.5 text-emerald-400" />
              <span>Tahliye</span>
            </button>
          )}

          {onOpenDebrisLogistics && (
            <button
              onClick={onOpenDebrisLogistics}
              className="px-2.5 py-1.5 rounded-lg bg-orange-950/60 hover:bg-orange-900/80 text-orange-200 hover:text-white border border-orange-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-orange-950/40"
              title="Enkaz Kaldırma ve İş Makinesi Sevk Planlayıcı"
            >
              <Truck className="w-3.5 h-3.5 text-orange-400" />
              <span>Enkaz Lojistiği</span>
            </button>
          )}

          {onOpenSecondaryHazards && (
            <button
              onClick={onOpenSecondaryHazards}
              className="px-2.5 py-1.5 rounded-lg bg-rose-950/60 hover:bg-rose-900/80 text-rose-200 hover:text-white border border-rose-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-rose-950/40"
              title="Deprem Sonrası Yangın (Hamada) & Yarseli Barajı Taşkın Riski"
            >
              <Flame className="w-3.5 h-3.5 text-rose-400" />
              <span>Yangın & Taşkın</span>
            </button>
          )}

          {onToggleCinematicTour && (
            <button
              onClick={onToggleCinematicTour}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md ${
                isCinematicTourActive
                  ? 'bg-sky-500 text-white border-sky-400 shadow-sky-500/30'
                  : 'bg-slate-800/90 hover:bg-slate-700 text-slate-200 hover:text-white border-slate-700'
              }`}
              title="3D Sinematik Denetim Kamerası Drone Turu"
            >
              <Video className="w-3.5 h-3.5 text-sky-400" />
              <span>3D Tur</span>
            </button>
          )}

          {onOpenRetrofit && (
            <button
              onClick={onOpenRetrofit}
              className="px-2.5 py-1.5 rounded-lg bg-cyan-950/60 hover:bg-cyan-900/80 text-cyan-200 hover:text-white border border-cyan-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-cyan-950/40"
              title="Yapı Güçlendirme ve Kentsel Dönüşüm ROI Karar Simülatörü"
            >
              <Shield className="w-3.5 h-3.5 text-cyan-400" />
              <span>Güçlendirme</span>
            </button>
          )}

          {onOpenRemediation && (
            <button
              onClick={onOpenRemediation}
              className="px-2.5 py-1.5 rounded-lg bg-teal-950/60 hover:bg-teal-900/80 text-teal-200 hover:text-white border border-teal-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-teal-950/40"
              title="Geoteknik Zemin İyileştirme ve Sıvılaşma Önleme Laboratuvarı"
            >
              <Disc className="w-3.5 h-3.5 text-teal-400" />
              <span>Zemin İyileştirme</span>
            </button>
          )}

          {onOpenUsar && (
            <button
              onClick={onOpenUsar}
              className="px-2.5 py-1.5 rounded-lg bg-red-950/60 hover:bg-red-900/80 text-red-200 hover:text-white border border-red-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-red-950/40"
              title="INSARAG / AFAD Arama-Kurtarma (USAR) Saha Komuta Paneli"
            >
              <HeartPulse className="w-3.5 h-3.5 text-red-400" />
              <span>USAR Komuta</span>
            </button>
          )}

          {onOpenShm && (
            <button
              onClick={onOpenShm}
              className="px-2.5 py-1.5 rounded-lg bg-cyan-950/60 hover:bg-cyan-900/80 text-cyan-200 hover:text-white border border-cyan-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-cyan-950/40"
              title="Yapı Sağlığı İzleme (SHM) & IoT İvmeölçer Ağı"
            >
              <Cpu className="w-3.5 h-3.5 text-cyan-400" />
              <span>SHM Sensörleri</span>
            </button>
          )}

          {onOpenStratigraphy && (
            <button
              onClick={onOpenStratigraphy}
              className="px-2.5 py-1.5 rounded-lg bg-amber-950/60 hover:bg-amber-900/80 text-amber-200 hover:text-white border border-amber-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-amber-950/40"
              title="3D Geoteknik Stratigrafi & Anakaya Rezonans Kesiti"
            >
              <Layers className="w-3.5 h-3.5 text-amber-400" />
              <span>3D Stratigrafi</span>
            </button>
          )}

          {onOpenShelterAllocation && (
            <button
              onClick={onOpenShelterAllocation}
              className="px-2.5 py-1.5 rounded-lg bg-indigo-950/60 hover:bg-indigo-900/80 text-indigo-200 hover:text-white border border-indigo-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all shadow-md shadow-indigo-950/40"
              title="Acil Barınma & Çadır Kent Tahliye Dağıtım Optimizasyonu"
            >
              <Home className="w-3.5 h-3.5 text-indigo-400" />
              <span>Çadır Tahliye</span>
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
