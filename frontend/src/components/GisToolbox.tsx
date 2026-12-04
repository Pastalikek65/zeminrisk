import React, { useState } from 'react';
import {
  Ruler,
  Maximize2,
  TrendingDown,
  Trash2,
  X,
  Activity,
  Play,
} from 'lucide-react';

export type GisToolMode = 'none' | 'distance' | 'area' | 'transect' | 'fault';

interface GisToolboxProps {
  activeTool: GisToolMode;
  onSelectTool: (tool: GisToolMode) => void;
  measurementResult: string | null;
  onClear: () => void;
  onOpenTransectModal?: () => void;
  onSimulateCustomFault?: () => void;
  faultVertexCount?: number;
}

export const GisToolbox: React.FC<GisToolboxProps> = ({
  activeTool,
  onSelectTool,
  measurementResult,
  onClear,
  onOpenTransectModal,
  onSimulateCustomFault,
  faultVertexCount = 0,
}) => {
  const [isOpen, setIsOpen] = useState<boolean>(true);

  if (!isOpen) {
    return (
      <button
        onClick={() => setIsOpen(true)}
        className="p-2.5 rounded-xl bg-slate-900/90 border border-slate-700/80 text-cyan-400 hover:text-white shadow-xl backdrop-blur-md transition-all flex items-center gap-2 text-xs font-semibold"
      >
        <Ruler className="w-4 h-4" />
        <span>CBS Ölçüm Araçları</span>
      </button>
    );
  }

  return (
    <div className="p-3 rounded-2xl bg-slate-900/95 border border-slate-700/80 shadow-2xl backdrop-blur-xl text-xs space-y-3 w-72">
      <div className="flex items-center justify-between border-b border-slate-800 pb-2">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-cyan-500/10 text-cyan-400">
            <Ruler className="w-4 h-4" />
          </div>
          <span className="font-bold text-white text-xs">CBS Mekânsal Analiz & Ölçüm</span>
        </div>
        <button
          onClick={() => {
            onSelectTool('none');
            setIsOpen(false);
          }}
          className="text-slate-400 hover:text-white p-1"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Tool Buttons */}
      <div className="grid grid-cols-2 gap-1.5">
        <button
          onClick={() => onSelectTool(activeTool === 'distance' ? 'none' : 'distance')}
          className={`p-2 rounded-lg flex flex-col items-center gap-1 text-[10px] font-medium transition-all ${
            activeTool === 'distance'
              ? 'bg-cyan-500 text-white font-bold shadow-md shadow-cyan-500/30'
              : 'bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white'
          }`}
        >
          <Ruler className="w-4 h-4" />
          <span>Mesafe</span>
        </button>

        <button
          onClick={() => onSelectTool(activeTool === 'area' ? 'none' : 'area')}
          className={`p-2 rounded-lg flex flex-col items-center gap-1 text-[10px] font-medium transition-all ${
            activeTool === 'area'
              ? 'bg-cyan-500 text-white font-bold shadow-md shadow-cyan-500/30'
              : 'bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white'
          }`}
        >
          <Maximize2 className="w-4 h-4" />
          <span>Alan</span>
        </button>

        <button
          onClick={() => {
            if (onOpenTransectModal) onOpenTransectModal();
          }}
          className="p-2 rounded-lg flex flex-col items-center gap-1 text-[10px] font-medium bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white transition-all"
        >
          <TrendingDown className="w-4 h-4 text-amber-400" />
          <span>Zemin Kesiti</span>
        </button>

        <button
          onClick={() => onSelectTool(activeTool === 'fault' ? 'none' : 'fault')}
          className={`p-2 rounded-lg flex flex-col items-center gap-1 text-[10px] font-medium transition-all ${
            activeTool === 'fault'
              ? 'bg-rose-500 text-white font-bold shadow-md shadow-rose-500/30'
              : 'bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white'
          }`}
        >
          <Activity className="w-4 h-4 text-rose-400" />
          <span>Fay Çiz</span>
        </button>
      </div>

      {/* Real-time Result or Instructions */}
      <div className="p-2.5 rounded-lg bg-slate-950/70 border border-slate-800 text-[11px] leading-relaxed space-y-2">
        {activeTool === 'distance' && !measurementResult && (
          <span className="text-slate-400">
            Haritada <strong className="text-cyan-300">2 veya daha fazla noktaya</strong> tıklayarak güzergah mesafesini ölçün.
          </span>
        )}
        {activeTool === 'area' && !measurementResult && (
          <span className="text-slate-400">
            Haritada <strong className="text-cyan-300">en az 3 köşe noktasına</strong> tıklayarak sıvılaşma veya tampon parsel alanını ölçün.
          </span>
        )}
        {activeTool === 'fault' && (
          <div className="space-y-2">
            <span className="text-slate-400 block">
              Haritada <strong className="text-rose-300">2 veya daha fazla kırılma noktası</strong> seçerek özel fay izi çizin ({faultVertexCount} nokta).
            </span>
            {faultVertexCount >= 2 && onSimulateCustomFault && (
              <button
                onClick={onSimulateCustomFault}
                className="w-full py-1.5 px-2.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-bold flex items-center justify-center gap-1.5 transition-colors"
              >
                <Play className="w-3.5 h-3.5" />
                Fay İziyle Simüle Et
              </button>
            )}
          </div>
        )}
        {measurementResult && (
          <div className="flex items-center justify-between">
            <div>
              <span className="text-slate-400 text-[10px] block">Hesaplanan Değer:</span>
              <span className="text-sm font-bold font-mono text-cyan-400">{measurementResult}</span>
            </div>
            <button
              onClick={onClear}
              title="Ölçümü Temizle"
              className="p-1.5 rounded-md bg-slate-800 hover:bg-rose-900/50 text-slate-400 hover:text-rose-300 transition-colors"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
        {activeTool === 'none' && (
          <span className="text-slate-400">
            Mesafe, alan veya özel fay kırılma hattı için yukarıdan bir araç seçin.
          </span>
        )}
      </div>
    </div>
  );
};

