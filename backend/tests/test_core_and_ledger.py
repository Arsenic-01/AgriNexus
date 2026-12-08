from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest

from app.agriculture.geometry import analyze_sprinkler_coverage, point_in_polygon, polygon_area, polygons_overlap, rect_to_polygon
from app.agriculture.profiles import CROP_PROFILES, SOIL_PROFILES
from app.agriculture.water_balance import calculate_net_and_gross_demand_liters, step_root_zone_water_balance
from app.benchmarks.scenarios import build_mandatory_scenarios, run_comparative_benchmark
from app.core.state_machines import JobStatus, JOB_TRANSITIONS, ReservationStatus, ScheduleStatus, SCHEDULE_TRANSITIONS, validate_transition
from app.farms.generators import build_sample_farm
from app.irrigation.scheduler import IrrigationScheduler
from app.ledger.accounting import WaterLedgerSystem
from app.optimization.allocator import AllocationCandidate, FieldAvailabilityResult, FieldDemandAssessment, optimize_water_allocations
from app.simulation.engine import SimulationEngine


def test_geometry_overlap_and_unique_sprinkler_coverage() -> None:
    p1 = rect_to_polygon(0, 0, 20, 20)
    p2 = rect_to_polygon(20, 0, 20, 20)  # shared edge only -> no overlap
    p3 = rect_to_polygon(10, 10, 20, 20)  # interior overlap with p1 & p2
    assert polygon_area(p1) == pytest.approx(400.0)
    assert not polygons_overlap(p1, p2)
    assert polygons_overlap(p1, p3)
    assert point_in_polygon(10, 10, p1)
    assert not point_in_polygon(25, 10, p1)

    # Two identical overlapping sprinklers at center must NOT double-count coverage area
    sp_single = [{"id": "s1", "x_m": 10.0, "y_m": 10.0, "coverage_radius_m": 8.0, "flow_rate_l_min": 20.0, "operational_status": "Idle"}]
    sp_double = sp_single + [{"id": "s2", "x_m": 10.0, "y_m": 10.0, "coverage_radius_m": 8.0, "flow_rate_l_min": 20.0, "operational_status": "Idle"}]
    cov1 = analyze_sprinkler_coverage(p1, sp_single, grid_resolution=30)
    cov2 = analyze_sprinkler_coverage(p1, sp_double, grid_resolution=30)
    assert cov1["unique_covered_area_m2"] == pytest.approx(cov2["unique_covered_area_m2"], abs=1.0)
    assert cov2["overlap_area_m2"] > 100.0


def test_water_balance_conservation_and_demand_equations() -> None:
    crop = CROP_PROFILES["wheat"]
    soil = SOIL_PROFILES["loam"]
    res = step_root_zone_water_balance(
        current_vwc=0.20,
        crop=crop,
        soil=soil,
        growth_stage="mid",
        root_depth_m=0.8,
        area_m2=1000.0,
        rainfall_mm=0.0,
        applied_irrigation_liters=16000.0,  # 16 mm * 0.85 eff = 13.6 mm
        irrigation_efficiency=0.85,
        temperature_c=26.0,
        humidity_pct=55.0,
        wind_speed_ms=2.0,
        hour_of_day=12.0,
        dt_minutes=60.0,
    )
    assert 0.20 < res.new_vwc <= soil.saturation_point
    assert res.effective_irrigation_mm == pytest.approx(13.6, abs=0.01)

    net_l, gross_l = calculate_net_and_gross_demand_liters(
        estimated_vwc=0.20,
        target_vwc=0.29,
        root_depth_m=0.8,
        area_m2=1000.0,
        irrigation_efficiency=0.80,
        expected_effective_rainfall_mm=0.0,
    )
    # (0.29 - 0.20) * 0.8 * 1000 * 1000 = 72000 L net, 90000 L gross
    assert net_l == pytest.approx(72000.0, abs=1.0)
    assert gross_l == pytest.approx(90000.0, abs=1.0)


def test_state_machine_guards() -> None:
    assert validate_transition(JobStatus.DRAFT, JobStatus.RUNNING, JOB_TRANSITIONS, "Job") == JobStatus.RUNNING
    with pytest.raises(ValueError):
        validate_transition(JobStatus.COMPLETED, JobStatus.RUNNING, JOB_TRANSITIONS, "Job")
    with pytest.raises(ValueError):
        validate_transition(ScheduleStatus.COMPLETED, ScheduleStatus.ACTIVE, SCHEDULE_TRANSITIONS, "Schedule")


def test_ledger_invariants_and_flagship_rainfall_reallocation() -> None:
    """
    Verifies exact Section 29 flagship scenario:
    Physical tank 1000 L -> Field A (400 L), B (200 L), C (100 L), unreserved 300 L.
    Unexpected rain hits Field A -> Field A frozen, 400 L released, reallocated to Field B (+300 L -> 500 L).
    """
    t0 = datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)
    ledger = WaterLedgerSystem(job_id="job-realloc-test", initial_water_liters=1000.0, start_time=t0)
    sched = IrrigationScheduler(job_id="job-realloc-test", tick_minutes=5, cooldown_ticks=1)

    def _cand(fid: str, vol: float, prio: float) -> AllocationCandidate:
        return AllocationCandidate(
            field_id=fid, requested_liters=vol, allocated_liters=vol,
            priority_score=prio, active_flow_l_min=20.0, duration_minutes=vol / 20.0,
            explanation=f"Test alloc {vol} L",
        )

    sched.create_schedule_and_reserve(_cand("field-a", 400.0, 80.0), 1, t0, ledger, activate_immediately=False)
    sched.create_schedule_and_reserve(_cand("field-b", 200.0, 75.0), 1, t0, ledger, activate_immediately=False)
    sched.create_schedule_and_reserve(_cand("field-c", 100.0, 60.0), 1, t0, ledger, activate_immediately=False)

    assert ledger.physical_balance == pytest.approx(1000.0)
    assert ledger.reserved_balance == pytest.approx(700.0)
    assert ledger.available_unreserved == pytest.approx(300.0)

    # Unexpected rain hits field-a; field-b needs +300 L
    needy_b = FieldDemandAssessment(
        field_id="field-b", field_name="Field B", estimated_vwc=0.19, predicted_future_vwc=0.18,
        target_vwc=0.29, critical_vwc=0.18, net_demand_liters=255.0, gross_demand_liters=300.0,
        priority_score=88.0, sensor_validity="VALID", sensor_reliability=98.0, fallback_used=False,
        weather_influence="Dry", hours_since_last_irrigation=36.0, accumulated_unmet_liters=0.0,
        availability=FieldAvailabilityResult("field-b", True, [], [], 25.0, 0.85),
        explanation="Critical deficit",
    )
    events = sched.freeze_and_reallocate(
        source_field_id="field-a",
        trigger_reason="Unexpected rainfall over Field A",
        tick=5,
        sim_time=t0 + timedelta(minutes=25),
        ledger=ledger,
        needy_assessments=[needy_b],
        max_pump_capacity_l_min=120.0,
    )
    assert len(events) == 1
    assert events[0]["reallocated_liters"] == pytest.approx(300.0)
    assert ledger.field_outstanding_reserved("field-a") == pytest.approx(0.0)
    assert ledger.field_outstanding_reserved("field-b") == pytest.approx(500.0)
    assert ledger.field_outstanding_reserved("field-c") == pytest.approx(100.0)
    assert ledger.available_unreserved == pytest.approx(400.0)
    assert ledger.physical_balance == pytest.approx(1000.0)
    recon = ledger.reconcile()
    assert recon["is_reconciled"] is True


def test_cannot_consume_negative_or_exceed_tank() -> None:
    t0 = datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)
    ledger = WaterLedgerSystem("job-guard", 100.0, t0)
    with pytest.raises(ValueError):
        ledger.reserve("f1", "s1", None, 150.0, 150.0, 1, t0, "Too large")


def test_end_to_end_simulation_and_mandatory_scenarios() -> None:
    bundle = build_sample_farm("test-user")
    scenarios = build_mandatory_scenarios(bundle)
    assert len(scenarios) == 20

    # Run Scenario 18 (No Trustworthy Sensor Data on Field A -> REVIEW_REQUIRED, 0 L given to Field A)
    sc18 = next(s for s in scenarios if s["id"] == "scenario_18_no_trustworthy")
    cfg = dict(sc18["config"])
    cfg["tick_minutes"] = 15
    cfg["algorithm"] = "proposed"
    eng = SimulationEngine(
        job_id="test-sc18",
        farm_snapshot=bundle["farm"],
        fields_snapshot=bundle["fields"],
        sensors_snapshot=bundle["sensors"],
        sprinklers_snapshot=bundle["sprinklers"],
        tanks_snapshot=bundle["tanks"],
        config=cfg,
    )
    res = eng.run_until_complete()
    field_a_id = bundle["fields"][0]["id"]
    field_a_summary = next(fs for fs in res["field_summaries"] if fs["field_id"] == field_a_id)
    assert field_a_summary["water_consumed_l"] == 0.0
    assert res["metrics"]["ledger_reconciliation"]["is_reconciled"] is True
    assert any(d["decision"] == "REVIEW_REQUIRED" and d["field_id"] == field_a_id for d in eng.decision_rows)


def test_comparative_benchmark_runs_cleanly() -> None:
    bundle = build_sample_farm("test-user")
    bench = run_comparative_benchmark(
        farm_bundle=bundle,
        base_config={"duration_days": 2, "tick_minutes": 15, "initial_water_budget_l": 1000.0},
        seeds=[42],
        scenario_name="Quick Benchmark Test",
    )
    assert len(bench["aggregated"]) == 3
    assert all(row["budget_violations"] == 0 for row in bench["aggregated"])


def test_equitable_scarcity_allocation_avoids_starving_rice() -> None:
    """
    Under scarce tank capacity (1000 L vs 25k + 62k demand), proportional concave LP
    allocates meaningful shares to both Rice (38.1) and Wheat (44.6) instead of 985L vs 15L.
    """
    rice = FieldDemandAssessment(
        field_id="zone-rice", field_name="Zone A (Upland Rice)",
        estimated_vwc=0.282, predicted_future_vwc=0.288, target_vwc=0.36, critical_vwc=0.24,
        net_demand_liters=21267.0, gross_demand_liters=25020.4, priority_score=38.1,
        sensor_validity="VALID", sensor_reliability=100.0, fallback_used=False,
        weather_influence="Expected rainfall", hours_since_last_irrigation=72.0,
        accumulated_unmet_liters=0.0,
        availability=FieldAvailabilityResult("zone-rice", True, [], [], 45.8, 0.85),
        explanation="Rice deficit",
    )
    wheat = FieldDemandAssessment(
        field_id="zone-wheat", field_name="Zone B (Wheat)",
        estimated_vwc=0.173, predicted_future_vwc=0.185, target_vwc=0.29, critical_vwc=0.17,
        net_demand_liters=53232.0, gross_demand_liters=62626.2, priority_score=44.6,
        sensor_validity="VALID", sensor_reliability=100.0, fallback_used=False,
        weather_influence="Expected rainfall", hours_since_last_irrigation=72.0,
        accumulated_unmet_liters=0.0,
        availability=FieldAvailabilityResult("zone-wheat", True, [], [], 41.9, 0.85),
        explanation="Wheat deficit",
    )
    allocs = optimize_water_allocations(
        candidates=[rice, wheat],
        available_water_liters=1000.0,
        remaining_pump_capacity_l_min=120.0,
    )
    by_id = {a.field_id: a.allocated_liters for a in allocs}
    assert by_id["zone-wheat"] > by_id["zone-rice"]
    assert by_id["zone-rice"] >= 400.0
    assert by_id["zone-wheat"] + by_id["zone-rice"] == pytest.approx(1000.0, abs=1.0)
