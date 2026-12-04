"""Deterministic Typst AFAD TAMP Situation Report (SitRep) PDF, JSON, HTML & Provenance exporter.

Generates audit-ready Turkish disaster sitreps covering all 6 mandatory AFAD TAMP sections,
explicitly marking missing InSAR layers as 'VERİ BEKLENİYOR' while producing byte-identical
PDFs via fixed compilation timestamps and sorted SHA-256 input provenance manifests.
"""

from __future__ import annotations

import hashlib
import html
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import typst

_GMPE_WEIGHTS: dict[str, float] = {
    "ASB14": 0.200,
    "KAAH15": 0.200,
    "KWB20": 0.150,
    "ASK14": 0.125,
    "BSSA14": 0.100,
    "CB14": 0.100,
    "CY14": 0.125,
}


def _sha256_chunked(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _esc(val: Any) -> str:
    s = str(val)
    for ch in ("\\", "#", "$", "@", "*", "_", "<", ">", "`", "[", "]"):
        s = s.replace(ch, f"\\{ch}")
    return s


def _determine_tamp_level(ops_result: dict[str, Any]) -> int:
    mod_a = ops_result.get("module_a", {})
    mod_e = ops_result.get("module_e", {})
    alerts = mod_e.get("alerts", [])
    collapses = float(mod_a.get("collapse_expected_count", 0.0))
    eff_beds = int(mod_e.get("hospital_effective_beds", 1))
    if "TAMP_LEVEL_4" in alerts or eff_beds <= 0 or collapses >= 5000.0:
        return 4
    if collapses >= 1000.0 or int(mod_e.get("bridge_red_count", 0)) >= 5:
        return 3
    if collapses >= 100.0:
        return 2
    return 1


def generate_tamp_sitrep_bundle(
    ops_result: dict[str, Any],
    out_dir: Path,
    *,
    run_id: str,
    created_utc: str = "2026-11-23T12:00:00Z",
    insar_validation: dict[str, Any] | None = None,
    input_files: list[Path] | None = None,
    zemin_core_version: str = "0.1.0",
) -> dict[str, Any]:
    """Compile byte-deterministic Typst TAMP SitRep PDF plus JSON, HTML, and provenance files."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    dt_utc = datetime.fromisoformat(created_utc.replace("Z", "+00:00")).astimezone(UTC)
    dt_trt = dt_utc + timedelta(hours=3)
    trt_str = dt_trt.strftime("%Y-%m-%d %H:%M:%S TRT")
    utc_str = dt_utc.strftime("%Y-%m-%d %H:%M:%SZ")

    mod_a = ops_result["module_a"]
    mod_b = ops_result["module_b"]
    mod_c = ops_result["module_c"]
    mod_d = ops_result["module_d"]
    mod_e = ops_result["module_e"]
    tamp_level = _determine_tamp_level(ops_result)

    file_hashes: list[dict[str, Any]] = []
    for p in sorted((Path(x) for x in (input_files or [])), key=lambda x: x.name):
        if p.exists() and p.is_file():
            file_hashes.append(
                {
                    "file": p.name,
                    "bytes": p.stat().st_size,
                    "sha256": _sha256_chunked(p),
                }
            )

    ds = mod_a.get("expected_ds_counts", [0.0] * 5)
    bld_count = max(1, int(mod_a.get("building_count", 1)))
    insar_status = "DOĞRULANDI" if insar_validation is not None else "VERİ BEKLENİYOR"
    reg_title = _esc(ops_result["region"].upper())
    mag_val = float(ops_result["mag"])
    occ_title = _esc(ops_result["occupancy"])

    top_sectors = mod_d.get("top_sectors", [])[:5]
    sector_rows = "\n".join(
        f"    [{s['priority_rank']}], [{_esc(s['h3_res8'])}], "
        f"[{s['trapped_persons_est']:.1f}], "
        f"[{s['golden_hour_survival_idx']:.3f}], [{s['required_heavy_teams']}], "
        f"[{s['required_cranes']}], [{_esc(s['access_mode'])}],"
        for s in top_sectors
    )
    if not sector_rows:
        sector_rows = "    [1], [Veri yok], [0.0], [1.000], [0], [0], [VEHICLE],"

    hash_rows = "\n".join(
        f"    [{_esc(h['file'])}], [{h['bytes']}], [`{h['sha256'][:24]}...`],"
        for h in file_hashes
    )
    if not hash_rows:
        hash_rows = "    [—], [0], [Girdi dosyası bildirilmedi],"

    if insar_validation is not None:
        cal_c = insar_validation.get("calibrated_collapse", {})
        cal_s = insar_validation.get("calibrated_severe_ds3_plus", {})
        c_auc = cal_c.get("roc_auc", 0.0)
        c_ece = cal_c.get("ece_10bin", 0.0)
        c_brier = cal_c.get("brier_score", 0.0)
        s_auc = cal_s.get("roc_auc", 0.0)
        p500 = cal_s.get("precision_at_k", {}).get("500", 0.0)
        n_matched = insar_validation.get("matched_buildings", 0)
        insar_block = (
            "\n*Sentinel-1 InSAR DPM & 2023 Doğrulama Metrikleri (5-Katmanlı Mekânsal CV):*\n"
            f"- Eşleşen Bina Sayısı: *{n_matched:,}*\n"
            f"- Göçme (DS4) Kalibre ROC-AUC: *{c_auc:.4f}*, "
            f"ECE: *{c_ece:.4f}*, Brier: *{c_brier:.4f}*\n"
            f"- Ağır/Göçme (DS3+) ROC-AUC: *{s_auc:.4f}*, Precision\\@500: *{p500:.4f}*\n"
        )
    else:
        insar_block = (
            '\n#box(width: 100%, inset: 8pt, radius: 4pt, '
            'fill: rgb("#fef3c7"), stroke: 1pt + rgb("#d97706"))[\n'
            "  *InSAR / Uydu Katmanı: VERİ BEKLENİYOR* — Sentinel-1 koherans farkı haritası "
            "henüz sağlanmadığı için yapısal hasar tahmini yalnızca "
            "7-GMPE/kırılganlık önsel modeline dayanmaktadır.\n"
            "]\n"
        )

    alerts_txt = _esc(", ".join(mod_e.get("alerts", []) + mod_c.get("alerts", [])) or "YOK")
    max_pga = mod_a["max_pga_g"]
    mean_pga = mod_a["mean_pga_g"]
    col_cnt = mod_a["collapse_expected_count"]
    hvy_cnt = mod_a["heavy_or_collapse_count"]
    fat_cnt = mod_a["fatalities_expected"]
    loss_usd = mod_a["economic_loss_usd"]
    loss_try = mod_a["economic_loss_try"]

    typ_source = f"""#set page(paper: "a4", margin: (x: 16mm, y: 18mm))
#set text(size: 9.5pt, lang: "tr")
#set heading(numbering: "1.")

#align(center)[
  #text(size: 14pt, weight: "bold")[T.C. AFAD TAMP DURUM RAPORU (SitRep)]
  #linebreak()
  #text(size: 10pt, fill: rgb("#334155"))[
    ZeminRisk Kurumsal Sismik Dijital İkiz Karar Destek Çıktısı
  ]
]
#line(length: 100%, stroke: 0.75pt + rgb("#0f172a"))

= Olay Özeti ve Tehlike Parametreleri
#table(
  columns: (auto, 1fr, auto, 1fr),
  inset: 5pt,
  [*Olay ID*], [{_esc(run_id)}], [*Bölge / Mw*], [{reg_title} — Mw {mag_val:.1f}],
  [*UTC Zaman*], [{_esc(utc_str)}], [*TRT Zaman*], [{_esc(trt_str)}],
  [*TAMP Seviyesi*], [*Seviye {tamp_level}*], [*Doluluk*], [{occ_title}],
  [*Tepe PGA*], [{max_pga:.3f} g], [*Ort. PGA*], [{mean_pga:.3f} g],
)

= Koordinasyon ve Yapısal Hasar Özeti
Toplam *{bld_count:,}* bina değerlendirildi. Beklenen göçme (DS4): *{col_cnt:.1f}* |
Ağır+Göçme (DS3+DS4): *{hvy_cnt:.1f}* | Tahmini Can Kaybı: *{fat_cnt:.1f}* |
Doğrudan Kayıp: *\\${loss_usd:,.0f} ({loss_try:,.0f} TRY)*.

#table(
  columns: (1fr, 1fr, 1fr, 1fr, 1fr),
  inset: 5pt,
  [*DS0 Hasarsız*], [*DS1 Hafif*], [*DS2 Orta*], [*DS3 Ağır*], [*DS4 Göçme*],
  [{ds[0]:,.1f}], [{ds[1]:,.1f}], [{ds[2]:,.1f}], [{ds[3]:,.1f}], [{ds[4]:,.1f}],
)
{insar_block}

= Arama ve Kurtarma (A/K — Modül D)
Aktif öncelikli sektör: *{mod_d['sector_count']}* |
İzole (Hava/Yaya): *{mod_d['air_or_foot_count']}* |
Ters Yön (Contraflow): *{mod_d['contraflow_count']}* |
Ağır A/K Ekibi: *{mod_d['total_required_teams']}* |
Vinç: *{mod_d['total_required_cranes']}*.

#table(
  columns: (auto, auto, auto, auto, auto, auto, 1fr),
  inset: 4pt,
  [*Sıra*], [*H3 Sektör*], [*Mahsur*], [*Altın Saat*], [*Ekip*], [*Vinç*], [*Erişim*],
{sector_rows}
)

= Barınma ve Toplanma Alanları (Modül C & SPHERE)
- Yerinden Edilen: *{mod_c['total_displaced_persons']:,}* kişi |
  Kamp Kapasitesi: *{mod_c['total_camp_capacity_persons']:,}* kişi
- Yerleştirilen: *{mod_c['assigned_persons']:,}* |
  Karşılanamayan Açık: *{mod_c['unassigned_deficit_persons']:,}* |
  Doluluk: *%{mod_c['global_occupancy_pct']:.1f}*
- *UN SPHERE Günlük İhtiyaç:* *{mod_c['sphere_daily_potable_water_liters']:,} L* içme suyu
  (15 L/kişi) | *{mod_c['sphere_daily_meals']:,}* öğün (3/gün).

= Ulaşım, Altyapı ve Kritik Tesisler (Modül B & E)
- Yol Ağı: *{mod_b['edge_count']:,}* kesim ({mod_b['total_length_km']:.1f} km) |
  Kapanan Kesim: *{mod_b['blocked_edge_count']:,}* ({mod_b['blocked_length_km']:.2f} km) |
  İzole H3: *{mod_b['isolated_target_count']}*
- Hastane Etkin Yatak:
  *{mod_e['hospital_effective_beds']:,} / {mod_e['hospital_nominal_beds']:,}* |
  Hasta Akını: *{mod_e['total_patient_surge']:.1f}* |
  Kırmızı Köprü: *{mod_e['bridge_red_count']}*
- Aktif Uyarılar: *{alerts_txt}*

= Bilimsel Doğrulama ve Denetim İzi (Provenance)
- Motor: `zemin-core v{_esc(zemin_core_version)}` |
  Hızlı Mod: `{mod_a['fast_mode']}` |
  GMPE Ağırlıkları: `ASB14=0.20, KAAH15=0.20, KWB20=0.15, ASK14/CY14=0.125, BSSA14/CB14=0.10`
#table(
  columns: (1fr, auto, auto),
  inset: 4pt,
  [*Girdi Dosyası*], [*Boyut (B)*], [*SHA-256 Özeti*],
{hash_rows}
)
"""

    typ_path = out_dir / f"{run_id}_sitrep.typ"
    pdf_path = out_dir / f"{run_id}_sitrep.pdf"
    json_path = out_dir / f"{run_id}_sitrep.json"
    html_path = out_dir / f"{run_id}_sitrep.html"
    prov_path = out_dir / f"{run_id}_provenance.json"

    typ_bytes = typ_source.encode("utf-8")
    typ_path.write_bytes(typ_bytes)

    t0 = time.perf_counter()
    pdf_bytes = bytes(typst.compile(typ_bytes, timestamp=dt_utc))
    compile_ms = (time.perf_counter() - t0) * 1000.0
    pdf_path.write_bytes(pdf_bytes)
    pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    sitrep_json: dict[str, Any] = {
        "run_id": run_id,
        "created_utc": utc_str,
        "created_trt": trt_str,
        "tamp_level": tamp_level,
        "insar_status": insar_status,
        "insar_validation": insar_validation,
        "gmpe_logic_tree_weights": _GMPE_WEIGHTS,
        "sections": {
            "1_event_summary": {
                "region": ops_result["region"],
                "mag": ops_result["mag"],
                "occupancy": ops_result["occupancy"],
                "max_pga_g": mod_a["max_pga_g"],
                "mean_pga_g": mod_a["mean_pga_g"],
            },
            "2_structural_damage": mod_a,
            "3_sar_module_d": mod_d,
            "4_shelter_module_c": mod_c,
            "5_lifelines_module_b_e": {"road": mod_b, "infrastructure": mod_e},
            "6_provenance": {
                "zemin_core_version": zemin_core_version,
                "pdf_sha256": pdf_sha256,
                "input_files": file_hashes,
            },
        },
    }
    json_path.write_text(json.dumps(sitrep_json, indent=2, ensure_ascii=False), encoding="utf-8")

    css_rule = (
        "body{font-family:system-ui,sans-serif;max-width:960px;margin:24px auto;"
        "padding:0 16px;color:#0f172a}"
        ".warn{background:#fef3c7;border:1px solid #d97706;padding:10px;"
        "border-radius:6px;margin:12px 0}"
        "table{border-collapse:collapse;width:100%;margin:10px 0}"
        "td,th{border:1px solid #cbd5e1;padding:6px;text-align:left}"
    )
    html_doc = (
        "<!doctype html>\n<html lang=\"tr\"><head><meta charset=\"utf-8\">\n"
        f"<title>AFAD TAMP SitRep — {html.escape(run_id)}</title>\n"
        f"<style>{css_rule}</style>\n</head><body>\n"
        f"<h1>T.C. AFAD TAMP Durum Raporu (SitRep) — {html.escape(run_id)}</h1>\n"
        f"<p><strong>Bölge:</strong> {html.escape(ops_result['region'].upper())} | "
        f"<strong>Mw:</strong> {mag_val:.1f} | "
        f"<strong>TAMP Seviyesi:</strong> Seviye {tamp_level} | "
        f"<strong>Zaman:</strong> {html.escape(utc_str)} ({html.escape(trt_str)})</p>\n"
        f'<div class="warn"><strong>InSAR Durumu:</strong> {html.escape(insar_status)}</div>\n'
        "<h2>Yapısal Hasar (Modül A)</h2>\n"
        f"<p>Bina: {bld_count:,} | Göçme (DS4): {col_cnt:.1f} | "
        f"Ağır+Göçme: {hvy_cnt:.1f} | Can Kaybı: {fat_cnt:.1f}</p>\n"
        "<h2>Arama Kurtarma &amp; Barınma (Modül C–D)</h2>\n"
        f"<p>A/K Sektör: {mod_d['sector_count']} (İzole AIR/FOOT: {mod_d['air_or_foot_count']}) | "
        f"Yerinden Edilen: {mod_c['total_displaced_persons']:,} | "
        f"SPHERE Su: {mod_c['sphere_daily_potable_water_liters']:,} L | "
        f"Açık/Deficit: {mod_c['unassigned_deficit_persons']:,}</p>\n"
        "<h2>Ulaşım &amp; Altyapı (Modül B–E)</h2>\n"
        f"<p>Kapanan Yol: {mod_b['blocked_length_km']:.2f} km | "
        f"Etkin Yatak: {mod_e['hospital_effective_beds']:,}/"
        f"{mod_e['hospital_nominal_beds']:,}</p>\n"
        "<h2>Denetim İzi (Provenance)</h2>\n"
        f"<p>PDF SHA-256: <code>{pdf_sha256}</code></p>\n</body></html>"
    )
    html_path.write_text(html_doc, encoding="utf-8")

    prov = {
        "run_id": run_id,
        "created_utc": utc_str,
        "zemin_core_version": zemin_core_version,
        "compile_ms": round(compile_ms, 2),
        "pdf_bytes": len(pdf_bytes),
        "pdf_sha256": pdf_sha256,
        "insar_status": insar_status,
        "input_files": file_hashes,
    }
    prov_path.write_text(json.dumps(prov, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "run_id": run_id,
        "tamp_level": tamp_level,
        "insar_status": insar_status,
        "compile_ms": round(compile_ms, 2),
        "pdf_bytes": len(pdf_bytes),
        "pdf_sha256": pdf_sha256,
        "pdf_path": str(pdf_path),
        "typ_path": str(typ_path),
        "json_path": str(json_path),
        "html_path": str(html_path),
        "provenance_path": str(prov_path),
    }
