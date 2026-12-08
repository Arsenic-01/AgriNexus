-- Apollo AgriNexus: Row Level Security (RLS) & Atomic Ledger Functions

-- Enable RLS on tenant-owned tables
ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE farms ENABLE ROW LEVEL SECURITY;
ALTER TABLE fields ENABLE ROW LEVEL SECURITY;
ALTER TABLE water_tanks ENABLE ROW LEVEL SECURITY;
ALTER TABLE sensors ENABLE ROW LEVEL SECURITY;
ALTER TABLE sprinklers ENABLE ROW LEVEL SECURITY;
ALTER TABLE simulation_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE irrigation_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE tank_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE benchmark_runs ENABLE ROW LEVEL SECURITY;

-- Profiles: users read/update own profile; admins read all
CREATE POLICY profiles_self_select ON profiles
    FOR SELECT USING (auth.uid() = id OR EXISTS (SELECT 1 FROM profiles p WHERE p.id = auth.uid() AND p.role = 'admin'));
CREATE POLICY profiles_self_update ON profiles
    FOR UPDATE USING (auth.uid() = id);

-- Farms & child config tables: owner isolation
CREATE POLICY farms_owner_all ON farms
    FOR ALL USING (auth.uid() = owner_id) WITH CHECK (auth.uid() = owner_id);

CREATE POLICY fields_owner_all ON fields
    FOR ALL USING (EXISTS (SELECT 1 FROM farms f WHERE f.id = fields.farm_id AND f.owner_id = auth.uid()))
    WITH CHECK (EXISTS (SELECT 1 FROM farms f WHERE f.id = fields.farm_id AND f.owner_id = auth.uid()));

CREATE POLICY tanks_owner_all ON water_tanks
    FOR ALL USING (EXISTS (SELECT 1 FROM farms f WHERE f.id = water_tanks.farm_id AND f.owner_id = auth.uid()))
    WITH CHECK (EXISTS (SELECT 1 FROM farms f WHERE f.id = water_tanks.farm_id AND f.owner_id = auth.uid()));

CREATE POLICY sensors_owner_all ON sensors
    FOR ALL USING (EXISTS (SELECT 1 FROM farms f WHERE f.id = sensors.farm_id AND f.owner_id = auth.uid()))
    WITH CHECK (EXISTS (SELECT 1 FROM farms f WHERE f.id = sensors.farm_id AND f.owner_id = auth.uid()));

CREATE POLICY sprinklers_owner_all ON sprinklers
    FOR ALL USING (EXISTS (SELECT 1 FROM farms f WHERE f.id = sprinklers.farm_id AND f.owner_id = auth.uid()))
    WITH CHECK (EXISTS (SELECT 1 FROM farms f WHERE f.id = sprinklers.farm_id AND f.owner_id = auth.uid()));

-- Jobs & job-scoped artifacts: owner isolation
CREATE POLICY jobs_owner_all ON simulation_jobs
    FOR ALL USING (auth.uid() = owner_id) WITH CHECK (auth.uid() = owner_id);

CREATE POLICY job_events_owner_select ON job_events
    FOR SELECT USING (EXISTS (SELECT 1 FROM simulation_jobs j WHERE j.id = job_events.job_id AND j.owner_id = auth.uid()));

CREATE POLICY job_results_owner_select ON job_results
    FOR SELECT USING (EXISTS (SELECT 1 FROM simulation_jobs j WHERE j.id = job_results.job_id AND j.owner_id = auth.uid()));

CREATE POLICY irrigation_ledger_owner_select ON irrigation_ledger
    FOR SELECT USING (EXISTS (SELECT 1 FROM simulation_jobs j WHERE j.id = irrigation_ledger.job_id AND j.owner_id = auth.uid()));

CREATE POLICY tank_ledger_owner_select ON tank_ledger
    FOR SELECT USING (EXISTS (SELECT 1 FROM simulation_jobs j WHERE j.id = tank_ledger.job_id AND j.owner_id = auth.uid()));

CREATE POLICY benchmarks_owner_all ON benchmark_runs
    FOR ALL USING (auth.uid() = owner_id) WITH CHECK (auth.uid() = owner_id);

-- Atomic Tank Reservation PL/pgSQL Function
CREATE OR REPLACE FUNCTION atomic_reserve_water(
    p_job_id UUID,
    p_field_id UUID,
    p_schedule_id UUID,
    p_allocation_id UUID,
    p_amount_l NUMERIC,
    p_tick INTEGER,
    p_ts TIMESTAMPTZ,
    p_idempotency_key TEXT,
    p_reason TEXT
) RETURNS BOOLEAN
LANGUAGE plpgsql
AS $$
DECLARE
    v_phys NUMERIC(14,3);
    v_res NUMERIC(14,3);
    v_avail NUMERIC(14,3);
BEGIN
    IF p_amount_l <= 0 THEN
        RETURN FALSE;
    END IF;

    -- Lock latest tank ledger row for job
    SELECT physical_balance_after, reserved_balance_after
      INTO v_phys, v_res
      FROM tank_ledger
     WHERE job_id = p_job_id
     ORDER BY event_tick DESC, created_at DESC
     LIMIT 1
     FOR UPDATE;

    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;

    v_avail := v_phys - v_res;
    IF v_avail < p_amount_l THEN
        RETURN FALSE;
    END IF;

    INSERT INTO water_reservations (job_id, field_id, schedule_id, allocation_id, reserved_liters, status)
    VALUES (p_job_id, p_field_id, p_schedule_id, p_allocation_id, p_amount_l, 'Reserved');

    INSERT INTO tank_ledger (
        job_id, idempotency_key, event_tick, event_timestamp, event_type,
        delta_physical_liters, delta_reserved_liters,
        physical_balance_after, reserved_balance_after, available_unreserved_after, reason
    ) VALUES (
        p_job_id, p_idempotency_key || ':tank', p_tick, p_ts, 'Reservation',
        0, p_amount_l,
        v_phys, v_res + p_amount_l, v_phys - (v_res + p_amount_l), p_reason
    );

    INSERT INTO irrigation_ledger (
        job_id, field_id, schedule_id, allocation_id, idempotency_key,
        event_tick, event_timestamp, event_type,
        requested_liters, reserved_liters, previous_status, updated_status, reason
    ) VALUES (
        p_job_id, p_field_id, p_schedule_id, p_allocation_id, p_idempotency_key || ':irr',
        p_tick, p_ts, 'Allocation Created',
        p_amount_l, p_amount_l, 'Pending', 'Reserved', p_reason
    );

    RETURN TRUE;
END;
$$;
