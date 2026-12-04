import React, { useEffect, useState } from 'react';
import {
  X,
  Route,
  Navigation,
  Truck,
  Footprints,
  AlertOctagon,
  CheckCircle,
  Sparkles,
  Loader2,
  MapPin,
} from 'lucide-react';
import { RealEvacuationRouteResponse } from '../types';
import { fetchRealEvacuationRoute } from '../services/api';

interface EvacuationRouteDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga?: number;
  activeRegion?: 'antakya' | 'istanbul';
  onApplyRoute: (routeParams: {
    originId: string;
    destId: string;
    debrisCleared: boolean;
    originCoords: [number, number];
    destCoords: [number, number];
    routeResult: RealEvacuationRouteResponse | null;
  }) => void;
}

const ANTAKYA_ORIGINS = [
  { id: 'cebrail', name: 'Cebrail Mahallesi (Yüksek Göçme Bölgesi)', coords: [36.154, 36.211] as [number, number] },
  { id: 'kurtulus', name: 'Kurtuluş Caddesi (Dar Tarihi Sokaklar)', coords: [36.163, 36.204] as [number, number] },
  { id: 'sumerler', name: 'Sümerler Mahallesi (Asi Batı Kıyısı)', coords: [36.151, 36.197] as [number, number] },
  { id: 'odabasi', name: 'Odabaşı Beldesi (Kuzey Koridor)', coords: [36.155, 36.220] as [number, number] },
];

const ANTAKYA_DESTS = [
  { id: 'hospital', name: 'Hatay Eğitim ve Araştırma / Merkez Aksı', coords: [36.148, 36.215] as [number, number] },
  { id: 'park', name: 'Atatürk Parkı Acil Sahra Çadır Alanı', coords: [36.155, 36.2005] as [number, number] },
  { id: 'fuar', name: 'Fuar & Stadyum Toplanma Bölgesi', coords: [36.162, 36.218] as [number, number] },
];

const ISTANBUL_ORIGINS = [
  { id: 'atakoy', name: 'Ataköy / Bakırköy Sahil Yoğunluk Aksı', coords: [28.872, 40.976] as [number, number] },
  { id: 'sakizagaci', name: 'Bakırköy Merkez / Ebüzziya Caddesi', coords: [28.878, 40.980] as [number, number] },
];

const ISTANBUL_DESTS = [
  { id: 'bakirkoy_hosp', name: 'Bakırköy Dr. Sadi Konuk / Acil Tahliye Aksı', coords: [28.884, 40.984] as [number, number] },
  { id: 'ozgurluk', name: 'Özgürlük Meydanı Açık Toplanma Alanı', coords: [28.874, 40.983] as [number, number] },
];

export const EvacuationRouteDrawer: React.FC<EvacuationRouteDrawerProps> = ({
  isOpen,
  onClose,
  currentPga = 1.05,
  activeRegion = 'antakya',
  onApplyRoute,
}) => {
  const origins = activeRegion === 'istanbul' ? ISTANBUL_ORIGINS : ANTAKYA_ORIGINS;
  const destinations = activeRegion === 'istanbul' ? ISTANBUL_DESTS : ANTAKYA_DESTS;

  const [selectedOrigin, setSelectedOrigin] = useState<string>(origins[0].id);
  const [selectedDest, setSelectedDest] = useState<string>(destinations[0].id);
  const [isDebrisCleared, setIsDebrisCleared] = useState<boolean>(false);
  const [routeData, setRouteData] = useState<RealEvacuationRouteResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    setSelectedOrigin(origins[0].id);
    setSelectedDest(destinations[0].id);
    setRouteData(null);
    setIsDebrisCleared(false);
  }, [activeRegion]);

  const computeAndApply = async (cleared: boolean, origId: string, destId: string) => {
    const orig = origins.find((o) => o.id === origId) || origins[0];
    const dest = destinations.find((d) => d.id === destId) || destinations[0];
    setIsDebrisCleared(cleared);
    setLoading(true);
    try {
      const res = await fetchRealEvacuationRoute({
        origin_lon: orig.coords[0],
        origin_lat: orig.coords[1],
        dest_lon: dest.coords[0],
        dest_lat: dest.coords[1],
        pga_g: currentPga,
        debris_cleared: cleared,
        region: activeRegion,
      });
      setRouteData(res);
      onApplyRoute({
        originId: orig.id,
        destId: dest.id,
        debrisCleared: cleared,
        originCoords: orig.coords,
        destCoords: dest.coords,
        routeResult: res,
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      void computeAndApply(isDebrisCleared, selectedOrigin, selectedDest);
    }
  }, [isOpen, activeRegion]);

  if (!isOpen) return null;

  const distKm = routeData?.distance_km ?? (selectedOrigin === 'odabasi' ? 3.4 : 2.1);
  const obstaclesCount =
    routeData?.blocked_streets_count ?? (isDebrisCleared ? 0 : 4);
  const footMinutes = routeData?.pedestrian_minutes ?? 32;
  const vehicleMinutes = routeData?.ambulance_minutes ?? (isDebrisCleared ? 5.2 : 16.5);
  const p95Minutes = routeData?.p95_ambulance_minutes ?? vehicleMinutes * 1.4;
  const reliabilityPercent = routeData?.connectivity_reliability_pct ?? (isDebrisCleared ? 98.5 : 76.0);
  const streets = routeData?.traversed_streets ?? [];

  return (
    <div className="fixed inset-y-0 right-0 w-96 z-50 bg-slate-900/95 border-l border-slate-700/80 shadow-2xl backdrop-blur-xl flex flex-col">
      {/* Header */}
      <div className="p-4 border-b border-slate-800 bg-slate-950/80 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
            <Route className="w-5 h-5" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-white">Acil Tahliye & Enkaz Koridoru</h2>
            <span className="text-[11px] text-slate-400">
              Gerçek OpenStreetMap Topolojisi • Monte Carlo
            </span>
          </div>
        </div>
        <button
          onClick={onClose}
          className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Origin and Destination Selection */}
      <div className="p-4 space-y-4 flex-1 overflow-y-auto">
        <div className="space-y-1.5">
          <label className="text-[11px] font-bold text-slate-300 flex items-center gap-1.5">
            <Navigation className="w-3.5 h-3.5 text-cyan-400" />
            <span>Başlangıç Noktası (Afetzede / Enkaz Bölgesi):</span>
          </label>
          <select
            value={selectedOrigin}
            onChange={(e) => {
              const next = e.target.value;
              setSelectedOrigin(next);
              void computeAndApply(false, next, selectedDest);
            }}
            className="w-full p-2.5 bg-slate-800 border border-slate-700 rounded-lg text-xs text-white focus:outline-none focus:border-cyan-500"
          >
            {origins.map((o) => (
              <option key={o.id} value={o.id}>
                {o.name}
              </option>
            ))}
          </select>
        </div>

        <div className="space-y-1.5">
          <label className="text-[11px] font-bold text-slate-300 flex items-center gap-1.5">
            <CheckCircle className="w-3.5 h-3.5 text-emerald-400" />
            <span>Hedef Tesis (Hastane veya Sahra Çadır Alanı):</span>
          </label>
          <select
            value={selectedDest}
            onChange={(e) => {
              const next = e.target.value;
              setSelectedDest(next);
              void computeAndApply(false, selectedOrigin, next);
            }}
            className="w-full p-2.5 bg-slate-800 border border-slate-700 rounded-lg text-xs text-white focus:outline-none focus:border-cyan-500"
          >
            {destinations.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>

        {/* Action Button: Compute Route */}
        <button
          disabled={loading}
          onClick={() => void computeAndApply(false, selectedOrigin, selectedDest)}
          className="w-full py-2.5 px-4 bg-cyan-600 hover:bg-cyan-500 disabled:opacity-60 text-white rounded-xl text-xs font-bold flex items-center justify-center gap-2 shadow-lg shadow-cyan-600/20 transition-all"
        >
          {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Route className="w-4 h-4" />}
          <span>{loading ? 'OSM Ağında Hesaplanıyor...' : 'Güvenli Tahliye Rotasını Hesapla'}</span>
        </button>

        {/* Route Metric Cards */}
        <div className="p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60 space-y-3">
          <div className="flex items-center justify-between border-b border-slate-700/40 pb-2">
            <span className="text-xs font-bold text-slate-200">
              Güzergah Seyahat ve Güvenilirlik Analizi
            </span>
            {routeData && (
              <span className="text-[10px] font-mono text-emerald-400">
                {routeData.vertex_count} sokak düğümü
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/50">
              <span className="text-[10px] text-slate-400 block">Güzergah Mesafesi:</span>
              <span className="text-sm font-bold font-mono text-white">{distKm} km</span>
            </div>
            <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/50">
              <span className="text-[10px] text-slate-400 block">Kapalı Sokak Segmenti:</span>
              <span className={`text-sm font-bold font-mono ${obstaclesCount > 0 ? 'text-rose-400' : 'text-emerald-400'}`}>
                {obstaclesCount} Segment
              </span>
            </div>
            <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/50 flex items-center gap-2">
              <Footprints className="w-4 h-4 text-cyan-400 shrink-0" />
              <div>
                <span className="text-[10px] text-slate-400 block">Yaya Süresi:</span>
                <span className="text-xs font-bold font-mono text-cyan-300">{footMinutes} dk</span>
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/50 flex items-center gap-2">
              <Truck className="w-4 h-4 text-amber-400 shrink-0" />
              <div>
                <span className="text-[10px] text-slate-400 block">Ambulans (P95):</span>
                <span className="text-xs font-bold font-mono text-amber-300">
                  {vehicleMinutes} ({p95Minutes}) dk
                </span>
              </div>
            </div>
          </div>

          <div className="flex justify-between items-center text-[11px] pt-1">
            <span className="text-slate-400">Monte Carlo Ulaşılabilirlik Güvenilirliği:</span>
            <span className={`font-mono font-bold ${reliabilityPercent > 80 ? 'text-emerald-400' : 'text-amber-400'}`}>
              %{reliabilityPercent}
            </span>
          </div>

          {streets.length > 0 && (
            <div className="pt-2 border-t border-slate-700/40 space-y-1.5">
              <div className="text-[10px] font-bold text-slate-300 flex items-center gap-1">
                <MapPin className="w-3 h-3 text-emerald-400" />
                <span>Kullanılan OSM Cadde / Sokak Koridoru:</span>
              </div>
              <div className="flex flex-wrap gap-1">
                {streets.map((st, idx) => (
                  <span
                    key={`${st}-${idx}`}
                    className="px-2 py-0.5 text-[10px] rounded bg-slate-900 text-cyan-200 border border-slate-700"
                  >
                    {st}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Debris Clearance Interactive Simulation */}
        <div className="p-3.5 rounded-xl bg-slate-800/40 border border-slate-700/40 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-bold text-amber-300">
            <AlertOctagon className="w-4 h-4 text-amber-400" />
            <span>Belediye İş Makineleri Koridor Açma</span>
          </div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            Bitişik bina ayak izlerinin yollara devrilme riskine göre kapalı sokaklar kırmızı kesikli
            olarak çizilir. Enkaz temizlendiğinde yol ağı yeniden optimize edilir.
          </p>
          <button
            disabled={loading}
            onClick={() => void computeAndApply(true, selectedOrigin, selectedDest)}
            className={`w-full py-2 px-3 rounded-lg text-xs font-bold flex items-center justify-center gap-2 transition-all ${
              isDebrisCleared
                ? 'bg-emerald-600/30 text-emerald-300 border border-emerald-500/50'
                : 'bg-amber-600 hover:bg-amber-500 text-white shadow-md shadow-amber-600/20'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>{isDebrisCleared ? 'Koridor Açıldı (Trafik Açık)' : 'Enkazı Temizle & Koridoru Aç'}</span>
          </button>
        </div>
      </div>
    </div>
  );
};
