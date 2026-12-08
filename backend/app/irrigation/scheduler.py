from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from app.core.state_machines import ReservationStatus, ScheduleStatus, SCHEDULE_TRANSITIONS, validate_transition
from app.ledger.accounting import WaterLedgerSystem
from app.optimization.allocator import AllocationCandidate, FieldDemandAssessment


@dataclass
class IrrigationSchedule:
    id: str
    job_id: str
    field_id: str
    status: ScheduleStatus
    scheduled_start_tick: int
    scheduled_end_tick: int
    scheduled_start: datetime
    scheduled_end: datetime
    active_flow_l_min: float
    allocated_liters: float
    consumed_liters: float = 0.0
    actual_start: datetime | None = None
    actual_end: datetime | None = None
    reason: str = ""
    reservation_id: str | None = None
    allocation_id: str | None = None
    frozen_at_tick: int | None = None


class IrrigationScheduler:
    """
    Manages zone-wise irrigation schedules, execution ticks, pump capacity tracking,
    and flagship Dynamic Irrigation Rights Reallocation with hysteresis cooldowns.
    """

    def __init__(self, job_id: str, tick_minutes: int = 5, cooldown_ticks: int = 6) -> None:
        self.job_id = job_id
        self.tick_minutes = tick_minutes
        self.cooldown_ticks = cooldown_ticks
        self.schedules: dict[str, IrrigationSchedule] = {}
        self._last_reallocation_tick: dict[str, int] = {}

    def active_pump_flow_l_min(self) -> float:
        return round(
            sum(s.active_flow_l_min for s in self.schedules.values() if s.status == ScheduleStatus.ACTIVE),
            2,
        )

    def has_active_for_field(self, field_id: str) -> bool:
        return any(s.field_id == field_id and s.status == ScheduleStatus.ACTIVE for s in self.schedules.values())

    def has_pending_or_scheduled_for_field(self, field_id: str) -> bool:
        return any(
            s.field_id == field_id and s.status in (ScheduleStatus.PENDING, ScheduleStatus.SCHEDULED, ScheduleStatus.PAUSED)
            for s in self.schedules.values()
        )

    def create_schedule_and_reserve(
        self,
        candidate: AllocationCandidate,
        start_tick: int,
        start_time: datetime,
        ledger: WaterLedgerSystem,
        activate_immediately: bool = False,
    ) -> IrrigationSchedule:
        if candidate.active_flow_l_min <= 0 or candidate.allocated_liters <= 0:
            raise ValueError("Schedule requires positive flow rate and positive allocation")

        duration_ticks = max(1, int(round(candidate.duration_minutes / self.tick_minutes)))
        end_tick = start_tick + duration_ticks
        end_time = start_time + timedelta(minutes=duration_ticks * self.tick_minutes)

        sched_id = str(uuid.uuid4())
        alloc_id = str(uuid.uuid4())
        initial_status = ScheduleStatus.ACTIVE if activate_immediately else ScheduleStatus.SCHEDULED

        res = ledger.reserve(
            field_id=candidate.field_id,
            schedule_id=sched_id,
            allocation_id=alloc_id,
            requested_liters=candidate.requested_liters,
            amount_liters=candidate.allocated_liters,
            tick=start_tick,
            ts=start_time,
            reason=candidate.explanation,
        )

        sched = IrrigationSchedule(
            id=sched_id,
            job_id=self.job_id,
            field_id=candidate.field_id,
            status=initial_status,
            scheduled_start_tick=start_tick,
            scheduled_end_tick=end_tick,
            scheduled_start=start_time,
            scheduled_end=end_time,
            actual_start=start_time if activate_immediately else None,
            active_flow_l_min=candidate.active_flow_l_min,
            allocated_liters=candidate.allocated_liters,
            reason=candidate.explanation,
            reservation_id=res.id,
            allocation_id=alloc_id,
        )
        self.schedules[sched_id] = sched

        if activate_immediately:
            ledger.record_schedule_lifecycle_event(
                field_id=candidate.field_id,
                schedule_id=sched_id,
                tick=start_tick,
                ts=start_time,
                event_type="Irrigation Started",
                previous_status=ScheduleStatus.SCHEDULED.value,
                updated_status=ScheduleStatus.ACTIVE.value,
                reason="Immediate irrigation cycle started",
            )

        return sched

    def step_execution(
        self,
        tick: int,
        sim_time: datetime,
        ledger: WaterLedgerSystem,
        max_pump_capacity_l_min: float,
    ) -> dict[str, float]:
        """
        Advance scheduled/active irrigations by one tick.
        Returns map {field_id: liters_applied_this_tick}.
        """
        applied_by_field: dict[str, float] = {}
        active_flow = self.active_pump_flow_l_min()

        # Activate due scheduled entries if pump capacity allows
        for sched in sorted(self.schedules.values(), key=lambda s: s.scheduled_start_tick):
            if sched.status == ScheduleStatus.SCHEDULED and sched.scheduled_start_tick <= tick:
                if active_flow + sched.active_flow_l_min <= max_pump_capacity_l_min + 0.01:
                    validate_transition(sched.status, ScheduleStatus.ACTIVE, SCHEDULE_TRANSITIONS, "Schedule")
                    sched.status = ScheduleStatus.ACTIVE
                    if sched.actual_start is None:
                        sched.actual_start = sim_time
                    active_flow += sched.active_flow_l_min
                    ledger.record_schedule_lifecycle_event(
                        field_id=sched.field_id,
                        schedule_id=sched.id,
                        tick=tick,
                        ts=sim_time,
                        event_type="Irrigation Started",
                        previous_status=ScheduleStatus.SCHEDULED.value,
                        updated_status=ScheduleStatus.ACTIVE.value,
                        reason="Scheduled irrigation start time reached",
                    )

        # Consume water for active schedules
        for sched in list(self.schedules.values()):
            if sched.status != ScheduleStatus.ACTIVE or not sched.reservation_id:
                continue
            res = ledger.reservations.get(sched.reservation_id)
            if res is None or res.outstanding_liters <= 0.001:
                validate_transition(sched.status, ScheduleStatus.COMPLETED, SCHEDULE_TRANSITIONS, "Schedule")
                sched.status = ScheduleStatus.COMPLETED
                sched.actual_end = sim_time
                continue

            tick_liters = min(sched.active_flow_l_min * self.tick_minutes, res.outstanding_liters)
            consumed = ledger.consume_from_reservation(
                reservation_id=sched.reservation_id,
                amount_liters=tick_liters,
                tick=tick,
                ts=sim_time,
                reason=f"Tick {tick} irrigation delivery for schedule {sched.id[:8]}",
            )
            sched.consumed_liters = round(sched.consumed_liters + consumed, 3)
            applied_by_field[sched.field_id] = round(applied_by_field.get(sched.field_id, 0.0) + consumed, 3)

            if res.outstanding_liters <= 0.001 or ledger.physical_balance <= 0.001:
                # Release any tiny residual if tank hit 0
                if res.outstanding_liters > 0.001:
                    ledger.release_reservation(
                        reservation_id=sched.reservation_id,
                        tick=tick,
                        ts=sim_time,
                        reason="Physical tank depleted during irrigation",
                    )
                validate_transition(sched.status, ScheduleStatus.COMPLETED, SCHEDULE_TRANSITIONS, "Schedule")
                sched.status = ScheduleStatus.COMPLETED
                sched.actual_end = sim_time
                ledger.record_schedule_lifecycle_event(
                    field_id=sched.field_id,
                    schedule_id=sched.id,
                    tick=tick,
                    ts=sim_time,
                    event_type="Irrigation Completed",
                    previous_status=ScheduleStatus.ACTIVE.value,
                    updated_status=ScheduleStatus.COMPLETED.value,
                    reason=f"Completed irrigation ({sched.consumed_liters:.1f} L delivered)",
                )

        return applied_by_field

    def freeze_and_reallocate(
        self,
        source_field_id: str,
        trigger_reason: str,
        tick: int,
        sim_time: datetime,
        ledger: WaterLedgerSystem,
        needy_assessments: list[FieldDemandAssessment],
        max_pump_capacity_l_min: float,
    ) -> list[dict[str, Any]]:
        """
        Flagship Dynamic Irrigation Rights Reallocation:
        1. Freeze active/scheduled schedule(s) on source_field_id.
        2. Release unconsumed reservation back to tank unreserved pool (never consumed water).
        3. Reallocate released water to highest-priority eligible competing field(s).
        4. Record both Tank Ledger & Irrigation Ledger entries + return reallocation events.
        """
        last_tick = self._last_reallocation_tick.get(source_field_id, -9999)
        if tick - last_tick < self.cooldown_ticks:
            return []

        frozen_events: list[dict[str, Any]] = []
        total_released = 0.0

        for sched in list(self.schedules.values()):
            if sched.field_id != source_field_id:
                continue
            if sched.status not in (ScheduleStatus.SCHEDULED, ScheduleStatus.ACTIVE, ScheduleStatus.PAUSED, ScheduleStatus.PENDING):
                continue

            prev = sched.status.value
            validate_transition(sched.status, ScheduleStatus.FROZEN, SCHEDULE_TRANSITIONS, "Schedule")
            sched.status = ScheduleStatus.FROZEN
            sched.frozen_at_tick = tick
            sched.reason = trigger_reason

            ledger.record_schedule_lifecycle_event(
                field_id=source_field_id,
                schedule_id=sched.id,
                tick=tick,
                ts=sim_time,
                event_type="Irrigation Frozen",
                previous_status=prev,
                updated_status=ScheduleStatus.FROZEN.value,
                reason=trigger_reason,
            )

            if sched.reservation_id:
                released = ledger.release_reservation(
                    reservation_id=sched.reservation_id,
                    tick=tick,
                    ts=sim_time,
                    reason=f"Released unconsumed water after schedule frozen: {trigger_reason}",
                    event_type="Reservation Released",
                    target_status=ReservationStatus.RELEASED,
                )
                total_released = round(total_released + released, 3)

        if total_released <= 0.5:
            return []

        self._last_reallocation_tick[source_field_id] = tick

        # Identify neediest eligible competing fields
        competing = [
            a for a in needy_assessments
            if a.field_id != source_field_id
            and a.availability.is_available
            and a.gross_demand_liters >= 15.0
            and not self.has_active_for_field(a.field_id)
        ]
        competing.sort(key=lambda a: a.priority_score, reverse=True)

        remaining_released = min(total_released, ledger.available_unreserved)
        remaining_pump = max(0.0, max_pump_capacity_l_min - self.active_pump_flow_l_min())

        for dest in competing:
            if remaining_released < 15.0:
                break
            alloc_vol = round(min(remaining_released, dest.gross_demand_liters), 3)
            if alloc_vol < 15.0:
                continue
            flow = min(dest.availability.total_active_flow_l_min, max(5.0, remaining_pump if remaining_pump >= 5.0 else dest.availability.total_active_flow_l_min))
            duration_min = round(alloc_vol / flow, 2)
            cand = AllocationCandidate(
                field_id=dest.field_id,
                requested_liters=dest.gross_demand_liters,
                allocated_liters=alloc_vol,
                priority_score=dest.priority_score,
                active_flow_l_min=flow,
                duration_minutes=duration_min,
                explanation=(
                    f"Reallocated {alloc_vol:.1f} L released from field {source_field_id[:8]} ({trigger_reason}) "
                    f"to {dest.field_name} (priority {dest.priority_score:.1f}/100)"
                ),
            )
            activate_now = remaining_pump >= flow
            new_sched = self.create_schedule_and_reserve(
                candidate=cand,
                start_tick=tick if activate_now else tick + 2,
                start_time=sim_time if activate_now else sim_time + timedelta(minutes=2 * self.tick_minutes),
                ledger=ledger,
                activate_immediately=activate_now,
            )
            if activate_now:
                remaining_pump = max(0.0, remaining_pump - flow)

            ledger.record_reallocation_event(
                source_field_id=source_field_id,
                destination_field_id=dest.field_id,
                destination_schedule_id=new_sched.id,
                destination_allocation_id=new_sched.allocation_id,
                reallocated_liters=alloc_vol,
                tick=tick,
                ts=sim_time,
                reason=cand.explanation,
            )
            remaining_released = round(remaining_released - alloc_vol, 3)
            frozen_events.append({
                "source_field_id": source_field_id,
                "destination_field_id": dest.field_id,
                "destination_field_name": dest.field_name,
                "reallocated_liters": alloc_vol,
                "total_released_liters": total_released,
                "reason": cand.explanation,
                "tick": tick,
                "sim_time": sim_time.isoformat(),
            })

        return frozen_events
