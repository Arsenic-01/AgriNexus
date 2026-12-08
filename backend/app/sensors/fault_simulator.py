from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from app.agriculture.profiles import SENSOR_PHYSICAL_BOUNDS


FAULT_TYPES = (
    "missing",
    "disconnection",
    "stuck",
    "noise",
    "spike",
    "drop",
    "drift",
    "impossible",
    "stale",
    "intermittent",
    "inconsistent_neighbor",
)


@dataclass
class FaultSpec:
    sensor_id: str
    fault_type: str
    start_tick: int
    end_tick: int
    severity: float = 1.0  # 0.2 to 3.0
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class SimulatedReading:
    sensor_id: str
    field_id: str | None
    sensor_type: str
    tick: int
    true_value: float
    observed_value: float | None
    is_missing: bool
    reading_age_ticks: int
    injected_fault_active: bool
    injected_fault_type: str | None


class VirtualSensorNetwork:
    """
    Generates realistic noisy sensor readings from physical simulation ground truth,
    then applies configured fault injections independently of detection logic.
    """

    DEFAULT_NOISE_STD: dict[str, float] = {
        "soil_moisture": 0.35,   # % VWC
        "temperature": 0.25,     # °C
        "humidity": 1.0,         # %
        "rainfall": 0.08,        # mm
        "wind_speed": 0.18,      # m/s
        "water_flow": 0.4,       # L/min
        "tank_level": 1.5,       # L
    }

    def __init__(self, seed: int = 42, global_noise_scale: float = 1.0) -> None:
        self.seed = seed
        self.global_noise_scale = max(0.0, global_noise_scale)
        self.fault_specs: list[FaultSpec] = []
        self._stuck_cache: dict[str, float] = {}
        self._last_valid_tick: dict[str, int] = {}
        self._last_observed: dict[str, float] = {}

    def configure_faults(self, fault_specs: list[dict[str, Any]]) -> None:
        self.fault_specs = []
        for item in fault_specs:
            ftype = str(item.get("fault_type", "spike"))
            if ftype not in FAULT_TYPES:
                ftype = "spike"
            self.fault_specs.append(
                FaultSpec(
                    sensor_id=str(item["sensor_id"]),
                    fault_type=ftype,
                    start_tick=int(item.get("start_tick", 0)),
                    end_tick=int(item.get("end_tick", 999999)),
                    severity=float(item.get("severity", 1.0)),
                    params=dict(item.get("params", {})),
                )
            )

    def add_fault(self, item: dict[str, Any]) -> None:
        ftype = str(item.get("fault_type", "spike"))
        if ftype not in FAULT_TYPES:
            ftype = "spike"
        self.fault_specs.append(
            FaultSpec(
                sensor_id=str(item["sensor_id"]),
                fault_type=ftype,
                start_tick=int(item.get("start_tick", 0)),
                end_tick=int(item.get("end_tick", 999999)),
                severity=float(item.get("severity", 1.0)),
                params=dict(item.get("params", {})),
            )
        )

    def _active_fault(self, sensor_id: str, tick: int) -> FaultSpec | None:
        for f in self.fault_specs:
            if f.sensor_id == sensor_id and f.start_tick <= tick <= f.end_tick:
                return f
        return None

    def sample_sensor(
        self,
        sensor: dict[str, Any],
        true_value: float,
        tick: int,
    ) -> SimulatedReading:
        sid = str(sensor["id"])
        stype = str(sensor["sensor_type"])
        fid = str(sensor["field_id"]) if sensor.get("field_id") else None

        rng = random.Random(self.seed * 104729 + hash(sid) % 100000 + tick * 97)
        base_std = self.DEFAULT_NOISE_STD.get(stype, 0.3) * self.global_noise_scale
        lo, hi = SENSOR_PHYSICAL_BOUNDS.get(stype, (-1e6, 1e6))

        # Baseline healthy reading
        observed: float | None = max(lo, min(hi, true_value + rng.gauss(0.0, base_std)))
        is_missing = False
        age_ticks = 0

        fault = self._active_fault(sid, tick)
        fault_active = False
        fault_type: str | None = None

        if fault is not None:
            fault_active = True
            fault_type = fault.fault_type
            sev = max(0.2, fault.severity)

            if fault_type in ("missing", "disconnection"):
                observed = None
                is_missing = True
                age_ticks = max(1, tick - self._last_valid_tick.get(sid, tick))
            elif fault_type == "stuck":
                if sid not in self._stuck_cache:
                    self._stuck_cache[sid] = round(true_value, 3)
                observed = self._stuck_cache[sid]
            elif fault_type == "stale":
                if sid in self._last_observed:
                    observed = self._last_observed[sid]
                    age_ticks = max(1, tick - self._last_valid_tick.get(sid, tick))
                else:
                    self._last_observed[sid] = float(observed)
            elif fault_type == "noise":
                extra_std = base_std * (5.0 + 4.0 * sev) + (3.5 * sev if stype == "soil_moisture" else 2.5 * sev)
                observed = max(lo, min(hi, true_value + rng.gauss(0.0, extra_std)))
            elif fault_type == "spike":
                mag = (22.0 * sev) if stype == "soil_moisture" else (14.0 * sev)
                observed = min(hi * 1.15, true_value + mag)
            elif fault_type == "drop":
                mag = (18.0 * sev) if stype == "soil_moisture" else (12.0 * sev)
                observed = max(lo - 5.0, true_value - mag)
            elif fault_type == "drift":
                elapsed = max(1, tick - fault.start_tick + 1)
                rate = (0.35 * sev) if stype == "soil_moisture" else (0.25 * sev)
                observed = true_value + elapsed * rate
            elif fault_type == "impossible":
                observed = 118.5 if stype in ("soil_moisture", "humidity") else (-45.0 if stype == "temperature" else -15.0)
            elif fault_type == "intermittent":
                if tick % 3 != 0:
                    observed = None
                    is_missing = True
                    age_ticks = max(1, tick - self._last_valid_tick.get(sid, tick))
                else:
                    observed = true_value + rng.gauss(0.0, base_std * 4.5 * sev)
            elif fault_type == "inconsistent_neighbor":
                offset = (16.0 * sev) if stype == "soil_moisture" else (9.0 * sev)
                observed = true_value + offset
        else:
            # Clear stuck value once fault ends
            self._stuck_cache.pop(sid, None)

        if not is_missing and observed is not None:
            observed = round(float(observed), 3)
            if not fault_active:
                self._last_valid_tick[sid] = tick
                self._last_observed[sid] = observed

        return SimulatedReading(
            sensor_id=sid,
            field_id=fid,
            sensor_type=stype,
            tick=tick,
            true_value=round(float(true_value), 3),
            observed_value=observed,
            is_missing=is_missing,
            reading_age_ticks=age_ticks,
            injected_fault_active=fault_active,
            injected_fault_type=fault_type,
        )
