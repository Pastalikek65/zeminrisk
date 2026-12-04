import React, { useEffect, useState } from 'react';
import {
  ClipboardCheck,
  CheckCircle2,
  AlertTriangle,
  KeyRound,
  ShieldAlert,
  RefreshCw,
  X,
  Send,
} from 'lucide-react';
import { FieldCalibrationResponse, FieldInspectionRecord } from '../types';
import {
  fetchFieldCalibration,
  getApiKey,
  listFieldInspections,
  setApiKey,
  submitFieldInspection,
} from '../services/api';

interface FieldInspectionModalProps {
  isOpen: boolean;
  onClose: () => void;
  activeRegion: string;
}

export const FieldInspectionModal: React.FC<FieldInspectionModalProps> = ({
  isOpen,
  onClose,
  activeRegion,
}) => {
  const [records, setRecords] = useState<FieldInspectionRecord[]>([]);
  const [calibration, setCalibration] = useState<FieldCalibrationResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [authError, setAuthError] = useState<boolean>(false);
  const [showKeyInput, setShowKeyInput] = useState<boolean>(false);
  const [apiKeyDraft, setApiKeyDraft] = useState<string>(() => getApiKey() || '');

  const [buildingId, setBuildingId] = useState<string>('BLD_42');
  const [inspectorId, setInspectorId] = useState<string>('AFAD-SAHA-04');
  const [atc20Tag, setAtc20Tag] = useState<'GREEN' | 'YELLOW' | 'RED'>('RED');
  const [observedDs, setObservedDs] = useState<number>(3);
  const [predictedCollapseProb, setPredictedCollapseProb] = useState<number>(0.2);
  const [notes, setNotes] = useState<string>('Zemin kat kolon kesme çatlağı gözlendi.');

  const refreshAll = async () => {
    setLoading(true);
    let saw401 = false;
    const onStatus = (st: number) => {
      if (st === 401) saw401 = true;
    };
    try {
      const [items, cal] = await Promise.all([
        listFieldInspections(activeRegion, 50, onStatus),
        fetchFieldCalibration(activeRegion, onStatus),
      ]);
      setAuthError(saw401);
      if (saw401) {
        setShowKeyInput(true);
      }
      setRecords(items);
      setCalibration(cal);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      setApiKeyDraft(getApiKey() || '');
      refreshAll();
    }
  }, [isOpen, activeRegion]);

  if (!isOpen) return null;

  const handleSaveApiKey = async () => {
    setApiKey(apiKeyDraft);
    await refreshAll();
  };

  const handleClearApiKey = async () => {
    setApiKeyDraft('');
    setApiKey(null);
    await refreshAll();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!buildingId.trim()) return;
    setSubmitting(true);
    try {
      const saved = await submitFieldInspection(
        {
          region: activeRegion,
          building_id: buildingId.trim(),
          atc20_tag: atc20Tag,
          observed_ds: observedDs,
          inspector_id: inspectorId.trim() || 'AFAD-FIELD-01',
          predicted_collapse_prob: Math.max(0, Math.min(1, predictedCollapseProb)),
          notes: notes.trim(),
        },
        (st) => {
          if (st === 401) {
            setAuthError(true);
            setShowKeyInput(true);
          }
        }
      );
      if (saved) {
        await refreshAll();
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md">
      <div className="bg-slate-900 border border-slate-700/80 rounded-2xl max-w-4xl w-full shadow-2xl flex flex-col max-h-[92vh] overflow-hidden text-slate-100">
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between bg-slate-950/70">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-400">
              <ClipboardCheck className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white flex items-center gap-2">
                ATC-20 Saha Hasar Tespit & Bayesyen Kalibrasyon ({activeRegion.toUpperCase()})
                <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-mono">
                  Conjugate Beta
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Sahadan gelen Yeşil/Sarı/Kırmızı etiket verileriyle GMPE / Kriging sapma çarpanını anlık güncelleyin
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowKeyInput((v) => !v)}
              className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                authError
                  ? 'bg-rose-500/20 border-rose-500/50 text-rose-200'
                  : 'bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-300'
              }`}
              title="ZEMIN_API_KEY (X-API-Key) ayarla"
            >
              <KeyRound className="w-3.5 h-3.5" />
              <span>API Anahtarı</span>
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-400 hover:text-white transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        <div className="p-6 overflow-y-auto space-y-5 flex-1">
          {(authError || showKeyInput) && (
            <div
              className={`p-3.5 rounded-xl border text-xs space-y-2.5 ${
                authError
                  ? 'bg-rose-950/40 border-rose-500/50 text-rose-100'
                  : 'bg-slate-950/70 border-slate-800 text-slate-200'
              }`}
            >
              <div className="flex items-center gap-2 font-semibold">
                <KeyRound className="w-4 h-4 text-amber-400 shrink-0" />
                <span>
                  {authError
                    ? 'Yetkilendirme Gerekli (HTTP 401): Sunucuda ZEMIN_API_KEY etkin. Saha kayıtlarını okumak ve yazmak için X-API-Key girin.'
                    : 'Saha Servisi Yetkilendirme Anahtarı (X-API-Key)'}
                </span>
              </div>
              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="password"
                  value={apiKeyDraft}
                  onChange={(e) => setApiKeyDraft(e.target.value)}
                  placeholder="ZEMIN_API_KEY değerini girin..."
                  className="flex-1 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
                />
                <button
                  type="button"
                  onClick={handleSaveApiKey}
                  className="px-3.5 py-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 text-white font-semibold"
                >
                  Kaydet & Yenile
                </button>
                <button
                  type="button"
                  onClick={handleClearApiKey}
                  className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700"
                >
                  Temizle
                </button>
              </div>
            </div>
          )}

          {/* Bayesian Calibration Summary */}
          <div className="p-4 rounded-xl bg-slate-950/70 border border-slate-800 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
            <div>
              <span className="text-slate-400 block">Gözlem Sayısı</span>
              <span className="text-lg font-extrabold font-mono text-white">
                {calibration?.sample_size ?? 0} yapı
              </span>
              <span className="text-[10px] text-slate-400 block">
                G:{calibration?.tag_counts.GREEN ?? 0} / S:{calibration?.tag_counts.YELLOW ?? 0} / K:{calibration?.tag_counts.RED ?? 0}
              </span>
            </div>
            <div>
              <span className="text-slate-400 block">Posterior Ağır Hasar Oranı</span>
              <span className="text-lg font-extrabold font-mono text-rose-400">
                %{((calibration?.posterior_mean_heavy_rate ?? 0.1) * 100).toFixed(1)}
              </span>
              <span className="text-[10px] text-slate-400 font-mono block">
                %95 GA: {((calibration?.ci95_low ?? 0) * 100).toFixed(1)}–{((calibration?.ci95_high ?? 0) * 100).toFixed(1)}%
              </span>
            </div>
            <div>
              <span className="text-slate-400 block">Model Sapma Oranı (Bias)</span>
              <span className="text-lg font-extrabold font-mono text-amber-300">
                {calibration?.bias_ratio ?? 1.0}x
              </span>
              <span className="text-[10px] text-slate-400 block">Gözlenen / Öngörülen</span>
            </div>
            <div>
              <span className="text-slate-400 block">Önerilen Kriging Çarpanı</span>
              <span className="text-lg font-extrabold font-mono text-cyan-400">
                {calibration?.recommended_kriging_multiplier ?? 1.0}x
              </span>
              <span className="text-[10px] text-emerald-400 block">Sınır: [0.75x – 1.35x]</span>
            </div>
          </div>

          {/* Submit Form */}
          <form
            onSubmit={handleSubmit}
            className="p-4 rounded-xl bg-slate-850/60 border border-slate-800 space-y-3 text-xs"
          >
            <div className="font-bold text-slate-200">Yeni Saha Gözlem Kaydı Ekle</div>
            <div className="grid grid-cols-1 sm:grid-cols-5 gap-3">
              <label className="space-y-1">
                <span className="text-slate-400 block">Bina ID</span>
                <input
                  value={buildingId}
                  onChange={(e) => setBuildingId(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">ATC-20 Etiketi</span>
                <select
                  value={atc20Tag}
                  onChange={(e) => setAtc20Tag(e.target.value as 'GREEN' | 'YELLOW' | 'RED')}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white"
                >
                  <option value="GREEN">GREEN (Güvenli / Girilebilir)</option>
                  <option value="YELLOW">YELLOW (Kısıtlı Kullanım)</option>
                  <option value="RED">RED (Tehlikeli / Girilmez)</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Hasar Durumu (DS0–DS4)</span>
                <select
                  value={observedDs}
                  onChange={(e) => setObservedDs(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white"
                >
                  <option value={0}>DS0 — Hasarsız</option>
                  <option value={1}>DS1 — Hafif</option>
                  <option value={2}>DS2 — Orta</option>
                  <option value={3}>DS3 — Ağır</option>
                  <option value={4}>DS4 — Göçme</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Model P(Göçme)</span>
                <input
                  type="number"
                  min={0}
                  max={1}
                  step={0.05}
                  value={predictedCollapseProb}
                  onChange={(e) => setPredictedCollapseProb(Number(e.target.value))}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white font-mono"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Ekip Kodu</span>
                <input
                  value={inspectorId}
                  onChange={(e) => setInspectorId(e.target.value)}
                  className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white"
                />
              </label>
            </div>
            <div className="flex flex-col sm:flex-row gap-2 items-stretch sm:items-center">
              <input
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Saha mühendislik notu..."
                className="flex-1 px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-white"
              />
              <button
                type="submit"
                disabled={submitting}
                className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold flex items-center justify-center gap-1.5 disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" />
                {submitting ? 'Kaydediliyor...' : 'Kaydet & Kalibre Et'}
              </button>
            </div>
          </form>

          {/* Inspection History */}
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-slate-300">Son Saha Etiketlemeleri</span>
              {loading && <RefreshCw className="w-3.5 h-3.5 animate-spin text-cyan-400" />}
            </div>
            {records.length === 0 ? (
              <div className="p-4 rounded-xl bg-slate-950/50 border border-slate-800 text-xs text-slate-400 text-center">
                Henüz kayıtlı saha gözlemi bulunmuyor.
              </div>
            ) : (
              <div className="max-h-52 overflow-y-auto rounded-xl border border-slate-800 divide-y divide-slate-800/80 text-xs">
                {records.map((r) => (
                  <div key={r.id} className="px-3 py-2 flex items-center justify-between bg-slate-950/40">
                    <div className="flex items-center gap-2.5">
                      {r.atc20_tag === 'GREEN' && <CheckCircle2 className="w-4 h-4 text-emerald-400" />}
                      {r.atc20_tag === 'YELLOW' && <AlertTriangle className="w-4 h-4 text-amber-400" />}
                      {r.atc20_tag === 'RED' && <ShieldAlert className="w-4 h-4 text-rose-400" />}
                      <div>
                        <span className="font-mono font-bold text-white">{r.building_id}</span>
                        <span className="text-slate-400 ml-2">DS{r.observed_ds} • {r.inspector_id}</span>
                        {r.notes && <div className="text-[11px] text-slate-400">{r.notes}</div>}
                      </div>
                    </div>
                    <span className="text-[10px] font-mono text-slate-500">
                      {r.created_at_utc.slice(0, 19).replace('T', ' ')}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/70 flex items-center justify-between text-xs text-slate-400">
          <span>ATC-20 Rapid Post-Earthquake Safety Evaluation Protocol • SQLite Kalıcı Depolama</span>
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
