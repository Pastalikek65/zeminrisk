import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Coins,
  Disc,
  Droplets,
  Layers,
  MapPin,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  TrendingUp,
  Wrench,
  X,
  Zap,
} from 'lucide-react';
import {
  RemediatedBoreholeData,
  SoilRemediationTechniqueData,
} from '../types';
import {
  applyGroundRemediation,
  getRemediationTechniques,
} from '../services/api';

interface SoilRemediationModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
  activeRegion?: 'antakya' | 'istanbul';
}

const ANTAKYA_BOREHOLE_CHOICES = [
  { id: 'SK-01', name: 'SK-01 (Asi Taşkın Yatağı / Sümerler)', soilClass: 'ZD' },
  { id: 'SK-02', name: 'SK-02 (Cebrail Ağır Hasar Sektörü)', soilClass: 'ZD' },
  { id: 'SK-03', name: 'SK-03 (Atatürk Parkı & Kıyı Dolgusu)', soilClass: 'ZE' },
  { id: 'SK-04', name: 'SK-04 (Odabaşı - Güzelburç Alüvyon)', soilClass: 'ZD' },
  { id: 'SK-05', name: 'SK-05 (Kurtuluş Tarihi Merkez)', soilClass: 'ZC' },
  { id: 'SK-06', name: 'SK-06 (Habib-i Neccar Yamaç Kireçtaşı)', soilClass: 'ZB' },
];

const ISTANBUL_BOREHOLE_CHOICES = [
  { id: 'IST-SK-01', name: 'IST-SK-01 (Avcılar Ambarlı Sahil)', soilClass: 'ZE' },
  { id: 'IST-SK-02', name: 'IST-SK-02 (Küçükçekmece Gölü Alüvyon)', soilClass: 'ZE' },
  { id: 'IST-SK-03', name: 'IST-SK-03 (Bakırköy Ataköy Kıyı Dolgu)', soilClass: 'ZD' },
  { id: 'IST-SK-04', name: 'IST-SK-04 (Zeytinburnu Veliefendi Sahil)', soilClass: 'ZD' },
];

export const SoilRemediationModal: React.FC<SoilRemediationModalProps> = ({
  isOpen,
  onClose,
  currentPga,
  activeRegion = 'antakya',
}) => {
  const boreholeChoices =
    activeRegion === 'istanbul' ? ISTANBUL_BOREHOLE_CHOICES : ANTAKYA_BOREHOLE_CHOICES;
  const [selectedBoreholeId, setSelectedBoreholeId] = useState<string>(boreholeChoices[0].id);

  useEffect(() => {
    setSelectedBoreholeId(
      activeRegion === 'istanbul' ? ISTANBUL_BOREHOLE_CHOICES[0].id : ANTAKYA_BOREHOLE_CHOICES[0].id
    );
  }, [activeRegion]);
  const [techniques, setTechniques] = useState<SoilRemediationTechniqueData[]>([]);
  const [selectedTechId, setSelectedTechId] = useState<string>('JET_GROUTING');
  const [result, setResult] = useState<RemediatedBoreholeData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  useEffect(() => {
    if (isOpen) {
      getRemediationTechniques().then((data) => {
        setTechniques(data);
        if (data.length > 0 && !selectedTechId) {
          setSelectedTechId(data[0].technique_id);
        }
      });
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    applyGroundRemediation({
      borehole_id: selectedBoreholeId,
      technique_id: selectedTechId,
      pga_g: currentPga,
    })
      .then((res) => setResult(res))
      .finally(() => setLoading(false));
  }, [isOpen, selectedBoreholeId, selectedTechId, currentPga]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-4xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-teal-500/10 border border-teal-500/30 text-teal-400">
              <Disc className="w-5 h-5 animate-spin" style={{ animationDuration: '8s' }} />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                Geoteknik Zemin İyileştirme & Sıvılaşma Önleme Laboratuvarı
                <span className="text-xs px-2 py-0.5 rounded-full bg-teal-500/20 text-teal-300 border border-teal-500/40 font-mono">
                  Youd (2001) / Iwasaki LPI
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Sondaj Katmanlarında Jet Grouting, Taş Kolon ve DSM Simülasyonu ile Vs30 ve Güvenlik Katsayısı Artırımı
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

        {/* Borehole & Technique Selectors */}
        <div className="px-6 py-3.5 bg-slate-950/50 border-b border-slate-800 flex flex-wrap gap-4 items-center justify-between text-xs">
          <div className="flex items-center gap-2">
            <span className="text-slate-400 font-semibold flex items-center gap-1">
              <MapPin className="w-3.5 h-3.5 text-teal-400" />
              Hedef Sondaj:
            </span>
            <select
              value={selectedBoreholeId}
              onChange={(e) => setSelectedBoreholeId(e.target.value)}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 font-medium cursor-pointer"
            >
              {boreholeChoices.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} [{b.soilClass}]
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-slate-400 font-semibold flex items-center gap-1">
              <Wrench className="w-3.5 h-3.5 text-amber-400" />
              İyileştirme Metodu:
            </span>
            <select
              value={selectedTechId}
              onChange={(e) => setSelectedTechId(e.target.value)}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-slate-200 font-medium cursor-pointer"
            >
              {techniques.map((t) => (
                <option key={t.technique_id} value={t.technique_id}>
                  {t.name.split(' (')[0]}
                </option>
              ))}
            </select>
          </div>

          <span className="text-slate-400 text-[11px] font-mono">
            Sismik İvme: <strong className="text-amber-400">{currentPga.toFixed(2)}g</strong>
          </span>
        </div>

        {/* Content Area */}
        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {loading || !result ? (
            <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-teal-400 mb-2" />
              Katman gerilme transferleri ve Youd (2001) FS_liq eğrisi çözümleniyor...
            </div>
          ) : (
            <>
              {/* Comparative Before / After Metrics Row */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                  <span className="text-slate-400">Vs30 Kayma Dalgası Hızı</span>
                  <div className="flex items-center gap-2 mt-1">
                    <span className="text-sm font-mono text-slate-400 line-through">
                      {result.baseline_vs30_ms}
                    </span>
                    <ArrowRight className="w-3.5 h-3.5 text-teal-400" />
                    <span className="text-base font-extrabold text-teal-300 font-mono">
                      {result.remediated_vs30_ms} m/s
                    </span>
                  </div>
                  <span className="text-[10px] text-teal-400/80">Harmonik Ağırlıklı Ortalama</span>
                </div>

                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                  <span className="text-slate-400">TBDY-2018 Zemin Sınıfı</span>
                  <div className="flex items-center gap-2 mt-1">
                    <span className="text-sm font-mono text-rose-400 font-bold">
                      {result.baseline_tbdy_class}
                    </span>
                    <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />
                    <span className="text-base font-extrabold text-emerald-400 font-mono">
                      {result.remediated_tbdy_class}
                    </span>
                  </div>
                  <span className="text-[10px] text-emerald-400/80">Deprem Tasarım Sınıfı İyileşti</span>
                </div>

                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                  <span className="text-slate-400">Iwasaki Sıvılaşma İndeksi (LPI)</span>
                  <div className="flex items-center gap-2 mt-1">
                    <span className="text-sm font-mono text-rose-400 line-through">
                      {result.baseline_lpi.toFixed(1)}
                    </span>
                    <ArrowRight className="w-3.5 h-3.5 text-emerald-400" />
                    <span className="text-base font-extrabold text-emerald-400 font-mono">
                      {result.remediated_lpi.toFixed(1)}
                    </span>
                  </div>
                  <span className="text-[10px] text-emerald-400/80">LPI &lt; 5.0 (Güvenli)</span>
                </div>

                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800 text-xs">
                  <span className="text-slate-400 flex items-center gap-1">
                    <Coins className="w-3.5 h-3.5 text-amber-400" />
                    Tahmini İyileştirme Bedeli
                  </span>
                  <div className="text-base font-extrabold text-amber-400 font-mono mt-1">
                    {(result.estimated_cost_per_borehole_try / 1_000).toLocaleString('tr-TR')}k ₺
                  </div>
                  <span className="text-[10px] text-slate-400 font-mono">10x10m Temel / 20m Derinlik</span>
                </div>
              </div>

              {/* Success Badge */}
              <div className="p-3.5 bg-emerald-950/30 border border-emerald-800/60 rounded-xl flex items-center gap-3 text-xs text-emerald-200">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                <div>
                  <h4 className="font-bold text-white uppercase tracking-wider mb-0.5">
                    {result.applied_technique_name} Başarıyla Uygulandı
                  </h4>
                  <p className="text-slate-300 leading-relaxed text-[11px]">
                    Sondaj zemin tabakalarındaki gevşek suya doygun kum ve silt katmanları rijit ve geçirgen kolonlarla takviye edilmiştir.
                    Eski Tehlike Seviyesi: <strong className="text-rose-400">{result.baseline_hazard}</strong> &rarr; Yeni Seviye: <strong className="text-emerald-400">{result.remediated_hazard}</strong>.
                  </p>
                </div>
              </div>

              {/* Layer-by-Layer Improvement Table */}
              <div className="space-y-2">
                <h4 className="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-2">
                  <Layers className="w-4 h-4 text-teal-400" />
                  Tabaka Bazlı Güvenlik Katsayısı (FS_liq) Karşılaştırma Tablosu
                </h4>

                <div className="overflow-x-auto rounded-xl border border-slate-800">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-950/80 text-slate-400 border-b border-slate-800">
                      <tr>
                        <th className="p-2.5">Derinlik</th>
                        <th className="p-2.5">Zemin Türü</th>
                        <th className="p-2.5">Vs (Önce &rarr; Sonra)</th>
                        <th className="p-2.5">FS_liq (Önceki)</th>
                        <th className="p-2.5">FS_liq (İyileştirilmiş)</th>
                        <th className="p-2.5 text-right">Durum</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800 bg-slate-850/40">
                      {result.fs_liq_improvement_summary.map((row, idx) => (
                        <tr key={idx} className="hover:bg-slate-800/40">
                          <td className="p-2.5 font-mono text-slate-300">{row.depth_range}</td>
                          <td className="p-2.5 text-slate-300 font-medium">{row.soil_type}</td>
                          <td className="p-2.5 font-mono text-teal-400">
                            {row.vs_before} &rarr; <strong className="text-white">{row.vs_after} m/s</strong>
                          </td>
                          <td className="p-2.5 font-mono">
                            <span className={row.fs_before < 1.0 ? 'text-rose-400 font-bold' : 'text-slate-400'}>
                              {row.fs_before.toFixed(2)}
                            </span>
                          </td>
                          <td className="p-2.5 font-mono">
                            <span className="text-emerald-400 font-bold">{row.fs_after.toFixed(2)}</span>
                          </td>
                          <td className="p-2.5 text-right">
                            {row.is_liquefiable_after ? (
                              <span className="text-amber-400 text-[10px] font-bold">Kritik</span>
                            ) : (
                              <span className="text-emerald-400 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/30">
                                Güvenli (FS &gt; 1.25)
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>Sıvılaşma analizleri TBDY-2018 Bölüm 16 ve Youd et al. (2001) NCEER kriterleriyle hesaplanır.</span>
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
