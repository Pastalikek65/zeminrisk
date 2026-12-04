// Copyright 2026 ZeminRisk Contributors (Apache-2.0)
//! Cleanroom Apache-2.0 implementation of 7 peer-reviewed active crustal GMPEs
//! and epistemic Logic Tree hazard combiner:
//! - ASB14: Akkar, Sandikkaya & Bommer (2014)
//! - KAAH15: Kale, Akkar, Ansari & Hamzehloo (2015) [Turkey]
//! - KWB20: Kotha, Weatherill, Bindi & Cotton (2020) [Site]
//! - ASK14: Abrahamson, Silva & Kamai (2014)
//! - BSSA14: Boore, Stewart, Seyhan & Atkinson (2014)
//! - CB14: Campbell & Bozorgnia (2014)
//! - CY14: Chiou & Youngs (2014)

use crate::gmpe_tables::{
    Asb14Coeffs, Ask14Coeffs, Bssa14Coeffs, Cb14Coeffs, Cy14Coeffs, Kaah15Coeffs, Kwb20Coeffs,
    ASB14_PGA, ASB14_PGV, ASB14_SA, ASK14_PGA, ASK14_PGV, ASK14_SA, BSSA14_PGA, BSSA14_PGV,
    BSSA14_SA, CB14_PGA, CB14_PGV, CB14_SA, CY14_PGA, CY14_PGV, CY14_SA, KAAH15_PGA, KAAH15_PGV,
    KAAH15_SA, KWB20_PGA, KWB20_PGV, KWB20_SA,
};
use serde::{Deserialize, Serialize};
use thiserror::Error;

/// Standard gravitational acceleration constant (`m/s^2`) used for `cm/s^2 -> g` unit conversions.
const STANDARD_GRAVITY: f64 = 9.80665;

/// Supported peer-reviewed GMPE models in ZeminRisk's epistemic logic tree.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum GmpeModelKind {
    Asb14,
    Kaah15,
    Kwb20,
    Ask14,
    Bssa14,
    Cb14,
    Cy14,
}

impl GmpeModelKind {
    pub const ALL: [Self; 7] = [
        Self::Asb14,
        Self::Kaah15,
        Self::Kwb20,
        Self::Ask14,
        Self::Bssa14,
        Self::Cb14,
        Self::Cy14,
    ];

    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Asb14 => "ASB14",
            Self::Kaah15 => "KAAH15",
            Self::Kwb20 => "KWB20",
            Self::Ask14 => "ASK14",
            Self::Bssa14 => "BSSA14",
            Self::Cb14 => "CB14",
            Self::Cy14 => "CY14",
        }
    }

    pub fn parse(name: &str) -> Option<Self> {
        match name.trim().to_ascii_uppercase().as_str() {
            "ASB14" | "AKKAR_2014" | "AKKAR2014" => Some(Self::Asb14),
            "KAAH15" | "KALE_2015" | "KALE2015" => Some(Self::Kaah15),
            "KWB20" | "KOTHA_2020" | "KOTHA2020" => Some(Self::Kwb20),
            "ASK14" | "ABRAHAMSON_2014" => Some(Self::Ask14),
            "BSSA14" | "BOORE_2014" => Some(Self::Bssa14),
            "CB14" | "CAMPBELL_2014" => Some(Self::Cb14),
            "CY14" | "CHIOU_2014" => Some(Self::Cy14),
            _ => None,
        }
    }
}

/// Intensity Measure Type query.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub enum ImtQuery {
    Pga,
    Pgv,
    Sa(f64),
}

/// Complete scenario + site parameter input for cleanroom GMPE evaluation.
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct GmmInputs {
    pub mag: f64,
    pub rake_deg: f64,
    pub dip_deg: f64,
    pub ztor_km: f64,
    pub hypo_depth_km: f64,
    pub width_km: f64,
    pub r_jb_km: f64,
    pub r_rup_km: f64,
    pub r_x_km: f64,
    pub r_y0_km: f64,
    pub vs30_ms: f64,
    pub vs30_measured: bool,
    /// Depth to Vs=1.0 km/s in meters (converted internally when needed). `None` triggers proxy.
    pub z1pt0_m: Option<f64>,
    /// Depth to Vs=2.5 km/s in km. `None` triggers empirical proxy.
    pub z2pt5_km: Option<f64>,
    /// Eurocode 8 topographic amplification multiplier S_T in {1.0, 1.2, 1.4}.
    pub topo_st: f64,
    /// Shahi-Baker directivity multiplier (1.0 = none).
    pub directivity_amp: f64,
    /// When true, applies California basin scaling inside BSSA14; false matches `region="nobasin"`.
    pub bssa14_basin_active: bool,
}

impl Default for GmmInputs {
    fn default() -> Self {
        Self {
            mag: 7.0,
            rake_deg: 0.0,
            dip_deg: 90.0,
            ztor_km: 1.0,
            hypo_depth_km: 10.0,
            width_km: 15.0,
            r_jb_km: 10.0,
            r_rup_km: 10.1,
            r_x_km: 10.0,
            r_y0_km: 0.0,
            vs30_ms: 400.0,
            vs30_measured: false,
            z1pt0_m: None,
            z2pt5_km: None,
            topo_st: 1.0,
            directivity_amp: 1.0,
            bssa14_basin_active: false,
        }
    }
}

/// Evaluation output for a single GMPE model.
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct GmpeEval {
    pub ln_median: f64,
    pub median: f64,
    pub sigma_total: f64,
    pub tau: f64,
    pub phi: f64,
    pub basin_proxy_used: bool,
    pub extrapolation_warning: bool,
}

#[derive(Debug, Error, Clone, PartialEq)]
pub enum LogicTreeError {
    #[error("InvalidLogicTreeWeights: weights must sum to 1.0 (+/- 1e-6) and be non-negative, got sum={0}")]
    InvalidLogicTreeWeights(f64),
}

/// Weighted epistemic Logic Tree configuration over all 7 active crustal GMPEs.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct LogicTreeConfig {
    /// Weights aligned strictly with `GmpeModelKind::ALL`:
    /// [ASB14, KAAH15, KWB20, ASK14, BSSA14, CB14, CY14]
    pub weights: [f64; 7],
}

impl Default for LogicTreeConfig {
    fn default() -> Self {
        // CBR Turkish-calibrated ensemble weights summing to 1.000
        Self {
            weights: [0.20, 0.20, 0.15, 0.125, 0.10, 0.10, 0.125],
        }
    }
}

impl LogicTreeConfig {
    pub fn validate(&self) -> Result<(), LogicTreeError> {
        let mut sum = 0.0_f64;
        for &w in &self.weights {
            if !w.is_finite() || w < 0.0 {
                return Err(LogicTreeError::InvalidLogicTreeWeights(f64::NAN));
            }
            sum += w;
        }
        if (sum - 1.0).abs() > 1e-6 {
            return Err(LogicTreeError::InvalidLogicTreeWeights(sum));
        }
        Ok(())
    }
}

/// Logic-tree mixture output combining aleatory + epistemic variance via Law of Total Variance.
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct LogicTreeResult {
    pub mu_mix: f64,
    pub sigma_total: f64,
    pub p16: f64,
    pub p50: f64,
    pub p84: f64,
    pub basin_proxy_used: bool,
    pub extrapolation_warning: bool,
}

#[inline]
fn empirical_z1pt0_ask14_m(vs30: f64) -> f64 {
    ((-7.67 / 4.0)
        * ((vs30.powi(4) + 610.0_f64.powi(4)) / (1360.0_f64.powi(4) + 610.0_f64.powi(4))).ln())
    .exp()
}

#[inline]
fn empirical_z1pt0_cy14_m(vs30: f64) -> f64 {
    ((-7.15 / 4.0)
        * ((vs30.powi(4) + 570.94_f64.powi(4)) / (1360.0_f64.powi(4) + 570.94_f64.powi(4))).ln())
    .exp()
}

#[inline]
fn empirical_z2pt5_cb14_km(vs30: f64) -> f64 {
    (7.089 - 1.144 * vs30.ln()).exp()
}

#[inline]
fn fault_flags(rake_deg: f64) -> (bool, bool) {
    // OpenQuake convention: reverse 30 <= rake <= 150; normal -120 <= rake <= -60
    let is_rev = (30.0..=150.0).contains(&rake_deg);
    let is_norm = (-120.0..=-60.0).contains(&rake_deg);
    (is_norm, is_rev)
}

#[inline]
fn interp_linear_pair(t: f64, t0: f64, t1: f64, eval0: GmpeEval, eval1: GmpeEval) -> GmpeEval {
    let w = if t1 > t0 && t0 > 0.0 && t1 > 0.0 {
        ((t.ln() - t0.ln()) / (t1.ln() - t0.ln())).clamp(0.0, 1.0)
    } else {
        0.0
    };
    let ln_med = eval0.ln_median + w * (eval1.ln_median - eval0.ln_median);
    let sig = eval0.sigma_total + w * (eval1.sigma_total - eval0.sigma_total);
    let tau = eval0.tau + w * (eval1.tau - eval0.tau);
    let phi = eval0.phi + w * (eval1.phi - eval0.phi);
    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: sig,
        tau,
        phi,
        basin_proxy_used: eval0.basin_proxy_used || eval1.basin_proxy_used,
        extrapolation_warning: eval0.extrapolation_warning || eval1.extrapolation_warning,
    }
}

/// Evaluate a table of sorted `SA` rows with log-linear interpolation on arbitrary `period_sec`.
fn eval_sa_interpolated<T: Copy>(
    rows: &[T],
    period_of: fn(&T) -> f64,
    period_sec: f64,
    eval_row: impl Fn(&T) -> GmpeEval,
) -> GmpeEval {
    if rows.is_empty() {
        return GmpeEval {
            ln_median: -5.0,
            median: (-5.0_f64).exp(),
            sigma_total: 0.65,
            tau: 0.35,
            phi: 0.55,
            basin_proxy_used: false,
            extrapolation_warning: true,
        };
    }
    let first_t = period_of(&rows[0]);
    if period_sec <= first_t + 1e-9 {
        return eval_row(&rows[0]);
    }
    let last_idx = rows.len() - 1;
    let last_t = period_of(&rows[last_idx]);
    if period_sec >= last_t - 1e-9 {
        return eval_row(&rows[last_idx]);
    }
    let pos = rows.partition_point(|r| period_of(r) < period_sec);
    let hi = pos.min(last_idx);
    let lo = hi.saturating_sub(1);
    let t_lo = period_of(&rows[lo]);
    let t_hi = period_of(&rows[hi]);
    if (period_sec - t_hi).abs() < 1e-7 {
        return eval_row(&rows[hi]);
    }
    if (period_sec - t_lo).abs() < 1e-7 || lo == hi {
        return eval_row(&rows[lo]);
    }
    interp_linear_pair(
        period_sec,
        t_lo,
        t_hi,
        eval_row(&rows[lo]),
        eval_row(&rows[hi]),
    )
}

// ---------------------------------------------------------------------------
// 1. ASB14: Akkar, Sandikkaya & Bommer (2014)
// ---------------------------------------------------------------------------

#[inline]
fn asb14_rock(c: &Asb14Coeffs, mag: f64, r_jb: f64, is_norm: bool, is_rev: bool) -> f64 {
    let dm = mag - c.c1;
    let slope_m = if mag <= c.c1 { c.a2 } else { c.a7 };
    let mag_term = c.a1 + slope_m * dm + c.a3 * (8.5 - mag).powi(2);
    let dist_term = (c.a4 + c.a5 * dm) * (r_jb * r_jb + c.a6 * c.a6).sqrt().ln();
    let sof_term = if is_norm {
        c.a8
    } else if is_rev {
        c.a9
    } else {
        0.0
    };
    mag_term + dist_term + sof_term
}

fn eval_asb14_row(c: &Asb14Coeffs, inp: &GmmInputs, pga_ref_g: f64) -> GmpeEval {
    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let ln_ref = asb14_rock(c, inp.mag, inp.r_jb_km, is_norm, is_rev);
    let vs = inp.vs30_ms.clamp(100.0, c.vcon);
    let vs_ratio = vs / c.vref;
    let site_lin = c.b1 * vs_ratio.ln();
    let site_nl = if vs <= c.vref {
        let vr_n = vs_ratio.powf(c.n);
        c.b2 * ((pga_ref_g + c.c * vr_n) / ((pga_ref_g + c.c) * vr_n)).ln()
    } else {
        0.0
    };
    let ln_med = ln_ref + site_lin + site_nl;
    let phi = c.sigma;
    let tau = c.tau;
    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: (phi * phi + tau * tau).sqrt(),
        tau,
        phi,
        basin_proxy_used: false,
        extrapolation_warning: false,
    }
}

pub fn eval_asb14(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let pga_ref_g = asb14_rock(&ASB14_PGA, inp.mag, inp.r_jb_km, is_norm, is_rev).exp();
    match imt {
        ImtQuery::Pga => eval_asb14_row(&ASB14_PGA, inp, pga_ref_g),
        ImtQuery::Pgv => eval_asb14_row(&ASB14_PGV, inp, pga_ref_g),
        ImtQuery::Sa(t) => eval_sa_interpolated(
            ASB14_SA,
            |r| r.period_sec,
            t,
            |r| eval_asb14_row(r, inp, pga_ref_g),
        ),
    }
}

// ---------------------------------------------------------------------------
// 2. KAAH15: Kale, Akkar, Ansari & Hamzehloo (2015) - Turkey calibration
// ---------------------------------------------------------------------------

#[inline]
fn kaah15_rock(c: &Kaah15Coeffs, mag: f64, r_jb: f64, is_norm: bool, is_rev: bool) -> f64 {
    const C1: f64 = 6.75;
    let dm = mag - C1;
    let mag_term = if mag <= C1 {
        c.b1 + c.b2 * dm + c.b3 * (8.5 - mag).powi(2)
    } else {
        c.b1 + c.b7 * dm + c.b3 * (8.5 - mag).powi(2)
    };
    let dist_term = (c.b4 + c.b5 * dm) * (r_jb * r_jb + c.b6 * c.b6).sqrt().ln();
    let sof_term = if is_norm {
        c.b8
    } else if is_rev {
        c.b9
    } else {
        0.0
    };
    let aat_term = if r_jb > 80.0 {
        c.b10 * (r_jb - 80.0)
    } else {
        0.0
    };
    mag_term + dist_term + sof_term + aat_term
}

fn eval_kaah15_row(c: &Kaah15Coeffs, inp: &GmmInputs, pga_ref_g: f64) -> GmpeEval {
    const VREF: f64 = 750.0;
    const VCON: f64 = 1000.0;
    const C_NL: f64 = 2.5;
    const N_NL: f64 = 3.2;

    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let ln_ref = kaah15_rock(c, inp.mag, inp.r_jb_km, is_norm, is_rev);
    let vs = inp.vs30_ms.clamp(100.0, VCON);
    let vs_ratio = vs / VREF;
    let site_lin = c.sb1 * vs_ratio.ln();
    let site_nl = if vs <= VREF {
        let vr_n = vs_ratio.powf(N_NL);
        c.sb2 * ((pga_ref_g + C_NL * vr_n) / ((pga_ref_g + C_NL) * vr_n)).ln()
    } else {
        0.0
    };
    let ln_med = ln_ref + site_lin + site_nl;

    let w = if inp.mag <= 6.0 {
        c.a1
    } else if inp.mag >= 6.5 {
        c.a2
    } else {
        c.a1 + (c.a2 - c.a1) * ((inp.mag - 6.0) / 0.5)
    };
    let phi = w * c.sd1;
    let tau = w * c.sd2;
    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: (phi * phi + tau * tau).sqrt(),
        tau,
        phi,
        basin_proxy_used: false,
        extrapolation_warning: false,
    }
}

pub fn eval_kaah15(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let pga_ref_g = kaah15_rock(&KAAH15_PGA, inp.mag, inp.r_jb_km, is_norm, is_rev).exp();
    match imt {
        ImtQuery::Pga => eval_kaah15_row(&KAAH15_PGA, inp, pga_ref_g),
        ImtQuery::Pgv => eval_kaah15_row(&KAAH15_PGV, inp, pga_ref_g),
        ImtQuery::Sa(t) => eval_sa_interpolated(
            KAAH15_SA,
            |r| r.period_sec,
            t,
            |r| eval_kaah15_row(r, inp, pga_ref_g),
        ),
    }
}

// ---------------------------------------------------------------------------
// 3. KWB20: Kotha, Weatherill, Bindi & Cotton (2020) [KothaEtAl2020Site]
// ---------------------------------------------------------------------------

fn eval_kwb20_row(c: &Kwb20Coeffs, inp: &GmmInputs, is_accel_imt: bool) -> GmpeEval {
    const MREF: f64 = 4.5;
    const RREF: f64 = 30.0;
    const MH: f64 = 5.7;

    let h = if inp.hypo_depth_km <= 10.0 {
        4.0
    } else if inp.hypo_depth_km > 20.0 {
        12.0
    } else {
        8.0
    };
    let dm = inp.mag - MH;
    let mag_term = if inp.mag <= MH {
        c.e1 + c.b1 * dm + c.b2 * dm * dm
    } else {
        c.e1 + c.b3 * dm
    };

    let rval = (inp.r_jb_km * inp.r_jb_km + h * h).sqrt();
    let rref_val = (RREF * RREF + h * h).sqrt();
    let fp = (c.c1 + c.c2 * (inp.mag - MREF)) * (rval / rref_val).ln()
        + c.c3 * (rval - rref_val) / 100.0;

    let sref = (inp.vs30_ms.max(80.0) / 800.0).ln();
    let site_amp = c.g0_vs30 + c.g1_vs30 * sref + c.g2_vs30 * sref * sref;

    let mut ln_med = mag_term + fp + site_amp;
    if is_accel_imt {
        ln_med -= (100.0 * STANDARD_GRAVITY).ln();
    }
    let tau = c.tau_event_0;
    let phi = (c.phi_0 * c.phi_0 + c.phi_s2s_vs30 * c.phi_s2s_vs30).sqrt();
    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: (tau * tau + phi * phi).sqrt(),
        tau,
        phi,
        basin_proxy_used: false,
        extrapolation_warning: false,
    }
}

pub fn eval_kwb20(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    match imt {
        ImtQuery::Pga => eval_kwb20_row(&KWB20_PGA, inp, true),
        ImtQuery::Pgv => eval_kwb20_row(&KWB20_PGV, inp, false),
        ImtQuery::Sa(t) => eval_sa_interpolated(
            KWB20_SA,
            |r| r.period_sec,
            t,
            |r| eval_kwb20_row(r, inp, true),
        ),
    }
}

// ---------------------------------------------------------------------------
// 4. ASK14: Abrahamson, Silva & Kamai (2014)
// ---------------------------------------------------------------------------

#[inline]
fn ask14_v1(period_sec: f64) -> f64 {
    let p_eff = if period_sec <= 0.0 { 0.01 } else { period_sec };
    if p_eff >= 3.0 {
        800.0
    } else if p_eff <= 0.5 {
        1500.0
    } else {
        (-0.35 * (p_eff / 0.5).ln() + 1500.0_f64.ln()).exp()
    }
}

#[inline]
fn ask14_f1(c: &Ask14Coeffs, inp: &GmmInputs) -> f64 {
    const M2: f64 = 5.0;
    let mag = inp.mag;
    let c4m = c.c4 - (c.c4 - 1.0) * (5.0 - mag).clamp(0.0, 1.0);
    let r = (inp.r_rup_km * inp.r_rup_km + c4m * c4m).sqrt();

    let mut f1 = c.a1;
    if mag <= M2 {
        f1 += c.a4 * (M2 - c.m1)
            + c.a8 * (8.5 - M2).powi(2)
            + c.a6 * (mag - M2)
            + c.a7 * (mag - M2).powi(2)
            + (c.a2 + c.a3 * (M2 - c.m1)) * r.ln()
            + c.a17 * inp.r_rup_km;
    } else {
        f1 += c.a8 * (8.5 - mag).powi(2)
            + (c.a2 + c.a3 * (mag - c.m1)) * r.ln()
            + c.a17 * inp.r_rup_km;
        if mag <= c.m1 {
            f1 += c.a4 * (mag - c.m1);
        } else {
            f1 += c.a5 * (mag - c.m1);
        }
    }
    f1
}

#[inline]
fn ask14_f4_hw(c: &Ask14Coeffs, inp: &GmmInputs) -> f64 {
    if inp.r_x_km < 0.0 || inp.mag <= 5.5 || inp.ztor_km > 10.0 {
        return 0.0;
    }
    let t1 = if inp.dip_deg <= 30.0 {
        60.0 / 45.0
    } else {
        (90.0 - inp.dip_deg) / 45.0
    };
    const A2HW: f64 = 0.2;
    let t2 = if inp.mag > 6.5 {
        1.0 + A2HW * (inp.mag - 6.5)
    } else {
        1.0 + A2HW * (inp.mag - 6.5) - (1.0 - A2HW) * (inp.mag - 6.5).powi(2)
    };
    let r1 = (inp.width_km * inp.dip_deg.to_radians().cos()).max(1e-6);
    let r2 = 3.0 * r1;
    let t3 = if inp.r_x_km < r1 {
        let xr = inp.r_x_km / r1;
        0.25 + 1.5 * xr - 0.75 * xr * xr
    } else if inp.r_x_km <= r2 {
        1.0 - (inp.r_x_km - r1) / (r2 - r1)
    } else {
        0.0
    };
    let t4 = 1.0 - (inp.ztor_km * inp.ztor_km) / 100.0;
    let ry1 = inp.r_x_km * 20.0_f64.to_radians().tan();
    let diff = inp.r_y0_km - ry1;
    let t5 = if diff <= 0.0 {
        1.0
    } else if diff < 5.0 {
        1.0 - diff / 5.0
    } else {
        0.0
    };
    c.a13 * t1 * t2 * t3 * t4 * t5
}

#[inline]
fn interp_4_pts(xs: [f64; 4], ys: [f64; 4], x: f64) -> f64 {
    if x <= xs[0] {
        return ys[0];
    }
    if x >= xs[3] {
        return ys[3];
    }
    for i in 0..3 {
        if x <= xs[i + 1] {
            let t = (x - xs[i]) / (xs[i + 1] - xs[i]);
            return ys[i] + t * (ys[i + 1] - ys[i]);
        }
    }
    ys[3]
}

fn eval_ask14_row(c: &Ask14Coeffs, inp: &GmmInputs) -> GmpeEval {
    const N_EXP: f64 = 1.5;
    const VREF: f64 = 1180.0;
    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let f1 = ask14_f1(c, inp);
    let f4 = ask14_f4_hw(c, inp);
    let f6 = c.a15 * (inp.ztor_km / 20.0).clamp(0.0, 1.0);
    let taper_sof = (inp.mag - 4.0).clamp(0.0, 1.0);
    let f7 = if is_rev {
        c.a11 * taper_sof
    } else if is_norm {
        c.a12 * taper_sof
    } else {
        0.0
    };

    let v1 = ask14_v1(c.period_sec);
    let source = f1 + f4 + f6 + f7;
    let vs1180_ratio = v1.min(VREF) / c.vlin;
    let f5_rock = (c.a10 + c.b * N_EXP) * vs1180_ratio.ln();
    let sa1180 = (source + f5_rock).exp();

    let vs_ratio = inp.vs30_ms.min(v1) / c.vlin;
    let f5 = if vs_ratio < 1.0 {
        c.a10 * vs_ratio.ln() - c.b * (sa1180 + c.c).ln()
            + c.b * (sa1180 + c.c * vs_ratio.powf(N_EXP)).ln()
    } else {
        (c.a10 + c.b * N_EXP) * vs_ratio.ln()
    };

    let z1_ref_m = empirical_z1pt0_ask14_m(inp.vs30_ms);
    let (z1_m, proxy) = match inp.z1pt0_m {
        Some(z) if z.is_finite() => (z, false),
        _ => (z1_ref_m, true),
    };
    let z1_km = z1_m / 1000.0;
    let z1_ref_km = z1_ref_m / 1000.0;
    let ln_depth_ratio = ((z1_km + 0.01) / (z1_ref_km + 0.01)).ln();
    let basin_slope = interp_4_pts(
        [150.0, 250.0, 400.0, 700.0],
        [c.a43, c.a44, c.a45, c.a46],
        inp.vs30_ms,
    );
    let f10 = if (inp.vs30_ms - VREF).abs() < 1e-9 {
        0.0
    } else {
        basin_slope * ln_depth_ratio
    };

    let ln_med = source + f5 + f10;

    let trans = ((inp.mag - 4.0) / 2.0).clamp(0.0, 1.0);
    let phi_al = if inp.vs30_measured {
        c.s1m + (c.s2m - c.s1m) * trans
    } else {
        c.s1e + (c.s2e - c.s1e) * trans
    };
    let tau_al = c.s3 + (c.s4 - c.s3) * ((inp.mag - 5.0) / 2.0).clamp(0.0, 1.0);
    let phi_amp = 0.4_f64;
    let phi_b = (phi_al * phi_al - phi_amp * phi_amp).max(0.0).sqrt();

    let deriv = if inp.vs30_ms >= c.vlin {
        0.0
    } else {
        (-c.b * sa1180) / (sa1180 + c.c)
            + (c.b * sa1180) / (sa1180 + c.c * (inp.vs30_ms / c.vlin).powf(N_EXP))
    };
    let tau = tau_al * (1.0 + deriv);
    let phi = (phi_b * phi_b * (1.0 + deriv).powi(2) + phi_amp * phi_amp).sqrt();
    let sigma = (phi * phi + tau * tau).sqrt();

    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: sigma,
        tau,
        phi,
        basin_proxy_used: proxy,
        extrapolation_warning: false,
    }
}

pub fn eval_ask14(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    match imt {
        ImtQuery::Pga => eval_ask14_row(&ASK14_PGA, inp),
        ImtQuery::Pgv => eval_ask14_row(&ASK14_PGV, inp),
        ImtQuery::Sa(t) => {
            eval_sa_interpolated(ASK14_SA, |r| r.period_sec, t, |r| eval_ask14_row(r, inp))
        }
    }
}

// ---------------------------------------------------------------------------
// 5. BSSA14: Boore, Stewart, Seyhan & Atkinson (2014)
// ---------------------------------------------------------------------------

#[inline]
fn bssa14_rock(c: &Bssa14Coeffs, inp: &GmmInputs) -> f64 {
    const M_REF: f64 = 4.5;
    const R_REF: f64 = 1.0;
    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let base_e = if is_norm {
        c.e2
    } else if is_rev {
        c.e3
    } else if (-30.0..=30.0).contains(&inp.rake_deg) || inp.rake_deg.abs() >= 150.0 {
        c.e1
    } else {
        c.e0
    };
    let dmh = inp.mag - c.mh;
    let fe = if inp.mag <= c.mh {
        base_e + c.e4 * dmh + c.e5 * dmh * dmh
    } else {
        base_e + c.e6 * dmh
    };
    let dist = (inp.r_jb_km * inp.r_jb_km + c.h * c.h).sqrt();
    let fp =
        (c.c1 + c.c2 * (inp.mag - M_REF)) * (dist / R_REF).ln() + (c.c3 + c.dc3) * (dist - R_REF);
    fe + fp
}

fn eval_bssa14_row(c: &Bssa14Coeffs, inp: &GmmInputs, pga_rock_g: f64) -> GmpeEval {
    const V_REF: f64 = 760.0;
    const F_3: f64 = 0.1;
    const V_1: f64 = 225.0;
    const V_2: f64 = 300.0;

    let ln_rock = bssa14_rock(c, inp);
    let flin = c.c * (inp.vs30_ms.min(c.vc) / V_REF).ln();
    let f2 = c.f4 * (((inp.vs30_ms.min(760.0) - 360.0) * c.f5).exp() - (400.0 * c.f5).exp());
    let fnl = f2 * ((pga_rock_g + F_3) / F_3).ln();

    let (dz1_km, proxy) = if inp.bssa14_basin_active && c.period_sec >= 0.65 {
        let z1_ref_km = empirical_z1pt0_cy14_m(inp.vs30_ms) / 1000.0;
        match inp.z1pt0_m {
            Some(z) if z.is_finite() => (z / 1000.0 - z1_ref_km, false),
            _ => (0.0, true),
        }
    } else {
        (0.0, inp.z1pt0_m.is_none())
    };
    let f_dz1 = if inp.bssa14_basin_active && c.period_sec >= 0.65 {
        (c.f6 * dz1_km).min(c.f7)
    } else {
        0.0
    };

    let ln_med = ln_rock + flin + fnl + f_dz1;

    let dm_clip = (inp.mag.clamp(4.5, 5.5) - 4.5).clamp(0.0, 1.0);
    let tau = c.tau1 + (c.tau2 - c.tau1) * dm_clip;
    let mut phi = c.f1 + (c.f2 - c.f1) * dm_clip;
    let v_fac = ((V_2 / inp.vs30_ms).ln() / (V_2 / V_1).ln()).clamp(0.0, 1.0);
    phi -= c.dfv * v_fac;
    let r_fac = ((inp.r_jb_km.max(0.1) / c.r1).ln() / (c.r2 / c.r1).ln()).clamp(0.0, 1.0);
    phi += c.dfr * r_fac;

    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: (phi * phi + tau * tau).sqrt(),
        tau,
        phi,
        basin_proxy_used: proxy,
        extrapolation_warning: false,
    }
}

pub fn eval_bssa14(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    let pga_rock_g = bssa14_rock(&BSSA14_PGA, inp).exp();
    match imt {
        ImtQuery::Pga => eval_bssa14_row(&BSSA14_PGA, inp, pga_rock_g),
        ImtQuery::Pgv => eval_bssa14_row(&BSSA14_PGV, inp, pga_rock_g),
        ImtQuery::Sa(t) => eval_sa_interpolated(
            BSSA14_SA,
            |r| r.period_sec,
            t,
            |r| eval_bssa14_row(r, inp, pga_rock_g),
        ),
    }
}

// ---------------------------------------------------------------------------
// 6. CB14: Campbell & Bozorgnia (2014)
// ---------------------------------------------------------------------------

#[inline]
fn cb14_mean_single(
    c: &Cb14Coeffs,
    inp: &GmmInputs,
    vs30_eff: f64,
    a1100_opt: Option<f64>,
) -> (f64, bool) {
    const COEFF_C: f64 = 1.88;
    const COEFF_N: f64 = 1.18;

    let mag = inp.mag;
    let mut f_mag = c.c0 + c.c1 * mag;
    if mag > 4.5 {
        f_mag += c.c2 * (mag - 4.5);
    }
    if mag > 5.5 {
        f_mag += c.c3 * (mag - 5.5);
    }
    if mag > 6.5 {
        f_mag += c.c4 * (mag - 6.5);
    }

    let f_dis = (c.c5 + c.c6 * mag) * (inp.r_rup_km * inp.r_rup_km + c.c7 * c.c7).sqrt().ln();

    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let sof_taper = (mag - 4.5).clamp(0.0, 1.0);
    let f_flt = if is_rev {
        c.c8 * sof_taper
    } else if is_norm {
        c.c9 * sof_taper
    } else {
        0.0
    };

    // Hanging-wall term (zero for r_x < 0)
    let f_hng = if inp.r_x_km < 0.0 || mag <= 5.5 || inp.ztor_km > 16.66 {
        0.0
    } else {
        let r1 = (inp.width_km * inp.dip_deg.to_radians().cos()).max(1e-6);
        let r2 = 62.0 * mag - 350.0;
        let f_hng_rrup = if inp.r_rup_km <= 0.0 {
            1.0
        } else {
            (inp.r_rup_km - inp.r_jb_km) / inp.r_rup_km
        };
        let f_hng_rx = if inp.r_x_km <= r1 {
            let ratio = inp.r_x_km / r1;
            c.h1 + c.h2 * ratio + c.h3 * ratio * ratio
        } else if (r2 - r1).abs() > 1e-12 {
            let ratio2 = (inp.r_x_km - r1) / (r2 - r1);
            (1.0 + c.h5 * ratio2 + c.h6 * ratio2 * ratio2).max(0.0)
        } else {
            0.0
        };
        let f_hng_m = (mag - 5.5).min(1.0) * (1.0 + c.a2 * (mag - 6.5));
        let f_hng_z = 1.0 - 0.06 * inp.ztor_km;
        let f_hng_dip = (90.0 - inp.dip_deg) / 45.0;
        c.c10 * f_hng_rx * f_hng_rrup * f_hng_m * f_hng_z * f_hng_dip
    };

    // Site term (a1100 uses default Vs=1100 basin depth proxy matching OpenQuake/pygmm)
    let (z25_km, proxy) = if a1100_opt.is_none() {
        (empirical_z2pt5_cb14_km(vs30_eff), true)
    } else {
        match inp.z2pt5_km {
            Some(z) if z.is_finite() => (z, false),
            _ => (empirical_z2pt5_cb14_km(vs30_eff), true),
        }
    };
    let vs_ratio = vs30_eff / c.k1;
    let f_site = match a1100_opt {
        Some(a1100) if vs30_eff <= c.k1 => {
            c.c11 * vs_ratio.ln()
                + c.k2 * ((a1100 + COEFF_C * vs_ratio.powf(COEFF_N)).ln() - (a1100 + COEFF_C).ln())
        }
        _ => (c.c11 + c.k2 * COEFF_N) * vs_ratio.ln(),
    };
    let f_sed = if z25_km <= 1.0 {
        c.c14 * (z25_km - 1.0)
    } else if z25_km <= 3.0 {
        0.0
    } else {
        c.c16 * c.k3 * (-0.75_f64).exp() * (1.0 - (-0.25 * (z25_km - 3.0)).exp())
    };

    let f_hyp_h = (inp.hypo_depth_km - 7.0).clamp(0.0, 13.0);
    let f_hyp_m = c.c17 + (c.c18 - c.c17) * (mag - 5.5).clamp(0.0, 1.0);
    let f_hyp = f_hyp_h * f_hyp_m;

    let f_dip = c.c19 * inp.dip_deg * (5.5 - mag).clamp(0.0, 1.0);
    let f_atn = (c.c20 + c.dc20) * (inp.r_rup_km - 80.0).max(0.0);

    (
        f_mag + f_dis + f_flt + f_hng + f_site + f_sed + f_hyp + f_dip + f_atn,
        proxy,
    )
}

fn eval_cb14_row(c: &Cb14Coeffs, inp: &GmmInputs, a1100: f64, pga_soil: f64) -> GmpeEval {
    const COEFF_C: f64 = 1.88;
    const COEFF_N: f64 = 1.18;

    let (mut ln_med, proxy) = cb14_mean_single(c, inp, inp.vs30_ms, Some(a1100));
    if c.period_sec > 0.0 && c.period_sec < 0.25 && ln_med < pga_soil {
        ln_med = pga_soil;
    }

    let mag_taper = (5.5 - inp.mag).clamp(0.0, 1.0);
    let tau_lny_b = c.tau2 + (c.tau1 - c.tau2) * mag_taper;
    let phi_lny = c.phi2 + (c.phi1 - c.phi2) * mag_taper;
    let phi_lny_b = (phi_lny * phi_lny - c.philnaf * c.philnaf).max(0.0).sqrt();

    let alpha = if inp.vs30_ms < c.k1 {
        let vr_n = (inp.vs30_ms / c.k1).powf(COEFF_N);
        c.k2 * a1100 * (1.0 / (a1100 + COEFF_C * vr_n) - 1.0 / (a1100 + COEFF_C))
    } else {
        0.0
    };

    let tau_pga_b = CB14_PGA.tau2 + (CB14_PGA.tau1 - CB14_PGA.tau2) * mag_taper;
    let phi_pga = CB14_PGA.phi2 + (CB14_PGA.phi1 - CB14_PGA.phi2) * mag_taper;
    let phi_pga_b = (phi_pga * phi_pga - CB14_PGA.philnaf * CB14_PGA.philnaf)
        .max(0.0)
        .sqrt();

    let tau = (tau_lny_b * tau_lny_b
        + alpha * alpha * tau_pga_b * tau_pga_b
        + 2.0 * alpha * c.rholny * tau_lny_b * tau_pga_b)
        .sqrt();
    let phi = (phi_lny_b * phi_lny_b
        + c.philnaf * c.philnaf
        + alpha * alpha * phi_pga_b * phi_pga_b
        + 2.0 * alpha * c.rholny * phi_lny_b * phi_pga_b)
        .sqrt();

    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: (tau * tau + phi * phi).sqrt(),
        tau,
        phi,
        basin_proxy_used: proxy,
        extrapolation_warning: false,
    }
}

pub fn eval_cb14(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    let (ln_a1100, _) = cb14_mean_single(&CB14_PGA, inp, 1100.0, None);
    let a1100 = ln_a1100.exp();
    let (pga_soil, _) = cb14_mean_single(&CB14_PGA, inp, inp.vs30_ms, Some(a1100));
    match imt {
        ImtQuery::Pga => eval_cb14_row(&CB14_PGA, inp, a1100, pga_soil),
        ImtQuery::Pgv => eval_cb14_row(&CB14_PGV, inp, a1100, pga_soil),
        ImtQuery::Sa(t) => eval_sa_interpolated(
            CB14_SA,
            |r| r.period_sec,
            t,
            |r| eval_cb14_row(r, inp, a1100, pga_soil),
        ),
    }
}

// ---------------------------------------------------------------------------
// 7. CY14: Chiou & Youngs (2014)
// ---------------------------------------------------------------------------

#[inline]
fn cy14_ln_ref(c: &Cy14Coeffs, inp: &GmmInputs) -> f64 {
    const C2: f64 = 1.06;
    const C11: f64 = 0.0;
    let mag = inp.mag;
    let (is_norm, is_rev) = fault_flags(inp.rake_deg);
    let cos_dip = inp.dip_deg.to_radians().cos();
    let coshm = (2.0 * (mag - 4.5).max(0.0)).cosh();

    let ztor_avg = if is_rev {
        (2.704 - 1.226 * (mag - 5.849).max(0.0)).max(0.0).powi(2)
    } else {
        (2.673 - 1.136 * (mag - 4.970).max(0.0)).max(0.0).powi(2)
    };
    let delta_ztor = inp.ztor_km - ztor_avg;

    let mut out = c.c1;
    out += C2 * (mag - 6.0) + ((C2 - c.c3) / c.cn) * (1.0 + (c.cn * (c.cm - mag)).exp()).ln();

    if is_rev {
        out += c.c1a + c.c1c / coshm;
    } else if is_norm {
        out += c.c1b + c.c1d / coshm;
    }
    out += (c.c7 + c.c7b / coshm) * delta_ztor;
    out += (C11 + c.c11b / coshm) * cos_dip * cos_dip;

    out += c.c4 * (inp.r_rup_km + c.c5 * (c.c6 * (mag - c.chm).max(0.0)).cosh()).ln();
    out += (c.c4a - c.c4) * (inp.r_rup_km * inp.r_rup_km + c.crb * c.crb).sqrt().ln();
    out += (c.cg1 + c.cg2 / (mag - c.cg3).max(0.0).cosh()) * inp.r_rup_km;

    if inp.r_x_km >= 0.0 {
        out += c.c9
            * cos_dip
            * (c.c9a + (1.0 - c.c9a) * (inp.r_x_km / c.c9b).tanh())
            * (1.0
                - (inp.r_jb_km * inp.r_jb_km + inp.ztor_km * inp.ztor_km).sqrt()
                    / (inp.r_rup_km + 1.0));
    }
    out
}

fn eval_cy14_single_row(c: &Cy14Coeffs, inp: &GmmInputs) -> GmpeEval {
    const REF_VS: f64 = 1130.0;
    let ln_y_ref = cy14_ln_ref(c, inp);
    let y_ref = ln_y_ref.exp();

    let f_lin = c.phi1 * (inp.vs30_ms / REF_VS).ln().min(0.0);
    let vs = inp.vs30_ms.min(REF_VS);
    let f_nl_scaling = c.phi2 * ((c.phi3 * (vs - 360.0)).exp() - (c.phi3 * (REF_VS - 360.0)).exp());
    let f_nl = ((y_ref + c.phi4) / c.phi4).ln() * f_nl_scaling;

    let z1_ref_m = empirical_z1pt0_cy14_m(inp.vs30_ms);
    let (z1_m, proxy) = match inp.z1pt0_m {
        Some(z) if z.is_finite() => (z, false),
        _ => (z1_ref_m, true),
    };
    let diff_z1 = z1_m - z1_ref_m;
    let f_z1 = c.phi5 * (1.0 - (-diff_z1 / c.phi6).exp());
    let ln_med = ln_y_ref + f_lin + f_nl + f_z1;

    let nl0 = f_nl_scaling * (y_ref / (y_ref + c.phi4));
    let m_clip = (inp.mag - 5.0).clamp(0.0, 1.5) / 1.5;
    let tau = c.tau1 + (c.tau2 - c.tau1) * m_clip;
    let phi_base = if inp.vs30_measured { 0.7 } else { c.sig3 };
    let phi_m = c.sig1 + (c.sig2 - c.sig1) * m_clip;
    let phi = phi_m * (phi_base + (1.0 + nl0).powi(2)).sqrt();
    let sigma = (((1.0 + nl0) * tau).powi(2) + phi * phi).sqrt();

    GmpeEval {
        ln_median: ln_med,
        median: ln_med.exp(),
        sigma_total: sigma,
        tau: ((1.0 + nl0) * tau).abs(),
        phi,
        basin_proxy_used: proxy,
        extrapolation_warning: false,
    }
}

pub fn eval_cy14(inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    let pga_eval = eval_cy14_single_row(&CY14_PGA, inp);
    match imt {
        ImtQuery::Pga => pga_eval,
        ImtQuery::Pgv => eval_cy14_single_row(&CY14_PGV, inp),
        ImtQuery::Sa(t) => {
            let mut sa = eval_sa_interpolated(
                CY14_SA,
                |r| r.period_sec,
                t,
                |r| eval_cy14_single_row(r, inp),
            );
            if t <= 0.3 && sa.ln_median < pga_eval.ln_median {
                sa.ln_median = pga_eval.ln_median;
                sa.median = pga_eval.median;
            }
            sa
        }
    }
}

/// Evaluate a single GMPE model with optional Eurocode 8 topographic factor `topo_st` and directivity.
pub fn evaluate_gmpe(model: GmpeModelKind, inp: &GmmInputs, imt: ImtQuery) -> GmpeEval {
    let mut ev = match model {
        GmpeModelKind::Asb14 => eval_asb14(inp, imt),
        GmpeModelKind::Kaah15 => eval_kaah15(inp, imt),
        GmpeModelKind::Kwb20 => eval_kwb20(inp, imt),
        GmpeModelKind::Ask14 => eval_ask14(inp, imt),
        GmpeModelKind::Bssa14 => eval_bssa14(inp, imt),
        GmpeModelKind::Cb14 => eval_cb14(inp, imt),
        GmpeModelKind::Cy14 => eval_cy14(inp, imt),
    };
    let mult = inp.topo_st.clamp(1.0, 1.4) * inp.directivity_amp.clamp(0.5, 2.5);
    if (mult - 1.0).abs() > 1e-12 {
        let dl = mult.ln();
        ev.ln_median += dl;
        ev.median = ev.ln_median.exp();
    }
    ev.extrapolation_warning =
        inp.mag > 7.9 || inp.mag < 4.0 || inp.r_jb_km > 200.0 || inp.r_rup_km > 200.0;
    ev
}

/// Evaluate the weighted 7-GMPE Logic Tree using the Law of Total Variance.
pub fn evaluate_logic_tree(
    config: &LogicTreeConfig,
    inp: &GmmInputs,
    imt: ImtQuery,
) -> Result<LogicTreeResult, LogicTreeError> {
    config.validate()?;
    let mut evals = [GmpeEval {
        ln_median: 0.0,
        median: 1.0,
        sigma_total: 0.5,
        tau: 0.3,
        phi: 0.4,
        basin_proxy_used: false,
        extrapolation_warning: false,
    }; 7];
    let mut mu_mix = 0.0_f64;
    let mut basin_proxy = false;
    let mut extrap_warn = false;

    for (i, &m) in GmpeModelKind::ALL.iter().enumerate() {
        let ev = evaluate_gmpe(m, inp, imt);
        evals[i] = ev;
        mu_mix += config.weights[i] * ev.ln_median;
        basin_proxy |= ev.basin_proxy_used;
        extrap_warn |= ev.extrapolation_warning;
    }

    let mut total_var = 0.0_f64;
    for (i, ev) in evals.iter().enumerate() {
        let diff = ev.ln_median - mu_mix;
        total_var += config.weights[i] * (ev.sigma_total * ev.sigma_total + diff * diff);
    }
    let sigma_total = total_var.max(0.0).sqrt();
    let p50 = mu_mix.exp();
    Ok(LogicTreeResult {
        mu_mix,
        sigma_total,
        p16: (mu_mix - sigma_total).exp(),
        p50,
        p84: (mu_mix + sigma_total).exp(),
        basin_proxy_used: basin_proxy,
        extrapolation_warning: extrap_warn,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn fixture_path() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..")
            .join("tests")
            .join("fixtures")
            .join("oq_gmpe_golden.json")
    }

    #[test]
    fn test_invalid_logic_tree_weights_rejected() {
        let mut cfg = LogicTreeConfig::default();
        assert!(cfg.validate().is_ok());
        cfg.weights[0] += 0.05;
        let err = evaluate_logic_tree(&cfg, &GmmInputs::default(), ImtQuery::Pga).unwrap_err();
        assert!(matches!(err, LogicTreeError::InvalidLogicTreeWeights(_)));
    }

    #[test]
    fn test_extrapolation_and_basin_proxy_flags_and_finite_outputs() {
        let mut inp = GmmInputs {
            mag: 8.2,
            r_jb_km: 240.0,
            r_rup_km: 240.5,
            z1pt0_m: None,
            z2pt5_km: None,
            topo_st: 1.4,
            ..Default::default()
        };
        let res =
            evaluate_logic_tree(&LogicTreeConfig::default(), &inp, ImtQuery::Sa(0.75)).unwrap();
        assert!(res.extrapolation_warning);
        assert!(res.basin_proxy_used);
        assert!(res.p50.is_finite() && res.p50 > 0.0);
        assert!(res.p16 < res.p50 && res.p50 < res.p84);

        inp.mag = 7.0;
        inp.r_jb_km = 10.0;
        inp.r_rup_km = 10.5;
        inp.z1pt0_m = Some(300.0);
        inp.z2pt5_km = Some(1.5);
        inp.bssa14_basin_active = true;
        let res2 =
            evaluate_logic_tree(&LogicTreeConfig::default(), &inp, ImtQuery::Sa(1.0)).unwrap();
        assert!(!res2.extrapolation_warning);
        assert!(!res2.basin_proxy_used);
    }

    #[test]
    fn test_all_7_gmpes_openquake_golden_1000pt_parity() {
        let raw = std::fs::read_to_string(fixture_path()).expect("read oq_gmpe_golden.json");
        let root: serde_json::Value = serde_json::from_str(&raw).expect("parse golden json");
        let n = root["n"].as_u64().unwrap() as usize;
        assert_eq!(n, 1000);

        let inp_obj = &root["inputs"];
        let arr_f = |k: &str| -> Vec<f64> {
            inp_obj[k]
                .as_array()
                .unwrap()
                .iter()
                .map(|v| v.as_f64().unwrap())
                .collect()
        };
        let arr_b = |k: &str| -> Vec<bool> {
            inp_obj[k]
                .as_array()
                .unwrap()
                .iter()
                .map(|v| v.as_bool().unwrap())
                .collect()
        };

        let mags = arr_f("mag");
        let dips = arr_f("dip");
        let rakes = arr_f("rake");
        let ztors = arr_f("ztor");
        let hypod = arr_f("hypo_depth");
        let widths = arr_f("width");
        let vs30s = arr_f("vs30");
        let vs_meas = arr_b("vs30measured");
        let z1s = arr_f("z1pt0_m");
        let z25s = arr_f("z2pt5_km");
        let rjbs = arr_f("rjb");
        let rrups = arr_f("rrup");
        let rxs = arr_f("rx");
        let ry0s = arr_f("ry0");

        let imts = [
            ("PGA", ImtQuery::Pga),
            ("PGV", ImtQuery::Pgv),
            ("SA_0.1", ImtQuery::Sa(0.1)),
            ("SA_0.2", ImtQuery::Sa(0.2)),
            ("SA_0.3", ImtQuery::Sa(0.3)),
            ("SA_0.5", ImtQuery::Sa(0.5)),
            ("SA_1.0", ImtQuery::Sa(1.0)),
            ("SA_2.0", ImtQuery::Sa(2.0)),
            ("SA_3.0", ImtQuery::Sa(3.0)),
        ];

        let mut worst: Vec<(String, f64, f64, String)> = Vec::new();
        let mut any_fail = false;

        for &model in &GmpeModelKind::ALL {
            let mkey = model.as_str();
            let mnode = &root["models"][mkey];
            let mut m_med_rel = 0.0_f64;
            let mut m_sig_rel = 0.0_f64;
            let mut first_bad = String::new();
            for (ikey, imt) in imts {
                let exp_med = mnode[ikey]["median"].as_array().unwrap();
                let exp_sig = mnode[ikey]["sigma"].as_array().unwrap();

                for i in 0..n {
                    let inp = GmmInputs {
                        mag: mags[i],
                        rake_deg: rakes[i],
                        dip_deg: dips[i],
                        ztor_km: ztors[i],
                        hypo_depth_km: hypod[i],
                        width_km: widths[i],
                        r_jb_km: rjbs[i],
                        r_rup_km: rrups[i],
                        r_x_km: rxs[i],
                        r_y0_km: ry0s[i],
                        vs30_ms: vs30s[i],
                        vs30_measured: vs_meas[i],
                        z1pt0_m: Some(z1s[i]),
                        z2pt5_km: Some(z25s[i]),
                        topo_st: 1.0,
                        directivity_amp: 1.0,
                        bssa14_basin_active: false,
                    };
                    let got = evaluate_gmpe(model, &inp, imt);
                    let ref_m = exp_med[i].as_f64().unwrap();
                    let ref_s = exp_sig[i].as_f64().unwrap();
                    let rel_m = (got.median - ref_m).abs() / ref_m.max(1e-12);
                    let rel_s = (got.sigma_total - ref_s).abs() / ref_s.max(1e-12);
                    if rel_m > m_med_rel {
                        m_med_rel = rel_m;
                    }
                    if rel_s > m_sig_rel {
                        m_sig_rel = rel_s;
                    }
                    if (rel_m >= 1e-4 || rel_s >= 1e-4) && first_bad.is_empty() {
                        first_bad = format!(
                            "{ikey} pt[{i}] (M={},Rjb={},Rrup={},Rx={},Ry0={},Vs={},rake={}): got=({:.6},{:.6}) ref=({:.6},{:.6})",
                            mags[i], rjbs[i], rrups[i], rxs[i], ry0s[i], vs30s[i], rakes[i],
                            got.median, got.sigma_total, ref_m, ref_s
                        );
                    }
                }
            }
            if m_med_rel >= 1e-4 || m_sig_rel >= 1e-4 {
                any_fail = true;
            }
            worst.push((mkey.to_string(), m_med_rel, m_sig_rel, first_bad));
        }
        for (m, rm, rs, fb) in &worst {
            eprintln!("MODEL {m:6}: max_med_rel={rm:.3e} max_sig_rel={rs:.3e}  {fb}");
        }
        assert!(
            !any_fail,
            "One or more GMPE models exceeded 1e-4 relative error vs OpenQuake"
        );
    }
}
