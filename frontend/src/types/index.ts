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
