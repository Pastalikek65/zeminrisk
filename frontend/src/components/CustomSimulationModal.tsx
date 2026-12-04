import React, { useEffect, useState } from 'react';
import { CityIngestJobStatus, CityRegionDescriptor, CustomSimulationParams } from '../types';
import { fetchCityJobStatus, fetchCityRegions, submitRegionIngest } from '../services/api';
import { Sliders, X, Play, Info, Globe, Download, ChevronDown, ChevronRight } from 'lucide-react';

interface CustomSimulationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onRunSimulation: (params: CustomSimulationParams) => void;
  initialParams?: Partial<CustomSimulationParams>;
}

export const CustomSimulationModal: React.FC<CustomSimulationModalProps> = ({
  isOpen,
  onClose,
  onRunSimulation,
  initialParams,
}) => {
  const [region, setRegion] = useState<'antakya' | 'istanbul'>(initialParams?.region ?? 'antakya');
  const [magnitude, setMagnitude] = useState<number>(initialParams?.magnitude ?? 7.4);
  const [depthKm, setDepthKm] = useState<number>(initialParams?.depthKm ?? 10.0);
  const [epicenterLat, setEpicenterLat] = useState<number>(initialParams?.epicenterLat ?? 36.202);
  const [epicenterLon, setEpicenterLon] = useState<number>(initialParams?.epicenterLon ?? 36.16);
  const [vs30, setVs30] = useState<number>(initialParams?.vs30 ?? 320);
  const [mechanism, setMechanism] = useState<'strike-slip' | 'normal' | 'reverse'>(
    initialParams?.faultMechanism ?? 'strike-slip'
  );
  const [fastMode, setFastMode] = useState<boolean>(initialParams?.fastMode ?? true);
  const [occupancy, setOccupancy] = useState<'NIGHT' | 'DAY' | 'COMMUTE'>(
    initialParams?.occupancy ?? 'NIGHT'
  );
  const [useCsm, setUseCsm] = useState<boolean>(initialParams?.useCsm ?? false);
  const [enableDirectivity, setEnableDirectivity] = useState<boolean>(
    initialParams?.enableDirectivity ?? false
  );
  const [topoSt, setTopoSt] = useState<number>(initialParams?.topoSt ?? 1.0);
  const [krigingPgaMultiplier, setKrigingPgaMultiplier] = useState<number>(
    initialParams?.krigingPgaMultiplier ?? 1.0
  );
  const [lpiDefault, setLpiDefault] = useState<number>(initialParams?.lpiDefault ?? 0);
  const [regions, setRegions] = useState<CityRegionDescriptor[]>([]);
  const [ingestOpen, setIngestOpen] = useState<boolean>(false);
  const [ingestSlug, setIngestSlug] = useState<string>('');
  const [ingestBbox, setIngestBbox] = useState<string>('');
  const [ingestJob, setIngestJob] = useState<CityIngestJobStatus | null>(null);
  const [ingestSubmitting, setIngestSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (!isOpen) return;
    if (initialParams?.region) {
      setRegion(initialParams.region);
    }
    if (initialParams?.magnitude !== undefined) {
      setMagnitude(initialParams.magnitude);
    }
    if (initialParams?.depthKm !== undefined) {
      setDepthKm(initialParams.depthKm);
    }
    if (initialParams?.epicenterLat !== undefined) {
      setEpicenterLat(initialParams.epicenterLat);
    }
    if (initialParams?.epicenterLon !== undefined) {
      setEpicenterLon(initialParams.epicenterLon);
    }
    fetchCityRegions().then(setRegions);
  }, [isOpen, initialParams]);

  useEffect(() => {
    if (!isOpen || !ingestJob) return;
    if (ingestJob.status === 'completed' || ingestJob.status === 'failed') {
      if (ingestJob.status === 'completed') {
        fetchCityRegions().then(setRegions);
      }
      return;
    }
    const timer = window.setInterval(async () => {
      const updated = await fetchCityJobStatus(ingestJob.job_id);
      if (updated) {
        setIngestJob(updated);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [isOpen, ingestJob]);

  if (!isOpen) return null;

  const handleRegionChange = (nextReg: 'antakya' | 'istanbul') => {
    setRegion(nextReg);
    if (nextReg === 'istanbul') {
      setEpicenterLat(40.85);
      setEpicenterLon(28.32);
    } else {
      setEpicenterLat(36.202);
      setEpicenterLon(36.16);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    onRunSimulation({
      magnitude,
      depthKm,
      epicenterLat,
      epicenterLon,
      faultMechanism: mechanism,
      vs30,
      region,
      fastMode,
      occupancy,
      useCsm,
      enableDirectivity,
      topoSt,
      krigingPgaMultiplier,
      lpiDefault,
    });
    onClose();
  };

  const handleStartIngest = async () => {
    const slug = ingestSlug.trim().toLowerCase();
    if (!slug) return;
    let parsedBbox: [number, number, number, number] | undefined;
    if (ingestBbox.trim()) {
      const parts = ingestBbox.split(',').map((s) => parseFloat(s.trim()));
      if (parts.length === 4 && parts.every((n) => Number.isFinite(n))) {
        parsedBbox = [parts[0], parts[1], parts[2], parts[3]];
      }
    }
    setIngestSubmitting(true);
    try {
      const job = await submitRegionIngest({ region: slug, bbox: parsedBbox });
      if (job) setIngestJob(job);
    } finally {
      setIngestSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal-dialog">
        <div className="modal-header">
          <div className="flex items-center gap-2">
            <Sliders className="text-cyan-400" size={18} />
            <h2 className="modal-title">Özel Sismik Dijital İkiz Simülasyonu</h2>
          </div>
          <button className="modal-close-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="modal-body">
          {/* Hedef Bölge */}
          <div className="form-group">
            <label>Hedef Şehir Envanteri (Tam Ölçek):</label>
            <div className="mechanism-options">
              <button
                type="button"
                onClick={() => handleRegionChange('antakya')}
                className={`mech-btn ${region === 'antakya' ? 'mech-btn-active' : ''}`}
              >
                Antakya (127.494 Bina)
              </button>
              <button
                type="button"
                onClick={() => handleRegionChange('istanbul')}
                className={`mech-btn ${region === 'istanbul' ? 'mech-btn-active' : ''}`}
              >
                İstanbul (1.336.590 Bina)
              </button>
            </div>
          </div>

          <div className="form-group">
            <div className="form-label-row">
              <label>Moment Büyüklüğü (Mw):</label>
              <span className="form-val font-mono text-cyan-400">{magnitude.toFixed(1)}</span>
            </div>
            <input
              type="range"
              min="4.5"
              max="8.5"
              step="0.1"
              value={magnitude}
              onChange={(e) => setMagnitude(parseFloat(e.target.value))}
              className="gis-range"
            />
            <div className="flex justify-between text-xs text-gray-500">
              <span>Mw 4.5 (Orta)</span>
              <span>Mw 7.0 (Büyük)</span>
              <span>Mw 8.5 (Çok Büyük)</span>
            </div>
          </div>

          <div className="form-grid-2">
            <div className="form-group">
              <label>Odak Derinliği (km):</label>
              <input
                type="number"
                min="1.0"
                max="50.0"
                step="0.5"
                value={depthKm}
                onChange={(e) => setDepthKm(parseFloat(e.target.value))}
                className="gis-input font-mono"
              />
            </div>
            <div className="form-group">
              <label>Referans Vs30 (m/s):</label>
              <input
                type="number"
                min="150"
                max="1200"
                step="10"
                value={vs30}
                onChange={(e) => setVs30(parseFloat(e.target.value))}
                className="gis-input font-mono"
              />
            </div>
          </div>

          <div className="form-grid-2">
            <div className="form-group">
              <label>Merkez Üssü Enlem (°N):</label>
              <input
                type="number"
                step="0.001"
                value={epicenterLat}
                onChange={(e) => setEpicenterLat(parseFloat(e.target.value))}
                className="gis-input font-mono"
              />
            </div>
            <div className="form-group">
              <label>Merkez Üssü Boylam (°E):</label>
              <input
                type="number"
                step="0.001"
                value={epicenterLon}
                onChange={(e) => setEpicenterLon(parseFloat(e.target.value))}
                className="gis-input font-mono"
              />
            </div>
          </div>

          <div className="form-group">
            <label>Fay Kırılma Mekanizması:</label>
            <div className="mechanism-options">
              {(['strike-slip', 'normal', 'reverse'] as const).map((m) => (
                <button
                  type="button"
                  key={m}
                  onClick={() => setMechanism(m)}
                  className={`mech-btn ${mechanism === m ? 'mech-btn-active' : ''}`}
                >
                  {m === 'strike-slip' ? 'DOĞRULTU ATIMLI' : m === 'normal' ? 'NORMAL' : 'TERS FAY'}
                </button>
              ))}
            </div>
          </div>

          <div className="form-grid-2">
            <div className="form-group">
              <label>GMPE Motor Modu:</label>
              <div className="mechanism-options">
                <button
                  type="button"
                  onClick={() => setFastMode(true)}
                  className={`mech-btn ${fastMode ? 'mech-btn-active' : ''}`}
                >
                  Hızlı (ASB14)
                </button>
                <button
                  type="button"
                  onClick={() => setFastMode(false)}
                  className={`mech-btn ${!fastMode ? 'mech-btn-active' : ''}`}
                >
                  7-GMPE Ağacı
                </button>
              </div>
            </div>

            <div className="form-group">
              <label>Kırılganlık Yöntemi:</label>
              <div className="mechanism-options">
                <button
                  type="button"
                  onClick={() => setUseCsm(false)}
                  className={`mech-btn ${!useCsm ? 'mech-btn-active' : ''}`}
                >
                  Sa(T1)
                </button>
                <button
                  type="button"
                  onClick={() => setUseCsm(true)}
                  className={`mech-btn ${useCsm ? 'mech-btn-active' : ''}`}
                >
                  CSM (Sd)
                </button>
              </div>
            </div>
          </div>

          <div className="form-group">
            <label>Günün Saati / Doluluk Senaryosu (HAZUS):</label>
            <div className="mechanism-options">
              {(['NIGHT', 'DAY', 'COMMUTE'] as const).map((occ) => (
                <button
                  type="button"
                  key={occ}
                  onClick={() => setOccupancy(occ)}
                  className={`mech-btn ${occupancy === occ ? 'mech-btn-active' : ''}`}
                >
                  {occ === 'NIGHT' ? 'GECE (02:00)' : occ === 'DAY' ? 'GÜNDÜZ (14:00)' : 'TRAFİK (17:30)'}
                </button>
              ))}
            </div>
          </div>

          <div className="form-group">
            <label>Dalga 3 Gelişmiş Fizik ve Kalibrasyon Parametreleri:</label>
            <div className="mb-2 flex items-center gap-2 text-xs text-slate-200">
              <input
                id="sim-directivity"
                type="checkbox"
                checked={enableDirectivity}
                onChange={(e) => setEnableDirectivity(e.target.checked)}
                className="accent-cyan-400"
              />
              <label htmlFor="sim-directivity" className="cursor-pointer">
                Fay Doğrultu Yönelimi (Rupture Directivity Pulse) Aktif
              </label>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="text-[11px] text-slate-400 block mb-1">
                  Topografik St ({topoSt.toFixed(2)})
                </label>
                <input
                  type="number"
                  min="0.8"
                  max="1.6"
                  step="0.05"
                  value={topoSt}
                  onChange={(e) => setTopoSt(parseFloat(e.target.value) || 1.0)}
                  className="gis-input font-mono"
                />
              </div>
              <div>
                <label className="text-[11px] text-slate-400 block mb-1">
                  Kriging PGA Çarpanı
                </label>
                <input
                  type="number"
                  min="0.5"
                  max="2.0"
                  step="0.05"
                  value={krigingPgaMultiplier}
                  onChange={(e) => setKrigingPgaMultiplier(parseFloat(e.target.value) || 1.0)}
                  className="gis-input font-mono"
                />
              </div>
              <div>
                <label className="text-[11px] text-slate-400 block mb-1">
                  Varsayılan LPI (0-60)
                </label>
                <input
                  type="number"
                  min="0"
                  max="60"
                  step="1"
                  value={lpiDefault}
                  onChange={(e) => setLpiDefault(parseFloat(e.target.value) || 0)}
                  className="gis-input font-mono"
                />
              </div>
            </div>
          </div>

          {regions.length > 0 && (
            <div className="form-group">
              <label className="flex items-center gap-1.5 text-xs text-slate-300">
                <Globe size={13} className="text-emerald-400" />
                Diskte Hazır Overture Envanterleri (`data/prod`):
              </label>
              <div className="flex flex-wrap gap-1.5 mt-1">
                {regions.map((reg) => (
                  <span
                    key={reg.region}
                    className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-200"
                  >
                    {reg.region} ({(reg.bytes / (1024 * 1024)).toFixed(1)} MB)
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="rounded-lg border border-slate-700/70 bg-slate-900/60 p-2.5">
            <button
              type="button"
              onClick={() => setIngestOpen((v) => !v)}
              className="flex items-center justify-between w-full text-xs font-semibold text-cyan-300"
            >
              <span className="flex items-center gap-1.5">
                <Download size={13} />
                Yeni Bölge İndir (Overture ETL)
              </span>
              {ingestOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
            {ingestOpen && (
              <div className="mt-2.5 flex flex-col gap-2 text-xs">
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    placeholder="Bölge kodu (örn. izmir, bursa)"
                    value={ingestSlug}
                    onChange={(e) => setIngestSlug(e.target.value)}
                    className="gis-input font-mono"
                  />
                  <input
                    type="text"
                    placeholder="İsteğe bağlı bbox: lon1,lat1,lon2,lat2"
                    value={ingestBbox}
                    onChange={(e) => setIngestBbox(e.target.value)}
                    className="gis-input font-mono"
                  />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    disabled={!ingestSlug.trim() || ingestSubmitting}
                    onClick={handleStartIngest}
                    className="px-3 py-1 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-semibold"
                  >
                    {ingestSubmitting ? 'Başlatılıyor...' : 'Bölge İndirmeyi Başlat'}
                  </button>
                  {ingestJob && (
                    <span className="font-mono text-[11px] text-amber-300">
                      {ingestJob.region}: {ingestJob.status} ({ingestJob.progress_pct}% — {ingestJob.stage})
                      {ingestJob.error ? ` | ${ingestJob.error}` : ''}
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>

          <div className="simulation-info-callout">
            <Info size={16} className="text-blue-400 shrink-0" />
            <p className="text-xs text-gray-300">
              Rust `zemin-core` motoru seçilen ilin tüm binalarını hesaplar, 3B MVT vektör
              katmanını günceller ve seçilen hedef bölgeye odaklanır.
            </p>
          </div>

          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose}>
              İptal
            </button>
            <button type="submit" className="btn-primary">
              <Play size={15} />
              Simülasyonu Başlat
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
