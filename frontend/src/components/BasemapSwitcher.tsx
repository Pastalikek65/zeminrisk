import React from 'react';
import { Satellite, Globe, Mountain, Moon, ShieldOff } from 'lucide-react';
import type { BasemapMode } from '../services/basemaps';

interface BasemapSwitcherProps {
  currentMode: BasemapMode;
  onModeChange: (mode: BasemapMode) => void;
}

export const BasemapSwitcher: React.FC<BasemapSwitcherProps> = ({
  currentMode,
  onModeChange,
}) => {
  const options: { id: BasemapMode; label: string; icon: React.ReactNode; tooltip: string }[] = [
    {
      id: 'hybrid',
      label: 'Uydu + Sokak',
      icon: <Globe className="w-3.5 h-3.5" />,
      tooltip: 'Yüksek Çözünürlüklü Uydu + Yol & Yer İsimleri (Maxar / Esri)',
    },
    {
      id: 'satellite',
      label: 'Saf Uydu',
      icon: <Satellite className="w-3.5 h-3.5" />,
      tooltip: 'Saf Yörünge Uydu Fotoğrafı (Labelsiz)',
    },
    {
      id: 'topo',
      label: 'Topografik',
      icon: <Mountain className="w-3.5 h-3.5" />,
      tooltip: 'Sayısal Yükseklik & Eşyükselti Konturları',
    },
    {
      id: 'dark',
      label: 'Karanlık',
      icon: <Moon className="w-3.5 h-3.5" />,
      tooltip: 'Tektanik & Sismik Karanlık Analitik Mod',
    },
    {
      id: 'offline',
      label: 'Çevrimdışı',
      icon: <ShieldOff className="w-3.5 h-3.5" />,
      tooltip: 'Sıfır-İnternet Saha Altlığı (Tauri / Yerel MVT Vektör Modu)',
    },
  ];

  return (
    <div className="flex items-center gap-1 bg-slate-900/90 backdrop-blur-md border border-slate-700/80 rounded-xl p-1 shadow-2xl">
      <span className="text-[11px] font-semibold text-slate-400 px-2 flex items-center gap-1 select-none">
        <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
        Harita:
      </span>
      {options.map((opt) => {
        const isActive = currentMode === opt.id;
        return (
          <button
            key={opt.id}
            onClick={() => onModeChange(opt.id)}
            title={opt.tooltip}
            className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-all duration-200 ${
              isActive
                ? 'bg-blue-600 text-white shadow-lg shadow-blue-500/30 font-semibold'
                : 'text-slate-300 hover:text-white hover:bg-slate-800/80'
            }`}
          >
            {opt.icon}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
};

