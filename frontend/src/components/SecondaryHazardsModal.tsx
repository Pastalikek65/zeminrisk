import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Compass,
  Droplets,
  Flame,
  Info,
  RefreshCw,
  ShieldAlert,
  Waves,
  Wind,
  X,
} from 'lucide-react';
import { SecondaryHazardsResponse } from '../types';
import { getSecondaryHazards } from '../services/api';

interface SecondaryHazardsModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
}

export const SecondaryHazardsModal: React.FC<SecondaryHazardsModalProps> = ({
  isOpen,
  onClose,
  currentPga,
}) => {
  const [data, setData] = useState<SecondaryHazardsResponse | null>(null);
  const [windSpeed, setWindSpeed] = useState<number>(22.0);
  const [loading, setLoading] = useState<boolean>(false);

  const loadData = () => {
    setLoading(true);
    getSecondaryHazards(currentPga, windSpeed)
      .then((res) => setData(res))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    if (isOpen) {
      loadData();
    }
  }, [isOpen, currentPga, windSpeed]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-4xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400">
              <Flame className="w-5 h-5 animate-pulse" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide flex items-center gap-2">
                İkincil Afet Kaskadı: Deprem Sonrası Yangın & Taşkın Riski
                <span className="text-xs px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/40 font-mono">
                  Hamada & HAZUS Model
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Şebeke Boru Kırıkları, İtfaiye Su Kesintisi, Rüzgar Yayılımı ve Yarseli Barajı Değerlendirmesi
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

        {/* Dynamic Wind Speed Simulator Control Bar */}
        <div className="px-6 py-3 bg-slate-950/50 border-b border-slate-800 flex items-center justify-between text-xs">
          <div className="flex items-center gap-3">
            <span className="text-slate-400 flex items-center gap-1.5 font-semibold">
              <Wind className="w-4 h-4 text-sky-400" />
              Simüle Edilen Rüzgar Hızı:
            </span>
            <input
              type="range"
              min={0}
              max={60}
              step={2}
              value={windSpeed}
              onChange={(e) => setWindSpeed(Number(e.target.value))}
              className="w-36 accent-sky-400 cursor-pointer"
            />
            <span className="font-mono font-bold text-sky-400">{windSpeed} km/h (Batı Rüzgarı)</span>
          </div>
          <span className="text-slate-400 text-[11px] font-mono">
            PGA: <strong className="text-amber-400">{currentPga.toFixed(2)}g</strong>
          </span>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto space-y-6 flex-1">
          {loading || !data ? (
            <div className="flex flex-col items-center justify-center h-48 text-slate-400 text-xs">
              <RefreshCw className="w-6 h-6 animate-spin text-rose-400 mb-2" />
              Yangın yayılım dinamikleri ve hidrolik baraj çatlak modelleri hesaplanıyor...
            </div>
          ) : (
            <>
              {/* Water Starvation Warning Alert */}
              <div
                className={`p-4 rounded-xl border flex items-start gap-3 ${
                  data.fire_following_earthquake.water_hydrant_starvation
                    ? 'bg-rose-950/30 border-rose-800/80 text-rose-200'
                    : 'bg-emerald-950/20 border-emerald-800/60 text-emerald-200'
                }`}
              >
                <ShieldAlert className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wider mb-1">
                    İtfaiye Hidrant Basınç Durumu: {data.fire_following_earthquake.water_hydrant_starvation ? 'KRİTİK BASINÇ KAYBI' : 'KONTROLLÜ'}
                  </h4>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {data.fire_following_earthquake.firefighting_capacity_alert}
                  </p>
                </div>
              </div>

              {/* Fire Metrics Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800">
                  <div className="text-slate-400 text-xs flex items-center gap-1.5">
                    <Flame className="w-3.5 h-3.5 text-rose-400" />
                    Tahmini Yangın Başlangıç Odağı
                  </div>
                  <div className="text-lg font-extrabold text-white font-mono mt-1">
                    {data.fire_following_earthquake.total_expected_ignitions} odak
                  </div>
                  <div className="text-[10px] text-slate-400 mt-0.5">Doğalgaz & Elektrik Kısa Devre</div>
                </div>

                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800">
                  <div className="text-slate-400 text-xs flex items-center gap-1.5">
                    <Wind className="w-3.5 h-3.5 text-sky-400" />
                    Yayılım Hızı (Hamada)
                  </div>
                  <div className="text-lg font-extrabold text-sky-300 font-mono mt-1">
                    {data.fire_following_earthquake.fire_spread_rate_m_hr} m/saat
                  </div>
                  <div className="text-[10px] text-slate-400 mt-0.5">Kentsel Ahşap/Kagir Doku</div>
                </div>

                <div className="p-3 bg-slate-850/70 rounded-xl border border-slate-800">
                  <div className="text-slate-400 text-xs flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                    Öngörülen Yangın Alanı
                  </div>
                  <div className="text-lg font-extrabold text-amber-300 font-mono mt-1">
                    {(data.fire_following_earthquake.total_projected_burnt_area_m2 / 1000).toFixed(1)}k m²
                  </div>
                  <div className="text-[10px] text-slate-400 mt-0.5">İlk 2 Saatlik Yayılım</div>
                </div>
              </div>

              {/* Ignition Zones List */}
              <div className="space-y-3">
                <h4 className="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-2">
                  <Flame className="w-4 h-4 text-rose-400" />
                  Kritik Yangın Başlangıç Odakları & Tahliye Öncelikleri
                </h4>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  {data.fire_following_earthquake.ignition_zones.map((zone) => (
                    <div
                      key={zone.zone_id}
                      className="p-3.5 bg-slate-850/60 rounded-xl border border-slate-800 space-y-2.5"
                    >
                      <div className="flex items-start justify-between">
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-rose-500/10 text-rose-300 border border-rose-500/30">
                          {zone.zone_id}
                        </span>
                        <span className="text-[10px] font-bold text-rose-400">
                          {zone.expected_ignitions} odak
                        </span>
                      </div>
                      <h5 className="text-xs font-bold text-white line-clamp-1">{zone.name}</h5>

                      <div className="text-[11px] text-slate-300 space-y-1 bg-slate-950/50 p-2 rounded-lg border border-slate-800/80">
                        <div className="flex justify-between">
                          <span className="text-slate-400">Yayılım Yarıçapı:</span>
                          <span className="font-mono text-amber-400">{zone.fire_spread_radius_m} m</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">Risk Altındaki Yapı:</span>
                          <span className="font-mono text-white">{zone.at_risk_buildings_count} bina</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">Su İkmali:</span>
                          <span className="font-mono text-rose-400">{zone.water_supply_status}</span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Dam & Asi Flood Inundation Section */}
              <div className="p-4 bg-slate-850/60 rounded-xl border border-slate-800 space-y-3">
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-2.5">
                    <div className="p-2 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-400">
                      <Waves className="w-5 h-5" />
                    </div>
                    <div>
                      <h4 className="text-xs font-bold text-white uppercase tracking-wider">
                        {data.hydraulic_and_dam_risk.dam_name} & Asi Nehri Taşkın Değerlendirmesi
                      </h4>
                      <p className="text-[11px] text-slate-400">
                        Gövde Çatlak Olasılığı: %{(data.hydraulic_and_dam_risk.embankment_crack_probability * 100).toFixed(0)} • {data.hydraulic_and_dam_risk.structural_integrity_status}
                      </p>
                    </div>
                  </div>

                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-500/20 text-cyan-300 border border-cyan-500/40">
                    {data.hydraulic_and_dam_risk.asi_floodplain_risk_level}
                  </span>
                </div>

                <div className="text-xs text-slate-300 bg-slate-950/60 p-3 rounded-lg border border-slate-800 leading-relaxed">
                  <p className="font-semibold text-cyan-300 mb-1">
                    Öngörülen Su Basma Derinliği: ~{data.hydraulic_and_dam_risk.inundation_water_depth_m} metre
                  </p>
                  <p className="text-slate-400 text-[11px] mb-2">
                    {data.hydraulic_and_dam_risk.recommended_flood_action}
                  </p>
                  <div className="text-[10px] text-slate-400 flex items-center gap-1">
                    <Info className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                    Risk altındaki kritik akslar: {data.hydraulic_and_dam_risk.critical_submerged_infrastructure.join(', ')}
                  </div>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>İkincil risk modellemeleri FEMA HAZUS-MH ve AFAD Kriz Protokolleri ile entegredir.</span>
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

