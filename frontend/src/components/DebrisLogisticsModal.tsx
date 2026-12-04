import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  CheckCircle,
  Clock,
  Compass,
  Droplets,
  Fuel,
  MapPin,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Truck,
  Wrench,
  X,
} from 'lucide-react';
import { DebrisLogisticsResponse } from '../types';
import { getDebrisLogistics } from '../services/api';

interface DebrisLogisticsModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
  activeRegion?: 'antakya' | 'istanbul';
  magnitude?: number;
}

export const DebrisLogisticsModal: React.FC<DebrisLogisticsModalProps> = ({
  isOpen,
  onClose,
  currentPga,
  activeRegion = 'antakya',
  magnitude,
}) => {
  const [data, setData] = useState<DebrisLogisticsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<'sectors' | 'facilities' | 'fleet'>('sectors');

  useEffect(() => {
    if (isOpen) {
      setLoading(true);
      getDebrisLogistics(currentPga, activeRegion, magnitude)
        .then((res) => setData(res))
        .finally(() => setLoading(false));
    }
  }, [isOpen, currentPga, activeRegion, magnitude]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-4xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-orange-500/10 border border-orange-500/30 text-orange-400">
              <Truck className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                Enkaz Kaldırma Lojistiği & İş Makinesi Sevk Planlayıcı
                <span className="text-xs px-2 py-0.5 rounded-full bg-orange-500/20 text-orange-300 border border-orange-500/40 font-mono">
                  FEMA / HAZUS Model
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                {activeRegion === 'istanbul' ? 'İstanbul' : 'Antakya'} H3 Enkaz Hacmi, Kamyon/Ekskavatör İhtiyacı ve Döküm Sahası Kapasiteleri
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

        {/* Top Summary Banner */}
        {data && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 px-6 py-3.5 bg-slate-950/50 border-b border-slate-800/80 text-xs">
            <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1.5">
                <Trash2 className="w-3.5 h-3.5 text-orange-400" />
                Toplam Enkaz Hacmi
              </div>
              <div className="text-base font-extrabold text-orange-400 font-mono mt-1">
                {(data.total_debris_m3 / 1000).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}k m³
              </div>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1.5">
                <Archive className="w-3.5 h-3.5 text-amber-400" />
                Toplam Enkaz Ağırlığı
              </div>
              <div className="text-base font-extrabold text-amber-300 font-mono mt-1">
                {(data.total_debris_tons / 1000).toLocaleString('tr-TR', { maximumFractionDigits: 1 })}k ton
              </div>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1.5">
                <Truck className="w-3.5 h-3.5 text-sky-400" />
                Gereken Kamyon (30 Gün)
              </div>
              <div className="text-base font-extrabold text-sky-300 font-mono mt-1">
                {data.fleet_totals_30d.dump_trucks_15m3} araç
              </div>
            </div>

            <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-800">
              <div className="text-slate-400 flex items-center gap-1.5">
                <Fuel className="w-3.5 h-3.5 text-rose-400" />
                Günlük Mazot İhtiyacı
              </div>
              <div className="text-base font-extrabold text-rose-400 font-mono mt-1">
                {data.fleet_totals_30d.estimated_daily_diesel_liters.toLocaleString('tr-TR')} L/gün
              </div>
            </div>
          </div>
        )}

        {/* Navigation Tabs */}
        <div className="flex border-b border-slate-800 px-6 bg-slate-950/30">
          <button
            onClick={() => setActiveTab('sectors')}
            className={`py-2.5 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'sectors'
                ? 'border-orange-500 text-orange-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <MapPin className="w-3.5 h-3.5" />
            Sektör Sevk Planları
          </button>
          <button
            onClick={() => setActiveTab('facilities')}
            className={`py-2.5 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'facilities'
                ? 'border-orange-500 text-orange-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            Döküm & Depolama Sahaları
          </button>
          <button
            onClick={() => setActiveTab('fleet')}
            className={`py-2.5 px-4 text-xs font-semibold border-b-2 transition-colors flex items-center gap-1.5 ${
              activeTab === 'fleet'
                ? 'border-orange-500 text-orange-400'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            <Wrench className="w-3.5 h-3.5" />
            Ağır Makine Filo Dengesi
          </button>
        </div>

        {/* Tab Content */}
        <div className="p-6 overflow-y-auto space-y-4 flex-1">
          {loading || !data ? (
            <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-orange-400 mb-2" />
              Lojistik döngü ve nakliye süreleri hesaplanıyor...
            </div>
          ) : activeTab === 'sectors' ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {data.sector_dispatch_plans.map((sec) => (
                <div
                  key={sec.sector_id}
                  className="p-4 rounded-xl bg-slate-850/70 border border-slate-800 hover:border-slate-700 transition-all space-y-3"
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-orange-500/10 text-orange-400 border border-orange-500/30">
                        {sec.sector_id}
                      </span>
                      <h3 className="text-sm font-bold text-white mt-1">{sec.name}</h3>
                    </div>
                    <div className="text-right">
                      <div className="text-xs font-bold text-amber-400 font-mono">
                        {(sec.debris_volume_m3 / 1000).toFixed(0)}k m³
                      </div>
                      <div className="text-[10px] text-slate-400">
                        {(sec.debris_weight_tons / 1000).toFixed(0)}k ton
                      </div>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-2 bg-slate-950/60 p-2.5 rounded-lg border border-slate-800/80 text-xs">
                    <div>
                      <div className="text-[10px] text-slate-400">Mesafe</div>
                      <div className="font-bold text-slate-200 mt-0.5 flex items-center gap-1">
                        <Compass className="w-3 h-3 text-sky-400" />
                        {sec.avg_haul_distance_km} km
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">Dönüş Döngüsü</div>
                      <div className="font-bold text-slate-200 mt-0.5 flex items-center gap-1">
                        <Clock className="w-3 h-3 text-amber-400" />
                        {sec.roundtrip_cycle_min} dk
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-400">Sefer/Kamyon</div>
                      <div className="font-bold text-emerald-400 mt-0.5">
                        {sec.trips_per_truck_day} sefer/gün
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs text-slate-300 pt-1 border-t border-slate-800/60">
                    <span className="flex items-center gap-1 text-[11px] text-slate-400">
                      <Truck className="w-3.5 h-3.5 text-sky-400" />
                      Gereken Kamyon: <strong className="text-white">{sec.required_dump_trucks_30d}</strong>
                    </span>
                    <span className="flex items-center gap-1 text-[11px] text-slate-400">
                      <Wrench className="w-3.5 h-3.5 text-amber-400" />
                      Ekskavatör: <strong className="text-white">{sec.required_heavy_excavators}</strong>
                    </span>
                    <span className="flex items-center gap-1 text-[11px] text-slate-400">
                      <Droplets className="w-3.5 h-3.5 text-cyan-400" />
                      Su: <strong className="text-white">{sec.daily_dust_suppression_water_m3} m³</strong>
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : activeTab === 'facilities' ? (
            <div className="space-y-4">
              {data.disposal_facilities.map((site) => (
                <div
                  key={site.site_id}
                  className="p-4 rounded-xl bg-slate-850/70 border border-slate-800 space-y-3"
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700">
                        {site.site_id}
                      </span>
                      <h3 className="text-sm font-bold text-white mt-1">{site.name}</h3>
                      <p className="text-xs text-slate-400 mt-0.5">
                        Maksimum Lisanslı Kapasite: {(site.max_capacity_m3 / 1_000_000).toFixed(1)} Milyon m³
                      </p>
                    </div>

                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                        site.environmental_containment === 'APPROVED_ASBESTOS_LINED'
                          ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                          : 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                      }`}
                    >
                      {site.environmental_containment}
                    </span>
                  </div>

                  {/* Progress bar */}
                  <div>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="text-slate-400">Öngörülen Doluluk Oranı</span>
                      <span
                        className={`font-mono font-bold ${
                          site.projected_occupancy_pct > 85 ? 'text-rose-400' : 'text-emerald-400'
                        }`}
                      >
                        %{site.projected_occupancy_pct.toFixed(1)}
                      </span>
                    </div>
                    <div className="w-full h-3 bg-slate-800 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-500 ${
                          site.projected_occupancy_pct > 85
                            ? 'bg-gradient-to-r from-amber-500 to-rose-600'
                            : 'bg-gradient-to-r from-emerald-500 to-sky-500'
                        }`}
                        style={{ width: `${Math.min(100, site.projected_occupancy_pct)}%` }}
                      />
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs text-slate-400 pt-1">
                    <span>
                      Bu Senaryodan Aktarılacak Moloz: <strong className="text-white">{(site.allocated_rubble_m3 / 1000).toFixed(0)}k m³</strong>
                    </span>
                    {site.has_capacity_overflow ? (
                      <span className="text-rose-400 flex items-center gap-1 font-semibold text-[11px]">
                        <AlertTriangle className="w-3.5 h-3.5" />
                        Kapasite Aşımı Riski!
                      </span>
                    ) : (
                      <span className="text-emerald-400 flex items-center gap-1 text-[11px]">
                        <CheckCircle className="w-3.5 h-3.5" />
                        Kapasite Yeterli
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-4 bg-slate-850/60 rounded-xl border border-slate-800 space-y-4 text-xs">
              <h4 className="text-sm font-bold text-white flex items-center gap-2">
                <Wrench className="w-4 h-4 text-orange-400" />
                30 Günlük Kritik Müdahale Makine Parkı İhtiyacı
              </h4>
              <p className="text-slate-400 leading-relaxed">
                Antakya kent merkezindeki 4 ana sektörün acil koridorlarını açmak ve ilk ay içerisinde enkazı güvenli döküm sahalarına taşımak için DSİ, Karayolları ve AFAD koordinasyonunda gerekli makine filosu:
              </p>

              <div className="grid grid-cols-3 gap-3">
                <div className="p-3 bg-slate-950/70 rounded-xl border border-slate-800 text-center">
                  <Truck className="w-6 h-6 text-sky-400 mx-auto mb-1.5" />
                  <div className="text-lg font-extrabold text-white font-mono">
                    {data.fleet_totals_30d.dump_trucks_15m3}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">15m³ Damperli Kamyon</div>
                </div>

                <div className="p-3 bg-slate-950/70 rounded-xl border border-slate-800 text-center">
                  <Wrench className="w-6 h-6 text-amber-400 mx-auto mb-1.5" />
                  <div className="text-lg font-extrabold text-white font-mono">
                    {data.fleet_totals_30d.heavy_excavators_30t}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">30t Paletli Ekskavatör</div>
                </div>

                <div className="p-3 bg-slate-950/70 rounded-xl border border-slate-800 text-center">
                  <Archive className="w-6 h-6 text-emerald-400 mx-auto mb-1.5" />
                  <div className="text-lg font-extrabold text-white font-mono">
                    {data.fleet_totals_30d.wheel_loaders}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">Lastikli Loder</div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>Hafriyat ve moloz hesaplamaları Çevre, Şehircilik ve İklim Değişikliği Bakanlığı yönergeleriyle uyumludur.</span>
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

