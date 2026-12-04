//! ZeminRisk Core: High-performance computational engine for seismic risk,
//! ground motion simulation, and spatial analysis.

pub mod fragility;
pub mod gmpe;
pub mod gmpe_models;
pub mod gmpe_tables;
pub mod kriging;
pub mod raster;
pub mod routing;
pub mod spatial;
pub mod tbdy;
pub mod tiles;

pub use gmpe::{
    calculate_ground_motion, calculate_response_spectrum, tbdy_2018_design_spectrum,
    EarthquakeSource, FaultMechanism, GmpeModel, GroundMotionIntensity, ResponseSpectrum,
    SiteCondition, STANDARD_PERIODS,
};
pub use raster::{ShakeMapRaster, ShakeMapStats};
pub use spatial::{BoundingBox, FaultRupture, GeoCoord, EARTH_RADIUS_KM};

#[cfg(feature = "python")]
#[allow(clippy::too_many_arguments, clippy::useless_conversion)]
mod pyo3_bindings {
    use super::*;
    use pyo3::prelude::*;

    fn parse_fault_mechanism(s: &str) -> FaultMechanism {
        match s.to_lowercase().as_str() {
            "normal" => FaultMechanism::Normal,
            "reverse" | "thrust" => FaultMechanism::Reverse,
            _ => FaultMechanism::StrikeSlip,
        }
    }

    fn resolve_rupture(
        mag: f64,
        epi_lat: f64,
        epi_lon: f64,
        use_finite_fault: bool,
        rupture_trace: Option<Vec<(f64, f64)>>,
    ) -> FaultRupture {
        if let Some(pts) = rupture_trace {
            if pts.len() >= 2 {
                let coords = pts
                    .into_iter()
                    .map(|(lon, lat)| GeoCoord::new(lat, lon))
                    .collect();
                return FaultRupture::trace(coords);
            }
        }
        FaultRupture::select_for_event(mag, epi_lat, epi_lon, use_finite_fault)
    }

    #[pyfunction]
    #[pyo3(signature = (mag, depth_km, strike_slip, vs30, r_jb_km, fault_mechanism=None))]
    fn calc_gmpe(
        mag: f64,
        depth_km: f64,
        strike_slip: bool,
        vs30: f64,
        r_jb_km: f64,
        fault_mechanism: Option<&str>,
    ) -> PyResult<String> {
        let mech = match fault_mechanism {
            Some(m) => parse_fault_mechanism(m),
            None => {
                if strike_slip {
                    FaultMechanism::StrikeSlip
                } else {
                    FaultMechanism::Normal
                }
            }
        };
        let src = EarthquakeSource::new(mag, depth_km, mech);
        let site = SiteCondition::new(vs30);
        let res = calculate_ground_motion(&src, &site, r_jb_km, GmpeModel::AkkarBommer2014);

        serde_json::to_string(&res)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (
        mag,
        depth_km,
        epi_lat,
        epi_lon,
        min_lat,
        max_lat,
        min_lon,
        max_lon,
        nrows,
        ncols,
        vs30=360.0,
        use_finite_fault=false,
        fault_mechanism="strike-slip",
        rupture_trace=None,
        site_vs30_grid=None
    ))]
    fn compute_shakemap_geojson(
        mag: f64,
        depth_km: f64,
        epi_lat: f64,
        epi_lon: f64,
        min_lat: f64,
        max_lat: f64,
        min_lon: f64,
        max_lon: f64,
        nrows: usize,
        ncols: usize,
        vs30: f64,
        use_finite_fault: bool,
        fault_mechanism: &str,
        rupture_trace: Option<Vec<(f64, f64)>>,
        site_vs30_grid: Option<Vec<f64>>,
    ) -> PyResult<String> {
        let src = EarthquakeSource::new(mag, depth_km, parse_fault_mechanism(fault_mechanism));
        let bbox = BoundingBox::new(min_lat, max_lat, min_lon, max_lon);
        let rupture = resolve_rupture(mag, epi_lat, epi_lon, use_finite_fault, rupture_trace);

        let raster = ShakeMapRaster::compute_with_vs30_grid(
            &src,
            &rupture,
            &bbox,
            nrows,
            ncols,
            vs30,
            site_vs30_grid.as_deref(),
            GmpeModel::AkkarBommer2014,
        );

        let geojson = raster.to_geojson_features(4.0);
        serde_json::to_string(&geojson)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (
        mag,
        depth_km,
        epi_lat,
        epi_lon,
        min_lat,
        max_lat,
        min_lon,
        max_lon,
        nrows,
        ncols,
        vs30=360.0,
        use_finite_fault=true,
        fault_mechanism="strike-slip",
        rupture_trace=None,
        site_vs30_grid=None
    ))]
    fn compute_shakemap_grid(
        mag: f64,
        depth_km: f64,
        epi_lat: f64,
        epi_lon: f64,
        min_lat: f64,
        max_lat: f64,
        min_lon: f64,
        max_lon: f64,
        nrows: usize,
        ncols: usize,
        vs30: f64,
        use_finite_fault: bool,
        fault_mechanism: &str,
        rupture_trace: Option<Vec<(f64, f64)>>,
        site_vs30_grid: Option<Vec<f64>>,
    ) -> PyResult<(Vec<f64>, Vec<f64>, Vec<f64>)> {
        let src = EarthquakeSource::new(mag, depth_km, parse_fault_mechanism(fault_mechanism));
        let bbox = BoundingBox::new(min_lat, max_lat, min_lon, max_lon);
        let rupture = resolve_rupture(mag, epi_lat, epi_lon, use_finite_fault, rupture_trace);

        let raster = ShakeMapRaster::compute_with_vs30_grid(
            &src,
            &rupture,
            &bbox,
            nrows,
            ncols,
            vs30,
            site_vs30_grid.as_deref(),
            GmpeModel::AkkarBommer2014,
        );

        Ok((
            raster.pga.into_iter().map(f64::from).collect(),
            raster.pgv.into_iter().map(f64::from).collect(),
            raster.mmi.into_iter().map(f64::from).collect(),
        ))
    }

    #[pyfunction]
    #[pyo3(signature = (mag, depth_km, r_jb_km, vs30=360.0, s_ds=1.5, s_d1=0.45))]
    fn calc_response_spectrum(
        mag: f64,
        depth_km: f64,
        r_jb_km: f64,
        vs30: f64,
        s_ds: f64,
        s_d1: f64,
    ) -> PyResult<String> {
        let src = EarthquakeSource::new(mag, depth_km, FaultMechanism::StrikeSlip);
        let site = SiteCondition::new(vs30);
        let spec = calculate_response_spectrum(&src, &site, r_jb_km, s_ds, s_d1);

        serde_json::to_string(&spec)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (target_lons, target_lats, prior_pga, stat_lons, stat_lats, station_residuals, correlation_length_km=35.0, max_neighbors=25, prior_sigma_ln=None, nugget_fraction=None))]
    #[allow(clippy::too_many_arguments)]
    fn assimilate_stations_kriging(
        target_lons: Vec<f64>,
        target_lats: Vec<f64>,
        prior_pga: Vec<f64>,
        stat_lons: Vec<f64>,
        stat_lats: Vec<f64>,
        station_residuals: Vec<f64>,
        correlation_length_km: f64,
        max_neighbors: usize,
        prior_sigma_ln: Option<f64>,
        nugget_fraction: Option<f64>,
    ) -> PyResult<(Vec<f64>, Vec<f64>)> {
        let res = crate::kriging::assimilate_stations_kriging_with_prior(
            &target_lons,
            &target_lats,
            &prior_pga,
            &stat_lons,
            &stat_lats,
            &station_residuals,
            correlation_length_km,
            max_neighbors,
            prior_sigma_ln.unwrap_or(crate::kriging::DEFAULT_PRIOR_SIGMA_LN),
            nugget_fraction.unwrap_or(crate::kriging::DEFAULT_NUGGET_FRACTION),
        );
        Ok((res.pga_conditioned_g, res.uncertainty_sigma))
    }

    fn parse_imt_query(imt: &str) -> PyResult<crate::gmpe_models::ImtQuery> {
        let s = imt.trim();
        let low = s.to_ascii_lowercase();
        if low == "pga" {
            return Ok(crate::gmpe_models::ImtQuery::Pga);
        }
        if low == "pgv" {
            return Ok(crate::gmpe_models::ImtQuery::Pgv);
        }
        let num_str = if low.starts_with("sa(") && low.ends_with(')') {
            &low[3..low.len() - 1]
        } else if let Some(rest) = low.strip_prefix("sa:") {
            rest
        } else if let Some(rest) = low.strip_prefix("sa_") {
            rest
        } else {
            low.as_str()
        };
        let t: f64 = num_str.trim().parse().map_err(|_| {
            pyo3::exceptions::PyValueError::new_err(format!("Unsupported IMT string: '{imt}'"))
        })?;
        if !t.is_finite() || t <= 0.0 {
            return Err(pyo3::exceptions::PyValueError::new_err(format!(
                "SA period must be positive and finite, got {t}"
            )));
        }
        Ok(crate::gmpe_models::ImtQuery::Sa(t))
    }

    fn parse_logic_tree_weights(
        weights: Option<Vec<f64>>,
    ) -> PyResult<crate::gmpe_models::LogicTreeConfig> {
        let cfg = match weights {
            None => crate::gmpe_models::LogicTreeConfig::default(),
            Some(w) => {
                if w.len() != 7 {
                    return Err(pyo3::exceptions::PyValueError::new_err(format!(
                        "InvalidLogicTreeWeights: expected 7 weights, got {}",
                        w.len()
                    )));
                }
                let mut arr = [0.0_f64; 7];
                arr.copy_from_slice(&w);
                crate::gmpe_models::LogicTreeConfig { weights: arr }
            }
        };
        cfg.validate()
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        Ok(cfg)
    }

    #[pyfunction]
    #[pyo3(signature = (
        model_name,
        imt="pga",
        mag=7.0,
        rake_deg=0.0,
        dip_deg=90.0,
        ztor_km=1.0,
        hypo_depth_km=10.0,
        width_km=15.0,
        r_jb_km=10.0,
        r_rup_km=10.1,
        r_x_km=10.0,
        r_y0_km=0.0,
        vs30_ms=400.0,
        vs30_measured=false,
        z1pt0_m=None,
        z2pt5_km=None,
        topo_st=1.0,
        directivity_amp=1.0,
        bssa14_basin_active=false
    ))]
    fn eval_gmpe_model(
        model_name: &str,
        imt: &str,
        mag: f64,
        rake_deg: f64,
        dip_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        r_jb_km: f64,
        r_rup_km: f64,
        r_x_km: f64,
        r_y0_km: f64,
        vs30_ms: f64,
        vs30_measured: bool,
        z1pt0_m: Option<f64>,
        z2pt5_km: Option<f64>,
        topo_st: f64,
        directivity_amp: f64,
        bssa14_basin_active: bool,
    ) -> PyResult<String> {
        let model = crate::gmpe_models::GmpeModelKind::parse(model_name).ok_or_else(|| {
            pyo3::exceptions::PyValueError::new_err(format!("Unknown GMPE model: '{model_name}'"))
        })?;
        let imt_q = parse_imt_query(imt)?;
        let inp = crate::gmpe_models::GmmInputs {
            mag,
            rake_deg,
            dip_deg,
            ztor_km,
            hypo_depth_km,
            width_km,
            r_jb_km,
            r_rup_km,
            r_x_km,
            r_y0_km,
            vs30_ms,
            vs30_measured,
            z1pt0_m,
            z2pt5_km,
            topo_st,
            directivity_amp,
            bssa14_basin_active,
        };
        let ev = crate::gmpe_models::evaluate_gmpe(model, &inp, imt_q);
        serde_json::to_string(&ev)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (
        imt="pga",
        mag=7.0,
        rake_deg=0.0,
        dip_deg=90.0,
        ztor_km=1.0,
        hypo_depth_km=10.0,
        width_km=15.0,
        r_jb_km=10.0,
        r_rup_km=10.1,
        r_x_km=10.0,
        r_y0_km=0.0,
        vs30_ms=400.0,
        weights=None,
        vs30_measured=false,
        z1pt0_m=None,
        z2pt5_km=None,
        topo_st=1.0,
        directivity_amp=1.0,
        bssa14_basin_active=false
    ))]
    fn eval_logic_tree(
        imt: &str,
        mag: f64,
        rake_deg: f64,
        dip_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        r_jb_km: f64,
        r_rup_km: f64,
        r_x_km: f64,
        r_y0_km: f64,
        vs30_ms: f64,
        weights: Option<Vec<f64>>,
        vs30_measured: bool,
        z1pt0_m: Option<f64>,
        z2pt5_km: Option<f64>,
        topo_st: f64,
        directivity_amp: f64,
        bssa14_basin_active: bool,
    ) -> PyResult<String> {
        let imt_q = parse_imt_query(imt)?;
        let lt_cfg = parse_logic_tree_weights(weights)?;
        let inp = crate::gmpe_models::GmmInputs {
            mag,
            rake_deg,
            dip_deg,
            ztor_km,
            hypo_depth_km,
            width_km,
            r_jb_km,
            r_rup_km,
            r_x_km,
            r_y0_km,
            vs30_ms,
            vs30_measured,
            z1pt0_m,
            z2pt5_km,
            topo_st,
            directivity_amp,
            bssa14_basin_active,
        };
        let res = crate::gmpe_models::evaluate_logic_tree(&lt_cfg, &inp, imt_q)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        serde_json::to_string(&res)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (
        ss,
        s1,
        vs30_ms,
        lpi=0.0,
        organic_or_soft_clay=false,
        periods=None,
        r=8.0,
        i=1.0,
        d=3.0
    ))]
    fn calc_tbdy2018_spectrum(
        ss: f64,
        s1: f64,
        vs30_ms: f64,
        lpi: f64,
        organic_or_soft_clay: bool,
        periods: Option<Vec<f64>>,
        r: f64,
        i: f64,
        d: f64,
    ) -> PyResult<String> {
        let (site_class, zf_hazard) =
            crate::tbdy::TbdySiteClass::from_vs30_and_hazard(vs30_ms, lpi, organic_or_soft_clay);
        let (fs, f1, requires_site_specific) = crate::tbdy::site_coefficients(site_class, ss, s1);
        let sds = ss * fs;
        let sd1 = s1 * f1;
        let ta = 0.2 * sd1 / sds.max(1e-4);
        let tb = sd1 / sds.max(1e-4);
        let tl = 6.0;
        let t_grid = periods.unwrap_or_else(|| STANDARD_PERIODS.to_vec());
        let mut sae_g = Vec::with_capacity(t_grid.len());
        let mut ra_vals = Vec::with_capacity(t_grid.len());
        let mut sar_g = Vec::with_capacity(t_grid.len());
        for &t in &t_grid {
            let sae = crate::tbdy::design_elastic_sa(t, sds, sd1);
            let ra = crate::tbdy::reduction_factor_ra(t, tb, r, i, d);
            sae_g.push(sae);
            ra_vals.push(ra);
            sar_g.push(sae / ra.max(1.0));
        }
        let payload = serde_json::json!({
            "site_class": site_class.as_str(),
            "zf_hazard": zf_hazard,
            "requires_site_specific": requires_site_specific,
            "fs": fs,
            "f1": f1,
            "sds": sds,
            "sd1": sd1,
            "ta": ta,
            "tb": tb,
            "tl": tl,
            "periods": t_grid,
            "sae_g": sae_g,
            "ra": ra_vals,
            "sar_g": sar_g,
        });
        serde_json::to_string(&payload)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[allow(clippy::too_many_arguments)]
    fn build_batch_config(
        mag: f64,
        fault_trace: Option<Vec<(f64, f64)>>,
        dip_deg: f64,
        rake_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        fast_mode: bool,
        fast_model: &str,
        occupancy: &str,
        use_csm: bool,
        try_per_usd: f64,
        logic_tree_weights: Option<Vec<f64>>,
        enable_directivity: bool,
        topo_st: f64,
        kriging_pga_multiplier: f64,
        lpi_default: f64,
        enable_basin_amp: bool,
        z1pt0_m: Option<f64>,
    ) -> PyResult<crate::fragility::BatchConfig> {
        let mut cfg = crate::fragility::BatchConfig::default();
        cfg.mag = mag;
        cfg.dip_deg = dip_deg;
        cfg.rake_deg = rake_deg;
        cfg.ztor_km = ztor_km;
        cfg.hypo_depth_km = hypo_depth_km;
        cfg.width_km = width_km;
        cfg.fast_mode = fast_mode;
        cfg.fast_model = crate::gmpe_models::GmpeModelKind::parse(fast_model).ok_or_else(|| {
            pyo3::exceptions::PyValueError::new_err(format!("Unknown GMPE model: '{fast_model}'"))
        })?;
        cfg.occupancy = crate::fragility::OccupancyScenario::parse(occupancy);
        cfg.use_csm = use_csm;
        cfg.try_per_usd = try_per_usd;
        cfg.logic_tree = parse_logic_tree_weights(logic_tree_weights)?;
        cfg.enable_directivity = enable_directivity;
        cfg.topo_st = topo_st;
        cfg.kriging_pga_multiplier = kriging_pga_multiplier;
        cfg.lpi_default = lpi_default;
        cfg.enable_basin_amp = enable_basin_amp;
        cfg.z1pt0_m = z1pt0_m;
        if let Some(pts) = fault_trace {
            if pts.len() >= 2 {
                cfg.fault_trace = pts
                    .into_iter()
                    .map(|(lon, lat)| GeoCoord::new(lat, lon))
                    .collect();
            }
        }
        Ok(cfg)
    }

    #[pyfunction]
    #[pyo3(signature = (
        lons,
        lats,
        areas_m2,
        floors,
        heights_m,
        typologies,
        soft_stories,
        vs30s,
        mag=7.5,
        fault_trace=None,
        dip_deg=82.0,
        rake_deg=0.0,
        ztor_km=1.0,
        hypo_depth_km=12.0,
        width_km=18.0,
        fast_mode=true,
        fast_model="ASB14",
        occupancy="NIGHT",
        use_csm=false,
        try_per_usd=34.5,
        logic_tree_weights=None,
        enable_directivity=false,
        topo_st=1.0,
        kriging_pga_multiplier=1.0,
        lpi_default=0.0,
        enable_basin_amp=false,
        z1pt0_m=None
    ))]
    #[allow(clippy::too_many_arguments)]
    fn assess_building_stock_batch(
        py: Python<'_>,
        lons: Vec<f64>,
        lats: Vec<f64>,
        areas_m2: Vec<f64>,
        floors: Vec<u8>,
        heights_m: Vec<f64>,
        typologies: Vec<String>,
        soft_stories: Vec<bool>,
        vs30s: Vec<f64>,
        mag: f64,
        fault_trace: Option<Vec<(f64, f64)>>,
        dip_deg: f64,
        rake_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        fast_mode: bool,
        fast_model: &str,
        occupancy: &str,
        use_csm: bool,
        try_per_usd: f64,
        logic_tree_weights: Option<Vec<f64>>,
        enable_directivity: bool,
        topo_st: f64,
        kriging_pga_multiplier: f64,
        lpi_default: f64,
        enable_basin_amp: bool,
        z1pt0_m: Option<f64>,
    ) -> PyResult<(Vec<u8>, Vec<f32>, String)> {
        let cfg = build_batch_config(
            mag,
            fault_trace,
            dip_deg,
            rake_deg,
            ztor_km,
            hypo_depth_km,
            width_km,
            fast_mode,
            fast_model,
            occupancy,
            use_csm,
            try_per_usd,
            logic_tree_weights,
            enable_directivity,
            topo_st,
            kriging_pga_multiplier,
            lpi_default,
            enable_basin_amp,
            z1pt0_m,
        )?;
        let (dom_ds, pgas, summary) = py
            .allow_threads(|| {
                let typ_refs: Vec<&str> = typologies.iter().map(|s| s.as_str()).collect();
                crate::fragility::assess_building_stock_arrays(
                    &lons,
                    &lats,
                    &areas_m2,
                    &floors,
                    &heights_m,
                    &typ_refs,
                    &soft_stories,
                    &vs30s,
                    &cfg,
                )
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let summary_json = serde_json::to_string(&summary)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        Ok((dom_ds, pgas, summary_json))
    }

    #[pyfunction]
    #[pyo3(signature = (
        input_parquet_path,
        output_parquet_path=None,
        mag=7.5,
        fault_trace=None,
        dip_deg=82.0,
        rake_deg=0.0,
        ztor_km=1.0,
        hypo_depth_km=12.0,
        width_km=18.0,
        fast_mode=true,
        fast_model="ASB14",
        occupancy="NIGHT",
        use_csm=false,
        try_per_usd=34.5,
        logic_tree_weights=None,
        region_label="custom",
        enable_directivity=false,
        topo_st=1.0,
        kriging_pga_multiplier=1.0,
        lpi_default=0.0,
        enable_basin_amp=false,
        z1pt0_m=None
    ))]
    #[allow(clippy::too_many_arguments)]
    fn assess_building_stock_parquet(
        py: Python<'_>,
        input_parquet_path: String,
        output_parquet_path: Option<String>,
        mag: f64,
        fault_trace: Option<Vec<(f64, f64)>>,
        dip_deg: f64,
        rake_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        fast_mode: bool,
        fast_model: &str,
        occupancy: &str,
        use_csm: bool,
        try_per_usd: f64,
        logic_tree_weights: Option<Vec<f64>>,
        region_label: &str,
        enable_directivity: bool,
        topo_st: f64,
        kriging_pga_multiplier: f64,
        lpi_default: f64,
        enable_basin_amp: bool,
        z1pt0_m: Option<f64>,
    ) -> PyResult<(String, String)> {
        let cfg = build_batch_config(
            mag,
            fault_trace,
            dip_deg,
            rake_deg,
            ztor_km,
            hypo_depth_km,
            width_km,
            fast_mode,
            fast_model,
            occupancy,
            use_csm,
            try_per_usd,
            logic_tree_weights,
            enable_directivity,
            topo_st,
            kriging_pga_multiplier,
            lpi_default,
            enable_basin_amp,
            z1pt0_m,
        )?;
        let label = region_label.to_string();
        let (summary, aggs) = py
            .allow_threads(|| {
                crate::fragility::assess_building_stock_parquet(
                    std::path::Path::new(&input_parquet_path),
                    output_parquet_path.as_deref().map(std::path::Path::new),
                    &cfg,
                    &label,
                )
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let summary_json = serde_json::to_string(&summary)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        let aggs_json = serde_json::to_string(&aggs)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        Ok((summary_json, aggs_json))
    }

    #[pyfunction]
    #[pyo3(signature = (
        road_nodes_parquet,
        road_edges_parquet,
        origin_coords,
        target_coords,
        building_impact_parquet=None,
        buildings_parquet=None,
        output_edge_parquet=None,
        bridge_failures=None,
        debris_clearance=0.0,
        mc_runs=0
    ))]
    fn eval_road_network_parquet(
        py: Python<'_>,
        road_nodes_parquet: String,
        road_edges_parquet: String,
        origin_coords: Vec<(f64, f64)>,
        target_coords: Vec<(f64, f64)>,
        building_impact_parquet: Option<String>,
        buildings_parquet: Option<String>,
        output_edge_parquet: Option<String>,
        bridge_failures: Option<Vec<(f64, f64, f64)>>,
        debris_clearance: f64,
        mc_runs: usize,
    ) -> PyResult<String> {
        let brg = bridge_failures.unwrap_or_default();
        let summary = py
            .allow_threads(|| {
                crate::routing::evaluate_road_network_parquet(
                    std::path::Path::new(&road_nodes_parquet),
                    std::path::Path::new(&road_edges_parquet),
                    building_impact_parquet.as_deref().map(std::path::Path::new),
                    buildings_parquet.as_deref().map(std::path::Path::new),
                    output_edge_parquet.as_deref().map(std::path::Path::new),
                    &origin_coords,
                    &target_coords,
                    &brg,
                    debris_clearance,
                    mc_runs,
                )
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        serde_json::to_string(&summary)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (region, parquet_path))]
    fn load_city_tile_index(
        py: Python<'_>,
        region: String,
        parquet_path: String,
    ) -> PyResult<String> {
        let stats = py
            .allow_threads(|| {
                crate::tiles::load_or_get_city_store(&region, std::path::Path::new(&parquet_path))
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        serde_json::to_string(&stats)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (
        region,
        scenario_id,
        parquet_path,
        mag=7.5,
        fault_trace=None,
        dip_deg=82.0,
        rake_deg=0.0,
        ztor_km=1.0,
        hypo_depth_km=12.0,
        width_km=18.0,
        fast_mode=true,
        fast_model="ASB14",
        occupancy="NIGHT",
        use_csm=false,
        try_per_usd=34.5,
        logic_tree_weights=None,
        enable_directivity=false,
        topo_st=1.0,
        kriging_pga_multiplier=1.0,
        lpi_default=0.0,
        enable_basin_amp=false,
        z1pt0_m=None,
        station_obs=None,
        kriging_corr_len_km=30.0,
        per_building_topo_st=None,
        per_building_slope_deg=None,
        per_building_insar_dpm=None,
        insar_weight=0.0
    ))]
    #[allow(clippy::too_many_arguments)]
    fn assess_city_scenario(
        py: Python<'_>,
        region: String,
        scenario_id: String,
        parquet_path: String,
        mag: f64,
        fault_trace: Option<Vec<(f64, f64)>>,
        dip_deg: f64,
        rake_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        fast_mode: bool,
        fast_model: &str,
        occupancy: &str,
        use_csm: bool,
        try_per_usd: f64,
        logic_tree_weights: Option<Vec<f64>>,
        enable_directivity: bool,
        topo_st: f64,
        kriging_pga_multiplier: f64,
        lpi_default: f64,
        enable_basin_amp: bool,
        z1pt0_m: Option<f64>,
        station_obs: Option<Vec<(f64, f64, f64)>>,
        kriging_corr_len_km: f64,
        per_building_topo_st: Option<Vec<f32>>,
        per_building_slope_deg: Option<Vec<f32>>,
        per_building_insar_dpm: Option<Vec<f32>>,
        insar_weight: f64,
    ) -> PyResult<(String, String)> {
        let cfg = build_batch_config(
            mag,
            fault_trace,
            dip_deg,
            rake_deg,
            ztor_km,
            hypo_depth_km,
            width_km,
            fast_mode,
            fast_model,
            occupancy,
            use_csm,
            try_per_usd,
            logic_tree_weights,
            enable_directivity,
            topo_st,
            kriging_pga_multiplier,
            lpi_default,
            enable_basin_amp,
            z1pt0_m,
        )?;
        let spatial = if station_obs.is_some()
            || per_building_topo_st.is_some()
            || per_building_slope_deg.is_some()
            || per_building_insar_dpm.is_some()
        {
            Some(crate::tiles::CitySpatialInputs {
                station_obs: station_obs.unwrap_or_default(),
                kriging_corr_len_km,
                per_building_topo_st,
                per_building_slope_deg,
                per_building_insar_dpm,
                insar_weight,
            })
        } else {
            None
        };
        let (summary, aggs) = py
            .allow_threads(|| {
                crate::tiles::assess_city_scenario_with_spatial(
                    &region,
                    &scenario_id,
                    std::path::Path::new(&parquet_path),
                    &cfg,
                    spatial.as_ref(),
                )
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        let summary_json = serde_json::to_string(&summary)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        let aggs_json = serde_json::to_string(&aggs)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
        Ok((summary_json, aggs_json))
    }

    #[pyfunction]
    #[pyo3(signature = (
        region,
        base_scenario_id,
        aftershock_scenario_id,
        parquet_path=None,
        mag=6.4,
        fault_trace=None,
        dip_deg=82.0,
        rake_deg=0.0,
        ztor_km=2.0,
        hypo_depth_km=10.0,
        width_km=14.0,
        fast_mode=true,
        fast_model="ASB14",
        occupancy="NIGHT",
        use_csm=false,
        try_per_usd=34.5,
        logic_tree_weights=None,
        enable_directivity=false,
        topo_st=1.0,
        kriging_pga_multiplier=1.0,
        lpi_default=0.0,
        enable_basin_amp=false,
        z1pt0_m=None
    ))]
    #[allow(clippy::too_many_arguments)]
    fn assess_aftershock_sequence(
        py: Python<'_>,
        region: String,
        base_scenario_id: String,
        aftershock_scenario_id: String,
        parquet_path: Option<String>,
        mag: f64,
        fault_trace: Option<Vec<(f64, f64)>>,
        dip_deg: f64,
        rake_deg: f64,
        ztor_km: f64,
        hypo_depth_km: f64,
        width_km: f64,
        fast_mode: bool,
        fast_model: &str,
        occupancy: &str,
        use_csm: bool,
        try_per_usd: f64,
        logic_tree_weights: Option<Vec<f64>>,
        enable_directivity: bool,
        topo_st: f64,
        kriging_pga_multiplier: f64,
        lpi_default: f64,
        enable_basin_amp: bool,
        z1pt0_m: Option<f64>,
    ) -> PyResult<String> {
        let cfg = build_batch_config(
            mag,
            fault_trace,
            dip_deg,
            rake_deg,
            ztor_km,
            hypo_depth_km,
            width_km,
            fast_mode,
            fast_model,
            occupancy,
            use_csm,
            try_per_usd,
            logic_tree_weights,
            enable_directivity,
            topo_st,
            kriging_pga_multiplier,
            lpi_default,
            enable_basin_amp,
            z1pt0_m,
        )?;
        let summary = py
            .allow_threads(|| {
                crate::tiles::assess_aftershock_sequence(
                    &region,
                    &base_scenario_id,
                    &aftershock_scenario_id,
                    parquet_path.as_deref().map(std::path::Path::new),
                    &cfg,
                )
            })
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        serde_json::to_string(&summary)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (region, scenario_id, z, x, y))]
    fn render_mvt_tile<'py>(
        py: Python<'py>,
        region: &str,
        scenario_id: &str,
        z: u8,
        x: u32,
        y: u32,
    ) -> PyResult<Bound<'py, pyo3::types::PyBytes>> {
        let bytes = py
            .allow_threads(|| crate::tiles::render_mvt_tile(region, scenario_id, z, x, y))
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        Ok(pyo3::types::PyBytes::new_bound(py, &bytes))
    }

    #[pyfunction]
    #[pyo3(signature = (region, scenario_id))]
    fn get_city_risk_arrays(
        py: Python<'_>,
        region: &str,
        scenario_id: &str,
    ) -> PyResult<(Vec<u8>, Vec<f32>, Vec<f32>)> {
        let buf = py
            .allow_threads(|| crate::tiles::get_risk_buffer(region, scenario_id))
            .map_err(pyo3::exceptions::PyValueError::new_err)?;
        Ok((
            buf.damage_grade.clone(),
            buf.collapse_prob_vec(),
            buf.pga_g_vec(),
        ))
    }

    #[pyfunction]
    #[pyo3(signature = (region, parquet_path))]
    fn get_city_coords(
        py: Python<'_>,
        region: String,
        parquet_path: String,
    ) -> PyResult<(Vec<f64>, Vec<f64>)> {
        py.allow_threads(|| {
            crate::tiles::get_city_coords(&region, std::path::Path::new(&parquet_path))
        })
        .map_err(pyo3::exceptions::PyValueError::new_err)
    }

    #[pyfunction]
    fn list_tile_memory_stats() -> PyResult<String> {
        let stats = crate::tiles::list_memory_stats();
        serde_json::to_string(&stats)
            .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))
    }

    #[pyfunction]
    #[pyo3(signature = (pga_g, slope_deg, vs30_ms=320.0, mag=7.5))]
    fn eval_newmark_landslide(
        pga_g: f64,
        slope_deg: f64,
        vs30_ms: f64,
        mag: f64,
    ) -> PyResult<(f64, f64)> {
        Ok(crate::fragility::jibson_2007_newmark_displacement_cm(
            pga_g, slope_deg, vs30_ms, mag,
        ))
    }

    #[pyfunction]
    #[pyo3(signature = (region, zoom))]
    fn list_city_populated_tiles(region: &str, zoom: u8) -> PyResult<Vec<(u32, u32)>> {
        crate::tiles::list_populated_tiles(region, zoom)
            .map_err(pyo3::exceptions::PyValueError::new_err)
    }

    #[pymodule]
    fn zemin_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add_function(wrap_pyfunction!(calc_gmpe, m)?)?;
        m.add_function(wrap_pyfunction!(compute_shakemap_geojson, m)?)?;
        m.add_function(wrap_pyfunction!(compute_shakemap_grid, m)?)?;
        m.add_function(wrap_pyfunction!(calc_response_spectrum, m)?)?;
        m.add_function(wrap_pyfunction!(assimilate_stations_kriging, m)?)?;
        m.add_function(wrap_pyfunction!(eval_gmpe_model, m)?)?;
        m.add_function(wrap_pyfunction!(eval_logic_tree, m)?)?;
        m.add_function(wrap_pyfunction!(calc_tbdy2018_spectrum, m)?)?;
        m.add_function(wrap_pyfunction!(assess_building_stock_batch, m)?)?;
        m.add_function(wrap_pyfunction!(assess_building_stock_parquet, m)?)?;
        m.add_function(wrap_pyfunction!(eval_road_network_parquet, m)?)?;
        m.add_function(wrap_pyfunction!(load_city_tile_index, m)?)?;
        m.add_function(wrap_pyfunction!(assess_city_scenario, m)?)?;
        m.add_function(wrap_pyfunction!(assess_aftershock_sequence, m)?)?;
        m.add_function(wrap_pyfunction!(render_mvt_tile, m)?)?;
        m.add_function(wrap_pyfunction!(get_city_risk_arrays, m)?)?;
        m.add_function(wrap_pyfunction!(get_city_coords, m)?)?;
        m.add_function(wrap_pyfunction!(list_tile_memory_stats, m)?)?;
        m.add_function(wrap_pyfunction!(eval_newmark_landslide, m)?)?;
        m.add_function(wrap_pyfunction!(list_city_populated_tiles, m)?)?;
        Ok(())
    }
}
