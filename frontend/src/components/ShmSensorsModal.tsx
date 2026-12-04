import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Building2,
  CheckCircle2,
  Cpu,
  Gauge,
  Radio,
  RefreshCw,
  Sliders,
  TrendingDown,
  Waves,
  X,
  Zap,
} from 'lucide-react';
import {
  ShmNetworkSummaryData,
  ShmStationData,
  ShmTelemetryDetailData,
} from '../types';
import {
  getShmNetworkSummary,
  getShmStations,
  getShmTelemetry,
} from '../services/api';

interface ShmSensorsModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
  activeRegion?: 'antakya' | 'istanbul';
}

export const ShmSensorsModal: React.FC<ShmSensorsModalProps> = ({
  isOpen,
  onClose,
  currentPga,
  activeRegion = 'antakya',
}) => {
  const [stations, setStations] = useState<ShmStationData[]>([]);
  const [summary, setSummary] = useState<ShmNetworkSummaryData | null>(null);
  const [selectedStationId, setSelectedStationId] = useState<string>('SHM-02');
  const [telemetry, setTelemetry] = useState<ShmTelemetryDetailData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [telemetryLoading, setTelemetryLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'stations' | 'waveform' | 'psd'>('stations');

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setError(null);
    Promise.all([
      getShmStations(currentPga, activeRegion),
      getShmNetworkSummary(currentPga, activeRegion),
    ])
      .then(([stList, summ]) => {
        if (!stList || stList.length === 0) throw new Error('SHM istasyon verisi alınamadı.');
        setStations(stList);
        setSummary(summ);
        if (stList.length > 0 && !stList.some((s: ShmStationData) => s.station_id === selectedStationId)) {
          setSelectedStationId(stList[0].station_id);
        }
      })
      .catch((err) => setError(err.message || 'SHM verileri alınamadı'))
      .finally(() => setLoading(false));
  }, [isOpen, currentPga, activeRegion]);

  useEffect(() => {
    if (!isOpen || !selectedStationId) return;
    setTelemetryLoading(true);
    getShmTelemetry(selectedStationId, currentPga, activeRegion)
      .then((res) => {
        if (!res) throw new Error('İstasyon telemetri verisi bulunamadı.');
        setTelemetry(res);
      })
      .catch((err) => setError(err.message || 'Telemetri sorgu hatası'))
      .finally(() => setTelemetryLoading(false));
  }, [isOpen, selectedStationId, currentPga]);

  if (!isOpen) return null;

  const selectedStation = stations.find((s) => s.station_id === selectedStationId) || stations[0];

  const getTagBadge = (tag: 'GREEN_TAG' | 'YELLOW_TAG' | 'RED_TAG') => {
    switch (tag) {
      case 'GREEN_TAG':
        return (
          <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-400 border border-emerald-500/40 flex items-center gap-1">
            <CheckCircle2 className="w-3 h-3" /> YEŞİL ETİKET (GÜVENLİ)
          </span>
        );
      case 'YELLOW_TAG':
        return (
          <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/20 text-amber-400 border border-amber-500/40 flex items-center gap-1">
            <AlertTriangle className="w-3 h-3" /> SARI ETİKET (SINIRLI GİRİŞ)
          </span>
        );
      case 'RED_TAG':
        return (
          <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-500/20 text-rose-400 border border-rose-500/40 flex items-center gap-1 animate-pulse">
            <AlertTriangle className="w-3 h-3" /> KIRMIZI ETİKET (ACİL BOŞALT)
          </span>
        );
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-5xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-cyan-500/10 border border-cyan-500/30 text-cyan-400">
              <Activity className="w-5 h-5 animate-pulse" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                Yapı Sağlığı İzleme (SHM) & IoT Sensör Ağı
                <span className="text-xs px-2 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 font-mono">
                  ATC-20 / TBDY-2018
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Kritik yapılarda 3-eksenli MEMS ivmeölçerler, modal frekans kayması & kat ötelemesi (IDR)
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

        {/* Top KPI Metrics Bar */}
        {summary && (
          <div className="px-6 py-3 bg-slate-950/40 border-b border-slate-800/80 grid grid-cols-2 md:grid-cols-5 gap-3 text-xs">
            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">İzlenen Kritik Yapı</span>
              <span className="text-base font-bold text-white font-mono">
                {summary.total_instrumented_structures} Yapı
              </span>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Yeşil (Güvenli)</span>
              <span className="text-base font-bold text-emerald-400 font-mono">
                {summary.green_tag_count}
              </span>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Sarı (Sınırlı)</span>
              <span className="text-base font-bold text-amber-400 font-mono">
                {summary.yellow_tag_count}
              </span>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Kırmızı (Acil Boşalt)</span>
              <span className="text-base font-bold text-rose-400 font-mono">
                {summary.red_tag_count}
              </span>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block">Şebeke Sağlık Endeksi</span>
              <span className="text-base font-bold text-cyan-400 font-mono">
                %{summary.network_health_pct}
              </span>
            </div>
          </div>
        )}

        {/* Navigation Tabs */}
        <div className="px-6 border-b border-slate-800 flex items-center gap-4 bg-slate-950/20 text-xs">
          <button
            onClick={() => setActiveTab('stations')}
            className={`py-3 font-semibold border-b-2 flex items-center gap-1.5 transition-colors ${
              activeTab === 'stations'
                ? 'border-cyan-400 text-cyan-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Building2 className="w-4 h-4" /> Sensör İstasyonları ({stations.length})
          </button>
          <button
            onClick={() => setActiveTab('waveform')}
            className={`py-3 font-semibold border-b-2 flex items-center gap-1.5 transition-colors ${
              activeTab === 'waveform'
                ? 'border-cyan-400 text-cyan-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Waves className="w-4 h-4" /> Dinamik Dalga Formu (Taban vs Çatı PFA)
          </button>
          <button
            onClick={() => setActiveTab('psd')}
            className={`py-3 font-semibold border-b-2 flex items-center gap-1.5 transition-colors ${
              activeTab === 'psd'
                ? 'border-cyan-400 text-cyan-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Zap className="w-4 h-4" /> Modal Frekans Kayması (FFT Spektrumu)
          </button>
        </div>

        {/* Content Body */}
        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {loading ? (
            <div className="flex flex-col items-center justify-center h-56 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-cyan-400 mb-2" />
              SHM IoT ivmeölçer şebekesi sorgulanıyor...
            </div>
          ) : activeTab === 'stations' ? (
            /* Stations Grid */
            <div className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {stations.map((st) => (
                  <div
                    key={st.station_id}
                    onClick={() => setSelectedStationId(st.station_id)}
                    className={`p-4 rounded-xl border transition-all cursor-pointer ${
                      selectedStationId === st.station_id
                        ? 'bg-slate-800/90 border-cyan-500/80 shadow-lg shadow-cyan-950/40'
                        : 'bg-slate-850/50 border-slate-800 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2 mb-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono font-bold text-cyan-400">
                            {st.station_id}
                          </span>
                          <span className="text-xs text-slate-400 font-mono">
                            {st.floors} Kat
                          </span>
                        </div>
                        <h4 className="text-sm font-bold text-white mt-0.5">{st.name}</h4>
                        <span className="text-[11px] text-slate-400 line-clamp-1">
                          {st.structure_type}
                        </span>
                      </div>
                      {getTagBadge(st.safety_tag)}
                    </div>

                    <div className="grid grid-cols-4 gap-2 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80 text-center text-xs mt-3">
                      <div>
                        <span className="text-[10px] text-slate-400 block">Frekans Kayması</span>
                        <span className="font-mono font-bold text-amber-400">
                          -%{st.frequency_drop_pct}
                        </span>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400 block">Rijitlik Koruma</span>
                        <span className="font-mono font-bold text-cyan-400">
                          %{st.stiffness_retention_pct}
                        </span>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400 block">Çatı PFA</span>
                        <span className="font-mono font-bold text-white">
                          {st.roof_pfa_g}g
                        </span>
                      </div>
                      <div>
                        <span className="text-[10px] text-slate-400 block">Öteleme (IDR)</span>
                        <span className={`font-mono font-bold ${st.max_idr_pct >= 1.5 ? 'text-rose-400' : 'text-emerald-400'}`}>
                          %{st.max_idr_pct}
                        </span>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : activeTab === 'waveform' ? (
            /* Time-Series Acceleration Waveform Tab */
            <div className="space-y-4">
              <div className="flex items-center justify-between bg-slate-950/60 p-3 rounded-xl border border-slate-800">
                <div className="flex items-center gap-2">
                  <span className="text-xs text-slate-400">Seçili Yapı:</span>
                  <select
                    value={selectedStationId}
                    onChange={(e) => setSelectedStationId(e.target.value)}
                    className="bg-slate-800 border border-slate-700 rounded px-2.5 py-1 text-xs text-white"
                  >
                    {stations.map((s) => (
                      <option key={s.station_id} value={s.station_id}>
                        {s.station_id} - {s.name}
                      </option>
                    ))}
                  </select>
                </div>
                {selectedStation && getTagBadge(selectedStation.safety_tag)}
              </div>

              {telemetryLoading || !telemetry ? (
                <div className="flex items-center justify-center h-48 text-slate-400 text-xs">
                  <RefreshCw className="w-5 h-5 animate-spin text-cyan-400 mr-2" />
                  Dalga formu hesaplanıyor...
                </div>
              ) : (
                <div className="space-y-4">
                  {/* Waveform Canvas / SVG Visualizer */}
                  <div className="p-4 bg-slate-950/80 rounded-xl border border-slate-800">
                    <div className="flex items-center justify-between text-xs mb-3 text-slate-400">
                      <span className="flex items-center gap-2 font-mono">
                        <span className="w-2.5 h-2.5 rounded-full bg-cyan-400 inline-block" />
                        Çatı Katı İvmesi (PFA: {telemetry.station.roof_pfa_g}g)
                      </span>
                      <span className="flex items-center gap-2 font-mono">
                        <span className="w-2.5 h-2.5 rounded-full bg-amber-400 inline-block" />
                        Zemin Giriş İvmesi (PGA: {telemetry.station.ground_pga_g}g)
                      </span>
                    </div>

                    <div className="h-44 w-full flex items-center justify-center">
                      <svg viewBox="0 0 1000 200" className="w-full h-full overflow-visible">
                        {/* Center zero line */}
                        <line x1="0" y1="100" x2="1000" y2="100" stroke="#334155" strokeWidth="1" strokeDasharray="4 4" />
                        {/* Ground wave */}
                        <path
                          d={telemetry.waveform
                            .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${(i / 99) * 1000} ${100 - pt.ground_acc_g * 65}`)
                            .join(' ')}
                          fill="none"
                          stroke="#f59e0b"
                          strokeWidth="1.5"
                          strokeOpacity="0.85"
                        />
                        {/* Roof wave */}
                        <path
                          d={telemetry.waveform
                            .map((pt, i) => `${i === 0 ? 'M' : 'L'} ${(i / 99) * 1000} ${100 - pt.roof_acc_g * 65}`)
                            .join(' ')}
                          fill="none"
                          stroke="#06b6d4"
                          strokeWidth="2"
                        />
                      </svg>
                    </div>
                  </div>

                  {/* Engineering Diagnostics Notes */}
                  <div className="p-3.5 bg-slate-850/60 rounded-xl border border-slate-800 space-y-1.5 text-xs">
                    <h5 className="font-bold text-white flex items-center gap-1.5 mb-2">
                      <Cpu className="w-3.5 h-3.5 text-cyan-400" />
                      Otomize Mühendislik Teşhis Notları:
                    </h5>
                    {telemetry.engineering_notes.map((note, idx) => (
                      <div key={idx} className="text-slate-300 flex items-start gap-2">
                        <span className="text-cyan-400">•</span>
                        <span>{note}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            /* FFT Power Spectral Density Tab */
            <div className="space-y-4">
              <div className="flex items-center justify-between bg-slate-950/60 p-3 rounded-xl border border-slate-800">
                <div className="flex items-center gap-2">
                  <span className="text-xs text-slate-400">İncelenen Yapı:</span>
                  <select
                    value={selectedStationId}
                    onChange={(e) => setSelectedStationId(e.target.value)}
                    className="bg-slate-800 border border-slate-700 rounded px-2.5 py-1 text-xs text-white"
                  >
                    {stations.map((s) => (
                      <option key={s.station_id} value={s.station_id}>
                        {s.station_id} - {s.name}
                      </option>
                    ))}
                  </select>
                </div>
                {selectedStation && (
                  <div className="text-xs font-mono">
                    <span className="text-slate-400">Frekans Kayması: </span>
                    <strong className="text-rose-400">
                      {selectedStation.baseline_frequency_hz} Hz → {selectedStation.current_frequency_hz} Hz
                    </strong>
                  </div>
                )}
              </div>

              {telemetryLoading || !telemetry ? (
                <div className="flex items-center justify-center h-48 text-slate-400 text-xs">
                  <RefreshCw className="w-5 h-5 animate-spin text-cyan-400 mr-2" />
                  FFT Güç Spektrumu (PSD) hesaplanıyor...
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="p-4 bg-slate-950/80 rounded-xl border border-slate-800">
                    <div className="flex items-center justify-between text-xs mb-3 text-slate-400">
                      <span className="flex items-center gap-2 font-mono">
                        <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 inline-block" />
                        Deprem Öncesi Doğal Frekans (f0: {telemetry.station.baseline_frequency_hz} Hz)
                      </span>
                      <span className="flex items-center gap-2 font-mono">
                        <span className="w-2.5 h-2.5 rounded-full bg-rose-400 inline-block" />
                        Deprem Sonrası Hasarlı Frekans (f1: {telemetry.station.current_frequency_hz} Hz)
                      </span>
                    </div>

                    {/* FFT Bar / Curve visualizer */}
                    <div className="h-44 w-full flex items-end justify-between gap-1 pt-6 px-2">
                      {telemetry.fft_spectrum.map((pt, i) => (
                        <div key={i} className="flex-1 flex items-end justify-center gap-0.5 h-full group relative">
                          <div
                            style={{ height: `${(pt.baseline_psd / 50.0) * 100}%` }}
                            className="w-1 bg-emerald-500/50 rounded-t"
                          />
                          <div
                            style={{ height: `${(pt.current_psd / 50.0) * 100}%` }}
                            className="w-1 bg-rose-500/80 rounded-t"
                          />
                        </div>
                      ))}
                    </div>
                    <div className="flex justify-between text-[10px] text-slate-400 font-mono mt-2 border-t border-slate-800 pt-1">
                      <span>0.0 Hz</span>
                      <span>1.5 Hz</span>
                      <span>3.0 Hz</span>
                      <span>4.5 Hz</span>
                      <span>6.0 Hz</span>
                    </div>
                  </div>

                  <div className="p-3 bg-slate-850/60 rounded-xl border border-slate-800 text-xs text-slate-300">
                    <strong className="text-white block mb-1">Fiziksel Yorum:</strong>
                    Deprem sırasında betonarme elemanlardaki mikro-çatlaklar ve mafsallaşma nedeniyle yapının
                    efektif rijitliği azalmış (stiffness degradation), buna bağlı olarak ilk mod titreşim
                    frekansı sol tarafa (daha düşük frekansa / daha yüksek periyoda) kaymıştır.
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>
            <strong className="text-cyan-400">SİMÜLASYON VERİSİ:</strong> TBDY-2018 ve ATC-20 mühendislik modelleri referans alınarak üretilmiş sentetik dijital ikiz telemetrisidir.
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
