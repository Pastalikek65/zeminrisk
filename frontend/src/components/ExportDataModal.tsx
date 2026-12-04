import React, { useState } from 'react';
import {
  Archive,
  Check,
  Copy,
  Database,
  Download,
  FileSpreadsheet,
  FileText,
  Layers,
  MapPin,
  ShieldAlert,
  X,
} from 'lucide-react';
import { getCityExportDownloadUrl, getExportDownloadUrl } from '../services/api';

interface ExportDataModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
  activeRegion?: string;
  magnitude?: number;
  scenarioId?: string;
  isLiveApi?: boolean;
}

export const ExportDataModal: React.FC<ExportDataModalProps> = ({
  isOpen,
  onClose,
  currentPga,
  activeRegion = 'antakya',
  magnitude = 7.8,
  scenarioId = 'default',
  isLiveApi = true,
}) => {
  const [copiedUrl, setCopiedUrl] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleCopy = (url: string, key: string) => {
    navigator.clipboard.writeText(url);
    setCopiedUrl(key);
    setTimeout(() => setCopiedUrl(null), 2500);
  };

  const regionLabel = activeRegion === 'istanbul' ? 'İstanbul (1,34M)' : `${activeRegion.toUpperCase()} (127k+)`;

  const exportItems = [
    {
      key: 'gpkg',
      title: `OGC GeoPackage + QGIS QML Stilleri (${regionLabel})`,
      desc: '7 mekânsal katman (hasarlı binalar, kapanan yollar, A/K sektörleri, barınma, kritik altyapı), R*Tree indeks ve otomatik QGIS renklendirmesi.',
      format: 'OGC GeoPackage (.gpkg)',
      icon: Database,
      iconColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
      url: getCityExportDownloadUrl('gpkg', { region: activeRegion, magnitude }),
      primary: true,
    },
    {
      key: 'sitrep',
      title: 'AFAD TAMP Resmi Durum Raporu (Typst PDF)',
      desc: '6 zorunlu AFAD TAMP bölümü, A/K sektör öncelik tablosu, UN SPHERE su/öğün gereksinimi ve SHA-256 bilimsel doğrulama eki.',
      format: 'Deterministik PDF',
      icon: FileText,
      iconColor: 'text-rose-400 bg-rose-500/10 border-rose-500/30',
      url: getCityExportDownloadUrl('sitrep', { region: activeRegion, magnitude }),
      primary: true,
    },
    {
      key: 'pmtiles',
      title: 'Çevrimdışı MVT Vektör Karo Arşivi (.PMTiles v3)',
      desc: 'İnternetsiz saha tabletleri ve statik sunum için sıkıştırılmış MVT v2.1 vektör karo arşivi.',
      format: 'PMTiles v3 (.pmtiles)',
      icon: Layers,
      iconColor: 'text-cyan-400 bg-cyan-500/10 border-cyan-500/30',
      url: getCityExportDownloadUrl('pmtiles', {
        region: activeRegion,
        magnitude,
        scenarioId,
      }),
    },
    {
      key: 'zip',
      title: `Tümleşik Hafif CBS Veri Paketi (.ZIP)`,
      desc: 'Örnek GeoJSON katmanları, CSV enkaz raporu ve scenario_provenance.json teknik izlenebilirlik dosyasını içeren paket.',
      format: 'ZIP Arşivi (GeoJSON + CSV)',
      icon: Archive,
      iconColor: 'text-purple-400 bg-purple-500/10 border-purple-500/30',
      url: getExportDownloadUrl('zip', currentPga, activeRegion, scenarioId),
    },
    {
      key: 'damage',
      title: 'Bina Bazlı Yapısal Hasar (GeoJSON Örneklemi)',
      desc: 'Seçili senaryoya (scenario_id) bağlı TBDY-2018 yapısal göçme ve hasar olasılıkları (D1-D4), bina koordinatları ve kat bilgileri.',
      format: 'RFC 7946 GeoJSON',
      icon: Layers,
      iconColor: 'text-amber-400 bg-amber-500/10 border-amber-500/30',
      url: getExportDownloadUrl('damage', currentPga, activeRegion, scenarioId),
    },
    {
      key: 'boreholes',
      title: 'Geoteknik Sondajlar & Sıvılaşma Profilleri',
      desc: '30m sondaj logları, litoloji tabakaları, Vs30 harmonik ortalamaları ve Youd/Iwasaki LPI indeksleri.',
      format: 'RFC 7946 GeoJSON',
      icon: MapPin,
      iconColor: 'text-sky-400 bg-sky-500/10 border-sky-500/30',
      url: getExportDownloadUrl('boreholes', currentPga, activeRegion),
    },
    {
      key: 'facilities',
      title: 'Kritik Belediye Altyapısı & Can Damarları',
      desc: 'Hastaneler, köprüler, acil toplanma alanları ve sahra çadır kent operasyonel durumları.',
      format: 'RFC 7946 GeoJSON',
      icon: ShieldAlert,
      iconColor: 'text-rose-400 bg-rose-500/10 border-rose-500/30',
      url: getExportDownloadUrl('facilities', currentPga, activeRegion),
    },
    {
      key: 'csv',
      title: 'Senaryo Bazlı Enkaz & Barınma Matrisi',
      desc: 'Seçili bölge ve senaryoya (scenario_id) göre enkaz hacmi (m³), barınma, hane ve can kaybı özet tablosu.',
      format: 'RFC 4180 CSV / Excel',
      icon: FileSpreadsheet,
      iconColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
      url: getExportDownloadUrl('csv', currentPga, activeRegion, scenarioId),
    },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-2xl w-full shadow-2xl flex flex-col max-h-[90vh] overflow-hidden text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-sky-500/10 border border-sky-500/30 text-sky-400">
              <Download className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white tracking-wide">
                Kurumsal CBS & TAMP Dışa Aktarım Merkezi
              </h2>
              <p className="text-xs text-slate-400">
                QGIS 3.44+, AFAD AYDES ve saha ekipleri için açık standartlı çıktı akışı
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

        {/* Content list */}
        <div className="p-6 overflow-y-auto space-y-4">
          <div className="p-3 bg-slate-950/50 rounded-xl border border-slate-800 text-xs text-slate-400 flex flex-wrap items-center justify-between gap-2">
            <span>
              Bölge: <strong className="text-cyan-300">{regionLabel}</strong> • Senaryo:{' '}
              <strong className="text-emerald-300 font-mono">{scenarioId}</strong> • Mw{' '}
              <strong className="text-white font-mono">{magnitude.toFixed(1)}</strong> • Tepe İvme:{' '}
              <strong className="text-amber-400 font-mono">{currentPga.toFixed(2)}g</strong>
            </span>
            <div className="flex items-center gap-2">
              <span
                className={`text-[10px] font-bold px-2 py-0.5 rounded border ${
                  isLiveApi
                    ? 'bg-sky-500/15 text-sky-300 border-sky-500/40'
                    : 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                }`}
              >
                {isLiveApi
                  ? 'MODEL TAHMİNİ (Canlı API)'
                  : 'ÇEVRİMDIŞI SENTETİK MOD (Sunucu Erişimi Yok)'}
              </span>
              <span className="text-[11px] font-mono text-slate-500">EPSG:4326</span>
            </div>
          </div>

          {!isLiveApi && (
            <div className="p-3 rounded-xl bg-amber-950/40 border border-amber-500/40 text-xs text-amber-200 flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-amber-400 shrink-0" />
              <span>
                Sunucu bağlantısı kapalı (Çevrimdışı Sentetik Mod). Sunucu tabanlı GIS dışa
                aktarımları yalnızca canlı API bağlantısı varken indirilebilir.
              </span>
            </div>
          )}

          <div className="space-y-3">
            {exportItems.map((item) => {
              const Icon = item.icon;
              const isCopied = copiedUrl === item.key;

              return (
                <div
                  key={item.key}
                  className={`p-4 rounded-xl border transition-all ${
                    item.primary
                      ? 'bg-emerald-950/20 border-emerald-800/60 hover:border-emerald-500'
                      : 'bg-slate-850/60 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div className={`p-2.5 rounded-lg border shrink-0 ${item.iconColor}`}>
                        <Icon className="w-5 h-5" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-sm font-semibold text-white">{item.title}</h3>
                          <span className="text-[10px] font-mono font-medium px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700">
                            {item.format}
                          </span>
                        </div>
                        <p className="text-xs text-slate-400 mt-1 leading-relaxed">
                          {item.desc}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        onClick={() => handleCopy(item.url, item.key)}
                        className="p-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition-colors"
                        title="İndirme Bağlantısını Kopyala"
                      >
                        {isCopied ? (
                          <Check className="w-4 h-4 text-emerald-400" />
                        ) : (
                          <Copy className="w-4 h-4" />
                        )}
                      </button>

                      {isLiveApi ? (
                        <a
                          href={item.url}
                          download
                          className={`px-3 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all shadow-md ${
                            item.primary
                              ? 'bg-emerald-600 hover:bg-emerald-500 text-white shadow-emerald-950/50'
                              : 'bg-sky-600 hover:bg-sky-500 text-white shadow-sky-950/50'
                          }`}
                        >
                          <Download className="w-4 h-4" />
                          <span>İndir</span>
                        </a>
                      ) : (
                        <button
                          type="button"
                          disabled
                          className="px-3 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 bg-slate-800 text-slate-500 border border-slate-700 cursor-not-allowed"
                          title="Canlı API bağlantısı gerekli"
                        >
                          <Download className="w-4 h-4" />
                          <span>Çevrimdışı</span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* QGIS / ArcGIS Integration hint */}
          <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800/90 text-xs text-slate-300">
            <h4 className="font-semibold text-sky-400 flex items-center gap-1.5 mb-1.5">
              <FileText className="w-4 h-4" />
              QGIS 3.44+ ve AFAD AYDES Entegrasyonu
            </h4>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              İndirilen <code>.gpkg</code> dosyası QGIS&apos;e sürüklendiğinde 7 katman R*Tree mekânsal indeksi
              ve gömülü EMS-98 / A/K renk stilleriyle doğrudan açılır. <code>.pmtiles</code> arşivi ise tamamen çevrimdışı saha tabletlerinde kullanılabilir.
            </p>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>Açık OGC GeoPackage 1.3/1.4 • PMTiles v3 • Typst PDF</span>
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
