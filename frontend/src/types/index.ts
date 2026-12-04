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
  region?: 'antakya' | 'istanbul';
  fastMode?: boolean;
  occupancy?: 'NIGHT' | 'DAY' | 'COMMUTE';
  useCsm?: boolean;
  enableDirectivity?: boolean;
  topoSt?: number;
  krigingPgaMultiplier?: number;
  lpiDefault?: number;
  faultTrace?: Array<[number, number]>;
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
  collapseP16?: number;
  collapseP84?: number;
  fatalitiesP16?: number;
  fatalitiesP84?: number;
  lossUsdP16?: number;
  lossUsdP84?: number;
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
  usarOperations?: boolean;
  shmSensors?: boolean;
  opsRoadBlockage?: boolean;
  opsIsolatedZones?: boolean;
  opsSarSectors?: boolean;
  opsShelters?: boolean;
}

export interface CustomSimulationParams {
  magnitude: number;
  depthKm: number;
  epicenterLat: number;
  epicenterLon: number;
  faultMechanism: 'strike-slip' | 'normal' | 'reverse';
  vs30: number;
  region?: 'antakya' | 'istanbul';
  fastMode?: boolean;
  occupancy?: 'NIGHT' | 'DAY' | 'COMMUTE';
  useCsm?: boolean;
  enableDirectivity?: boolean;
  topoSt?: number;
  krigingPgaMultiplier?: number;
  lpiDefault?: number;
  faultTrace?: Array<[number, number]>;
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
  osm_id?: number;
  footprint_area_m2?: number;
  vs30_ms?: number;
  elevation_m?: number;
  lpi?: number;
  dpm_coherence_loss?: number;
  tbdy_ss?: number;
  tbdy_s1?: number;
  data_source?: string;
  scenario_id?: string;
  data_origin?: string;
  fault_source?: string;
  gmpe_model?: string;
  dataset_version?: string;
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

export interface RetrofitStrategyData {
  strategy_id: string;
  name: string;
  short_desc: string;
  cost_try_per_m2: number;
  cost_usd_per_m2: number;
  execution_duration_months: number;
  r_factor_boost: number;
  collapse_reduction_factor: number;
  applicable_typologies: string[];
  disruption_level: string;
}

export interface BuildingRetrofitAnalysisData {
  building_id: string;
  typology: string;
  floors: number;
  total_area_m2: number;
  current_pga_g: number;
  baseline_collapse_prob: number;
  baseline_expected_loss_try: number;
  strategy_id: string;
  strategy_name: string;
  retrofit_total_cost_try: number;
  retrofit_total_cost_usd: number;
  mitigated_collapse_prob: number;
  avoided_financial_loss_try: number;
  benefit_cost_ratio: number;
  lives_protected_estimate: number;
  recommendation_verdict: string;
}

export interface PortfolioStrategySummary {
  strategy_id: string;
  name: string;
  total_investment_try: number;
  total_investment_usd: number;
  collapsed_buildings_before: number;
  collapsed_buildings_after: number;
  buildings_saved_from_collapse: number;
  avoided_rubble_m3: number;
  avoided_tents_needed: number;
  benefit_cost_ratio: number;
  disruption_level: string;
  execution_duration_months: number;
}

export interface PortfolioMitigationResponse {
  scenario_pga_g: number;
  total_analyzed_buildings: number;
  baseline_collapse_rate_pct: number;
  strategies: PortfolioStrategySummary[];
}

export interface SoilRemediationTechniqueData {
  technique_id: string;
  name: string;
  short_desc: string;
  vs_boost_ms: number;
  spt_n60_boost: number;
  typical_cost_try_per_m3: number;
  depth_limit_m: number;
  suitability: string;
}

export interface RemediatedBoreholeData {
  borehole_id: string;
  name: string;
  applied_technique_id: string;
  applied_technique_name: string;
  pga_g: number;
  baseline_vs30_ms: number;
  remediated_vs30_ms: number;
  baseline_tbdy_class: string;
  remediated_tbdy_class: string;
  baseline_lpi: number;
  remediated_lpi: number;
  baseline_hazard: string;
  remediated_hazard: string;
  estimated_cost_per_borehole_try: number;
  fs_liq_improvement_summary: Array<{
    depth_range: string;
    soil_type: string;
    fs_before: number;
    fs_after: number;
    vs_before: number;
    vs_after: number;
    is_liquefiable_after: boolean;
  }>;
}

export interface UsarSquadData {
  squad_id: string;
  name: string;
  organization: string;
  personnel_count: number;
  k9_dogs_count: number;
  equipment_tier: string;
  assigned_sector_id: string;
  status: string;
  contact_callsign: string;
}

export interface UsarSectorOperationsData {
  sector_id: string;
  name: string;
  coordinates: [number, number];
  collapsed_structures: number;
  confirmed_acoustic_signals: number;
  rescued_alive_count: number;
  hospitalized_injuries_count: number;
  deceased_recovered_count: number;
  drone_thermal_coverage_pct: number;
  active_squad_names: string[];
  cranes_on_site: number;
  priority_level: string;
}

export interface UsarIncidentBoardData {
  operation_name: string;
  scenario_pga_g: number;
  executive_kpis: {
    total_rescued_alive: number;
    total_hospitalized_injuries: number;
    confirmed_acoustic_pings_pending: number;
    total_heavy_cranes_deployed: number;
    total_field_personnel: number;
    total_k9_search_dogs: number;
    avg_drone_recon_coverage_pct: number;
  };
  sectors: UsarSectorOperationsData[];
  squads: UsarSquadData[];
}

// -------------------------------------------------------------
// Enterprise v5: Structural Health Monitoring (SHM) Types
// -------------------------------------------------------------
export interface ShmStationData {
  station_id: string;
  name: string;
  structure_type: string;
  floors: number;
  coordinates: [number, number];
  sensor_model: string;
  baseline_frequency_hz: number;
  current_frequency_hz: number;
  frequency_drop_pct: number;
  stiffness_retention_pct: number;
  ground_pga_g: number;
  roof_pfa_g: number;
  roof_amplification_factor: number;
  max_idr_pct: number;
  safety_tag: 'GREEN_TAG' | 'YELLOW_TAG' | 'RED_TAG';
  status_tr: string;
  requires_evacuation: boolean;
  last_telemetry_timestamp: string;
}

export interface ShmWaveformSampleData {
  time_sec: number;
  ground_acc_g: number;
  roof_acc_g: number;
}

export interface ShmFftPointData {
  frequency_hz: number;
  baseline_psd: number;
  current_psd: number;
}

export interface ShmTelemetryDetailData {
  station: ShmStationData;
  waveform: ShmWaveformSampleData[];
  fft_spectrum: ShmFftPointData[];
  engineering_notes: string[];
}

export interface ShmNetworkSummaryData {
  total_instrumented_structures: number;
  green_tag_count: number;
  yellow_tag_count: number;
  red_tag_count: number;
  avg_frequency_drop_pct: number;
  highest_pfa_station: string;
  highest_pfa_value_g: number;
  network_health_pct: number;
}

// -------------------------------------------------------------
// Enterprise v5: 3D Geotechnical Stratigraphy & Resonance Types
// -------------------------------------------------------------
export interface StratigraphyLayerData {
  layer_name: string;
  geological_code: string;
  depth_top_m: number;
  depth_bottom_m: number;
  thickness_m: number;
  vs_ms: number;
  spt_n60: number;
  soil_class_tbdy: string;
  color_hex: string;
  description: string;
}

export interface SyntheticBoreholeProfileData {
  latitude: number;
  longitude: number;
  ground_elevation_m: number;
  groundwater_table_m: number;
  bedrock_depth_m: number;
  alluvium_thickness_m: number;
  average_vs_alluvium_ms: number;
  site_resonance_period_t0_sec: number;
  site_fundamental_frequency_f0_hz: number;
  tbdy_soil_class: string;
  double_resonance_critical_floors: number[];
  layers: StratigraphyLayerData[];
}

export interface FenceProfilePointData {
  station_name: string;
  coordinates: [number, number];
  distance_along_transect_m: number;
  groundwater_m: number;
  bedrock_depth_m: number;
  layers: StratigraphyLayerData[];
}

export interface FenceDiagramResultData {
  transect_id: string;
  name: string;
  total_length_m: number;
  stations: FenceProfilePointData[];
  engineering_insights: string[];
}

// -------------------------------------------------------------
// Enterprise v5: Emergency Evacuation & Shelter Allocation Types
// -------------------------------------------------------------
export interface ShelterCampData {
  camp_id: string;
  name: string;
  location_type: string;
  coordinates: [number, number];
  total_capacity_people: number;
  tent_container_count: number;
  current_assigned_people: number;
  occupancy_pct: number;
  remaining_capacity_people: number;
  field_hospital_beds: number;
  potable_water_tanks_m3: number;
  generator_kva: number;
  status: string;
}

export interface AllocationAssignmentData {
  neighborhood_id: string;
  neighborhood_name: string;
  assigned_camp_id: string;
  assigned_camp_name: string;
  allocated_people: number;
  straight_line_dist_km: number;
  est_walking_time_mins: number;
  debris_risk_penalty: number;
}

export interface ShelterOptimizationPlanData {
  total_displaced_population: number;
  total_camp_capacity: number;
  global_occupancy_pct: number;
  unassigned_deficit_people: number;
  daily_potable_water_liters_needed: number;
  daily_food_rations_needed: number;
  camps: ShelterCampData[];
  assignments: AllocationAssignmentData[];
  critical_warnings: string[];
}

// -------------------------------------------------------------
// Real-Data MVP Interfaces (Evacuation, DEM Transect, Spectrum, Provenance)
// -------------------------------------------------------------

export interface RealEvacuationRouteResponse {
  status: string;
  region: string;
  data_source: string;
  debris_cleared: boolean;
  distance_km: number;
  node_count: number;
  vertex_count: number;
  blocked_streets_count: number;
  pedestrian_minutes: number;
  ambulance_minutes: number;
  p95_ambulance_minutes: number;
  connectivity_reliability_pct: number;
  traversed_streets: string[];
  route_geojson: GeoJSON.Feature;
  blocked_segments_geojson: GeoJSON.FeatureCollection;
}

export interface TopographicTransectPoint {
  distance_km: number;
  lon: number;
  lat: number;
  elevation_m: number;
  water_table_elev_m: number;
  bedrock_elev_m: number;
  alluvium_thickness_m: number;
  vs30_ms: number;
  soil_class: string;
  lpi: number;
}

export interface TopographicTransectResponse {
  status: string;
  data_source: string;
  total_distance_km: number;
  min_elev_m: number;
  max_elev_m: number;
  points: TopographicTransectPoint[];
}

export interface ServerResponseSpectrumResponse {
  status: string;
  periods: number[];
  sa_g: number[];
  tbdy_design_sa_g: number[];
  pga_g: number;
  pgv_cms: number;
  r_jb_km: number;
  site_vs30_ms?: number;
  engine: string;
}

export interface DataProvenanceResponse {
  status: string;
  generated_at_utc?: string;
  summary: {
    osm_buildings_total: number;
    osm_road_edges_total: number;
    strong_motion_stations_total: number;
    active_fault_segments: number;
    copernicus_dem_regions: number;
    sentinel1_stac_scenes: number;
  };
  datasets: Record<string, any>;
}

export interface CityScaleAssessResponse {
  status: string;
  region: 'antakya' | 'istanbul';
  scenario_id: string;
  truncated: boolean;
  total_buildings: number;
  collapsed_buildings: number;
  heavy_or_collapse_count: number;
  collapsed_percent: number;
  mean_pga_g: number;
  max_pga_g: number;
  expected_ds_counts: number[];
  estimated_fatalities: number;
  displaced_persons: number;
  displaced_households: number;
  economic_loss_usd: number;
  economic_loss_try: number;
  debris_volume_m3: number;
  debris_weight_ton: number;
  collapse_p16?: number;
  collapse_p50?: number;
  collapse_p84?: number;
  fatalities_p16?: number;
  fatalities_p50?: number;
  fatalities_p84?: number;
  loss_usd_p16?: number;
  loss_usd_p50?: number;
  loss_usd_p84?: number;
  load_ms: number;
  compute_ms: number;
  total_ms: number;
  h3_res8_cells: number;
  tile_url_template: string;
  arrow_url: string;
  query_url: string;
}

export interface CityBuildingQueryParams {
  scenario_id?: string;
  bbox?: string;
  damage_grade?: string;
  min_floors?: number;
  max_floors?: number;
  search?: string;
  limit?: number;
  offset?: number;
}

export interface CityBuildingsQueryResponse {
  region: 'antakya' | 'istanbul';
  scenario_id: string;
  total_city_buildings: number;
  total_matched: number;
  offset: number;
  limit: number;
  query_ms: number;
  items: BuildingInventoryItem[];
}

export interface CityScaleState {
  region: 'antakya' | 'istanbul';
  scenarioId: string;
  tileUrlTemplate: string;
  totalBuildings: number;
  collapsedBuildings?: number;
  estimatedFatalities?: number;
  economicLossUsd?: number;
  collapseP16?: number;
  collapseP84?: number;
  fatalitiesP16?: number;
  fatalitiesP84?: number;
  lossUsdP16?: number;
  lossUsdP84?: number;
}

export interface AftershockSequenceResponse {
  status: string;
  region: 'antakya' | 'istanbul';
  base_scenario_id: string;
  aftershock_scenario_id: string;
  scenario_id: string;
  aftershock_mag: number;
  building_count: number;
  prior_collapse_count: number;
  post_collapse_count: number;
  incremental_collapse_count: number;
  upgraded_heavy_plus_count: number;
  incremental_fatalities: number;
  incremental_debris_m3: number;
  mean_sa_aftershock_g: number;
  compute_ms: number;
  tile_url_template: string;
  query_url: string;
}

export interface RetrofitClusterItem {
  h3_index: string;
  typology: string;
  building_count: number;
  lon: number;
  lat: number;
  gross_area_m2: number;
  mean_collapse_prob: number;
  retrofit_cost_usd: number;
  avoided_collapses: number;
  expected_lives_saved: number;
  avoided_loss_usd: number;
  bcr: number;
  lives_per_musd: number;
}

export interface RetrofitOptimizeResponse {
  status: string;
  region: string;
  scenario_id: string;
  risk_source: string;
  strategy: string;
  strategy_name_tr: string;
  unit_cost_usd_m2: number;
  budget_usd: number;
  spent_usd: number;
  remaining_budget_usd: number;
  buildings_retrofitted: number;
  selected_cluster_count: number;
  total_candidate_clusters: number;
  avoided_collapses: number;
  expected_lives_saved: number;
  avoided_economic_loss_usd: number;
  portfolio_bcr: number;
  selected_clusters: RetrofitClusterItem[];
}

export interface CityMultiHazardResponse {
  status: string;
  region: string;
  scenario_id: string;
  risk_source: string;
  tsunami: {
    runup_m: number;
    inundated_buildings: number;
    inundated_population: number;
    inundated_h3_cell_count: number;
    mean_inundation_depth_m: number;
    max_inundation_depth_m: number;
    max_inland_reach_km?: number;
    disconnected_sink_buildings_excluded?: number;
    coastal_model: string;
    geojson?: GeoJSON.FeatureCollection;
    top_cells: Array<{
      h3_index: string;
      inundated_buildings: number;
      lon: number;
      lat: number;
      mean_depth_m: number;
      max_depth_m: number;
      affected_population: number;
    }>;
  };
  fire_following_earthquake: {
    wind_speed_kmh: number;
    wind_dir_deg: number;
    hamada_spread_rate_m_min: number;
    expected_ignitions_top40: number;
    buildings_at_fire_risk: number;
    geojson?: GeoJSON.FeatureCollection;
    top_hotspots: Array<{
      h3_index: string;
      building_count: number;
      lon: number;
      lat: number;
      expected_ignitions: number;
      mean_collapse_prob: number;
      buildings_at_fire_risk: number;
    }>;
  };
  landslide?: {
    model: string;
    high_risk_buildings: number;
    moderate_risk_buildings: number;
    max_newmark_dn_cm: number;
    mean_slope_deg_high_risk: number;
    geojson?: GeoJSON.FeatureCollection;
    top_hotspots: Array<{
      h3_index: string;
      lon: number;
      lat: number;
      building_count: number;
      high_risk_buildings: number;
      max_dn_cm: number;
      mean_slope_deg: number;
    }>;
  };
}

export interface FieldInspectionRecord {
  id: number;
  region: string;
  building_id: string;
  inspector_id: string;
  atc20_tag: 'GREEN' | 'YELLOW' | 'RED';
  observed_ds: number;
  predicted_collapse_prob: number;
  lon?: number | null;
  lat?: number | null;
  notes: string;
  created_at_utc: string;
}

export interface FieldCalibrationResponse {
  status: string;
  region: string;
  sample_size: number;
  heavy_or_red_observed: number;
  tag_counts: Record<'GREEN' | 'YELLOW' | 'RED', number>;
  prior_alpha: number;
  prior_beta: number;
  alpha_post: number;
  beta_post: number;
  posterior_mean_heavy_rate: number;
  ci95_low: number;
  ci95_high: number;
  predicted_mean_rate: number;
  bias_ratio: number;
  recommended_kriging_multiplier: number;
}

export interface PinnedScenarioSnapshot {
  label: string;
  scenarioId: string;
  collapsedBuildings: number;
  estimatedFatalities: number;
  maxPga: number;
}

export interface ValidationConfusionMatrix {
  threshold: number;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  precision: number;
  recall: number;
  accuracy: number;
}

export interface ValidationBranchMetrics {
  n_samples: number;
  positive_rate: number;
  roc_auc: number;
  collapse_f1: number;
  macro_f1: number;
  precision_at_k: Record<string, number>;
  cohen_kappa: number;
  ece_10bin: number;
  brier_score: number;
  confusion_matrix?: ValidationConfusionMatrix;
  grade_confusion_5x5?: Record<string, Record<string, number>>;
}

export interface ValidationCellErrorItem {
  h3_index: string;
  building_count: number;
  lon: number;
  lat: number;
  observed_collapses: number;
  observed_collapse_rate: number;
  predicted_physics_rate: number;
  predicted_calibrated_rate: number;
  rate_bias: number;
  abs_rate_error: number;
  brier_mae: number;
  mean_vs30_ms: number;
}

export interface ValidationResponse {
  status: string;
  event: string;
  ground_truth_source: string;
  dataset_version?: string;
  match_coverage?: {
    matched_buildings: number;
    total_validation_points: number;
    coverage_pct: number;
    insar_raster_coverage?: {
      in_bounds_buildings: number;
      out_of_bounds_buildings: number;
      in_bounds_pct: number;
    } | null;
  };
  uncertainty_summary?: {
    physics_brier?: number;
    physics_ece?: number;
    calibrated_brier?: number;
    calibrated_ece?: number;
    spatial_cv_folds: number;
  };
  total_validation_points: number;
  total_validation_collapses: number;
  total_validation_severe_ds3_plus: number;
  matched_buildings: number;
  matched_collapses: number;
  matched_severe_ds3_plus: number;
  engine_mode: string;
  physics_only: ValidationBranchMetrics;
  insar_calibrated: {
    cv_scheme: string;
    dpm_source: string;
    insar_raster_coverage?: {
      in_bounds_buildings: number;
      out_of_bounds_buildings: number;
      in_bounds_pct: number;
    } | null;
    collapse: ValidationBranchMetrics;
    severe_ds3_plus: ValidationBranchMetrics;
  } | null;
  spatial_error_summary: {
    evaluated_h3_cells: number;
    mean_cell_abs_error: number;
    worst_cells: ValidationCellErrorItem[];
    best_calibrated_cells: ValidationCellErrorItem[];
  };
  spatial_error_geojson: GeoJSON.FeatureCollection;
  compute_ms: number;
}

export interface MultiEventStationSubsetMetrics {
  count: number;
  mean_ln_residual: number;
  median_ratio_obs_over_pred: number;
  rmse_ln_pga: number;
  mae_pga_g: number;
  mean_pred_sigma_ln: number;
  std_z_score: number;
  within_1_sigma_pct: number;
  within_2_sigma_pct: number;
}

export interface MultiEventStationSummaryRow {
  event_key: string;
  event: string;
  usgs_event_id: string;
  station_count: number;
  near_field_count: number;
  min_r_jb_km: number;
  max_r_jb_km: number;
  data_coverage_note: string;
  unconditioned_all: MultiEventStationSubsetMetrics;
  loo_kriging_all: MultiEventStationSubsetMetrics;
  unconditioned_near_field_50km: MultiEventStationSubsetMetrics;
  loo_kriging_near_field_50km: MultiEventStationSubsetMetrics;
}

export interface MultiEvent2023BenchmarkResponse {
  status: string;
  frozen_settings: {
    gmpe_model: string;
    kriging_correlation_length_km: number;
    kriging_prior_sigma_source?: string;
    kriging_prior_sigma_sq: number;
    kriging_nugget_fraction?: number;
    kriging_nugget: number;
    per_event_tuning: boolean;
  };
  summary_table: MultiEventStationSummaryRow[];
}

export interface CityRegionDescriptor {
  region: string;
  parquet_path: string;
  bytes: number;
  has_roads: boolean;
  has_facilities: boolean;
  has_dem: boolean;
}

export interface CityIngestJobStatus {
  job_id: string;
  job_type: string;
  region: string;
  status: string;
  progress_pct: number;
  stage: string;
  result?: Record<string, unknown> | null;
  error?: string | null;
}

