import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Compass,
  FileText,
  Layers,
  MapPin,
  RefreshCw,
  Search,
  Sparkles,
  Waves,
  X,
} from 'lucide-react';
import {
  FenceDiagramResultData,
  SyntheticBoreholeProfileData,
} from '../types';
import {
  getStratigraphyFence,
  getStratigraphyProfile,
} from '../services/api';

interface StratigraphyModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentLat?: number;
  currentLon?: number;
  activeRegion?: 'antakya' | 'istanbul';
}

export const StratigraphyModal: React.FC<StratigraphyModalProps> = ({
  isOpen,
  onClose,
  currentLat = 36.202,
  currentLon = 36.160,
  activeRegion = 'antakya',
}) => {
  const [activeTab, setActiveTab] = useState<'fence' | 'synthetic'>('fence');
  const [fence, setFence] = useState<FenceDiagramResultData | null>(null);
  const [synthetic, setSynthetic] = useState<SyntheticBoreholeProfileData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Custom coordinates for synthetic borehole
  const [queryLat, setQueryLat] = useState<number>(currentLat);
  const [queryLon, setQueryLon] = useState<number>(currentLon);

  useEffect(() => {
    if (activeRegion === 'istanbul') {
      setQueryLat(40.985);
      setQueryLon(28.875);
    } else {
      setQueryLat(currentLat);
      setQueryLon(currentLon);
    }
  }, [activeRegion, currentLat, currentLon]);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setError(null);
    if (activeTab === 'fence') {
      getStratigraphyFence(activeRegion)
        .then((res) => {
          if (!res) throw new Error('Stratigrafi kesit verisi alınamadı.');
          setFence(res);
        })
        .catch((err) => setError(err.message || 'Veri yükleme hatası'))
        .finally(() => setLoading(false));
    } else {
      getStratigraphyProfile(queryLat, queryLon, activeRegion)
        .then((res) => {
          if (!res) throw new Error('Seçilen koordinatta stratigrafi profili bulunamadı.');
          setSynthetic(res);
        })
        .catch((err) => setError(err.message || 'Koordinat sorgulama hatası'))
        .finally(() => setLoading(false));
    }
  }, [isOpen, activeTab, queryLat, queryLon, activeRegion]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-5xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-400">
              <Layers className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                3D Geoteknik Stratigrafi & Anakaya Rezonans Modeli
                <span className="text-xs px-2 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/40 font-mono">
                  T0 = 4H / Vs
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Antakya Graben havzası derin zemin katmanları, yeraltı suyu ve zemin-yapı çift rezonansı
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/80 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tab Controls */}
        <div className="px-6 border-b border-slate-800 flex items-center gap-4 bg-slate-950/20 text-xs">
          <button
            onClick={() => setActiveTab('fence')}
            className={`py-3 font-semibold border-b-2 flex items-center gap-1.5 transition-colors ${
              activeTab === 'fence'
                ? 'border-amber-400 text-amber-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Activity className="w-4 h-4" /> Havza Boyuna Çit Kesiti (3D Fence Transect)
          </button>
          <button
            onClick={() => setActiveTab('synthetic')}
            className={`py-3 font-semibold border-b-2 flex items-center gap-1.5 transition-colors ${
              activeTab === 'synthetic'
                ? 'border-amber-400 text-amber-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <MapPin className="w-4 h-4" /> Noktasal Sentetik Zemin Profili & Rezonans
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {error && (
            <div className="p-3.5 bg-rose-500/10 border border-rose-500/30 rounded-xl flex items-center justify-between text-xs text-rose-300">
              <div className="flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
                <span>{error}</span>
              </div>
              <button
                onClick={() => {
                  setQueryLat(36.205);
                  setQueryLon(36.155);
                }}
                className="px-2.5 py-1 rounded bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 font-mono text-[11px]"
              >
                Cebrail Merkezine Dön
              </button>
            </div>
          )}

          {loading ? (
            <div className="flex flex-col items-center justify-center h-56 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-amber-400 mb-2" />
              Geoteknik stratigrafi ve anakaya horizonları interpolasyonu yapılıyor...
            </div>
          ) : activeTab === 'fence' ? (
            /* 3D Fence Diagram View */
            <div className="space-y-4">
              {fence && (
                <>
                  <div className="flex items-center justify-between bg-slate-950/60 p-3 rounded-xl border border-slate-800 text-xs">
                    <div>
                      <span className="text-slate-400 block font-mono">Kesit Hattı:</span>
                      <strong className="text-white text-sm">{fence.name}</strong>
                    </div>
                    <div className="text-right">
                      <span className="text-slate-400 block font-mono">Toplam Uzunluk:</span>
                      <strong className="text-amber-400 font-mono">
                        {(fence.total_length_m / 1000).toFixed(2)} km
                      </strong>
                    </div>
                  </div>

                  {/* Visual Soil Profile Columns */}
                  <div className="p-5 bg-slate-950/80 rounded-xl border border-slate-800 space-y-3">
                    <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
                      <span>Güney-Batı (Defne) → Kuzey-Doğu (Güzelburç / Serinyol) Sondaj Korelasyonu</span>
                      <span className="flex items-center gap-2">
                        <span className="w-3 h-0.5 bg-cyan-400 inline-block border-b border-dashed" /> Yeraltı Su Tablası (GWT)
                      </span>
                    </div>

                    {(() => {
                      const maxDepth = Math.max(
                        75,
                        ...fence.stations.map((s) => s.bedrock_depth_m + 22)
                      );
                      return (
                        <div className="grid grid-cols-6 gap-3 items-end h-72 pt-4 px-2 border-b border-slate-800">
                          {fence.stations.map((st, i) => (
                            <div key={i} className="flex flex-col items-center h-full justify-end group">
                              {/* Station label */}
                              <div className="text-[10px] text-slate-400 font-mono text-center truncate w-full mb-1">
                                {st.station_name.split(' ')[0]}
                              </div>

                              {/* Stratigraphy Bar Stack */}
                              <div className="w-full h-56 bg-slate-900 rounded-lg overflow-hidden border border-slate-700/80 flex flex-col relative">
                                {/* Groundwater dashed line marker */}
                                <div
                                  style={{ top: `${(st.groundwater_m / maxDepth) * 100}%` }}
                                  className="absolute w-full border-t border-cyan-400 border-dashed z-10"
                                  title={`Yeraltı Suyu: -${st.groundwater_m}m`}
                                />

                                {st.layers.map((lay, lIdx) => (
                                  <div
                                    key={lIdx}
                                    style={{
                                      height: `${(lay.thickness_m / maxDepth) * 100}%`,
                                      backgroundColor: lay.color_hex,
                                    }}
                                    className="w-full relative transition-opacity hover:opacity-85"
                                    title={`${lay.layer_name} (${lay.depth_top_m} - ${lay.depth_bottom_m}m, Vs=${lay.vs_ms} m/s)`}
                                  />
                                ))}
                              </div>

                              {/* Depth to bedrock footer */}
                              <span className="text-[10px] font-mono text-amber-400 mt-1">
                                Anakaya: -{st.bedrock_depth_m}m
                              </span>
                            </div>
                          ))}
                        </div>
                      );
                    })()}

                    {/* Geotechnical Legend */}
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-2 pt-2 text-[10px]">
                      <div className="flex items-center gap-1.5 text-slate-300">
                        <span className="w-2.5 h-2.5 rounded bg-[#78716c]" /> Dolgu Toprak (ZF)
                      </div>
                      <div className="flex items-center gap-1.5 text-slate-300">
                        <span className="w-2.5 h-2.5 rounded bg-[#ca8a04]" /> Plastik Kil (ZD/ZE)
                      </div>
                      <div className="flex items-center gap-1.5 text-slate-300">
                        <span className="w-2.5 h-2.5 rounded bg-[#eab308]" /> Sıvılaşabilir Kum (ZE)
                      </div>
                      <div className="flex items-center gap-1.5 text-slate-300">
                        <span className="w-2.5 h-2.5 rounded bg-[#0284c7]" /> Sıkı Çakıl (ZC)
                      </div>
                      <div className="flex items-center gap-1.5 text-slate-300">
                        <span className="w-2.5 h-2.5 rounded bg-[#475569]" /> Kireçtaşı Anakaya (ZB)
                      </div>
                    </div>
                  </div>

                  {/* Engineering Insights */}
                  <div className="p-4 bg-slate-850/60 rounded-xl border border-slate-800 space-y-2 text-xs">
                    <h5 className="font-bold text-white flex items-center gap-1.5 mb-1">
                      <Sparkles className="w-3.5 h-3.5 text-amber-400" />
                      Havza Zemin & Rezonans Analizi Raporu:
                    </h5>
                    {fence.engineering_insights.map((ins, idx) => (
                      <div key={idx} className="text-slate-300 flex items-start gap-2">
                        <span className="text-amber-400">•</span>
                        <span>{ins}</span>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          ) : (
            /* Synthetic Borehole & Resonance Tab */
            <div className="space-y-4">
              {/* Coordinates Query Box */}
              <div className="p-4 bg-slate-950/60 rounded-xl border border-slate-800 flex items-center justify-between gap-4 text-xs">
                <div className="flex items-center gap-3">
                  <div className="flex items-center gap-1.5">
                    <span className="text-slate-400">Enlem (Lat):</span>
                    <input
                      type="number"
                      step="0.001"
                      value={queryLat}
                      onChange={(e) => setQueryLat(parseFloat(e.target.value))}
                      className="bg-slate-800 border border-slate-700 rounded px-2 py-1 text-white font-mono w-28"
                    />
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-slate-400">Boylam (Lon):</span>
                    <input
                      type="number"
                      step="0.001"
                      value={queryLon}
                      onChange={(e) => setQueryLon(parseFloat(e.target.value))}
                      className="bg-slate-800 border border-slate-700 rounded px-2 py-1 text-white font-mono w-28"
                    />
                  </div>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => {
                      setQueryLat(36.205);
                      setQueryLon(36.155);
                    }}
                    className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 font-mono text-[11px]"
                  >
                    Cebrail Havzası
                  </button>
                  <button
                    onClick={() => {
                      setQueryLat(36.206);
                      setQueryLon(36.168);
                    }}
                    className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 font-mono text-[11px]"
                  >
                    Habib-i Neccar
                  </button>
                </div>
              </div>

              {synthetic && (
                <div className="space-y-4">
                  {/* Key Physical Indicators */}
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                    <div className="p-3 bg-slate-850/60 rounded-xl border border-slate-800">
                      <span className="text-[10px] text-slate-400 block">Zemin Sınıfı (TBDY)</span>
                      <span className="text-base font-bold text-amber-400 font-mono">
                        {synthetic.tbdy_soil_class}
                      </span>
                      <span className="text-[10px] text-slate-400 block mt-0.5">
                        Vs30: ~{synthetic.average_vs_alluvium_ms} m/s
                      </span>
                    </div>

                    <div className="p-3 bg-slate-850/60 rounded-xl border border-slate-800">
                      <span className="text-[10px] text-slate-400 block">Anakaya Derinliği (H)</span>
                      <span className="text-base font-bold text-white font-mono">
                        -{synthetic.bedrock_depth_m} metre
                      </span>
                      <span className="text-[10px] text-slate-400 block mt-0.5">
                        Yeraltı Suyu: -{synthetic.groundwater_table_m}m
                      </span>
                    </div>

                    <div className="p-3 bg-slate-850/60 rounded-xl border border-slate-800">
                      <span className="text-[10px] text-slate-400 block">Zemin Hakim Periyodu (T0)</span>
                      <span className="text-base font-bold text-cyan-400 font-mono">
                        {synthetic.site_resonance_period_t0_sec} saniye
                      </span>
                      <span className="text-[10px] text-slate-400 block mt-0.5">
                        f0 = {synthetic.site_fundamental_frequency_f0_hz} Hz
                      </span>
                    </div>

                    <div className="p-3 bg-slate-850/60 rounded-xl border border-slate-800">
                      <span className="text-[10px] text-slate-400 block">Kritik Rezonans Katları</span>
                      <div className="flex flex-wrap gap-1 mt-1">
                        {synthetic.double_resonance_critical_floors.map((fl) => (
                          <span
                            key={fl}
                            className="px-1.5 py-0.5 rounded text-[10px] font-mono font-bold bg-rose-500/20 text-rose-300 border border-rose-500/40"
                          >
                            {fl} Kat
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Stratigraphy Column Details Table */}
                  <div className="bg-slate-950/70 rounded-xl border border-slate-800 overflow-hidden text-xs">
                    <div className="px-4 py-2.5 bg-slate-850/80 border-b border-slate-800 font-bold text-white flex items-center gap-2">
                      <Layers className="w-4 h-4 text-amber-400" />
                      İnterpole Edilmiş Sentetik Zemin Tabakaları
                    </div>
                    <table className="w-full text-left">
                      <thead className="bg-slate-900/80 text-[10px] text-slate-400 uppercase font-mono">
                        <tr>
                          <th className="px-4 py-2">Derinlik (m)</th>
                          <th className="px-4 py-2">Tabaka Tanımı</th>
                          <th className="px-4 py-2">Vs (m/s)</th>
                          <th className="px-4 py-2">SPT N60</th>
                          <th className="px-4 py-2">Sınıf</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60">
                        {synthetic.layers.map((lay, i) => (
                          <tr key={i} className="hover:bg-slate-800/40">
                            <td className="px-4 py-2.5 font-mono text-slate-300">
                              {lay.depth_top_m} - {lay.depth_bottom_m}m
                            </td>
                            <td className="px-4 py-2.5">
                              <div className="flex items-center gap-2">
                                <span
                                  className="w-2.5 h-2.5 rounded-full"
                                  style={{ backgroundColor: lay.color_hex }}
                                />
                                <span className="font-semibold text-white">{lay.layer_name}</span>
                              </div>
                              <span className="text-[10px] text-slate-400 block ml-4.5">
                                {lay.description}
                              </span>
                            </td>
                            <td className="px-4 py-2.5 font-mono text-cyan-400">{lay.vs_ms}</td>
                            <td className="px-4 py-2.5 font-mono text-amber-400">{lay.spt_n60}</td>
                            <td className="px-4 py-2.5 font-mono">
                              <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-200">
                                {lay.soil_class_tbdy}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>
            <strong className="text-amber-400">SİMÜLASYON VERİSİ:</strong> Antakya graben havzası mikrobölgeleme literatürü ve TBDY-2018 zemin sınıfları referans alınarak üretilmiş sentetik geoteknik modeldir.
          </span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-white font-medium transition-colors"
          >
            Kapat
          </button>
        </div>
      </div>
    </div>
  );
};

