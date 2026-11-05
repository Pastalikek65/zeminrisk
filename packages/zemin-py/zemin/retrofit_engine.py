"""Structural Retrofit & Urban Mitigation ROI Decision Engine.

Implements structural strengthening strategies according to TBDY-2018 Chapter 15:
1. Steel Bracing & RC Jacketing (Çelik Çapraz & Betonarme Mantolama)
2. Carbon Fiber Reinforced Polymer (CFRP Karbon Elyaf Sargı)
3. Seismic Base Isolation (Sismik Taban Yalıtımı / Elastomerik İzolatör)
4. Demolition & Urban Renewal (Yıkıp Yeniden Yapım / Kentsel Dönüşüm)

Computes:
- Cost per m² (TRY & USD)
- Ductility improvement (R-factor and overstrength D)
- Revised collapse probability (P_collapse) under scenario PGA
- Avoided financial and fatality losses
- Benefit-Cost Ratio: BCR = (Avoided Loss) / (Retrofit Cost)
"""

from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel


class RetrofitStrategy(BaseModel):
    strategy_id: str
    name: str
    short_desc: str
    cost_try_per_m2: float
    cost_usd_per_m2: float
    execution_duration_months: int
    r_factor_boost: float  # Increase in seismic ductility
    collapse_reduction_factor: float  # Multiplier on P_collapse
    applicable_typologies: list[str]
    disruption_level: str  # "LOW", "MEDIUM", "HIGH"


RETROFIT_STRATEGIES: list[RetrofitStrategy] = [
    RetrofitStrategy(
        strategy_id="CFRP_WRAP",
        name="Karbon Elyaf (CFRP) Kolon Sargılama & Süneklik Artırımı",
        short_desc=(
            "Kolon kesitlerini karbon fiber kumaş ve epoksi ile sararak "
            "kesme güvenliği ve yanal ötelenme kapasitesini katlar."
        ),
        cost_try_per_m2=2_800.0,
        cost_usd_per_m2=82.0,
        execution_duration_months=3,
        r_factor_boost=1.35,
        collapse_reduction_factor=0.35,  # 65% reduction in collapse probability
        applicable_typologies=["RC_Frame", "RC_Dual", "Masonry"],
        disruption_level="LOW",
    ),
    RetrofitStrategy(
        strategy_id="STEEL_BRACING",
        name="Dıştan Çelik Çapraz (Exoskeleton) & Betonarme Mantolama",
        short_desc=(
            "Bina dış cephesine bağlanan çelik kafes sistemleri ve "
            "kritik zemin kat kolon mantolaması."
        ),
        cost_try_per_m2=5_200.0,
        cost_usd_per_m2=152.0,
        execution_duration_months=5,
        r_factor_boost=1.75,
        collapse_reduction_factor=0.18,  # 82% reduction in collapse probability
        applicable_typologies=["RC_Frame", "RC_Dual"],
        disruption_level="MEDIUM",
    ),
    RetrofitStrategy(
        strategy_id="BASE_ISOLATION",
        name="Sismik Taban Yalıtımı (Kurşun Çekirdekli Kauçuk İzolatör)",
        short_desc=(
            "Temel üst kotunda kolonlar krikolarla kesilerek sismik izolatör takılır. "
            "Üst yapı deprem ivmesini hissetmez."
        ),
        cost_try_per_m2=9_500.0,
        cost_usd_per_m2=278.0,
        execution_duration_months=8,
        r_factor_boost=2.50,
        collapse_reduction_factor=0.04,  # 96% reduction in collapse probability
        applicable_typologies=["RC_Frame", "RC_Dual"],
        disruption_level="MEDIUM",
    ),
    RetrofitStrategy(
        strategy_id="URBAN_RENEWAL",
        name="Yıkıp Yeniden Yapım (TBDY-2018 Tam Uyumlu Yeni Yapı)",
        short_desc=(
            "Mevcut binanın yıkılarak radye temel ve perde duvarlı "
            "modern taşıyıcı sistemle yeniden inşası."
        ),
        cost_try_per_m2=22_000.0,
        cost_usd_per_m2=645.0,
        execution_duration_months=16,
        r_factor_boost=3.0,
        collapse_reduction_factor=0.01,  # 99% reduction in collapse probability
        applicable_typologies=["RC_Frame", "RC_Dual", "Masonry"],
        disruption_level="HIGH",
    ),
]


class BuildingRetrofitAnalysis(BaseModel):
    building_id: str
    typology: str
    floors: int
    total_area_m2: float
    current_pga_g: float
    baseline_collapse_prob: float
    baseline_expected_loss_try: float
    strategy_id: str
    strategy_name: str
    retrofit_total_cost_try: float
    retrofit_total_cost_usd: float
    mitigated_collapse_prob: float
    avoided_financial_loss_try: float
    benefit_cost_ratio: float
    lives_protected_estimate: int
    recommendation_verdict: str


def evaluate_building_retrofit(
    building_id: str = "BLD-CEB-042",
    typology: str = "RC_Frame",
    floors: int = 6,
    total_area_m2: float = 1400.0,
    pga_g: float = 1.05,
    strategy_id: str = "STEEL_BRACING",
) -> BuildingRetrofitAnalysis:
    """Evaluate structural retrofit feasibility and financial BCR for a specific building."""
    strategy = next(
        (s for s in RETROFIT_STRATEGIES if s.strategy_id == strategy_id),
        RETROFIT_STRATEGIES[1],
    )

    baseline_collapse = min(0.98, max(0.02, 1.0 / (1.0 + math.exp(-4.2 * (pga_g - 0.60)))))

    unit_replacement_value_try = 22_000.0
    building_total_value_try = total_area_m2 * unit_replacement_value_try
    baseline_loss_try = building_total_value_try * baseline_collapse

    total_cost_try = strategy.cost_try_per_m2 * total_area_m2
    total_cost_usd = strategy.cost_usd_per_m2 * total_area_m2

    mitigated_collapse = max(
        0.005, round(baseline_collapse * strategy.collapse_reduction_factor, 4)
    )
    mitigated_loss_try = building_total_value_try * mitigated_collapse
    avoided_loss_try = max(0.0, baseline_loss_try - mitigated_loss_try)

    bcr = round(avoided_loss_try / max(1.0, total_cost_try), 2)

    estimated_residents = int(total_area_m2 / 30.0)
    lives_saved = int(
        round(estimated_residents * (baseline_collapse - mitigated_collapse) * 0.15)
    )

    if bcr >= 2.5:
        verdict = "ŞİDDETLE TAVSİYE EDİLİR (Yüksek Yatırım Getirisi & Can Güvenliği)"
    elif bcr >= 1.0:
        verdict = "UYGULANABİLİR (Yatırım Maliyetini Karşılar)"
    else:
        verdict = "EKONOMİK DEĞİL (Yeniden Yapım Daha Avantajlı Olabilir)"

    return BuildingRetrofitAnalysis(
        building_id=building_id,
        typology=typology,
        floors=floors,
        total_area_m2=total_area_m2,
        current_pga_g=pga_g,
        baseline_collapse_prob=round(baseline_collapse, 3),
        baseline_expected_loss_try=round(baseline_loss_try, 0),
        strategy_id=strategy.strategy_id,
        strategy_name=strategy.name,
        retrofit_total_cost_try=round(total_cost_try, 0),
        retrofit_total_cost_usd=round(total_cost_usd, 0),
        mitigated_collapse_prob=mitigated_collapse,
        avoided_financial_loss_try=round(avoided_loss_try, 0),
        benefit_cost_ratio=bcr,
        lives_protected_estimate=lives_saved,
        recommendation_verdict=verdict,
    )


def evaluate_portfolio_mitigation(
    pga_g: float = 1.05, building_count: int = 1500
) -> dict[str, Any]:
    """Evaluate district-scale portfolio retrofitting options for Antakya urban stock."""
    strategies_summary: list[dict[str, Any]] = []

    avg_building_area_m2 = 1200.0
    total_stock_area_m2 = building_count * avg_building_area_m2
    baseline_collapse_rate = min(0.92, max(0.05, 1.0 / (1.0 + math.exp(-4.2 * (pga_g - 0.60)))))

    for strat in RETROFIT_STRATEGIES:
        cost_try = strat.cost_try_per_m2 * total_stock_area_m2
        cost_usd = strat.cost_usd_per_m2 * total_stock_area_m2
        new_collapse_rate = baseline_collapse_rate * strat.collapse_reduction_factor
        collapsed_before = int(building_count * baseline_collapse_rate)
        collapsed_after = int(building_count * new_collapse_rate)
        buildings_saved = collapsed_before - collapsed_after

        avoided_rubble_m3 = buildings_saved * 1800.0
        avoided_tents = buildings_saved * 8

        replacement_value_saved = buildings_saved * avg_building_area_m2 * 22_000.0
        bcr = round(replacement_value_saved / max(1.0, cost_try), 2)

        strategies_summary.append({
            "strategy_id": strat.strategy_id,
            "name": strat.name,
            "total_investment_try": cost_try,
            "total_investment_usd": cost_usd,
            "collapsed_buildings_before": collapsed_before,
            "collapsed_buildings_after": collapsed_after,
            "buildings_saved_from_collapse": buildings_saved,
            "avoided_rubble_m3": avoided_rubble_m3,
            "avoided_tents_needed": avoided_tents,
            "benefit_cost_ratio": bcr,
            "disruption_level": strat.disruption_level,
            "execution_duration_months": strat.execution_duration_months,
        })

    return {
        "scenario_pga_g": pga_g,
        "total_analyzed_buildings": building_count,
        "baseline_collapse_rate_pct": round(baseline_collapse_rate * 100.0, 1),
        "strategies": strategies_summary,
    }
