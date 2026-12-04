//! Ground Motion Prediction Equations (GMPE) Engine.
//!
//! Provides high-performance, zero-allocation computation of ground motion intensity
//! measures (PGA, PGV, SA) and converted Modified Mercalli Intensity (MMI).
//! Calibrated for active tectonic shallow crustal regions with specific European/Middle Eastern
//! empirical parameters (Akkar, Sandıkkaya & Bommer 2014 [ASB14]).

use serde::{Deserialize, Serialize};

/// Tectonic faulting style mechanism
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum FaultMechanism {
    StrikeSlip,
    Normal,
    Reverse,
}

/// Computed Ground Motion Intensity values at a specific site
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct GroundMotionIntensity {
    /// Peak Ground Acceleration in units of g (gravity)
    pub pga_g: f64,
    /// Peak Ground Velocity in cm/s
    pub pgv_cms: f64,
    /// Spectral Acceleration at T = 0.3s in g
    pub sa_03s_g: f64,
    /// Spectral Acceleration at T = 1.0s in g
    pub sa_10s_g: f64,
    /// Instrumental Modified Mercalli Intensity (1.0 to 10.0 scale)
    pub mmi: f64,
    /// Total aleatory standard deviation (ln scale)
    pub sigma_ln: f64,
}

/// GMPE Model selector
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
pub enum GmpeModel {
    /// Akkar, Sandıkkaya, and Bommer (2014) - Recommended for Turkey and Mediterranean
    #[default]
    AkkarBommer2014,
    /// Standard Point-Source Attenuation (high-speed fallback)
    PointSourceExponential,
}

/// Parameters defining the earthquake rupture source
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct EarthquakeSource {
    pub magnitude: f64,
    pub depth_km: f64,
    pub mechanism: FaultMechanism,
}

impl EarthquakeSource {
    pub fn new(magnitude: f64, depth_km: f64, mechanism: FaultMechanism) -> Self {
        let mag = if magnitude.is_finite() {
            magnitude.clamp(1.0, 10.0)
        } else {
            6.0
        };
        let depth = if depth_km.is_finite() {
            depth_km.max(0.0)
        } else {
            10.0
        };
        Self {
            magnitude: mag,
            depth_km: depth,
            mechanism,
        }
    }
}

/// Site conditions for ground motion evaluation
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct SiteCondition {
    /// Time-averaged shear wave velocity down to 30m depth (m/s)
    pub vs30: f64,
}

impl Default for SiteCondition {
    fn default() -> Self {
        // Eurocode 8 / NEHRP Class C/D default
        Self { vs30: 360.0 }
    }
}

impl SiteCondition {
    pub fn new(vs30: f64) -> Self {
        let val = if vs30.is_finite() && vs30 > 0.0 {
            vs30.clamp(100.0, 2000.0)
        } else {
            360.0
        };
        Self { vs30: val }
    }
}

/// Calculate ground motion intensity using the selected GMPE model.
pub fn calculate_ground_motion(
    source: &EarthquakeSource,
    site: &SiteCondition,
    r_jb_km: f64,
    model: GmpeModel,
) -> GroundMotionIntensity {
    match model {
        GmpeModel::AkkarBommer2014 => calculate_asb14(source, site, r_jb_km),
        GmpeModel::PointSourceExponential => calculate_point_source(source, site, r_jb_km),
    }
}

#[inline]
fn build_asb14_inputs(
    source: &EarthquakeSource,
    site: &SiteCondition,
    r_jb_km: f64,
) -> crate::gmpe_models::GmmInputs {
    let mw = if source.magnitude.is_finite() {
        source.magnitude.clamp(1.0, 10.0)
    } else {
        6.0
    };
    let depth = if source.depth_km.is_finite() {
        source.depth_km.max(0.0)
    } else {
        10.0
    };
    let r_jb = if r_jb_km.is_finite() {
        r_jb_km.max(0.0)
    } else {
        0.0
    };
    let vs30 = if site.vs30.is_finite() && site.vs30 > 0.0 {
        site.vs30.clamp(100.0, 2000.0)
    } else {
        360.0
    };
    let rake_deg = match source.mechanism {
        FaultMechanism::StrikeSlip => 0.0,
        FaultMechanism::Normal => -90.0,
        FaultMechanism::Reverse => 90.0,
    };
    crate::gmpe_models::GmmInputs {
        mag: mw,
        rake_deg,
        hypo_depth_km: depth,
        r_jb_km: r_jb,
        r_rup_km: (r_jb * r_jb + depth * depth).sqrt().max(1.0),
        r_x_km: r_jb,
        vs30_ms: vs30,
        ..crate::gmpe_models::GmmInputs::default()
    }
}

/// Implementation of Akkar, Sandıkkaya & Bommer (2014) for PGA, PGV, SA(0.3), SA(1.0).
/// Delegates directly to the OpenQuake-calibrated `eval_asb14` cleanroom engine so all
/// ShakeMap, raster, tile, and validation paths share one verified coefficient source.
fn calculate_asb14(
    source: &EarthquakeSource,
    site: &SiteCondition,
    r_jb_km: f64,
) -> GroundMotionIntensity {
    use crate::gmpe_models::{eval_asb14, ImtQuery};

    let inp = build_asb14_inputs(source, site, r_jb_km);
    let pga = eval_asb14(&inp, ImtQuery::Pga);
    let pgv = eval_asb14(&inp, ImtQuery::Pgv);
    let sa03 = eval_asb14(&inp, ImtQuery::Sa(0.3));
    let sa10 = eval_asb14(&inp, ImtQuery::Sa(1.0));

    let pga_g = if pga.median.is_finite() {
        pga.median.clamp(1e-5, 5.0)
    } else {
        1e-5
    };
    let pgv_cms = if pgv.median.is_finite() {
        pgv.median.clamp(1e-4, 300.0)
    } else {
        1e-4
    };
    let sa_03s_g = if sa03.median.is_finite() {
        sa03.median.clamp(1e-5, 5.0)
    } else {
        1e-5
    };
    let sa_10s_g = if sa10.median.is_finite() {
        sa10.median.clamp(1e-5, 5.0)
    } else {
        1e-5
    };

    // Wald et al. (1999) / Worden et al. (2012) Instrumental MMI conversion
    let mmi = convert_pga_pgv_to_mmi(pga_g, pgv_cms);

    GroundMotionIntensity {
        pga_g,
        pgv_cms,
        sa_03s_g,
        sa_10s_g,
        mmi,
        sigma_ln: pga.sigma_total,
    }
}

/// Discrete Response Spectrum across standard periods
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ResponseSpectrum {
    pub periods: Vec<f64>,
    pub sa_g: Vec<f64>,
    pub tbdy_design_sa_g: Vec<f64>,
    pub pga_g: f64,
    pub pgv_cms: f64,
}

/// Standard periods for structural response evaluation (seconds)
pub const STANDARD_PERIODS: [f64; 14] = [
    0.01, 0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0,
];

/// Calculate full Response Spectrum Sa(T) and TBDY-2018 Design Spectrum
pub fn calculate_response_spectrum(
    source: &EarthquakeSource,
    site: &SiteCondition,
    r_jb_km: f64,
    s_ds: f64,
    s_d1: f64,
) -> ResponseSpectrum {
    use crate::gmpe_models::{eval_asb14, ImtQuery};

    let base = calculate_asb14(source, site, r_jb_km);
    let inp = build_asb14_inputs(source, site, r_jb_km);
    let periods = STANDARD_PERIODS.to_vec();
    let mut sa_g = Vec::with_capacity(periods.len());

    for &t in &periods {
        let imt = if t <= 0.015 {
            ImtQuery::Pga
        } else {
            ImtQuery::Sa(t)
        };
        let eval = eval_asb14(&inp, imt);
        let sa = if eval.median.is_finite() {
            eval.median.clamp(1e-5, 8.0)
        } else {
            base.pga_g
        };
        sa_g.push(sa);
    }

    let tbdy_design_sa_g = tbdy_2018_design_spectrum(s_ds, s_d1, &periods);

    ResponseSpectrum {
        periods,
        sa_g,
        tbdy_design_sa_g,
        pga_g: base.pga_g,
        pgv_cms: base.pgv_cms,
    }
}

/// Compute official TBDY-2018 Design Response Spectrum Sae(T) (§2.3.4.1)
pub fn tbdy_2018_design_spectrum(s_ds: f64, s_d1: f64, periods: &[f64]) -> Vec<f64> {
    let s_ds = s_ds.max(0.01);
    let s_d1 = s_d1.max(0.005);
    let t_a = 0.2 * s_d1 / s_ds;
    let t_b = s_d1 / s_ds;
    let t_l = 6.0;

    periods
        .iter()
        .map(|&t| {
            if t < t_a {
                (0.4 + 0.6 * (t / t_a)) * s_ds
            } else if t <= t_b {
                s_ds
            } else if t <= t_l {
                s_d1 / t
            } else {
                s_d1 * t_l / (t * t)
            }
        })
        .collect()
}

/// Fallback point source attenuation
fn calculate_point_source(
    source: &EarthquakeSource,
    site: &SiteCondition,
    r_jb_km: f64,
) -> GroundMotionIntensity {
    let mw = if source.magnitude.is_finite() {
        source.magnitude.clamp(1.0, 10.0)
    } else {
        6.0
    };
    let depth = if source.depth_km.is_finite() {
        source.depth_km.max(0.0)
    } else {
        10.0
    };
    let r = if r_jb_km.is_finite() {
        r_jb_km.max(0.0)
    } else {
        0.0
    };
    let rhypo = (r.powi(2) + depth.powi(2)).sqrt().max(1.0);
    let vs30 = if site.vs30.is_finite() && site.vs30 > 0.0 {
        site.vs30.clamp(50.0, 3000.0)
    } else {
        360.0
    };
    let vs30_amplification = (760.0 / vs30).powf(0.35);

    // Joyner-Boore point source approximation: ln(PGA) = c0 + c1*M - ln(R) - c2*R
    let ln_pga = -1.25 + 0.85 * mw - rhypo.ln() - 0.0045 * rhypo;
    let pga_g = if ln_pga.is_finite() {
        (ln_pga.exp() * vs30_amplification).clamp(1e-5, 4.0)
    } else {
        1e-5
    };
    let pgv_term = pga_g * 110.0 * (mw / 6.0);
    let pgv_cms = if pgv_term.is_finite() {
        pgv_term.clamp(1e-4, 250.0)
    } else {
        1e-4
    };
    let sa_03s_g = (pga_g * 2.2).clamp(1e-5, 8.0);
    let sa_10s_g = (pga_g * 0.8).clamp(1e-5, 5.0);
    let mmi = convert_pga_pgv_to_mmi(pga_g, pgv_cms);

    GroundMotionIntensity {
        pga_g,
        pgv_cms,
        sa_03s_g,
        sa_10s_g,
        mmi,
        sigma_ln: 0.70,
    }
}

/// Converts PGA (g) and PGV (cm/s) to Instrumental Modified Mercalli Intensity (MMI).
/// Implements Worden et al. (2012) continuous piecewise bilinear regressions.
///
/// Reference:
/// Worden, C. B., Gerstenberger, M. C., Rhoades, D. A., & Wald, D. J. (2012).
/// "Probabilistic conversion of ground motion to Modified Mercalli Intensity."
/// Computer & Geosciences, 44, 46-54.
#[inline]
pub fn convert_pga_pgv_to_mmi(pga_g: f64, pgv_cms: f64) -> f64 {
    let safe_pga = if pga_g.is_finite() && pga_g > 0.0 {
        pga_g.max(1e-6)
    } else {
        1e-6
    };
    // Convert PGA in g to cm/s^2 (Gal) for Worden (2012) regressions
    let pga_cms2 = safe_pga * 980.665;
    let log_pga = pga_cms2.log10();

    // Worden (2012) Table 3 for PGA (cm/s^2): log10(t1) = 1.57 (approx 37.15 cm/s^2 = 0.038g)
    let mmi_pga = if log_pga <= 1.57 {
        1.78 + 1.55 * log_pga
    } else {
        -1.60 + 3.70 * log_pga
    };

    let safe_pgv = if pgv_cms.is_finite() && pgv_cms > 0.0 {
        pgv_cms.max(1e-4)
    } else {
        1e-4
    };
    let log_pgv = safe_pgv.log10();

    // Worden (2012) Table 3 for PGV (cm/s): log10(t2) = 0.53 (approx 3.39 cm/s)
    let mmi_pgv = if log_pgv <= 0.53 {
        3.78 + 1.80 * log_pgv
    } else {
        3.29 + 2.72 * log_pgv
    };

    // For low shaking (MMI < 4.5), PGA governs; for high shaking (MMI >= 4.5),
    // structural damage correlates more strongly with PGV
    let mmi = if mmi_pga < 4.5 {
        mmi_pga
    } else if mmi_pga < 7.0 {
        let w = (mmi_pga - 4.5) / 2.5;
        (1.0 - w) * mmi_pga + w * mmi_pgv
    } else {
        mmi_pgv
    };

    if mmi.is_finite() {
        mmi.clamp(1.0, 10.0)
    } else {
        1.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_major_earthquake_epicenter_near_field() {
        // Simulation of Kahramanmaraş M7.8 epicenter near Pazarcık
        let source = EarthquakeSource::new(7.8, 10.0, FaultMechanism::StrikeSlip);
        let site = SiteCondition::new(320.0); // Soft rock / stiff soil

        // Epicentral near field (5 km)
        let intensity = calculate_ground_motion(&source, &site, 5.0, GmpeModel::AkkarBommer2014);

        // Near field of M7.8 under OpenQuake ASB14 + Worden (2012) yields severe shaking (PGA > 0.4g, MMI ~7.8)
        assert!(
            intensity.pga_g > 0.40,
            "PGA should be severe near M7.8 rupture, got: {}",
            intensity.pga_g
        );
        assert!(
            intensity.mmi >= 7.5,
            "MMI should be >= 7.5 (severe near-field shaking), got: {}",
            intensity.mmi
        );
        assert!(intensity.pgv_cms > 40.0, "PGV should be high");
    }

    #[test]
    fn test_far_field_attenuation() {
        let source = EarthquakeSource::new(7.0, 15.0, FaultMechanism::StrikeSlip);
        let site = SiteCondition::default();

        let near = calculate_ground_motion(&source, &site, 10.0, GmpeModel::AkkarBommer2014);
        let far = calculate_ground_motion(&source, &site, 150.0, GmpeModel::AkkarBommer2014);

        assert!(
            near.pga_g > far.pga_g * 5.0,
            "Near motion must be substantially higher than at 150km"
        );
        assert!(near.mmi > far.mmi);
    }

    #[test]
    fn test_extreme_scenario_mw95_zero_distance_soft_soil() {
        // Extreme scenario: Mw 9.5 mega-thrust/great earthquake, 0 km distance, soft soil (100 m/s)
        let source = EarthquakeSource::new(9.5, 0.0, FaultMechanism::Reverse);
        let site = SiteCondition::new(100.0);

        for model in [
            GmpeModel::AkkarBommer2014,
            GmpeModel::PointSourceExponential,
        ] {
            let intensity = calculate_ground_motion(&source, &site, 0.0, model);

            assert!(intensity.pga_g.is_finite(), "PGA must be finite");
            assert!(
                intensity.pga_g > 0.0 && intensity.pga_g <= 5.0,
                "PGA in range"
            );
            assert!(intensity.pgv_cms.is_finite(), "PGV must be finite");
            assert!(
                intensity.pgv_cms > 0.0 && intensity.pgv_cms <= 300.0,
                "PGV in range"
            );
            assert!(intensity.sa_03s_g.is_finite(), "SA 0.3s must be finite");
            assert!(intensity.sa_10s_g.is_finite(), "SA 1.0s must be finite");
            assert!(intensity.mmi.is_finite(), "MMI must be finite");
            assert!(
                (1.0..=10.0).contains(&intensity.mmi),
                "MMI must be within [1, 10]"
            );
        }
    }

    #[test]
    fn test_boundary_conditions_zero_and_nan() {
        // Test direct struct instantiation with degenerate/extreme values
        let source_degenerate = EarthquakeSource {
            magnitude: f64::NAN,
            depth_km: -10.0,
            mechanism: FaultMechanism::StrikeSlip,
        };
        let site_zero = SiteCondition { vs30: 0.0 };
        let site_neg = SiteCondition { vs30: -500.0 };
        let site_nan = SiteCondition { vs30: f64::NAN };

        for site in [site_zero, site_neg, site_nan] {
            let res = calculate_ground_motion(
                &source_degenerate,
                &site,
                -5.0,
                GmpeModel::AkkarBommer2014,
            );
            assert!(res.pga_g.is_finite());
            assert!(res.pgv_cms.is_finite());
            assert!(res.mmi.is_finite());
            assert!(res.pga_g > 0.0);
            assert!(res.pgv_cms > 0.0);
        }
    }

    #[test]
    fn test_mmi_conversion_extremes() {
        assert_eq!(convert_pga_pgv_to_mmi(0.0, 0.0), 1.0);
        assert_eq!(convert_pga_pgv_to_mmi(-1.0, -1.0), 1.0);
        assert_eq!(convert_pga_pgv_to_mmi(f64::NAN, f64::NAN), 1.0);
        assert_eq!(convert_pga_pgv_to_mmi(10.0, 500.0), 10.0);
    }

    #[test]
    fn test_property_based_parameter_sweep() {
        let mechanisms = [
            FaultMechanism::StrikeSlip,
            FaultMechanism::Normal,
            FaultMechanism::Reverse,
        ];
        let models = [
            GmpeModel::AkkarBommer2014,
            GmpeModel::PointSourceExponential,
        ];

        let mags = [1.0, 5.0, 7.0, 7.8, 9.5];
        let depths = [0.0, 5.0, 15.0, 50.0];
        let distances = [0.0, 0.5, 10.0, 100.0, 500.0];
        let vs30s = [100.0, 360.0, 760.0, 1500.0];

        for &mw in &mags {
            for &depth in &depths {
                for &mech in &mechanisms {
                    let source = EarthquakeSource::new(mw, depth, mech);
                    for &vs30 in &vs30s {
                        let site = SiteCondition::new(vs30);
                        for &r in &distances {
                            for &model in &models {
                                let res = calculate_ground_motion(&source, &site, r, model);
                                assert!(
                                    res.pga_g.is_finite(),
                                    "PGA must be finite for Mw={mw}, r={r}, vs30={vs30}"
                                );
                                assert!(
                                    res.pgv_cms.is_finite(),
                                    "PGV must be finite for Mw={mw}, r={r}, vs30={vs30}"
                                );
                                assert!(res.sa_03s_g.is_finite());
                                assert!(res.sa_10s_g.is_finite());
                                assert!(res.mmi.is_finite());
                                assert!(res.pga_g > 0.0 && res.pga_g <= 5.0);
                                assert!(res.pgv_cms > 0.0 && res.pgv_cms <= 300.0);
                                assert!((1.0..=10.0).contains(&res.mmi));
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn test_calculate_response_spectrum_and_tbdy() {
        let source = EarthquakeSource::new(7.8, 10.0, FaultMechanism::StrikeSlip);
        let site = SiteCondition::new(360.0);
        let spec = calculate_response_spectrum(&source, &site, 5.0, 1.5, 0.45);

        assert_eq!(spec.periods.len(), STANDARD_PERIODS.len());
        assert_eq!(spec.sa_g.len(), STANDARD_PERIODS.len());
        assert_eq!(spec.tbdy_design_sa_g.len(), STANDARD_PERIODS.len());

        // Peak spectral acceleration should be at least as large as PGA
        let max_sa = spec.sa_g.iter().cloned().fold(f64::NAN, f64::max);
        assert!(max_sa >= spec.pga_g);

        // TBDY plateau check: at T between Ta (0.06s) and Tb (0.30s), Sae(T) = S_DS = 1.5g
        let idx_02s = spec
            .periods
            .iter()
            .position(|&t| (t - 0.2).abs() < 1e-4)
            .unwrap();
        assert!((spec.tbdy_design_sa_g[idx_02s] - 1.5).abs() < 1e-3);
    }

    #[test]
    fn test_asb14_reference_rock_and_nonlinear_site_term() {
        let source = EarthquakeSource::new(6.8, 10.0, FaultMechanism::StrikeSlip);
        let rock = SiteCondition::new(750.0);
        let soft = SiteCondition::new(220.0);
        let inp_rock = build_asb14_inputs(&source, &rock, 25.0);
        let eval_rock =
            crate::gmpe_models::eval_asb14(&inp_rock, crate::gmpe_models::ImtQuery::Pga);
        let res_rock = calculate_ground_motion(&source, &rock, 25.0, GmpeModel::AkkarBommer2014);
        assert!(
            (res_rock.pga_g - eval_rock.median).abs() < 1e-12,
            "gmpe::calculate_ground_motion must match gmpe_models::eval_asb14 identically"
        );
        let res_soft = calculate_ground_motion(&source, &soft, 25.0, GmpeModel::AkkarBommer2014);
        assert!(
            res_soft.pga_g > res_rock.pga_g,
            "Soft alluvial site (Vs30=220) must amplify ground motion relative to Vs30=750 rock"
        );
    }

    #[test]
    fn test_gmpe_calculate_asb14_openquake_1000pt_parity() {
        let path = concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../tests/fixtures/oq_gmpe_golden.json"
        );
        let raw = std::fs::read_to_string(path)
            .expect("Missing tests/fixtures/oq_gmpe_golden.json OpenQuake golden fixture");
        let root: serde_json::Value = serde_json::from_str(&raw).unwrap();
        let n = root["n"].as_u64().unwrap() as usize;
        let inp = &root["inputs"];
        let arr_f = |k: &str| -> Vec<f64> {
            inp[k]
                .as_array()
                .unwrap()
                .iter()
                .map(|v| v.as_f64().unwrap())
                .collect()
        };
        let mags = arr_f("mag");
        let rakes = arr_f("rake");
        let hypod = arr_f("hypo_depth");
        let vs30s = arr_f("vs30");
        let rjbs = arr_f("rjb");

        let asb = &root["models"]["ASB14"];
        let exp_pga = asb["PGA"]["median"].as_array().unwrap();
        let exp_sig = asb["PGA"]["sigma"].as_array().unwrap();
        let exp_pgv = asb["PGV"]["median"].as_array().unwrap();
        let exp_sa03 = asb["SA_0.3"]["median"].as_array().unwrap();
        let exp_sa10 = asb["SA_1.0"]["median"].as_array().unwrap();

        let mut max_rel = 0.0_f64;
        for i in 0..n {
            let mech = if (30.0..=150.0).contains(&rakes[i]) {
                FaultMechanism::Reverse
            } else if (-120.0..=-60.0).contains(&rakes[i]) {
                FaultMechanism::Normal
            } else {
                FaultMechanism::StrikeSlip
            };
            let src = EarthquakeSource::new(mags[i], hypod[i], mech);
            let site = SiteCondition::new(vs30s[i]);
            let got = calculate_ground_motion(&src, &site, rjbs[i], GmpeModel::AkkarBommer2014);

            for (got_v, ref_v) in [
                (got.pga_g, exp_pga[i].as_f64().unwrap()),
                (got.pgv_cms, exp_pgv[i].as_f64().unwrap()),
                (got.sa_03s_g, exp_sa03[i].as_f64().unwrap()),
                (got.sa_10s_g, exp_sa10[i].as_f64().unwrap()),
                (got.sigma_ln, exp_sig[i].as_f64().unwrap()),
            ] {
                let rel = (got_v - ref_v).abs() / ref_v.max(1e-12);
                if rel > max_rel {
                    max_rel = rel;
                }
                assert!(
                    rel < 1e-4,
                    "ASB14 OpenQuake mismatch at idx={i}: got={got_v} ref={ref_v} rel={rel}"
                );
            }
        }
        assert!(max_rel < 1e-4);
    }
}
