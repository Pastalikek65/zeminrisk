import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  Compass,
  FileBarChart,
  Home,
  RefreshCw,
  Scale,
  Trash2,
  Waves,
  X,
  Zap,
} from 'lucide-react';
import { ScenarioComparisonItem } from '../types';
import { getScenarioComparisonMatrix } from '../services/api';

interface ScenarioCompareModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectScenario: (scenarioId: string) => void;
  activeRegion?: 'antakya' | 'istanbul';
}

export const ScenarioCompareModal: React.FC<ScenarioCompareModalProps> = ({
  isOpen,
  onClose,
  onSelectScenario,
  activeRegion = 'antakya',
}) => {
  const [comparisons, setComparisons] = useState<ScenarioComparisonItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    if (isOpen) {
      setLoading(true);
      getScenarioComparisonMatrix(activeRegion)
        .then((data) => setComparisons(data.comparisons || []))
        .finally(() => setLoading(false));
    }
  }, [isOpen, activeRegion]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-5xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-400">
              <Scale className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                Çoklu Senaryo Karşılaştırma & Hassasiyet Matrisi
                <span className="text-xs px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40 font-mono">
                  4 Senaryo
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Antakya Havzası için 2023 Deprem Dizisi ve Sentetik Olayların Yan Yana Hasar Analizi
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Comparison Grid */}
        <div className="p-6 overflow-y-auto space-y-6">
          {loading ? (
            <div className="flex flex-col items-center justify-center h-64 text-slate-400 text-xs">
              <RefreshCw className="w-8 h-8 animate-spin text-amber-400 mb-3" />
              Senaryo simülasyon matrisi ve enkaz modelleri hesaplanıyor...
            </div>
          ) : (
            <>
              {/* Columns Grid */}
              <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                {comparisons.map((sc, idx) => {
                  const isTopPga = idx === 0;
                  return (
                    <div
                      key={sc.scenario_id}
                      className={`rounded-2xl border p-4 flex flex-col justify-between transition-all ${
                        isTopPga
                          ? 'bg-rose-950/20 border-rose-800/60 shadow-lg shadow-rose-950/30'
                          : 'bg-slate-850/60 border-slate-800 hover:border-slate-700'
                      }`}
                    >
                      <div>
                        {/* Title & Badge */}
                        <div className="flex items-start justify-between gap-1 mb-2">
                          <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-700">
                            Mw {sc.magnitude.toFixed(1)}
                          </span>
                          <span className="text-[10px] text-slate-400 font-mono">
                            {sc.distance_km} km
                          </span>
                        </div>
                        <h3 className="text-sm font-bold text-white mb-2 leading-tight">
                          {sc.scenario_name}
                        </h3>
                        <p className="text-[11px] text-slate-400 mb-4 line-clamp-2 leading-relaxed">
                          {sc.description}
                        </p>

                        {/* Metric Rows */}
                        <div className="space-y-2.5 text-xs bg-slate-950/50 p-3 rounded-xl border border-slate-800/80 mb-4">
                          <div className="flex items-center justify-between">
                            <span className="text-slate-400 flex items-center gap-1.5">
                              <Zap className="w-3.5 h-3.5 text-amber-400" />
                              Basin PGA
                            </span>
                            <span className="font-bold font-mono text-amber-400">
                              {sc.pga_g.toFixed(2)}g
                            </span>
                          </div>

                          <div className="flex items-center justify-between">
                            <span className="text-slate-400 flex items-center gap-1.5">
                              <Waves className="w-3.5 h-3.5 text-sky-400" />
                              PGV
                            </span>
                            <span className="font-bold font-mono text-sky-400">
                              {sc.pgv_cm_s.toFixed(1)} cm/s
                            </span>
                          </div>

                          <div className="flex items-center justify-between">
                            <span className="text-slate-400 flex items-center gap-1.5">
                              <Building2 className="w-3.5 h-3.5 text-rose-400" />
                              Göçme Oranı
                            </span>
                            <span className="font-bold font-mono text-rose-400">
                              %{sc.collapsed_ratio_pct.toFixed(1)}
                            </span>
                          </div>

                          <div className="flex items-center justify-between">
                            <span className="text-slate-400 flex items-center gap-1.5">
                              <Trash2 className="w-3.5 h-3.5 text-orange-400" />
                              Enkaz Hacmi
                            </span>
                            <span className="font-bold font-mono text-orange-400">
                              {(sc.debris_volume_m3 / 1000).toFixed(0)}k m³
                            </span>
                          </div>

                          <div className="flex items-center justify-between">
                            <span className="text-slate-400 flex items-center gap-1.5">
                              <Home className="w-3.5 h-3.5 text-emerald-400" />
                              Çadır İhtiyacı
                            </span>
                            <span className="font-bold font-mono text-emerald-400">
                              {sc.required_tents_containers.toLocaleString('tr-TR')}
                            </span>
                          </div>
                        </div>
                      </div>

                      {/* Select button */}
                      <button
                        onClick={() => {
                          onSelectScenario(sc.scenario_id);
                          onClose();
                        }}
                        className={`w-full py-2 rounded-xl text-xs font-bold flex items-center justify-center gap-1.5 transition-all shadow-md ${
                          isTopPga
                            ? 'bg-rose-600 hover:bg-rose-500 text-white shadow-rose-950/50'
                            : 'bg-slate-800 hover:bg-slate-700 text-slate-200 hover:text-white border border-slate-700'
                        }`}
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>Haritada Yükle</span>
                      </button>
                    </div>
                  );
                })}
              </div>

              {/* Comparative Sensitivity Bar Chart Table */}
              <div className="bg-slate-950/60 border border-slate-800 rounded-2xl p-5 space-y-4">
                <h4 className="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-2">
                  <FileBarChart className="w-4 h-4 text-sky-400" />
                  Göreli Şiddet & Hasar Dağılım Kıyaslaması
                </h4>

                <div className="space-y-3">
                  {comparisons.map((sc) => {
                    const pgaPct = Math.min(100, (sc.pga_g / 1.1) * 100);
                    return (
                      <div key={sc.scenario_id} className="space-y-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-slate-300 font-medium">{sc.scenario_name}</span>
                          <span className="font-mono text-slate-400 text-[11px]">
                            {sc.pga_g.toFixed(2)}g PGA • %{sc.collapsed_ratio_pct.toFixed(1)} Göçme
                          </span>
                        </div>
                        <div className="w-full h-2.5 bg-slate-800 rounded-full overflow-hidden flex">
                          <div
                            className="h-full bg-gradient-to-r from-amber-500 to-rose-500 rounded-full transition-all duration-500"
                            style={{ width: `${pgaPct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span className="flex items-center gap-1.5">
            <Compass className="w-3.5 h-3.5 text-slate-500" />
            Tüm analizler TBDY-2018 ve Akkar et al. (2014) ASB14 GMPE ile doğrulanmıştır.
          </span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold transition-colors"
          >
            Kapat
          </button>
        </div>
      </div>
    </div>
  );
};

