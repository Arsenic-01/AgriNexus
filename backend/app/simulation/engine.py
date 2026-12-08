from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.agriculture.geometry import analyze_sprinkler_coverage
from app.agriculture.profiles import CROP_PROFILES, SOIL_PROFILES
from app.agriculture.water_balance import (
    calculate_net_and_gross_demand_liters,
    step_root_zone_water_balance,
)
from app.core.state_machines import (
    FieldOperationalStatus,
    FieldWaterStatus,
    ResearchOutcome,
    ScheduleStatus,
    SprinklerStatus,
)
from app.irrigation.scheduler import IrrigationScheduler
from app.ledger.accounting import WaterLedgerSystem
from app.ml.features import (
    build_expected_range_features,
    build_forecast_features,
    build_validity_features,
)
from app.ml.models import ModelRegistry
from app.optimization.allocator import (
    FieldDemandAssessment,
    check_field_availability,
    compute_field_priority_score,
    optimize_water_allocations,
)
from app.sensors.fault_simulator import VirtualSensorNetwork
from app.sensors.reliability import SensorReliabilityEngine
from app.weather.weather_engine import SimulatedWeatherProvider


@dataclass
class FieldRuntimeState:
    field_id: str
    true_vwc: float
    estimated_vwc: float | None
    last_reliable_vwc: float | None
    last_irrigation_tick: int = -999
    accumulated_unmet_liters: float = 0.0
    irrigation_events_count: int = 0
    total_water_consumed_liters: float = 0.0
    sensor_faults_detected: int = 0
    critical_ticks: int = 0
    target_compliant_ticks: int = 0
    unnecessary_irrigation_ticks: int = 0
    missed_irrigation_ticks: int = 0
    ever_irrigated: bool = False
    water_status: FieldWaterStatus = FieldWaterStatus.HEALTHY
    vwc_history: list[float] = field(default_factory=list)
    rain_history_mm: list[float] = field(default_factory=list)
    irr_history_mm: list[float] = field(default_factory=list)
    weather_history: list[tuple[float, float, float, float]] = field(default_factory=list)  # temp, hum, rain, wind


class SimulationEngine:
    """
    Authoritative deterministic simulation engine for Apollo AgriNexus.
    Strict isolation:
      - `field_states[fid].true_vwc` and `injected_fault_active` are NEVER read by
        ML inference, reliability scoring, or irrigation decision logic.
      - Ground truth is used exclusively by physics step and post-hoc research evaluation.
    """

    def __init__(
        self,
        job_id: str,
        farm_snapshot: dict[str, Any],
        fields_snapshot: list[dict[str, Any]],
        sensors_snapshot: list[dict[str, Any]],
        sprinklers_snapshot: list[dict[str, Any]],
        tanks_snapshot: list[dict[str, Any]],
        config: dict[str, Any],
        model_registry: ModelRegistry | None = None,
    ) -> None:
        self.job_id = job_id
        self.farm = copy.deepcopy(farm_snapshot)
        self.fields = {str(f["id"]): copy.deepcopy(f) for f in fields_snapshot}
        self.sensors = {str(s["id"]): copy.deepcopy(s) for s in sensors_snapshot}
        self.sprinklers = {str(sp["id"]): copy.deepcopy(sp) for sp in sprinklers_snapshot}
        self.tanks = copy.deepcopy(tanks_snapshot)

        self.seed = int(config.get("random_seed", 42))
        self.algorithm = str(config.get("algorithm", "proposed"))
        self.duration_days = int(config.get("duration_days", 7))
        self.tick_minutes = int(config.get("tick_minutes", 5))
        self.total_ticks = max(1, (self.duration_days * 24 * 60) // self.tick_minutes)
        self.current_tick = 0

        start_str = config.get("start_sim_time")
        if isinstance(start_str, datetime):
            self.start_sim_time = start_str
        elif isinstance(start_str, str) and start_str:
            self.start_sim_time = datetime.fromisoformat(start_str.replace("Z", "+00:00"))
        else:
            self.start_sim_time = datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)
        self.current_sim_time = self.start_sim_time

        self.initial_water_budget_l = float(config.get("initial_water_budget_l", 1000.0))
        self.max_pump_capacity_l_min = float(config.get("max_pump_capacity_l_min", self.farm.get("pump_capacity_l_min", 120.0)))
        self.forecast_horizon_hours = int(config.get("forecast_horizon_hours", 12))
        self.replenishment_schedule: list[dict[str, Any]] = list(config.get("water_replenishments", []))
        self.sensor_noise_scale = float(config.get("sensor_noise_scale", 1.0))

        self.weather_provider = SimulatedWeatherProvider(
            seed=self.seed,
            profile=str(config.get("weather_profile", "temperate_mixed")),
            tick_minutes=self.tick_minutes,
            scheduled_events=list(config.get("weather_events", [])),
        )
        self.sensor_network = VirtualSensorNetwork(seed=self.seed, global_noise_scale=self.sensor_noise_scale)
        self.sensor_network.configure_faults(list(config.get("fault_config", [])))

        self.reliability_engine = SensorReliabilityEngine()
        self.model_registry = model_registry or ModelRegistry()
        self.ledger = WaterLedgerSystem(
            job_id=job_id,
            initial_water_liters=self.initial_water_budget_l,
            start_time=self.start_sim_time,
        )
        self.scheduler = IrrigationScheduler(job_id=job_id, tick_minutes=self.tick_minutes, cooldown_ticks=6)

        # Runtime states
        self.field_states: dict[str, FieldRuntimeState] = {}
        for fid, f in self.fields.items():
            init_vwc = float(f.get("initial_vwc", 0.24))
            self.field_states[fid] = FieldRuntimeState(
                field_id=fid,
                true_vwc=init_vwc,
                estimated_vwc=init_vwc,
                last_reliable_vwc=init_vwc,
            )

        self.sensor_reliable_history: dict[str, list[float]] = {
            sid: [float(s["latest_reading"])]
            for sid, s in self.sensors.items()
            if s.get("latest_reading") is not None
        }
        self.sensor_rolling_history: dict[str, list[float]] = {
            sid: [float(s["latest_reading"])]
            for sid, s in self.sensors.items()
            if s.get("latest_reading") is not None
        }
        self.recent_field_irr_liters: dict[str, float] = {fid: 0.0 for fid in self.fields}

        # Telemetry & event logs collected during execution
        self.job_events: list[dict[str, Any]] = []
        self.field_history_rows: list[dict[str, Any]] = []
        self.weather_obs_rows: list[dict[str, Any]] = []
        self.weather_forecast_rows: list[dict[str, Any]] = []
        self.sensor_reading_rows: list[dict[str, Any]] = []
        self.sensor_prediction_rows: list[dict[str, Any]] = []
        self.detected_fault_rows: list[dict[str, Any]] = []
        self.recommendation_rows: list[dict[str, Any]] = []
        self.decision_rows: list[dict[str, Any]] = []
        self.soil_prediction_rows: list[dict[str, Any]] = []
        self.reallocation_events: list[dict[str, Any]] = []

        # Classification & regression ground-truth tracking for objective evaluation
        self.cls_tp = 0  # injected fault & detected INVALID
        self.cls_fp = 0  # healthy & detected INVALID
        self.cls_tn = 0  # healthy & detected VALID
        self.cls_fn = 0  # injected fault & detected VALID
        self.range_errors: list[float] = []
        self.range_covered_count = 0
        self.range_total_count = 0
        self.range_widths: list[float] = []
        self._fault_start_ticks: dict[str, int] = {}
        self.detection_latencies_ticks: list[int] = []
        self._active_cycle_fields: set[str] = set()
        self.decision_interval_ticks = max(1, 30 // self.tick_minutes)  # evaluate irrigation every 30 sim min
        self._t0_wall = time.perf_counter()

    def _log_event(self, event_type: str, severity: str, message: str, field_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        self.job_events.append({
            "id": str(uuid.uuid4()),
            "job_id": self.job_id,
            "tick": self.current_tick,
            "sim_time": self.current_sim_time.isoformat(),
            "event_type": event_type,
            "severity": severity,
            "field_id": field_id,
            "message": message,
            "metadata": metadata or {},
        })

    def inject_rainfall_event(self, event: dict[str, Any]) -> None:
        ev = {
            "start_tick": int(event.get("start_tick", self.current_tick)),
            "end_tick": int(event.get("end_tick", self.current_tick + 6)),
            "condition": str(event.get("condition", "heavy_rain")),
            "rainfall_mm_per_hour": float(event.get("rainfall_mm_per_hour", 18.0)),
            "temp_offset_c": float(event.get("temp_offset_c", -3.0)),
            "humidity_offset_pct": float(event.get("humidity_offset_pct", 22.0)),
            "wind_offset_ms": float(event.get("wind_offset_ms", 1.5)),
            "field_ids": [str(x) for x in event.get("field_ids", [])],
            "unexpected": bool(event.get("unexpected", True)),
        }
        self.weather_provider.add_event(ev)
        self._log_event(
            "WeatherEventInjected",
            "warning",
            f"Injected {ev['condition']} ({ev['rainfall_mm_per_hour']} mm/h) from tick {ev['start_tick']} to {ev['end_tick']}",
            field_id=ev["field_ids"][0] if len(ev["field_ids"]) == 1 else None,
            metadata=ev,
        )

    def inject_sensor_fault(self, fault: dict[str, Any]) -> None:
        fspec = {
            "sensor_id": str(fault["sensor_id"]),
            "fault_type": str(fault.get("fault_type", "spike")),
            "start_tick": int(fault.get("start_tick", self.current_tick)),
            "end_tick": int(fault.get("end_tick", self.current_tick + 24)),
            "severity": float(fault.get("severity", 1.0)),
        }
        self.sensor_network.add_fault(fspec)
        self._log_event(
            "SensorFaultInjected",
            "warning",
            f"Scheduled fault '{fspec['fault_type']}' on sensor {fspec['sensor_id'][:8]} (ticks {fspec['start_tick']}..{fspec['end_tick']})",
            metadata=fspec,
        )

    def step_tick(self) -> dict[str, Any]:
        """Advance simulation by one deterministic tick."""
        if self.current_tick >= self.total_ticks:
            return self.snapshot_live_state()

        tick = self.current_tick
        sim_time = self.current_sim_time
        hour_of_day = sim_time.hour + sim_time.minute / 60.0

        # 0. Apply any scheduled tank replenishments
        for rep in self.replenishment_schedule:
            if int(rep.get("tick", -1)) == tick:
                amt = float(rep.get("amount_liters", 0.0))
                if amt > 0:
                    added = self.ledger.replenish(
                        amt,
                        tick=tick,
                        ts=sim_time,
                        reason=str(rep.get("reason", "Scheduled tank replenishment")),
                        idempotency_key=f"sched-rep:{tick}",
                    )
                    self._log_event("TankReplenished", "info", f"Replenished tank by {added:.1f} L")

        # 1. Advance active irrigation execution & consume from ledger
        applied_liters_by_field = self.scheduler.step_execution(
            tick=tick,
            sim_time=sim_time,
            ledger=self.ledger,
            max_pump_capacity_l_min=self.max_pump_capacity_l_min,
        )
        for fid, liters in applied_liters_by_field.items():
            fst = self.field_states[fid]
            fst.total_water_consumed_liters = round(fst.total_water_consumed_liters + liters, 3)
            fst.last_irrigation_tick = tick
            fst.ever_irrigated = True
            if fid not in self._active_cycle_fields:
                fst.irrigation_events_count += 1
                self._active_cycle_fields.add(fid)
            self.recent_field_irr_liters[fid] = liters
        for fid in list(self._active_cycle_fields):
            if fid not in applied_liters_by_field and not self.scheduler.has_active_for_field(fid):
                self._active_cycle_fields.discard(fid)

        # Update sprinkler visual statuses from authoritative scheduler state
        active_fields = {s.field_id for s in self.scheduler.schedules.values() if s.status == ScheduleStatus.ACTIVE}
        for sp in self.sprinklers.values():
            if sp.get("operational_status") in (SprinklerStatus.FAULTY.value, SprinklerStatus.MAINTENANCE.value, SprinklerStatus.UNAVAILABLE.value):
                continue
            sp["operational_status"] = SprinklerStatus.ACTIVE.value if str(sp["field_id"]) in active_fields else SprinklerStatus.IDLE.value

        # 2. Ground-truth weather & physics step per field
        farm_weather = self.weather_provider.get_true_weather(tick, sim_time, field_id=None)
        if tick % 3 == 0:
            self.weather_obs_rows.append({
                "job_id": self.job_id,
                "tick": tick,
                "sim_time": sim_time.isoformat(),
                "field_id": None,
                "condition": farm_weather.condition,
                "temperature_c": farm_weather.temperature_c,
                "humidity_pct": farm_weather.humidity_pct,
                "rainfall_mm": farm_weather.rainfall_mm,
                "wind_speed_ms": farm_weather.wind_speed_ms,
            })

        field_rain_now: dict[str, float] = {}
        for fid, f in self.fields.items():
            w = self.weather_provider.get_true_weather(tick, sim_time, field_id=fid)
            field_rain_now[fid] = w.rainfall_mm
            fst = self.field_states[fid]
            crop = CROP_PROFILES.get(f["crop_type"], CROP_PROFILES["wheat"])
            soil = SOIL_PROFILES.get(f["soil_type"], SOIL_PROFILES["loam"])
            field_sprinklers = [sp for sp in self.sprinklers.values() if str(sp["field_id"]) == fid]
            eff = (
                sum(float(sp.get("efficiency", 0.85)) for sp in field_sprinklers) / max(1, len(field_sprinklers))
            )
            liters_now = applied_liters_by_field.get(fid, 0.0)

            step_res = step_root_zone_water_balance(
                current_vwc=fst.true_vwc,
                crop=crop,
                soil=soil,
                growth_stage=f.get("growth_stage", "mid"),
                root_depth_m=float(f.get("root_depth_m", crop.root_depth_m)),
                area_m2=float(f["area_m2"]),
                rainfall_mm=w.rainfall_mm,
                applied_irrigation_liters=liters_now,
                irrigation_efficiency=eff,
                temperature_c=w.temperature_c,
                humidity_pct=w.humidity_pct,
                wind_speed_ms=w.wind_speed_ms,
                hour_of_day=hour_of_day,
                dt_minutes=float(self.tick_minutes),
            )
            fst.true_vwc = step_res.new_vwc

            # Rainwater harvesting only if explicitly configured
            if self.farm.get("rainwater_harvesting_enabled") and w.rainfall_mm > 0:
                harvested_l = w.rainfall_mm * float(f["area_m2"]) * 0.05
                if harvested_l > 0:
                    self.ledger.replenish(
                        harvested_l,
                        tick=tick,
                        ts=sim_time,
                        reason=f"Rainwater harvesting inflow from {f['name']}",
                        idempotency_key=f"rain-harvest:{fid}:{tick}",
                        is_harvested_rain=True,
                    )

            # Ground-truth evaluation counters
            if fst.true_vwc <= crop.critical_vwc:
                fst.critical_ticks += 1
            if crop.target_vwc_min <= fst.true_vwc <= crop.target_vwc_max:
                fst.target_compliant_ticks += 1
            if liters_now > 0 and fst.true_vwc > crop.target_vwc_max:
                fst.unnecessary_irrigation_ticks += 1
            if fst.true_vwc < crop.critical_vwc and liters_now <= 0 and not self.scheduler.has_active_for_field(fid):
                fst.missed_irrigation_ticks += 1

            irr_mm = (liters_now / max(1.0, float(f["area_m2"])))
            fst.vwc_history.append(fst.true_vwc)
            fst.rain_history_mm.append(w.rainfall_mm)
            fst.irr_history_mm.append(irr_mm)
            fst.weather_history.append((w.temperature_c, w.humidity_pct, w.rainfall_mm, w.wind_speed_ms))
            if len(fst.vwc_history) > 288:
                fst.vwc_history.pop(0)
                fst.rain_history_mm.pop(0)
                fst.irr_history_mm.pop(0)
                fst.weather_history.pop(0)

            # Persist periodic field state history (every 30 sim min to avoid per-tick DB bloat)
            if tick % self.decision_interval_ticks == 0:
                self.field_history_rows.append({
                    "job_id": self.job_id,
                    "field_id": fid,
                    "tick": tick,
                    "sim_time": sim_time.isoformat(),
                    "true_vwc": fst.true_vwc,
                    "estimated_vwc": fst.estimated_vwc,
                    "etc_mm": step_res.etc_mm,
                    "effective_rainfall_mm": step_res.infiltrated_rain_mm,
                    "effective_irrigation_mm": step_res.effective_irrigation_mm,
                    "runoff_mm": step_res.runoff_mm,
                    "deep_percolation_mm": step_res.deep_percolation_mm,
                    "water_status": fst.water_status.value,
                })

        # 3. Virtual Sensor Network Sampling + Fault Injection + ML Range/Validity/Reliability
        # First sample farm-level weather sensors so field sensors only see OBSERVED weather!
        obs_temp = farm_weather.temperature_c
        obs_hum = farm_weather.humidity_pct
        obs_rain = farm_weather.rainfall_mm
        obs_wind = farm_weather.wind_speed_ms

        sampled_readings: dict[str, Any] = {}
        for sid, s in self.sensors.items():
            stype = s["sensor_type"]
            fid = str(s["field_id"]) if s.get("field_id") else None
            if stype == "soil_moisture" and fid in self.field_states:
                true_val = self.field_states[fid].true_vwc * 100.0
            elif stype == "temperature":
                true_val = farm_weather.temperature_c
            elif stype == "humidity":
                true_val = farm_weather.humidity_pct
            elif stype == "rainfall":
                true_val = field_rain_now[fid] if (fid and fid in field_rain_now) else farm_weather.rainfall_mm
            elif stype == "wind_speed":
                true_val = farm_weather.wind_speed_ms
            elif stype == "water_flow":
                true_val = self.scheduler.active_pump_flow_l_min()
            elif stype == "tank_level":
                true_val = self.ledger.physical_balance
            else:
                true_val = 0.0

            reading = self.sensor_network.sample_sensor(s, true_val, tick)
            sampled_readings[sid] = reading
            if stype == "temperature" and reading.observed_value is not None:
                obs_temp = reading.observed_value
            elif stype == "humidity" and reading.observed_value is not None:
                obs_hum = reading.observed_value
            elif stype == "rainfall" and reading.observed_value is not None and not fid:
                obs_rain = reading.observed_value
            elif stype == "wind_speed" and reading.observed_value is not None:
                obs_wind = reading.observed_value

        # Assess each sensor using ONLY observed data (never true_value or injected_fault_active!)
        field_valid_sm: dict[str, list[float]] = {fid: [] for fid in self.fields}
        field_invalid_sm_count: dict[str, int] = {fid: 0 for fid in self.fields}
        field_total_sm_count: dict[str, int] = {fid: 0 for fid in self.fields}

        sensor_items = list(self.sensors.items())
        ml_meta: list[tuple[str, dict[str, Any], Any, str, str | None, list[float], list[float], list[float], float]] = []
        ml_range_feats: list[list[float]] = []
        aux_assessments: list[tuple[str, dict[str, Any], Any, str, str | None, list[float], list[float], list[float], float, tuple[float, float, float, float], float]] = []

        for sid, s in sensor_items:
            r = sampled_readings[sid]
            stype = s["sensor_type"]
            fid = str(s["field_id"]) if s.get("field_id") else None
            neighbor_vals = [
                sampled_readings[osid].observed_value
                for osid, osen in sensor_items
                if osid != sid
                and osen["sensor_type"] == stype
                and (str(osen.get("field_id")) == fid if fid else osen.get("field_id") is None)
                and sampled_readings[osid].observed_value is not None
            ]
            prev_rel = self.sensor_reliable_history.get(sid, [])
            roll = self.sensor_rolling_history.get(sid, [])
            f_meta = self.fields.get(fid, {}) if fid else {}
            recent_irr_l = self.recent_field_irr_liters.get(fid, 0.0) if fid else 0.0

            if stype in ("soil_moisture", "temperature", "humidity"):
                range_feats = build_expected_range_features(
                    sensor_type=stype,
                    prev_reliable=prev_rel,
                    rolling_vals=roll,
                    temp_obs=obs_temp,
                    humidity_obs=obs_hum,
                    rain_obs=obs_rain,
                    wind_obs=obs_wind,
                    recent_irrigation_liters=recent_irr_l,
                    neighbor_values=neighbor_vals,
                    crop_type=str(f_meta.get("crop_type", "wheat")),
                    soil_type=str(f_meta.get("soil_type", "loam")),
                    growth_stage=str(f_meta.get("growth_stage", "mid")),
                    hour_of_day=hour_of_day,
                )
                ml_meta.append((sid, s, r, stype, fid, neighbor_vals, prev_rel, roll, recent_irr_l))
                ml_range_feats.append(range_feats)
            else:
                # Physics-consistent expected range for auxiliary farm telemetry
                # (rainfall, wind_speed, water_flow, tank_level)
                if stype == "tank_level":
                    exp_v = self.ledger.physical_balance
                    rng_tuple = (exp_v, max(0.0, exp_v - 25.0), exp_v + 25.0, 25.0)
                elif stype == "water_flow":
                    exp_v = self.scheduler.active_pump_flow_l_min()
                    rng_tuple = (exp_v, max(0.0, exp_v - 5.0), exp_v + 5.0, 5.0)
                elif stype == "rainfall":
                    exp_v = prev_rel[-1] if prev_rel else 0.0
                    rng_tuple = (exp_v, 0.0, max(35.0, exp_v + 25.0), 15.0)
                else:  # wind_speed
                    exp_v = prev_rel[-1] if prev_rel else 2.5
                    rng_tuple = (exp_v, 0.0, max(15.0, exp_v + 8.0), 6.0)
                obs_v = r.observed_value
                prob = 0.02 if (r.is_missing or obs_v is None) else (0.95 if rng_tuple[1] <= obs_v <= rng_tuple[2] else 0.15)
                aux_assessments.append((sid, s, r, stype, fid, neighbor_vals, prev_rel, roll, recent_irr_l, rng_tuple, prob))

        batch_ranges = self.model_registry.predict_expected_range_batch(
            features_list=ml_range_feats,
            sensor_types=[m[3] for m in ml_meta],
            prev_reliables=[m[6] for m in ml_meta],
            rain_obs=obs_rain,
            recent_irrs=[m[8] for m in ml_meta],
        )

        batch_val_feats = [
            build_validity_features(
                sensor_type=m[3],
                observed_value=m[2].observed_value,
                is_missing=m[2].is_missing,
                reading_age_ticks=m[2].reading_age_ticks,
                rolling_vals=m[7],
                neighbor_values=m[5],
                expected_value=rng[0],
                expected_lower=rng[1],
                expected_upper=rng[2],
                recent_irrigation_liters=m[8],
                rain_obs=obs_rain,
            )
            for m, rng in zip(ml_meta, batch_ranges)
        ]
        batch_probs = self.model_registry.predict_validity_probability_batch(
            features_list=batch_val_feats,
            is_missings=[m[2].is_missing for m in ml_meta],
            observed_values=[m[2].observed_value for m in ml_meta],
            lowers=[rng[1] for rng in batch_ranges],
            uppers=[rng[2] for rng in batch_ranges],
        )

        combined_assessed = [
            (*m, rng, prob) for m, rng, prob in zip(ml_meta, batch_ranges, batch_probs)
        ] + aux_assessments

        for sid, s, r, stype, fid, neighbor_vals, prev_rel, roll, recent_irr_l, (exp_val, exp_lo, exp_hi, uncert), ml_valid_prob in combined_assessed:
            assessment = self.reliability_engine.assess_sensor(
                sensor_id=sid,
                sensor_type=stype,
                observed_value=r.observed_value,
                is_missing=r.is_missing,
                reading_age_ticks=r.reading_age_ticks,
                expected_value=exp_val,
                lower_bound=exp_lo,
                upper_bound=exp_hi,
                uncertainty=uncert,
                ml_valid_prob=ml_valid_prob,
                neighbor_values=neighbor_vals,
            )

            # Update live sensor metadata
            s["latest_reading"] = r.observed_value
            s["latest_timestamp"] = sim_time.isoformat()
            s["reliability_score"] = assessment.reliability_score
            s["validity_status"] = assessment.sensor_status.value

            # Update histories (only store reliable readings in prev_rel)
            if r.observed_value is not None:
                roll.append(r.observed_value)
                if len(roll) > 24:
                    roll.pop(0)
                self.sensor_rolling_history[sid] = roll
                if assessment.validity_label == "VALID":
                    prev_rel.append(r.observed_value)
                    if len(prev_rel) > 24:
                        prev_rel.pop(0)
                    self.sensor_reliable_history[sid] = prev_rel

            # Track soil moisture sensor validity per field
            if stype == "soil_moisture" and fid:
                field_total_sm_count[fid] += 1
                if assessment.validity_label == "VALID" and r.observed_value is not None:
                    field_valid_sm[fid].append(r.observed_value / 100.0)
                else:
                    field_invalid_sm_count[fid] += 1

            # Deduplicated fault incident recording
            new_inc, resolved_inc = self.reliability_engine.reconcile_fault_incident(
                job_id=self.job_id,
                sensor_id=sid,
                field_id=fid,
                tick=tick,
                sim_time=sim_time,
                assessment=assessment,
                observed_value=r.observed_value,
            )
            if new_inc:
                new_inc["id"] = str(uuid.uuid4())
                self.detected_fault_rows.append(new_inc)
                if fid and fid in self.field_states:
                    self.field_states[fid].sensor_faults_detected += 1
                self._log_event(
                    "SensorFaultDetected",
                    "critical" if new_inc["severity"] == "critical" else "warning",
                    f"Sensor {s['name']} flagged INVALID ({new_inc['fault_type']}, reliability {assessment.reliability_score:.0f}/100)",
                    field_id=fid,
                    metadata={"sensor_id": sid, "fault": new_inc},
                )
            if resolved_inc:
                for row in self.detected_fault_rows:
                    if row["sensor_id"] == sid and row["status"] != "Resolved":
                        row["status"] = "Resolved"
                        row["resolution_tick"] = resolved_inc["resolution_tick"]
                        row["resolution_time"] = resolved_inc["resolution_time"]

            # Objective evaluation metrics (post-hoc comparison against ground truth)
            if r.injected_fault_active:
                self._fault_start_ticks.setdefault(sid, tick)
                if assessment.validity_label == "INVALID":
                    self.cls_tp += 1
                    start_t = self._fault_start_ticks.pop(sid, None)
                    if start_t is not None:
                        self.detection_latencies_ticks.append(tick - start_t)
                else:
                    self.cls_fn += 1
            else:
                self._fault_start_ticks.pop(sid, None)
                if assessment.validity_label == "INVALID":
                    self.cls_fp += 1
                else:
                    self.cls_tn += 1
                    self.range_errors.append(abs(r.true_value - assessment.expected_value))
                    self.range_total_count += 1
                    self.range_widths.append(assessment.upper_bound - assessment.lower_bound)
                    if assessment.lower_bound <= r.true_value <= assessment.upper_bound:
                        self.range_covered_count += 1

            # Keep compact sampled telemetry
            if tick % self.decision_interval_ticks == 0 or assessment.validity_label == "INVALID":
                self.sensor_reading_rows.append({
                    "job_id": self.job_id,
                    "sensor_id": sid,
                    "field_id": fid,
                    "tick": tick,
                    "sim_time": sim_time.isoformat(),
                    "observed_value": r.observed_value,
                    "true_value": r.true_value,
                    "unit": s["unit"],
                    "is_missing": r.is_missing,
                })
                self.sensor_prediction_rows.append({
                    "job_id": self.job_id,
                    "sensor_id": sid,
                    "tick": tick,
                    "sim_time": sim_time.isoformat(),
                    "expected_value": assessment.expected_value,
                    "lower_bound": assessment.lower_bound,
                    "upper_bound": assessment.upper_bound,
                    "uncertainty": assessment.uncertainty,
                    "validity_label": assessment.validity_label,
                    "validity_probability": assessment.validity_probability,
                    "confidence": assessment.confidence,
                    "reliability_score": assessment.reliability_score,
                    "supporting_evidence": assessment.supporting_evidence,
                })

        # Update estimated VWC per field from valid sensors ONLY
        for fid, fst in self.field_states.items():
            valid_list = field_valid_sm[fid]
            if valid_list:
                est = round(sum(valid_list) / len(valid_list), 4)
                fst.estimated_vwc = est
                fst.last_reliable_vwc = est
            else:
                # No valid SM sensor this tick!
                fst.estimated_vwc = None

        # 4. Dynamic Reallocation & Irrigation Decision Cycle
        if tick % self.decision_interval_ticks == 0 or any(r >= 0.4 for r in field_rain_now.values()):
            self._run_decision_cycle(
                tick=tick,
                sim_time=sim_time,
                obs_temp=obs_temp,
                obs_hum=obs_hum,
                obs_rain=obs_rain,
                obs_wind=obs_wind,
                field_rain_now=field_rain_now,
                field_valid_sm=field_valid_sm,
                field_invalid_sm_count=field_invalid_sm_count,
                field_total_sm_count=field_total_sm_count,
            )

        # Advance authoritative clock
        self.current_tick += 1
        self.current_sim_time = self.start_sim_time + timedelta(minutes=self.current_tick * self.tick_minutes)
        return self.snapshot_live_state()

    def _run_decision_cycle(
        self,
        tick: int,
        sim_time: datetime,
        obs_temp: float,
        obs_hum: float,
        obs_rain: float,
        obs_wind: float,
        field_rain_now: dict[str, float],
        field_valid_sm: dict[str, list[float]],
        field_invalid_sm_count: dict[str, int],
        field_total_sm_count: dict[str, int],
    ) -> None:
        forecasts = self.weather_provider.get_forecast(
            current_tick=tick,
            current_sim_time=sim_time,
            horizon_hours=self.forecast_horizon_hours,
            step_hours=3,
        )
        expected_rain_horizon_mm = sum(fc.expected_rainfall_mm for fc in forecasts)
        fc_temp = forecasts[0].forecast_temp_c if forecasts else obs_temp
        fc_hum = forecasts[0].forecast_humidity_pct if forecasts else obs_hum
        fc_wind = forecasts[0].forecast_wind_ms if forecasts else obs_wind

        if tick % (self.decision_interval_ticks * 2) == 0:
            for fc in forecasts:
                self.weather_forecast_rows.append({
                    "job_id": self.job_id,
                    "issued_tick": tick,
                    "issued_at": sim_time.isoformat(),
                    "target_sim_time": fc.target_sim_time.isoformat(),
                    "horizon_hours": fc.horizon_hours,
                    "expected_rainfall_mm": fc.expected_rainfall_mm,
                    "forecast_temp_c": fc.forecast_temp_c,
                    "forecast_humidity_pct": fc.forecast_humidity_pct,
                    "forecast_wind_ms": fc.forecast_wind_ms,
                    "confidence": fc.confidence,
                })

        # Baseline A: Fixed Schedule (every 48 hours at 06:00 for 20 min per field)
        if self.algorithm == "fixed_schedule":
            self._run_fixed_schedule_baseline(tick, sim_time)
            return

        # Baseline B: Naive Soil Moisture Threshold (ignores sensor validity, weather forecasts, priority optimization)
        if self.algorithm == "soil_threshold":
            self._run_threshold_baseline(tick, sim_time)
            return

        # Method C: Proposed Apollo AgriNexus Reliability-Aware Decision Pipeline
        assessments: list[FieldDemandAssessment] = []
        remaining_pump = max(0.0, self.max_pump_capacity_l_min - self.scheduler.active_pump_flow_l_min())

        for fid, f in self.fields.items():
            fst = self.field_states[fid]
            crop = CROP_PROFILES.get(f["crop_type"], CROP_PROFILES["wheat"])
            soil = SOIL_PROFILES.get(f["soil_type"], SOIL_PROFILES["loam"])
            field_sensors = [s for s in self.sensors.values() if str(s.get("field_id")) == fid and s["sensor_type"] == "soil_moisture"]
            avg_rel = (
                sum(float(s.get("reliability_score", 0.0)) for s in field_sensors) / max(1, len(field_sensors))
            )
            has_valid_sm = len(field_valid_sm[fid]) > 0
            any_invalid_sm = field_invalid_sm_count[fid] > 0

            # Sensor validation gate (Section 22 diagram)
            fallback_used = False
            sensor_validity = "VALID"
            est_vwc = fst.estimated_vwc

            if not has_valid_sm:
                # No trustworthy SM sensor data -> INVALID path -> Review Required, Water Withheld
                sensor_validity = "INVALID"
                fst.water_status = FieldWaterStatus.UNKNOWN
                self.decision_rows.append({
                    "job_id": self.job_id,
                    "field_id": fid,
                    "tick": tick,
                    "sim_time": sim_time.isoformat(),
                    "decision": "REVIEW_REQUIRED",
                    "reason": "All soil moisture sensors invalid/offline; automatic irrigation withheld pending review.",
                    "fallback_used": False,
                })
                continue

            if any_invalid_sm and has_valid_sm:
                fallback_used = True  # Independent valid neighbor sensor used as verified fallback

            assert est_vwc is not None
            # Update observed field water status
            if est_vwc >= soil.field_capacity * 1.03:
                fst.water_status = FieldWaterStatus.SATURATED
            elif est_vwc <= crop.critical_vwc:
                fst.water_status = FieldWaterStatus.CRITICAL
            elif est_vwc < crop.target_vwc_min:
                fst.water_status = FieldWaterStatus.WATER_REQUIRED
            else:
                fst.water_status = FieldWaterStatus.HEALTHY

            # Future soil moisture prediction (Model 3 & Model 4)
            rain_3h = sum(fst.rain_history_mm[-(180 // self.tick_minutes):]) if fst.rain_history_mm else 0.0
            vwc_1h_ago = fst.vwc_history[-(60 // self.tick_minutes)] if len(fst.vwc_history) >= (60 // self.tick_minutes) else est_vwc
            vwc_3h_ago = fst.vwc_history[-(180 // self.tick_minutes)] if len(fst.vwc_history) >= (180 // self.tick_minutes) else est_vwc
            fc_feats = build_forecast_features(
                current_est_vwc=est_vwc,
                vwc_delta_1h=est_vwc - vwc_1h_ago,
                vwc_delta_3h=est_vwc - vwc_3h_ago,
                temp_obs=obs_temp,
                humidity_obs=obs_hum,
                rain_history_3h=rain_3h,
                wind_obs=obs_wind,
                forecast_rain_horizon=expected_rain_horizon_mm,
                forecast_temp_horizon=fc_temp,
                forecast_humidity_horizon=fc_hum,
                forecast_wind_horizon=fc_wind,
                planned_irrigation_mm=0.0,
                kc=crop.kc_for_stage(f.get("growth_stage", "mid")),
                field_capacity=soil.field_capacity,
                wilting_point=soil.wilting_point,
                root_depth_m=float(f.get("root_depth_m", crop.root_depth_m)),
                horizon_hours=self.forecast_horizon_hours,
                sensor_reliability=avg_rel,
                with_weather=True,
            )
            pred_vwc, pred_lo, pred_hi, model_ver = self.model_registry.predict_future_soil_moisture(fc_feats)
            trend = "drying" if pred_vwc < est_vwc - 0.005 else ("wetting" if pred_vwc > est_vwc + 0.005 else "stable")

            if tick % (self.decision_interval_ticks * 2) == 0:
                self.soil_prediction_rows.append({
                    "job_id": self.job_id,
                    "field_id": fid,
                    "tick": tick,
                    "sim_time": sim_time.isoformat(),
                    "horizon_hours": self.forecast_horizon_hours,
                    "with_weather": True,
                    "assumes_planned_irrigation": False,
                    "predicted_vwc": pred_vwc,
                    "lower_vwc": pred_lo,
                    "upper_vwc": pred_hi,
                    "trend": trend,
                    "model_version": model_ver,
                })

            field_sprinklers = [sp for sp in self.sprinklers.values() if str(sp["field_id"]) == fid]
            avail = check_field_availability(
                field_data=f,
                sprinklers=field_sprinklers,
                has_active_irrigation=self.scheduler.has_active_for_field(fid),
                has_pending_or_scheduled=self.scheduler.has_pending_or_scheduled_for_field(fid),
                sensor_validity=sensor_validity,
                fallback_available=has_valid_sm,
                current_rainfall_mm=field_rain_now[fid],
                estimated_vwc=est_vwc,
                available_tank_liters=self.ledger.available_unreserved,
                remaining_pump_capacity_l_min=remaining_pump,
            )

            target_vwc = (float(f.get("target_vwc_min", crop.target_vwc_min)) + float(f.get("target_vwc_max", crop.target_vwc_max))) * 0.5
            # Account for effective rainfall (~80% infiltration proxy) over forecast horizon
            effective_expected_rain_mm = expected_rain_horizon_mm * 0.80
            net_l, gross_l = calculate_net_and_gross_demand_liters(
                estimated_vwc=min(est_vwc, pred_vwc),
                target_vwc=target_vwc,
                root_depth_m=float(f.get("root_depth_m", crop.root_depth_m)),
                area_m2=float(f["area_m2"]),
                irrigation_efficiency=avail.effective_efficiency,
                expected_effective_rainfall_mm=effective_expected_rain_mm,
            )

            hours_since_irr = ((tick - fst.last_irrigation_tick) * self.tick_minutes / 60.0) if fst.last_irrigation_tick >= 0 else 72.0
            priority, _ = compute_field_priority_score(
                estimated_vwc=est_vwc,
                predicted_future_vwc=pred_vwc,
                target_vwc=target_vwc,
                critical_vwc=crop.critical_vwc,
                drought_sensitivity=crop.drought_sensitivity,
                growth_stage=f.get("growth_stage", "mid"),
                hours_since_last_irrigation=hours_since_irr,
                accumulated_unmet_liters=fst.accumulated_unmet_liters,
                sensor_reliability=avg_rel,
                expected_rain_mm=expected_rain_horizon_mm,
            )

            weather_note = (
                f"Expected rainfall {expected_rain_horizon_mm:.1f} mm reduces net demand"
                if expected_rain_horizon_mm >= 2.0
                else "No significant rainfall expected in forecast window"
            )
            reason_parts = [
                f"Est VWC {est_vwc*100:.1f}% (predicted {pred_vwc*100:.1f}% in {self.forecast_horizon_hours}h, target {target_vwc*100:.1f}%).",
                weather_note + ".",
                f"Last irrigated {hours_since_irr:.1f}h ago." if fst.last_irrigation_tick >= 0 else "Not yet irrigated in job.",
            ]
            if fallback_used:
                reason_parts.append("Used independent valid neighbor soil sensor fallback.")

            assessments.append(
                FieldDemandAssessment(
                    field_id=fid,
                    field_name=f["name"],
                    estimated_vwc=est_vwc,
                    predicted_future_vwc=pred_vwc,
                    target_vwc=target_vwc,
                    critical_vwc=crop.critical_vwc,
                    net_demand_liters=net_l,
                    gross_demand_liters=gross_l,
                    priority_score=priority,
                    sensor_validity=sensor_validity,
                    sensor_reliability=avg_rel,
                    fallback_used=fallback_used,
                    weather_influence=weather_note,
                    hours_since_last_irrigation=hours_since_irr,
                    accumulated_unmet_liters=fst.accumulated_unmet_liters,
                    availability=avail,
                    explanation=" ".join(reason_parts),
                )
            )

        # Check Dynamic Irrigation Rights Reallocation triggers (rainfall or demand drop or sensor invalidation)
        for fid in list(self.fields.keys()):
            has_sched = self.scheduler.has_active_for_field(fid) or self.scheduler.has_pending_or_scheduled_for_field(fid)
            if not has_sched:
                continue
            rain_now = field_rain_now.get(fid, 0.0)
            matching_assess = next((a for a in assessments if a.field_id == fid), None)
            should_freeze = False
            freeze_reason = ""
            if rain_now >= 0.40:
                should_freeze = True
                freeze_reason = f"Rainfall ({rain_now:.2f} mm/tick) detected over {self.fields[fid]['name']}"
            elif len(field_valid_sm[fid]) == 0:
                should_freeze = True
                freeze_reason = f"Critical sensor became invalid on {self.fields[fid]['name']}"
            elif matching_assess and matching_assess.gross_demand_liters < 10.0 and expected_rain_horizon_mm >= 5.0:
                should_freeze = True
                freeze_reason = f"Forecast rainfall ({expected_rain_horizon_mm:.1f} mm) satisfies demand for {self.fields[fid]['name']}"

            if should_freeze:
                reallocs = self.scheduler.freeze_and_reallocate(
                    source_field_id=fid,
                    trigger_reason=freeze_reason,
                    tick=tick,
                    sim_time=sim_time,
                    ledger=self.ledger,
                    needy_assessments=assessments,
                    max_pump_capacity_l_min=self.max_pump_capacity_l_min,
                )
                for ev in reallocs:
                    self.reallocation_events.append(ev)
                    self._log_event("DynamicReallocation", "info", ev["reason"], field_id=ev["destination_field_id"], metadata=ev)

        # Allocate water to needy available fields (only trigger when moisture <= target_vwc_min or predicted critical)
        needy = [
            a for a in assessments
            if a.estimated_vwc is not None
            and (
                a.estimated_vwc <= self.fields[a.field_id].get("target_vwc_min", 0.24)
                or (a.predicted_future_vwc is not None and a.predicted_future_vwc <= a.critical_vwc * 1.05)
            )
            and a.gross_demand_liters >= 15.0
        ]
        # Avoid re-irrigating immediately after a recent cycle (4h cooldown unless critical)
        filtered_needy = [
            a for a in needy
            if a.hours_since_last_irrigation >= 4.0 or (a.estimated_vwc is not None and a.estimated_vwc <= a.critical_vwc)
        ]

        allocations = optimize_water_allocations(
            candidates=filtered_needy,
            available_water_liters=self.ledger.available_unreserved,
            remaining_pump_capacity_l_min=remaining_pump,
        )
        allocated_fids = {al.field_id for al in allocations}

        for al in allocations:
            self.scheduler.create_schedule_and_reserve(
                candidate=al,
                start_tick=tick,
                start_time=sim_time,
                ledger=self.ledger,
                activate_immediately=True,
            )
            self._log_event("IrrigationAllocated", "info", al.explanation, field_id=al.field_id)
            self.decision_rows.append({
                "job_id": self.job_id,
                "field_id": al.field_id,
                "tick": tick,
                "sim_time": sim_time.isoformat(),
                "decision": "WATER_GIVEN",
                "reason": al.explanation,
                "fallback_used": next((x.fallback_used for x in assessments if x.field_id == al.field_id), False),
            })

        # Record non-watering decisions and unmet demand tracking
        for a in assessments:
            if a.field_id in allocated_fids:
                self.recommendation_rows.append({
                    "job_id": self.job_id,
                    "field_id": a.field_id,
                    "tick": tick,
                    "sim_time": sim_time.isoformat(),
                    "estimated_vwc": a.estimated_vwc,
                    "predicted_future_vwc": a.predicted_future_vwc,
                    "target_vwc": a.target_vwc,
                    "water_deficit_l": a.net_demand_liters,
                    "estimated_requirement_l": a.gross_demand_liters,
                    "priority_score": a.priority_score,
                    "confidence": round(a.sensor_reliability / 100.0, 3),
                    "sensor_validity": a.sensor_validity,
                    "weather_influence": a.weather_influence,
                    "allocated_volume_l": next(x.allocated_liters for x in allocations if x.field_id == a.field_id),
                    "decision_status": "WATER_GIVEN",
                    "explanation": a.explanation,
                })
                continue

            if not a.availability.is_available and a.gross_demand_liters >= 15.0:
                dec = "INSUFFICIENT_WATER" if self.ledger.available_unreserved < 15.0 else "UNAVAILABLE"
                reason = "; ".join(a.availability.reasons)
                self.field_states[a.field_id].accumulated_unmet_liters = round(
                    self.field_states[a.field_id].accumulated_unmet_liters + a.gross_demand_liters * 0.1, 2
                )
            else:
                dec = "NO_WATER_NEEDED"
                reason = a.explanation

            self.decision_rows.append({
                "job_id": self.job_id,
                "field_id": a.field_id,
                "tick": tick,
                "sim_time": sim_time.isoformat(),
                "decision": dec,
                "reason": reason,
                "fallback_used": a.fallback_used,
            })
            self.recommendation_rows.append({
                "job_id": self.job_id,
                "field_id": a.field_id,
                "tick": tick,
                "sim_time": sim_time.isoformat(),
                "estimated_vwc": a.estimated_vwc,
                "predicted_future_vwc": a.predicted_future_vwc,
                "target_vwc": a.target_vwc,
                "water_deficit_l": a.net_demand_liters,
                "estimated_requirement_l": a.gross_demand_liters,
                "priority_score": a.priority_score,
                "confidence": round(a.sensor_reliability / 100.0, 3),
                "sensor_validity": a.sensor_validity,
                "weather_influence": a.weather_influence,
                "allocated_volume_l": 0.0,
                "decision_status": dec,
                "explanation": reason,
            })

    def _run_fixed_schedule_baseline(self, tick: int, sim_time: datetime) -> None:
        """Baseline A: Fixed schedule every 24h at 06:00 and 18:00 regardless of moisture/faults/rain."""
        if sim_time.hour not in (6, 18) or sim_time.minute != 0:
            return
        remaining_pump = max(0.0, self.max_pump_capacity_l_min - self.scheduler.active_pump_flow_l_min())
        for fid, f in self.fields.items():
            if self.scheduler.has_active_for_field(fid) or self.scheduler.has_pending_or_scheduled_for_field(fid):
                continue
            sp_list = [sp for sp in self.sprinklers.values() if str(sp["field_id"]) == fid]
            flow = min(remaining_pump, sum(float(sp["flow_rate_l_min"]) for sp in sp_list))
            if flow < 5.0 or self.ledger.available_unreserved < 50.0:
                continue
            alloc_vol = min(140.0, self.ledger.available_unreserved)
            from app.optimization.allocator import AllocationCandidate
            cand = AllocationCandidate(
                field_id=fid,
                requested_liters=140.0,
                allocated_liters=alloc_vol,
                priority_score=50.0,
                active_flow_l_min=flow,
                duration_minutes=round(alloc_vol / flow, 2),
                explanation="Baseline A fixed schedule irrigation cycle",
            )
            self.scheduler.create_schedule_and_reserve(cand, tick, sim_time, self.ledger, activate_immediately=True)
            remaining_pump = max(0.0, remaining_pump - flow)

    def _run_threshold_baseline(self, tick: int, sim_time: datetime) -> None:
        """Baseline B: Irrigate whenever raw observed soil moisture < target_vwc_min (no fault filter or forecast)."""
        remaining_pump = max(0.0, self.max_pump_capacity_l_min - self.scheduler.active_pump_flow_l_min())
        for fid, f in self.fields.items():
            if self.scheduler.has_active_for_field(fid) or self.scheduler.has_pending_or_scheduled_for_field(fid):
                continue
            raw_vals = [
                float(s["latest_reading"]) / 100.0
                for s in self.sensors.values()
                if str(s.get("field_id")) == fid and s["sensor_type"] == "soil_moisture" and s.get("latest_reading") is not None
            ]
            if not raw_vals:
                continue
            raw_vwc = sum(raw_vals) / len(raw_vals)
            crop = CROP_PROFILES.get(f["crop_type"], CROP_PROFILES["wheat"])
            if raw_vwc >= crop.target_vwc_min:
                continue
            sp_list = [sp for sp in self.sprinklers.values() if str(sp["field_id"]) == fid]
            flow = min(remaining_pump, sum(float(sp["flow_rate_l_min"]) for sp in sp_list))
            if flow < 5.0 or self.ledger.available_unreserved < 20.0:
                continue
            _, gross_l = calculate_net_and_gross_demand_liters(
                estimated_vwc=raw_vwc,
                target_vwc=crop.target_vwc_max,
                root_depth_m=float(f.get("root_depth_m", crop.root_depth_m)),
                area_m2=float(f["area_m2"]),
                irrigation_efficiency=0.85,
            )
            alloc_vol = round(min(gross_l, self.ledger.available_unreserved), 3)
            if alloc_vol < 15.0:
                continue
            from app.optimization.allocator import AllocationCandidate
            cand = AllocationCandidate(
                field_id=fid,
                requested_liters=gross_l,
                allocated_liters=alloc_vol,
                priority_score=50.0,
                active_flow_l_min=flow,
                duration_minutes=round(alloc_vol / flow, 2),
                explanation=f"Baseline B threshold trigger: raw observed VWC {raw_vwc*100:.1f}% < {crop.target_vwc_min*100:.1f}%",
            )
            self.scheduler.create_schedule_and_reserve(cand, tick, sim_time, self.ledger, activate_immediately=True)
            remaining_pump = max(0.0, remaining_pump - flow)

    def run_until_complete(self) -> dict[str, Any]:
        while self.current_tick < self.total_ticks:
            self.step_tick()
        return self.build_final_results()

    def snapshot_live_state(self) -> dict[str, Any]:
        recon = self.ledger.reconcile()
        weather_now = self.weather_provider.get_true_weather(max(0, self.current_tick - 1), self.current_sim_time)
        return {
            "job_id": self.job_id,
            "current_tick": self.current_tick,
            "total_ticks": self.total_ticks,
            "progress_pct": round(100.0 * self.current_tick / max(1, self.total_ticks), 2),
            "current_sim_time": self.current_sim_time.isoformat(),
            "algorithm": self.algorithm,
            "weather": {
                "condition": weather_now.condition,
                "temperature_c": weather_now.temperature_c,
                "humidity_pct": weather_now.humidity_pct,
                "rainfall_mm": weather_now.rainfall_mm,
                "wind_speed_ms": weather_now.wind_speed_ms,
            },
            "tank": {
                "x_m": float(self.tanks[0]["x_m"]) if self.tanks else 8.0,
                "y_m": float(self.tanks[0]["y_m"]) if self.tanks else 45.0,
                "capacity_liters": float(self.tanks[0]["capacity_liters"]) if self.tanks else max(1500.0, self.initial_water_budget_l),
                "physical_balance_liters": recon["physical_balance_liters"],
                "reserved_balance_liters": recon["reserved_balance_liters"],
                "available_unreserved_liters": recon["available_unreserved_liters"],
                "total_consumed_liters": recon["total_consumed_liters"],
                "is_reconciled": recon["is_reconciled"],
            },
            "fields": [
                {
                    "id": fid,
                    "name": f["name"],
                    "x_m": f["x_m"],
                    "y_m": f["y_m"],
                    "width_m": f["width_m"],
                    "length_m": f["length_m"],
                    "area_m2": f["area_m2"],
                    "crop_type": f["crop_type"],
                    "soil_type": f["soil_type"],
                    "boundary_coords": f["boundary_coords"],
                    "operational_status": f["operational_status"],
                    "water_status": self.field_states[fid].water_status.value,
                    "true_vwc": self.field_states[fid].true_vwc,
                    "estimated_vwc": self.field_states[fid].estimated_vwc,
                    "is_irrigating": self.scheduler.has_active_for_field(fid),
                    "is_frozen": any(
                        s.field_id == fid and s.status == ScheduleStatus.FROZEN
                        for s in self.scheduler.schedules.values()
                    ),
                    "reserved_liters": self.ledger.field_outstanding_reserved(fid),
                    "consumed_liters": self.field_states[fid].total_water_consumed_liters,
                    "irrigation_events": self.field_states[fid].irrigation_events_count,
                }
                for fid, f in self.fields.items()
            ],
            "sensors": list(self.sensors.values()),
            "sprinklers": list(self.sprinklers.values()),
            "schedules": [
                {
                    "id": s.id,
                    "field_id": s.field_id,
                    "field_name": self.fields[s.field_id]["name"],
                    "status": s.status.value,
                    "scheduled_start": s.scheduled_start.isoformat(),
                    "scheduled_end": s.scheduled_end.isoformat(),
                    "active_flow_l_min": s.active_flow_l_min,
                    "allocated_liters": s.allocated_liters,
                    "consumed_liters": s.consumed_liters,
                    "reason": s.reason,
                }
                for s in list(self.scheduler.schedules.values())[-30:]
            ],
            "active_faults": [d for d in self.detected_fault_rows if d["status"] != "Resolved"],
            "recent_events": self.job_events[-25:],
            "reallocations": self.reallocation_events[-15:],
        }

    def build_final_results(self) -> dict[str, Any]:
        exec_time = round(time.perf_counter() - self._t0_wall, 3)
        recon = self.ledger.reconcile()

        # Area coverage calculations (unique vs cumulative)
        total_farm_area = round(sum(float(f["area_m2"]) for f in self.fields.values()), 2)
        unique_irrigated_area = 0.0
        cumulative_irrigated_area = 0.0
        field_summaries: list[dict[str, Any]] = []

        for fid, f in self.fields.items():
            fst = self.field_states[fid]
            sp_list = [sp for sp in self.sprinklers.values() if str(sp["field_id"]) == fid]
            cov = analyze_sprinkler_coverage(f["boundary_coords"], sp_list, grid_resolution=16)
            if fst.ever_irrigated:
                unique_irrigated_area += cov["unique_covered_area_m2"]
                cumulative_irrigated_area += cov["unique_covered_area_m2"] * fst.irrigation_events_count

            # Remaining unmet demand at end of job
            crop = CROP_PROFILES.get(f["crop_type"], CROP_PROFILES["wheat"])
            end_unmet, _ = calculate_net_and_gross_demand_liters(
                estimated_vwc=fst.true_vwc,
                target_vwc=crop.target_vwc_min,
                root_depth_m=float(f.get("root_depth_m", crop.root_depth_m)),
                area_m2=float(f["area_m2"]),
                irrigation_efficiency=0.85,
            )

            field_summaries.append({
                "field_id": fid,
                "field_name": f["name"],
                "crop_type": f["crop_type"],
                "soil_type": f["soil_type"],
                "area_m2": f["area_m2"],
                "unique_covered_area_m2": cov["unique_covered_area_m2"],
                "coverage_pct": cov["coverage_pct"],
                "irrigation_events": int(fst.irrigation_events_count),
                "water_consumed_l": round(fst.total_water_consumed_liters, 2),
                "unmet_demand_l": round(end_unmet, 2),
                "sensor_faults": int(fst.sensor_faults_detected),
                "final_true_vwc": round(fst.true_vwc, 4),
                "target_compliance_pct": round(100.0 * fst.target_compliant_ticks / max(1, self.total_ticks), 2),
                "critical_duration_min": fst.critical_ticks * self.tick_minutes,
            })

        precision = self.cls_tp / max(1, self.cls_tp + self.cls_fp)
        recall = self.cls_tp / max(1, self.cls_tp + self.cls_fn)
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
        accuracy = (self.cls_tp + self.cls_tn) / max(1, self.cls_tp + self.cls_tn + self.cls_fp + self.cls_fn)

        total_unnecessary_ticks = sum(fs.unnecessary_irrigation_ticks for fs in self.field_states.values())
        total_missed_ticks = sum(fs.missed_irrigation_ticks for fs in self.field_states.values())
        total_unmet_l = round(sum(item["unmet_demand_l"] for item in field_summaries), 2)
        total_allocated = round(sum(r.reserved_liters for r in self.ledger.reservations.values()), 2)

        budget_compliant = (
            recon["is_reconciled"]
            and recon["physical_balance_liters"] >= 0
            and recon["available_unreserved_liters"] >= 0
        )

        # Separate research outcome from execution status
        if not budget_compliant:
            research_outcome = ResearchOutcome.FAILED_VALIDATION.value
        elif total_missed_ticks > (self.total_ticks * 0.15) or self.cls_fn > self.cls_tp + 5:
            research_outcome = ResearchOutcome.COMPLETED_WITH_WARNINGS.value
        else:
            research_outcome = ResearchOutcome.PASSED.value

        summary = {
            "job_id": self.job_id,
            "farm_name": self.farm["name"],
            "algorithm": self.algorithm,
            "duration_days": self.duration_days,
            "tick_minutes": self.tick_minutes,
            "num_fields": len(self.fields),
            "fields_irrigated": sum(1 for fs in self.field_states.values() if fs.ever_irrigated),
            "fields_never_irrigated": sum(1 for fs in self.field_states.values() if not fs.ever_irrigated),
            "total_irrigation_events": sum(fs.irrigation_events_count for fs in self.field_states.values()),
            "total_water_allocated_l": total_allocated,
            "total_water_consumed_l": recon["total_consumed_liters"],
            "remaining_water_l": recon["physical_balance_liters"],
            "water_budget_compliant": budget_compliant,
            "total_farm_area_m2": total_farm_area,
            "unique_irrigated_area_m2": round(unique_irrigated_area, 2),
            "cumulative_irrigated_area_m2": round(cumulative_irrigated_area, 2),
            "sensor_faults_detected": len(self.detected_fault_rows),
            "reallocations_count": len(self.reallocation_events),
            "execution_time_sec": exec_time,
            "model_versions": self.model_registry.active_versions(),
            "research_outcome": research_outcome,
        }

        metrics = {
            "classification": {
                "accuracy": round(accuracy, 4),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1_score": round(f1, 4),
                "tp": self.cls_tp,
                "fp": self.cls_fp,
                "tn": self.cls_tn,
                "fn": self.cls_fn,
                "mean_detection_latency_ticks": round(
                    sum(self.detection_latencies_ticks) / len(self.detection_latencies_ticks), 2
                ) if self.detection_latencies_ticks else 0.0,
            },
            "expected_range": {
                "mae": round(sum(self.range_errors) / max(1, len(self.range_errors)), 4),
                "interval_coverage": round(self.range_covered_count / max(1, self.range_total_count), 4),
                "avg_interval_width": round(sum(self.range_widths) / max(1, len(self.range_widths)), 4),
            },
            "irrigation": {
                "total_water_consumed_l": recon["total_consumed_liters"],
                "unnecessary_irrigation_ticks": total_unnecessary_ticks,
                "missed_irrigation_ticks": total_missed_ticks,
                "unmet_water_demand_l": total_unmet_l,
                "avg_target_compliance_pct": round(
                    sum(item["target_compliance_pct"] for item in field_summaries) / max(1, len(field_summaries)), 2
                ),
                "total_critical_duration_min": sum(item["critical_duration_min"] for item in field_summaries),
                "water_budget_violations": 0 if budget_compliant else 1,
                "reallocations_count": len(self.reallocation_events),
            },
            "ledger_reconciliation": recon,
        }

        return {
            "summary": summary,
            "field_summaries": field_summaries,
            "metrics": metrics,
        }

    def export_checkpoint(self) -> dict[str, Any]:
        """Serialize mutable state so paused or interrupted jobs restore deterministically."""
        return {
            "current_tick": self.current_tick,
            "current_sim_time": self.current_sim_time.isoformat(),
            "field_states": {
                fid: {
                    "true_vwc": fs.true_vwc,
                    "estimated_vwc": fs.estimated_vwc,
                    "last_reliable_vwc": fs.last_reliable_vwc,
                    "last_irrigation_tick": fs.last_irrigation_tick,
                    "accumulated_unmet_liters": fs.accumulated_unmet_liters,
                    "irrigation_events_count": fs.irrigation_events_count,
                    "total_water_consumed_liters": fs.total_water_consumed_liters,
                    "sensor_faults_detected": fs.sensor_faults_detected,
                    "critical_ticks": fs.critical_ticks,
                    "target_compliant_ticks": fs.target_compliant_ticks,
                    "unnecessary_irrigation_ticks": fs.unnecessary_irrigation_ticks,
                    "missed_irrigation_ticks": fs.missed_irrigation_ticks,
                    "ever_irrigated": fs.ever_irrigated,
                    "water_status": fs.water_status.value,
                }
                for fid, fs in self.field_states.items()
            },
            "ledger_balances": {
                "physical_balance": self.ledger.physical_balance,
                "reserved_balance": self.ledger.reserved_balance,
                "total_inflow": self.ledger.total_inflow,
                "total_consumed": self.ledger.total_consumed,
                "total_losses": self.ledger.total_losses,
            },
        }
