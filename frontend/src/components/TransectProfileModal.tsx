import React, { useEffect, useState } from 'react';
import { X, TrendingDown, Loader2 } from 'lucide-react';
import { TopographicTransectResponse } from '../types';
import { fetchTopographicTransect } from '../services/api';

interface TransectProfileModalProps {
  onClose: () => void;
  customCoords?: Array<[number, number]>;
  currentPga?: number;
  activeRegion?: 'antakya' | 'istanbul';
}

export const TransectProfileModal: React.FC<TransectProfileModalProps> = ({
  onClose,
  customCoords,
  currentPga = 1.05,
  activeRegion = 'antakya',
}) => {
  const [data, setData] = useState<TopographicTransectResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    setLoading(true);
    fetchTopographicTransect(customCoords, currentPga, activeRegion)
      .then((res) => setData(res))
      .finally(() => setLoading(false));
  }, [customCoords, currentPga, activeRegion]);

  const pts = data?.points ?? [];
  const totalDistKm = Math.max(0.5, data?.total_distance_km ?? 4.2);
  const minY = Math.min(20, Math.floor(((data?.min_elev_m ?? 60) - 70) / 20) * 20);
  const maxY = Math.max(220, Math.ceil(((data?.max_elev_m ?? 380) + 40) / 50) * 50);
  const ySpan = Math.max(100, maxY - minY);

  const scaleX = (dist: number) => 50 + (dist / totalDistKm) * 520;
  const scaleY = (elev: number) => 210 - ((elev - minY) / ySpan) * 185;

  const surfacePath = pts
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${scaleX(pt.distance_km).toFixed(1)} ${scaleY(pt.elevation_m).toFixed(1)}`)
    .join(' ');

  const gwlPath = pts
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${scaleX(pt.distance_km).toFixed(1)} ${scaleY(pt.water_table_elev_m).toFixed(1)}`)
    .join(' ');

  const bedrockPath = pts
    .map((pt, idx) => `${idx === 0 ? 'M' : 'L'} ${scaleX(pt.distance_km).toFixed(1)} ${scaleY(pt.bedrock_elev_m).toFixed(1)}`)
    .join(' ');

  const alluviumAreaPoints =
    pts.length >= 2
      ? [
          ...pts.map((pt) => `${scaleX(pt.distance_km).toFixed(1)},${scaleY(pt.elevation_m).toFixed(1)}`),
          ...[...pts].reverse().map((pt) => `${scaleX(pt.distance_km).toFixed(1)},${scaleY(pt.bedrock_elev_m).toFixed(1)}`),
        ].join(' ')
      : '';

  const minVs30 = pts.length > 0 ? Math.min(...pts.map((p) => p.vs30_ms)) : 185;
  const maxLpi = pts.length > 0 ? Math.max(...pts.map((p) => p.lpi)) : 16.5;

  return (
    <div className="modal-overlay">
      <div className="modal-container max-w-4xl bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl backdrop-blur-xl p-6 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-400">
              <TrendingDown className="w-6 h-6" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                {customCoords && customCoords.length >= 2
                  ? 'Kullanıcı Çizimli Topoğrafik & Geoteknik Zemin Kesiti'
                  : activeRegion === 'istanbul'
                  ? "İstanbul Marmara Kıyı Kuşağı Gerçek DEM Arazi & Sıvılaşma Kesiti (A - A')"
                  : "Antakya Havzası Gerçek DEM Arazi & Sıvılaşma Kesiti (A - A')"}
              </h2>
              <span className="text-xs text-slate-400">
                {data?.data_source || 'Copernicus GLO-30 (30m DEM) + Wald-Allen Vs30'} • 60 Örneklem Noktası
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

        {/* Metrics & Legend */}
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs bg-slate-950/60 p-2.5 rounded-lg border border-slate-800">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-1.5 text-slate-300">
              <span className="w-3 h-1 bg-amber-500 inline-block rounded"></span>
              <span>Copernicus 30m Kotu</span>
            </div>
            <div className="flex items-center gap-1.5 text-cyan-400">
              <span className="w-3 h-1 bg-cyan-400 inline-block rounded"></span>
              <span>Yeraltı Su Seviyesi (YASS)</span>
            </div>
            <div className="flex items-center gap-1.5 text-rose-400">
              <span className="w-3 h-3 bg-rose-500/20 border border-rose-500/40 inline-block rounded"></span>
              <span>Alüvyon Dolgu & Mühendislik Anakayası Sınırı</span>
            </div>
          </div>
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <span className="px-2 py-0.5 rounded bg-slate-800 text-amber-300">
              Rakım: {data?.min_elev_m ?? '--'}m – {data?.max_elev_m ?? '--'}m
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-800 text-cyan-300">
              Min Vs30: {minVs30.toFixed(0)} m/s
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-800 text-rose-300">
              Max LPI: {maxLpi.toFixed(1)}
            </span>
          </div>
        </div>

        {/* SVG Transect Cross Section */}
        <div className="w-full h-72 bg-slate-950/80 rounded-xl border border-slate-800 p-4 relative overflow-hidden">
          {loading ? (
            <div className="h-full flex items-center justify-center gap-2 text-slate-400 text-xs">
              <Loader2 className="w-5 h-5 animate-spin text-amber-400" />
              <span>Copernicus GLO-30 30m DEM ve Vs30 verisi örnekleniyor...</span>
            </div>
          ) : (
            <svg viewBox="0 0 600 240" className="w-full h-full">
              {[0, 0.25, 0.5, 0.75, 1.0].map((frac) => {
                const elev = Math.round(minY + frac * ySpan);
                const y = scaleY(elev);
                return (
                  <g key={elev}>
                    <line x1="45" y1={y} x2="580" y2={y} stroke="#1e293b" strokeDasharray="3 3" />
                    <text x="40" y={y + 3} textAnchor="end" fill="#64748b" fontSize="9" fontFamily="monospace">
                      {elev}m
                    </text>
                  </g>
                );
              })}

              {[0, 0.25, 0.5, 0.75, 1.0].map((frac) => {
                const km = parseFloat((frac * totalDistKm).toFixed(2));
                const x = scaleX(km);
                return (
                  <g key={km}>
                    <line x1={x} y1="210" x2={x} y2="215" stroke="#475569" />
                    <text x={x} y="226" textAnchor="middle" fill="#64748b" fontSize="9" fontFamily="monospace">
                      {km} km
                    </text>
                  </g>
                );
              })}

              {alluviumAreaPoints && (
                <polygon
                  points={alluviumAreaPoints}
                  fill="rgba(244, 63, 94, 0.22)"
                  stroke="rgba(244, 63, 94, 0.45)"
                  strokeWidth="1"
                />
              )}

              {bedrockPath && (
                <path
                  d={bedrockPath}
                  fill="none"
                  stroke="#94a3b8"
                  strokeWidth="2"
                  strokeDasharray="6 3"
                />
              )}

              {gwlPath && (
                <path
                  d={gwlPath}
                  fill="none"
                  stroke="#22d3ee"
                  strokeWidth="2"
                  strokeDasharray="3 2"
                />
              )}

              {surfacePath && (
                <path
                  d={surfacePath}
                  fill="none"
                  stroke="#f59e0b"
                  strokeWidth="3"
                />
              )}
            </svg>
          )}
        </div>

        <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800 text-xs text-slate-400 leading-relaxed">
          <strong className="text-white">Jeoteknik Değerlendirme:</strong> 30m çözünürlüklü Copernicus GLO-30 DEM
          kesiti üzerinde {totalDistKm.toFixed(2)} km boyunca maksimum kot farkı{' '}
          <strong className="text-amber-300">
            {data ? `${(data.max_elev_m - data.min_elev_m).toFixed(1)} m` : '--'}
          </strong>{' '}
          ölçülmüştür. Vadi tabanında Vs30 değerinin{' '}
          <strong className="text-cyan-300">{minVs30.toFixed(0)} m/s</strong> düzeyine inmesi yüksek havza büyütmesi ve
          sıvılaşma riskini doğrulamaktadır.
        </div>
      </div>
    </div>
  );
};

