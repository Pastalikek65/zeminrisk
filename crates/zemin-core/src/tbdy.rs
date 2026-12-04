//! Türkiye Bina Deprem Yönetmeliği (TBDY-2018) Design Spectrum & Site Classification Engine.
//!
//! Implements full TBDY-2018 Table 2.1 (Fs for Ss in [0.25..1.50]), Table 2.2 (F1 for S1 in
//! [0.10..0.60], including ZE F1=2.0 at S1=0.60), §16.5 ZF flagging, and Eq. (2.4) Ra(T)
//! with overstrength factor D.

use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum TbdySiteClass {
    ZA,
    ZB,
    ZC,
    ZD,
    ZE,
    ZF,
}

impl TbdySiteClass {
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::ZA => "ZA",
            Self::ZB => "ZB",
            Self::ZC => "ZC",
            Self::ZD => "ZD",
            Self::ZE => "ZE",
            Self::ZF => "ZF",
        }
    }

    pub fn from_vs30_and_hazard(
        vs30_ms: f64,
        lpi: f64,
        organic_or_soft_clay: bool,
    ) -> (Self, bool) {
        if vs30_ms < 180.0 && (lpi > 15.0 || organic_or_soft_clay) {
            return (Self::ZF, true);
        }
        let sc = if vs30_ms > 1500.0 {
            Self::ZA
        } else if vs30_ms > 760.0 {
            Self::ZB
        } else if vs30_ms > 360.0 {
            Self::ZC
        } else if vs30_ms >= 180.0 {
            Self::ZD
        } else {
            Self::ZE
        };
        (sc, false)
    }
}

const SS_BREAKS: [f64; 6] = [0.25, 0.50, 0.75, 1.00, 1.25, 1.50];
const S1_BREAKS: [f64; 6] = [0.10, 0.20, 0.30, 0.40, 0.50, 0.60];

const FS_TABLE: [[f64; 6]; 5] = [
    [0.8, 0.8, 0.8, 0.8, 0.8, 0.8], // ZA
    [0.9, 0.9, 0.9, 0.9, 0.9, 0.9], // ZB
    [1.3, 1.3, 1.2, 1.2, 1.2, 1.2], // ZC
    [1.6, 1.4, 1.2, 1.1, 1.0, 1.0], // ZD
    [2.4, 1.7, 1.3, 1.1, 0.9, 0.8], // ZE
];

const F1_TABLE: [[f64; 6]; 5] = [
    [0.8, 0.8, 0.8, 0.8, 0.8, 0.8], // ZA
    [0.8, 0.8, 0.8, 0.8, 0.8, 0.8], // ZB
    [1.5, 1.5, 1.5, 1.5, 1.5, 1.4], // ZC
    [2.4, 2.2, 2.0, 1.9, 1.8, 1.7], // ZD
    [4.2, 3.3, 2.8, 2.4, 2.2, 2.0], // ZE
];

#[inline]
fn interp_table(x: f64, xs: &[f64; 6], ys: &[f64; 6]) -> f64 {
    if !x.is_finite() || x <= xs[0] {
        return ys[0];
    }
    if x >= xs[5] {
        return ys[5];
    }
    for i in 0..5 {
        if x <= xs[i + 1] {
            let t = (x - xs[i]) / (xs[i + 1] - xs[i]);
            return ys[i] + t * (ys[i + 1] - ys[i]);
        }
    }
    ys[5]
}

/// Exact TBDY-2018 Table 2.1 (Fs) and Table 2.2 (F1). For ZF (§16.5), returns ZE screening bound
/// alongside `requires_site_specific = true`.
#[inline]
pub fn site_coefficients(site_class: TbdySiteClass, ss: f64, s1: f64) -> (f64, f64, bool) {
    let (idx, req_ss) = match site_class {
        TbdySiteClass::ZA => (0, false),
        TbdySiteClass::ZB => (1, false),
        TbdySiteClass::ZC => (2, false),
        TbdySiteClass::ZD => (3, false),
        TbdySiteClass::ZE => (4, false),
        TbdySiteClass::ZF => (4, true),
    };
    let fs = interp_table(ss, &SS_BREAKS, &FS_TABLE[idx]);
    let f1 = interp_table(s1, &S1_BREAKS, &F1_TABLE[idx]);
    (fs, f1, req_ss)
}

#[inline]
pub fn design_elastic_sa(t: f64, sds: f64, sd1: f64) -> f64 {
    let sds_safe = sds.max(1e-4);
    let sd1_safe = sd1.max(1e-4);
    let ta = 0.2 * sd1_safe / sds_safe;
    let tb = sd1_safe / sds_safe;
    let tl = 6.0;
    if t < ta {
        (0.4 + 0.6 * (t / ta.max(1e-6))) * sds_safe
    } else if t <= tb {
        sds_safe
    } else if t <= tl {
        sd1_safe / t.max(1e-6)
    } else {
        (sd1_safe * tl) / (t * t).max(1e-6)
    }
}

/// TBDY-2018 Eq. (2.4) response reduction factor Ra(T) using overstrength D.
#[inline]
pub fn reduction_factor_ra(t: f64, tb: f64, r: f64, i: f64, d: f64) -> f64 {
    let r_eff = r / i.max(0.1);
    if t > tb || tb <= 0.0 {
        return r_eff.max(1.0);
    }
    let d_eff = d.clamp(1.0, r_eff.max(1.0));
    (d_eff + (r_eff - d_eff) * (t / tb)).max(1.0)
}

/// Estimate building fundamental period `T1 = Ct * H_N^(3/4)` (TBDY-2018 §4.7.3).
#[inline]
pub fn fundamental_period_sec(height_m: f64, floors: u8, ct: f64) -> f64 {
    let h = if height_m.is_finite() && height_m > 0.0 {
        height_m
    } else {
        (floors.max(1) as f64) * 3.0
    };
    (ct * h.powf(0.75)).clamp(0.05, 4.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_tbdy2018_exact_table_21_22_breakpoints() {
        let (fs, f1, req) = site_coefficients(TbdySiteClass::ZE, 1.50, 0.60);
        assert!(!req);
        assert!((fs - 0.8).abs() < 1e-9);
        assert!((f1 - 2.0).abs() < 1e-9);

        let (fs_zd, f1_zd, _) = site_coefficients(TbdySiteClass::ZD, 0.75, 0.30);
        assert!((fs_zd - 1.2).abs() < 1e-9);
        assert!((f1_zd - 2.0).abs() < 1e-9);

        let (fs_zf, f1_zf, req_zf) = site_coefficients(TbdySiteClass::ZF, 0.25, 0.10);
        assert!(req_zf);
        assert!((fs_zf - 2.4).abs() < 1e-9);
        assert!((f1_zf - 4.2).abs() < 1e-9);
    }
}
