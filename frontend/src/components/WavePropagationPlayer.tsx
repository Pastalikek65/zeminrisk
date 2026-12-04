import React, { useEffect, useState, useRef } from 'react';
import { WavePropagationState } from '../types';
import { fetchWavePropagationState } from '../services/api';
import {
  Play,
  Pause,
  RotateCcw,
  Zap,
  Radio,
  Activity,
  Layers,
  FastForward,
} from 'lucide-react';

interface WavePropagationPlayerProps {
  pgaG: number;
  epicenter: [number, number];
  activeRegion?: 'antakya' | 'istanbul';
  onWaveStateUpdate?: (state: WavePropagationState) => void;
  onClose?: () => void;
}

export const WavePropagationPlayer: React.FC<WavePropagationPlayerProps> = ({
  pgaG,
  epicenter,
  activeRegion = 'antakya',
  onWaveStateUpdate,
  onClose,
}) => {
  const [isPlaying, setIsPlaying] = useState<boolean>(true);
  const [currentTimeSec, setCurrentTimeSec] = useState<number>(0.0);
  const [playbackSpeed, setPlaybackSpeed] = useState<number>(1.0);
  const [waveState, setWaveState] = useState<WavePropagationState | null>(null);

  const requestRef = useRef<number | null>(null);
  const lastTimeRef = useRef<number | null>(null);

  // Poll or compute wave state at current time
  useEffect(() => {
    fetchWavePropagationState(currentTimeSec, pgaG, epicenter, activeRegion)
      .then((state) => {
        setWaveState(state);
        if (onWaveStateUpdate) {
          onWaveStateUpdate(state);
        }
      })
      .catch((err) => console.error('Wavefront state fetch error:', err));
  }, [currentTimeSec, pgaG, epicenter, activeRegion, onWaveStateUpdate]);

  // Animation Loop
  useEffect(() => {
    if (!isPlaying) {
      if (requestRef.current) cancelAnimationFrame(requestRef.current);
      lastTimeRef.current = null;
      return;
    }

    const animate = (timestamp: number) => {
      if (lastTimeRef.current !== null) {
        const deltaSec = (timestamp - lastTimeRef.current) / 1000.0;
        setCurrentTimeSec((prev) => {
          const next = prev + deltaSec * playbackSpeed;
          if (next >= 90.0) {
            setIsPlaying(false);
            return 90.0;
          }
          return next;
        });
      }
      lastTimeRef.current = timestamp;
      requestRef.current = requestRef.current = requestAnimationFrame(animate);
    };

    requestRef.current = requestAnimationFrame(animate);

    return () => {
      if (requestRef.current) cancelAnimationFrame(requestRef.current);
    };
  }, [isPlaying, playbackSpeed]);

  const handleReset = () => {
    setIsPlaying(false);
    setCurrentTimeSec(0.0);
  };

  // Phase classification
  let phaseLabel = 'Deprem Öncesi Durum';
  let phaseBadgeColor = 'bg-slate-700 text-slate-300';
  if (currentTimeSec < 24.0) {
    phaseLabel = 'P-Dalgası Yayılıyor (Erken Uyarı Eşiği)';
    phaseBadgeColor = 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40';
  } else if (currentTimeSec < 41.0) {
    phaseLabel = 'P-Dalgası Antakya\'da (Öncü Sarsıntı)';
    phaseBadgeColor = 'bg-amber-500/20 text-amber-300 border border-amber-500/40';
  } else if (currentTimeSec < 55.0) {
    phaseLabel = 'S-Dalgası & Yıkıcı İvme Darbesi (Maksimum Hasar)';
    phaseBadgeColor = 'bg-rose-500/30 text-rose-300 border border-rose-500/60 animate-pulse';
  } else {
    phaseLabel = 'Yüzey Dalgaları & Rezonans Kodası';
    phaseBadgeColor = 'bg-purple-500/20 text-purple-300 border border-purple-500/40';
  }

  return (
    <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 w-11/12 max-w-4xl bg-slate-900/95 border border-slate-700/80 rounded-2xl shadow-2xl backdrop-blur-xl p-4 flex flex-col gap-3">
      {/* Top status bar */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-1.5 rounded-lg bg-rose-500/15 border border-rose-500/30 text-rose-400">
            <Radio className="w-4 h-4 animate-pulse" />
          </div>
          <div>
            <span className="text-xs font-bold text-white tracking-wide">
              4D Sismik Dalga Yayılımı & Canlı Sismogram Simülatörü
            </span>
            <span className="text-[10px] text-slate-400 block">
              Pazarcık Fayı ➔ Antakya Asi Havzası (Kırılma Hızı Vr = 2.8 km/s)
            </span>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className={`px-2.5 py-1 rounded-md text-[11px] font-bold ${phaseBadgeColor}`}>
            {phaseLabel}
          </span>
          {onClose && (
            <button
              onClick={onClose}
              className="text-slate-400 hover:text-white text-xs px-2 py-1 rounded bg-slate-800"
            >
              Gizle
            </button>
          )}
        </div>
      </div>

      {/* Middle row: Oscilloscope Seismogram HUD + Live KPIs */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-center">
        {/* Oscilloscope Canvas / SVG */}
        <div className="md:col-span-8 h-16 bg-slate-950/90 rounded-xl border border-slate-800/80 p-2 relative overflow-hidden flex items-center">
          <svg viewBox="0 0 400 50" className="w-full h-full">
            {/* Center zero line */}
            <line x1="0" y1="25" x2="400" y2="25" stroke="#1e293b" strokeDasharray="3 3" />

            {/* Time vertical indicator line */}
            {(() => {
              const xIndicator = (currentTimeSec / 90.0) * 400;
              return (
                <line
                  x1={xIndicator}
                  y1="0"
                  x2={xIndicator}
                  y2="50"
                  stroke="#f43f5e"
                  strokeWidth="1.5"
                />
              );
            })()}

            {/* Seismic Accelerogram Trace */}
            {waveState && (
              <path
                d={waveState.waveform_trace.reduce((acc, pt, idx) => {
                  const x = (pt.time_sec / 90.0) * 400;
                  // Max accel ~1200 Gal mapped to 50px height
                  const y = 25 - (pt.accel_gal / 1200.0) * 23;
                  return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
                }, '')}
                fill="none"
                stroke="#22d3ee"
                strokeWidth="1.5"
              />
            )}
          </svg>

          {/* Current reading float tag */}
          <div className="absolute right-3 top-1 text-[10px] font-mono text-cyan-400 font-bold bg-slate-900/80 px-2 py-0.5 rounded border border-slate-700/60">
            {waveState ? `${Math.abs(waveState.instantaneous_station_accel_gal).toFixed(0)} Gal` : '0 Gal'}
          </div>
        </div>

        {/* Live Kinematic Numbers */}
        <div className="md:col-span-4 grid grid-cols-2 gap-2 text-xs">
          <div className="p-2 rounded-lg bg-slate-800/70 border border-slate-700/50">
            <span className="text-[10px] text-slate-400 block">Kırılma Mesafesi</span>
            <span className="text-sm font-bold font-mono text-amber-300">
              {waveState?.rupture_length_km || 0} km
            </span>
          </div>
          <div className="p-2 rounded-lg bg-slate-800/70 border border-slate-700/50">
            <span className="text-[10px] text-slate-400 block">Zemin Hızı (PGV)</span>
            <span className="text-sm font-bold font-mono text-rose-400">
              {waveState ? `${Math.abs(waveState.instantaneous_station_velocity_cms).toFixed(1)} cm/s` : '0 cm/s'}
            </span>
          </div>
        </div>
      </div>

      {/* Bottom controls & Scrubber slider */}
      <div className="flex items-center gap-3 pt-1">
        {/* Play / Pause button */}
        <button
          onClick={() => setIsPlaying(!isPlaying)}
          className={`p-2 rounded-xl flex items-center justify-center transition-all ${
            isPlaying
              ? 'bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold shadow-lg shadow-amber-500/20'
              : 'bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold shadow-lg shadow-cyan-500/20'
          }`}
          title={isPlaying ? 'Durdur' : 'Oynat'}
        >
          {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4 ml-0.5" />}
        </button>

        {/* Reset / Rewind */}
        <button
          onClick={handleReset}
          className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700 transition-colors"
          title="Başa Sar (t=0s)"
        >
          <RotateCcw className="w-4 h-4" />
        </button>

        {/* Speed Toggle (1x, 2x) */}
        <button
          onClick={() => setPlaybackSpeed((s) => (s === 1.0 ? 2.0 : 1.0))}
          className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-mono font-bold border border-slate-700 flex items-center gap-1"
        >
          <FastForward className="w-3.5 h-3.5 text-cyan-400" />
          <span>{playbackSpeed}x</span>
        </button>

        {/* Scrubber Range Slider */}
        <input
          type="range"
          min="0"
          max="90"
          step="0.5"
          value={currentTimeSec}
          onChange={(e) => {
            setIsPlaying(false);
            setCurrentTimeSec(parseFloat(e.target.value));
          }}
          className="flex-1 h-2 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-cyan-400"
        />

        {/* Time display */}
        <span className="text-xs font-mono font-bold text-white shrink-0 bg-slate-800/80 px-2.5 py-1 rounded-md border border-slate-700">
          {currentTimeSec.toFixed(1)}s / 90s
        </span>
      </div>
    </div>
  );
};
