import React, { useState, useEffect, useRef } from 'react';
import {
  Activity,
  Award,
  Building,
  ChevronDown,
  ClipboardCheck,
  Clock,
  Cpu,
  Database,
  Disc,
  Download,
  FileText,
  Flame,
  HeartPulse,
  Home,
  Layers,
  Mountain,
  Navigation,
  Radio,
  Route,
  Ruler,
  Scale,
  Shield,
  ShieldCheck,
  Sliders,
  Truck,
  Video,
  Wrench,
} from 'lucide-react';
import { DataProvenanceResponse } from '../types';

type MenuGroup = 'analysis' | 'engineering' | 'operations' | 'data' | null;

interface HeaderProps {
  currentCoordinates: { lat: number; lng: number };
  isLiveApi: boolean;
  activeScenarioName: string;
  activeRegion?: 'antakya' | 'istanbul';
  provenance?: DataProvenanceResponse | null;
  onOpenCustomSim?: () => void;
  onOpenValidation?: () => void;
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
  onOpenFieldInspection?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  currentCoordinates,
  isLiveApi,
  activeScenarioName: _activeScenarioName,
  activeRegion = 'antakya',
  provenance,
  onOpenCustomSim,
  onOpenValidation,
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
  onOpenFieldInspection,
}) => {
  const [utcTime, setUtcTime] = useState<string>('');
  const [openMenu, setOpenMenu] = useState<MenuGroup>(null);
  const navRef = useRef<HTMLDivElement | null>(null);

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

  useEffect(() => {
    const handleOutsideClick = (ev: MouseEvent) => {
      if (navRef.current && !navRef.current.contains(ev.target as Node)) {
        setOpenMenu(null);
      }
    };
    const handleEscape = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setOpenMenu(null);
    };
    document.addEventListener('mousedown', handleOutsideClick);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutsideClick);
      document.removeEventListener('keydown', handleEscape);
    };
  }, []);

  const toggleMenu = (group: Exclude<MenuGroup, null>) => {
    setOpenMenu((prev) => (prev === group ? null : group));
  };

  const runItem = (fn?: () => void) => {
    setOpenMenu(null);
    fn?.();
  };

  const regionSubtitle =
    activeRegion === 'istanbul'
      ? 'İstanbul Marmara Sismik & Geoteknik Dijital İkiz Platformu'
      : 'Antakya Sismik & Geoteknik Dijital İkiz Platformu';

  return (
    <header className="header-container">
      <div className="header-brand">
        <div className="brand-logo-glow shrink-0">
          <Activity size={20} className="logo-icon text-cyan-400" />
        </div>
        <div className="brand-text shrink-0">
          <h1 className="brand-title leading-tight">
            ZEMIN<span className="text-cyan-400">RISK</span>
            <span className="version-pill">4D TWIN v3.2</span>
          </h1>
          <p className="brand-subtitle hidden md:block">{regionSubtitle}</p>
        </div>

        {/* Clean Toolbar: Quick Actions + 4 Categorized Dropdown Menus */}
        <nav
          ref={navRef}
          aria-label="Ana Komuta Menüsü"
          className="flex items-center gap-1.5 ml-3 border-l border-slate-700/80 pl-3"
        >
          {onOpenLiveSeismic && (
            <button
              type="button"
              onClick={onOpenLiveSeismic}
              className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 hover:text-white border border-rose-500/40 text-xs font-semibold flex items-center gap-1.5 transition-all whitespace-nowrap"
              title="Canlı Sismik İzleme ve Erken Uyarı Akışı"
            >
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping inline-block" />
              <span>Canlı Sismik</span>
            </button>
          )}

          {onOpenCustomSim && (
            <button
              type="button"
              onClick={onOpenCustomSim}
              className="px-2.5 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 hover:text-white border border-cyan-500/40 text-xs font-semibold flex items-center gap-1.5 transition-all whitespace-nowrap"
              title="Özel Deprem Simülasyonu ve Yeni Bölge İndirme"
            >
              <Sliders className="w-3.5 h-3.5 text-cyan-400" />
              <span className="hidden lg:inline">Özel Sim.</span>
            </button>
          )}

          {onOpenValidation && (
            <button
              type="button"
              onClick={onOpenValidation}
              className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-200 hover:text-white border border-emerald-500/40 text-xs font-semibold flex items-center gap-1.5 transition-all whitespace-nowrap"
              title="6 Şubat 2023 23.167 Gerçek Yapı Doğrulama Kıyaslaması"
            >
              <Award className="w-3.5 h-3.5 text-emerald-400" />
              <span>2023 Doğrulama</span>
            </button>
          )}

          {onOpenReport && (
            <button
              type="button"
              onClick={onOpenReport}
              className="px-2.5 py-1.5 rounded-lg bg-rose-950/60 hover:bg-rose-900/80 text-rose-200 hover:text-white border border-rose-700/60 text-xs font-semibold flex items-center gap-1.5 transition-all whitespace-nowrap"
              title="Resmi AFAD ve Belediye Afet Değerlendirme Raporu"
            >
              <FileText className="w-3.5 h-3.5 text-rose-400" />
              <span className="hidden xl:inline">Afet Raporu</span>
            </button>
          )}

          {/* Dropdown 1: Analiz */}
          <div className="relative">
            <button
              type="button"
              aria-expanded={openMenu === 'analysis'}
              onClick={() => toggleMenu('analysis')}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1 transition-all whitespace-nowrap ${
                openMenu === 'analysis' || isWavePlayerActive || isGisToolsActive || isTerrainActive
                  ? 'bg-slate-800 text-cyan-300 border-cyan-500/60'
                  : 'bg-slate-900/90 hover:bg-slate-800 text-slate-200 border-slate-700'
              }`}
            >
              <Scale className="w-3.5 h-3.5 text-cyan-400" />
              <span>Analiz</span>
              <ChevronDown className="w-3 h-3 opacity-70" />
            </button>
            {openMenu === 'analysis' && (
              <div className="absolute left-0 mt-1.5 w-56 rounded-xl bg-slate-900/95 border border-slate-700 shadow-2xl backdrop-blur-xl py-1.5 z-50 text-xs">
                {onOpenCompare && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenCompare)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Scale className="w-3.5 h-3.5 text-amber-400" />
                    <span>Senaryo Kıyaslama Matrisi</span>
                  </button>
                )}
                {onToggleWavePlayer && (
                  <button
                    type="button"
                    onClick={() => runItem(onToggleWavePlayer)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center justify-between"
                  >
                    <span className="flex items-center gap-2">
                      <Radio className="w-3.5 h-3.5 text-rose-400" />
                      <span>4D Dalga Yayılımı</span>
                    </span>
                    {isWavePlayerActive && <span className="text-[10px] text-rose-400 font-bold">Açık</span>}
                  </button>
                )}
                {onToggleGisTools && (
                  <button
                    type="button"
                    onClick={() => runItem(onToggleGisTools)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center justify-between"
                  >
                    <span className="flex items-center gap-2">
                      <Ruler className="w-3.5 h-3.5 text-cyan-400" />
                      <span>Ölçüm & Fay Çizim Araçları</span>
                    </span>
                    {isGisToolsActive && <span className="text-[10px] text-cyan-400 font-bold">Açık</span>}
                  </button>
                )}
                {onToggleTerrain && (
                  <button
                    type="button"
                    onClick={() => runItem(onToggleTerrain)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center justify-between"
                  >
                    <span className="flex items-center gap-2">
                      <Mountain className="w-3.5 h-3.5 text-emerald-400" />
                      <span>3D Yeryüzü (DEM)</span>
                    </span>
                    {isTerrainActive && <span className="text-[10px] text-emerald-400 font-bold">Açık</span>}
                  </button>
                )}
                {onToggleCinematicTour && (
                  <button
                    type="button"
                    onClick={() => runItem(onToggleCinematicTour)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center justify-between"
                  >
                    <span className="flex items-center gap-2">
                      <Video className="w-3.5 h-3.5 text-sky-400" />
                      <span>3D Sinematik Drone Turu</span>
                    </span>
                    {isCinematicTourActive && <span className="text-[10px] text-sky-400 font-bold">Açık</span>}
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Dropdown 2: Mühendislik */}
          <div className="relative">
            <button
              type="button"
              aria-expanded={openMenu === 'engineering'}
              onClick={() => toggleMenu('engineering')}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1 transition-all whitespace-nowrap ${
                openMenu === 'engineering'
                  ? 'bg-slate-800 text-teal-300 border-teal-500/60'
                  : 'bg-slate-900/90 hover:bg-slate-800 text-slate-200 border-slate-700'
              }`}
            >
              <Wrench className="w-3.5 h-3.5 text-teal-400" />
              <span>Mühendislik</span>
              <ChevronDown className="w-3 h-3 opacity-70" />
            </button>
            {openMenu === 'engineering' && (
              <div className="absolute left-0 mt-1.5 w-60 rounded-xl bg-slate-900/95 border border-slate-700 shadow-2xl backdrop-blur-xl py-1.5 z-50 text-xs">
                {onOpenRetrofit && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenRetrofit)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Shield className="w-3.5 h-3.5 text-cyan-400" />
                    <span>Güçlendirme & Knapsack ROI</span>
                  </button>
                )}
                {onOpenRemediation && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenRemediation)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Disc className="w-3.5 h-3.5 text-teal-400" />
                    <span>Geoteknik Zemin İyileştirme</span>
                  </button>
                )}
                {onOpenStratigraphy && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenStratigraphy)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Layers className="w-3.5 h-3.5 text-amber-400" />
                    <span>3D Stratigrafi & Rezonans Kesiti</span>
                  </button>
                )}
                {onOpenShm && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenShm)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Cpu className="w-3.5 h-3.5 text-cyan-400" />
                    <span>SHM Yapı Sağlığı Sensörleri</span>
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Dropdown 3: Operasyon */}
          <div className="relative">
            <button
              type="button"
              aria-expanded={openMenu === 'operations'}
              onClick={() => toggleMenu('operations')}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1 transition-all whitespace-nowrap ${
                openMenu === 'operations'
                  ? 'bg-slate-800 text-orange-300 border-orange-500/60'
                  : 'bg-slate-900/90 hover:bg-slate-800 text-slate-200 border-slate-700'
              }`}
            >
              <HeartPulse className="w-3.5 h-3.5 text-orange-400" />
              <span>Operasyon</span>
              <ChevronDown className="w-3 h-3 opacity-70" />
            </button>
            {openMenu === 'operations' && (
              <div className="absolute left-0 mt-1.5 w-60 rounded-xl bg-slate-900/95 border border-slate-700 shadow-2xl backdrop-blur-xl py-1.5 z-50 text-xs">
                {onOpenEvacuation && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenEvacuation)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Route className="w-3.5 h-3.5 text-emerald-400" />
                    <span>Acil Tahliye Koridoru</span>
                  </button>
                )}
                {onOpenShelterAllocation && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenShelterAllocation)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Home className="w-3.5 h-3.5 text-indigo-400" />
                    <span>Çadır Kent Tahliye Dağıtımı</span>
                  </button>
                )}
                {onOpenDebrisLogistics && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenDebrisLogistics)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Truck className="w-3.5 h-3.5 text-orange-400" />
                    <span>Enkaz Kaldırma Lojistiği</span>
                  </button>
                )}
                {onOpenUsar && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenUsar)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <HeartPulse className="w-3.5 h-3.5 text-red-400" />
                    <span>USAR Arama-Kurtarma Komuta</span>
                  </button>
                )}
                {onOpenSecondaryHazards && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenSecondaryHazards)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Flame className="w-3.5 h-3.5 text-rose-400" />
                    <span>Yangın, Tsunami &amp; Heyelan</span>
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Dropdown 4: Veri & Rapor */}
          <div className="relative">
            <button
              type="button"
              aria-expanded={openMenu === 'data'}
              onClick={() => toggleMenu('data')}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1 transition-all whitespace-nowrap ${
                openMenu === 'data'
                  ? 'bg-slate-800 text-purple-300 border-purple-500/60'
                  : 'bg-slate-900/90 hover:bg-slate-800 text-slate-200 border-slate-700'
              }`}
            >
              <Download className="w-3.5 h-3.5 text-purple-400" />
              <span>Veri &amp; Rapor</span>
              <ChevronDown className="w-3 h-3 opacity-70" />
            </button>
            {openMenu === 'data' && (
              <div className="absolute left-0 mt-1.5 w-60 rounded-xl bg-slate-900/95 border border-slate-700 shadow-2xl backdrop-blur-xl py-1.5 z-50 text-xs">
                {onOpenInventory && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenInventory)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Building className="w-3.5 h-3.5 text-cyan-400" />
                    <span>Yapı Envanteri &amp; Filtreler</span>
                  </button>
                )}
                {onOpenFieldInspection && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenFieldInspection)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <ClipboardCheck className="w-3.5 h-3.5 text-emerald-400" />
                    <span>Saha ATC-20 Hasar Tespiti</span>
                  </button>
                )}
                {onOpenExport && (
                  <button
                    type="button"
                    onClick={() => runItem(onOpenExport)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-800 text-slate-200 flex items-center gap-2"
                  >
                    <Download className="w-3.5 h-3.5 text-purple-400" />
                    <span>CBS &amp; SitRep İndir (GPKG/PDF)</span>
                  </button>
                )}
              </div>
            )}
          </div>
        </nav>
      </div>

      <div className="header-meta">
        {provenance?.status === 'real_data_active' && (
          <div
            className="meta-box hidden 2xl:flex items-center gap-1.5 text-[11px] font-mono text-emerald-300 border-emerald-500/40 bg-emerald-950/40"
            title="Copernicus 30m DEM, ESA Sentinel-1A, AFAD/KOERI İstasyonları, GEM Fayları, OSM Yapı ve Yol Ağı Aktif"
          >
            <span className="w-2 h-2 rounded-full bg-emerald-400" />
            <span>
              GERÇEK VERİ: {provenance.summary.osm_buildings_total.toLocaleString('tr-TR')} OSM •{' '}
              {provenance.summary.strong_motion_stations_total} İst.
            </span>
          </div>
        )}

        {/* Live Coordinate readout */}
        <div className="meta-box coords-box hidden xl:flex" title="Harita Merkez Koordinatları">
          <Navigation size={14} className="meta-icon text-cyan-400" />
          <span className="coords-text font-mono">
            {currentCoordinates.lat.toFixed(4)}°N, {currentCoordinates.lng.toFixed(4)}°E
          </span>
        </div>

        {/* UTC Clock */}
        <div className="meta-box clock-box hidden 2xl:flex" title="Global Coordinated Time">
          <Clock size={14} className="meta-icon text-blue-400" />
          <span className="clock-text font-mono">{utcTime || 'Senkronize...'}</span>
        </div>

        {/* System & API Status Badge */}
        <div className={`status-badge ${isLiveApi ? 'status-online' : 'status-fallback'}`}>
          <span className="status-dot"></span>
          {isLiveApi ? (
            <>
              <Database size={13} className="inline mr-1" />
              <span>LIVE API</span>
            </>
          ) : (
            <>
              <ShieldCheck size={13} className="inline mr-1" />
              <span>OFFLINE TWIN</span>
            </>
          )}
        </div>
      </div>
    </header>
  );
};
