// Copyright 2026 ZeminRisk Contributors (Apache-2.0)
//! 14-Class Turkish ESRM20 / Bal / Erberik Fragility Engine, CSM Performance-Point Solver,
//! Multi-Hazard Fusion (Bird 2006 LPI + Fielding InSAR), HAZUS Consequence & Argyroudis Debris,
//! and Parallel Columnar Parquet Batch Engine (`arrow` + `parquet` + `rayon`).

use crate::gmpe_models::{
    evaluate_gmpe, evaluate_logic_tree, GmmInputs, GmpeModelKind, ImtQuery, LogicTreeConfig,
};
use crate::spatial::{FiniteFault3D, GeoCoord};
use crate::tbdy::{design_elastic_sa, fundamental_period_sec, site_coefficients, TbdySiteClass};
use arrow::array::{
    Array, BooleanArray, Float32Array, Float64Array, StringArray, UInt32Array, UInt64Array,
    UInt8Array,
};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use parquet::arrow::arrow_reader::{ParquetRecordBatchReaderBuilder, RowSelection};
use parquet::arrow::{ArrowWriter, ProjectionMask};
use parquet::basic::Compression;
use parquet::file::properties::WriterProperties;
use parquet::file::reader::FileReader;
use parquet::file::serialized_reader::SerializedFileReader;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::f64::consts::FRAC_1_SQRT_2;
use std::fs::File;
use std::path::Path;
use std::sync::Arc;
use std::time::Instant;

const GRAVITY: f64 = 9.80665;

/// Standard normal cumulative distribution function Phi(z) using `libm::erf`.
#[inline]
pub fn std_norm_cdf(z: f64) -> f64 {
    if !z.is_finite() {
        return if z.is_sign_negative() { 0.0 } else { 1.0 };
    }
    (0.5 * (1.0 + libm::erf(z * FRAC_1_SQRT_2))).clamp(0.0, 1.0)
}

/// Lognormal fragility exceedance probability P(DS >= ds | IM).
#[inline]
pub fn lognormal_cdf(im: f64, median: f64, beta: f64) -> f64 {
    if !im.is_finite() || im <= 0.0 || !median.is_finite() || median <= 0.0 || beta <= 0.0 {
        return 0.0;
    }
    let z = (im / median).ln() / beta;
    std_norm_cdf(z)
}

/// 14 calibrated Turkish ESRM20 / Bal et al. (2008) / Erberik (2008) building typologies.
#[repr(u8)]
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum BuildingClass {
    CrLfinfCdlH1_3 = 0,
    CrLfinfCdlH4_7 = 1,
    CrLfinfCdlH8p = 2,
    CrLfinfCdmH1_3 = 3,
    CrLfinfCdmH4_7 = 4,
    CrLdualCdhH1_3 = 5,
    CrLdualCdhH4_7 = 6,
    CrLdualCdhH8p = 7,
    CrLdualCdmH8p = 8,
    MurLwalCdnH1_2 = 9,
    MurLwalCdlH3_4 = 10,
    SLfmCdmH1_3 = 11,
    SLfmCdhH4p = 12,
    WLfmCdlH1_2 = 13,
}

impl BuildingClass {
    pub const ALL: [Self; 14] = [
        Self::CrLfinfCdlH1_3,
        Self::CrLfinfCdlH4_7,
        Self::CrLfinfCdlH8p,
        Self::CrLfinfCdmH1_3,
        Self::CrLfinfCdmH4_7,
        Self::CrLdualCdhH1_3,
        Self::CrLdualCdhH4_7,
        Self::CrLdualCdhH8p,
        Self::CrLdualCdmH8p,
        Self::MurLwalCdnH1_2,
        Self::MurLwalCdlH3_4,
        Self::SLfmCdmH1_3,
        Self::SLfmCdhH4p,
        Self::WLfmCdlH1_2,
    ];

    pub const fn as_str(&self) -> &'static str {
        match self {
            Self::CrLfinfCdlH1_3 => "CR_LFINF_CDL_H1-3",
            Self::CrLfinfCdlH4_7 => "CR_LFINF_CDL_H4-7",
            Self::CrLfinfCdlH8p => "CR_LFINF_CDL_H8+",
            Self::CrLfinfCdmH1_3 => "CR_LFINF_CDM_H1-3",
            Self::CrLfinfCdmH4_7 => "CR_LFINF_CDM_H4-7",
            Self::CrLdualCdhH1_3 => "CR_LDUAL_CDH_H1-3",
            Self::CrLdualCdhH4_7 => "CR_LDUAL_CDH_H4-7",
            Self::CrLdualCdhH8p => "CR_LDUAL_CDH_H8+",
            Self::CrLdualCdmH8p => "CR_LDUAL_CDM_H8+",
            Self::MurLwalCdnH1_2 => "MUR_LWAL_CDN_H1-2",
            Self::MurLwalCdlH3_4 => "MUR_LWAL_CDL_H3-4",
            Self::SLfmCdmH1_3 => "S_LFM_CDM_H1-3",
            Self::SLfmCdhH4p => "S_LFM_CDH_H4+",
            Self::WLfmCdlH1_2 => "W_LFM_CDL_H1-2",
        }
    }

    /// Zero-allocation parser supporting all 14 ESRM20 classes + legacy 6+ aliases.
    #[inline]
    pub fn parse_bytes(raw: &[u8]) -> Self {
        match raw {
            b"CR_LFINF_CDL_H1-3" => Self::CrLfinfCdlH1_3,
            b"CR_LFINF_CDL_H4-7" | b"RC_PRE_2000" => Self::CrLfinfCdlH4_7,
            b"CR_LFINF_CDL_H8+" => Self::CrLfinfCdlH8p,
            b"CR_LFINF_CDM_H1-3" => Self::CrLfinfCdmH1_3,
            b"CR_LFINF_CDM_H4-7" | b"RC_MIDRISE" => Self::CrLfinfCdmH4_7,
            b"CR_LDUAL_CDH_H1-3" => Self::CrLdualCdhH1_3,
            b"CR_LDUAL_CDH_H4-7" | b"RC_POST_2000" => Self::CrLdualCdhH4_7,
            b"CR_LDUAL_CDH_H8+" => Self::CrLdualCdhH8p,
            b"CR_LDUAL_CDM_H8+" | b"RC_HIGHRISE" => Self::CrLdualCdmH8p,
            b"MUR_LWAL_CDN_H1-2" | b"URM" | b"ADOBE" | b"KERPIC" => Self::MurLwalCdnH1_2,
            b"MUR_LWAL_CDL_H3-4" => Self::MurLwalCdlH3_4,
            b"S_LFM_CDM_H1-3" | b"STEEL" => Self::SLfmCdmH1_3,
            b"S_LFM_CDH_H4+" => Self::SLfmCdhH4p,
            b"W_LFM_CDL_H1-2" | b"WOOD" | b"TIMBER" => Self::WLfmCdlH1_2,
            _ => Self::CrLfinfCdlH4_7,
        }
    }

    pub fn parse_with_floors(raw: &str, floors: u8) -> Self {
        let trimmed = raw.trim();
        let b = trimmed.as_bytes();
        if b.eq_ignore_ascii_case(b"RC_PRE_2000") {
            return if floors <= 3 {
                Self::CrLfinfCdlH1_3
            } else if floors <= 7 {
                Self::CrLfinfCdlH4_7
            } else {
                Self::CrLfinfCdlH8p
            };
        }
        if b.eq_ignore_ascii_case(b"RC_POST_2000") {
            return if floors <= 3 {
                Self::CrLdualCdhH1_3
            } else if floors <= 7 {
                Self::CrLdualCdhH4_7
            } else {
                Self::CrLdualCdhH8p
            };
        }
        if b.eq_ignore_ascii_case(b"URM") {
            return if floors <= 2 {
                Self::MurLwalCdnH1_2
            } else {
                Self::MurLwalCdlH3_4
            };
        }
        if b.eq_ignore_ascii_case(b"STEEL") {
            return if floors <= 3 {
                Self::SLfmCdmH1_3
            } else {
                Self::SLfmCdhH4p
            };
        }
        Self::parse_bytes(b)
    }

    #[inline]
    pub const fn params(&self) -> &'static ClassParams {
        &CLASS_TABLE[*self as usize]
    }
}

/// Complete calibrated structural, fragility, capacity-curve, cost & debris parameters per class.
#[derive(Debug, Clone, Copy)]
pub struct ClassParams {
    pub ct: f64,
    /// Sa(T1) fragility medians [DS1, DS2, DS3, DS4] in g.
    pub sa_medians_g: [f64; 4],
    pub beta_sa: f64,
    /// CSM Sd fragility medians [DS1, DS2, DS3, DS4] in meters.
    pub sd_medians_m: [f64; 4],
    pub beta_sd: f64,
    /// Pushover bilinear capacity point (Sd_y [m], Sa_y [g], Sd_u [m], Sa_u [g]).
    pub sd_y_m: f64,
    pub sa_y_g: f64,
    pub sd_u_m: f64,
    pub sa_u_g: f64,
    pub kappa_damping: f64,
    pub soft_story_mult_ds12: f64,
    pub soft_story_mult_ds34: f64,
    pub cost_usd_per_m2: f64,
    pub debris_density_ton_m3: f64,
    pub is_masonry: bool,
}

pub const CLASS_TABLE: [ClassParams; 14] = [
    // 0: CR_LFINF_CDL_H1-3 (Pre-2000 RC low-rise)
    ClassParams {
        ct: 0.075,
        sa_medians_g: [0.22, 0.42, 0.72, 1.15],
        beta_sa: 0.52,
        sd_medians_m: [0.008, 0.018, 0.042, 0.085],
        beta_sd: 0.52,
        sd_y_m: 0.010,
        sa_y_g: 0.24,
        sd_u_m: 0.095,
        sa_u_g: 0.30,
        kappa_damping: 0.40,
        soft_story_mult_ds12: 0.90,
        soft_story_mult_ds34: 0.78,
        cost_usd_per_m2: 420.0,
        debris_density_ton_m3: 1.80,
        is_masonry: false,
    },
    // 1: CR_LFINF_CDL_H4-7 (Pre-2000 RC mid-rise - highest Antakya collapse stock)
    ClassParams {
        ct: 0.075,
        sa_medians_g: [0.16, 0.30, 0.52, 0.85],
        beta_sa: 0.52,
        sd_medians_m: [0.012, 0.028, 0.065, 0.130],
        beta_sd: 0.52,
        sd_y_m: 0.016,
        sa_y_g: 0.18,
        sd_u_m: 0.145,
        sa_u_g: 0.22,
        kappa_damping: 0.40,
        soft_story_mult_ds12: 0.88,
        soft_story_mult_ds34: 0.76,
        cost_usd_per_m2: 460.0,
        debris_density_ton_m3: 1.80,
        is_masonry: false,
    },
    // 2: CR_LFINF_CDL_H8+ (Pre-2000 RC high-rise)
    ClassParams {
        ct: 0.075,
        sa_medians_g: [0.11, 0.21, 0.38, 0.64],
        beta_sa: 0.54,
        sd_medians_m: [0.018, 0.042, 0.095, 0.190],
        beta_sd: 0.54,
        sd_y_m: 0.024,
        sa_y_g: 0.13,
        sd_u_m: 0.210,
        sa_u_g: 0.16,
        kappa_damping: 0.40,
        soft_story_mult_ds12: 0.88,
        soft_story_mult_ds34: 0.75,
        cost_usd_per_m2: 520.0,
        debris_density_ton_m3: 1.80,
        is_masonry: false,
    },
    // 3: CR_LFINF_CDM_H1-3 (2000-2018 RC medium ductility low-rise)
    ClassParams {
        ct: 0.075,
        sa_medians_g: [0.34, 0.64, 1.08, 1.68],
        beta_sa: 0.48,
        sd_medians_m: [0.011, 0.025, 0.060, 0.125],
        beta_sd: 0.48,
        sd_y_m: 0.014,
        sa_y_g: 0.35,
        sd_u_m: 0.145,
        sa_u_g: 0.44,
        kappa_damping: 0.60,
        soft_story_mult_ds12: 0.92,
        soft_story_mult_ds34: 0.82,
        cost_usd_per_m2: 480.0,
        debris_density_ton_m3: 1.80,
        is_masonry: false,
    },
    // 4: CR_LFINF_CDM_H4-7 (2000-2018 RC medium ductility mid-rise)
    ClassParams {
        ct: 0.075,
        sa_medians_g: [0.24, 0.46, 0.78, 1.24],
        beta_sa: 0.48,
        sd_medians_m: [0.017, 0.038, 0.090, 0.185],
        beta_sd: 0.48,
        sd_y_m: 0.021,
        sa_y_g: 0.26,
        sd_u_m: 0.215,
        sa_u_g: 0.32,
        kappa_damping: 0.60,
        soft_story_mult_ds12: 0.92,
        soft_story_mult_ds34: 0.82,
        cost_usd_per_m2: 520.0,
        debris_density_ton_m3: 1.80,
        is_masonry: false,
    },
    // 5: CR_LDUAL_CDH_H1-3 (Post-2018 TBDY RC dual high ductility low-rise)
    ClassParams {
        ct: 0.055,
        sa_medians_g: [0.48, 0.90, 1.50, 2.30],
        beta_sa: 0.45,
        sd_medians_m: [0.014, 0.032, 0.078, 0.160],
        beta_sd: 0.45,
        sd_y_m: 0.016,
        sa_y_g: 0.48,
        sd_u_m: 0.190,
        sa_u_g: 0.62,
        kappa_damping: 0.80,
        soft_story_mult_ds12: 0.95,
        soft_story_mult_ds34: 0.86,
        cost_usd_per_m2: 580.0,
        debris_density_ton_m3: 1.85,
        is_masonry: false,
    },
    // 6: CR_LDUAL_CDH_H4-7 (Post-2018 TBDY RC dual high ductility mid-rise)
    ClassParams {
        ct: 0.055,
        sa_medians_g: [0.35, 0.66, 1.12, 1.75],
        beta_sa: 0.45,
        sd_medians_m: [0.020, 0.048, 0.115, 0.235],
        beta_sd: 0.45,
        sd_y_m: 0.024,
        sa_y_g: 0.36,
        sd_u_m: 0.275,
        sa_u_g: 0.46,
        kappa_damping: 0.80,
        soft_story_mult_ds12: 0.95,
        soft_story_mult_ds34: 0.86,
        cost_usd_per_m2: 620.0,
        debris_density_ton_m3: 1.85,
        is_masonry: false,
    },
    // 7: CR_LDUAL_CDH_H8+ (Post-2018 TBDY RC dual high ductility high-rise)
    ClassParams {
        ct: 0.055,
        sa_medians_g: [0.25, 0.48, 0.82, 1.32],
        beta_sa: 0.46,
        sd_medians_m: [0.028, 0.068, 0.165, 0.340],
        beta_sd: 0.46,
        sd_y_m: 0.034,
        sa_y_g: 0.26,
        sd_u_m: 0.390,
        sa_u_g: 0.34,
        kappa_damping: 0.80,
        soft_story_mult_ds12: 0.95,
        soft_story_mult_ds34: 0.86,
        cost_usd_per_m2: 680.0,
        debris_density_ton_m3: 1.85,
        is_masonry: false,
    },
    // 8: CR_LDUAL_CDM_H8+ (2000-2018 RC dual medium ductility high-rise)
    ClassParams {
        ct: 0.055,
        sa_medians_g: [0.17, 0.33, 0.58, 0.95],
        beta_sa: 0.50,
        sd_medians_m: [0.024, 0.056, 0.130, 0.260],
        beta_sd: 0.50,
        sd_y_m: 0.029,
        sa_y_g: 0.19,
        sd_u_m: 0.295,
        sa_u_g: 0.24,
        kappa_damping: 0.60,
        soft_story_mult_ds12: 0.92,
        soft_story_mult_ds34: 0.82,
        cost_usd_per_m2: 600.0,
        debris_density_ton_m3: 1.85,
        is_masonry: false,
    },
    // 9: MUR_LWAL_CDN_H1-2 (Unreinforced masonry low-rise)
    ClassParams {
        ct: 0.050,
        sa_medians_g: [0.14, 0.25, 0.42, 0.68],
        beta_sa: 0.55,
        sd_medians_m: [0.004, 0.010, 0.024, 0.048],
        beta_sd: 0.55,
        sd_y_m: 0.005,
        sa_y_g: 0.16,
        sd_u_m: 0.054,
        sa_u_g: 0.20,
        kappa_damping: 0.35,
        soft_story_mult_ds12: 0.90,
        soft_story_mult_ds34: 0.82,
        cost_usd_per_m2: 280.0,
        debris_density_ton_m3: 1.60,
        is_masonry: true,
    },
    // 10: MUR_LWAL_CDL_H3-4 (Unreinforced masonry mid-rise)
    ClassParams {
        ct: 0.050,
        sa_medians_g: [0.11, 0.20, 0.34, 0.56],
        beta_sa: 0.56,
        sd_medians_m: [0.006, 0.014, 0.034, 0.068],
        beta_sd: 0.56,
        sd_y_m: 0.008,
        sa_y_g: 0.13,
        sd_u_m: 0.075,
        sa_u_g: 0.16,
        kappa_damping: 0.35,
        soft_story_mult_ds12: 0.90,
        soft_story_mult_ds34: 0.80,
        cost_usd_per_m2: 300.0,
        debris_density_ton_m3: 1.60,
        is_masonry: true,
    },
    // 11: S_LFM_CDM_H1-3 (Steel moment frame medium ductility low-rise)
    ClassParams {
        ct: 0.085,
        sa_medians_g: [0.42, 0.80, 1.38, 2.15],
        beta_sa: 0.46,
        sd_medians_m: [0.018, 0.045, 0.110, 0.230],
        beta_sd: 0.46,
        sd_y_m: 0.022,
        sa_y_g: 0.40,
        sd_u_m: 0.270,
        sa_u_g: 0.52,
        kappa_damping: 0.75,
        soft_story_mult_ds12: 0.95,
        soft_story_mult_ds34: 0.88,
        cost_usd_per_m2: 700.0,
        debris_density_ton_m3: 0.85,
        is_masonry: false,
    },
    // 12: S_LFM_CDH_H4+ (Steel moment frame high ductility mid/high-rise)
    ClassParams {
        ct: 0.085,
        sa_medians_g: [0.36, 0.68, 1.18, 1.85],
        beta_sa: 0.46,
        sd_medians_m: [0.028, 0.068, 0.165, 0.340],
        beta_sd: 0.46,
        sd_y_m: 0.032,
        sa_y_g: 0.34,
        sd_u_m: 0.390,
        sa_u_g: 0.44,
        kappa_damping: 0.80,
        soft_story_mult_ds12: 0.95,
        soft_story_mult_ds34: 0.88,
        cost_usd_per_m2: 760.0,
        debris_density_ton_m3: 0.85,
        is_masonry: false,
    },
    // 13: W_LFM_CDL_H1-2 (Timber / wood light frame)
    ClassParams {
        ct: 0.060,
        sa_medians_g: [0.38, 0.72, 1.25, 1.95],
        beta_sa: 0.50,
        sd_medians_m: [0.012, 0.028, 0.072, 0.155],
        beta_sd: 0.50,
        sd_y_m: 0.015,
        sa_y_g: 0.36,
        sd_u_m: 0.180,
        sa_u_g: 0.46,
        kappa_damping: 0.70,
        soft_story_mult_ds12: 0.94,
        soft_story_mult_ds34: 0.88,
        cost_usd_per_m2: 320.0,
        debris_density_ton_m3: 0.65,
        is_masonry: false,
    },
];

/// Evaluate exceedance & discrete damage-state probabilities `[DS0, DS1, DS2, DS3, DS4]`
/// with strict non-crossing enforcement (`sum == 1.0`).
#[inline]
pub fn evaluate_damage_probs_sa(
    class: BuildingClass,
    sa_t1_g: f64,
    has_soft_story: bool,
) -> ([f64; 4], [f64; 5]) {
    let p = class.params();
    let (m12, m34) = if has_soft_story {
        (p.soft_story_mult_ds12, p.soft_story_mult_ds34)
    } else {
        (1.0, 1.0)
    };
    let e1 = lognormal_cdf(sa_t1_g, p.sa_medians_g[0] * m12, p.beta_sa);
    let e2 = lognormal_cdf(sa_t1_g, p.sa_medians_g[1] * m12, p.beta_sa).min(e1);
    let e3 = lognormal_cdf(sa_t1_g, p.sa_medians_g[2] * m34, p.beta_sa).min(e2);
    let e4 = lognormal_cdf(sa_t1_g, p.sa_medians_g[3] * m34, p.beta_sa).min(e3);

    let p0 = (1.0 - e1).clamp(0.0, 1.0);
    let p1 = (e1 - e2).clamp(0.0, 1.0);
    let p2 = (e2 - e3).clamp(0.0, 1.0);
    let p3 = (e3 - e4).clamp(0.0, 1.0);
    let p4 = e4.clamp(0.0, 1.0);
    ([e1, e2, e3, e4], [p0, p1, p2, p3, p4])
}

/// Evaluate discrete damage-state probabilities from spectral displacement `sd_m` (CSM mode).
#[inline]
pub fn evaluate_damage_probs_sd(
    class: BuildingClass,
    sd_m: f64,
    has_soft_story: bool,
) -> ([f64; 4], [f64; 5]) {
    let p = class.params();
    let (m12, m34) = if has_soft_story {
        (p.soft_story_mult_ds12, p.soft_story_mult_ds34)
    } else {
        (1.0, 1.0)
    };
    let e1 = lognormal_cdf(sd_m, p.sd_medians_m[0] * m12, p.beta_sd);
    let e2 = lognormal_cdf(sd_m, p.sd_medians_m[1] * m12, p.beta_sd).min(e1);
    let e3 = lognormal_cdf(sd_m, p.sd_medians_m[2] * m34, p.beta_sd).min(e2);
    let e4 = lognormal_cdf(sd_m, p.sd_medians_m[3] * m34, p.beta_sd).min(e3);

    let p0 = (1.0 - e1).clamp(0.0, 1.0);
    let p1 = (e1 - e2).clamp(0.0, 1.0);
    let p2 = (e2 - e3).clamp(0.0, 1.0);
    let p3 = (e3 - e4).clamp(0.0, 1.0);
    let p4 = e4.clamp(0.0, 1.0);
    ([e1, e2, e3, e4], [p0, p1, p2, p3, p4])
}

/// Bilinear capacity curve spectral acceleration `Sa_cap(sd)` [g].
#[inline]
fn csm_sa_cap(p: &ClassParams, sd: f64) -> f64 {
    if sd <= p.sd_y_m {
        p.sa_y_g * (sd / p.sd_y_m.max(1e-6))
    } else {
        let slope = (p.sa_u_g - p.sa_y_g) / (p.sd_u_m - p.sd_y_m).max(1e-5);
        (p.sa_y_g + slope * (sd - p.sd_y_m)).min(p.sa_u_g * 1.15)
    }
}

/// Reduced ADRS residual `f(sd) = Sa_cap(sd) - Sa_dem(sd)` at displacement `sd` [m].
#[inline]
fn csm_residual(p: &ClassParams, sd: f64, sds: f64, sd1: f64) -> f64 {
    let sd_safe = sd.max(1e-5);
    let sa_c = csm_sa_cap(p, sd_safe).max(1e-5);
    let t_eff = 2.0 * std::f64::consts::PI * (sd_safe / (sa_c * GRAVITY)).sqrt();
    let sa_elastic = design_elastic_sa(t_eff, sds, sd1);
    let beta_hyst = if sd_safe <= p.sd_y_m {
        0.0
    } else {
        let num = p.sa_y_g * sd_safe - p.sd_y_m * sa_c;
        (p.kappa_damping * (2.0 / std::f64::consts::PI) * (num / (sa_c * sd_safe))).clamp(0.0, 0.30)
    };
    let beta_eff = (0.05 + beta_hyst).clamp(0.05, 0.35);
    let sr = (0.07 / (0.02 + beta_eff)).sqrt().clamp(0.45, 1.0);
    sa_c - sa_elastic * sr
}

/// Capacity Spectrum Method performance point solver (damped Newton-Raphson + bisection fallback,
/// max 25 iterations). Returns `(sd_perf_m, sa_perf_g)`.
pub fn solve_csm_performance_point(class: BuildingClass, sds: f64, sd1: f64) -> (f64, f64) {
    let p = class.params();
    if sds <= 1e-5 && sd1 <= 1e-5 {
        return (0.0, 0.0);
    }
    let mut lo = 1e-5_f64;
    let mut hi = (p.sd_u_m * 3.5).max(0.6);
    let mut f_lo = csm_residual(p, lo, sds, sd1);
    let f_hi = csm_residual(p, hi, sds, sd1);
    if f_lo >= 0.0 {
        return (lo, csm_sa_cap(p, lo));
    }
    if f_hi <= 0.0 {
        return (hi, csm_sa_cap(p, hi));
    }

    let mut x = (p.sd_y_m * 1.2).clamp(lo, hi);
    for _ in 0..25 {
        let fx = csm_residual(p, x, sds, sd1);
        if fx.abs() < 1e-6 || (hi - lo) < 1e-6 {
            return (x, csm_sa_cap(p, x));
        }
        if fx < 0.0 {
            lo = x;
            f_lo = fx;
        } else {
            hi = x;
        }
        let h = (x * 1e-4).max(1e-6);
        let fp = csm_residual(p, x + h, sds, sd1);
        let deriv = (fp - fx) / h;
        let x_next = if deriv.is_finite() && deriv.abs() > 1e-6 {
            x - 0.8 * fx / deriv
        } else {
            0.5 * (lo + hi)
        };
        // Bisection safety fallback whenever Newton leaves bracket
        x = if x_next > lo && x_next < hi {
            x_next
        } else {
            let _ = f_lo;
            0.5 * (lo + hi)
        };
    }
    (x, csm_sa_cap(p, x))
}

/// Bird et al. (2006) liquefaction settlement/lateral-spreading probability P(DS >= 3 | LPI, PGA).
#[inline]
pub fn bird_2006_liquefaction_p_ds3(lpi: f64, pga_g: f64) -> f64 {
    if !lpi.is_finite() || lpi <= 0.5 || !pga_g.is_finite() || pga_g <= 0.05 {
        return 0.0;
    }
    let logit = -5.4 + 0.18 * lpi.min(60.0) + 1.8 * pga_g.min(1.5);
    (1.0 / (1.0 + (-logit).exp())).clamp(0.0, 0.92)
}

/// Fuse ground-shaking exceedance `[e1..e4]` with Bird (2006) liquefaction hazard preserving order.
#[inline]
pub fn fuse_liquefaction_hazard(mut exc: [f64; 4], lpi: f64, pga_g: f64) -> ([f64; 4], [f64; 5]) {
    let p_liq3 = bird_2006_liquefaction_p_ds3(lpi, pga_g);
    let p_liq4 = p_liq3 * 0.45;
    exc[2] = (1.0 - (1.0 - exc[2]) * (1.0 - p_liq3)).clamp(0.0, 1.0);
    exc[3] = (1.0 - (1.0 - exc[3]) * (1.0 - p_liq4)).clamp(0.0, exc[2]);
    exc[1] = exc[1].max(exc[2]);
    exc[0] = exc[0].max(exc[1]);
    let p = [
        (1.0 - exc[0]).clamp(0.0, 1.0),
        (exc[0] - exc[1]).clamp(0.0, 1.0),
        (exc[1] - exc[2]).clamp(0.0, 1.0),
        (exc[2] - exc[3]).clamp(0.0, 1.0),
        exc[3].clamp(0.0, 1.0),
    ];
    (exc, p)
}

/// Jibson (2007) simplified Newmark seismic landslide displacement `D_n` (cm)
/// and induced severe structural failure probability `P(DS >= 3 | D_n)`.
///
/// Uses Eq. (7) of Jibson (2007, *Engineering Geology* 91:209-218):
/// `log10(Dn) = -2.710 + log10((1 - a_c/a_max)^2.335 * (a_c/a_max)^(-1.478)) + 0.424 * Mw`
/// where critical yield acceleration `a_c = (FS - 1) * sin(alpha)` derives from
/// slope angle `slope_deg` and soil shear-strength proxy mapped from `vs30_ms`.
#[inline]
pub fn jibson_2007_newmark_displacement_cm(
    pga_g: f64,
    slope_deg: f64,
    vs30_ms: f64,
    mag: f64,
) -> (f64, f64) {
    if !pga_g.is_finite()
        || !slope_deg.is_finite()
        || !vs30_ms.is_finite()
        || slope_deg < 10.0
        || pga_g <= 0.05
    {
        return (0.0, 0.0);
    }
    let alpha_rad = slope_deg.clamp(10.0, 65.0).to_radians();
    let sin_a = alpha_rad.sin().max(1e-3);
    let tan_a = alpha_rad.tan().max(1e-3);

    // Map Vs30 (180..900 m/s) to normalized cohesion c'/(gamma*t) and friction angle phi'
    let rock_frac = ((vs30_ms - 180.0) / 620.0).clamp(0.0, 1.0);
    let c_norm = 0.24 + 0.34 * rock_frac;
    let phi_rad = (26.0 + 13.0 * rock_frac).to_radians();

    // Infinite-slope static Factor of Safety (saturated/partially-wet seismic condition)
    let fs_static = ((c_norm / sin_a) + (phi_rad.tan() / tan_a)).clamp(1.06, 5.5);
    let a_c = ((fs_static - 1.0) * sin_a).clamp(0.03, 1.6);
    if pga_g <= a_c {
        return (0.0, 0.0);
    }

    let ratio = (a_c / pga_g).clamp(0.01, 0.995);
    let mag_eff = mag.clamp(4.5, 8.5);
    let log10_dn =
        -2.710 + (2.335 * (1.0 - ratio).log10() - 1.478 * ratio.log10()) + 0.424 * mag_eff;
    let dn_cm = 10.0_f64.powf(log10_dn).clamp(0.0, 500.0);
    if dn_cm < 1.0 {
        return (dn_cm, 0.0);
    }
    // HAZUS / Jibson empirical ground-failure structural probability P(DS >= 3)
    let p_ds3 = (1.0 / (1.0 + (-0.16 * (dn_cm - 18.0)).exp())).clamp(0.0, 0.88);
    (dn_cm, p_ds3)
}

/// Fuse ground-shaking exceedance `[e1..e4]` with Jibson (2007) Newmark landslide failure probability.
#[inline]
pub fn fuse_landslide_hazard(mut exc: [f64; 4], p_ls3: f64) -> ([f64; 4], [f64; 5]) {
    if !p_ls3.is_finite() || p_ls3 <= 1e-6 {
        let p = [
            (1.0 - exc[0]).clamp(0.0, 1.0),
            (exc[0] - exc[1]).clamp(0.0, 1.0),
            (exc[1] - exc[2]).clamp(0.0, 1.0),
            (exc[2] - exc[3]).clamp(0.0, 1.0),
            exc[3].clamp(0.0, 1.0),
        ];
        return (exc, p);
    }
    let p_ls4 = (p_ls3 * 0.55).clamp(0.0, 0.85);
    exc[2] = (1.0 - (1.0 - exc[2]) * (1.0 - p_ls3)).clamp(0.0, 1.0);
    exc[3] = (1.0 - (1.0 - exc[3]) * (1.0 - p_ls4)).clamp(0.0, exc[2]);
    exc[1] = exc[1].max(exc[2]);
    exc[0] = exc[0].max(exc[1]);
    let p = [
        (1.0 - exc[0]).clamp(0.0, 1.0),
        (exc[0] - exc[1]).clamp(0.0, 1.0),
        (exc[1] - exc[2]).clamp(0.0, 1.0),
        (exc[2] - exc[3]).clamp(0.0, 1.0),
        exc[3].clamp(0.0, 1.0),
    ];
    (exc, p)
}

/// Fielding et al. Beta-binomial InSAR coherence drop Bayesian update on `[DS0..DS4]`.
#[inline]
pub fn bayesian_insar_update(prior: [f64; 5], coherence_drop: f64, weight: f64) -> [f64; 5] {
    let w = weight.clamp(0.0, 1.0);
    if w <= 1e-6 || !coherence_drop.is_finite() {
        return prior;
    }
    let d = coherence_drop.clamp(0.0, 1.0);
    // Likelihood profile peaked monotonically with coherence loss per damage grade
    let mu_lik = [0.05, 0.18, 0.42, 0.68, 0.90];
    let sig_lik = 0.22_f64;
    let mut post = [0.0_f64; 5];
    let mut sum = 0.0_f64;
    for k in 0..5 {
        let lik = (-0.5 * ((d - mu_lik[k]) / sig_lik).powi(2)).exp();
        let blended_lik = (1.0 - w) + w * lik;
        post[k] = prior[k].max(0.0) * blended_lik;
        sum += post[k];
    }
    if sum <= 1e-12 {
        return prior;
    }
    for v in &mut post {
        *v /= sum;
    }
    post
}

/// Evaluate state-dependent Mainshock -> Aftershock Markov transition probabilities.
///
/// Pre-damaged structures (`DS1..DS3`) experience stiffness & strength degradation
/// multipliers `[1.00, 0.94, 0.80, 0.58]`, while `DS4` is strictly absorbing (`[0,0,0,0,1]`).
/// Transition matrix `T[i][j]` is upper-triangular (`j >= i`), guaranteeing monotonic
/// cumulative damage progression `P(DS_final >= k) >= P(DS_prior >= k)`.
#[inline]
pub fn evaluate_aftershock_transition(
    class: BuildingClass,
    prior_ds: [f64; 5],
    sa_aftershock_g: f64,
    has_soft_story: bool,
) -> ([f64; 5], [[f64; 5]; 5]) {
    const DEGRADATION_KAPPA: [f64; 4] = [1.00, 0.94, 0.80, 0.58];
    let p = class.params();
    let (m12, m34) = if has_soft_story {
        (p.soft_story_mult_ds12, p.soft_story_mult_ds34)
    } else {
        (1.0, 1.0)
    };

    let mut t_mat = [[0.0_f64; 5]; 5];
    for (i, &kappa) in DEGRADATION_KAPPA.iter().enumerate() {
        let e1 = lognormal_cdf(sa_aftershock_g, p.sa_medians_g[0] * m12 * kappa, p.beta_sa);
        let e2 = lognormal_cdf(sa_aftershock_g, p.sa_medians_g[1] * m12 * kappa, p.beta_sa).min(e1);
        let e3 = lognormal_cdf(sa_aftershock_g, p.sa_medians_g[2] * m34 * kappa, p.beta_sa).min(e2);
        let e4 = lognormal_cdf(sa_aftershock_g, p.sa_medians_g[3] * m34 * kappa, p.beta_sa).min(e3);
        let fresh = [
            (1.0 - e1).clamp(0.0, 1.0),
            (e1 - e2).clamp(0.0, 1.0),
            (e2 - e3).clamp(0.0, 1.0),
            (e3 - e4).clamp(0.0, 1.0),
            e4.clamp(0.0, 1.0),
        ];
        // Cannot transition below current state i: stay mass absorbs lower probabilities
        let stay: f64 = fresh.iter().take(i + 1).sum();
        t_mat[i][i] = stay;
        t_mat[i][(i + 1)..5].copy_from_slice(&fresh[(i + 1)..5]);
        let row_sum: f64 = t_mat[i].iter().sum();
        if row_sum > 1e-12 {
            for val in &mut t_mat[i] {
                *val /= row_sum;
            }
        } else {
            t_mat[i][i] = 1.0;
        }
    }
    t_mat[4][4] = 1.0;

    let mut post = [0.0_f64; 5];
    for i in 0..5 {
        let pi = prior_ds[i].max(0.0);
        for j in i..5 {
            post[j] += pi * t_mat[i][j];
        }
    }
    let post_sum: f64 = post.iter().sum();
    if post_sum > 1e-12 {
        for v in &mut post {
            *v /= post_sum;
        }
    } else {
        post = prior_ds;
    }
    (post, t_mat)
}

/// Time-of-day occupancy scenario (determines HAZUS MH 2.1 indoor population fraction & mortality).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum OccupancyScenario {
    Night,
    Day,
    Commute,
}

impl OccupancyScenario {
    pub fn parse(s: &str) -> Self {
        match s.trim().to_ascii_uppercase().as_str() {
            "DAY" => Self::Day,
            "COMMUTE" => Self::Commute,
            _ => Self::Night,
        }
    }

    #[inline]
    pub const fn occupancy_factor(&self) -> f64 {
        match self {
            Self::Night => 0.92,
            Self::Day => 0.68,
            Self::Commute => 0.55,
        }
    }
}

/// Expected HAZUS-calibrated casualty counts `[Sev1, Sev2, Sev3, Sev4 (fatality)]`.
#[inline]
pub fn estimate_casualties(
    class: BuildingClass,
    ds_probs: [f64; 5],
    floor_area_m2: f64,
    occ: OccupancyScenario,
) -> ([f64; 4], f64, f64) {
    let occupants = (floor_area_m2 * 0.032) * occ.occupancy_factor();
    // Collapse lethality depends on brittle RC/URM vs steel/timber (HAZUS MH 2.1 Table 13.7)
    let p = class.params();
    let collapse_lethality = if p.is_masonry {
        0.14
    } else if matches!(
        class,
        BuildingClass::SLfmCdmH1_3 | BuildingClass::SLfmCdhH4p | BuildingClass::WLfmCdlH1_2
    ) {
        0.04
    } else {
        0.10
    };

    // Weighted indoor casualty probabilities summed across DS1..DS4
    let r_sev1 =
        ds_probs[1] * 0.0005 + ds_probs[2] * 0.003 + ds_probs[3] * 0.04 + ds_probs[4] * 0.40;
    let r_sev2 =
        ds_probs[1] * 0.0001 + ds_probs[2] * 0.0004 + ds_probs[3] * 0.01 + ds_probs[4] * 0.20;
    let r_sev3 = ds_probs[3] * 0.001 + ds_probs[4] * 0.05;
    let r_sev4 = ds_probs[3] * 0.0005 + ds_probs[4] * collapse_lethality;

    let casualties = [
        occupants * r_sev1,
        occupants * r_sev2,
        occupants * r_sev3,
        occupants * r_sev4,
    ];
    let displaced_persons = occupants * (ds_probs[2] * 0.40 + ds_probs[3] * 0.90 + ds_probs[4]);
    let displaced_households = displaced_persons / 3.2;
    (casualties, displaced_persons, displaced_households)
}

/// Argyroudis et al. (2015) generated debris volume (`m^3`), mass (`ton`), & street runout `Wd` (`m`).
#[inline]
pub fn estimate_debris(
    class: BuildingClass,
    ds_probs: [f64; 5],
    footprint_area_m2: f64,
    height_m: f64,
    floors: u8,
) -> (f64, f64, f64) {
    let p = class.params();
    let gross_area = footprint_area_m2 * (floors.max(1) as f64);
    // Structural volume per gross m^2 ~ 0.14 m^3/m^2 RC, ~0.22 masonry, ~0.08 steel/wood
    let structural_thickness = if p.is_masonry {
        0.22
    } else if matches!(
        class,
        BuildingClass::SLfmCdmH1_3 | BuildingClass::SLfmCdhH4p | BuildingClass::WLfmCdlH1_2
    ) {
        0.08
    } else {
        0.15
    };
    let expected_debris_frac =
        ds_probs[1] * 0.02 + ds_probs[2] * 0.12 + ds_probs[3] * 0.45 + ds_probs[4] * 0.95;
    let debris_m3 = gross_area * structural_thickness * expected_debris_frac;
    let debris_ton = debris_m3 * p.debris_density_ton_m3;

    // Street blockage width W_d (Argyroudis 2015 empirical pancake/collapse projection)
    let frontage = footprint_area_m2.max(16.0).sqrt();
    let heavy_collapse_prob = (ds_probs[3] * 0.35 + ds_probs[4]).clamp(0.0, 1.0);
    let wd_full = (height_m * height_m * 0.35 + 2.0 * 0.55 * debris_m3 / frontage).sqrt();
    let runout_m = wd_full * heavy_collapse_prob;
    (debris_m3, debris_ton, runout_m)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct H3CellAggregate {
    pub h3_index: u64,
    pub building_count: u64,
    pub sum_pga_g: f64,
    pub sum_expected_damage: f64,
    pub sum_collapse_prob: f64,
    pub sum_debris_m3: f64,
    pub sum_fatalities: f64,
    pub sum_loss_usd: f64,
}

/// Summary statistics returned by columnar Parquet / batch stock assessment.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BatchAssessmentSummary {
    pub region_label: String,
    pub building_count: usize,
    pub fast_mode: bool,
    pub load_ms: f64,
    pub compute_ms: f64,
    pub write_ms: f64,
    pub total_ms: f64,
    pub mean_pga_g: f64,
    pub max_pga_g: f64,
    pub expected_ds_counts: [f64; 5],
    pub collapse_expected_count: f64,
    pub heavy_or_collapse_count: f64,
    pub sev1_casualties: f64,
    pub sev2_casualties: f64,
    pub sev3_casualties: f64,
    pub fatalities_expected: f64,
    pub displaced_persons: f64,
    pub displaced_households: f64,
    pub economic_loss_usd: f64,
    pub economic_loss_try: f64,
    pub debris_volume_m3: f64,
    pub debris_weight_ton: f64,
    pub max_debris_runout_m: f64,
    pub extrapolation_warnings: u64,
    pub h3_res8_cells: usize,
    pub collapse_p16: f64,
    pub collapse_p50: f64,
    pub collapse_p84: f64,
    pub fatalities_p16: f64,
    pub fatalities_p50: f64,
    pub fatalities_p84: f64,
    pub loss_usd_p16: f64,
    pub loss_usd_p50: f64,
    pub loss_usd_p84: f64,
    pub landslide_exposed_buildings: u64,
    pub max_newmark_dn_cm: f64,
}

#[derive(Default)]
struct ChunkFold {
    count: usize,
    sum_pga: f64,
    max_pga: f64,
    sum_ds: [f64; 5],
    heavy_plus: f64,
    sev: [f64; 4],
    disp_pers: f64,
    disp_hh: f64,
    loss_usd: f64,
    debris_m3: f64,
    debris_ton: f64,
    max_runout: f64,
    extrap_warns: u64,
    coll_p16: f64,
    coll_p84: f64,
    fatal_p16: f64,
    fatal_p84: f64,
    loss_p16: f64,
    loss_p84: f64,
    landslide_exposed: u64,
    max_newmark_dn_cm: f64,
    h3_map: HashMap<u64, H3CellAggregate>,
}

impl ChunkFold {
    fn merge(&mut self, other: Self) {
        self.count += other.count;
        self.sum_pga += other.sum_pga;
        if other.max_pga > self.max_pga {
            self.max_pga = other.max_pga;
        }
        for k in 0..5 {
            self.sum_ds[k] += other.sum_ds[k];
        }
        self.heavy_plus += other.heavy_plus;
        for k in 0..4 {
            self.sev[k] += other.sev[k];
        }
        self.disp_pers += other.disp_pers;
        self.disp_hh += other.disp_hh;
        self.loss_usd += other.loss_usd;
        self.debris_m3 += other.debris_m3;
        self.debris_ton += other.debris_ton;
        if other.max_runout > self.max_runout {
            self.max_runout = other.max_runout;
        }
        self.extrap_warns += other.extrap_warns;
        self.coll_p16 += other.coll_p16;
        self.coll_p84 += other.coll_p84;
        self.fatal_p16 += other.fatal_p16;
        self.fatal_p84 += other.fatal_p84;
        self.loss_p16 += other.loss_p16;
        self.loss_p84 += other.loss_p84;
        self.landslide_exposed += other.landslide_exposed;
        if other.max_newmark_dn_cm > self.max_newmark_dn_cm {
            self.max_newmark_dn_cm = other.max_newmark_dn_cm;
        }
        for (h3, cell) in other.h3_map {
            self.h3_map
                .entry(h3)
                .and_modify(|e| {
                    e.building_count += cell.building_count;
                    e.sum_pga_g += cell.sum_pga_g;
                    e.sum_expected_damage += cell.sum_expected_damage;
                    e.sum_collapse_prob += cell.sum_collapse_prob;
                    e.sum_debris_m3 += cell.sum_debris_m3;
                    e.sum_fatalities += cell.sum_fatalities;
                    e.sum_loss_usd += cell.sum_loss_usd;
                })
                .or_insert(cell);
        }
    }
}

/// Projected per-row-group columnar chunk avoiding full-city concatenation or unused WKB reads.
struct BuildingChunk {
    building_id: UInt32Array,
    h3_res8: UInt64Array,
    h3_res9: UInt64Array,
    lon: Float64Array,
    lat: Float64Array,
    area_f32: Option<Float32Array>,
    area_f64: Option<Float64Array>,
    floors: UInt8Array,
    height_f32: Option<Float32Array>,
    height_f64: Option<Float64Array>,
    class_codes: Vec<u8>,
    soft_story: BooleanArray,
    vs30_f32: Option<Float32Array>,
    vs30_f64: Option<Float64Array>,
    len: usize,
}

impl BuildingChunk {
    #[inline]
    fn area_at(&self, i: usize) -> f64 {
        if let Some(a) = &self.area_f32 {
            a.value(i) as f64
        } else if let Some(a) = &self.area_f64 {
            a.value(i)
        } else {
            100.0
        }
    }

    #[inline]
    fn height_at(&self, i: usize) -> f64 {
        if let Some(h) = &self.height_f32 {
            h.value(i) as f64
        } else if let Some(h) = &self.height_f64 {
            h.value(i)
        } else {
            (self.floors.value(i).max(1) as f64) * 3.0
        }
    }

    #[inline]
    fn vs30_at(&self, i: usize) -> f64 {
        if let Some(v) = &self.vs30_f32 {
            v.value(i) as f64
        } else if let Some(v) = &self.vs30_f64 {
            v.value(i)
        } else {
            360.0
        }
    }
}

/// Optional per-building output row values stored when writing `building_impact.parquet`.
struct ChunkImpactCols {
    building_id: Vec<u32>,
    h3_res8: Vec<u64>,
    h3_res9: Vec<u64>,
    pga_g: Vec<f32>,
    sa_t1_g: Vec<f32>,
    p_ds0: Vec<f32>,
    p_ds1: Vec<f32>,
    p_ds2: Vec<f32>,
    p_ds3: Vec<f32>,
    p_ds4: Vec<f32>,
    expected_damage_grade: Vec<f32>,
    collapse_prob: Vec<f32>,
    debris_m3: Vec<f32>,
    debris_runout_m: Vec<f32>,
    fatalities_expected: Vec<f32>,
    economic_loss_usd: Vec<f32>,
}

impl ChunkImpactCols {
    fn with_capacity(cap: usize) -> Self {
        Self {
            building_id: Vec::with_capacity(cap),
            h3_res8: Vec::with_capacity(cap),
            h3_res9: Vec::with_capacity(cap),
            pga_g: Vec::with_capacity(cap),
            sa_t1_g: Vec::with_capacity(cap),
            p_ds0: Vec::with_capacity(cap),
            p_ds1: Vec::with_capacity(cap),
            p_ds2: Vec::with_capacity(cap),
            p_ds3: Vec::with_capacity(cap),
            p_ds4: Vec::with_capacity(cap),
            expected_damage_grade: Vec::with_capacity(cap),
            collapse_prob: Vec::with_capacity(cap),
            debris_m3: Vec::with_capacity(cap),
            debris_runout_m: Vec::with_capacity(cap),
            fatalities_expected: Vec::with_capacity(cap),
            economic_loss_usd: Vec::with_capacity(cap),
        }
    }
}

/// Configuration for `assess_building_stock_parquet` and `assess_building_stock_arrays`.
#[derive(Debug, Clone)]
pub struct BatchConfig {
    pub mag: f64,
    pub rake_deg: f64,
    pub dip_deg: f64,
    pub ztor_km: f64,
    pub hypo_depth_km: f64,
    pub width_km: f64,
    pub fault_trace: Vec<GeoCoord>,
    pub logic_tree: LogicTreeConfig,
    /// When `true`, uses single ASB14 fast path (~<=350 ms compute for 1.34M); false runs full 7-GMPE logic tree.
    pub fast_mode: bool,
    pub fast_model: GmpeModelKind,
    pub occupancy: OccupancyScenario,
    pub use_csm: bool,
    pub try_per_usd: f64,
    pub enable_directivity: bool,
    pub topo_st: f64,
    pub kriging_pga_multiplier: f64,
    pub lpi_default: f64,
    pub enable_basin_amp: bool,
    pub z1pt0_m: Option<f64>,
}

impl Default for BatchConfig {
    fn default() -> Self {
        Self {
            mag: 7.5,
            rake_deg: 0.0,
            dip_deg: 82.0,
            ztor_km: 1.0,
            hypo_depth_km: 12.0,
            width_km: 18.0,
            fault_trace: vec![GeoCoord::new(40.82, 28.25), GeoCoord::new(40.76, 29.30)],
            logic_tree: LogicTreeConfig::default(),
            fast_mode: true,
            fast_model: GmpeModelKind::Asb14,
            occupancy: OccupancyScenario::Night,
            use_csm: false,
            try_per_usd: 34.5,
            enable_directivity: false,
            topo_st: 1.0,
            kriging_pga_multiplier: 1.0,
            lpi_default: 0.0,
            enable_basin_amp: false,
            z1pt0_m: None,
        }
    }
}

fn load_building_chunks_parallel(path: &Path) -> Result<Vec<BuildingChunk>, String> {
    let base_file = File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let reader = SerializedFileReader::new(base_file)
        .map_err(|e| format!("parquet meta {}: {e}", path.display()))?;
    let meta = reader.metadata();
    let num_rg = meta.num_row_groups();
    let parquet_schema = meta.file_metadata().schema_descr_ptr();

    let needed = [
        "building_id",
        "h3_res8",
        "h3_res9",
        "centroid_lon",
        "centroid_lat",
        "footprint_area_m2",
        "floors",
        "height",
        "typology",
        "has_soft_story",
        "vs30_ms",
    ];
    let mut leaf_indices: Vec<usize> = Vec::with_capacity(needed.len());
    for (idx, col) in parquet_schema.columns().iter().enumerate() {
        if needed.contains(&col.name()) {
            leaf_indices.push(idx);
        }
    }
    let mask = ProjectionMask::leaves(&parquet_schema, leaf_indices);

    let chunks: Result<Vec<BuildingChunk>, String> = (0..num_rg)
        .into_par_iter()
        .map(|rg| {
            let f = File::open(path).map_err(|e| format!("open rg {rg}: {e}"))?;
            let builder = ParquetRecordBatchReaderBuilder::try_new(f)
                .map_err(|e| format!("builder rg {rg}: {e}"))?
                .with_projection(mask.clone())
                .with_row_groups(vec![rg])
                .with_batch_size(131_072);
            let mut rdr = builder.build().map_err(|e| format!("build rg {rg}: {e}"))?;
            let mut batches = rdr
                .by_ref()
                .collect::<Result<Vec<RecordBatch>, _>>()
                .map_err(|e| format!("read rg {rg}: {e}"))?;
            if batches.is_empty() {
                return Err(format!("empty row group {rg}"));
            }
            let rb = if batches.len() == 1 {
                batches.remove(0)
            } else {
                arrow::compute::concat_batches(&batches[0].schema(), &batches)
                    .map_err(|e| format!("concat rg {rg}: {e}"))?
            };
            let idx_of = |name: &str| -> Result<usize, String> {
                rb.schema()
                    .index_of(name)
                    .map_err(|e| format!("missing column {name}: {e}"))
            };
            let n = rb.num_rows();
            let building_id = rb
                .column(idx_of("building_id")?)
                .as_any()
                .downcast_ref::<UInt32Array>()
                .ok_or("building_id must be uint32")?
                .clone();
            let h3_res8 = rb
                .column(idx_of("h3_res8")?)
                .as_any()
                .downcast_ref::<UInt64Array>()
                .ok_or("h3_res8 must be uint64")?
                .clone();
            let h3_res9 = rb
                .column(idx_of("h3_res9")?)
                .as_any()
                .downcast_ref::<UInt64Array>()
                .ok_or("h3_res9 must be uint64")?
                .clone();
            let lon = rb
                .column(idx_of("centroid_lon")?)
                .as_any()
                .downcast_ref::<Float64Array>()
                .ok_or("centroid_lon must be float64")?
                .clone();
            let lat = rb
                .column(idx_of("centroid_lat")?)
                .as_any()
                .downcast_ref::<Float64Array>()
                .ok_or("centroid_lat must be float64")?
                .clone();
            let area_col = rb.column(idx_of("footprint_area_m2")?);
            let area_f32 = area_col.as_any().downcast_ref::<Float32Array>().cloned();
            let area_f64 = area_col.as_any().downcast_ref::<Float64Array>().cloned();
            let floors = rb
                .column(idx_of("floors")?)
                .as_any()
                .downcast_ref::<UInt8Array>()
                .ok_or("floors must be uint8")?
                .clone();
            let h_col = rb.column(idx_of("height")?);
            let height_f32 = h_col.as_any().downcast_ref::<Float32Array>().cloned();
            let height_f64 = h_col.as_any().downcast_ref::<Float64Array>().cloned();
            let typ_col = rb
                .column(idx_of("typology")?)
                .as_any()
                .downcast_ref::<StringArray>()
                .ok_or("typology must be utf8")?;
            let mut class_codes = Vec::with_capacity(n);
            for r in 0..n {
                class_codes.push(BuildingClass::parse_bytes(typ_col.value(r).as_bytes()) as u8);
            }
            let soft_story = rb
                .column(idx_of("has_soft_story")?)
                .as_any()
                .downcast_ref::<BooleanArray>()
                .ok_or("has_soft_story must be bool")?
                .clone();
            let vs_col = rb.column(idx_of("vs30_ms")?);
            let vs30_f32 = vs_col.as_any().downcast_ref::<Float32Array>().cloned();
            let vs30_f64 = vs_col.as_any().downcast_ref::<Float64Array>().cloned();

            let _ = RowSelection::from(Vec::new()); // keep Arrow selection import quiet if unused
            Ok(BuildingChunk {
                building_id,
                h3_res8,
                h3_res9,
                lon,
                lat,
                area_f32,
                area_f64,
                floors,
                height_f32,
                height_f64,
                class_codes,
                soft_story,
                vs30_f32,
                vs30_f64,
                len: n,
            })
        })
        .collect();
    chunks
}

pub(crate) struct SingleBuildingEval {
    pub(crate) pga_g: f64,
    pub(crate) sa_t1_g: f64,
    pub(crate) probs: [f64; 5],
    pub(crate) sev: [f64; 4],
    pub(crate) disp_pers: f64,
    pub(crate) disp_hh: f64,
    pub(crate) loss_usd: f64,
    pub(crate) deb_m3: f64,
    pub(crate) deb_ton: f64,
    pub(crate) runout: f64,
    pub(crate) extrap_warn: bool,
    pub(crate) coll_p16: f64,
    pub(crate) coll_p84: f64,
    pub(crate) fatal_p16: f64,
    pub(crate) fatal_p84: f64,
    pub(crate) loss_p16: f64,
    pub(crate) loss_p84: f64,
    pub(crate) newmark_dn_cm: f64,
}

/// Optional per-building spatially resolved geotechnical & remote-sensing overrides.
#[derive(Debug, Clone, Copy, Default)]
pub(crate) struct PerBuildingSpatialParams {
    pub(crate) topo_st_override: Option<f64>,
    pub(crate) slope_deg: Option<f64>,
    pub(crate) kriging_mult: Option<f64>,
    pub(crate) insar_dpm: Option<f64>,
    pub(crate) insar_weight: f64,
}

#[inline]
pub(crate) fn compute_building_directivity_amp(
    fault: &FiniteFault3D,
    cfg: &BatchConfig,
    r_rup_km: f64,
    r_x_km: f64,
    r_y0_km: f64,
    period_sec: f64,
) -> f64 {
    if !cfg.enable_directivity || cfg.mag < 5.5 || r_rup_km > 30.0 {
        return 1.0;
    }
    let is_ss = cfg.rake_deg.to_radians().sin().abs() < 0.7;
    let s_or_d = if is_ss {
        (fault.total_length_km * 0.5 - r_y0_km).clamp(0.0, fault.total_length_km)
    } else {
        fault.width_km * 0.5
    };
    let ang_deg = if is_ss {
        r_x_km
            .abs()
            .atan2(s_or_d.max(0.5))
            .to_degrees()
            .clamp(0.0, 90.0)
    } else {
        r_x_km
            .abs()
            .atan2(r_rup_km.max(0.5))
            .to_degrees()
            .clamp(0.0, 90.0)
    };
    crate::spatial::evaluate_shahi_baker_2014(cfg.mag, r_rup_km, s_or_d, ang_deg, is_ss)
        .amp_at_period(period_sec)
}

#[inline]
#[allow(clippy::too_many_arguments)]
pub(crate) fn eval_single_building(
    fault: &FiniteFault3D,
    cfg: &BatchConfig,
    lon: f64,
    lat: f64,
    area_m2: f64,
    floors: u8,
    height_m: f64,
    class: BuildingClass,
    soft_story: bool,
    vs30: f64,
) -> SingleBuildingEval {
    eval_single_building_with_spatial(
        fault, cfg, lon, lat, area_m2, floors, height_m, class, soft_story, vs30, None,
    )
}

#[inline]
#[allow(clippy::too_many_arguments)]
pub(crate) fn eval_single_building_with_spatial(
    fault: &FiniteFault3D,
    cfg: &BatchConfig,
    lon: f64,
    lat: f64,
    area_m2: f64,
    floors: u8,
    height_m: f64,
    class: BuildingClass,
    soft_story: bool,
    vs30: f64,
    spatial: Option<PerBuildingSpatialParams>,
) -> SingleBuildingEval {
    let p = class.params();
    let t1 = fundamental_period_sec(height_m, floors, p.ct);
    let sp = spatial.unwrap_or_default();
    let topo_base = sp.topo_st_override.unwrap_or(cfg.topo_st);
    let topo_eff = topo_base.clamp(1.0, 1.4);
    let krig_mult = (cfg.kriging_pga_multiplier * sp.kriging_mult.unwrap_or(1.0)).clamp(0.35, 2.5);
    let vs30_clamped = vs30.clamp(120.0, 1500.0);
    let site_coord = GeoCoord::new(lat, lon);

    // Sedimentary basin depth Z1.0 (m) & BSSA14 basin amplification when enabled
    let (z1_opt, basin_active) = if cfg.enable_basin_amp {
        let z1_est = cfg.z1pt0_m.unwrap_or_else(|| {
            if vs30_clamped < 380.0 {
                // Deep alluvial basin proxy (e.g., Asi graben / Küçükçekmece-Avcılar Tertiary basin)
                (260.0 + ((380.0 - vs30_clamped) / 220.0).clamp(0.0, 1.0) * 640.0)
                    .clamp(260.0, 950.0)
            } else {
                80.0
            }
        });
        (Some(z1_est), true)
    } else {
        (cfg.z1pt0_m, false)
    };

    let (pga_raw, sa_raw, sa_p16_raw, sa_p84_raw, extrap_warn) = if cfg.fast_mode {
        // Fast mode: geometric shortest R_jb across fault segments (fast 2D AABB + projection)
        let rjb = fault.segments.iter().fold(f64::INFINITY, |best, seg| {
            let approx_km = seg.bbox_min_distance_deg(&site_coord) * 80.0;
            if approx_km > best + 15.0 {
                best
            } else {
                best.min(seg.distances(&site_coord).r_jb_km)
            }
        });
        let rjb_eff = if rjb.is_finite() { rjb } else { 15.0 };
        let r_rup = (rjb_eff * rjb_eff + cfg.ztor_km * cfg.ztor_km).sqrt();
        let dir_amp = if cfg.enable_directivity && r_rup <= 30.0 && cfg.mag >= 5.5 {
            let d3 = fault.distances(&site_coord);
            compute_building_directivity_amp(fault, cfg, d3.r_rup_km, d3.r_x_km, d3.r_y0_km, t1)
        } else {
            1.0
        };
        let inp = GmmInputs {
            mag: cfg.mag,
            rake_deg: cfg.rake_deg,
            dip_deg: cfg.dip_deg,
            ztor_km: cfg.ztor_km,
            hypo_depth_km: cfg.hypo_depth_km,
            width_km: cfg.width_km,
            r_jb_km: rjb_eff,
            r_rup_km: r_rup,
            r_x_km: rjb_eff,
            r_y0_km: 0.0,
            vs30_ms: vs30_clamped,
            vs30_measured: false,
            z1pt0_m: z1_opt,
            z2pt5_km: None,
            topo_st: topo_eff,
            directivity_amp: dir_amp,
            bssa14_basin_active: basin_active,
        };
        let epga = evaluate_gmpe(cfg.fast_model, &inp, ImtQuery::Pga);
        let esa = evaluate_gmpe(cfg.fast_model, &inp, ImtQuery::Sa(t1));
        // Long-period sedimentary basin amplification for fast models lacking explicit Z1.0 term
        let fast_basin_mult = if basin_active
            && matches!(
                cfg.fast_model,
                GmpeModelKind::Asb14 | GmpeModelKind::Kaah15 | GmpeModelKind::Kwb20
            ) {
            let z1_val = z1_opt.unwrap_or(100.0);
            let basin_depth_fac = ((z1_val - 200.0) / 600.0).clamp(0.0, 1.0);
            let period_fac = ((t1 - 0.20) / 0.80).clamp(0.0, 1.0);
            1.0 + 0.22 * basin_depth_fac * period_fac
        } else {
            1.0
        };
        let sa_med = esa.median * fast_basin_mult;
        let spread = 0.26_f64.exp();
        (
            epga.median,
            sa_med,
            sa_med / spread,
            sa_med * spread,
            epga.extrapolation_warning,
        )
    } else {
        // Full 3D Kaklamanos + GC2 finite fault + 7-GMPE Logic Tree
        let d3 = fault.distances(&site_coord);
        let dir_amp =
            compute_building_directivity_amp(fault, cfg, d3.r_rup_km, d3.r_x_km, d3.r_y0_km, t1);
        let inp = GmmInputs {
            mag: cfg.mag,
            rake_deg: cfg.rake_deg,
            dip_deg: cfg.dip_deg,
            ztor_km: cfg.ztor_km,
            hypo_depth_km: cfg.hypo_depth_km,
            width_km: cfg.width_km,
            r_jb_km: d3.r_jb_km,
            r_rup_km: d3.r_rup_km,
            r_x_km: d3.r_x_km,
            r_y0_km: d3.r_y0_km,
            vs30_ms: vs30_clamped,
            vs30_measured: false,
            z1pt0_m: z1_opt,
            z2pt5_km: None,
            topo_st: topo_eff,
            directivity_amp: dir_amp,
            bssa14_basin_active: basin_active,
        };
        let lt_pga =
            evaluate_logic_tree(&cfg.logic_tree, &inp, ImtQuery::Pga).unwrap_or_else(|_| {
                evaluate_logic_tree(&LogicTreeConfig::default(), &inp, ImtQuery::Pga).unwrap()
            });
        let lt_sa =
            evaluate_logic_tree(&cfg.logic_tree, &inp, ImtQuery::Sa(t1)).unwrap_or_else(|_| {
                evaluate_logic_tree(&LogicTreeConfig::default(), &inp, ImtQuery::Sa(t1)).unwrap()
            });
        (
            lt_pga.p50,
            lt_sa.p50,
            lt_sa.p16.min(lt_sa.p50),
            lt_sa.p84.max(lt_sa.p50),
            lt_pga.extrapolation_warning,
        )
    };

    let pga_g = pga_raw * krig_mult;
    let sa_t1_g = sa_raw * krig_mult;
    let sa_low = (sa_p16_raw * krig_mult).min(sa_t1_g);
    let sa_high = (sa_p84_raw * krig_mult).max(sa_t1_g);

    let (newmark_dn_cm, p_ls3) = match sp.slope_deg {
        Some(slp) if slp >= 10.0 => {
            jibson_2007_newmark_displacement_cm(pga_g, slp, vs30_clamped, cfg.mag)
        }
        _ => (0.0, 0.0),
    };

    let eval_at_sa = |sa_val: f64, pga_val: f64| -> [f64; 5] {
        let (mut exc, mut base_probs) = if cfg.use_csm {
            let (sc, _) = TbdySiteClass::from_vs30_and_hazard(vs30_clamped, 0.0, false);
            let scaled_pga = if sa_t1_g > 1e-6 {
                pga_val * (sa_val / sa_t1_g)
            } else {
                pga_val
            };
            let sds = (scaled_pga * 2.5).max(0.05);
            let sd1 =
                (sds * 0.45 * (site_coefficients(sc, sds, sds * 0.4).1 / 1.5).max(0.5)).max(0.03);
            let (sd_perf, _) = solve_csm_performance_point(class, sds, sd1);
            evaluate_damage_probs_sd(class, sd_perf, soft_story)
        } else {
            evaluate_damage_probs_sa(class, sa_val, soft_story)
        };
        if cfg.lpi_default > 0.5 {
            let fused = fuse_liquefaction_hazard(exc, cfg.lpi_default, pga_val);
            exc = fused.0;
            base_probs = fused.1;
        }
        if p_ls3 > 1e-6 {
            let fused_ls = fuse_landslide_hazard(exc, p_ls3);
            base_probs = fused_ls.1;
        }
        if let Some(dpm_val) = sp.insar_dpm {
            if sp.insar_weight > 1e-6 {
                base_probs = bayesian_insar_update(base_probs, dpm_val, sp.insar_weight);
            }
        }
        base_probs
    };

    let probs = eval_at_sa(sa_t1_g, pga_g);
    let probs_low = if cfg.use_csm {
        let ratio = (sa_low / sa_t1_g.max(1e-6)).clamp(0.4, 1.0);
        let (mut exc_l, mut pr_l) = evaluate_damage_probs_sa(class, sa_t1_g * ratio, soft_story);
        if cfg.lpi_default > 0.5 {
            let f = fuse_liquefaction_hazard(exc_l, cfg.lpi_default, pga_g * ratio);
            exc_l = f.0;
            pr_l = f.1;
        }
        if p_ls3 > 1e-6 {
            pr_l = fuse_landslide_hazard(exc_l, p_ls3).1;
        }
        if let Some(dpm_val) = sp.insar_dpm {
            if sp.insar_weight > 1e-6 {
                pr_l = bayesian_insar_update(pr_l, dpm_val, sp.insar_weight);
            }
        }
        pr_l
    } else {
        eval_at_sa(sa_low, pga_g * (sa_low / sa_t1_g.max(1e-6)))
    };
    let probs_high = if cfg.use_csm {
        let ratio = (sa_high / sa_t1_g.max(1e-6)).clamp(1.0, 2.5);
        let (mut exc_h, mut pr_h) = evaluate_damage_probs_sa(class, sa_t1_g * ratio, soft_story);
        if cfg.lpi_default > 0.5 {
            let f = fuse_liquefaction_hazard(exc_h, cfg.lpi_default, pga_g * ratio);
            exc_h = f.0;
            pr_h = f.1;
        }
        if p_ls3 > 1e-6 {
            pr_h = fuse_landslide_hazard(exc_h, p_ls3).1;
        }
        if let Some(dpm_val) = sp.insar_dpm {
            if sp.insar_weight > 1e-6 {
                pr_h = bayesian_insar_update(pr_h, dpm_val, sp.insar_weight);
            }
        }
        pr_h
    } else {
        eval_at_sa(sa_high, pga_g * (sa_high / sa_t1_g.max(1e-6)))
    };

    let gross_area = area_m2.max(20.0) * (floors.max(1) as f64);
    let (sev, disp_p, disp_h) = estimate_casualties(class, probs, gross_area, cfg.occupancy);
    let (sev_l, _, _) = estimate_casualties(class, probs_low, gross_area, cfg.occupancy);
    let (sev_h, _, _) = estimate_casualties(class, probs_high, gross_area, cfg.occupancy);
    let (deb_m3, deb_ton, runout) =
        estimate_debris(class, probs, area_m2.max(20.0), height_m, floors);
    let dmg_ratio = probs[1] * 0.02 + probs[2] * 0.12 + probs[3] * 0.45 + probs[4] * 1.00;
    let dmg_ratio_l =
        probs_low[1] * 0.02 + probs_low[2] * 0.12 + probs_low[3] * 0.45 + probs_low[4] * 1.00;
    let dmg_ratio_h =
        probs_high[1] * 0.02 + probs_high[2] * 0.12 + probs_high[3] * 0.45 + probs_high[4] * 1.00;
    let loss_usd = gross_area * p.cost_usd_per_m2 * dmg_ratio;
    let loss_p16 = (gross_area * p.cost_usd_per_m2 * dmg_ratio_l).min(loss_usd);
    let loss_p84 = (gross_area * p.cost_usd_per_m2 * dmg_ratio_h).max(loss_usd);

    SingleBuildingEval {
        pga_g,
        sa_t1_g,
        probs,
        sev,
        disp_pers: disp_p,
        disp_hh: disp_h,
        loss_usd,
        deb_m3,
        deb_ton,
        runout,
        extrap_warn,
        coll_p16: probs_low[4].min(probs[4]),
        coll_p84: probs_high[4].max(probs[4]),
        fatal_p16: sev_l[3].min(sev[3]),
        fatal_p84: sev_h[3].max(sev[3]),
        loss_p16,
        loss_p84,
        newmark_dn_cm,
    }
}

fn write_impact_parquet(path: &Path, chunks: Vec<ChunkImpactCols>) -> Result<(), String> {
    let schema = Arc::new(Schema::new(vec![
        Field::new("building_id", DataType::UInt32, false),
        Field::new("h3_res8", DataType::UInt64, false),
        Field::new("h3_res9", DataType::UInt64, false),
        Field::new("pga_g", DataType::Float32, false),
        Field::new("sa_t1_g", DataType::Float32, false),
        Field::new("p_ds0", DataType::Float32, false),
        Field::new("p_ds1", DataType::Float32, false),
        Field::new("p_ds2", DataType::Float32, false),
        Field::new("p_ds3", DataType::Float32, false),
        Field::new("p_ds4", DataType::Float32, false),
        Field::new("expected_damage_grade", DataType::Float32, false),
        Field::new("collapse_prob", DataType::Float32, false),
        Field::new("debris_m3", DataType::Float32, false),
        Field::new("debris_runout_m", DataType::Float32, false),
        Field::new("fatalities_expected", DataType::Float32, false),
        Field::new("economic_loss_usd", DataType::Float32, false),
    ]));
    let file = File::create(path).map_err(|e| format!("create {}: {e}", path.display()))?;
    let props = WriterProperties::builder()
        .set_compression(Compression::ZSTD(Default::default()))
        .build();
    let mut writer = ArrowWriter::try_new(file, schema.clone(), Some(props))
        .map_err(|e| format!("parquet writer init: {e}"))?;
    for c in chunks {
        let rb = RecordBatch::try_new(
            schema.clone(),
            vec![
                Arc::new(UInt32Array::from(c.building_id)),
                Arc::new(UInt64Array::from(c.h3_res8)),
                Arc::new(UInt64Array::from(c.h3_res9)),
                Arc::new(Float32Array::from(c.pga_g)),
                Arc::new(Float32Array::from(c.sa_t1_g)),
                Arc::new(Float32Array::from(c.p_ds0)),
                Arc::new(Float32Array::from(c.p_ds1)),
                Arc::new(Float32Array::from(c.p_ds2)),
                Arc::new(Float32Array::from(c.p_ds3)),
                Arc::new(Float32Array::from(c.p_ds4)),
                Arc::new(Float32Array::from(c.expected_damage_grade)),
                Arc::new(Float32Array::from(c.collapse_prob)),
                Arc::new(Float32Array::from(c.debris_m3)),
                Arc::new(Float32Array::from(c.debris_runout_m)),
                Arc::new(Float32Array::from(c.fatalities_expected)),
                Arc::new(Float32Array::from(c.economic_loss_usd)),
            ],
        )
        .map_err(|e| format!("record batch err: {e}"))?;
        writer
            .write(&rb)
            .map_err(|e| format!("parquet write err: {e}"))?;
    }
    writer
        .close()
        .map_err(|e| format!("parquet close err: {e}"))?;
    Ok(())
}

/// High-performance parallel columnar Parquet building-stock seismic impact engine.
pub fn assess_building_stock_parquet(
    input_parquet: &Path,
    output_parquet: Option<&Path>,
    cfg: &BatchConfig,
    region_label: &str,
) -> Result<(BatchAssessmentSummary, Vec<H3CellAggregate>), String> {
    cfg.logic_tree.validate().map_err(|e| e.to_string())?;
    let t_total0 = Instant::now();

    let t_load0 = Instant::now();
    let chunks = load_building_chunks_parallel(input_parquet)?;
    let load_ms = t_load0.elapsed().as_secs_f64() * 1000.0;

    let t_comp0 = Instant::now();
    let fault = FiniteFault3D::from_trace(
        &cfg.fault_trace,
        cfg.dip_deg,
        None,
        cfg.rake_deg,
        cfg.ztor_km,
        cfg.width_km,
        cfg.mag,
    );

    let sub_size = 4096_usize;
    let write_rows = output_parquet.is_some();

    // Flatten (chunk_idx, start_row, end_row) tasks so small row-group files (e.g. Antakya 3 RGs)
    // still saturate every CPU core evenly via Rayon!
    let mut slices: Vec<(usize, usize, usize)> = Vec::new();
    for (ci, ch) in chunks.iter().enumerate() {
        let mut s = 0;
        while s < ch.len {
            let e = (s + sub_size).min(ch.len);
            slices.push((ci, s, e));
            s = e;
        }
    }

    let results: Vec<(ChunkFold, Option<ChunkImpactCols>)> = slices
        .into_par_iter()
        .map(|(ci, start, end)| {
            let ch = &chunks[ci];
            let mut fold = ChunkFold::default();
            let mut cols = if write_rows {
                Some(ChunkImpactCols::with_capacity(end - start))
            } else {
                None
            };

            for i in start..end {
                let lon = ch.lon.value(i);
                let lat = ch.lat.value(i);
                let area = ch.area_at(i);
                let floors = ch.floors.value(i);
                let height = ch.height_at(i);
                let class = CLASS_TABLE_CODE_TO_ENUM(ch.class_codes[i]);
                let soft = ch.soft_story.value(i);
                let vs30 = ch.vs30_at(i);
                let h3_8 = ch.h3_res8.value(i);

                let ev = eval_single_building(
                    &fault, cfg, lon, lat, area, floors, height, class, soft, vs30,
                );

                let exp_dmg =
                    ev.probs[1] + 2.0 * ev.probs[2] + 3.0 * ev.probs[3] + 4.0 * ev.probs[4];
                fold.count += 1;
                fold.sum_pga += ev.pga_g;
                if ev.pga_g > fold.max_pga {
                    fold.max_pga = ev.pga_g;
                }
                for (dst, &src) in fold.sum_ds.iter_mut().zip(&ev.probs) {
                    *dst += src;
                }
                fold.heavy_plus += ev.probs[3] + ev.probs[4];
                for (dst, &src) in fold.sev.iter_mut().zip(&ev.sev) {
                    *dst += src;
                }
                fold.disp_pers += ev.disp_pers;
                fold.disp_hh += ev.disp_hh;
                fold.loss_usd += ev.loss_usd;
                fold.debris_m3 += ev.deb_m3;
                fold.debris_ton += ev.deb_ton;
                if ev.runout > fold.max_runout {
                    fold.max_runout = ev.runout;
                }
                if ev.extrap_warn {
                    fold.extrap_warns += 1;
                }
                fold.coll_p16 += ev.coll_p16;
                fold.coll_p84 += ev.coll_p84;
                fold.fatal_p16 += ev.fatal_p16;
                fold.fatal_p84 += ev.fatal_p84;
                fold.loss_p16 += ev.loss_p16;
                fold.loss_p84 += ev.loss_p84;
                if ev.newmark_dn_cm >= 5.0 {
                    fold.landslide_exposed += 1;
                }
                if ev.newmark_dn_cm > fold.max_newmark_dn_cm {
                    fold.max_newmark_dn_cm = ev.newmark_dn_cm;
                }

                fold.h3_map
                    .entry(h3_8)
                    .and_modify(|e| {
                        e.building_count += 1;
                        e.sum_pga_g += ev.pga_g;
                        e.sum_expected_damage += exp_dmg;
                        e.sum_collapse_prob += ev.probs[4];
                        e.sum_debris_m3 += ev.deb_m3;
                        e.sum_fatalities += ev.sev[3];
                        e.sum_loss_usd += ev.loss_usd;
                    })
                    .or_insert(H3CellAggregate {
                        h3_index: h3_8,
                        building_count: 1,
                        sum_pga_g: ev.pga_g,
                        sum_expected_damage: exp_dmg,
                        sum_collapse_prob: ev.probs[4],
                        sum_debris_m3: ev.deb_m3,
                        sum_fatalities: ev.sev[3],
                        sum_loss_usd: ev.loss_usd,
                    });

                if let Some(ref mut c) = cols {
                    c.building_id.push(ch.building_id.value(i));
                    c.h3_res8.push(h3_8);
                    c.h3_res9.push(ch.h3_res9.value(i));
                    c.pga_g.push(ev.pga_g as f32);
                    c.sa_t1_g.push(ev.sa_t1_g as f32);
                    c.p_ds0.push(ev.probs[0] as f32);
                    c.p_ds1.push(ev.probs[1] as f32);
                    c.p_ds2.push(ev.probs[2] as f32);
                    c.p_ds3.push(ev.probs[3] as f32);
                    c.p_ds4.push(ev.probs[4] as f32);
                    c.expected_damage_grade.push(exp_dmg as f32);
                    c.collapse_prob.push(ev.probs[4] as f32);
                    c.debris_m3.push(ev.deb_m3 as f32);
                    c.debris_runout_m.push(ev.runout as f32);
                    c.fatalities_expected.push(ev.sev[3] as f32);
                    c.economic_loss_usd.push(ev.loss_usd as f32);
                }
            }
            (fold, cols)
        })
        .collect();

    let mut total_fold = ChunkFold::default();
    let mut impact_chunks: Vec<ChunkImpactCols> = Vec::new();
    for (f, c) in results {
        total_fold.merge(f);
        if let Some(cols) = c {
            impact_chunks.push(cols);
        }
    }
    let compute_ms = t_comp0.elapsed().as_secs_f64() * 1000.0;

    let t_write0 = Instant::now();
    if let Some(out_p) = output_parquet {
        write_impact_parquet(out_p, impact_chunks)?;
    }
    let write_ms = if write_rows {
        t_write0.elapsed().as_secs_f64() * 1000.0
    } else {
        0.0
    };
    let total_ms = t_total0.elapsed().as_secs_f64() * 1000.0;

    let h3_aggs: Vec<H3CellAggregate> = total_fold.h3_map.into_values().collect();
    let n_f = total_fold.count.max(1) as f64;
    let summary = BatchAssessmentSummary {
        region_label: region_label.to_string(),
        building_count: total_fold.count,
        fast_mode: cfg.fast_mode,
        load_ms,
        compute_ms,
        write_ms,
        total_ms,
        mean_pga_g: total_fold.sum_pga / n_f,
        max_pga_g: total_fold.max_pga,
        expected_ds_counts: total_fold.sum_ds,
        collapse_expected_count: total_fold.sum_ds[4],
        heavy_or_collapse_count: total_fold.heavy_plus,
        sev1_casualties: total_fold.sev[0],
        sev2_casualties: total_fold.sev[1],
        sev3_casualties: total_fold.sev[2],
        fatalities_expected: total_fold.sev[3],
        displaced_persons: total_fold.disp_pers,
        displaced_households: total_fold.disp_hh,
        economic_loss_usd: total_fold.loss_usd,
        economic_loss_try: total_fold.loss_usd * cfg.try_per_usd,
        debris_volume_m3: total_fold.debris_m3,
        debris_weight_ton: total_fold.debris_ton,
        max_debris_runout_m: total_fold.max_runout,
        extrapolation_warnings: total_fold.extrap_warns,
        h3_res8_cells: h3_aggs.len(),
        collapse_p16: total_fold.coll_p16.min(total_fold.sum_ds[4]),
        collapse_p50: total_fold.sum_ds[4],
        collapse_p84: total_fold.coll_p84.max(total_fold.sum_ds[4]),
        fatalities_p16: total_fold.fatal_p16.min(total_fold.sev[3]),
        fatalities_p50: total_fold.sev[3],
        fatalities_p84: total_fold.fatal_p84.max(total_fold.sev[3]),
        loss_usd_p16: total_fold.loss_p16.min(total_fold.loss_usd),
        loss_usd_p50: total_fold.loss_usd,
        loss_usd_p84: total_fold.loss_p84.max(total_fold.loss_usd),
        landslide_exposed_buildings: total_fold.landslide_exposed,
        max_newmark_dn_cm: total_fold.max_newmark_dn_cm,
    };
    Ok((summary, h3_aggs))
}

#[allow(non_snake_case)]
#[inline]
pub(crate) const fn CLASS_TABLE_CODE_TO_ENUM(code: u8) -> BuildingClass {
    if (code as usize) < 14 {
        BuildingClass::ALL[code as usize]
    } else {
        BuildingClass::CrLfinfCdlH4_7
    }
}

/// Compact in-memory batch assessment for Python array interoperability.
#[allow(clippy::too_many_arguments)]
pub fn assess_building_stock_arrays(
    lons: &[f64],
    lats: &[f64],
    areas_m2: &[f64],
    floors: &[u8],
    heights_m: &[f64],
    typologies: &[&str],
    soft_stories: &[bool],
    vs30s: &[f64],
    cfg: &BatchConfig,
) -> Result<(Vec<u8>, Vec<f32>, BatchAssessmentSummary), String> {
    cfg.logic_tree.validate().map_err(|e| e.to_string())?;
    let n = lons.len();
    if lats.len() != n
        || areas_m2.len() != n
        || floors.len() != n
        || heights_m.len() != n
        || typologies.len() != n
        || soft_stories.len() != n
        || vs30s.len() != n
    {
        return Err(format!(
            "Mismatched input array lengths: expected {n} elements across all building columns"
        ));
    }
    let fault = FiniteFault3D::from_trace(
        &cfg.fault_trace,
        cfg.dip_deg,
        None,
        cfg.rake_deg,
        cfg.ztor_km,
        cfg.width_km,
        cfg.mag,
    );

    let t0 = Instant::now();
    let per_b: Vec<(u8, SingleBuildingEval)> = (0..n)
        .into_par_iter()
        .map(|i| {
            let class = BuildingClass::parse_with_floors(typologies[i], floors[i]);
            let ev = eval_single_building(
                &fault,
                cfg,
                lons[i],
                lats[i],
                areas_m2[i],
                floors[i],
                heights_m[i],
                class,
                soft_stories[i],
                vs30s[i],
            );
            // Dominant discrete grade (0..=4)
            let mut best_k = 0_u8;
            let mut best_p = ev.probs[0];
            for (k, &pk) in ev.probs.iter().enumerate().skip(1) {
                if pk > best_p {
                    best_p = pk;
                    best_k = k as u8;
                }
            }
            (best_k, ev)
        })
        .collect();
    let compute_ms = t0.elapsed().as_secs_f64() * 1000.0;

    let mut grades = Vec::with_capacity(n);
    let mut coll = Vec::with_capacity(n);
    let mut sum_pga = 0.0_f64;
    let mut max_pga = 0.0_f64;
    let mut sum_ds = [0.0_f64; 5];
    let mut heavy_plus = 0.0_f64;
    let mut sum_sev = [0.0_f64; 4];
    let mut disp_p = 0.0_f64;
    let mut disp_h = 0.0_f64;
    let mut loss_usd = 0.0_f64;
    let mut deb_m3 = 0.0_f64;
    let mut deb_ton = 0.0_f64;
    let mut max_runout = 0.0_f64;
    let mut extrap_warns = 0_u64;
    let mut coll_p16 = 0.0_f64;
    let mut coll_p84 = 0.0_f64;
    let mut fatal_p16 = 0.0_f64;
    let mut fatal_p84 = 0.0_f64;
    let mut loss_p16 = 0.0_f64;
    let mut loss_p84 = 0.0_f64;

    for (g, ev) in per_b {
        grades.push(g);
        coll.push(ev.probs[4] as f32);
        sum_pga += ev.pga_g;
        if ev.pga_g > max_pga {
            max_pga = ev.pga_g;
        }
        for (dst, &src) in sum_ds.iter_mut().zip(&ev.probs) {
            *dst += src;
        }
        heavy_plus += ev.probs[3] + ev.probs[4];
        for (dst, &src) in sum_sev.iter_mut().zip(&ev.sev) {
            *dst += src;
        }
        disp_p += ev.disp_pers;
        disp_h += ev.disp_hh;
        loss_usd += ev.loss_usd;
        deb_m3 += ev.deb_m3;
        deb_ton += ev.deb_ton;
        if ev.runout > max_runout {
            max_runout = ev.runout;
        }
        if ev.extrap_warn {
            extrap_warns += 1;
        }
        coll_p16 += ev.coll_p16;
        coll_p84 += ev.coll_p84;
        fatal_p16 += ev.fatal_p16;
        fatal_p84 += ev.fatal_p84;
        loss_p16 += ev.loss_p16;
        loss_p84 += ev.loss_p84;
    }

    let summary = BatchAssessmentSummary {
        region_label: "in_memory".to_string(),
        building_count: n,
        fast_mode: cfg.fast_mode,
        load_ms: 0.0,
        compute_ms,
        write_ms: 0.0,
        total_ms: compute_ms,
        mean_pga_g: sum_pga / (n.max(1) as f64),
        max_pga_g: max_pga,
        expected_ds_counts: sum_ds,
        collapse_expected_count: sum_ds[4],
        heavy_or_collapse_count: heavy_plus,
        sev1_casualties: sum_sev[0],
        sev2_casualties: sum_sev[1],
        sev3_casualties: sum_sev[2],
        fatalities_expected: sum_sev[3],
        displaced_persons: disp_p,
        displaced_households: disp_h,
        economic_loss_usd: loss_usd,
        economic_loss_try: loss_usd * cfg.try_per_usd,
        debris_volume_m3: deb_m3,
        debris_weight_ton: deb_ton,
        max_debris_runout_m: max_runout,
        extrapolation_warnings: extrap_warns,
        h3_res8_cells: 0,
        collapse_p16: coll_p16.min(sum_ds[4]),
        collapse_p50: sum_ds[4],
        collapse_p84: coll_p84.max(sum_ds[4]),
        fatalities_p16: fatal_p16.min(sum_sev[3]),
        fatalities_p50: sum_sev[3],
        fatalities_p84: fatal_p84.max(sum_sev[3]),
        loss_usd_p16: loss_p16.min(loss_usd),
        loss_usd_p50: loss_usd,
        loss_usd_p84: loss_p84.max(loss_usd),
        landslide_exposed_buildings: 0,
        max_newmark_dn_cm: 0.0,
    };
    Ok((grades, coll, summary))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    #[test]
    fn test_all_14_classes_monotonic_and_probability_sum() {
        let im_grid = [0.05, 0.15, 0.30, 0.60, 1.00, 1.80, 3.00];
        for cls in BuildingClass::ALL {
            for soft in [false, true] {
                let mut prev = [0.0_f64; 4];
                for &im in &im_grid {
                    let (exc, probs) = evaluate_damage_probs_sa(cls, im, soft);
                    let sum: f64 = probs.iter().sum();
                    assert!((sum - 1.0).abs() < 1e-9, "sum={sum} for {:?}", cls);
                    assert!(probs.iter().all(|&p| (0.0..=1.0).contains(&p)));
                    // Strict exceedance order e1 >= e2 >= e3 >= e4
                    assert!(exc[0] >= exc[1] && exc[1] >= exc[2] && exc[2] >= exc[3]);
                    // Monotonic wrt IM
                    for k in 0..4 {
                        assert!(exc[k] + 1e-12 >= prev[k]);
                    }
                    prev = exc;
                }
            }
        }
    }

    #[test]
    fn test_csm_convergence_all_14_classes() {
        for cls in BuildingClass::ALL {
            for (sds, sd1) in [(0.3, 0.15), (0.9, 0.45), (1.6, 0.85)] {
                let (sd, sa) = solve_csm_performance_point(cls, sds, sd1);
                assert!(sd.is_finite() && sd > 0.0);
                assert!(sa.is_finite() && sa > 0.0);
            }
        }
    }

    #[test]
    fn test_liquefaction_and_insar_preserve_simplex() {
        let (exc, base) = evaluate_damage_probs_sa(BuildingClass::CrLfinfCdlH4_7, 0.45, true);
        let (_, fused) = fuse_liquefaction_hazard(exc, 24.0, 0.50);
        assert!((fused.iter().sum::<f64>() - 1.0).abs() < 1e-9);
        assert!(fused[3] + fused[4] >= base[3] + base[4]);

        let upd = bayesian_insar_update(fused, 0.85, 0.75);
        assert!((upd.iter().sum::<f64>() - 1.0).abs() < 1e-9);
        assert!(upd[4] > fused[4]);
    }

    #[test]
    fn test_prod_antakya_parquet_assessment_smoke() {
        let antakya_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..")
            .join("data")
            .join("prod")
            .join("antakya_buildings.parquet");
        if !antakya_path.exists() {
            return;
        }
        let cfg = BatchConfig {
            mag: 7.8,
            rake_deg: 0.0,
            dip_deg: 82.0,
            ztor_km: 0.0,
            hypo_depth_km: 10.0,
            width_km: 18.0,
            fault_trace: vec![
                GeoCoord::new(36.05, 36.12),
                GeoCoord::new(36.22, 36.18),
                GeoCoord::new(36.38, 36.24),
            ],
            fast_mode: false,
            occupancy: OccupancyScenario::Night,
            ..Default::default()
        };
        let (sum, cells) =
            assess_building_stock_parquet(&antakya_path, None, &cfg, "antakya").unwrap();
        assert_eq!(sum.building_count, 127_494);
        assert!(sum.collapse_expected_count > 5_000.0);
        assert!(sum.fatalities_expected > 1_000.0);
        assert!(sum.collapse_p16 <= sum.collapse_p50 && sum.collapse_p50 <= sum.collapse_p84);
        assert!(!cells.is_empty());
        eprintln!(
            "Antakya Full 7-GMPE ({} bldgs): load={:.1}ms, compute={:.1}ms, collapse={:.0}, fatalities={:.0}",
            sum.building_count, sum.load_ms, sum.compute_ms, sum.collapse_expected_count, sum.fatalities_expected
        );
    }

    #[test]
    fn test_directivity_topo_and_epistemic_bands() {
        let base = BatchConfig {
            mag: 7.5,
            fault_trace: vec![GeoCoord::new(36.15, 36.12), GeoCoord::new(36.25, 36.20)],
            fast_mode: false,
            ..Default::default()
        };
        let boosted = BatchConfig {
            enable_directivity: true,
            topo_st: 1.25,
            kriging_pga_multiplier: 1.10,
            lpi_default: 18.0,
            ..base.clone()
        };
        let lons = [36.16; 4];
        let lats = [36.20; 4];
        let areas = [220.0; 4];
        let floors = [6_u8; 4];
        let heights = [18.0; 4];
        let types = ["CR_LFINF_CDL_H4-7"; 4];
        let soft = [true; 4];
        let vs30 = [220.0; 4];

        let (_, _, s_base) = assess_building_stock_arrays(
            &lons, &lats, &areas, &floors, &heights, &types, &soft, &vs30, &base,
        )
        .unwrap();
        let (_, _, s_boost) = assess_building_stock_arrays(
            &lons, &lats, &areas, &floors, &heights, &types, &soft, &vs30, &boosted,
        )
        .unwrap();

        assert!(s_boost.max_pga_g > s_base.max_pga_g);
        assert!(s_boost.collapse_p16 <= s_boost.collapse_p50);
        assert!(s_boost.collapse_p50 <= s_boost.collapse_p84);
        assert!(s_boost.fatalities_p16 <= s_boost.fatalities_p50);
        assert!(s_boost.loss_usd_p50 <= s_boost.loss_usd_p84);
    }

    #[test]
    fn test_aftershock_markov_monotonic_and_simplex() {
        let prior = [0.40, 0.25, 0.20, 0.10, 0.05];
        let (post, mat) =
            evaluate_aftershock_transition(BuildingClass::CrLfinfCdlH4_7, prior, 0.42, false);
        assert!((post.iter().sum::<f64>() - 1.0).abs() < 1e-9);
        // Upper-triangular matrix + stochastic rows
        for (i, row) in mat.iter().enumerate() {
            assert!((row.iter().sum::<f64>() - 1.0).abs() < 1e-9);
            for &val in row.iter().take(i) {
                assert_eq!(val, 0.0);
            }
        }
        // Cumulative exceedance never decreases after aftershock
        let mut prior_cum = 0.0;
        let mut post_cum = 0.0;
        for k in (1..5).rev() {
            prior_cum += prior[k];
            post_cum += post[k];
            assert!(post_cum + 1e-12 >= prior_cum);
        }
        assert!(post[4] > prior[4]);
    }

    #[test]
    fn test_jibson_2007_newmark_landslide_and_basin_amp() {
        // Flat ground produces zero landslide displacement
        let (dn_flat, p_flat) = jibson_2007_newmark_displacement_cm(0.85, 4.0, 260.0, 7.5);
        assert_eq!(dn_flat, 0.0);
        assert_eq!(p_flat, 0.0);

        // Steep weak slope under strong shaking yields substantial Newmark displacement
        let (dn_steep, p_steep) = jibson_2007_newmark_displacement_cm(0.85, 32.0, 240.0, 7.5);
        assert!(
            dn_steep > 5.0,
            "expected steep-slope Dn > 5 cm, got {dn_steep}"
        );
        assert!(p_steep > 0.0 && p_steep <= 0.88);

        // Stronger shaking monotonically increases Dn
        let (dn_higher, _) = jibson_2007_newmark_displacement_cm(1.20, 32.0, 240.0, 7.5);
        assert!(dn_higher > dn_steep);

        // Basin amplification raises long-period spectral demand for soft alluvial sites
        let base = BatchConfig {
            mag: 7.5,
            fault_trace: vec![GeoCoord::new(36.15, 36.12), GeoCoord::new(36.25, 36.20)],
            fast_mode: false,
            enable_basin_amp: false,
            ..Default::default()
        };
        let basin = BatchConfig {
            enable_basin_amp: true,
            z1pt0_m: Some(750.0),
            ..base.clone()
        };
        let (_, _, s0) = assess_building_stock_arrays(
            &[36.16],
            &[36.20],
            &[250.0],
            &[9],
            &[29.0],
            &["CR_LFINF_CDL_H8+"],
            &[false],
            &[210.0],
            &base,
        )
        .unwrap();
        let (_, _, s1) = assess_building_stock_arrays(
            &[36.16],
            &[36.20],
            &[250.0],
            &[9],
            &[29.0],
            &["CR_LFINF_CDL_H8+"],
            &[false],
            &[210.0],
            &basin,
        )
        .unwrap();
        assert!(
            s1.collapse_expected_count >= s0.collapse_expected_count,
            "deep basin Z1.0=750m should not reduce tall-building collapse risk"
        );
    }
}
