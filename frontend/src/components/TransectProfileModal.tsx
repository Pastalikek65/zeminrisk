import React from 'react';
import { X, TrendingDown, Layers, Droplets, Mountain } from 'lucide-react';

interface TransectProfileModalProps {
  onClose: () => void;
}

export const TransectProfileModal: React.FC<TransectProfileModalProps> = ({ onClose }) => {
  // Antakya East-West Cross Section Data Points: [distKm, surfaceElevationM, waterTableM, bedrockDepthM]
  const transectPoints = [
    { dist: 0.0, elev: 380, gwl: 360, bedrock: 340, name: 'Habib-i Neccar Dağı' },
    { dist: 0.6, elev: 220, gwl: 205, bedrock: 175, name: 'Tarihi Yamaç' },
    { dist: 1.2, elev: 120, gwl: 110, bedrock: 65, name: 'Kurtuluş Caddesi' },
    { dist: 1.8, elev: 85, gwl: 83.5, bedrock: 15, name: 'Asi Nehri Taşkın Ovası' },
    { dist: 2.2, elev: 83, gwl: 81.8, bedrock: 10, name: 'Cumhuriyet Meydanı' },
    { dist: 2.8, elev: 88, gwl: 86.0, bedrock: 22, name: 'Cebrail & Odabaşı' },
    { dist: 3.5, elev: 140, gwl: 130, bedrock: 95, name: 'Batı Yamaçları' },
    { dist: 4.2, elev: 260, gwl: 242, bedrock: 215, name: 'Çekmece Sırtları' },
  ];

  return (
    <div className="modal-overlay">
      <div className="modal-container max-w-4xl bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl backdrop-blur-xl p-6 space-y-5">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-400">
              <TrendingDown className="w-6 h-6" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                Antakya Havzası Jeolojik & Topoğrafik Arazi Kesiti (A - A' Transekte)
              </h2>
              <span className="text-xs text-slate-400">
                Habib-i Neccar Dağı (Doğu) ➔ Asi Nehri Yatağı ➔ Çekmece Sırtları (Batı)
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

        {/* Legend */}
        <div className="flex items-center gap-4 text-xs bg-slate-950/60 p-2.5 rounded-lg border border-slate-800">
          <div className="flex items-center gap-1.5 text-slate-300">
            <span className="w-3 h-1 bg-amber-500 inline-block rounded"></span>
            <span>Yeryüzü Kotu (Topoğrafya)</span>
          </div>
          <div className="flex items-center gap-1.5 text-cyan-400">
            <span className="w-3 h-1 bg-cyan-400 inline-block rounded"></span>
            <span>Yeraltı Su Seviyesi (YASS)</span>
          </div>
          <div className="flex items-center gap-1.5 text-rose-400">
            <span className="w-3 h-3 bg-rose-500/20 border border-rose-500/40 inline-block rounded"></span>
            <span>Sıvılaşabilir Asi Alüvyon Tabakası (LPI &gt; 15)</span>
          </div>
        </div>

        {/* SVG Transect Cross Section */}
        <div className="w-full h-72 bg-slate-950/80 rounded-xl border border-slate-800 p-4 relative overflow-hidden">
          <svg viewBox="0 0 600 240" className="w-full h-full">
            {/* Horizontal elevation grid */}
            {[0, 100, 200, 300, 400].map((elev) => {
              const y = 210 - (elev / 420) * 190;
              return (
                <g key={elev}>
                  <line x1="45" y1={y} x2="580" y2={y} stroke="#1e293b" strokeDasharray="3 3" />
                  <text x="40" y={y + 3} textAnchor="end" fill="#64748b" fontSize="9" fontFamily="monospace">
                    {elev}m
                  </text>
                </g>
              );
            })}

            {/* Distance labels */}
            {[0, 1, 2, 3, 4].map((km) => {
              const x = 50 + (km / 4.2) * 520;
              return (
                <g key={km}>
                  <line x1={x} y1="210" x2={x} y2="215" stroke="#475569" />
                  <text x={x} y="226" textAnchor="middle" fill="#64748b" fontSize="9" fontFamily="monospace">
                    {km} km
                  </text>
                </g>
              );
            })}

            {/* Liquefaction Alluvium Area Fill */}
            <polygon
              points={`
                ${50 + (1.2 / 4.2) * 520},${210 - (120 / 420) * 190}
                ${50 + (1.8 / 4.2) * 520},${210 - (85 / 420) * 190}
                ${50 + (2.2 / 4.2) * 520},${210 - (83 / 420) * 190}
                ${50 + (2.8 / 4.2) * 520},${210 - (88 / 420) * 190}
                ${50 + (2.8 / 4.2) * 520},${210 - (22 / 420) * 190}
                ${50 + (2.2 / 4.2) * 520},${210 - (10 / 420) * 190}
                ${50 + (1.8 / 4.2) * 520},${210 - (15 / 420) * 190}
                ${50 + (1.2 / 4.2) * 520},${210 - (65 / 420) * 190}
              `}
              fill="rgba(244, 63, 94, 0.25)"
              stroke="rgba(244, 63, 94, 0.6)"
              strokeWidth="1.5"
            />

            {/* Surface Line */}
            <path
              d={transectPoints.reduce((acc, pt, idx) => {
                const x = 50 + (pt.dist / 4.2) * 520;
                const y = 210 - (pt.elev / 420) * 190;
                return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
              }, '')}
              fill="none"
              stroke="#f59e0b"
              strokeWidth="3"
            />

            {/* Water Table Line */}
            <path
              d={transectPoints.reduce((acc, pt, idx) => {
                const x = 50 + (pt.dist / 4.2) * 520;
                const y = 210 - (pt.gwl / 420) * 190;
                return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
              }, '')}
              fill="none"
              stroke="#22d3ee"
              strokeWidth="2"
              strokeDasharray="4 3"
            />

            {/* Landmark text flags */}
            {transectPoints.map((pt) => {
              const x = 50 + (pt.dist / 4.2) * 520;
              const y = 210 - (pt.elev / 420) * 190;
              return (
                <g key={pt.dist}>
                  <circle cx={x} cy={y} r="3.5" fill="#f59e0b" />
                  <text
                    x={x}
                    y={y - 8}
                    textAnchor="middle"
                    fill="#e2e8f0"
                    fontSize="8.5"
                    fontWeight="bold"
                  >
                    {pt.name}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800 text-xs text-slate-400 leading-relaxed">
          <strong className="text-white">Jeoteknik Değerlendirme:</strong> Asi Nehri yatağındaki killi-kumlu taşkın alüvyon tabakası yaklaşık 70 metre kalınlığa ulaşmakta ve yeraltı su seviyesi yüzeye 1.2 metreye kadar yaklaşmaktadır. Bu durum 6 Şubat depreminde sıvılaşma kaynaklı zemin göçmelerine (lateral spreading) ve binalarda bodrum kat batmalarına neden olmuştur.
        </div>
      </div>
    </div>
  );
};

