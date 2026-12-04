import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Building,
  CheckCircle2,
  Compass,
  Dog,
  Eye,
  HeartPulse,
  Radio,
  RefreshCw,
  ShieldAlert,
  Users,
  Video,
  Wrench,
  X,
  Zap,
} from 'lucide-react';
import { UsarIncidentBoardData } from '../types';
import { getUsarIncidentBoard } from '../services/api';

interface UsarCommanderModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
  activeRegion?: 'antakya' | 'istanbul';
  magnitude?: number;
}

export const UsarCommanderModal: React.FC<UsarCommanderModalProps> = ({
  isOpen,
  onClose,
  currentPga,
  activeRegion = 'antakya',
  magnitude,
}) => {
  const [board, setBoard] = useState<UsarIncidentBoardData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<'sectors' | 'squads'>('sectors');

  useEffect(() => {
    if (isOpen) {
      setLoading(true);
      getUsarIncidentBoard(currentPga, activeRegion, magnitude)
        .then((data) => setBoard(data))
        .finally(() => setLoading(false));
    }
  }, [isOpen, currentPga, activeRegion, magnitude]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-5xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400">
              <Radio className="w-5 h-5 animate-pulse" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                INSARAG / AFAD Arama-Kurtarma (USAR) Saha Komuta Paneli
                <span className="text-xs px-2 py-0.5 rounded-full bg-red-500/20 text-red-300 border border-red-500/40 font-mono">
                  Canlı Olay Yönetimi
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                {activeRegion === 'istanbul' ? 'İstanbul' : 'Antakya'} Altın Saat H3 Sektörleri, Enkaz Altı Sinyalleri ve USAR Ekip Dağılımı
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

        {/* Executive KPI Strip */}
        {board && (
          <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 px-6 py-3.5 bg-slate-950/50 border-b border-slate-800/80 text-xs">
            <div className="p-2 bg-slate-900 rounded-xl border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1 text-[11px]">
                <HeartPulse className="w-3.5 h-3.5 text-emerald-400" />
                Canlı Kurtarılan
              </div>
              <div className="text-base font-extrabold text-emerald-400 font-mono mt-0.5">
                {board.executive_kpis.total_rescued_alive} kişi
              </div>
            </div>

            <div className="p-2 bg-slate-900 rounded-xl border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1 text-[11px]">
                <Radio className="w-3.5 h-3.5 text-amber-400" />
                Akustik Sinyal
              </div>
              <div className="text-base font-extrabold text-amber-300 font-mono mt-0.5">
                {board.executive_kpis.confirmed_acoustic_pings_pending} odak
              </div>
            </div>

            <div className="p-2 bg-slate-900 rounded-xl border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1 text-[11px]">
                <Users className="w-3.5 h-3.5 text-sky-400" />
                Saha Personeli
              </div>
              <div className="text-base font-extrabold text-white font-mono mt-0.5">
                {board.executive_kpis.total_field_personnel} kişi
              </div>
            </div>

            <div className="p-2 bg-slate-900 rounded-xl border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1 text-[11px]">
                <Dog className="w-3.5 h-3.5 text-cyan-400" />
                K9 Arama Köpeği
              </div>
              <div className="text-base font-extrabold text-cyan-300 font-mono mt-0.5">
                {board.executive_kpis.total_k9_search_dogs} köpek
              </div>
            </div>

            <div className="p-2 bg-slate-900 rounded-xl border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1 text-[11px]">
                <Wrench className="w-3.5 h-3.5 text-orange-400" />
                Ağır Vinç
              </div>
              <div className="text-base font-extrabold text-orange-400 font-mono mt-0.5">
                {board.executive_kpis.total_heavy_cranes_deployed} adet
              </div>
            </div>

            <div className="p-2 bg-slate-900 rounded-xl border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1 text-[11px]">
                <Video className="w-3.5 h-3.5 text-purple-400" />
                Termal Drone
              </div>
              <div className="text-base font-extrabold text-purple-300 font-mono mt-0.5">
                %{board.executive_kpis.avg_drone_recon_coverage_pct}
              </div>
            </div>
          </div>
        )}

        {/* Tab Controls */}
        <div className="flex border-b border-slate-800 px-6 bg-slate-950/40">
          <button
            onClick={() => setActiveTab('sectors')}
            className={`py-3 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'sectors'
                ? 'border-red-500 text-red-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Building className="w-3.5 h-3.5" />
            Sektör Durum Raporları (4 Sektör)
          </button>
          <button
            onClick={() => setActiveTab('squads')}
            className={`py-3 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'squads'
                ? 'border-red-500 text-red-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Users className="w-3.5 h-3.5" />
            Görevdeki Ağır/Orta Ekipler (Madenciler & USAR)
          </button>
        </div>

        {/* Content Body */}
        <div className="p-6 overflow-y-auto space-y-4 flex-1">
          {loading || !board ? (
            <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-red-400 mb-2" />
              Sektör arama-kurtarma telemetrisi ve telsiz çağrıları güncelleniyor...
            </div>
          ) : activeTab === 'sectors' ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {board.sectors.map((sec) => (
                <div
                  key={sec.sector_id}
                  className="p-4 rounded-xl bg-slate-850/70 border border-slate-800 hover:border-slate-700 transition-all space-y-3"
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-red-500/10 text-red-300 border border-red-500/30">
                        {sec.sector_id}
                      </span>
                      <h4 className="text-sm font-bold text-white mt-1">{sec.name}</h4>
                    </div>

                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                        sec.priority_level === 'IMMEDIATE_LIFE_SAFETY'
                          ? 'bg-rose-500/20 text-rose-300 border-rose-500/40 animate-pulse'
                          : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                      }`}
                    >
                      {sec.priority_level}
                    </span>
                  </div>

                  <div className="grid grid-cols-3 gap-2 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80 text-xs">
                    <div>
                      <div className="text-[10px] text-slate-400">Yıkık Bina</div>
                      <div className="font-bold text-rose-400 font-mono mt-0.5">
                        {sec.collapsed_structures} yapı
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">Canlı Sinyal</div>
                      <div className="font-bold text-amber-300 font-mono mt-0.5">
                        {sec.confirmed_acoustic_signals} canlı
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">Kurtarılan</div>
                      <div className="font-bold text-emerald-400 font-mono mt-0.5">
                        {sec.rescued_alive_count} kişi
                      </div>
                    </div>
                  </div>

                  <div className="text-xs text-slate-300 space-y-1">
                    <div className="text-[11px] text-slate-400">
                      Görevdeki Ekipler: <strong className="text-slate-200">{sec.active_squad_names.join(', ')}</strong>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-400 pt-1 border-t border-slate-800/60">
                      <span>Termal Drone Taraması: <strong className="text-white">%{sec.drone_thermal_coverage_pct}</strong></span>
                      <span>Ağır Vinç: <strong className="text-orange-400">{sec.cranes_on_site} adet</strong></span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-3">
              {board.squads.map((sq) => (
                <div
                  key={sq.squad_id}
                  className="p-4 rounded-xl bg-slate-850/70 border border-slate-800 flex items-center justify-between gap-4"
                >
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-lg bg-slate-800 border border-slate-700 text-sky-400">
                      <Users className="w-5 h-5" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h4 className="text-sm font-bold text-white">{sq.name}</h4>
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                          {sq.equipment_tier} Seviye
                        </span>
                      </div>
                      <div className="flex items-center gap-3 text-xs text-slate-400 mt-1">
                        <span>{sq.personnel_count} Uzman Personel</span>
                        <span>•</span>
                        <span>{sq.k9_dogs_count} K9 Köpeği</span>
                        <span>•</span>
                        <span className="font-mono text-cyan-400">Telsiz: {sq.contact_callsign}</span>
                      </div>
                    </div>
                  </div>

                  <div className="text-right">
                    <span
                      className={`text-[10px] font-bold px-2.5 py-1 rounded-full border ${
                        sq.status === 'EXTRACTION_UNDERWAY'
                          ? 'bg-amber-500/20 text-amber-300 border-amber-500/40 animate-pulse'
                          : 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                      }`}
                    >
                      {sq.status}
                    </span>
                    <div className="text-[10px] text-slate-400 mt-1">Sektör: {sq.assigned_sector_id}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>Protokoller Birleşmiş Milletler INSARAG Arama ve Kurtarma Kılavuzu ile tam uyumludur.</span>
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
