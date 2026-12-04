import React, { useEffect, useState } from 'react';
import {
  Activity,
  Award,
  CheckCircle2,
  MapPin,
  RefreshCw,
  Satellite,
  ShieldCheck,
  X,
} from 'lucide-react';
import { MultiEvent2023BenchmarkResponse, ValidationBranchMetrics, ValidationResponse } from '../types';
import { fetch2023MultiEventStationBenchmark, fetchAntakya2023Validation } from '../services/api';

interface ValidationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onShowOnMap?: (geojson: GeoJSON.FeatureCollection, title: string, kind: string) => void;
}

const MetricBranchCard: React.FC<{
  title: string;
  badge: string;
  accent: 'cyan' | 'emerald';
  metrics: ValidationBranchMetrics;
}> = ({ title, badge, accent, metrics }) => {
  const cm = metrics.confusion_matrix;
  const p500 = metrics.precision_at_k?.['500'];
  const borderCls =
    accent === 'emerald' ? 'border-emerald-500/35 bg-emerald-950/15' : 'border-cyan-500/35 bg-cyan-950/15';
  const badgeCls =
    accent === 'emerald'
      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
      : 'bg-cyan-500/20 text-cyan-300 border-cyan-500/40';

  return (
    <div className={`rounded-xl border p-4 ${borderCls} flex flex-col gap-3`}>
      <div className="flex items-center justify-between gap-2">
        <div className="text-sm font-bold text-white flex items-center gap-2">
          {accent === 'emerald' ? <Satellite className="w-4 h-4 text-emerald-400" /> : <Activity className="w-4 h-4 text-cyan-400" />}
          {title}
        </div>
        <span className={`text-[11px] font-mono px-2 py-0.5 rounded border ${badgeCls}`}>{badge}</span>
      </div>

      <div className="grid grid-cols-4 gap-2 text-center">
        <div className="bg-slate-950/70 rounded-lg p-2 border border-slate-800">
          <div className="text-[10px] text-slate-400">ROC-AUC</div>
          <div className="text-sm font-bold font-mono text-white">{Number(metrics.roc_auc ?? 0).toFixed(3)}</div>
        </div>
        <div className="bg-slate-950/70 rounded-lg p-2 border border-slate-800">
          <div className="text-[10px] text-slate-400">Yıkım F1</div>
          <div className="text-sm font-bold font-mono text-amber-300">{Number(metrics.collapse_f1 ?? 0).toFixed(3)}</div>
        </div>
        <div className="bg-slate-950/70 rounded-lg p-2 border border-slate-800">
          <div className="text-[10px] text-slate-400">Makro F1</div>
          <div className="text-sm font-bold font-mono text-white">{Number(metrics.macro_f1 ?? 0).toFixed(3)}</div>
        </div>
        <div className="bg-slate-950/70 rounded-lg p-2 border border-slate-800">
          <div className="text-[10px] text-slate-400">Brier Skoru</div>
          <div className="text-sm font-bold font-mono text-sky-300">{Number(metrics.brier_score ?? 0).toFixed(3)}</div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 text-xs bg-slate-950/50 rounded-lg p-2.5 border border-slate-800/80">
        <div>
          <span className="text-slate-400">Cohen&apos;s Kappa / ECE: </span>
          <span className="font-mono text-slate-100">
            {Number(metrics.cohen_kappa ?? 0).toFixed(3)} / {Number(metrics.ece_10bin ?? 0).toFixed(3)}
          </span>
        </div>
        <div>
          <span className="text-slate-400">P@500 / Gözlenen: </span>
          <span className="font-mono text-slate-100">
            {p500 !== undefined ? `${(p500 * 100).toFixed(1)}%` : '--'} / {(Number(metrics.positive_rate ?? 0) * 100).toFixed(1)}%
          </span>
        </div>
        {cm && (
          <>
            <div>
              <span className="text-slate-400">Precision / Recall: </span>
              <span className="font-mono text-emerald-300">
                {(cm.precision * 100).toFixed(1)}% / {(cm.recall * 100).toFixed(1)}%
              </span>
            </div>
            <div>
              <span className="text-slate-400">Doğruluk (Eşik {cm.threshold}): </span>
              <span className="font-mono text-cyan-300">{(cm.accuracy * 100).toFixed(1)}%</span>
            </div>
          </>
        )}
      </div>

      {cm && (
        <div className="grid grid-cols-4 gap-1.5 text-[11px] font-mono text-center">
          <div className="bg-emerald-950/40 border border-emerald-700/40 rounded py-1 text-emerald-300">
            TP: {cm.tp.toLocaleString('tr-TR')}
          </div>
          <div className="bg-amber-950/40 border border-amber-700/40 rounded py-1 text-amber-300">
            FP: {cm.fp.toLocaleString('tr-TR')}
          </div>
          <div className="bg-rose-950/40 border border-rose-700/40 rounded py-1 text-rose-300">
            FN: {cm.fn.toLocaleString('tr-TR')}
          </div>
          <div className="bg-slate-800/60 border border-slate-700 rounded py-1 text-slate-300">
            TN: {cm.tn.toLocaleString('tr-TR')}
          </div>
        </div>
      )}
    </div>
  );
};

export const ValidationModal: React.FC<ValidationModalProps> = ({ isOpen, onClose, onShowOnMap }) => {
  const [data, setData] = useState<ValidationResponse | null>(null);
  const [stationBench, setStationBench] = useState<MultiEvent2023BenchmarkResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [fastMode, setFastMode] = useState<boolean>(true);
  const [threshold, setThreshold] = useState<number>(0.25);

  const loadValidation = (forceRefresh: boolean = false) => {
    setLoading(true);
    Promise.all([
      fetchAntakya2023Validation(threshold, fastMode, forceRefresh),
      fetch2023MultiEventStationBenchmark(forceRefresh),
    ])
      .then(([valRes, stRes]) => {
        setData(valRes);
        setStationBench(stRes);
      })
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (isOpen) {
      loadValidation(false);
    }
  }, [isOpen, threshold, fastMode]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-5xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/75">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-500/35 text-emerald-400">
              <Award className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white flex items-center gap-2">
                6 Şubat 2023 Antakya Gerçek Hasar Doğrulama Kıyaslaması
                <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-mono">
                  23.167 Gerçek Gözlem
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Fiziksel `zemin-core` Motoru vs Sentinel-1A InSAR 5-Katmanlı Mekansal Çapraz Doğrulama (Spatial CV)
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition-colors"
            aria-label="Kapat"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="px-6 py-3 bg-slate-950/50 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-3 flex-wrap">
            <label className="flex items-center gap-2 text-slate-300">
              <span>Eşik (Threshold):</span>
              <select
                value={threshold}
                onChange={(e) => setThreshold(parseFloat(e.target.value))}
                className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-cyan-300 font-mono"
              >
                <option value={0.15}>0.15 (Düşük)</option>
                <option value={0.25}>0.25 (Kalibreli)</option>
                <option value={0.35}>0.35 (Hassas)</option>
                <option value={0.5}>0.50 (Standart)</option>
                <option value={0.65}>0.65 (Katı)</option>
              </select>
            </label>
            <button
              type="button"
              onClick={() => setFastMode((v) => !v)}
              className="px-2.5 py-1 rounded border border-slate-700 bg-slate-800 hover:bg-slate-700 text-slate-200 font-mono"
            >
              Motor: {fastMode ? 'ASB14 Hızlı' : '7-GMPE Tam Ağaç'}
            </button>
          </div>

          <div className="flex items-center gap-2">
            {data?.spatial_error_geojson && onShowOnMap && (
              <button
                type="button"
                onClick={() => {
                  onShowOnMap(
                    data.spatial_error_geojson,
                    '2023 Antakya Doğrulama Mekansal Hata Haritası',
                    'validation'
                  );
                  onClose();
                }}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold shadow-sm"
              >
                <MapPin className="w-3.5 h-3.5" />
                Haritada Göster ({data.spatial_error_summary.evaluated_h3_cells} H3 Hücresi)
              </button>
            )}
            <button
              type="button"
              onClick={() => loadValidation(true)}
              disabled={loading}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Yenile
            </button>
          </div>
        </div>

        <div className="p-6 overflow-y-auto flex-1 flex flex-col gap-5">
          {loading && !data ? (
            <div className="py-12 text-center text-slate-400">
              <RefreshCw className="w-8 h-8 animate-spin mx-auto mb-3 text-emerald-400" />
              23.167 saha hasar kaydı eşleştiriliyor ve mekânsal hata metrikleri hesaplanıyor...
            </div>
          ) : data ? (
            <>
              <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="text-slate-300">
                    Veri Sürümü:{' '}
                    <strong className="font-mono text-cyan-300">
                      {data.dataset_version ?? 'local-prod'}
                    </strong>
                  </span>
                  <span className="text-slate-500">•</span>
                  <span className="text-slate-300">
                    Eşleşme Kapsamı:{' '}
                    <strong className="font-mono text-emerald-300">
                      {data.matched_buildings.toLocaleString('tr-TR')} /{' '}
                      {data.total_validation_points.toLocaleString('tr-TR')} (
                      {(
                        data.match_coverage?.coverage_pct ??
                        (100 * data.matched_buildings) / Math.max(1, data.total_validation_points)
                      ).toFixed(1)}
                      %)
                    </strong>
                  </span>
                  {data.match_coverage?.insar_raster_coverage && (
                    <>
                      <span className="text-slate-500">•</span>
                      <span className="text-slate-300">
                        InSAR Raster Kapsamı:{' '}
                        <strong className="font-mono text-sky-300">
                          %{data.match_coverage.insar_raster_coverage.in_bounds_pct.toFixed(1)} (Dışı:{' '}
                          {data.match_coverage.insar_raster_coverage.out_of_bounds_buildings.toLocaleString('tr-TR')})
                        </strong>
                      </span>
                    </>
                  )}
                </div>
                {data.uncertainty_summary && (
                  <span className="font-mono text-amber-300">
                    Belirsizlik ECE/Brier — Fizik:{' '}
                    {Number(data.uncertainty_summary.physics_ece ?? 0).toFixed(3)} /{' '}
                    {Number(data.uncertainty_summary.physics_brier ?? 0).toFixed(3)} • InSAR:{' '}
                    {Number(data.uncertainty_summary.calibrated_ece ?? 0).toFixed(3)} /{' '}
                    {Number(data.uncertainty_summary.calibrated_brier ?? 0).toFixed(3)}
                  </span>
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Eşleşen Yapı</div>
                  <div className="text-lg font-bold font-mono text-white">
                    {data.matched_buildings.toLocaleString('tr-TR')}
                    <span className="text-xs text-slate-500 font-normal">
                      {' '}
                      / {data.total_validation_points.toLocaleString('tr-TR')}
                    </span>
                  </div>
                </div>
                <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Gözlenen Yıkım (D4)</div>
                  <div className="text-lg font-bold font-mono text-rose-400">
                    {data.matched_collapses.toLocaleString('tr-TR')}
                  </div>
                </div>
                <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Ortalama H3 Hücre Hatası</div>
                  <div className="text-lg font-bold font-mono text-amber-300">
                    {(data.spatial_error_summary.mean_cell_abs_error * 100).toFixed(2)}%
                  </div>
                </div>
                <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-3">
                  <div className="text-[11px] text-slate-400">Hesaplama Süresi</div>
                  <div className="text-lg font-bold font-mono text-cyan-300">
                    {data.compute_ms.toFixed(0)} ms
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <MetricBranchCard
                  title="Saf Fizik Motoru (ASB14 + HAZUS)"
                  badge={data.engine_mode}
                  accent="cyan"
                  metrics={data.physics_only}
                />
                {data.insar_calibrated && (
                  <MetricBranchCard
                    title="Fizik + Sentinel-1A InSAR Kalibreli"
                    badge={data.insar_calibrated.cv_scheme}
                    accent="emerald"
                    metrics={data.insar_calibrated.collapse}
                  />
                )}
              </div>

              {data.insar_calibrated && (
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="flex items-center gap-2 text-emerald-300">
                    <ShieldCheck className="w-4 h-4 shrink-0" />
                    <span>
                      Ağır Hasar + Yıkım (DS3+DS4) InSAR 5-Katmanlı CV ROC-AUC:{' '}
                      <strong className="font-mono">
                        {Number(data.insar_calibrated.severe_ds3_plus.roc_auc ?? 0).toFixed(3)}
                      </strong>{' '}
                      | F1:{' '}
                      <strong className="font-mono">
                        {Number(data.insar_calibrated.severe_ds3_plus.collapse_f1 ?? 0).toFixed(3)}
                      </strong>{' '}
                      | Makro F1:{' '}
                      <strong className="font-mono">
                        {Number(data.insar_calibrated.severe_ds3_plus.macro_f1 ?? 0).toFixed(3)}
                      </strong>
                    </span>
                  </div>
                  <span className="text-slate-400 font-mono">
                    Kaynak: {data.ground_truth_source}
                  </span>
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                  <h4 className="font-semibold text-rose-300 mb-2">En Yüksek Hata Gözlenen H3 Hücreleri</h4>
                  <div className="flex flex-col gap-1.5 font-mono">
                    {data.spatial_error_summary.worst_cells.slice(0, 5).map((cell) => (
                      <div key={cell.h3_index} className="flex justify-between text-slate-300">
                        <span>{cell.h3_index} (n={cell.building_count})</span>
                        <span>
                          Göz:{(cell.observed_collapse_rate * 100).toFixed(0)}% Tah:{(cell.predicted_calibrated_rate * 100).toFixed(0)}% (Δ{(cell.abs_rate_error * 100).toFixed(1)}%)
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-3.5">
                  <h4 className="font-semibold text-emerald-300 mb-2 flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    En İyi Kalibre Edilmiş H3 Hücreleri
                  </h4>
                  <div className="flex flex-col gap-1.5 font-mono">
                    {data.spatial_error_summary.best_calibrated_cells.slice(0, 5).map((cell) => (
                      <div key={cell.h3_index} className="flex justify-between text-slate-300">
                        <span>{cell.h3_index} (n={cell.building_count})</span>
                        <span>
                          Göz:{(cell.observed_collapse_rate * 100).toFixed(0)}% Tah:{(cell.predicted_calibrated_rate * 100).toFixed(0)}% (Δ{(cell.abs_rate_error * 100).toFixed(1)}%)
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {stationBench && stationBench.summary_table.length > 0 && (
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 text-xs space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="font-semibold text-cyan-300">
                      2023 Çoklu-Olay İstasyon Doğrulaması (Dondurulmuş ASB14 + LOO Kriging L=
                      {stationBench.frozen_settings.kriging_correlation_length_km} km)
                    </h4>
                    <span className="font-mono text-[11px] text-slate-400">
                      {stationBench.frozen_settings.kriging_prior_sigma_source === 'gmpe_sigma_ln'
                        ? `GMPE σ_ln • nugget=%${Math.round(
                            (stationBench.frozen_settings.kriging_nugget_fraction ?? 0.1) * 100
                          )}`
                        : `prior σ₀=√${stationBench.frozen_settings.kriging_prior_sigma_sq}`}
                    </span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left font-mono text-[11px] border-collapse">
                      <thead>
                        <tr className="border-b border-slate-800 text-slate-400">
                          <th className="py-1.5 pr-2">Olay</th>
                          <th className="py-1.5 px-2">n (Yakın ≤50km)</th>
                          <th className="py-1.5 px-2">RMSE(ln PGA) Koş→LOO</th>
                          <th className="py-1.5 px-2">Yakın Fay RMSE / O:P</th>
                          <th className="py-1.5 px-2">std(z) Koş→LOO</th>
                          <th className="py-1.5 pl-2">±2σ Kapsama Koş→LOO</th>
                        </tr>
                      </thead>
                      <tbody>
                        {stationBench.summary_table.map((row) => (
                          <tr key={row.event_key} className="border-b border-slate-900 text-slate-200">
                            <td className="py-1.5 pr-2 font-sans font-semibold">
                              {row.event_key.toUpperCase()} ({row.usgs_event_id})
                            </td>
                            <td className="py-1.5 px-2">
                              {row.station_count} ({row.near_field_count})
                            </td>
                            <td className="py-1.5 px-2">
                              {row.unconditioned_all.rmse_ln_pga.toFixed(4)} →{' '}
                              {row.loo_kriging_all.rmse_ln_pga.toFixed(4)}
                            </td>
                            <td className="py-1.5 px-2 text-cyan-200">
                              {row.near_field_count > 0
                                ? `${row.unconditioned_near_field_50km.rmse_ln_pga.toFixed(3)}→${row.loo_kriging_near_field_50km.rmse_ln_pga.toFixed(3)} (${row.loo_kriging_near_field_50km.median_ratio_obs_over_pred.toFixed(2)}x)`
                                : 'Yakın istasyon yok'}
                            </td>
                            <td className="py-1.5 px-2 text-slate-300">
                              {row.unconditioned_all.std_z_score.toFixed(2)} →{' '}
                              {row.loo_kriging_all.std_z_score.toFixed(2)}
                            </td>
                            <td className="py-1.5 pl-2 text-emerald-300">
                              %{row.unconditioned_all.within_2_sigma_pct.toFixed(1)} → %
                              {row.loo_kriging_all.within_2_sigma_pct.toFixed(1)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="space-y-1 text-[11px] text-slate-400 pt-1 border-t border-slate-800/80">
                    {stationBench.summary_table.map((row) => (
                      <div key={`${row.event_key}-note`}>
                        <strong className="text-slate-300">{row.event_key.toUpperCase()}:</strong>{' '}
                        {row.data_coverage_note}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="py-10 text-center text-rose-300 text-sm">
              Doğrulama verisi alınamadı. Backend sunucusunun çalıştığından emin olun.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
