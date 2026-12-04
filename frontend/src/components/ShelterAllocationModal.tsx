import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  Building,
  CheckCircle,
  Clock,
  Compass,
  Droplet,
  HeartPulse,
  Home,
  Navigation,
  RefreshCw,
  Truck,
  Users,
  Utensils,
  X,
  Zap,
} from 'lucide-react';
import { ShelterOptimizationPlanData } from '../types';
import { getShelterOptimization } from '../services/api';

interface ShelterAllocationModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
  activeRegion?: 'antakya' | 'istanbul';
  magnitude?: number;
}

export const ShelterAllocationModal: React.FC<ShelterAllocationModalProps> = ({
  isOpen,
  onClose,
  currentPga,
  activeRegion = 'antakya',
  magnitude,
}) => {
  const [plan, setPlan] = useState<ShelterOptimizationPlanData | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [filterType, setFilterType] = useState<string>('ALL');

  useEffect(() => {
    if (!isOpen) return;
    setLoading(true);
    setError(null);
    getShelterOptimization(currentPga, activeRegion, magnitude)
      .then((res) => {
        if (!res) throw new Error('Barınma optimizasyon planı oluşturulamadı.');
        setPlan(res);
      })
      .catch((err) => setError(err.message || 'Optimizasyon hatası'))
      .finally(() => setLoading(false));
  }, [isOpen, currentPga, activeRegion, magnitude]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-5xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-400">
              <Home className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                Acil Tahliye & Barınma Alanı Dağıtım Optimizasyonu
                <span className="text-xs px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/40 font-mono">
                  AFAD / SPHERE STANDARDS
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                {activeRegion === 'istanbul' ? 'İstanbul' : 'Antakya'} • Enkaz sokak tıkanıklıkları, kapasite sınırları ve yürüme mesafesine göre optimize edilmiş çadır kent tahsisi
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

        {/* Global KPIs Bar */}
        {plan && (
          <div className="px-6 py-3.5 bg-slate-950/40 border-b border-slate-800/80 grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block flex items-center gap-1">
                <Users className="w-3 h-3 text-indigo-400" /> Tahliye Edilen Nüfus
              </span>
              <span className="text-base font-bold text-white font-mono">
                {plan.total_displaced_population.toLocaleString('tr-TR')} Kişi
              </span>
              <span className="text-[10px] text-slate-400 block mt-0.5">
                Kapasite: {plan.total_camp_capacity.toLocaleString('tr-TR')}
              </span>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block flex items-center gap-1">
                <Home className="w-3 h-3 text-cyan-400" /> Genel Çadır Doluluğu
              </span>
              <span className={`text-base font-bold font-mono ${plan.global_occupancy_pct >= 85 ? 'text-rose-400' : 'text-emerald-400'}`}>
                %{plan.global_occupancy_pct}
              </span>
              <span className="text-[10px] text-slate-400 block mt-0.5">
                Açık Kalan: {plan.unassigned_deficit_people} kişi
              </span>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block flex items-center gap-1">
                <Droplet className="w-3 h-3 text-cyan-400" /> Günlük İçme Suyu
              </span>
              <span className="text-base font-bold text-cyan-400 font-mono">
                {(plan.daily_potable_water_liters_needed / 1000).toFixed(0)} Ton / Gün
              </span>
              <span className="text-[10px] text-slate-400 block mt-0.5">
                Sphere: 15 L / kişi / gün
              </span>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-850/60 border border-slate-800">
              <span className="text-[10px] text-slate-400 block flex items-center gap-1">
                <Utensils className="w-3 h-3 text-amber-400" /> Sıcak Yemek Kumanyası
              </span>
              <span className="text-base font-bold text-amber-400 font-mono">
                {plan.daily_food_rations_needed.toLocaleString('tr-TR')} Öğün
              </span>
              <span className="text-[10px] text-slate-400 block mt-0.5">
                3 öğün / kişi / gün
              </span>
            </div>
          </div>
        )}

        {/* Content Body */}
        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {loading || !plan ? (
            <div className="flex flex-col items-center justify-center h-56 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-indigo-400 mb-2" />
              Kapasite kısıtlı en-kısa-yol barınma eşleştirme algoritması çözülüyor...
            </div>
          ) : (
            <div className="space-y-5">
              {/* Critical Warnings */}
              {plan.critical_warnings.length > 0 && (
                <div className="p-3.5 bg-rose-500/10 border border-rose-500/30 rounded-xl space-y-1.5 text-xs text-rose-300">
                  <div className="flex items-center gap-2 font-bold text-rose-400">
                    <AlertCircle className="w-4 h-4" />
                    Kritik Tahliye & Barınma Uyarıları:
                  </div>
                  {plan.critical_warnings.map((w, i) => (
                    <div key={i} className="ml-6 flex items-start gap-1.5">
                      <span>•</span>
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              )}

              {/* Official Shelter Camps Roster */}
              <div>
                <h4 className="text-xs font-bold text-white uppercase tracking-wider mb-3 flex items-center gap-2">
                  <Building className="w-4 h-4 text-indigo-400" />
                  AFAD & Kızılay Resmi Geçici Barınma Yerleşkeleri ({plan.camps.length} Saha)
                </h4>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
                  {plan.camps.map((camp) => (
                    <div
                      key={camp.camp_id}
                      className="p-3.5 bg-slate-850/60 rounded-xl border border-slate-800 space-y-2.5"
                    >
                      <div className="flex items-start justify-between">
                        <div>
                          <span className="text-[10px] font-mono text-indigo-400 font-bold">
                            {camp.camp_id} • {camp.location_type}
                          </span>
                          <h5 className="text-xs font-bold text-white mt-0.5 line-clamp-1">
                            {camp.name}
                          </h5>
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold font-mono ${
                            camp.status === 'MÜSAİT'
                              ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                              : 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                          }`}
                        >
                          {camp.status} (%{camp.occupancy_pct})
                        </span>
                      </div>

                      {/* Capacity progress bar */}
                      <div className="w-full bg-slate-800 h-2 rounded-full overflow-hidden">
                        <div
                          style={{ width: `${Math.min(100, camp.occupancy_pct)}%` }}
                          className={`h-full rounded-full ${
                            camp.occupancy_pct >= 90
                              ? 'bg-rose-500'
                              : camp.occupancy_pct >= 75
                              ? 'bg-amber-500'
                              : 'bg-emerald-500'
                          }`}
                        />
                      </div>

                      <div className="grid grid-cols-2 gap-2 text-[11px] bg-slate-950/60 p-2 rounded-lg border border-slate-800/80">
                        <div>
                          <span className="text-[10px] text-slate-400 block">Yerleşen / Kapasite</span>
                          <span className="font-mono font-bold text-white">
                            {camp.current_assigned_people.toLocaleString('tr-TR')} / {camp.total_capacity_people.toLocaleString('tr-TR')}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Çadır / Konteyner</span>
                          <span className="font-mono font-bold text-cyan-400">
                            {camp.tent_container_count} Adet
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Sahra Yatağı</span>
                          <span className="font-mono font-bold text-amber-400">
                            {camp.field_hospital_beds} Yatak
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">Su Deposu / Jeneratör</span>
                          <span className="font-mono font-bold text-slate-200">
                            {camp.potable_water_tanks_m3}m³ • {camp.generator_kva}kVA
                          </span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Neighborhood Allocation Assignments Matrix */}
              <div>
                <h4 className="text-xs font-bold text-white uppercase tracking-wider mb-3 flex items-center gap-2">
                  <Navigation className="w-4 h-4 text-cyan-400" />
                  Mahalle Bazlı Tahliye ve Kamp Eşleştirme Matrisi
                </h4>
                <div className="bg-slate-950/70 rounded-xl border border-slate-800 overflow-hidden text-xs">
                  <table className="w-full text-left">
                    <thead className="bg-slate-900/80 text-[10px] text-slate-400 uppercase font-mono">
                      <tr>
                        <th className="px-4 py-2.5">Tahliye Olan Mahalle</th>
                        <th className="px-4 py-2.5">Atanan Barınma Kampı</th>
                        <th className="px-4 py-2.5 text-right">Tahsis Nüfus</th>
                        <th className="px-4 py-2.5 text-right">Mesafe (Kuş Uçuşu)</th>
                        <th className="px-4 py-2.5 text-right">Tahmini Yürüme</th>
                        <th className="px-4 py-2.5 text-center">Enkaz Tıkanıklık Riski</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/60 font-mono">
                      {plan.assignments.map((asgn, i) => (
                        <tr key={i} className="hover:bg-slate-800/40">
                          <td className="px-4 py-2.5 font-bold text-white font-sans">
                            {asgn.neighborhood_name}
                          </td>
                          <td className="px-4 py-2.5 text-indigo-300 font-sans">
                            {asgn.assigned_camp_name}
                          </td>
                          <td className="px-4 py-2.5 text-right font-bold text-emerald-400">
                            {asgn.allocated_people.toLocaleString('tr-TR')} kişi
                          </td>
                          <td className="px-4 py-2.5 text-right text-slate-300">
                            {asgn.straight_line_dist_km} km
                          </td>
                          <td className="px-4 py-2.5 text-right text-amber-400 font-bold">
                            ~{asgn.est_walking_time_mins} dk
                          </td>
                          <td className="px-4 py-2.5 text-center">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                                asgn.debris_risk_penalty >= 1.5
                                  ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40'
                                  : 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                              }`}
                            >
                              x{asgn.debris_risk_penalty} Gecikme
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>
            <strong className="text-indigo-400">SİMÜLASYON VERİSİ:</strong> UN SPHERE asgari insani yardım standartları ve yöneylem araştırması kapasite kısıtlı modelidir.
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

