import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Clock,
  Compass,
  MapPin,
  RefreshCw,
  ShieldAlert,
  Waves,
  X,
  Zap,
} from 'lucide-react';
import { LiveSeismicEvent } from '../types';
import { getLiveSeismicEvents } from '../services/api';

interface LiveSeismicDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectEventForSimulation: (event: LiveSeismicEvent) => void;
  activeRegion?: 'antakya' | 'istanbul';
}

export const LiveSeismicDrawer: React.FC<LiveSeismicDrawerProps> = ({
  isOpen,
  onClose,
  onSelectEventForSimulation,
  activeRegion = 'antakya',
}) => {
  const [events, setEvents] = useState<LiveSeismicEvent[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [lastRefreshed, setLastRefreshed] = useState<string>('');
  const [sourceFilter, setSourceFilter] = useState<'ALL' | 'AFAD' | 'EMSC' | 'USGS'>('ALL');

  const filteredEvents = events.filter((ev) => {
    if (sourceFilter === 'ALL') return true;
    return ev.source.toUpperCase().includes(sourceFilter);
  });

  const loadEvents = async () => {
    setLoading(true);
    try {
      const data = await getLiveSeismicEvents(3.0, activeRegion);
      setEvents(data);
      const now = new Date();
      setLastRefreshed(now.toLocaleTimeString('tr-TR'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      loadEvents();
    }
  }, [isOpen, activeRegion]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-y-0 right-0 z-50 w-full sm:w-[460px] bg-slate-950/95 backdrop-blur-xl border-l border-slate-800 shadow-2xl flex flex-col text-slate-100 animate-in slide-in-from-right duration-300">
      {/* Header */}
      <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-900/60">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400">
            <Activity className="w-5 h-5 animate-pulse" />
          </div>
          <div>
            <h2 className="text-sm font-bold text-white tracking-wide flex items-center gap-2">
              Canlı Sismik İzleme & Erken Uyarı
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-ping" />
            </h2>
            <p className="text-[11px] text-slate-400">
              T.C. AFAD API v2 • EMSC • USGS Gerçek Zamanlı Akış
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={loadEvents}
            disabled={loading}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors disabled:opacity-50"
            title="Yenile"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Subheader info & source filter bar */}
      <div className="px-5 py-2.5 bg-slate-900/40 border-b border-slate-800/80 space-y-2 text-xs text-slate-400">
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-slate-500" />
            Son Güncelleme: {lastRefreshed || 'Yükleniyor...'}
          </span>
          <span className="text-[11px] font-mono bg-slate-800/70 px-2 py-0.5 rounded text-slate-300">
            Referans: Antakya (Vs30: 220 m/s)
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          {(['ALL', 'AFAD', 'EMSC', 'USGS'] as const).map((srcKey) => (
            <button
              key={srcKey}
              onClick={() => setSourceFilter(srcKey)}
              className={`px-2 py-0.5 rounded text-[10px] font-bold transition-colors ${
                sourceFilter === srcKey
                  ? 'bg-sky-500 text-white'
                  : 'bg-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              {srcKey === 'ALL' ? `Tümü (${events.length})` : srcKey}
            </button>
          ))}
        </div>
      </div>

      {/* Events List */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
        {loading && filteredEvents.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
            <RefreshCw className="w-6 h-6 animate-spin text-sky-400 mb-2" />
            Sismik katalog ve erken uyarı modelleri taranıyor...
          </div>
        ) : filteredEvents.length === 0 ? (
          <div className="text-center py-12 text-slate-400 text-xs">
            Aktif sismik olay bulunamadı.
          </div>
        ) : (
          filteredEvents.map((ev) => {
            const isCritical = ev.alert_level === 'CRITICAL';
            const isWarning = ev.alert_level === 'WARNING';
            const badgeColor = isCritical
              ? 'bg-rose-500/20 text-rose-300 border-rose-500/40'
              : isWarning
              ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
              : 'bg-sky-500/20 text-sky-300 border-sky-500/40';

            return (
              <div
                key={ev.id}
                className="bg-slate-900/70 hover:bg-slate-850 border border-slate-800 rounded-xl p-3.5 transition-all shadow-md hover:border-slate-700"
              >
                {/* Event header row */}
                <div className="flex items-start justify-between gap-2 mb-2">
                  <div className="flex items-center gap-2">
                    <span className="text-base font-extrabold text-white px-2 py-0.5 rounded-lg bg-slate-800 border border-slate-700 font-mono">
                      M {ev.magnitude.toFixed(1)}
                    </span>
                    <div>
                      <h3 className="text-xs font-semibold text-slate-200 line-clamp-1">
                        {ev.title}
                      </h3>
                      <div className="flex items-center gap-2 text-[10px] text-slate-400 mt-0.5">
                        <span className="flex items-center gap-1">
                          <MapPin className="w-3 h-3 text-slate-500" />
                          {ev.region}
                        </span>
                        <span>•</span>
                        <span>Derinlik: {ev.depth_km} km</span>
                      </div>
                    </div>
                  </div>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${badgeColor}`}
                  >
                    {ev.alert_level}
                  </span>
                </div>

                {/* Shaking Impact & Early Warning Metrics */}
                <div className="grid grid-cols-3 gap-2 my-2.5 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80">
                  <div>
                    <div className="text-[10px] text-slate-400">Antakya Mesafe</div>
                    <div className="text-xs font-bold text-slate-200 flex items-center gap-1 mt-0.5">
                      <Compass className="w-3 h-3 text-sky-400" />
                      {ev.distance_to_antakya_km} km
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-400">Beklenen PGA</div>
                    <div className="text-xs font-bold text-amber-400 flex items-center gap-1 mt-0.5">
                      <Zap className="w-3 h-3 text-amber-400" />
                      {ev.expected_antakya_pga_g.toFixed(3)}g
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-400">S-Dalga Varışı</div>
                    <div className="text-xs font-bold text-emerald-400 flex items-center gap-1 mt-0.5">
                      <Waves className="w-3 h-3 text-emerald-400" />
                      {ev.travel_time_s_sec}s
                    </div>
                  </div>
                </div>

                {/* Alert description & source badge */}
                <div className="text-[11px] text-slate-300 flex items-center gap-1.5 mb-2.5 bg-slate-800/40 px-2.5 py-1.5 rounded-md">
                  <ShieldAlert className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                  <span className="line-clamp-1">{ev.alert_description}</span>
                  <span className="ml-auto text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-900 text-sky-300 border border-slate-700 shrink-0">
                    {ev.source.includes('AFAD') ? 'AFAD' : ev.source.includes('EMSC') ? 'EMSC' : 'USGS'}
                  </span>
                </div>

                {/* Action button */}
                <button
                  onClick={() => onSelectEventForSimulation(ev)}
                  className="w-full py-1.5 px-3 rounded-lg bg-sky-600/20 hover:bg-sky-600/30 text-sky-300 hover:text-white border border-sky-500/40 text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Activity className="w-3.5 h-3.5 text-sky-400" />
                  <span>
                    {ev.distance_to_antakya_km > 80
                      ? 'Merkez Üssünde İkiz Modelde Simüle Et'
                      : 'Bu Depremi İkiz Modelde Simüle Et'}
                  </span>
                </button>
              </div>
            );
          })
        )}
      </div>

      {/* Footer warning */}
      <div className="p-3.5 bg-slate-900/60 border-t border-slate-800 text-[11px] text-slate-400 flex items-center gap-2">
        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
        <span>
          Erken uyarı süreleri P-dalga (6.0 km/s) ve S-dalga (3.5 km/s) kinematik modelleriyle hesaplanmaktadır.
        </span>
      </div>
    </div>
  );
};

