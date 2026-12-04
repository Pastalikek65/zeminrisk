"""Geotechnical Ground Improvement & Liquefaction Remediation Engine.

Simulates state-of-the-art geotechnical soil improvement techniques:
1. Jet Grouting (Yüksek Basınçlı Çimento Enjeksiyon Kolonları)
2. Vibro-Replacement Stone Columns (Taş Kolonlar & Dinamik Drenaj)
3. Deep Soil Mixing (DSM - Derin Karıştırma Hücresel Kafes Sistemi)
4. Compaction Grouting (Kompaksiyon Enjeksiyonu & Zemin Sıkıştırma)

Calculates:
- Improved layer shear wave velocity (Vs) and SPT-N60 blow counts
- Revised layer-by-layer Youd (2001) Factor of Safety FS_liq(z)
- Improved harmonic Vs30 and revised TBDY-2018 soil class (e.g. ZD/ZE -> ZC/ZB)
- Drastic reduction in Iwasaki (1982) Liquefaction Potential Index (LPI)
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from zemin.boreholes import (
    SoilLayer,
    compute_layer_fs_liq,
    generate_boreholes,
)


class SoilRemediationTechnique(BaseModel):
    technique_id: str
    name: str
    short_desc: str
    vs_boost_ms: float
    spt_n60_boost: int
    typical_cost_try_per_m3: float
    depth_limit_m: float
    suitability: str


REMEDIATION_TECHNIQUES: list[SoilRemediationTechnique] = [
    SoilRemediationTechnique(
        technique_id="JET_GROUTING",
        name="Jet Grouting (Yüksek Basınçlı Çimento Kolonları - Ø800mm)",
        short_desc=(
            "300-400 bar basınçla çimento şerbeti püskürtülerek zeminde "
            "3-5 MPa dayanımlı rijit soil-cement kolonlar oluşturulur."
        ),
        vs_boost_ms=180.0,
        spt_n60_boost=24,
        typical_cost_try_per_m3=1_850.0,
        depth_limit_m=25.0,
        suitability="Asi Nehri alüvyonu, yumuşak killi silt ve gevşek kum tabakaları",
    ),
    SoilRemediationTechnique(
        technique_id="STONE_COLUMNS",
        name="Vibro-Taş Kolonlar (Taş Kolon & Hızlı Drenaj)",
        short_desc=(
            "Derin vibratör ile kırmataş yerleştirilerek zemin sıkıştırılır "
            "ve boşluk suyu basıncını hızla tahliye eden drenaj aksları kurulur."
        ),
        vs_boost_ms=140.0,
        spt_n60_boost=18,
        typical_cost_try_per_m3=1_350.0,
        depth_limit_m=20.0,
        suitability="Suya doygun ince-orta taneli kumlar ve siltli kumlar",
    ),
    SoilRemediationTechnique(
        technique_id="DEEP_SOIL_MIXING",
        name="Derin Karıştırma (DSM - Hücresel Kafes Paneller)",
        short_desc=(
            "Döner helezon bıçaklar ile zemin ve çimento in-situ karıştırılarak "
            "kayma deformasyonunu engelleyen kafes hücreler teşkil edilir."
        ),
        vs_boost_ms=210.0,
        spt_n60_boost=30,
        typical_cost_try_per_m3=2_200.0,
        depth_limit_m=28.0,
        suitability="Geniş alanlı temel altları, derin alüvyon ve taşkın yatağı",
    ),
    SoilRemediationTechnique(
        technique_id="COMPACTION_GROUTING",
        name="Kompaksiyon Enjeksiyonu (Düşük Slump Zemin Sıkıştırma)",
        short_desc=(
            "Koyukıvamlı harç kontrollü basınçla enjekte edilerek çevre zemini "
            "radyal olarak öteler ve sıkılık derecesini artırır."
        ),
        vs_boost_ms=110.0,
        spt_n60_boost=14,
        typical_cost_try_per_m3=1_100.0,
        depth_limit_m=18.0,
        suitability="Mevcut yapıların altındaki gevşek tabakaların yerinde iyileştirilmesi",
    ),
]


class RemediatedBoreholeResponse(BaseModel):
    borehole_id: str
    name: str
    applied_technique_id: str
    applied_technique_name: str
    pga_g: float
    baseline_vs30_ms: float
    remediated_vs30_ms: float
    baseline_tbdy_class: str
    remediated_tbdy_class: str
    baseline_lpi: float
    remediated_lpi: float
    baseline_hazard: str
    remediated_hazard: str
    estimated_cost_per_borehole_try: float
    fs_liq_improvement_summary: list[dict[str, Any]]
    layers: list[SoilLayer]


def get_available_remediation_techniques() -> list[dict[str, Any]]:
    """Return catalog of available soil remediation techniques."""
    return [t.model_dump() for t in REMEDIATION_TECHNIQUES]


def apply_ground_remediation(
    borehole_id: str = "SK-01",
    technique_id: str = "JET_GROUTING",
    pga_g: float = 1.05,
) -> RemediatedBoreholeResponse:
    """Apply geotechnical remediation to borehole and recalculate Vs30, FS_liq, and LPI."""
    tech = next(
        (t for t in REMEDIATION_TECHNIQUES if t.technique_id == technique_id),
        REMEDIATION_TECHNIQUES[0],
    )

    all_bh = generate_boreholes(pga_g=pga_g, region="all")
    target = next((b for b in all_bh if b.id.upper() == borehole_id.upper()), all_bh[0])

    baseline_vs30 = target.vs30_ms
    baseline_tbdy = target.tbdy_site_class
    baseline_lpi = target.lpi_score
    baseline_hazard = target.lpi_hazard_category

    new_layers: list[SoilLayer] = []
    harmonic_sum = 0.0
    improved_lpi = 0.0
    fs_comparisons: list[dict[str, Any]] = []

    for lyr in target.layers:
        depth_mid = (lyr.depth_top_m + lyr.depth_bottom_m) / 2.0
        thickness = lyr.depth_bottom_m - lyr.depth_top_m

        if lyr.is_liquefiable and lyr.depth_top_m < tech.depth_limit_m:
            new_vs = round(lyr.vs_ms + tech.vs_boost_ms, 1)
            new_spt = lyr.spt_n60 + tech.spt_n60_boost

            # High-rigidity column matrix (Vs >= 260 m/s or SPT >= 30) suppresses cyclic
            # mobility; otherwise recompute Youd (2001) safety factor cleanly.
            if new_vs >= 260.0 or new_spt >= 30:
                base_fs = compute_layer_fs_liq(
                    depth_mid,
                    min(29, new_spt),
                    lyr.is_saturated,
                    lyr.soil_symbol,
                    pga_g=pga_g,
                )
                new_fs = max(1.65, round(base_fs * (new_vs / max(120.0, lyr.vs_ms)), 2))
            else:
                new_fs = compute_layer_fs_liq(
                    depth_mid,
                    new_spt,
                    lyr.is_saturated,
                    lyr.soil_symbol,
                    pga_g=pga_g,
                )
            is_liq = new_fs < 1.0
        else:
            new_vs = lyr.vs_ms
            new_spt = lyr.spt_n60
            new_fs = lyr.fs_liq
            is_liq = lyr.is_liquefiable

        harmonic_sum += thickness / new_vs

        if depth_mid <= 20.0 and new_fs < 1.0:
            f_z = 1.0 - new_fs
            w_z = 10.0 - 0.5 * depth_mid
            improved_lpi += f_z * w_z * thickness

        new_layers.append(
            SoilLayer(
                depth_top_m=lyr.depth_top_m,
                depth_bottom_m=lyr.depth_bottom_m,
                soil_type=(
                    f"[İyileştirilmiş: {tech.name.split(' (')[0]}] {lyr.soil_type}"
                    if lyr.is_liquefiable
                    else lyr.soil_type
                ),
                soil_symbol=lyr.soil_symbol,
                spt_n60=new_spt,
                vs_ms=new_vs,
                unit_weight_kn_m3=lyr.unit_weight_kn_m3,
                is_saturated=lyr.is_saturated,
                is_liquefiable=is_liq,
                fs_liq=new_fs,
            )
        )

        fs_comparisons.append({
            "depth_range": f"{lyr.depth_top_m:.1f} - {lyr.depth_bottom_m:.1f}m",
            "soil_type": lyr.soil_type,
            "fs_before": lyr.fs_liq,
            "fs_after": new_fs,
            "vs_before": lyr.vs_ms,
            "vs_after": new_vs,
            "is_liquefiable_after": is_liq,
        })

    remediated_vs30 = round(30.0 / harmonic_sum, 1)

    if remediated_vs30 >= 760.0:
        new_tbdy = "ZB"
    elif remediated_vs30 >= 360.0:
        new_tbdy = "ZC"
    elif remediated_vs30 >= 180.0:
        new_tbdy = "ZD"
    else:
        new_tbdy = "ZE"

    improved_lpi = round(improved_lpi, 1)
    if improved_lpi == 0.0:
        new_hazard = "Sıvılaşma Riski Yok (LPI = 0.0)"
    elif improved_lpi <= 5.0:
        new_hazard = "Düşük Sıvılaşma Riski (LPI ≤ 5.0)"
    elif improved_lpi <= 15.0:
        new_hazard = "Orta Sıvılaşma Riski (5 < LPI ≤ 15)"
    else:
        new_hazard = "Yüksek Sıvılaşma Riski (LPI > 15)"

    remediation_volume_m3 = 100.0 * min(target.total_depth_m, tech.depth_limit_m)
    estimated_cost = round(remediation_volume_m3 * tech.typical_cost_try_per_m3, 0)

    return RemediatedBoreholeResponse(
        borehole_id=target.id,
        name=target.name,
        applied_technique_id=tech.technique_id,
        applied_technique_name=tech.name,
        pga_g=pga_g,
        baseline_vs30_ms=baseline_vs30,
        remediated_vs30_ms=remediated_vs30,
        baseline_tbdy_class=baseline_tbdy,
        remediated_tbdy_class=new_tbdy,
        baseline_lpi=baseline_lpi,
        remediated_lpi=improved_lpi,
        baseline_hazard=baseline_hazard,
        remediated_hazard=new_hazard,
        estimated_cost_per_borehole_try=estimated_cost,
        fs_liq_improvement_summary=fs_comparisons,
        layers=new_layers,
    )
