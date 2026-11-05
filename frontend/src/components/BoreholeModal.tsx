import React, { useEffect, useState } from 'react';
import { BoreholeLog } from '../types';
import { fetchBoreholeDetail } from '../services/api';
import {
  X,
  Layers,
  Droplets,
  AlertTriangle,
  FileText,
  Activity,
  CheckCircle2,
  Printer,
} from 'lucide-react';

interface BoreholeModalProps {
  boreholeId: string | null;
  pgaG: number;
  onClose: () => void;
}

export const BoreholeModal: React.FC<BoreholeModalProps> = ({
  boreholeId,
  pgaG,
  onClose,
}) => {
  const [data, setData] = useState<BoreholeLog | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    if (!boreholeId) return;
    setLoading(true);
    fetchBoreholeDetail(boreholeId, pgaG)
      .then((res) => setData(res))
      .catch((err) => console.error('Borehole fetch error:', err))
      .finally(() => setLoading(false));
  }, [boreholeId, pgaG]);

  if (!boreholeId) return null;

  return (
    <div className="modal-overlay">
      <div className="modal-container max-w-4xl max-h-[92vh] overflow-hidden flex flex-col bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl backdrop-blur-xl">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800 bg-slate-950/80">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-teal-500/15 border border-teal-500/30 text-teal-400">
              <Layers className="w-6 h-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-lg font-bold text-white tracking-wide">
                  {data?.name || `Sondaj ${boreholeId}`}
                </h2>
                <span className="text-xs px-2 py-0.5 rounded bg-teal-500/20 text-teal-300 font-mono font-bold border border-teal-500/40">
                  {data?.tbdy_site_class ? `Zemin: ${data.tbdy_site_class}` : 'TBDY-2018'}
                </span>
                {data && data.lpi_score > 5 && (
                  <span className="text-xs px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 font-bold border border-rose-500/40">
                    Sıvılaşma Riski (LPI: {data.lpi_score})
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                {data?.location_desc} • Kot: {data?.elevation_m}m • Derinlik: {data?.total_depth_m}m
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => window.print()}
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700 text-xs font-medium flex items-center gap-1.5 transition-colors"
            >
              <Printer className="w-4 h-4" />
              <span>Yazdır</span>
            </button>
            <button
              onClick={onClose}
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white border border-slate-700 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Content Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {loading || !data ? (
            <div className="h-64 flex items-center justify-center text-slate-400 text-sm">
              <div className="animate-spin w-6 h-6 border-2 border-teal-400 border-t-transparent rounded-full mr-3"></div>
              <span>Jeoteknik Sondaj Logu ve Sıvılaşma Analizi Hesaplanıyor...</span>
            </div>
          ) : (
            <>
              {/* Summary KPIs */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <div className="p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Vs30 Kayma Dalgası Hızı</span>
                  <span className="text-xl font-bold font-mono text-cyan-400">{data.vs30_ms} m/s</span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">Harmonik Ağırlıklı (0-30m)</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Yeraltı Su Seviyesi (YASS)</span>
                  <span className="text-xl font-bold font-mono text-teal-300">{data.groundwater_table_m} m</span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">Yüzeye Çok Yakın (Suya Doygun)</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Iwasaki LPI İndeksi</span>
                  <span className={`text-xl font-bold font-mono ${data.lpi_score > 15 ? 'text-rose-400' : data.lpi_score > 5 ? 'text-amber-400' : 'text-emerald-400'}`}>
                    {data.lpi_score}
                  </span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">{data.lpi_hazard_category}</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Hesaplanan PGA İvmesi</span>
                  <span className="text-xl font-bold font-mono text-amber-300">{pgaG.toFixed(3)} g</span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">TBDY-2018 DD-2 / Senaryo</span>
                </div>
              </div>

              {/* Subsurface Stratigraphy Column & SPT-N / FS_liq Curves */}
              <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
                {/* Stratigraphic Layer Log Table */}
                <div className="md:col-span-6 space-y-3">
                  <h3 className="text-xs font-bold text-slate-300 flex items-center gap-2">
                    <FileText className="w-4 h-4 text-teal-400" />
                    <span>Zemin Tabakalanması ve Litoloji Kolonu</span>
                  </h3>

                  <div className="space-y-2">
                    {data.layers.map((layer, idx) => (
                      <div
                        key={idx}
                        className={`p-3 rounded-lg border text-xs transition-all ${
                          layer.is_liquefiable
                            ? 'bg-rose-950/40 border-rose-500/50 text-rose-200'
                            : 'bg-slate-800/50 border-slate-700/50 text-slate-300'
                        }`}
                      >
                        <div className="flex justify-between items-center mb-1">
                          <span className="font-bold text-white flex items-center gap-1.5">
                            <span className="w-2 h-2 rounded-full bg-teal-400 inline-block"></span>
                            <span>{layer.depth_top_m}m - {layer.depth_bottom_m}m: {layer.soil_type}</span>
                          </span>
                          <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
                            {layer.soil_symbol}
                          </span>
                        </div>
                        <div className="grid grid-cols-3 gap-2 text-[11px] text-slate-400 mt-1">
                          <span>SPT N₆₀: <strong className="text-white font-mono">{layer.spt_n60}</strong></span>
                          <span>Vs: <strong className="text-cyan-300 font-mono">{layer.vs_ms} m/s</strong></span>
                          <span>
                            FS: <strong className={`font-mono font-bold ${layer.fs_liq < 1.0 ? 'text-rose-400' : 'text-emerald-400'}`}>
                              {layer.fs_liq}
                            </strong>
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* SVG Curves: SPT-N60 and FS_liq vs Depth */}
                <div className="md:col-span-6 space-y-3">
                  <div className="flex justify-between items-center">
                    <h3 className="text-xs font-bold text-slate-300 flex items-center gap-2">
                      <Activity className="w-4 h-4 text-cyan-400" />
                      <span>Derinlikle SPT-N₆₀ ve Sıvılaşma Güvenlik Sayısı FS(z)</span>
                    </h3>
                    <div className="flex items-center gap-3 text-[10px]">
                      <span className="flex items-center gap-1 text-cyan-400">
                        <span className="w-2 h-0.5 bg-cyan-400"></span>
                        <span>SPT N₆₀</span>
                      </span>
                      <span className="flex items-center gap-1 text-rose-400">
                        <span className="w-2 h-0.5 bg-rose-400"></span>
                        <span>FS &lt; 1.0 (Tehlike)</span>
                      </span>
                    </div>
                  </div>

                  {/* SVG Chart */}
                  <div className="w-full h-80 bg-slate-950/80 rounded-xl border border-slate-800 p-4 relative">
                    <svg viewBox="0 0 320 260" className="w-full h-full">
                      {/* Grid lines */}
                      <line x1="40" y1="20" x2="40" y2="230" stroke="#334155" strokeWidth="1" />
                      <line x1="40" y1="20" x2="300" y2="20" stroke="#334155" strokeWidth="1" />

                      {/* Depth axis ticks (0 to 30m) */}
                      {[0, 5, 10, 15, 20, 25, 30].map((d) => {
                        const y = 20 + (d / 30) * 210;
                        return (
                          <g key={d}>
                            <line x1="35" y1={y} x2="300" y2={y} stroke="#1e293b" strokeDasharray="2 2" />
                            <text x="30" y={y + 3} textAnchor="end" fill="#64748b" fontSize="8" fontFamily="monospace">
                              -{d}m
                            </text>
                          </g>
                        );
                      })}

                      {/* FS = 1.0 vertical threshold */}
                      {(() => {
                        // FS mapped to x: FS=0 at x=40, FS=1.0 at x=140, FS=2.5 at x=290
                        const xFs1 = 140;
                        return (
                          <g>
                            <line x1={xFs1} y1="20" x2={xFs1} y2="230" stroke="#f43f5e" strokeWidth="1.5" strokeDasharray="3 2" />
                            <text x={xFs1} y="15" textAnchor="middle" fill="#f43f5e" fontSize="8" fontWeight="bold">
                              FS = 1.0
                            </text>
                          </g>
                        );
                      })()}

                      {/* FS Curve path */}
                      <path
                        d={data.layers.reduce((acc, l, idx) => {
                          const midZ = (l.depth_top_m + l.depth_bottom_m) / 2;
                          const y = 20 + (midZ / 30) * 210;
                          const x = 40 + Math.min(2.5, l.fs_liq) * 100;
                          return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
                        }, '')}
                        fill="none"
                        stroke="#f43f5e"
                        strokeWidth="2.5"
                      />

                      {/* SPT-N Curve path */}
                      <path
                        d={data.layers.reduce((acc, l, idx) => {
                          const midZ = (l.depth_top_m + l.depth_bottom_m) / 2;
                          const y = 20 + (midZ / 30) * 210;
                          const x = 40 + (Math.min(50, l.spt_n60) / 50) * 250;
                          return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
                        }, '')}
                        fill="none"
                        stroke="#22d3ee"
                        strokeWidth="2.0"
                        strokeDasharray="4 2"
                      />

                      {/* Water Table Blue Line */}
                      {(() => {
                        const yGwl = 20 + (data.groundwater_table_m / 30) * 210;
                        return (
                          <g>
                            <line x1="40" y1={yGwl} x2="300" y2={yGwl} stroke="#06b6d4" strokeWidth="1.5" strokeDasharray="4 2" />
                            <text x="295" y={yGwl - 4} textAnchor="end" fill="#06b6d4" fontSize="8" fontWeight="bold">
                              YASS: -{data.groundwater_table_m}m
                            </text>
                          </g>
                        );
                      })()}
                    </svg>
                  </div>
                </div>
              </div>

              {/* Geotechnical Recommendation Box */}
              <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700/60 text-xs space-y-2">
                <span className="font-bold text-white flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  <span>Geoteknik Zemin İyileştirme ve Temel Tasarım Raporu:</span>
                </span>
                <p className="text-slate-300 leading-relaxed">
                  Bu sondaj lokasyonunda yüzeyin {data.groundwater_table_m} metre altından itibaren suya doygun gevşek siltli kum tabakaları tespit edilmiştir. 
                  {data.lpi_score > 5
                    ? ' Sıvılaşma güvenlik sayısı FS < 1.0 olup, radye jeneral temel altında derin zemin iyileştirmesi (Jet Grout, Taş Kolon veya Fore Kazık) zorunludur.'
                    : ' Zemin taşıma gücü yeterli olup yüzey oturma riski düşüktür.'}
                </p>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 bg-slate-950/80 border-t border-slate-800 flex justify-between items-center text-xs text-slate-400">
          <span>T.C. Çevre ve Şehircilik Bakanlığı Zemin Etüt Standartları & Eurocode 7 Uyumlu</span>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-white font-medium rounded-lg transition-colors"
          >
            Kapat
          </button>
        </div>
      </div>
    </div>
  );
};
