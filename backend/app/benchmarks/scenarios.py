from __future__ import annotations

import copy
import statistics
import uuid
from typing import Any

from app.ml.models import ModelRegistry
from app.reports.generator import generate_benchmark_plot
from app.simulation.engine import SimulationEngine


def build_mandatory_scenarios(farm_bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Defines the 20 canonical reproducible research & validation scenarios from Section 41.
    """
    fields = farm_bundle["fields"]
    sm_sensors = [s for s in farm_bundle["sensors"] if s["sensor_type"] == "soil_moisture"]
    f0 = fields[0]["id"] if fields else ""
    s0 = sm_sensors[0]["id"] if len(sm_sensors) > 0 else ""
    s1 = sm_sensors[1]["id"] if len(sm_sensors) > 1 else s0
    s2 = sm_sensors[2]["id"] if len(sm_sensors) > 2 else s0

    return [
        {
            "id": "scenario_01_normal",
            "name": "01. Normal Conditions",
            "description": "Reliable sensors, temperate climate, sufficient 2,500 L water budget.",
            "config": {"duration_days": 5, "initial_water_budget_l": 2500.0, "weather_profile": "temperate_mixed", "fault_config": [], "weather_events": []},
            "expected": "Standard reliability-aware irrigation decisions; 100% ledger reconciliation.",
        },
        {
            "id": "scenario_02_heavy_rainfall",
            "name": "02. Heavy Rainfall",
            "description": "Scheduled heavy rainfall suppresses unnecessary irrigation.",
            "config": {"duration_days": 5, "initial_water_budget_l": 1500.0, "weather_profile": "cloudy_humid", "weather_events": [{"start_tick": 24, "end_tick": 60, "condition": "heavy_rain", "rainfall_mm_per_hour": 16.0, "unexpected": False}], "fault_config": []},
            "expected": "Forecast rain reduces/postpones irrigation demand.",
        },
        {
            "id": "scenario_03_faulty_sensor",
            "name": "03. Faulty Sensor (Spike + Stuck)",
            "description": "Injected spike and stuck readings on primary soil moisture sensor.",
            "config": {"duration_days": 5, "initial_water_budget_l": 1500.0, "weather_profile": "temperate_mixed", "fault_config": [{"sensor_id": s0, "fault_type": "spike", "start_tick": 12, "end_tick": 96, "severity": 1.4}]},
            "expected": "Fault detected; review/fallback triggered instead of blind irrigation.",
        },
        {
            "id": "scenario_04_missing_data",
            "name": "04. Missing Sensor Data",
            "description": "Disconnection fault drops telemetry on sensor.",
            "config": {"duration_days": 4, "initial_water_budget_l": 1200.0, "weather_profile": "temperate_mixed", "fault_config": [{"sensor_id": s0, "fault_type": "missing", "start_tick": 18, "end_tick": 110, "severity": 1.0}]},
            "expected": "Missing readings flagged OFFLINE/INVALID without crash.",
        },
        {
            "id": "scenario_05_noisy_data",
            "name": "05. Noisy Sensor Data",
            "description": "Elevated random sensor noise on soil moisture sensor.",
            "config": {"duration_days": 4, "initial_water_budget_l": 1200.0, "weather_profile": "temperate_mixed", "fault_config": [{"sensor_id": s0, "fault_type": "noise", "start_tick": 10, "end_tick": 100, "severity": 1.6}]},
            "expected": "Reliability score drops into Degraded/Unreliable band.",
        },
        {
            "id": "scenario_06_limited_water",
            "name": "06. Limited Water Budget",
            "description": "Scarce 600 L tank forcing priority-based allocation under hot/dry weather.",
            "config": {"duration_days": 5, "initial_water_budget_l": 600.0, "weather_profile": "hot_dry", "fault_config": []},
            "expected": "Critical fields prioritized; zero budget violations.",
        },
        {
            "id": "scenario_07_recent_irrigation",
            "name": "07. Recent Irrigation",
            "description": "Cooldown prevents redundant repeated irrigation right after watering.",
            "config": {"duration_days": 3, "initial_water_budget_l": 1500.0, "weather_profile": "sunny", "fault_config": []},
            "expected": "No immediate duplicate irrigation cycles within cooldown window.",
        },
        {
            "id": "scenario_08_competing_fields",
            "name": "08. Multiple Fields Competing",
            "description": "Dry conditions across 6 zones competing for 1,000 L & 120 L/min pump.",
            "config": {"duration_days": 5, "initial_water_budget_l": 1000.0, "weather_profile": "hot_dry", "fault_config": []},
            "expected": "Constrained LP optimizer allocates within tank and pump bounds.",
        },
        {
            "id": "scenario_09_rain_after_alloc",
            "name": "09. Rainfall After Allocation Before Irrigation",
            "description": "Unexpected rain over Field A triggers schedule freeze & water reallocation.",
            "config": {"duration_days": 4, "initial_water_budget_l": 900.0, "weather_profile": "hot_dry", "weather_events": [{"start_tick": 7, "end_tick": 24, "condition": "heavy_rain", "rainfall_mm_per_hour": 22.0, "field_ids": [f0], "unexpected": True}], "fault_config": []},
            "expected": "Field A schedule frozen, unconsumed reservation released and reallocated.",
        },
        {
            "id": "scenario_10_rain_during_irrigation",
            "name": "10. Rainfall During Active Irrigation",
            "description": "Unexpected rain begins mid-cycle, freezing remaining unconsumed reservation.",
            "config": {"duration_days": 4, "initial_water_budget_l": 1000.0, "weather_profile": "hot_dry", "weather_events": [{"start_tick": 9, "end_tick": 28, "condition": "heavy_rain", "rainfall_mm_per_hour": 20.0, "field_ids": [f0], "unexpected": True}], "fault_config": []},
            "expected": "Already-consumed water preserved; remaining reserved water released.",
        },
        {
            "id": "scenario_11_fault_during_irrigation",
            "name": "11. Sensor Failure During Irrigation",
            "description": "Both soil moisture sensors on Field A fail mid-job.",
            "config": {"duration_days": 4, "initial_water_budget_l": 1200.0, "weather_profile": "hot_dry", "fault_config": [{"sensor_id": s0, "fault_type": "impossible", "start_tick": 12, "end_tick": 96}, {"sensor_id": s1, "fault_type": "disconnection", "start_tick": 12, "end_tick": 96}]},
            "expected": "Active schedule frozen and field flagged Review Required.",
        },
        {
            "id": "scenario_12_sprinkler_failure",
            "name": "12. Sprinkler Failure",
            "description": "Field sprinklers offline/faulty block field availability.",
            "config": {"duration_days": 3, "initial_water_budget_l": 1000.0, "weather_profile": "sunny", "fault_config": []},
            "expected": "Availability check reports non-operational sprinklers.",
        },
        {
            "id": "scenario_13_replenishment",
            "name": "13. Unexpected Water Replenishment",
            "description": "Mid-job 800 L tank replenishment increases available unreserved water.",
            "config": {"duration_days": 5, "initial_water_budget_l": 500.0, "weather_profile": "hot_dry", "water_replenishments": [{"tick": 144, "amount_liters": 800.0, "reason": "Emergency tanker refill"}]},
            "expected": "Tank ledger records replenishment and unlocks deferred irrigation.",
        },
        {
            "id": "scenario_14_tank_depletion",
            "name": "14. Complete Tank Depletion",
            "description": "Very small 250 L tank depletes cleanly without negative balance.",
            "config": {"duration_days": 4, "initial_water_budget_l": 250.0, "weather_profile": "hot_dry", "fault_config": []},
            "expected": "Physical balance hits >= 0 and halts further allocations.",
        },
        {
            "id": "scenario_15_forecast_shifts",
            "name": "15. Repeated Forecast Changes",
            "description": "Multiple intermittent storms test forecast hysteresis.",
            "config": {"duration_days": 5, "initial_water_budget_l": 1200.0, "weather_profile": "monsoon_rain", "weather_events": [{"start_tick": 40, "end_tick": 52, "condition": "heavy_rain", "rainfall_mm_per_hour": 14.0, "unexpected": True}, {"start_tick": 140, "end_tick": 156, "condition": "light_rain", "rainfall_mm_per_hour": 6.0, "unexpected": False}]},
            "expected": "Cooldown prevents thrashing reallocations.",
        },
        {
            "id": "scenario_16_field_unavailable",
            "name": "16. Field Unavailable (Maintenance)",
            "description": "Field placed in Maintenance status is skipped during allocation.",
            "config": {"duration_days": 3, "initial_water_budget_l": 1000.0, "weather_profile": "sunny", "maintenance_field_ids": [f0]},
            "expected": "Field skipped with explicit maintenance unavailability reason.",
        },
        {
            "id": "scenario_17_multiple_invalid",
            "name": "17. Multiple Invalid Sensors",
            "description": "Simultaneous drift and spike faults across multiple fields.",
            "config": {"duration_days": 4, "initial_water_budget_l": 1200.0, "weather_profile": "temperate_mixed", "fault_config": [{"sensor_id": s0, "fault_type": "drift", "start_tick": 10, "end_tick": 120}, {"sensor_id": s2, "fault_type": "spike", "start_tick": 20, "end_tick": 100}]},
            "expected": "Each fault independently detected and logged.",
        },
        {
            "id": "scenario_18_no_trustworthy",
            "name": "18. No Trustworthy Sensor Data on Zone",
            "description": "All soil sensors on Field A invalid -> water withheld.",
            "config": {"duration_days": 3, "initial_water_budget_l": 1200.0, "weather_profile": "hot_dry", "fault_config": [{"sensor_id": s0, "fault_type": "impossible", "start_tick": 0, "end_tick": 288}, {"sensor_id": s1, "fault_type": "missing", "start_tick": 0, "end_tick": 288}]},
            "expected": "Decision set to REVIEW_REQUIRED and zero water given to Field A.",
        },
        {
            "id": "scenario_19_long_duration",
            "name": "19. Long-Duration Simulation (14 Days)",
            "description": "Multi-week simulation verifying stability and throughput.",
            "config": {"duration_days": 14, "initial_water_budget_l": 3500.0, "weather_profile": "temperate_mixed", "fault_config": [{"sensor_id": s0, "fault_type": "intermittent", "start_tick": 200, "end_tick": 500}]},
            "expected": "Full 14-day run reconciles with zero drift.",
        },
        {
            "id": "scenario_20_checkpoint_restore",
            "name": "20. Interrupted and Restored Job",
            "description": "Checkpoint export & deterministic continuation equivalence check.",
            "config": {"duration_days": 3, "initial_water_budget_l": 1000.0, "weather_profile": "temperate_mixed", "fault_config": []},
            "expected": "Checkpointed job resumes deterministically.",
        },
    ]


def run_comparative_benchmark(
    farm_bundle: dict[str, Any],
    base_config: dict[str, Any],
    seeds: list[int] | None = None,
    scenario_name: str = "Multi-Seed Comparative Evaluation",
    model_registry: ModelRegistry | None = None,
) -> dict[str, Any]:
    """
    Runs Baseline A (fixed_schedule), Baseline B (soil_threshold), and Method C (proposed)
    across identical farm snapshots, weather seeds, water budgets, and fault configurations.
    """
    seed_list = seeds or [42, 101, 202]
    algorithms = ["fixed_schedule", "soil_threshold", "proposed"]
    per_run: list[dict[str, Any]] = []
    reg = model_registry or ModelRegistry()

    for algo in algorithms:
        for sd in seed_list:
            cfg = copy.deepcopy(base_config)
            cfg["algorithm"] = algo
            cfg["random_seed"] = sd
            cfg.setdefault("duration_days", 7)
            cfg.setdefault("tick_minutes", 15)  # 15-min benchmark tick for fast reproducible multi-seed runs
            cfg.setdefault("initial_water_budget_l", 1000.0)

            fields_copy = copy.deepcopy(farm_bundle["fields"])
            for fid_m in cfg.get("maintenance_field_ids", []):
                for fld in fields_copy:
                    if fld["id"] == fid_m:
                        fld["operational_status"] = "Maintenance"

            eng = SimulationEngine(
                job_id=f"bench-{algo}-{sd}-{uuid.uuid4().hex[:6]}",
                farm_snapshot=farm_bundle["farm"],
                fields_snapshot=fields_copy,
                sensors_snapshot=farm_bundle["sensors"],
                sprinklers_snapshot=farm_bundle["sprinklers"],
                tanks_snapshot=farm_bundle.get("tanks", []),
                config=cfg,
                model_registry=reg,
            )
            res = eng.run_until_complete()
            irr_m = res["metrics"]["irrigation"]
            cls_m = res["metrics"]["classification"]
            per_run.append({
                "algorithm": algo,
                "seed": sd,
                "water_consumed_l": irr_m["total_water_consumed_l"],
                "unnecessary_irrigation_ticks": irr_m["unnecessary_irrigation_ticks"],
                "missed_irrigation_ticks": irr_m["missed_irrigation_ticks"],
                "unmet_water_demand_l": irr_m["unmet_water_demand_l"],
                "target_compliance_pct": irr_m["avg_target_compliance_pct"],
                "critical_duration_min": irr_m["total_critical_duration_min"],
                "reallocations_count": irr_m["reallocations_count"],
                "water_budget_violations": irr_m["water_budget_violations"],
                "fault_f1": cls_m["f1_score"],
                "execution_time_sec": res["summary"]["execution_time_sec"],
            })

    aggregated: list[dict[str, Any]] = []
    for algo in algorithms:
        rows = [r for r in per_run if r["algorithm"] == algo]
        aggregated.append({
            "algorithm": algo,
            "runs": len(rows),
            "mean_water_consumed_l": round(statistics.mean(r["water_consumed_l"] for r in rows), 2),
            "std_water_consumed_l": round(statistics.pstdev(r["water_consumed_l"] for r in rows), 2),
            "mean_unnecessary_irrigation_ticks": round(statistics.mean(r["unnecessary_irrigation_ticks"] for r in rows), 2),
            "mean_missed_irrigation_ticks": round(statistics.mean(r["missed_irrigation_ticks"] for r in rows), 2),
            "mean_unmet_water_demand_l": round(statistics.mean(r["unmet_water_demand_l"] for r in rows), 2),
            "mean_target_compliance_pct": round(statistics.mean(r["target_compliance_pct"] for r in rows), 2),
            "mean_critical_duration_min": round(statistics.mean(r["critical_duration_min"] for r in rows), 2),
            "mean_reallocations": round(statistics.mean(r["reallocations_count"] for r in rows), 2),
            "budget_violations": sum(r["water_budget_violations"] for r in rows),
            "mean_fault_f1": round(statistics.mean(r["fault_f1"] for r in rows), 4),
        })

    bench_id = str(uuid.uuid4())
    plot_path = generate_benchmark_plot(bench_id, aggregated)
    return {
        "id": bench_id,
        "scenario_name": scenario_name,
        "seeds": seed_list,
        "aggregated": aggregated,
        "per_run": per_run,
        "plot_path": plot_path,
    }
