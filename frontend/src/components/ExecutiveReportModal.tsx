import React, { useEffect, useState } from 'react';
import { ExecutiveReportData } from '../types';
import { fetchExecutiveReport } from '../services/api';
import {
  X,
  Printer,
  Shield,
  AlertTriangle,
  Building2,
  Users,
  Truck,
  HeartPulse,
  DollarSign,
  Compass,
  FileCheck,
} from 'lucide-react';

interface ExecutiveReportModalProps {
  pgaG: number;
  scenarioName: string;
  activeRegion?: 'antakya' | 'istanbul';
  magnitude?: number;
  onClose: () => void;
}

export const ExecutiveReportModal: React.FC<ExecutiveReportModalProps> = ({
  pgaG,
  scenarioName,
  activeRegion = 'antakya',
  magnitude,
  onClose,
}) => {
  const [report, setReport] = useState<ExecutiveReportData | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    setLoading(true);
    fetchExecutiveReport(pgaG, scenarioName, activeRegion, magnitude)
      .then((data) => setReport(data))
      .catch((err) => console.error('Failed to load executive report:', err))
      .finally(() => setLoading(false));
  }, [pgaG, scenarioName, activeRegion, magnitude]);

  const handlePrint = () => {
    window.print();
  };

  if (!report && loading) {
    return (
      <div className="modal-overlay">
        <div className="modal-container p-8 text-center text-slate-300">
          <div className="animate-spin w-8 h-8 border-2 border-cyan-400 border-t-transparent rounded-full mx-auto mb-3"></div>
          <span>Afet Değerlendirme Raporu Derleniyor...</span>
        </div>
      </div>
    );
  }

  if (!report) return null;

  return (
    <div className="modal-overlay">
      <div className="modal-container max-w-5xl max-h-[94vh] overflow-hidden flex flex-col bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl backdrop-blur-xl">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-700/70 bg-slate-950/90">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-400">
              <Shield className="w-6 h-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-lg font-bold text-white tracking-wide">
                  Afet Müdahale ve Hasar Değerlendirme Raporu
                </h2>
                <span className="text-[11px] px-2 py-0.5 rounded bg-rose-500/20 text-rose-300 font-semibold border border-rose-500/30">
                  RESMİ AFET RAPORU
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                {report.scenario_name} • Rapor Tarihi: {report.generation_timestamp}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handlePrint}
              className="px-3 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow-lg shadow-cyan-600/20 transition-all"
            >
              <Printer className="w-4 h-4" />
              <span>Yazdır / PDF İndir</span>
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
          {/* Executive Overview KPI Grid */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3.5">
            <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700/60 flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-rose-500/10 text-rose-400 border border-rose-500/20">
                <Building2 className="w-5 h-5" />
              </div>
              <div>
                <span className="text-[11px] text-slate-400 block font-medium">Yıkık & Ağır Hasarlı</span>
                <span className="text-xl font-bold font-mono text-rose-400">
                  %{report.collapse_rate_percent}{' '}
                  <span className="text-xs text-slate-400 font-normal">
                    ({report.damage_distribution['D4_Collapse'] || 0} bina)
                  </span>
                </span>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700/60 flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-amber-500/10 text-amber-400 border border-amber-500/20">
                <Truck className="w-5 h-5" />
              </div>
              <div>
                <span className="text-[11px] text-slate-400 block font-medium">Tahmini Enkaz Hacmi</span>
                <span className="text-xl font-bold font-mono text-amber-300">
                  {(report.debris_volume_m3 / 1000).toFixed(0)}k m³
                </span>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700/60 flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
                <Users className="w-5 h-5" />
              </div>
              <div>
                <span className="text-[11px] text-slate-400 block font-medium">Acil Barınma / Konteyner</span>
                <span className="text-xl font-bold font-mono text-cyan-400">
                  {report.required_tents_containers}{' '}
                  <span className="text-xs text-slate-400 font-normal">ünite</span>
                </span>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700/60 flex items-center gap-3">
              <div className="p-2.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                <DollarSign className="w-5 h-5" />
              </div>
              <div>
                <span className="text-[11px] text-slate-400 block font-medium">Doğrudan İktisadi Kayıp</span>
                <span className="text-xl font-bold font-mono text-emerald-400">
                  ₺{(report.direct_economic_loss_try / 1000000).toFixed(0)}M
                </span>
              </div>
            </div>
          </div>

          {/* Search and Rescue (SAR) Directives */}
          <div className="p-4 rounded-xl bg-slate-800/50 border border-slate-700/50 space-y-3">
            <h3 className="text-sm font-bold text-slate-200 flex items-center gap-2">
              <Compass className="w-4 h-4 text-cyan-400" />
              <span>Öncelikli Arama-Kurtarma (SAR) ve Müdahale Sektörleri</span>
            </h3>
            <div className="space-y-2.5">
              {report.sar_priority_zones.map((zone) => (
                <div
                  key={zone.zone_id}
                  className="p-3.5 rounded-lg bg-slate-900/70 border border-slate-700/60 flex flex-col md:flex-row md:items-center justify-between gap-3 text-xs"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-white text-sm">{zone.name}</span>
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        zone.urgency_level.includes('SEVİYE 1')
                          ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                          : 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                      }`}>
                        {zone.urgency_level}
                      </span>
                    </div>
                    <p className="text-slate-400">{zone.recommended_action}</p>
                  </div>
                  <div className="flex items-center gap-4 shrink-0 font-mono text-slate-300 bg-slate-800/60 px-3 py-1.5 rounded-lg border border-slate-700/40">
                    <div>
                      <span className="text-[10px] text-slate-500 block">Yıkık Bina:</span>
                      <span className="font-bold text-rose-400">{zone.collapsed_buildings}</span>
                    </div>
                    <div>
                      <span className="text-[10px] text-slate-500 block">Enkaz Altı Tahmini:</span>
                      <span className="font-bold text-amber-300">{zone.estimated_trapped} kişi</span>
                    </div>
                    <div>
                      <span className="text-[10px] text-slate-500 block">İş Makinesi İhtiyacı:</span>
                      <span className="font-bold text-cyan-400">{zone.heavy_machinery_required} adet</span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Critical Facilities and Lifelines Status */}
          <div className="p-4 rounded-xl bg-slate-800/50 border border-slate-700/50 space-y-3">
            <h3 className="text-sm font-bold text-slate-200 flex items-center gap-2">
              <HeartPulse className="w-4 h-4 text-rose-400" />
              <span>Kritik Sağlık, İtfaiye ve Ulaşım Altyapısı Durumu</span>
            </h3>
            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="p-3 rounded-lg bg-emerald-950/30 border border-emerald-500/30">
                <span className="text-[11px] text-emerald-300 block">Tam Operasyonel</span>
                <span className="text-lg font-bold font-mono text-emerald-400">
                  {report.critical_facilities_summary.breakdown.operational} Tesis
                </span>
              </div>
              <div className="p-3 rounded-lg bg-amber-950/30 border border-amber-500/30">
                <span className="text-[11px] text-amber-300 block">Kısmi Hizmet / Kesintili</span>
                <span className="text-lg font-bold font-mono text-amber-400">
                  {report.critical_facilities_summary.breakdown.warning} Tesis
                </span>
              </div>
              <div className="p-3 rounded-lg bg-rose-950/30 border border-rose-500/30">
                <span className="text-[11px] text-rose-300 block">Kritik Hasarlı / Devre Dışı</span>
                <span className="text-lg font-bold font-mono text-rose-400">
                  {report.critical_facilities_summary.breakdown.critical} Tesis
                </span>
              </div>
            </div>
          </div>

          {/* Action Recommendations */}
          <div className="p-4 rounded-xl bg-slate-800/40 border border-slate-700/40 text-xs space-y-2">
            <span className="font-bold text-slate-300 block flex items-center gap-1.5">
              <FileCheck className="w-4 h-4 text-emerald-400" />
              <span>Makam Oluru ve Koordinasyon Talimatları:</span>
            </span>
            <ul className="list-disc list-inside space-y-1 text-slate-400 leading-relaxed">
              <li>Asi Nehri batı sahil yolu boyunca enkaz kapanmaları nedeniyle ağır iş makineleri Atatürk Caddesi - Çevre Yolu koridorundan sevk edilmelidir.</li>
              <li>Sıvılaşma tespit edilen Asi taşkın yatağındaki orta hasarlı yapılara artçı şok riski nedeniyle kesinlikle girilmemeli, güvenlik çemberine alınmalıdır.</li>
              <li>Atatürk Parkı ve Fuar Alanı konteyner sahalarına ivedilikle içme suyu şebekesi ve sahra jeneratörleri konuşlandırılmalıdır.</li>
            </ul>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 bg-slate-950/80 border-t border-slate-800 flex justify-between items-center text-xs text-slate-400">
          <span>ZeminRisk Afet Bilgi Sistemi • OGC API / ISO-19168 Uyumlu</span>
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

