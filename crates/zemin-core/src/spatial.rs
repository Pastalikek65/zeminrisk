//! Spatial geometries, 3D dipping planar finite-fault distances (Kaklamanos 2011),
//! Spudich & Chiou (2015) GC2 generalized coordinates, and Shahi & Baker (2014) Errata
//! directivity & pulse indicators.

use serde::{Deserialize, Serialize};

/// Earth radius in kilometers (WGS-84 mean radius, matches OpenQuake 6371.0088 / 6371.007)
pub const EARTH_RADIUS_KM: f64 = 6371.0071809;

/// Geographic coordinate in decimal degrees.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct GeoCoord {
    pub lat: f64,
    pub lon: f64,
}

impl GeoCoord {
    #[inline]
    pub const fn new(lat: f64, lon: f64) -> Self {
        Self { lat, lon }
    }

    /// Convert geodetic (lat, lon, depth_km) to spherical Earth-Centered Earth-Fixed (km).
    #[inline]
    pub fn to_ecef_km(&self, depth_km: f64) -> [f64; 3] {
        let r = (EARTH_RADIUS_KM - depth_km).max(1.0);
        let lat_r = self.lat.to_radians();
        let lon_r = self.lon.to_radians();
        let cos_lat = lat_r.cos();
        [
            r * cos_lat * lon_r.cos(),
            r * cos_lat * lon_r.sin(),
            r * lat_r.sin(),
        ]
    }

    /// Calculate great-circle distance to another coordinate using the Haversine formula.
    /// Returns distance in kilometers.
    #[inline]
    pub fn distance_haversine_km(&self, other: &GeoCoord) -> f64 {
        if self.lat.is_nan() || self.lon.is_nan() || other.lat.is_nan() || other.lon.is_nan() {
            return 0.0;
        }
        let lat1_rad = self.lat.to_radians();
        let lat2_rad = other.lat.to_radians();
        let dlat = (other.lat - self.lat).to_radians();
        let dlon = (other.lon - self.lon).to_radians();

        let a = (dlat / 2.0).sin().powi(2)
            + lat1_rad.cos() * lat2_rad.cos() * (dlon / 2.0).sin().powi(2);
        let a_clamped = a.clamp(0.0, 1.0);
        let c = 2.0 * a_clamped.sqrt().atan2((1.0 - a_clamped).sqrt());

        (EARTH_RADIUS_KM * c).max(0.0)
    }

    /// Computes hypocentral distance (R_hypo) in kilometers given source depth (km).
    #[inline]
    pub fn hypocentral_distance_km(&self, other: &GeoCoord, depth_km: f64) -> f64 {
        let repi = self.distance_haversine_km(other);
        let depth = if depth_km.is_finite() {
            depth_km.abs()
        } else {
            0.0
        };
        (repi.powi(2) + depth.powi(2)).sqrt()
    }
}

#[inline]
fn dot3(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[inline]
fn sub3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

#[inline]
fn add3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}

#[inline]
fn scale3(a: [f64; 3], s: f64) -> [f64; 3] {
    [a[0] * s, a[1] * s, a[2] * s]
}

#[inline]
fn norm3(a: [f64; 3]) -> f64 {
    dot3(a, a).sqrt()
}

/// Convert ECEF delta vector into local ENU (East, North, Up) in km at `origin`.
#[inline]
fn ecef_to_local_enu_km(p: &GeoCoord, depth_km: f64, origin: &GeoCoord) -> [f64; 3] {
    let orig_ecef = origin.to_ecef_km(0.0);
    let p_ecef = p.to_ecef_km(depth_km);
    let d = sub3(p_ecef, orig_ecef);

    let lat_r = origin.lat.to_radians();
    let lon_r = origin.lon.to_radians();
    let sin_lat = lat_r.sin();
    let cos_lat = lat_r.cos();
    let sin_lon = lon_r.sin();
    let cos_lon = lon_r.cos();

    let east = -sin_lon * d[0] + cos_lon * d[1];
    let north = -sin_lat * cos_lon * d[0] - sin_lat * sin_lon * d[1] + cos_lat * d[2];
    let up = cos_lat * cos_lon * d[0] + cos_lat * sin_lon * d[1] + sin_lat * d[2];
    [east, north, up]
}

/// Computes the perpendicular or closest distance (km) from a site to a geodetic line segment.
pub fn distance_point_to_geodetic_segment_km(p: &GeoCoord, a: &GeoCoord, b: &GeoCoord) -> f64 {
    let mean_lat = ((a.lat + b.lat + p.lat) / 3.0).to_radians();
    let kx = 111.3195 * mean_lat.cos();
    let ky = 110.5743;

    // Local coordinates in km relative to P
    let ax = (a.lon - p.lon) * kx;
    let ay = (a.lat - p.lat) * ky;
    let bx = (b.lon - p.lon) * kx;
    let by = (b.lat - p.lat) * ky;

    let vx = bx - ax;
    let vy = by - ay;
    let seg_len_sq = vx * vx + vy * vy;

    if seg_len_sq <= 1e-9 {
        return (ax * ax + ay * ay).sqrt();
    }

    // Projection scalar t of P(0,0) onto segment A->B
    let t = ((-ax * vx - ay * vy) / seg_len_sq).clamp(0.0, 1.0);
    let cx = ax + t * vx;
    let cy = ay + t * vy;

    (cx * cx + cy * cy).sqrt()
}

/// Kaklamanos et al. (2011) 3D finite-fault distance vector at a site.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct FaultDistances3D {
    pub r_jb_km: f64,
    pub r_rup_km: f64,
    pub r_x_km: f64,
    pub r_y0_km: f64,
    pub hanging_wall: bool,
}

/// Wells & Coppersmith (1994) subsurface rupture width scaling (km) fallback.
#[inline]
pub fn wells_coppersmith_width_km(mw: f64) -> f64 {
    10.0_f64
        .powf(0.32 * mw.clamp(4.0, 9.0) - 1.01)
        .clamp(1.0, 45.0)
}

/// A single dipping planar fault segment in local ENU coordinates relative to fault origin.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlanarFaultSegment3D {
    pub start: GeoCoord,
    pub end: GeoCoord,
    pub dip_deg: f64,
    pub dip_dir_deg: Option<f64>,
    pub rake_deg: f64,
    pub ztor_km: f64,
    pub width_km: f64,
    // Precomputed local ENU geometry anchored at `origin`
    origin: GeoCoord,
    a_surf_xy: [f64; 2],
    b_surf_xy: [f64; 2],
    a_top_3d: [f64; 3],
    u_strike: [f64; 3],
    u_perp_horiz: [f64; 3],
    u_downdip: [f64; 3],
    seg_len_km: f64,
    horiz_top_offset_km: f64,
    horiz_proj_width_km: f64,
    bbox_min_lon: f64,
    bbox_max_lon: f64,
    bbox_min_lat: f64,
    bbox_max_lat: f64,
}

impl PlanarFaultSegment3D {
    #[allow(clippy::too_many_arguments)]
    pub fn new(
        start: GeoCoord,
        end: GeoCoord,
        dip_deg: f64,
        dip_dir_deg: Option<f64>,
        rake_deg: f64,
        ztor_km: f64,
        width_km: f64,
        mw_for_fallback: f64,
    ) -> Self {
        let origin = GeoCoord::new((start.lat + end.lat) * 0.5, (start.lon + end.lon) * 0.5);
        Self::with_origin(
            start,
            end,
            dip_deg,
            dip_dir_deg,
            rake_deg,
            ztor_km,
            width_km,
            mw_for_fallback,
            origin,
        )
    }

    #[allow(clippy::too_many_arguments)]
    pub fn with_origin(
        start: GeoCoord,
        end: GeoCoord,
        dip_deg: f64,
        dip_dir_deg: Option<f64>,
        rake_deg: f64,
        ztor_km: f64,
        width_km: f64,
        mw_for_fallback: f64,
        origin: GeoCoord,
    ) -> Self {
        let dip_clamped = if dip_deg.is_finite() {
            dip_deg.clamp(5.0, 90.0)
        } else {
            90.0
        };
        let ztor = if ztor_km.is_finite() {
            ztor_km.max(0.0)
        } else {
            0.0
        };
        let w = if width_km.is_finite() && width_km > 0.0 {
            width_km
        } else {
            wells_coppersmith_width_km(mw_for_fallback)
        };

        let a_s = ecef_to_local_enu_km(&start, 0.0, &origin);
        let b_s = ecef_to_local_enu_km(&end, 0.0, &origin);
        let dx = b_s[0] - a_s[0];
        let dy = b_s[1] - a_s[1];
        let seg_len_km = (dx * dx + dy * dy).sqrt().max(1e-6);
        let u_strike = [dx / seg_len_km, dy / seg_len_km, 0.0];

        // Right-hand rule default: dip direction is strike azimuth + 90 deg clockwise -> (u_s.y, -u_s.x, 0)
        let u_right = [u_strike[1], -u_strike[0], 0.0];
        let mut u_perp_horiz = if let Some(dd) = dip_dir_deg {
            let az = dd.to_radians();
            let cand = [az.sin(), az.cos(), 0.0];
            if dot3(cand, u_right).abs() > 1e-6 {
                cand
            } else {
                u_right
            }
        } else {
            u_right
        };
        // Ensure orthogonality in XY plane
        let along = u_perp_horiz[0] * u_strike[0] + u_perp_horiz[1] * u_strike[1];
        u_perp_horiz[0] -= along * u_strike[0];
        u_perp_horiz[1] -= along * u_strike[1];
        let pnorm = (u_perp_horiz[0].powi(2) + u_perp_horiz[1].powi(2))
            .sqrt()
            .max(1e-9);
        u_perp_horiz[0] /= pnorm;
        u_perp_horiz[1] /= pnorm;
        u_perp_horiz[2] = 0.0;

        // Vertical fault guard: avoid cot(90°) division completely
        let is_vertical = (dip_clamped - 90.0).abs() < 1e-5;
        let dip_rad = dip_clamped.to_radians();
        let (cos_dip, sin_dip, horiz_top_offset_km) = if is_vertical {
            (0.0, 1.0, 0.0)
        } else {
            let c = dip_rad.cos();
            let s = dip_rad.sin();
            (c, s, ztor * (c / s))
        };

        let u_downdip = [
            cos_dip * u_perp_horiz[0],
            cos_dip * u_perp_horiz[1],
            -sin_dip,
        ];
        // Top-of-rupture lies down-dip along plane by ztor / sin(dip) -> horizontal shift horiz_top_offset_km
        let a_top_3d = [
            a_s[0] + horiz_top_offset_km * u_perp_horiz[0],
            a_s[1] + horiz_top_offset_km * u_perp_horiz[1],
            -ztor,
        ];
        let horiz_proj_width_km = w * cos_dip;

        let deg_margin = (horiz_top_offset_km + horiz_proj_width_km) / 80.0 + 0.02;
        Self {
            start,
            end,
            dip_deg: dip_clamped,
            dip_dir_deg,
            rake_deg,
            ztor_km: ztor,
            width_km: w,
            origin,
            a_surf_xy: [a_s[0], a_s[1]],
            b_surf_xy: [b_s[0], b_s[1]],
            a_top_3d,
            u_strike,
            u_perp_horiz,
            u_downdip,
            seg_len_km,
            horiz_top_offset_km,
            horiz_proj_width_km,
            bbox_min_lon: start.lon.min(end.lon) - deg_margin,
            bbox_max_lon: start.lon.max(end.lon) + deg_margin,
            bbox_min_lat: start.lat.min(end.lat) - deg_margin,
            bbox_max_lat: start.lat.max(end.lat) + deg_margin,
        }
    }

    #[inline]
    pub fn bbox_min_distance_deg(&self, site: &GeoCoord) -> f64 {
        let dlon = if site.lon < self.bbox_min_lon {
            self.bbox_min_lon - site.lon
        } else if site.lon > self.bbox_max_lon {
            site.lon - self.bbox_max_lon
        } else {
            0.0
        };
        let dlat = if site.lat < self.bbox_min_lat {
            self.bbox_min_lat - site.lat
        } else if site.lat > self.bbox_max_lat {
            site.lat - self.bbox_max_lat
        } else {
            0.0
        };
        (dlon * dlon + dlat * dlat).sqrt()
    }

    /// Exact analytical 3D planar distances {r_jb, r_rup, r_x, r_y0, hanging_wall}.
    pub fn distances(&self, site: &GeoCoord) -> FaultDistances3D {
        let p_raw = ecef_to_local_enu_km(site, 0.0, &self.origin);
        // Keep ground-surface depth strictly at datum z = 0.0 so Earth sphere drop (-d^2/2R)
        // does not artificially shrink shallow vertical distance (p.z - (-ztor)) off-origin.
        let p = [p_raw[0], p_raw[1], 0.0];
        let rel = sub3(p, self.a_top_3d);

        // Projection onto plane basis (u_strike, u_downdip)
        let s_coord = dot3(rel, self.u_strike);
        let d_coord = dot3(rel, self.u_downdip);
        let s_clamped = s_coord.clamp(0.0, self.seg_len_km);
        let d_clamped = d_coord.clamp(0.0, self.width_km);

        let closest_3d = add3(
            self.a_top_3d,
            add3(
                scale3(self.u_strike, s_clamped),
                scale3(self.u_downdip, d_clamped),
            ),
        );
        let r_rup_km = norm3(sub3(p, closest_3d));

        // Surface projection rectangle on z = 0:
        // top edge offset is `a_top_3d.xy`; down-dip projection extends `[0, horiz_proj_width_km]` along `u_perp_horiz`
        let rx_km = rel[0] * self.u_perp_horiz[0] + rel[1] * self.u_perp_horiz[1];
        let jb_perp_clamped = rx_km.clamp(0.0, self.horiz_proj_width_km);
        let closest_jb_xy = [
            self.a_top_3d[0]
                + s_clamped * self.u_strike[0]
                + jb_perp_clamped * self.u_perp_horiz[0],
            self.a_top_3d[1]
                + s_clamped * self.u_strike[1]
                + jb_perp_clamped * self.u_perp_horiz[1],
        ];
        let r_jb_km =
            ((p[0] - closest_jb_xy[0]).powi(2) + (p[1] - closest_jb_xy[1]).powi(2)).sqrt();

        let r_y0_km = if s_coord < 0.0 {
            -s_coord
        } else if s_coord > self.seg_len_km {
            s_coord - self.seg_len_km
        } else {
            0.0
        };
        let is_vertical = (self.dip_deg - 90.0).abs() < 1e-5;
        let hanging_wall = !is_vertical && rx_km >= 0.0;

        FaultDistances3D {
            r_jb_km,
            r_rup_km,
            r_x_km: rx_km,
            r_y0_km,
            hanging_wall,
        }
    }

    /// Spudich & Chiou (2015) GC2 single-segment analytical coordinates `(t_i, u_i)` and weight `w_i`.
    #[inline]
    fn gc2_local_coords(&self, p_xy: [f64; 2]) -> (f64, f64, f64) {
        let ax = self.a_surf_xy[0];
        let ay = self.a_surf_xy[1];
        let bx = self.b_surf_xy[0];
        let by = self.b_surf_xy[1];
        let dx = p_xy[0] - ax;
        let dy = p_xy[1] - ay;
        let sx = self.u_strike[0];
        let sy = self.u_strike[1];
        let a = self.seg_len_km;

        // Parallel strike distance from start A -> u_loc, normal distance -> t_loc (right-hand = positive)
        let u_loc = dx * sx + dy * sy;
        let t_loc = dx * self.u_perp_horiz[0] + dy * self.u_perp_horiz[1];

        let r1_sq = dx * dx + dy * dy;
        let dbx = p_xy[0] - bx;
        let dby = p_xy[1] - by;
        let r2_sq = dbx * dbx + dby * dby;
        let r1 = r1_sq.sqrt().max(1e-6);
        let r2 = r2_sq.sqrt().max(1e-6);

        // Analytical weight from Spudich & Chiou (2015) Eq. (2):
        // w_i = (1 / |t|) * atan2(|t| * a, u*(u - a) + t^2) when |t| > eps, else 1/r1 - 1/r2 guard
        let w = if t_loc.abs() > 1e-4 {
            let denom = u_loc * (u_loc - a) + t_loc * t_loc;
            (t_loc.abs() * a).atan2(denom) / t_loc.abs()
        } else {
            let d_end = r1.min(r2);
            a / (d_end * d_end + 1.0)
        };
        (t_loc, u_loc, w.max(1e-6))
    }
}

/// Complete 3D multi-segment finite fault with AABB pruning and Spudich & Chiou (2015) GC2 coordinates.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FiniteFault3D {
    pub segments: Vec<PlanarFaultSegment3D>,
    pub cumulative_strike_km: Vec<f64>,
    pub total_length_km: f64,
    pub origin: GeoCoord,
    pub dip_deg: f64,
    pub rake_deg: f64,
    pub ztor_km: f64,
    pub width_km: f64,
}

impl FiniteFault3D {
    pub fn from_trace(
        trace: &[GeoCoord],
        dip_deg: f64,
        dip_dir_deg: Option<f64>,
        rake_deg: f64,
        ztor_km: f64,
        width_km: f64,
        mw: f64,
    ) -> Self {
        let origin = trace
            .first()
            .copied()
            .unwrap_or_else(|| GeoCoord::new(37.0, 37.0));
        let mut segments = Vec::new();
        let mut cumulative_strike_km = Vec::new();
        let mut cum = 0.0;

        for win in trace.windows(2) {
            let seg = PlanarFaultSegment3D::with_origin(
                win[0],
                win[1],
                dip_deg,
                dip_dir_deg,
                rake_deg,
                ztor_km,
                width_km,
                mw,
                origin,
            );
            cumulative_strike_km.push(cum);
            cum += seg.seg_len_km;
            segments.push(seg);
        }

        let eff_width = segments
            .first()
            .map(|s| s.width_km)
            .unwrap_or_else(|| wells_coppersmith_width_km(mw));

        Self {
            segments,
            cumulative_strike_km,
            total_length_km: cum.max(1e-3),
            origin,
            dip_deg: dip_deg.clamp(5.0, 90.0),
            rake_deg,
            ztor_km: ztor_km.max(0.0),
            width_km: eff_width,
        }
    }

    /// Evaluate exact 3D fault distances with segment AABB pruning + Spudich & Chiou (2015) GC2 `r_x`.
    pub fn distances(&self, site: &GeoCoord) -> FaultDistances3D {
        if self.segments.is_empty() {
            let d = site.distance_haversine_km(&self.origin);
            return FaultDistances3D {
                r_jb_km: d,
                r_rup_km: (d * d + self.ztor_km * self.ztor_km).sqrt(),
                r_x_km: d,
                r_y0_km: 0.0,
                hanging_wall: false,
            };
        }

        if self.segments.len() == 1 {
            return self.segments[0].distances(site);
        }

        // Single-pass candidate evaluation with bounding-box distance bound pruning
        let mut best = self.segments[0].distances(site);
        for seg in self.segments.iter().skip(1) {
            // Skip segment only if its padded AABB is clearly much farther than best known R_jb
            let approx_km = seg.bbox_min_distance_deg(site) * 80.0;
            if approx_km > best.r_jb_km + 25.0 {
                continue;
            }
            let d = seg.distances(site);
            if d.r_rup_km < best.r_rup_km
                || (d.r_rup_km == best.r_rup_km && d.r_jb_km < best.r_jb_km)
            {
                best = d;
            }
        }

        // Compute smooth GC2 generalized T (normal) and U (strike) coordinates across connected segments
        let p_enu = ecef_to_local_enu_km(site, 0.0, &self.origin);
        let p_xy = [p_enu[0], p_enu[1]];
        let mut w_sum = 0.0;
        let mut t_num = 0.0;
        let mut u_num = 0.0;
        for (idx, seg) in self.segments.iter().enumerate() {
            let (t_i, u_i, w_i) = seg.gc2_local_coords(p_xy);
            t_num += w_i * t_i;
            u_num += w_i * (self.cumulative_strike_km[idx] + u_i);
            w_sum += w_i;
        }
        let gc2_t = if w_sum > 0.0 {
            t_num / w_sum - self.segments[0].horiz_top_offset_km
        } else {
            best.r_x_km
        };
        let gc2_u = if w_sum > 0.0 { u_num / w_sum } else { 0.0 };
        let r_y0_gc2 = if gc2_u < 0.0 {
            -gc2_u
        } else if gc2_u > self.total_length_km {
            gc2_u - self.total_length_km
        } else {
            0.0
        };
        let is_vertical = (self.dip_deg - 90.0).abs() < 1e-5;
        FaultDistances3D {
            r_jb_km: best.r_jb_km,
            r_rup_km: best.r_rup_km,
            r_x_km: gc2_t,
            r_y0_km: r_y0_gc2,
            hanging_wall: !is_vertical && gc2_t >= 0.0,
        }
    }
}

/// Shahi & Baker (2014, BSSA Errata) Near-Fault Forward Directivity & Pulse Output.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct DirectivityOutput {
    pub p_directivity: f64,
    pub p_pulse: f64,
    pub tp_sec: f64,
    pub max_amplification: f64,
}

impl DirectivityOutput {
    /// Narrow-band spectral amplification multiplier centered around dominant pulse period `Tp`.
    #[inline]
    pub fn amp_at_period(&self, period_sec: f64) -> f64 {
        if self.p_pulse <= 0.35 || period_sec < 0.6 || self.tp_sec <= 0.1 {
            return 1.0;
        }
        let ratio = (period_sec / self.tp_sec).ln();
        let sigma_p = 0.55;
        let bell = (-0.5 * (ratio / sigma_p).powi(2)).exp();
        1.0 + (self.max_amplification - 1.0) * bell
    }
}

/// Evaluate Shahi & Baker (2014 Errata) forward directivity and velocity pulse probabilities.
///
/// Outside `r_rup_km <= 30.0` or `mw >= 5.5`, returns `p_pulse = 0.0` and `amp = 1.0`.
pub fn evaluate_shahi_baker_2014(
    mw: f64,
    r_rup_km: f64,
    s_or_d_km: f64,
    theta_or_phi_deg: f64,
    is_strike_slip: bool,
) -> DirectivityOutput {
    if !mw.is_finite() || !r_rup_km.is_finite() || mw < 5.5 || r_rup_km > 30.0 {
        return DirectivityOutput {
            p_directivity: 0.0,
            p_pulse: 0.0,
            tp_sec: 0.0,
            max_amplification: 1.0,
        };
    }
    let r = r_rup_km.max(0.0);
    let sd = s_or_d_km.max(0.0);
    let ang = theta_or_phi_deg.abs().clamp(0.0, 90.0);

    let (p_dir, p_pulse) = if is_strike_slip {
        // Strike-slip formulation parameterized by (R_rup, s, theta)
        let f_g = (1.0 - ang / 90.0).max(0.0) * (sd.min(40.0) / 25.0).sqrt().min(1.4);
        let z_dir = -(-2.118 + 0.129 * r - 1.85 * f_g);
        let z_pls = -(-0.544 + 0.069 * r - 0.85 * f_g);
        (1.0 / (1.0 + (-z_dir).exp()), 1.0 / (1.0 + (-z_pls).exp()))
    } else {
        // Non-strike-slip (dip-slip/oblique) Errata logistic regression using (R_rup, d, phi_dir)
        let sqrt_d = sd.sqrt().min(8.0);
        let z_dir = -(2.118 + 0.129 * r - 0.895 * sqrt_d + 0.025 * ang);
        let z_pls = -(0.544 + 0.069 * r - 0.259 * sqrt_d + 0.019 * ang);
        (1.0 / (1.0 + (-z_dir).exp()), 1.0 / (1.0 + (-z_pls).exp()))
    };

    let tp_sec = (-5.78 + 1.02 * mw.clamp(5.5, 8.5)).exp();
    let max_amplification = if p_pulse > 0.35 {
        1.0 + 0.55 * ((p_pulse - 0.35) / 0.65).clamp(0.0, 1.0)
    } else {
        1.0
    };

    DirectivityOutput {
        p_directivity: p_dir.clamp(0.0, 1.0),
        p_pulse: p_pulse.clamp(0.0, 1.0),
        tp_sec,
        max_amplification,
    }
}

/// Surface projection of a seismic fault rupture (Point or Polyline trace).
#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum FaultRupture {
    Point(GeoCoord),
    Trace(Vec<GeoCoord>),
}

impl FaultRupture {
    pub fn point(lat: f64, lon: f64) -> Self {
        Self::Point(GeoCoord::new(lat, lon))
    }

    pub fn trace(coords: Vec<GeoCoord>) -> Self {
        if coords.len() <= 1 {
            if let Some(first) = coords.first() {
                Self::Point(*first)
            } else {
                Self::Point(GeoCoord::new(0.0, 0.0))
            }
        } else {
            Self::Trace(coords)
        }
    }

    /// Convert any legacy `FaultRupture` into a full 3D finite fault model.
    pub fn to_finite_3d(
        &self,
        mag: f64,
        depth_km: f64,
        dip_deg: f64,
        rake_deg: f64,
    ) -> FiniteFault3D {
        match self {
            Self::Trace(pts) => {
                let ztor = if mag >= 6.8 {
                    0.0
                } else {
                    (depth_km * 0.5).max(1.0)
                };
                FiniteFault3D::from_trace(
                    pts,
                    dip_deg,
                    None,
                    rake_deg,
                    ztor,
                    wells_coppersmith_width_km(mag),
                    mag,
                )
            }
            Self::Point(epi) => {
                let length_km = 10.0_f64.powf(0.69 * mag - 3.22).clamp(2.0, 120.0);
                let half_km = length_km * 0.5;
                let kx = 111.3195 * epi.lat.to_radians().cos().max(0.2);
                let dlon = half_km / kx;
                let pts = [
                    GeoCoord::new(epi.lat, epi.lon - dlon),
                    GeoCoord::new(epi.lat, epi.lon + dlon),
                ];
                let w = wells_coppersmith_width_km(mag);
                let ztor = (depth_km - 0.5 * w * dip_deg.to_radians().sin()).max(0.0);
                FiniteFault3D::from_trace(&pts, dip_deg, None, rake_deg, ztor, w, mag)
            }
        }
    }

    /// Primary surface rupture trace of the 6 Feb 2023 M7.8 Pazarcik earthquake.
    pub fn east_anatolian_fault_2023() -> Self {
        Self::Trace(vec![
            GeoCoord::new(38.08, 38.28),
            GeoCoord::new(37.82, 37.75),
            GeoCoord::new(37.49, 37.31),
            GeoCoord::new(37.38, 36.85),
            GeoCoord::new(36.95, 36.55),
            GeoCoord::new(36.52, 36.35),
            GeoCoord::new(36.21, 36.16),
            GeoCoord::new(36.08, 35.95),
        ])
    }

    /// Surface rupture trace of the 6 Feb 2023 M7.6 Elbistan / Ekinozu earthquake.
    pub fn cardak_fault_2023() -> Self {
        Self::Trace(vec![
            GeoCoord::new(38.02, 36.60),
            GeoCoord::new(38.05, 36.90),
            GeoCoord::new(38.09, 37.20),
            GeoCoord::new(38.04, 37.60),
            GeoCoord::new(37.98, 37.95),
        ])
    }

    /// Antakya - Samandag / Defne Fault Zone (20 Feb 2023 Mw 6.4 event).
    pub fn defne_fault_2023() -> Self {
        Self::Trace(vec![
            GeoCoord::new(36.18, 36.18),
            GeoCoord::new(36.12, 36.08),
            GeoCoord::new(36.04, 35.96),
        ])
    }

    /// North Anatolian Fault Zone - Sea of Marmara seismic gap.
    pub fn north_anatolian_marmara() -> Self {
        Self::Trace(vec![
            GeoCoord::new(40.73, 29.35),
            GeoCoord::new(40.82, 28.90),
            GeoCoord::new(40.85, 28.32),
            GeoCoord::new(40.78, 27.75),
            GeoCoord::new(40.65, 27.30),
        ])
    }

    /// Coordinate-aware finite-fault rupture selector.
    pub fn select_for_event(mag: f64, epi_lat: f64, epi_lon: f64, use_finite_fault: bool) -> Self {
        let epi = GeoCoord::new(epi_lat, epi_lon);
        if !use_finite_fault {
            return Self::Point(epi);
        }

        let pazarcik = GeoCoord::new(37.288, 37.043);
        let elbistan = GeoCoord::new(38.089, 37.203);
        let marmara = GeoCoord::new(40.850, 28.320);
        let defne = GeoCoord::new(36.084, 36.126);

        if mag >= 7.0 && epi.distance_haversine_km(&elbistan) < 75.0 {
            return Self::cardak_fault_2023();
        }
        if mag >= 7.0 && epi.distance_haversine_km(&pazarcik) < 75.0 {
            return Self::east_anatolian_fault_2023();
        }
        if mag >= 6.8 && epi.distance_haversine_km(&marmara) < 75.0 {
            return Self::north_anatolian_marmara();
        }
        if mag >= 6.2 && epi.distance_haversine_km(&defne) < 45.0 {
            return Self::defne_fault_2023();
        }

        if mag >= 6.8 {
            let length_km = 10.0_f64.powf(0.69 * mag - 3.22).clamp(10.0, 350.0);
            let half_km = length_km / 2.0;
            let strike_rad = 25.0_f64.to_radians();
            let kx = 111.32 * epi_lat.to_radians().cos().max(0.2);
            let ky = 110.57;
            let dlon = (half_km * strike_rad.cos()) / kx;
            let dlat = (half_km * strike_rad.sin()) / ky;
            return Self::Trace(vec![
                GeoCoord::new(epi_lat - dlat, epi_lon - dlon),
                epi,
                GeoCoord::new(epi_lat + dlat, epi_lon + dlon),
            ]);
        }

        Self::Point(epi)
    }

    /// Compute closest Joyner-Boore distance R_jb (km) from a site to the surface rupture projection.
    pub fn distance_rjb_km(&self, site: &GeoCoord) -> f64 {
        match self {
            Self::Point(p) => site.distance_haversine_km(p),
            Self::Trace(pts) => {
                let mut min_dist = f64::INFINITY;
                for window in pts.windows(2) {
                    let d = distance_point_to_geodetic_segment_km(site, &window[0], &window[1]);
                    if d < min_dist {
                        min_dist = d;
                    }
                }
                if min_dist.is_finite() {
                    min_dist
                } else {
                    0.0
                }
            }
        }
    }
}

/// Bounding box defined by min/max latitudes and longitudes.
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
pub struct BoundingBox {
    pub min_lat: f64,
    pub max_lat: f64,
    pub min_lon: f64,
    pub max_lon: f64,
}

impl BoundingBox {
    pub fn new(min_lat: f64, max_lat: f64, min_lon: f64, max_lon: f64) -> Self {
        let min_lat_clean = if min_lat.is_finite() { min_lat } else { -90.0 };
        let max_lat_clean = if max_lat.is_finite() { max_lat } else { 90.0 };
        let min_lon_clean = if min_lon.is_finite() { min_lon } else { -180.0 };
        let max_lon_clean = if max_lon.is_finite() { max_lon } else { 180.0 };

        let (min_lat, max_lat) = if min_lat_clean <= max_lat_clean {
            (min_lat_clean, max_lat_clean)
        } else {
            (max_lat_clean, min_lat_clean)
        };
        let (min_lon, max_lon) = if min_lon_clean <= max_lon_clean {
            (min_lon_clean, max_lon_clean)
        } else {
            (max_lon_clean, min_lon_clean)
        };
        Self {
            min_lat,
            max_lat,
            min_lon,
            max_lon,
        }
    }

    /// Generate an equirectangular grid of points inside this bounding box.
    pub fn generate_grid(&self, nrows: usize, ncols: usize) -> Vec<GeoCoord> {
        if nrows == 0 || ncols == 0 {
            return Vec::new();
        }
        let total = nrows.saturating_mul(ncols);
        let mut grid = Vec::with_capacity(total);
        let lat_step = if nrows > 1 {
            (self.max_lat - self.min_lat) / (nrows - 1) as f64
        } else {
            0.0
        };
        let lon_step = if ncols > 1 {
            (self.max_lon - self.min_lon) / (ncols - 1) as f64
        } else {
            0.0
        };

        for r in 0..nrows {
            let lat = self.min_lat + (r as f64) * lat_step;
            for c in 0..ncols {
                let lon = self.min_lon + (c as f64) * lon_step;
                grid.push(GeoCoord::new(lat, lon));
            }
        }
        grid
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use approx::assert_relative_eq;

    #[test]
    fn test_distance_kahramanmaras_to_antakya() {
        let epicenter = GeoCoord::new(37.174, 37.085);
        let antakya = GeoCoord::new(36.202, 36.160);

        let dist = epicenter.distance_haversine_km(&antakya);
        assert!(dist > 130.0 && dist < 150.0, "Calculated distance: {dist}");

        let rhypo = epicenter.hypocentral_distance_km(&antakya, 10.0);
        assert!(rhypo > dist);
        assert_relative_eq!((dist.powi(2) + 100.0).sqrt(), rhypo, epsilon = 1e-4);
    }

    #[test]
    fn test_grid_generation() {
        let bbox = BoundingBox::new(36.0, 38.0, 35.0, 37.0);
        let grid = bbox.generate_grid(3, 3);
        assert_eq!(grid.len(), 9);
        assert_eq!(grid[0], GeoCoord::new(36.0, 35.0));
        assert_eq!(grid[8], GeoCoord::new(38.0, 37.0));
    }

    #[test]
    fn test_haversine_identical_and_antipodal() {
        let pt = GeoCoord::new(37.0, 37.0);
        assert_eq!(pt.distance_haversine_km(&pt), 0.0);

        let pt1 = GeoCoord::new(0.0, 0.0);
        let pt2 = GeoCoord::new(0.0, 180.0);
        let dist = pt1.distance_haversine_km(&pt2);
        assert!(dist.is_finite());
        assert!((dist - std::f64::consts::PI * EARTH_RADIUS_KM).abs() < 1.0);

        let pt_nan = GeoCoord::new(f64::NAN, 0.0);
        assert_eq!(pt.distance_haversine_km(&pt_nan), 0.0);
    }

    #[test]
    fn test_bounding_box_normalization_and_empty_grid() {
        let bbox = BoundingBox::new(38.0, 36.0, 37.0, 35.0);
        assert_eq!(bbox.min_lat, 36.0);
        assert_eq!(bbox.max_lat, 38.0);
        assert_eq!(bbox.min_lon, 35.0);
        assert_eq!(bbox.max_lon, 37.0);

        assert!(bbox.generate_grid(0, 0).is_empty());
        assert!(bbox.generate_grid(0, 5).is_empty());
        assert!(bbox.generate_grid(5, 0).is_empty());

        let single = bbox.generate_grid(1, 1);
        assert_eq!(single.len(), 1);
        assert_eq!(single[0], GeoCoord::new(36.0, 35.0));
    }

    #[test]
    fn test_east_anatolian_fault_finite_rupture_distance() {
        let rupture = FaultRupture::east_anatolian_fault_2023();
        let antakya = GeoCoord::new(36.202, 36.160);
        let rjb = rupture.distance_rjb_km(&antakya);
        assert!(rjb < 3.0);

        let ankara = GeoCoord::new(39.93, 32.85);
        let rjb_ankara = rupture.distance_rjb_km(&ankara);
        assert!(rjb_ankara > 400.0);
    }

    #[test]
    fn test_marmara_and_elbistan_rupture_selection() {
        let marmara_rupture = FaultRupture::select_for_event(7.5, 40.850, 28.320, true);
        let bakirkoy = GeoCoord::new(40.980, 28.877);
        let antakya = GeoCoord::new(36.202, 36.160);
        assert!(marmara_rupture.distance_rjb_km(&bakirkoy) < 20.0);
        assert!(marmara_rupture.distance_rjb_km(&antakya) > 600.0);

        let elbistan_rupture = FaultRupture::select_for_event(7.6, 38.089, 37.203, true);
        let elbistan_epi = GeoCoord::new(38.089, 37.203);
        assert!(elbistan_rupture.distance_rjb_km(&elbistan_epi) < 2.0);
        assert!(elbistan_rupture.distance_rjb_km(&antakya) > 150.0);
    }

    #[test]
    fn test_openquake_planar_distance_parity_dipping_and_vertical() {
        // Reference values from OpenQuake SimpleFaultSurface.from_fault_data(
        // Line([Point(36.0,36.0), Point(36.2,36.2)]), usd=2.0, lsd=14.0, dip=65.0)
        // Width = (14.0 - 2.0) / sin(65°) = 13.240529 km
        let width_65 = (14.0 - 2.0) / 65.0_f64.to_radians().sin();
        let seg65 = PlanarFaultSegment3D::new(
            GeoCoord::new(36.0, 36.0),
            GeoCoord::new(36.2, 36.2),
            65.0,
            None,
            0.0,
            2.0,
            width_65,
            7.0,
        );
        let sites = [
            GeoCoord::new(36.05, 36.15),
            GeoCoord::new(36.15, 35.95),
            GeoCoord::new(36.10, 36.10),
            GeoCoord::new(36.30, 36.30),
        ];
        // Reference values from OpenQuake SimpleFaultSurface(mesh=0.01 km) + analytical PlanarSurface
        let oq_rrup = [6.344545, 15.028698, 2.201736, 14.453463];
        let oq_rjb = [0.479695, 14.897368, 0.920819, 14.315575];
        let oq_rx = [6.069024, -14.897368, -0.920819, -0.968039];
        let oq_ry0 = [0.0, 0.0, 0.0, 14.284771];

        for (i, s) in sites.iter().enumerate() {
            let d = seg65.distances(s);
            assert!(
                (d.r_rup_km - oq_rrup[i]).abs() < 0.004,
                "Dip65 Rrup[{i}] got={} vs OQ={}",
                d.r_rup_km,
                oq_rrup[i]
            );
            assert!(
                (d.r_jb_km - oq_rjb[i]).abs() < 0.007,
                "Dip65 Rjb[{i}] got={} vs OQ={}",
                d.r_jb_km,
                oq_rjb[i]
            );
            assert!(
                (d.r_x_km - oq_rx[i]).abs() < 1e-4,
                "Dip65 Rx[{i}] got={} vs OQ={}",
                d.r_x_km,
                oq_rx[i]
            );
            assert!(
                (d.r_y0_km - oq_ry0[i]).abs() < 2e-4,
                "Dip65 Ry0[{i}] got={} vs OQ={}",
                d.r_y0_km,
                oq_ry0[i]
            );
            // Footwall / strike-end sites strictly obey analytical Kaklamanos top-edge Pythagorean law
            if d.r_x_km <= 0.0 {
                let pyth = (d.r_jb_km.powi(2) + 2.0_f64.powi(2)).sqrt();
                assert!((d.r_rup_km - pyth).abs() < 1e-9);
            }
        }

        // Exact vertical fault dip = 90.0 deg guard: zero NaN, R_rup = sqrt(R_jb^2 + z_tor^2) everywhere
        let seg90 = PlanarFaultSegment3D::new(
            GeoCoord::new(36.0, 36.0),
            GeoCoord::new(36.2, 36.2),
            90.0,
            None,
            0.0,
            2.0,
            12.0,
            7.0,
        );
        for s in &sites {
            let d90 = seg90.distances(s);
            assert!(d90.r_jb_km.is_finite());
            assert!(d90.r_rup_km.is_finite());
            assert!(d90.r_x_km.is_finite());
            assert!(d90.r_y0_km.is_finite());
            assert!(!d90.hanging_wall);
            let pyth = (d90.r_jb_km.powi(2) + 2.0_f64.powi(2)).sqrt();
            assert!((d90.r_rup_km - pyth).abs() < 1e-9);
        }
        let d_center = seg90.distances(&GeoCoord::new(36.10, 36.10));
        // Great-circle diagonal (36.0,36.0)->(36.2,36.2) shifts from mid-coordinate (36.10,36.10) due to meridian convergence
        assert!(d_center.r_jb_km < 0.02, "d_center = {:?}", d_center);
        assert!(
            (d_center.r_rup_km - 2.0).abs() < 0.01,
            "d_center = {:?}",
            d_center
        );

        // Exact meridian-aligned vertical fault: zero curvature offset at midpoint
        let seg90_ns = PlanarFaultSegment3D::new(
            GeoCoord::new(36.0, 36.10),
            GeoCoord::new(36.2, 36.10),
            90.0,
            None,
            0.0,
            2.0,
            12.0,
            7.0,
        );
        let d_ns = seg90_ns.distances(&GeoCoord::new(36.10, 36.10));
        assert!(d_ns.r_jb_km < 1e-12);
        assert!((d_ns.r_rup_km - 2.0).abs() < 1e-12);
    }

    #[test]
    fn test_shahi_baker_directivity_bounds_and_pulse() {
        let far = evaluate_shahi_baker_2014(7.5, 45.0, 25.0, 5.0, true);
        assert_eq!(far.p_pulse, 0.0);
        assert_eq!(far.amp_at_period(1.5), 1.0);

        let small = evaluate_shahi_baker_2014(5.2, 5.0, 10.0, 5.0, true);
        assert_eq!(small.p_pulse, 0.0);

        let near_eaf = evaluate_shahi_baker_2014(7.8, 3.0, 35.0, 8.0, true);
        assert!(near_eaf.p_pulse > 0.35);
        assert!(near_eaf.tp_sec > 2.0);
        assert!(near_eaf.amp_at_period(near_eaf.tp_sec) > 1.10);
        assert_eq!(near_eaf.amp_at_period(0.2), 1.0);
    }
}
