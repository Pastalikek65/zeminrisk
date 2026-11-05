import React, { useEffect, useState, useRef } from 'react';
import {
  Camera,
  ChevronRight,
  Eye,
  Info,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Video,
  X,
} from 'lucide-react';
import maplibregl from 'maplibre-gl';

interface TourWaypoint {
  id: string;
  title: string;
  sectorTag: string;
  center: [number, number];
  zoom: number;
  pitch: number;
  bearing: number;
  durationMs: number;
  narration: string;
  keyMetric: string;
}

const TOUR_WAYPOINTS: TourWaypoint[] = [
  {
    id: 'wp-1',
    title: 'Atatürk Parkı & Asi Sahil Koridoru',
    sectorTag: 'SEKTÖR 1: KIYI SIVILAŞMASI',
    center: [36.155, 36.201],
    zoom: 15.6,
    pitch: 62,
    bearing: 45,
    durationMs: 7000,
    narration:
      'Asi Nehri alüvyon taşkın yatağında zemin sıvılaşma indeksi LPI > 35 seviyesindedir. Sahil bandındaki binalarda zemin taşıma gücü kaybı ve lateral yayılma gözlemlenmiştir.',
    keyMetric: 'Vs30: 185 m/s • LPI: 43.0 (Çok Yüksek Sıvılaşma)',
  },
  {
    id: 'wp-2',
    title: 'Cebrail Mahallesi Ağır Yıkım Alanı',
    sectorTag: 'SEKTÖR 2: YAPISAL ÇÖKÜŞ KORİDORU',
    center: [36.152, 36.208],
    zoom: 16.2,
    pitch: 65,
    bearing: -35,
    durationMs: 7500,
    narration:
      'Yumuşak kat (soft-story) düzensizliği ve 1990 öncesi nervürsüz donatılı betonarme binaların yoğun olduğu Cebrail’de toptan göçme (D4) oranı %68’i aşmıştır.',
    keyMetric: 'D4 Göçme: %68.4 • Enkaz Yüksekliği: 6.2m',
  },
  {
    id: 'wp-3',
    title: 'Cumhuriyet & Taş Köprü Geçişi',
    sectorTag: 'SEKTÖR 3: KRİTİK ALTYAPI VE İSALE',
    center: [36.158, 36.204],
    zoom: 16.0,
    pitch: 58,
    bearing: 110,
    durationMs: 6500,
    narration:
      'Asi üzerindeki tarihi Taş Köprü ve Cumhuriyet Köprüsü yaklaşım rampalarındaki çatlaklar nedeniyle ağır araç trafiğine kapatılmıştır. Altından geçen ana su isale hattı kırıktır.',
    keyMetric: 'Köprü Geçirgenliği: Yaya Açık / Ağır Vasıta Kapalı',
  },
  {
    id: 'wp-4',
    title: 'Antakya Sahra & MKÜ Araştırma Hastanesi',
    sectorTag: 'SEKTÖR 4: AFET SAĞLIK MERKEZİ',
    center: [36.172, 36.225],
    zoom: 15.4,
    pitch: 55,
    bearing: -15,
    durationMs: 7000,
    narration:
      'Ana hastane binalarının tahliyesinin ardından kurulan sahra hastanesi ve helikopter iniş pisti, bölgedeki kritik acil cerrahi ve triyaj operasyonlarını yürütmektedir.',
    keyMetric: 'Triyaj Kapasitesi: 180 Yatak/Gün • Heliped: Aktif',
  },
  {
    id: 'wp-5',
    title: 'Habib-i Neccar Dağı & Tarihi Yamaç Fayı',
    sectorTag: 'SEKTÖR 5: YÜZEY KIRIĞI & KAYA ZEMİN',
    center: [36.168, 36.198],
    zoom: 15.2,
    pitch: 68,
    bearing: 160,
    durationMs: 7500,
    narration:
      'Kireçtaşı anakaya (Vs30 > 800 m/s) üzerinde yer alan Habib-i Neccar yamaçlarında zemin büyütmesi düşüktür; ancak tarihi kagir doku yatay ivme darbeleriyle ağır hasar almıştır.',
    keyMetric: 'Vs30: 820 m/s (ZB Sınıfı) • Fay Yüzey Deformasyonu: 28 cm',
  },
];

interface CinematicTourWidgetProps {
  map: maplibregl.Map | null;
  isOpen: boolean;
  onClose: () => void;
}

export const CinematicTourWidget: React.FC<CinematicTourWidgetProps> = ({
  map,
  isOpen,
  onClose,
}) => {
  const [currentIdx, setCurrentIdx] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(true);
  const timerRef = useRef<number | null>(null);

  const activeWaypoint = TOUR_WAYPOINTS[currentIdx];

  const flyToWaypoint = (idx: number) => {
    if (!map) return;
    const wp = TOUR_WAYPOINTS[idx];
    map.flyTo({
      center: wp.center,
      zoom: wp.zoom,
      pitch: wp.pitch,
      bearing: wp.bearing,
      duration: 3500,
      essential: true,
    });
  };

  useEffect(() => {
    if (!isOpen || !map) return;
    flyToWaypoint(currentIdx);
  }, [isOpen, currentIdx, map]);

  useEffect(() => {
    if (!isOpen || !isPlaying) {
      if (timerRef.current) clearInterval(timerRef.current);
      return;
    }

    const duration = TOUR_WAYPOINTS[currentIdx].durationMs;
    timerRef.current = window.setTimeout(() => {
      setCurrentIdx((prev) => (prev + 1) % TOUR_WAYPOINTS.length);
    }, duration);

    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [isOpen, isPlaying, currentIdx]);

  if (!isOpen) return null;

  return (
    <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 w-full max-w-2xl px-4 pointer-events-auto animate-in slide-in-from-bottom duration-300">
      <div className="bg-slate-950/90 backdrop-blur-xl border border-slate-700/80 rounded-2xl shadow-2xl p-4 text-slate-100 flex flex-col gap-3">
        {/* Header line */}
        <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
          <div className="flex items-center gap-2">
            <div className="p-1.5 rounded-lg bg-sky-500/20 text-sky-400 border border-sky-500/40">
              <Camera className="w-4 h-4 animate-pulse" />
            </div>
            <div>
              <span className="text-[10px] font-mono font-bold text-sky-400 tracking-wider">
                {activeWaypoint.sectorTag}
              </span>
              <h3 className="text-sm font-bold text-white leading-tight">
                {activeWaypoint.title}
              </h3>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <span className="text-xs font-mono text-slate-400 bg-slate-800/80 px-2 py-0.5 rounded-full">
              {currentIdx + 1} / {TOUR_WAYPOINTS.length}
            </span>
            <button
              onClick={() => setIsPlaying(!isPlaying)}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 transition-colors"
              title={isPlaying ? 'Durdur' : 'Oynat'}
            >
              {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            </button>
            <button
              onClick={() => {
                const nextIdx = (currentIdx + 1) % TOUR_WAYPOINTS.length;
                setCurrentIdx(nextIdx);
              }}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 transition-colors"
              title="Sonraki Sektöre Geç"
            >
              <ChevronRight className="w-4 h-4" />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition-colors ml-1"
              title="Kamera Turundan Çık"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Narration caption */}
        <div className="text-xs text-slate-300 leading-relaxed bg-slate-900/60 p-3 rounded-xl border border-slate-800/80">
          <p className="line-clamp-2">{activeWaypoint.narration}</p>
          <div className="text-[11px] font-mono text-amber-400 font-semibold mt-1.5 flex items-center gap-1">
            <Sparkles className="w-3.5 h-3.5" />
            {activeWaypoint.keyMetric}
          </div>
        </div>

        {/* Progress Stepper Indicator */}
        <div className="flex items-center gap-1.5">
          {TOUR_WAYPOINTS.map((wp, idx) => (
            <button
              key={wp.id}
              onClick={() => setCurrentIdx(idx)}
              className={`h-1.5 rounded-full transition-all flex-1 ${
                idx === currentIdx
                  ? 'bg-sky-400 shadow-sm shadow-sky-400/50'
                  : idx < currentIdx
                  ? 'bg-slate-700'
                  : 'bg-slate-850'
              }`}
              title={wp.title}
            />
          ))}
        </div>
      </div>
    </div>
  );
};

