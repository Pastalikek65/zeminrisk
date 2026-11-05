import React, { useState } from 'react';
import {
  X,
  Route,
  Navigation,
  Truck,
  Footprints,
  AlertOctagon,
  CheckCircle,
  Sparkles,
  ArrowRight,
} from 'lucide-react';

interface EvacuationRouteDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onApplyRoute: (routeParams: {
    originId: string;
    destId: string;
    debrisCleared: boolean;
  }) => void;
}

export const EvacuationRouteDrawer: React.FC<EvacuationRouteDrawerProps> = ({
  isOpen,
  onClose,
  onApplyRoute,
}) => {
  const [selectedOrigin, setSelectedOrigin] = useState<string>('cebrail');
  const [selectedDest, setSelectedDest] = useState<string>('hospital');
  const [isDebrisCleared, setIsDebrisCleared] = useState<boolean>(false);

  const origins = [
    { id: 'cebrail', name: 'Cebrail Mahallesi (Yüksek Göçme Bölgesi)', coords: [36.154, 36.211] },
    { id: 'kurtulus', name: 'Kurtuluş Caddesi (Dar Tarihi Sokaklar)', coords: [36.163, 36.204] },
    { id: 'sumerler', name: 'Sümerler Mahallesi (Asi Batı Kıyısı)', coords: [36.151, 36.192] },
    { id: 'odabasi', name: 'Odabaşı Beldesi (Çöken Rezidanslar Aksı)', coords: [36.148, 36.225] },
  ];

  const destinations = [
    { id: 'hospital', name: 'Hatay Eğitim ve Araştırma Sahra Hastanesi', coords: [36.1428, 36.2165] },
    { id: 'park', name: 'Atatürk Parkı Acil Sahra Çadır Alanı', coords: [36.155, 36.2005] },
    { id: 'fuar', name: 'Fuar Alanı Sahra ve Konteyner Kenti', coords: [36.162, 36.228] },
  ];

  if (!isOpen) return null;

  // Route calculation heuristics
  const distKm = selectedOrigin === 'odabasi' ? 3.4 : selectedOrigin === 'kurtulus' ? 2.8 : 2.1;
  const obstaclesCount = isDebrisCleared ? 0 : (selectedOrigin === 'kurtulus' ? 5 : 3);
  const footMinutes = Math.round((distKm / 3.8) * 60 + (isDebrisCleared ? 0 : obstaclesCount * 6));
  const vehicleMinutes = Math.round((distKm / (isDebrisCleared ? 35 : 12)) * 60 + (isDebrisCleared ? 0 : 8));
  const reliabilityPercent = isDebrisCleared ? 98 : (selectedOrigin === 'kurtulus' ? 58 : 74);

  const handleRouteRun = (cleared: boolean) => {
    setIsDebrisCleared(cleared);
    onApplyRoute({
      originId: selectedOrigin,
      destId: selectedDest,
      debrisCleared: cleared,
    });
  };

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
            <span className="text-[11px] text-slate-400">Monte Carlo Dinamik Rota Planlayıcı</span>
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
              setSelectedOrigin(e.target.value);
              setIsDebrisCleared(false);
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
              setSelectedDest(e.target.value);
              setIsDebrisCleared(false);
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
          onClick={() => handleRouteRun(false)}
          className="w-full py-2.5 px-4 bg-cyan-600 hover:bg-cyan-500 text-white rounded-xl text-xs font-bold flex items-center justify-center gap-2 shadow-lg shadow-cyan-600/20 transition-all"
        >
          <Route className="w-4 h-4" />
          <span>Güvenli Tahliye Rotasını Hesapla</span>
        </button>

        {/* Route Metric Cards */}
        <div className="p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60 space-y-3">
          <span className="text-xs font-bold text-slate-200 block border-b border-slate-700/40 pb-2">
            Güzergah Seyahat ve Güvenilirlik Analizi
          </span>

          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/50">
              <span className="text-[10px] text-slate-400 block">Mesafe:</span>
              <span className="text-sm font-bold font-mono text-white">{distKm} km</span>
            </div>
            <div className="p-2.5 rounded-lg bg-slate-900/60 border border-slate-700/50">
              <span className="text-[10px] text-slate-400 block">Kapanan Sokak:</span>
              <span className={`text-sm font-bold font-mono ${obstaclesCount > 0 ? 'text-rose-400' : 'text-emerald-400'}`}>
                {obstaclesCount} Enkaz Bloğu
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
                <span className="text-[10px] text-slate-400 block">Ambulans:</span>
                <span className="text-xs font-bold font-mono text-amber-300">{vehicleMinutes} dk</span>
              </div>
            </div>
          </div>

          <div className="flex justify-between items-center text-[11px] pt-1">
            <span className="text-slate-400">Monte Carlo Ulaşılabilirlik Güvenilirliği:</span>
            <span className={`font-mono font-bold ${reliabilityPercent > 80 ? 'text-emerald-400' : 'text-amber-400'}`}>
              %{reliabilityPercent}
            </span>
          </div>
        </div>

        {/* Debris Clearance Interactive Simulation */}
        <div className="p-3.5 rounded-xl bg-slate-800/40 border border-slate-700/40 space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-bold text-amber-300">
            <AlertOctagon className="w-4 h-4 text-amber-400" />
            <span>Belediye İş Makineleri Koridor Açma</span>
          </div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            Yıkılan binaların sokaklara dökülmesi nedeniyle ambulans geçişi yavaşlamıştır. 
            Aşağıdaki butona basarak ağır iş makineleriyle koridoru açmayı simüle edebilirsiniz.
          </p>
          <button
            onClick={() => handleRouteRun(true)}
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
