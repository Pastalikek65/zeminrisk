import React, { useState } from 'react';
import {
  Archive,
  Check,
  Copy,
  Download,
  FileSpreadsheet,
  FileText,
  Layers,
  MapPin,
  ShieldAlert,
  X,
} from 'lucide-react';
import { getExportDownloadUrl } from '../services/api';

interface ExportDataModalProps {
  isOpen: boolean;
  onClose: () => void;
  currentPga: number;
}

export const ExportDataModal: React.FC<ExportDataModalProps> = ({
  isOpen,
  onClose,
  currentPga,
}) => {
  const [copiedUrl, setCopiedUrl] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleCopy = (url: string, key: string) => {
    navigator.clipboard.writeText(url);
    setCopiedUrl(key);
    setTimeout(() => setCopiedUrl(null), 2500);
  };

  const exportItems = [
    {
      key: 'zip',
      title: 'Tümleşik CBS Veri Paketi (.ZIP)',
      desc: 'Tüm GeoJSON katmanları, CSV enkaz raporu ve teknik metaveri dokümanını içeren tam paket.',
      format: 'ZIP Arşivi (GeoJSON + CSV)',
      icon: Archive,
      iconColor: 'text-purple-400 bg-purple-500/10 border-purple-500/30',
      url: getExportDownloadUrl('zip', currentPga),
      primary: true,
    },
    {
      key: 'damage',
      title: 'Bina Bazlı Yapısal Hasar Değerlendirmesi',
      desc: 'TBDY-2018 yapısal göçme ve hasar olasılıkları (D1-D4), bina geometrileri ve kat yükseklikleri.',
      format: 'RFC 7946 GeoJSON',
      icon: Layers,
      iconColor: 'text-amber-400 bg-amber-500/10 border-amber-500/30',
      url: getExportDownloadUrl('damage', currentPga),
    },
    {
      key: 'boreholes',
      title: 'Geoteknik Sondajlar & Sıvılaşma Profilleri',
      desc: '30m sondaj logları, litoloji tabakaları, Vs30 harmonik ortalamaları ve Youd/Iwasaki LPI indeksleri.',
      format: 'RFC 7946 GeoJSON',
      icon: MapPin,
      iconColor: 'text-sky-400 bg-sky-500/10 border-sky-500/30',
      url: getExportDownloadUrl('boreholes', currentPga),
    },
    {
      key: 'facilities',
      title: 'Kritik Belediye Altyapısı & Can Damarları',
      desc: 'Hastaneler, Asi köprüleri, acil toplanma alanları ve sahra çadır kent operasyonel durumları.',
      format: 'RFC 7946 GeoJSON',
      icon: ShieldAlert,
      iconColor: 'text-rose-400 bg-rose-500/10 border-rose-500/30',
      url: getExportDownloadUrl('facilities', currentPga),
    },
    {
      key: 'csv',
      title: 'Mahalle Bazlı Enkaz & Barınma Matrisi',
      desc: 'AFAD ve kriz koordinasyon merkezleri için enkaz hacmi (m³), kamyon seferi ve çadır/konteyner ihtiyacı.',
      format: 'RFC 4180 CSV / Excel',
      icon: FileSpreadsheet,
      iconColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
      url: getExportDownloadUrl('csv', currentPga),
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
                CBS Veri Aktarımı & İndirme Merkezi
              </h2>
              <p className="text-xs text-slate-400">
                QGIS, ArcGIS Pro ve AFAD Kriz Yönetimi için Açık Format Dışa Aktarım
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
          <div className="p-3 bg-slate-950/50 rounded-xl border border-slate-800 text-xs text-slate-400 flex items-center justify-between">
            <span>
              Aktif Simülasyon Senaryosu Tepe İvmesi: <strong className="text-amber-400 font-mono">{currentPga.toFixed(2)}g</strong>
            </span>
            <span className="text-[11px] font-mono text-slate-500">EPSG:4326 (WGS84)</span>
          </div>

          <div className="space-y-3">
            {exportItems.map((item) => {
              const Icon = item.icon;
              const isCopied = copiedUrl === item.key;

              return (
                <div
                  key={item.key}
                  className={`p-4 rounded-xl border transition-all ${
                    item.primary
                      ? 'bg-purple-950/20 border-purple-800/60 hover:border-purple-600'
                      : 'bg-slate-850/60 border-slate-800 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <div className={`p-2.5 rounded-lg border shrink-0 ${item.iconColor}`}>
                        <Icon className="w-5 h-5" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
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
                        title="API Bağlantısını Kopyala (QGIS / WFS)"
                      >
                        {isCopied ? (
                          <Check className="w-4 h-4 text-emerald-400" />
                        ) : (
                          <Copy className="w-4 h-4" />
                        )}
                      </button>

                      <a
                        href={item.url}
                        download
                        className={`px-3 py-2 rounded-lg text-xs font-bold flex items-center gap-1.5 transition-all shadow-md ${
                          item.primary
                            ? 'bg-purple-600 hover:bg-purple-500 text-white shadow-purple-950/50'
                            : 'bg-sky-600 hover:bg-sky-500 text-white shadow-sky-950/50'
                        }`}
                      >
                        <Download className="w-4 h-4" />
                        <span>İndir</span>
                      </a>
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
              QGIS ve ArcGIS Entegrasyon Talimatı
            </h4>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              İndirilen GeoJSON dosyalarını QGIS çalışma alanınıza doğrudan sürükleyip bırakabilirsiniz.
              Alternatif olarak yukarıdaki bağlantı kopyalama düğmesine basarak URL&apos;yi QGIS <em>&quot;Katman Ekle &gt; WFS / GeoJSON Web Kaynağı&quot;</em> bölümüne yapıştırabilirsiniz.
            </p>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>Açık OGC standartları ile uyumlu</span>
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

