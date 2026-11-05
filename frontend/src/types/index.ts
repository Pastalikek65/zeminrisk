export type ScenarioId = 'pazarcik' | 'elbistan' | 'defne' | 'marmara' | 'custom';

export interface EarthquakeScenario {
  id: ScenarioId;
  name: string;
  shortName: string;
  magnitude: number;
  depthKm: number;
  epicenter: [number, number]; // [lon, lat]
  faultMechanism: 'strike-slip' | 'normal' | 'reverse';
  description: string;
  dateStr?: string;
}

export interface HazardMetrics {
  maxPga: number;
  maxMmi: number;
  totalBuildings: number;
  collapsedBuildings: number;
  collapsedPercent: number;
  estimatedFatalities: number;
  severeCoherenceLossPercent: number;
  meanDpm: number;
}

export interface LayerVisibility {
  shakemap: boolean;
  insar: boolean;
  buildings3d: boolean;
  isochrones: boolean;
  faults: boolean;
  stations: boolean;
  liquefaction: boolean;
  criticalInfrastructure: boolean;
  boreholes: boolean;
  utilities: boolean;
}

export interface CustomSimulationParams {
  magnitude: number;
  depthKm: number;
  epicenterLat: number;
  epicenterLon: number;
  faultMechanism: 'strike-slip' | 'normal' | 'reverse';
  vs30: number;
}

export interface SpectrumPoint {
  period_sec: number;
  sa_e: number;
  sa_r: number;
}

export interface Tbdy2018SpectrumResponse {
  ss: number;
  s1: number;
  site_class: string;
  fs: number;
  f1: number;
  sds: number;
  sd1: number;
  ta: number;
  tb: number;
  tl: number;
  r_factor: number;
  i_factor: number;
  building_period: number;
  sa_elastic_demand: number;
  sa_reduced_design: number;
  base_shear_ratio: number;
  points: SpectrumPoint[];
}

export interface CriticalFacility {
  id: string;
  name: string;
  facility_type: 'hospital' | 'fire_station' | 'bridge' | 'shelter' | 'crisis_center';
  capacity: number;
  seismic_design_code: string;
  has_seismic_isolation: boolean;
  vulnerability_index: number;
  pga_damage_threshold_g: number;
  current_pga_g: number;
  status_label: string;
  badge_class: string;
  disruption_probability: number;
  coordinates: [number, number]; // [lon, lat]
}

export interface SarPriorityZone {
  zone_id: string;
  name: string;
  center: [number, number];
  urgency_level: string;
  collapsed_buildings: number;
  estimated_trapped: number;
  heavy_machinery_required: number;
  recommended_action: string;
}

export interface ExecutiveReportData {
  report_title: string;
  scenario_name: string;
  generation_timestamp: string;
  total_buildings_analyzed: number;
  damage_distribution: Record<string, number>;
  collapse_rate_percent: number;
  total_population_affected: number;
  estimated_fatalities: number;
  estimated_severe_injuries: number;
  estimated_displaced_persons: number;
  required_tents_containers: number;
  debris_volume_m3: number;
  debris_weight_tons: number;
  road_blockage_km: number;
  critical_facilities_summary: {
    total: number;
    breakdown: {
      operational: number;
      warning: number;
      critical: number;
    };
  };
  sar_priority_zones: SarPriorityZone[];
  direct_economic_loss_try: number;
  direct_economic_loss_usd: number;
}

export interface BuildingInventoryItem {
  id: string;
  name: string;
  typology: string;
  typology_label: string;
  floors: number;
  height: number;
  occupancy: number;
  pga_g: number;
  p_collapse: number;
  p_extensive: number;
  estimated_fatalities: number;
  damage_grade: string;
  failure_mode: string;
  coordinates: [number, number]; // [lon, lat]
  soil_class?: string;
  year_built?: number;
  has_soft_story?: boolean;
  has_short_column?: boolean;
}

// -------------------------------------------------------------
// Geotechnical Boreholes & Stratigraphy Types
// -------------------------------------------------------------

export interface SoilLayer {
  depth_top_m: number;
  depth_bottom_m: number;
  soil_type: string;
  soil_symbol: string;
  spt_n60: number;
  vs_ms: number;
  unit_weight_kn_m3: number;
  is_saturated: boolean;
  is_liquefiable: boolean;
  fs_liq: number;
}

export interface BoreholeLog {
  id: string;
  name: string;
  location_desc: string;
  lat: number;
  lon: number;
  elevation_m: number;
  groundwater_table_m: number;
  total_depth_m: number;
  tbdy_site_class: 'ZA' | 'ZB' | 'ZC' | 'ZD' | 'ZE';
  vs30_ms: number;
  lpi_score: number;
  lpi_hazard_category: string;
  layers: SoilLayer[];
}

// -------------------------------------------------------------
// 4D Dynamic Wave Propagation Types
// -------------------------------------------------------------

export interface WavefrontCircle {
  wave_type: string;
  radius_km: number;
  current_velocity_km_s: number;
  center_lon: number;
  center_lat: number;
}

export interface WaveformSample {
  time_sec: number;
  accel_gal: number;
  velocity_cm_s: number;
  displacement_cm: number;
}

export interface WavePropagationState {
  elapsed_time_sec: number;
  max_duration_sec: number;
  rupture_front_lon: number;
  rupture_front_lat: number;
  rupture_length_km: number;
  is_rupture_active: boolean;
  wavefronts: WavefrontCircle[];
  instantaneous_station_accel_gal: number;
  instantaneous_station_velocity_cms: number;
  waveform_trace: WaveformSample[];
}

export interface LiveSeismicEvent {
  id: string;
  title: string;
  magnitude: number;
  depth_km: number;
  latitude: number;
  longitude: number;
  time_iso: string;
  source: string;
  region: string;
  distance_to_antakya_km: number;
  travel_time_p_sec: number;
  travel_time_s_sec: number;
  early_warning_lead_time_sec: number;
  expected_antakya_pga_g: number;
  expected_mmi: string;
  alert_level: 'CRITICAL' | 'WARNING' | 'ADVISORY' | 'INFO';
  alert_description: string;
  alert_color: string;
}

export interface ScenarioComparisonItem {
  scenario_id: string;
  scenario_name: string;
  magnitude: number;
  distance_km: number;
  pga_g: number;
  pgv_cm_s: number;
  insar_dpm_mean_cm: number;
  liquefaction_area_km2: number;
  total_buildings: number;
  collapsed_buildings_d4: number;
  collapsed_ratio_pct: number;
  severe_damaged_d3: number;
  debris_volume_m3: number;
  debris_weight_tons: number;
  displaced_persons: number;
  required_tents_containers: number;
  estimated_fatalities: number;
  estimated_injuries: number;
  road_blockage_km: number;
  description: string;
}

export interface DebrisSectorDispatch {
  sector_id: string;
  name: string;
  debris_volume_m3: number;
  debris_weight_tons: number;
  assigned_disposal_site: string;
  avg_haul_distance_km: number;
  roundtrip_cycle_min: number;
  trips_per_truck_day: number;
  required_dump_trucks_30d: number;
  required_heavy_excavators: number;
  required_wheel_loaders: number;
  daily_dust_suppression_water_m3: number;
}

export interface DebrisDisposalFacility {
  site_id: string;
  name: string;
  max_capacity_m3: number;
  allocated_rubble_m3: number;
  projected_occupancy_pct: number;
  has_capacity_overflow: boolean;
  environmental_containment: string;
}

export interface DebrisLogisticsResponse {
  scenario_pga_g: number;
  total_debris_m3: number;
  total_debris_tons: number;
  fleet_totals_30d: {
    dump_trucks_15m3: number;
    heavy_excavators_30t: number;
    wheel_loaders: number;
    estimated_daily_diesel_liters: number;
  };
  sector_dispatch_plans: DebrisSectorDispatch[];
  disposal_facilities: DebrisDisposalFacility[];
}

export interface FireIgnitionZoneData {
  zone_id: string;
  name: string;
  center: [number, number];
  expected_ignitions: number;
  fire_spread_radius_m: number;
  at_risk_buildings_count: number;
  water_supply_status: string;
  fire_suppression_feasibility: string;
}

export interface SecondaryHazardsResponse {
  scenario_pga_g: number;
  wind_speed_km_h: number;
  fire_following_earthquake: {
    total_expected_ignitions: number;
    fire_spread_rate_m_hr: number;
    total_projected_burnt_area_m2: number;
    water_hydrant_starvation: boolean;
    firefighting_capacity_alert: string;
    ignition_zones: FireIgnitionZoneData[];
  };
  hydraulic_and_dam_risk: {
    dam_name: string;
    embankment_crack_probability: number;
    structural_integrity_status: string;
    asi_floodplain_risk_level: string;
    inundation_water_depth_m: number;
    critical_submerged_infrastructure: string[];
    recommended_flood_action: string;
  };
}

export interface UtilityNetworkSummary {
  scenario_pga_g: number;
  total_pipeline_length_km: number;
  potable_water_summary: {
    total_breaks: number;
    total_leaks: number;
    firefighting_pressure_loss_pct: number;
    service_disruption_level: string;
  };
  natural_gas_summary: {
    total_breaks: number;
    total_leaks: number;
    explosion_hazard_level: string;
    scada_automatic_cutoff_status: string;
  };
  pipe_assessments: Array<{
    segment_id: string;
    network_type: string;
    name: string;
    material: string;
    diameter_mm: number;
    length_km: number;
    expected_breaks: number;
    expected_leaks: number;
    operational_status: string;
    hazard_risk_level: string;
  }>;
}


