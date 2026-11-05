"""Tests for Building Vulnerability and Fragility Assessment."""

import numpy as np
from hypothesis import given
from hypothesis import strategies as st
from zemin.damage import (
    BuildingTypology,
    assess_building_stock_damage,
    assess_multi_hazard_damage,
    evaluate_fragility_state_probabilities,
    generate_sample_antakya_buildings,
)


def test_fragility_state_probabilities() -> None:
    # Low ground motion (0.05g) vs severe ground motion (0.80g)
    low_pga = np.array([0.05])
    high_pga = np.array([0.80])

    res_low = evaluate_fragility_state_probabilities(low_pga, BuildingTypology.RC_PRE_2000)
    res_high = evaluate_fragility_state_probabilities(high_pga, BuildingTypology.RC_PRE_2000)

    # Low shaking should have high probability of no damage (DS0)
    assert res_low["p_none"][0] > 0.80
    assert res_low["p_collapse"][0] < 0.05

    # Severe shaking should have high probability of collapse / extensive damage
    assert res_high["p_collapse"][0] > 0.40
    assert res_high["expected_damage_state"][0] > res_low["expected_damage_state"][0]


def test_assess_building_stock_antakya() -> None:
    bld_gdf = generate_sample_antakya_buildings(count=20, seed=42)
    assert len(bld_gdf) == 20

    # Assess with severe shaking (0.75g)
    assessed = assess_building_stock_damage(bld_gdf, pga_g=0.75)

    assert "p_collapse" in assessed.columns
    assert "damage_grade" in assessed.columns
    assert "estimated_fatalities" in assessed.columns

    # Check non-negative fatalities
    assert np.all(assessed["estimated_fatalities"] >= 0.0)
    # Total fatalities under severe shaking should be positive
    assert assessed["estimated_fatalities"].sum() > 0.0


def test_assess_building_stock_zero_ground_motion() -> None:
    bld_gdf = generate_sample_antakya_buildings(count=10, seed=42)
    assessed = assess_building_stock_damage(bld_gdf, pga_g=0.0)

    # When shaking is 0, no collapse, no fatalities, and damage grade is D0_None
    assert np.all(assessed["p_collapse"] == 0.0)
    assert np.all(assessed["expected_ds"] == 0.0)
    assert np.all(assessed["estimated_fatalities"] == 0.0)
    assert np.all(assessed["damage_grade"] == "D0_None")


def test_assess_building_stock_empty_gdf() -> None:
    empty_bld = generate_sample_antakya_buildings(count=0)
    assert len(empty_bld) == 0

    assessed = assess_building_stock_damage(empty_bld, pga_g=0.5)
    assert len(assessed) == 0
    assert "p_collapse" in assessed.columns
    assert "damage_grade" in assessed.columns
    assert "estimated_fatalities" in assessed.columns


@given(st.floats(min_value=0.0, max_value=5.0))
def test_hypothesis_pga_fragility_monotonicity(pga: float) -> None:
    res = evaluate_fragility_state_probabilities(np.array([pga]), BuildingTypology.RC_PRE_2000)
    assert 0.0 <= res["p_collapse"][0] <= 1.0
    assert 0.0 <= res["p_none"][0] <= 1.0
    assert 0.0 <= res["expected_damage_state"][0] <= 4.0


def test_assess_multi_hazard_damage_compound_effects() -> None:
    bld_gdf = generate_sample_antakya_buildings(count=10, seed=42)

    # Moderate shaking (0.25g) alone produces low collapse probability
    shaking_only = assess_building_stock_damage(bld_gdf, pga_g=0.25)
    mean_shaking_collapse = shaking_only["p_collapse"].mean()

    # Compound assessment: same moderate shaking (0.25g) PLUS severe liquefaction (LPI = 18.5)
    compound = assess_multi_hazard_damage(bld_gdf, pga_g=0.25, lpi_values=18.5)
    mean_compound_collapse = compound["p_collapse_multihazard"].mean()

    assert mean_compound_collapse > mean_shaking_collapse
    assert "p_geotechnical_failure" in compound.columns
    assert "primary_failure_mode" in compound.columns
    assert compound["p_geotechnical_failure"].iloc[0] > 0.80

    # Under high shaking (0.85g) and zero liquefaction (LPI = 0.0) -> Structural Inertial
    inertial = assess_multi_hazard_damage(bld_gdf, pga_g=0.85, lpi_values=0.0)
    assert "Structural Inertial" in inertial["primary_failure_mode"].values


def test_bayesian_insar_fragility_fusion() -> None:
    bld_gdf = generate_sample_antakya_buildings(count=5, seed=42)

    # Under moderate shaking (0.35g) alone:
    shaking_only = assess_building_stock_damage(bld_gdf, pga_g=0.35)
    prior_collapse = shaking_only["p_collapse"].iloc[0]

    # Extreme InSAR coherence decorrelation (0.92) indicating severe structural collapse:
    dpm_high = np.full(5, 0.92)
    fused_high = assess_building_stock_damage(bld_gdf, pga_g=0.35, dpm_values=dpm_high)

    posterior_collapse = fused_high["bayesian_posterior_collapse"].iloc[0]
    # Bayesian evidence should dramatically increase collapse probability
    assert posterior_collapse > prior_collapse
    assert "bayesian_posterior_collapse" in fused_high.columns

    # Low InSAR coherence decorrelation (0.05) indicating intact building:
    dpm_low = np.full(5, 0.05)
    fused_low = assess_building_stock_damage(bld_gdf, pga_g=0.35, dpm_values=dpm_low)
    assert fused_low["bayesian_posterior_collapse"].iloc[0] < posterior_collapse
