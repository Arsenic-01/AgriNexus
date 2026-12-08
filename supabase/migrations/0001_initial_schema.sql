-- Apollo AgriNexus: Initial PostgreSQL / Supabase Schema
-- Covers identity, farm spatial configuration, simulation jobs, snapshots,
-- checkpoints, weather, sensor observations/faults, ML predictions,
-- irrigation scheduling, Water Ledger & Tank Ledger, and benchmarks.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Identity and Reference Profiles
CREATE TABLE IF NOT EXISTS profiles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS crop_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kc_initial NUMERIC(6,3) NOT NULL CHECK (kc_initial > 0),
    kc_mid NUMERIC(6,3) NOT NULL CHECK (kc_mid > 0),
    kc_late NUMERIC(6,3) NOT NULL CHECK (kc_late > 0),
    root_depth_m NUMERIC(6,3) NOT NULL CHECK (root_depth_m > 0),
    target_vwc_min NUMERIC(6,4) NOT NULL CHECK (target_vwc_min > 0 AND target_vwc_min < 1),
    target_vwc_max NUMERIC(6,4) NOT NULL CHECK (target_vwc_max > target_vwc_min AND target_vwc_max <= 1),
    critical_vwc NUMERIC(6,4) NOT NULL CHECK (critical_vwc > 0 AND critical_vwc <= target_vwc_min),
    drought_sensitivity NUMERIC(5,3) NOT NULL DEFAULT 1.0 CHECK (drought_sensitivity > 0)
);

CREATE TABLE IF NOT EXISTS soil_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    field_capacity NUMERIC(6,4) NOT NULL CHECK (field_capacity > 0 AND field_capacity < 1),
    wilting_point NUMERIC(6,4) NOT NULL CHECK (wilting_point > 0 AND wilting_point < field_capacity),
    saturation_point NUMERIC(6,4) NOT NULL CHECK (saturation_point >= field_capacity AND saturation_point <= 1),
    infiltration_rate_mm_hr NUMERIC(8,3) NOT NULL CHECK (infiltration_rate_mm_hr > 0),
    drainage_coeff NUMERIC(6,4) NOT NULL CHECK (drainage_coeff >= 0 AND drainage_coeff <= 1)
);

-- 2. Farm Configuration
CREATE TABLE IF NOT EXISTS farms (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'custom' CHECK (source_type IN ('sample', 'random', 'custom')),
    random_seed INTEGER,
    width_m NUMERIC(10,2) NOT NULL CHECK (width_m > 0),
    length_m NUMERIC(10,2) NOT NULL CHECK (length_m > 0),
    total_area_m2 NUMERIC(12,2) NOT NULL CHECK (total_area_m2 >= 0),
    pump_capacity_l_min NUMERIC(10,2) NOT NULL DEFAULT 120.0 CHECK (pump_capacity_l_min > 0),
    rainwater_harvesting_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS water_tanks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farm_id UUID NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    x_m NUMERIC(10,2) NOT NULL,
    y_m NUMERIC(10,2) NOT NULL,
    radius_m NUMERIC(8,2) NOT NULL DEFAULT 3.0 CHECK (radius_m > 0),
    capacity_liters NUMERIC(14,3) NOT NULL CHECK (capacity_liters > 0),
    initial_level_liters NUMERIC(14,3) NOT NULL CHECK (initial_level_liters >= 0 AND initial_level_liters <= capacity_liters),
    operational_status TEXT NOT NULL DEFAULT 'Available' CHECK (operational_status IN ('Available', 'Unavailable', 'Maintenance', 'Disabled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS fields (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farm_id UUID NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    boundary_coords JSONB NOT NULL,
    x_m NUMERIC(10,2) NOT NULL,
    y_m NUMERIC(10,2) NOT NULL,
    width_m NUMERIC(10,2) NOT NULL CHECK (width_m > 0),
    length_m NUMERIC(10,2) NOT NULL CHECK (length_m > 0),
    area_m2 NUMERIC(12,2) NOT NULL CHECK (area_m2 > 0),
    crop_type TEXT NOT NULL,
    soil_type TEXT NOT NULL,
    growth_stage TEXT NOT NULL DEFAULT 'mid' CHECK (growth_stage IN ('initial', 'development', 'mid', 'late')),
    root_depth_m NUMERIC(6,3) NOT NULL CHECK (root_depth_m > 0),
    initial_vwc NUMERIC(6,4) NOT NULL CHECK (initial_vwc >= 0 AND initial_vwc <= 1),
    target_vwc_min NUMERIC(6,4) NOT NULL CHECK (target_vwc_min > 0 AND target_vwc_min < 1),
    target_vwc_max NUMERIC(6,4) NOT NULL CHECK (target_vwc_max > target_vwc_min AND target_vwc_max <= 1),
    field_capacity NUMERIC(6,4) NOT NULL CHECK (field_capacity > 0 AND field_capacity < 1),
    wilting_point NUMERIC(6,4) NOT NULL CHECK (wilting_point > 0 AND wilting_point < field_capacity),
    saturation_point NUMERIC(6,4) NOT NULL CHECK (saturation_point >= field_capacity AND saturation_point <= 1),
    operational_status TEXT NOT NULL DEFAULT 'Available' CHECK (operational_status IN ('Available', 'Unavailable', 'Maintenance', 'Disabled')),
    water_status TEXT NOT NULL DEFAULT 'Healthy' CHECK (water_status IN ('Healthy', 'Water Required', 'Critical', 'Saturated', 'Unknown')),
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sensors (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farm_id UUID NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    field_id UUID REFERENCES fields(id) ON DELETE CASCADE,
    tank_id UUID REFERENCES water_tanks(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    sensor_type TEXT NOT NULL CHECK (sensor_type IN ('soil_moisture', 'temperature', 'humidity', 'rainfall', 'wind_speed', 'water_flow', 'tank_level')),
    x_m NUMERIC(10,2) NOT NULL,
    y_m NUMERIC(10,2) NOT NULL,
    z_m NUMERIC(10,2) NOT NULL DEFAULT 0.2,
    unit TEXT NOT NULL,
    sampling_interval_sec INTEGER NOT NULL DEFAULT 300 CHECK (sampling_interval_sec > 0),
    latest_reading DOUBLE PRECISION,
    latest_timestamp TIMESTAMPTZ,
    reliability_score NUMERIC(5,2) NOT NULL DEFAULT 100.0 CHECK (reliability_score >= 0 AND reliability_score <= 100),
    validity_status TEXT NOT NULL DEFAULT 'Valid' CHECK (validity_status IN ('Valid', 'Invalid', 'Degraded', 'Offline', 'Under Review')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sprinklers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farm_id UUID NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    field_id UUID NOT NULL REFERENCES fields(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    x_m NUMERIC(10,2) NOT NULL,
    y_m NUMERIC(10,2) NOT NULL,
    coverage_radius_m NUMERIC(8,2) NOT NULL CHECK (coverage_radius_m > 0),
    flow_rate_l_min NUMERIC(10,2) NOT NULL CHECK (flow_rate_l_min > 0),
    efficiency NUMERIC(5,4) NOT NULL DEFAULT 0.85 CHECK (efficiency > 0 AND efficiency <= 1),
    operational_status TEXT NOT NULL DEFAULT 'Idle' CHECK (operational_status IN ('Idle', 'Active', 'Unavailable', 'Faulty', 'Maintenance')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 3. Simulation Jobs and Immutable Config Snapshots
CREATE TABLE IF NOT EXISTS simulation_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    farm_id UUID NOT NULL REFERENCES farms(id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Draft' CHECK (status IN ('Draft', 'Queued', 'Running', 'Paused', 'Completed', 'Failed', 'Cancelled')),
    research_outcome TEXT NOT NULL DEFAULT 'Not Evaluated' CHECK (research_outcome IN ('Not Evaluated', 'Passed', 'Failed Validation', 'Completed with Warnings')),
    algorithm TEXT NOT NULL DEFAULT 'proposed' CHECK (algorithm IN ('proposed', 'fixed_schedule', 'soil_threshold')),
    random_seed INTEGER NOT NULL DEFAULT 42,
    start_sim_time TIMESTAMPTZ NOT NULL,
    duration_days INTEGER NOT NULL DEFAULT 7 CHECK (duration_days >= 1 AND duration_days <= 30),
    tick_minutes INTEGER NOT NULL DEFAULT 5 CHECK (tick_minutes IN (5, 10, 15, 30, 60)),
    current_tick INTEGER NOT NULL DEFAULT 0 CHECK (current_tick >= 0),
    total_ticks INTEGER NOT NULL CHECK (total_ticks > 0),
    current_sim_time TIMESTAMPTZ NOT NULL,
    sim_speed NUMERIC(6,2) NOT NULL DEFAULT 1.0 CHECK (sim_speed > 0),
    initial_water_budget_l NUMERIC(14,3) NOT NULL CHECK (initial_water_budget_l >= 0),
    max_pump_capacity_l_min NUMERIC(10,2) NOT NULL CHECK (max_pump_capacity_l_min > 0),
    forecast_horizon_hours INTEGER NOT NULL DEFAULT 12 CHECK (forecast_horizon_hours >= 1 AND forecast_horizon_hours <= 48),
    weather_profile TEXT NOT NULL DEFAULT 'temperate_mixed',
    weather_events_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    fault_config_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    model_versions_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    locked_by TEXT,
    locked_at TIMESTAMPTZ,
    execution_time_sec DOUBLE PRECISION,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS job_field_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    snapshot_json JSONB NOT NULL,
    operational_status TEXT NOT NULL DEFAULT 'Available',
    water_status TEXT NOT NULL DEFAULT 'Healthy'
);

CREATE TABLE IF NOT EXISTS job_sensor_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sensor_id UUID NOT NULL,
    field_id UUID,
    snapshot_json JSONB NOT NULL,
    validity_status TEXT NOT NULL DEFAULT 'Valid',
    reliability_score NUMERIC(5,2) NOT NULL DEFAULT 100.0
);

CREATE TABLE IF NOT EXISTS job_sprinkler_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sprinkler_id UUID NOT NULL,
    field_id UUID NOT NULL,
    snapshot_json JSONB NOT NULL,
    operational_status TEXT NOT NULL DEFAULT 'Idle'
);

CREATE TABLE IF NOT EXISTS job_checkpoints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    tick INTEGER NOT NULL CHECK (tick >= 0),
    sim_time TIMESTAMPTZ NOT NULL,
    state_blob JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (job_id, tick)
);

CREATE TABLE IF NOT EXISTS job_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'info' CHECK (severity IN ('info', 'warning', 'critical')),
    field_id UUID,
    message TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS job_results (
    job_id UUID PRIMARY KEY REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    summary_json JSONB NOT NULL,
    field_summaries_json JSONB NOT NULL,
    metrics_json JSONB NOT NULL,
    plots_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 4. Environmental, Sensor, and ML Telemetry (job-scoped)
CREATE TABLE IF NOT EXISTS weather_observations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    field_id UUID,
    condition TEXT NOT NULL,
    temperature_c DOUBLE PRECISION NOT NULL,
    humidity_pct DOUBLE PRECISION NOT NULL,
    rainfall_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    wind_speed_ms DOUBLE PRECISION NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS weather_forecasts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    issued_tick INTEGER NOT NULL,
    issued_at TIMESTAMPTZ NOT NULL,
    target_sim_time TIMESTAMPTZ NOT NULL,
    horizon_hours INTEGER NOT NULL,
    expected_rainfall_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    forecast_temp_c DOUBLE PRECISION NOT NULL,
    forecast_humidity_pct DOUBLE PRECISION NOT NULL,
    forecast_wind_ms DOUBLE PRECISION NOT NULL,
    confidence NUMERIC(5,4) NOT NULL CHECK (confidence >= 0 AND confidence <= 1)
);

CREATE TABLE IF NOT EXISTS field_state_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    true_vwc DOUBLE PRECISION NOT NULL,
    estimated_vwc DOUBLE PRECISION,
    etc_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    effective_rainfall_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    effective_irrigation_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    runoff_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    deep_percolation_mm DOUBLE PRECISION NOT NULL DEFAULT 0,
    water_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sensor_id UUID NOT NULL,
    field_id UUID,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    observed_value DOUBLE PRECISION,
    true_value DOUBLE PRECISION NOT NULL,
    unit TEXT NOT NULL,
    is_missing BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS sensor_predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sensor_id UUID NOT NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    expected_value DOUBLE PRECISION NOT NULL,
    lower_bound DOUBLE PRECISION NOT NULL,
    upper_bound DOUBLE PRECISION NOT NULL,
    uncertainty DOUBLE PRECISION NOT NULL,
    validity_label TEXT NOT NULL CHECK (validity_label IN ('VALID', 'INVALID')),
    validity_probability DOUBLE PRECISION NOT NULL,
    confidence DOUBLE PRECISION NOT NULL,
    reliability_score NUMERIC(5,2) NOT NULL CHECK (reliability_score >= 0 AND reliability_score <= 100),
    supporting_evidence JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS sensor_reliability_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sensor_id UUID NOT NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    reliability_score NUMERIC(5,2) NOT NULL,
    band TEXT NOT NULL CHECK (band IN ('Reliable', 'Degraded', 'Unreliable', 'Critical'))
);

CREATE TABLE IF NOT EXISTS injected_sensor_faults (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sensor_id UUID NOT NULL,
    field_id UUID,
    fault_type TEXT NOT NULL,
    severity DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    start_tick INTEGER NOT NULL,
    end_tick INTEGER NOT NULL,
    params_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS detected_sensor_faults (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    sensor_id UUID NOT NULL,
    field_id UUID,
    fault_type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    status TEXT NOT NULL DEFAULT 'Detected' CHECK (status IN ('Detected', 'Acknowledged', 'Under Verification', 'Resolved')),
    detection_tick INTEGER NOT NULL,
    detection_time TIMESTAMPTZ NOT NULL,
    resolution_tick INTEGER,
    resolution_time TIMESTAMPTZ,
    reliability_score NUMERIC(5,2) NOT NULL,
    observed_value DOUBLE PRECISION,
    expected_value DOUBLE PRECISION,
    expected_lower DOUBLE PRECISION,
    expected_upper DOUBLE PRECISION,
    supporting_evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    possible_cause TEXT NOT NULL,
    suggested_solution TEXT NOT NULL,
    irrigation_impact TEXT NOT NULL
);

-- 5. Irrigation Decisions, Schedules, Allocations
CREATE TABLE IF NOT EXISTS irrigation_recommendations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    estimated_vwc DOUBLE PRECISION,
    predicted_future_vwc DOUBLE PRECISION,
    target_vwc DOUBLE PRECISION NOT NULL,
    water_deficit_l DOUBLE PRECISION NOT NULL DEFAULT 0,
    estimated_requirement_l DOUBLE PRECISION NOT NULL DEFAULT 0,
    priority_score DOUBLE PRECISION NOT NULL DEFAULT 0,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0,
    sensor_validity TEXT NOT NULL,
    weather_influence TEXT NOT NULL,
    recommended_start TIMESTAMPTZ,
    recommended_duration_min DOUBLE PRECISION NOT NULL DEFAULT 0,
    allocated_volume_l DOUBLE PRECISION NOT NULL DEFAULT 0,
    decision_status TEXT NOT NULL,
    explanation TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS irrigation_decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('WATER_GIVEN', 'NO_WATER_NEEDED', 'REVIEW_REQUIRED', 'UNAVAILABLE', 'INSUFFICIENT_WATER', 'FROZEN_BY_RAIN')),
    reason TEXT NOT NULL,
    fallback_used BOOLEAN NOT NULL DEFAULT FALSE,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS irrigation_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Scheduled', 'Active', 'Paused', 'Frozen', 'Completed', 'Cancelled', 'Failed')),
    scheduled_start_tick INTEGER NOT NULL,
    scheduled_end_tick INTEGER NOT NULL,
    scheduled_start TIMESTAMPTZ NOT NULL,
    scheduled_end TIMESTAMPTZ NOT NULL,
    actual_start TIMESTAMPTZ,
    actual_end TIMESTAMPTZ,
    active_flow_l_min NUMERIC(10,2) NOT NULL CHECK (active_flow_l_min > 0),
    allocated_liters NUMERIC(14,3) NOT NULL CHECK (allocated_liters >= 0),
    consumed_liters NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (consumed_liters >= 0),
    reason TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS irrigation_allocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    schedule_id UUID REFERENCES irrigation_schedules(id) ON DELETE CASCADE,
    requested_liters NUMERIC(14,3) NOT NULL CHECK (requested_liters >= 0),
    allocated_liters NUMERIC(14,3) NOT NULL CHECK (allocated_liters >= 0),
    priority_score DOUBLE PRECISION NOT NULL,
    explanation TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS irrigation_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    schedule_id UUID REFERENCES irrigation_schedules(id) ON DELETE SET NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    event_type TEXT NOT NULL,
    volume_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    details TEXT NOT NULL DEFAULT ''
);

-- 6. Water Accounting: Reservations, Irrigation Ledger, Tank Ledger
CREATE TABLE IF NOT EXISTS water_reservations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    schedule_id UUID NOT NULL REFERENCES irrigation_schedules(id) ON DELETE CASCADE,
    allocation_id UUID REFERENCES irrigation_allocations(id) ON DELETE SET NULL,
    reserved_liters NUMERIC(14,3) NOT NULL CHECK (reserved_liters >= 0),
    consumed_liters NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (consumed_liters >= 0),
    released_liters NUMERIC(14,3) NOT NULL DEFAULT 0 CHECK (released_liters >= 0),
    status TEXT NOT NULL DEFAULT 'Reserved' CHECK (status IN ('Reserved', 'Partially Consumed', 'Released', 'Consumed', 'Cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (consumed_liters + released_liters <= reserved_liters + 0.001)
);

CREATE TABLE IF NOT EXISTS irrigation_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID,
    schedule_id UUID,
    allocation_id UUID,
    idempotency_key TEXT NOT NULL,
    event_tick INTEGER NOT NULL,
    event_timestamp TIMESTAMPTZ NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN (
        'Allocation Created', 'Reservation Increased', 'Reservation Reduced',
        'Reservation Released', 'Irrigation Started', 'Irrigation Paused',
        'Irrigation Resumed', 'Irrigation Frozen', 'Water Consumed',
        'Irrigation Completed', 'Allocation Cancelled', 'Water Reallocated',
        'Correction Entry'
    )),
    requested_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    reserved_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    released_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    reallocated_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    consumed_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    previous_status TEXT NOT NULL DEFAULT '',
    updated_status TEXT NOT NULL DEFAULT '',
    source_field_id UUID,
    destination_field_id UUID,
    reason TEXT NOT NULL,
    related_decision_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (job_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS tank_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    idempotency_key TEXT NOT NULL,
    event_tick INTEGER NOT NULL,
    event_timestamp TIMESTAMPTZ NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN (
        'Initial Balance', 'Replenishment', 'Inflow', 'Reservation',
        'Reservation Release', 'Physical Consumption', 'Tank Loss', 'Correction Entry'
    )),
    delta_physical_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    delta_reserved_liters NUMERIC(14,3) NOT NULL DEFAULT 0,
    physical_balance_after NUMERIC(14,3) NOT NULL CHECK (physical_balance_after >= 0),
    reserved_balance_after NUMERIC(14,3) NOT NULL CHECK (reserved_balance_after >= 0),
    available_unreserved_after NUMERIC(14,3) NOT NULL CHECK (available_unreserved_after >= 0),
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (reserved_balance_after <= physical_balance_after + 0.001),
    UNIQUE (job_id, idempotency_key)
);

-- 7. Machine Learning and Research Benchmarks
CREATE TABLE IF NOT EXISTS model_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    component TEXT NOT NULL CHECK (component IN ('sensor_validity', 'expected_range', 'soil_moisture_forecast')),
    model_name TEXT NOT NULL,
    version TEXT NOT NULL,
    artifact_path TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    training_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (component, model_name, version)
);

CREATE TABLE IF NOT EXISTS model_evaluations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    model_version_id UUID REFERENCES model_versions(id) ON DELETE CASCADE,
    component TEXT NOT NULL,
    model_name TEXT NOT NULL,
    dataset_split TEXT NOT NULL DEFAULT 'test',
    metrics_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS soil_moisture_predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
    field_id UUID NOT NULL,
    tick INTEGER NOT NULL,
    sim_time TIMESTAMPTZ NOT NULL,
    horizon_hours INTEGER NOT NULL,
    with_weather BOOLEAN NOT NULL DEFAULT TRUE,
    assumes_planned_irrigation BOOLEAN NOT NULL DEFAULT FALSE,
    predicted_vwc DOUBLE PRECISION NOT NULL,
    lower_vwc DOUBLE PRECISION NOT NULL,
    upper_vwc DOUBLE PRECISION NOT NULL,
    trend TEXT NOT NULL,
    hours_to_critical DOUBLE PRECISION,
    model_version TEXT NOT NULL,
    factors_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS benchmark_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    farm_id UUID NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
    scenario_name TEXT NOT NULL,
    seeds_json JSONB NOT NULL,
    config_json JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'Completed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS benchmark_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    benchmark_run_id UUID NOT NULL REFERENCES benchmark_runs(id) ON DELETE CASCADE,
    algorithm TEXT NOT NULL,
    seed INTEGER NOT NULL,
    metrics_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Indexes for query performance
CREATE INDEX IF NOT EXISTS idx_farms_owner ON farms(owner_id);
CREATE INDEX IF NOT EXISTS idx_fields_farm ON fields(farm_id);
CREATE INDEX IF NOT EXISTS idx_sensors_farm ON sensors(farm_id);
CREATE INDEX IF NOT EXISTS idx_sprinklers_farm ON sprinklers(farm_id);
CREATE INDEX IF NOT EXISTS idx_jobs_owner_status ON simulation_jobs(owner_id, status);
CREATE INDEX IF NOT EXISTS idx_job_events_job_tick ON job_events(job_id, tick);
CREATE INDEX IF NOT EXISTS idx_sensor_readings_job_tick ON sensor_readings(job_id, sensor_id, tick);
CREATE INDEX IF NOT EXISTS idx_field_state_job_tick ON field_state_history(job_id, field_id, tick);
CREATE INDEX IF NOT EXISTS idx_irrigation_ledger_job ON irrigation_ledger(job_id, event_tick);
CREATE INDEX IF NOT EXISTS idx_tank_ledger_job ON tank_ledger(job_id, event_tick);
