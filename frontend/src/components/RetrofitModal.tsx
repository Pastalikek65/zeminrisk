import React, { useEffect, useState } from 'react';
import {
  Building2,
  CheckCircle,
  Coins,
  DollarSign,
  Heart,
  Percent,
  RefreshCw,
  Scale,
  Shield,
  Sparkles,
  TrendingDown,
  TrendingUp,
  Wrench,
  X,
} from 'lucide-react';
import {
  BuildingRetrofitAnalysisData,
  PortfolioMitigationResponse,
  RetrofitStrategyData,
} from '../types';
import {
  evaluateBuildingRetrofit,
  getRetrofitPortfolio,
  getRetrofitStrategies,
} from '../services/api';

interface RetrofitModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
}

export const RetrofitModal: React.FC<RetrofitModalProps> = ({
  isOpen,
  onClose,
  currentPga,
}) => {
  const [strategies, setStrategies] = useState<RetrofitStrategyData[]>([]);
  const [selectedStrategyId, setSelectedStrategyId] = useState<string>('STEEL_BRACING');
  const [activeTab, setActiveTab] = useState<'single' | 'portfolio'>('single');
  const [loading, setLoading] = useState<boolean>(false);

  // Single building inputs
  const [floors, setFloors] = useState<number>(6);
  const [areaM2, setAreaM2] = useState<number>(1400);
  const [analysis, setAnalysis] = useState<BuildingRetrofitAnalysisData | null>(null);

  // Portfolio data
  const [portfolio, setPortfolio] = useState<PortfolioMitigationResponse | null>(null);

  useEffect(() => {
    if (isOpen) {
      getRetrofitStrategies().then((data) => {
        setStrategies(data);
        if (data.length > 0 && !selectedStrategyId) {
          setSelectedStrategyId(data[0].strategy_id);
        }
      });
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);

    if (activeTab === 'single') {
      evaluateBuildingRetrofit({
        building_id: 'BLD-ANTAKYA-SAMPLE',
        typology: 'RC_Frame',
        floors,
        total_area_m2: areaM2,
        pga_g: currentPga,
        strategy_id: selectedStrategyId,
      })
        .then((res) => setAnalysis(res))
        .finally(() => setLoading(false));
    } else {
      getRetrofitPortfolio(currentPga, 1500)
        .then((res) => setPortfolio(res))
        .finally(() => setLoading(false));
    }
  }, [isOpen, activeTab, selectedStrategyId, floors, areaM2, currentPga]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-4xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-400">
              <Shield className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                Yapı Güçlendirme & Kentsel Dönüşüm ROI Karar Simülatörü
                <span className="text-xs px-2 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 font-mono">
                  TBDY-2018 Bölüm 15
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Sismik Güçlendirme Teknikleri, Göçme Riski Azalımı ve Fayda-Maliyet Oranı (BCR) Analizi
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

        {/* Tabs */}
        <div className="flex border-b border-slate-800 px-6 bg-slate-950/40">
          <button
            onClick={() => setActiveTab('single')}
            className={`py-3 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'single'
                ? 'border-cyan-500 text-cyan-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Building2 className="w-3.5 h-3.5" />
            Tekil Bina Güçlendirme & ROI
          </button>
          <button
            onClick={() => setActiveTab('portfolio')}
            className={`py-3 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'portfolio'
                ? 'border-cyan-500 text-cyan-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Coins className="w-3.5 h-3.5" />
            Mahalle / İlçe Kentsel Portföy Analizi (1,500 Bina)
          </button>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {activeTab === 'single' ? (
            <>
              {/* Strategy Selector Pills */}
              <div className="space-y-2">
                <label className="text-xs font-semibold text-slate-300 flex items-center gap-1.5">
                  <Wrench className="w-3.5 h-3.5 text-cyan-400" />
                  Güçlendirme Stratejisi Seçin:
                </label>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {strategies.map((strat) => (
                    <button
                      key={strat.strategy_id}
                      onClick={() => setSelectedStrategyId(strat.strategy_id)}
                      className={`p-3 rounded-xl border text-left transition-all ${
                        selectedStrategyId === strat.strategy_id
                          ? 'bg-cyan-500/20 border-cyan-500 text-white shadow-md shadow-cyan-950/50'
                          : 'bg-slate-850/60 border-slate-800 text-slate-300 hover:border-slate-700'
                      }`}
                    >
                      <div className="text-xs font-bold line-clamp-1">{strat.name.split(' (')[0]}</div>
                      <div className="text-[11px] font-mono text-cyan-400 mt-1">
                        {strat.cost_try_per_m2.toLocaleString('tr-TR')} ₺/m²
                      </div>
                      <div className="text-[10px] text-slate-400 mt-0.5">
                        Süre: ~{strat.execution_duration_months} ay
                      </div>
                    </button>
                  ))}
                </div>
              </div>

              {/* Building Parameter Adjusters */}
              <div className="grid grid-cols-2 gap-4 bg-slate-950/50 p-4 rounded-xl border border-slate-800 text-xs">
                <div>
                  <div className="flex justify-between text-slate-300 mb-1">
                    <span>Bina Kat Sayısı:</span>
                    <strong className="text-cyan-400 font-mono">{floors} Kat</strong>
                  </div>
                  <input
                    type="range"
                    min={2}
                    max={12}
                    value={floors}
                    onChange={(e) => setFloors(Number(e.target.value))}
                    className="w-full accent-cyan-400 cursor-pointer"
                  />
                </div>

                <div>
                  <div className="flex justify-between text-slate-300 mb-1">
                    <span>Toplam İnşaat Alanı:</span>
                    <strong className="text-cyan-400 font-mono">{areaM2} m²</strong>
                  </div>
                  <input
                    type="range"
                    min={400}
                    max={4000}
                    step={100}
                    value={areaM2}
                    onChange={(e) => setAreaM2(Number(e.target.value))}
                    className="w-full accent-cyan-400 cursor-pointer"
                  />
                </div>
              </div>

              {/* Result KPIs */}
              {loading || !analysis ? (
                <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
                  <RefreshCw className="w-6 h-6 animate-spin text-cyan-400 mb-2" />
                  Maliyet, göçme eğrisi ve fayda-maliyet oranı (BCR) hesaplanıyor...
                </div>
              ) : (
                <div className="space-y-4">
                  {/* Verdict Badge */}
                  <div className="p-3.5 bg-gradient-to-r from-cyan-950/40 to-slate-900 rounded-xl border border-cyan-800/60 flex items-center justify-between">
                    <div className="flex items-center gap-2.5">
                      <Sparkles className="w-5 h-5 text-cyan-400 shrink-0" />
                      <div>
                        <span className="text-[10px] uppercase font-bold text-cyan-400 tracking-wider">
                          Mühendislik & Yatırım Kararı
                        </span>
                        <div className="text-xs font-bold text-white mt-0.5">
                          {analysis.recommendation_verdict}
                        </div>
                      </div>
                    </div>

                    <div className="text-right">
                      <span className="text-[10px] text-slate-400">Fayda-Maliyet Oranı</span>
                      <div className="text-lg font-extrabold text-cyan-400 font-mono">
                        BCR {analysis.benefit_cost_ratio}x
                      </div>
                    </div>
                  </div>

                  {/* 4 Cards */}
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                      <span className="text-slate-400 flex items-center gap-1">
                        <TrendingDown className="w-3.5 h-3.5 text-rose-400" />
                        Göçme Riski (Öncesi)
                      </span>
                      <div className="text-base font-extrabold text-rose-400 font-mono mt-1">
                        %{(analysis.baseline_collapse_prob * 100).toFixed(1)}
                      </div>
                      <span className="text-[10px] text-slate-400">PGA: {currentPga.toFixed(2)}g</span>
                    </div>

                    <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                      <span className="text-slate-400 flex items-center gap-1">
                        <Shield className="w-3.5 h-3.5 text-emerald-400" />
                        Güçlendirme Sonrası
                      </span>
                      <div className="text-base font-extrabold text-emerald-400 font-mono mt-1">
                        %{(analysis.mitigated_collapse_prob * 100).toFixed(1)}
                      </div>
                      <span className="text-[10px] text-emerald-400/80">Can Güvenliği Sağlandı</span>
                    </div>

                    <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                      <span className="text-slate-400 flex items-center gap-1">
                        <Coins className="w-3.5 h-3.5 text-amber-400" />
                        Güçlendirme Maliyeti
                      </span>
                      <div className="text-base font-extrabold text-amber-400 font-mono mt-1">
                        {(analysis.retrofit_total_cost_try / 1_000_000).toFixed(2)}M ₺
                      </div>
                      <span className="text-[10px] text-slate-400 font-mono">
                        ${(analysis.retrofit_total_cost_usd / 1_000).toFixed(0)}k USD
                      </span>
                    </div>

                    <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                      <span className="text-slate-400 flex items-center gap-1">
                        <Heart className="w-3.5 h-3.5 text-rose-400" />
                        Kurtarılan Can
                      </span>
                      <div className="text-base font-extrabold text-white font-mono mt-1">
                        ~{analysis.lives_protected_estimate} Kişi
                      </div>
                      <span className="text-[10px] text-slate-400">Enkaz altı can tahmini</span>
                    </div>
                  </div>
                </div>
              )}
            </>
          ) : (
            /* Portfolio Tab */
            <div className="space-y-4">
              {loading || !portfolio ? (
                <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
                  <RefreshCw className="w-6 h-6 animate-spin text-cyan-400 mb-2" />
                  Kentsel stok portföy mitigasyon matrisi taranıyor...
                </div>
              ) : (
                <>
                  <div className="p-3 bg-slate-950/60 rounded-xl border border-slate-800 flex items-center justify-between text-xs">
                    <span>
                      Toplam Değerlendirilen Yapı: <strong className="text-white font-mono">{portfolio.total_analyzed_buildings} bina</strong>
                    </span>
                    <span>
                      Mevcut Stok Göçme Oranı: <strong className="text-rose-400 font-mono">%{portfolio.baseline_collapse_rate_pct}</strong>
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {portfolio.strategies.map((strat) => (
                      <div
                        key={strat.strategy_id}
                        className="p-4 rounded-xl bg-slate-850/70 border border-slate-800 space-y-3"
                      >
                        <div className="flex items-start justify-between">
                          <div>
                            <h4 className="text-sm font-bold text-white">{strat.name}</h4>
                            <span className="text-[10px] text-slate-400">
                              Tahmini Uygulama: {strat.execution_duration_months} Ay • Tahliye: {strat.disruption_level}
                            </span>
                          </div>
                          <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">
                            BCR {strat.benefit_cost_ratio}x
                          </span>
                        </div>

                        <div className="grid grid-cols-3 gap-2 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80 text-xs">
                          <div>
                            <div className="text-[10px] text-slate-400">Kurtarılan Bina</div>
                            <div className="font-bold text-emerald-400 font-mono mt-0.5">
                              {strat.buildings_saved_from_collapse} adet
                            </div>
                          </div>
                          <div>
                            <div className="text-[10px] text-slate-400">Önlenen Enkaz</div>
                            <div className="font-bold text-amber-400 font-mono mt-0.5">
                              {(strat.avoided_rubble_m3 / 1000).toFixed(0)}k m³
                            </div>
                          </div>
                          <div>
                            <div className="text-[10px] text-slate-400">Gereken Yatırım</div>
                            <div className="font-bold text-white font-mono mt-0.5">
                              {(strat.total_investment_try / 1_000_000_000).toFixed(1)} Mr ₺
                            </div>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>Güçlendirme modelleri TBDY-2018 ve FEMA P-58 performansa dayalı tasarım yönergeleriyle uyumludur.</span>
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
