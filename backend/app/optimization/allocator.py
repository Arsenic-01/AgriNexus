from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

import numpy as np
from scipy.optimize import linprog

from app.agriculture.profiles import CROP_PROFILES, SOIL_PROFILES
from app.agriculture.water_balance import calculate_net_and_gross_demand_liters
from app.core.state_machines import FieldOperationalStatus, SprinklerStatus


@dataclass
class FieldAvailabilityResult:
    field_id: str
    is_available: bool
    reasons: list[str]
    active_sprinklers: list[dict[str, Any]]
    total_active_flow_l_min: float
    effective_efficiency: float


@dataclass
class FieldDemandAssessment:
    field_id: str
    field_name: str
    estimated_vwc: float | None
    predicted_future_vwc: float | None
    target_vwc: float
    critical_vwc: float
    net_demand_liters: float
    gross_demand_liters: float
    priority_score: float
    sensor_validity: str
    sensor_reliability: float
    fallback_used: bool
    weather_influence: str
    hours_since_last_irrigation: float
    accumulated_unmet_liters: float
    availability: FieldAvailabilityResult
    explanation: str


@dataclass
class AllocationCandidate:
    field_id: str
    requested_liters: float
    allocated_liters: float
    priority_score: float
    active_flow_l_min: float
    duration_minutes: float
    explanation: str


def check_field_availability(
    field_data: dict[str, Any],
    sprinklers: list[dict[str, Any]],
    has_active_irrigation: bool,
    has_pending_or_scheduled: bool,
    sensor_validity: str,
    fallback_available: bool,
    current_rainfall_mm: float,
    estimated_vwc: float | None,
    available_tank_liters: float,
    remaining_pump_capacity_l_min: float,
) -> FieldAvailabilityResult:
    reasons: list[str] = []
    op_status = field_data.get("operational_status", FieldOperationalStatus.AVAILABLE.value)

    if op_status == FieldOperationalStatus.DISABLED.value:
        reasons.append("Field is disabled")
    elif op_status == FieldOperationalStatus.MAINTENANCE.value:
        reasons.append("Field is under maintenance")
    elif op_status == FieldOperationalStatus.UNAVAILABLE.value:
        reasons.append("Field is marked unavailable")

    if has_active_irrigation:
        reasons.append("Irrigation already active on field")
    if has_pending_or_scheduled:
        reasons.append("Field already has a pending/scheduled irrigation cycle")

    if sensor_validity == "INVALID" and not fallback_available:
        reasons.append("Critical soil moisture sensor invalid and no verified fallback available (Review Required)")

    if current_rainfall_mm >= 0.35:
        reasons.append(f"Active rainfall ({current_rainfall_mm:.2f} mm/tick) detected over field")

    soil = SOIL_PROFILES.get(field_data.get("soil_type", "loam"), SOIL_PROFILES["loam"])
    if estimated_vwc is not None and estimated_vwc >= soil.field_capacity * 1.03:
        reasons.append(f"Soil moisture ({estimated_vwc*100:.1f}%) is at or above field capacity")

    usable_sprinklers = [
        sp for sp in sprinklers
        if sp.get("operational_status", SprinklerStatus.IDLE.value) in (SprinklerStatus.IDLE.value, SprinklerStatus.ACTIVE.value)
    ]
    total_flow = sum(float(sp.get("flow_rate_l_min", 0.0)) for sp in usable_sprinklers)
    if not usable_sprinklers or total_flow <= 0:
        reasons.append("No operational sprinklers available on field")

    if remaining_pump_capacity_l_min <= 0.1:
        reasons.append("Farm pump capacity currently saturated by simultaneous zones")

    if available_tank_liters < 5.0:
        reasons.append("Insufficient unreserved water remaining in tank")

    eff = (
        sum(float(sp.get("efficiency", 0.85)) * float(sp.get("flow_rate_l_min", 1.0)) for sp in usable_sprinklers)
        / max(1e-6, total_flow)
    ) if usable_sprinklers else 0.85

    return FieldAvailabilityResult(
        field_id=str(field_data["id"]),
        is_available=len(reasons) == 0,
        reasons=reasons,
        active_sprinklers=usable_sprinklers,
        total_active_flow_l_min=round(total_flow, 2),
        effective_efficiency=round(eff, 4),
    )


def compute_field_priority_score(
    estimated_vwc: float,
    predicted_future_vwc: float,
    target_vwc: float,
    critical_vwc: float,
    drought_sensitivity: float,
    growth_stage: str,
    hours_since_last_irrigation: float,
    accumulated_unmet_liters: float,
    sensor_reliability: float,
    expected_rain_mm: float,
) -> tuple[float, dict[str, float]]:
    """
    Documented explainable priority formula in [0, 100]:
      - 35% current moisture deficit toward target/critical
      - 25% forecast future deficit
      - 15% crop drought sensitivity & growth stage multiplier
      - 10% time since last irrigation (starvation prevention)
      - 10% accumulated unmet water demand
      - 5%  sensor reliability confidence weight
      Minus penalty when significant rainfall is expected.
    """
    span = max(0.03, target_vwc - critical_vwc)
    curr_deficit_ratio = min(1.5, max(0.0, (target_vwc - estimated_vwc) / span))
    fut_deficit_ratio = min(1.5, max(0.0, (target_vwc - predicted_future_vwc) / span))

    stage_mult = {"initial": 0.9, "development": 1.05, "mid": 1.15, "late": 0.8}.get(growth_stage, 1.0)
    crop_term = min(1.3, drought_sensitivity * stage_mult) / 1.3

    recency_term = min(1.0, hours_since_last_irrigation / 48.0)
    unmet_term = min(1.0, accumulated_unmet_liters / 600.0)
    rel_term = max(0.0, min(1.0, sensor_reliability / 100.0))

    raw = (
        35.0 * (curr_deficit_ratio / 1.5)
        + 25.0 * (fut_deficit_ratio / 1.5)
        + 15.0 * crop_term
        + 10.0 * recency_term
        + 10.0 * unmet_term
        + 5.0 * rel_term
    )
    # Critical urgency boost if below critical threshold
    if estimated_vwc <= critical_vwc or predicted_future_vwc <= critical_vwc:
        raw += 15.0
    # Weather rain discount
    if expected_rain_mm >= 3.0:
        raw -= min(25.0, expected_rain_mm * 2.5)

    score = round(max(0.0, min(100.0, raw)), 2)
    breakdown = {
        "current_deficit_component": round(35.0 * (curr_deficit_ratio / 1.5), 2),
        "future_deficit_component": round(25.0 * (fut_deficit_ratio / 1.5), 2),
        "crop_sensitivity_component": round(15.0 * crop_term, 2),
        "recency_component": round(10.0 * recency_term, 2),
        "unmet_demand_component": round(10.0 * unmet_term, 2),
        "reliability_component": round(5.0 * rel_term, 2),
    }
    return score, breakdown


def optimize_water_allocations(
    candidates: list[FieldDemandAssessment],
    available_water_liters: float,
    remaining_pump_capacity_l_min: float,
    min_allocation_liters: float = 15.0,
) -> list[AllocationCandidate]:
    """
    Constrained linear programming (SciPy HiGHS) water allocator maximizing
    priority-weighted water delivery subject to:
      0 <= alloc_i <= gross_demand_i
      sum(alloc_i) <= available_water_liters
    Enforces simultaneous flow guard by selecting top priority fields within
    remaining_pump_capacity_l_min when activating immediately, while preventing
    starvation when water permits partial proportional sharing.
    """
    eligible = [
        c for c in candidates
        if c.availability.is_available and c.gross_demand_liters >= min_allocation_liters
    ]
    if not eligible or available_water_liters < min_allocation_liters:
        return []

    eligible.sort(key=lambda c: c.priority_score, reverse=True)

    # Filter to fields that can fit within pump flow budget (greedy admission by priority)
    flow_admitted: list[FieldDemandAssessment] = []
    used_flow = 0.0
    for c in eligible:
        f_flow = min(c.availability.total_active_flow_l_min, remaining_pump_capacity_l_min - used_flow)
        if f_flow >= 5.0:
            flow_admitted.append(c)
            used_flow += f_flow

    if not flow_admitted:
        return []

    n = len(flow_admitted)
    demands = np.array([c.gross_demand_liters for c in flow_admitted], dtype=float)
    priorities = np.array([max(1.0, c.priority_score) for c in flow_admitted], dtype=float)

    total_demand = float(np.sum(demands))
    budget = float(max(0.0, available_water_liters))

    if total_demand <= budget:
        allocs = demands
    else:
        # Concave 2-segment piecewise-linear HiGHS LP for priority-weighted equitable scarcity allocation:
        # prevents winner-take-all starvation (e.g. 985L vs 15L) while preserving priority preference.
        weights = np.power(priorities, 1.5)
        total_w = float(np.sum(weights))
        core_caps = np.minimum(demands, budget * (weights / max(1e-6, total_w)))

        # If any field's equitable share falls below min_allocation_liters under extreme scarcity,
        # consolidate budget onto the highest-priority fields that can receive a meaningful cycle (>= min_allocation_liters).
        while np.sum(core_caps > 0) > 1:
            active_idx = np.where(core_caps > 0)[0]
            min_active = float(np.min(core_caps[active_idx]))
            if min_active >= min_allocation_liters:
                break
            lowest_i = active_idx[int(np.argmin(priorities[active_idx]))]
            weights[lowest_i] = 0.0
            total_w = float(np.sum(weights))
            if total_w <= 0.0:
                break
            core_caps = np.minimum(demands, budget * (weights / total_w))

        extra_caps = np.maximum(0.0, demands - core_caps)
        # Variables: [core_0..core_{n-1}, extra_0..extra_{n-1}]
        c_obj = np.concatenate([-priorities, -0.45 * priorities])
        a_ub = np.ones((1, 2 * n), dtype=float)
        b_ub = np.array([budget], dtype=float)
        bounds = [(0.0, float(core_caps[i])) for i in range(n)] + [
            (0.0, float(extra_caps[i])) for i in range(n)
        ]

        res = linprog(
            c=c_obj,
            A_ub=a_ub,
            b_ub=b_ub,
            bounds=bounds,
            method="highs",
        )
        if res.success and res.x is not None:
            allocs = np.maximum(0.0, res.x[:n] + res.x[n:])
        else:
            allocs = core_caps

    results: list[AllocationCandidate] = []
    remaining_flow = remaining_pump_capacity_l_min
    # Clamp rounded per-field allocations to the 0.001 L budget ceiling so multi-field rounding never overdraws the ledger
    remaining_budget_l = math.floor(budget * 1000.0 + 1e-9) / 1000.0
    for c, vol in zip(flow_admitted, allocs):
        vol_r = min(remaining_budget_l, round(float(vol), 3))
        if vol_r < min_allocation_liters:
            continue
        flow = round(min(c.availability.total_active_flow_l_min, remaining_flow), 2)
        if flow <= 0:
            continue
        remaining_budget_l = round(max(0.0, remaining_budget_l - vol_r), 3)
        remaining_flow = max(0.0, remaining_flow - flow)
        duration_min = round(vol_r / flow, 2)
        results.append(
            AllocationCandidate(
                field_id=c.field_id,
                requested_liters=c.gross_demand_liters,
                allocated_liters=vol_r,
                priority_score=c.priority_score,
                active_flow_l_min=flow,
                duration_minutes=duration_min,
                explanation=(
                    f"{c.field_name} allocated {vol_r:.1f} L of {c.gross_demand_liters:.1f} L demand "
                    f"(priority {c.priority_score:.1f}/100, active flow {flow:.1f} L/min, duration {duration_min:.1f} min). "
                    f"{c.explanation}"
                ),
            )
        )
    return results
