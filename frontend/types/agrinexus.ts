export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: 'user' | 'admin';
  created_at?: string;
}

export interface Farm {
  id: string;
  owner_id: string;
  name: string;
  description: string;
  source_type: 'sample' | 'random' | 'custom';
  random_seed: number | null;
  width_m: number;
  length_m: number;
  total_area_m2: number;
  pump_capacity_l_min: number;
  rainwater_harvesting_enabled: boolean;
  field_count?: number;
  sensor_count?: number;
  sprinkler_count?: number;
  created_at?: string;
}

export interface WaterTank {
  id: string;
  farm_id: string;
  name: string;
  x_m: number;
  y_m: number;
  radius_m: number;
  capacity_liters: number;
  initial_level_liters: number;
  operational_status: string;
}

export interface FieldConfig {
  id: string;
  farm_id?: string;
  name: string;
  boundary_coords: number[][];
  x_m: number;
  y_m: number;
  width_m: number;
  length_m: number;
  area_m2: number;
  crop_type: string;
  soil_type: string;
  growth_stage: string;
  root_depth_m: number;
  initial_vwc: number;
  target_vwc_min: number;
  target_vwc_max: number;
  field_capacity: number;
  wilting_point: number;
  saturation_point: number;
  operational_status: string;
  water_status: string;
}

export interface SensorConfig {
  id: string;
  farm_id?: string;
  field_id: string | null;
  tank_id?: string | null;
  name: string;
  sensor_type: string;
  x_m: number;
  y_m: number;
  z_m?: number;
  unit: string;
  sampling_interval_sec?: number;
  latest_reading: number | null;
  latest_timestamp?: string | null;
  reliability_score: number;
  validity_status: string;
}

export interface SprinklerConfig {
  id: string;
  farm_id?: string;
  field_id: string;
  name: string;
  x_m: number;
  y_m: number;
  coverage_radius_m: number;
  flow_rate_l_min: number;
  efficiency: number;
  operational_status: string;
}

export interface FarmBundle {
  farm: Farm;
  tanks: WaterTank[];
  fields: FieldConfig[];
  sensors: SensorConfig[];
  sprinklers: SprinklerConfig[];
}

export interface SimulationJob {
  id: string;
  owner_id: string;
  farm_id: string;
  name: string;
  status: string;
  research_outcome: string;
  algorithm: string;
  random_seed: number;
  start_sim_time: string;
  duration_days: number;
  tick_minutes: number;
  current_tick: number;
  total_ticks: number;
  current_sim_time: string;
  sim_speed: number;
  initial_water_budget_l: number;
  max_pump_capacity_l_min: number;
  forecast_horizon_hours: number;
  weather_profile: string;
  execution_time_sec?: number | null;
  error_message?: string | null;
  created_at: string;
  config?: Record<string, unknown>;
  snapshot?: FarmBundle;
}

export interface LiveFieldState {
  id: string;
  name: string;
  x_m: number;
  y_m: number;
  width_m: number;
  length_m: number;
  area_m2: number;
  crop_type: string;
  soil_type: string;
  boundary_coords: number[][];
  operational_status: string;
  water_status: string;
  true_vwc: number;
  estimated_vwc: number | null;
  is_irrigating: boolean;
  is_frozen: boolean;
  reserved_liters: number;
  consumed_liters: number;
  irrigation_events: number;
}

export interface LiveSimulationState {
  job_id: string;
  status?: string;
  research_outcome?: string;
  sim_speed?: number;
  current_tick: number;
  total_ticks: number;
  progress_pct: number;
  current_sim_time: string;
  algorithm: string;
  weather: {
    condition: string;
    temperature_c: number;
    humidity_pct: number;
    rainfall_mm: number;
    wind_speed_ms: number;
  };
  tank: {
    x_m?: number;
    y_m?: number;
    capacity_liters?: number;
    physical_balance_liters: number;
    reserved_balance_liters: number;
    available_unreserved_liters: number;
    total_consumed_liters: number;
    is_reconciled: boolean;
  };
  fields: LiveFieldState[];
  sensors: SensorConfig[];
  sprinklers: SprinklerConfig[];
  schedules: Array<{
    id: string;
    field_id: string;
    field_name: string;
    status: string;
    scheduled_start: string;
    scheduled_end: string;
    active_flow_l_min: number;
    allocated_liters: number;
    consumed_liters: number;
    reason: string;
  }>;
  active_faults: Array<Record<string, unknown>>;
  recent_events: Array<{
    id: string;
    tick: number;
    sim_time: string;
    event_type: string;
    severity: string;
    field_id?: string;
    message: string;
  }>;
  reallocations: Array<{
    source_field_id: string;
    destination_field_id: string;
    destination_field_name: string;
    reallocated_liters: number;
    total_released_liters: number;
    reason: string;
    tick: number;
    sim_time: string;
  }>;
}
