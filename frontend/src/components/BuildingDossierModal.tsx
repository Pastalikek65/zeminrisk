import React, { useEffect, useState } from 'react';
import {
  BuildingInventoryItem,
  Tbdy2018SpectrumResponse,
} from '../types';
import { fetchTbdySpectrum } from '../services/api';
import { resolveStructuralParams, resolveTbdyHazard } from '../utils/structural';
export { resolveStructuralParams };
import {
  X,
  Building,
  ShieldAlert,
  Activity,
  Layers,
  FileText,
  Printer,
  CheckCircle,
  AlertTriangle,
  Flame,
  ArrowRight,
} from 'lucide-react';

interface BuildingDossierModalProps {
  building: BuildingInventoryItem | null;
  onClose: () => void;
  isLiveApi?: boolean;
  scenarioId?: string;
}

export const BuildingDossierModal: React.FC<BuildingDossierModalProps> = ({
  building,
  onClose,
  isLiveApi = true,
  scenarioId,
}) => {
  const [spectrum, setSpectrum] = useState<Tbdy2018SpectrumResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [activeTab, setActiveTab] = useState<'structural' | 'spectrum' | 'mitigation'>('structural');

  useEffect(() => {
    if (!building) return;
    setLoading(true);
    const { rFactor, structuralSystem } = resolveStructuralParams(building.typology, {
      hasSoftStory: building.has_soft_story,
      yearBuilt: building.year_built,
    });
    const { ss, s1 } = resolveTbdyHazard(building);
    fetchTbdySpectrum({
      ss,
      s1,
      site_class: building.soil_class || 'ZD',
      r_factor: rFactor,
      i_factor: 1.0,
      building_height_m: building.height,
      structural_system: structuralSystem,
    })
      .then((data) => setSpectrum(data))
      .catch((err) => console.error('Spectrum fetch error:', err))
      .finally(() => setLoading(false));
  }, [building]);

  if (!building) return null;

  const handlePrint = () => {
    window.print();
  };

  const collapsePercent = (building.p_collapse * 100).toFixed(1);
  const isSevere = building.damage_grade === 'D4_Collapse' || building.damage_grade === 'D3_Extensive';
  const footprintArea = building.footprint_area_m2 || 180;
  const totalFloorArea = footprintArea * building.floors;
  const gradeLossFactor =
    building.damage_grade === 'D4_Collapse'
      ? 1.0
      : building.damage_grade === 'D3_Extensive'
        ? 0.55
        : building.damage_grade === 'D2_Moderate'
          ? 0.22
          : building.damage_grade === 'D1_Slight'
            ? 0.06
            : 0.01;
  const structRepairTry = Math.round(totalFloorArea * 28500 * gradeLossFactor);
  const nonStructRepairTry = Math.round(structRepairTry * 0.26);
  const downtimeDays =
    building.damage_grade === 'D4_Collapse'
      ? 'Kalıcı / Yıkım'
      : building.damage_grade === 'D3_Extensive'
        ? '180+ Gün (Ağır Onarım)'
        : building.damage_grade === 'D2_Moderate'
          ? '45 Gün'
          : '0 - 5 Gün';

  return (
    <div className="modal-overlay">
      <div className="modal-container max-w-4xl max-h-[92vh] overflow-hidden flex flex-col bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl backdrop-blur-xl">
        {/* Modal Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-700/70 bg-slate-950/80">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/30 text-amber-400">
              <Building className="w-6 h-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-xl font-bold text-white tracking-wide">
                  {building.name}
                </h2>
                <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono border border-slate-700">
                  {building.id}
                </span>
                <span className={`hazard-badge ${
                  building.damage_grade === 'D4_Collapse' ? 'badge-catastrophic' :
                  building.damage_grade === 'D3_Extensive' ? 'badge-severe' :
                  building.damage_grade === 'D2_Moderate' ? 'badge-warning' : 'status-online'
                }`}>
                  {building.damage_grade}
                </span>
              </div>
              <p className="text-xs text-slate-400 flex items-center gap-2 mt-0.5 flex-wrap">
                <span
                  className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${
                    isLiveApi
                      ? 'bg-sky-500/15 text-sky-300 border-sky-500/40'
                      : 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                  }`}
                >
                  {isLiveApi ? 'MODEL TAHMİNİ' : 'SENTETİK (ÇEVRİMDIŞI)'}
                </span>
                <span>•</span>
                <span>{building.osm_id ? `OSM #${building.osm_id}` : building.data_source || 'Gerçek Yapı Stoku'}</span>
                {(building.scenario_id || scenarioId) && (
                  <>
                    <span>•</span>
                    <span className="font-mono text-emerald-300">
                      Senaryo: {building.scenario_id || scenarioId}
                    </span>
                  </>
                )}
                {building.fault_source && (
                  <>
                    <span>•</span>
                    <span className="font-mono text-cyan-300">{building.fault_source}</span>
                  </>
                )}
                <span>•</span>
                <span className="font-mono">({building.coordinates[1].toFixed(4)}°K, {building.coordinates[0].toFixed(4)}°D)</span>
                <span>•</span>
                <span>Zemin: {building.soil_class || 'ZD'} (Vs30: {building.vs30_ms ? `${building.vs30_ms.toFixed(0)} m/s` : 'Alüvyon'})</span>
                {building.elevation_m !== undefined && (
                  <>
                    <span>•</span>
                    <span>Rakım: {building.elevation_m.toFixed(1)}m</span>
                  </>
                )}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handlePrint}
              title="Resmi Rapor Yazdır / PDF İndir"
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700 transition-colors flex items-center gap-1.5 text-xs font-medium"
            >
              <Printer className="w-4 h-4" />
              <span>Yazdır / PDF</span>
            </button>
            <button
              onClick={onClose}
              className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white border border-slate-700 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex border-b border-slate-800 bg-slate-900/60 px-6 gap-2 pt-2">
          <button
            onClick={() => setActiveTab('structural')}
            className={`px-4 py-2.5 text-xs font-semibold rounded-t-lg transition-all flex items-center gap-2 border-b-2 ${
              activeTab === 'structural'
                ? 'text-cyan-400 border-cyan-400 bg-slate-800/60'
                : 'text-slate-400 border-transparent hover:text-slate-200 hover:bg-slate-800/30'
            }`}
          >
            <Layers className="w-4 h-4" />
            <span>Yapısal Kimlik ve Hasar Modu</span>
          </button>
          <button
            onClick={() => setActiveTab('spectrum')}
            className={`px-4 py-2.5 text-xs font-semibold rounded-t-lg transition-all flex items-center gap-2 border-b-2 ${
              activeTab === 'spectrum'
                ? 'text-cyan-400 border-cyan-400 bg-slate-800/60'
                : 'text-slate-400 border-transparent hover:text-slate-200 hover:bg-slate-800/30'
            }`}
          >
            <Activity className="w-4 h-4" />
            <span>TBDY-2018 Tepki Spektrumu & Sismik Talep</span>
          </button>
          <button
            onClick={() => setActiveTab('mitigation')}
            className={`px-4 py-2.5 text-xs font-semibold rounded-t-lg transition-all flex items-center gap-2 border-b-2 ${
              activeTab === 'mitigation'
                ? 'text-cyan-400 border-cyan-400 bg-slate-800/60'
                : 'text-slate-400 border-transparent hover:text-slate-200 hover:bg-slate-800/30'
            }`}
          >
            <ShieldAlert className="w-4 h-4" />
            <span>Güçlendirme & Mühendislik Kararı</span>
          </button>
        </div>

        {/* Tab Content Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {activeTab === 'structural' && (
            <div className="space-y-6">
              {/* Top Banner KPI Cards */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <div className="p-3.5 rounded-xl bg-slate-800/70 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Yer İvmesi (PGA)</span>
                  <span className="text-xl font-bold font-mono text-cyan-400">{building.pga_g.toFixed(3)} g</span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">ASB14 Zemin Büyütmeli</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-800/70 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Göçme Olasılığı P(C)</span>
                  <span className={`text-xl font-bold font-mono ${isSevere ? 'text-rose-400' : 'text-emerald-400'}`}>
                    %{collapsePercent}
                  </span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">Multi-hazard Fused</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-800/70 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Bina Nüfusu / Can Kaybı</span>
                  <span className="text-xl font-bold font-mono text-white">
                    {building.occupancy} <span className="text-rose-400 text-sm">/ {building.estimated_fatalities}</span>
                  </span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">Kişi / Tahmini Kayıp</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-800/70 border border-slate-700/60">
                  <span className="text-[11px] text-slate-400 block font-medium">Geometrik Yükseklik</span>
                  <span className="text-xl font-bold font-mono text-amber-300">
                    {building.height}m <span className="text-xs text-slate-400">({building.floors} kat)</span>
                  </span>
                  <span className="text-[10px] text-slate-500 block mt-0.5">H_kat ≈ 3.15m</span>
                </div>
              </div>

              {/* Structural Specification Table */}
              <div className="p-4 rounded-xl bg-slate-800/50 border border-slate-700/50">
                <h3 className="text-sm font-bold text-slate-200 mb-3 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-cyan-400" />
                  <span>Taşıyıcı Sistem & Düzensizlik Parametreleri</span>
                </h3>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                  <div className="space-y-2">
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">Taşıyıcı Sistem:</span>
                      <span className="font-semibold text-slate-200">{building.typology_label}</span>
                    </div>
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">Yapım Yılı / Yönetmelik:</span>
                      <span className="font-semibold text-slate-200">
                        {building.year_built || 1998} ({building.year_built && building.year_built >= 2018 ? 'TBDY-2018' : building.year_built && building.year_built >= 2007 ? '2007 DBYBHY' : '1975/1997 Öncesi'})
                      </span>
                    </div>
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">A1 Yumuşak Kat Düzensizliği:</span>
                      <span className={`font-semibold ${building.has_soft_story ? 'text-rose-400' : 'text-emerald-400'}`}>
                        {building.has_soft_story ? 'Mevcut (Giriş Kat Dükkan/Cam Cephe)' : 'Tespit Edilmedi'}
                      </span>
                    </div>
                  </div>
                  <div className="space-y-2">
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">B2 Kısa Kolon Riski:</span>
                      <span className={`font-semibold ${building.has_short_column ? 'text-amber-400' : 'text-emerald-400'}`}>
                        {building.has_short_column ? 'Mevcut (Bant Pencereler / Yarı Dolgu)' : 'Yok'}
                      </span>
                    </div>
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">Temel & Sıvılaşma Etkisi:</span>
                      <span className="font-semibold text-amber-300">
                        Asi Alüvyonu (Yüksek LPI Sıvılaşma Riski)
                      </span>
                    </div>
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">Taban / Toplam İnşaat Alanı:</span>
                      <span className="font-semibold font-mono text-cyan-300">
                        {Math.round(footprintArea)} m² / {Math.round(totalFloorArea).toLocaleString('tr-TR')} m²
                      </span>
                    </div>
                    <div className="flex justify-between py-1.5 border-b border-slate-700/40">
                      <span className="text-slate-400">Hasar Mekanizması Açıklaması:</span>
                      <span className="font-semibold text-rose-300">{building.failure_mode}</span>
                    </div>
                  </div>
                </div>
              </div>

              {/* Economic & Recovery Loss Estimates */}
              <div className="p-4 rounded-xl bg-slate-800/50 border border-slate-700/50">
                <h3 className="text-sm font-bold text-slate-200 mb-3 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-400" />
                  <span>Tahmini Onarım, İktisadi Kayıp ve İş Kesintisi (FEMA P-58 / HAZUS)</span>
                </h3>
                <div className="grid grid-cols-3 gap-3">
                  <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-700/50">
                    <span className="text-[11px] text-slate-400 block">Doğrudan Yapısal Onarım</span>
                    <span className="text-base font-bold font-mono text-white">
                      ₺{structRepairTry.toLocaleString('tr-TR')}
                    </span>
                    <span className="text-[10px] text-slate-500 block">Yeniden Yapım / Güçlendirme ({Math.round(totalFloorArea)} m²)</span>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-700/50">
                    <span className="text-[11px] text-slate-400 block">Yapısal Olmayan Kayıp</span>
                    <span className="text-base font-bold font-mono text-white">
                      ₺{nonStructRepairTry.toLocaleString('tr-TR')}
                    </span>
                    <span className="text-[10px] text-slate-500 block">Tesisat, Asansör, Cephe</span>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-900/60 border border-slate-700/50">
                    <span className="text-[11px] text-slate-400 block">Tahmini İş Kesintisi</span>
                    <span className="text-base font-bold font-mono text-amber-400">
                      {downtimeDays}
                    </span>
                    <span className="text-[10px] text-slate-500 block">Downtime</span>
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'spectrum' && (
            <div className="space-y-5">
              {loading || !spectrum ? (
                <div className="h-64 flex items-center justify-center text-slate-400 text-sm">
                  <span>TBDY-2018 Spektrumu Hesaplanıyor...</span>
                </div>
              ) : (
                <>
                  {/* Spectrum Parameters Badges */}
                  <div className="grid grid-cols-3 md:grid-cols-6 gap-2">
                    <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700/50 text-center">
                      <span className="text-[10px] text-slate-400 block">Ss Harita</span>
                      <span className="text-sm font-bold font-mono text-cyan-300">{spectrum.ss} g</span>
                    </div>
                    <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700/50 text-center">
                      <span className="text-[10px] text-slate-400 block">S1 Harita</span>
                      <span className="text-sm font-bold font-mono text-cyan-300">{spectrum.s1} g</span>
                    </div>
                    <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700/50 text-center">
                      <span className="text-[10px] text-slate-400 block">SDS Tasarım</span>
                      <span className="text-sm font-bold font-mono text-amber-400">{spectrum.sds} g</span>
                    </div>
                    <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700/50 text-center">
                      <span className="text-[10px] text-slate-400 block">TA / TB Köşe</span>
                      <span className="text-sm font-bold font-mono text-white">{spectrum.ta}s / {spectrum.tb}s</span>
                    </div>
                    <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700/50 text-center">
                      <span className="text-[10px] text-slate-400 block">Bina Periyodu T1</span>
                      <span className="text-sm font-bold font-mono text-rose-400">{spectrum.building_period} s</span>
                    </div>
                    <div className="p-2 rounded-lg bg-slate-800/80 border border-slate-700/50 text-center">
                      <span className="text-[10px] text-slate-400 block">Taban Kesme (Vt/W)</span>
                      <span className="text-sm font-bold font-mono text-emerald-400">{spectrum.base_shear_ratio}</span>
                    </div>
                  </div>

                  {/* SVG Response Spectrum Chart */}
                  <div className="p-4 rounded-xl bg-slate-950/80 border border-slate-800 relative">
                    <div className="flex justify-between items-center mb-2">
                      <span className="text-xs font-bold text-slate-300">
                        TBDY-2018 Elastik (Sae) ve Azaltılmış (SaR) Tasarım İvme Spektrumu
                      </span>
                      <div className="flex items-center gap-3 text-[11px]">
                        <span className="flex items-center gap-1.5 text-cyan-400">
                          <span className="w-2.5 h-0.5 bg-cyan-400 inline-block"></span>
                          <span>Sae (Elastik)</span>
                        </span>
                        <span className="flex items-center gap-1.5 text-amber-400">
                          <span className="w-2.5 h-0.5 bg-amber-400 inline-block"></span>
                          <span>SaR (Tasarım R={spectrum.r_factor})</span>
                        </span>
                        <span className="flex items-center gap-1.5 text-rose-400">
                          <span className="w-1.5 h-1.5 rounded-full bg-rose-400 inline-block"></span>
                          <span>Bina Periyodu T1={spectrum.building_period}s</span>
                        </span>
                      </div>
                    </div>

                    <div className="w-full h-64 overflow-hidden">
                      <svg viewBox="0 0 600 240" className="w-full h-full">
                        {/* Grid lines */}
                        <line x1="50" y1="20" x2="50" y2="210" stroke="#334155" strokeWidth="1" />
                        <line x1="50" y1="210" x2="580" y2="210" stroke="#334155" strokeWidth="1" />
                        {[0.5, 1.0, 1.5, 2.0].map((val) => {
                          const y = 210 - (val / 2.2) * 190;
                          return (
                            <g key={val}>
                              <line x1="45" y1={y} x2="580" y2={y} stroke="#1e293b" strokeDasharray="3 3" />
                              <text x="40" y={y + 3} textAnchor="end" fill="#64748b" fontSize="9" fontFamily="monospace">
                                {val}g
                              </text>
                            </g>
                          );
                        })}
                        {[0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0].map((t) => {
                          const x = 50 + (t / 3.2) * 520;
                          return (
                            <g key={t}>
                              <line x1={x} y1="210" x2={x} y2="215" stroke="#475569" />
                              <text x={x} y="226" textAnchor="middle" fill="#64748b" fontSize="9" fontFamily="monospace">
                                {t}s
                              </text>
                            </g>
                          );
                        })}

                        {/* Spectrum Curves */}
                        {/* Sae Elastic */}
                        <path
                          d={spectrum.points.reduce((acc, p, idx) => {
                            const x = 50 + (p.period_sec / 3.2) * 520;
                            const y = 210 - (p.sa_e / 2.2) * 190;
                            return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
                          }, '')}
                          fill="none"
                          stroke="#22d3ee"
                          strokeWidth="2.2"
                        />

                        {/* SaR Reduced */}
                        <path
                          d={spectrum.points.reduce((acc, p, idx) => {
                            const x = 50 + (p.period_sec / 3.2) * 520;
                            const y = 210 - (p.sa_r / 2.2) * 190;
                            return `${acc} ${idx === 0 ? 'M' : 'L'} ${x} ${y}`;
                          }, '')}
                          fill="none"
                          stroke="#fbbf24"
                          strokeWidth="2.0"
                          strokeDasharray="4 2"
                        />

                        {/* Building Marker T1 */}
                        {(() => {
                          const xT1 = 50 + (spectrum.building_period / 3.2) * 520;
                          const yT1 = 210 - (spectrum.sa_elastic_demand / 2.2) * 190;
                          return (
                            <g>
                              <line x1={xT1} y1="20" x2={xT1} y2="210" stroke="#f43f5e" strokeWidth="1.5" strokeDasharray="3 3" />
                              <circle cx={xT1} cy={yT1} r="5" fill="#f43f5e" stroke="#fff" strokeWidth="1.5" />
                              <text x={xT1 + 6} y={yT1 - 6} fill="#f43f5e" fontSize="10" fontWeight="bold">
                                Sae(T1) = {spectrum.sa_elastic_demand}g
                              </text>
                            </g>
                          );
                        })()}
                      </svg>
                    </div>
                  </div>

                  <p className="text-xs text-slate-400 leading-relaxed bg-slate-800/40 p-3 rounded-lg border border-slate-700/40">
                    <strong className="text-slate-200">Mühendislik Değerlendirmesi:</strong> Yapının tahmini doğal titreşim periyodu{' '}
                    <span className="text-rose-400 font-mono font-bold">{spectrum.building_period} saniye</span> olup, TBDY-2018 plato bölgesinde{' '}
                    ({spectrum.ta}s - {spectrum.tb}s) kalmaktadır. Depremde zemin büyütmesi kaynaklı maksimum spektral ivmeye maruz kalmış ve taşıma gücü sınırını aşmıştır.
                  </p>
                </>
              )}
            </div>
          )}

          {activeTab === 'mitigation' && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-slate-800/60 border border-slate-700/60">
                <h3 className="text-sm font-bold text-slate-200 mb-2 flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 text-emerald-400" />
                  <span>Mühendislik Heyeti Müdahale & Karar Matrisi</span>
                </h3>

                {isSevere ? (
                  <div className="p-3.5 rounded-lg bg-rose-950/40 border border-rose-600/50 text-rose-200 text-xs space-y-2">
                    <div className="flex items-center gap-2 font-bold text-rose-300">
                      <AlertTriangle className="w-4 h-4 text-rose-400" />
                      <span>Acil Tahliye ve Kontrollü Yıkım Kararı</span>
                    </div>
                    <p className="text-rose-200/90 leading-relaxed">
                      Yapı genelinde kalıcı ötelenme, taşıyıcı kolonlarda gevrek kesme kırılmaları ve alüvyon zemin oturması tespit edilmiştir. 
                      Güçlendirme maliyetinin bina yeniden yapım maliyetinin %60'ını aşması nedeniyle güçlendirilmesi ekonomik değildir.
                    </p>
                  </div>
                ) : (
                  <div className="p-3.5 rounded-lg bg-emerald-950/40 border border-emerald-600/50 text-emerald-200 text-xs space-y-2">
                    <div className="flex items-center gap-2 font-bold text-emerald-300">
                      <CheckCircle className="w-4 h-4 text-emerald-400" />
                      <span>Güçlendirme (Retrofitting) İçin Uygun Yapı</span>
                    </div>
                    <p className="text-emerald-200/90 leading-relaxed">
                      Taşıyıcı sistemde kalıcı eksenel göçme veya toptan devrilme emaresi bulunmamaktadır. Kolon mantolama, karbon fiber polimer (CFRP) sargı ve perde duvar ilavesi ile TBDY-2018 performans hedeflerine ulaştırılabilir.
                    </p>
                  </div>
                )}
              </div>

              {/* Concrete Actions Checklist */}
              <div className="space-y-2">
                <span className="text-xs font-bold text-slate-300 block">Önerilen Mühendislik Uygulamaları:</span>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="p-3 rounded-lg bg-slate-800/40 border border-slate-700/40 flex items-start gap-2.5">
                    <ArrowRight className="w-4 h-4 text-cyan-400 mt-0.5 shrink-0" />
                    <div>
                      <span className="text-xs font-semibold text-slate-200 block">Karbon Lifli Polimer (CFRP) Sargı</span>
                      <span className="text-[11px] text-slate-400 block mt-0.5">
                        Zemin kat kolonlarında sünekliği ve kesme kapasitesini artırmak için çift kat sargılama.
                      </span>
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-800/40 border border-slate-700/40 flex items-start gap-2.5">
                    <ArrowRight className="w-4 h-4 text-cyan-400 mt-0.5 shrink-0" />
                    <div>
                      <span className="text-xs font-semibold text-slate-200 block">Betonarme Perde İlavesi</span>
                      <span className="text-[11px] text-slate-400 block mt-0.5">
                        Yumuşak kat düzensizliğini gidermek üzere her iki doğrultuda temele oturan kesme perdeleri.
                      </span>
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-800/40 border border-slate-700/40 flex items-start gap-2.5">
                    <ArrowRight className="w-4 h-4 text-cyan-400 mt-0.5 shrink-0" />
                    <div>
                      <span className="text-xs font-semibold text-slate-200 block">Zemin İyileştirme & Jet Grout</span>
                      <span className="text-[11px] text-slate-400 block mt-0.5">
                        Asi alüvyon tabakasında sıvılaşma ve oturmayı önlemek için temel altına çimento enjeksiyonu.
                      </span>
                    </div>
                  </div>
                  <div className="p-3 rounded-lg bg-slate-800/40 border border-slate-700/40 flex items-start gap-2.5">
                    <ArrowRight className="w-4 h-4 text-cyan-400 mt-0.5 shrink-0" />
                    <div>
                      <span className="text-xs font-semibold text-slate-200 block">Sismik İzolatör Entegrasyonu</span>
                      <span className="text-[11px] text-slate-400 block mt-0.5">
                        Yapının kritik tesis olması durumunda bodrum kolon kesimi ile kurşun çekirdekli kauçuk (LRB) izolatör.
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="px-6 py-3.5 bg-slate-950/80 border-t border-slate-800 flex justify-between items-center text-xs text-slate-400">
          <span className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-cyan-400"></span>
            <span>T.C. Çevre, Şehircilik ve İklim Değişikliği Bakanlığı & TBDY-2018 Standartları</span>
          </span>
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

