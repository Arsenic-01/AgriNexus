from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.state_machines import RESERVATION_TRANSITIONS, ReservationStatus, validate_transition


def _r3(val: float) -> float:
    return round(float(val), 3)


@dataclass
class WaterReservation:
    id: str
    job_id: str
    field_id: str
    schedule_id: str
    allocation_id: str | None
    reserved_liters: float
    consumed_liters: float = 0.0
    released_liters: float = 0.0
    status: ReservationStatus = ReservationStatus.RESERVED

    @property
    def outstanding_liters(self) -> float:
        return max(0.0, _r3(self.reserved_liters - self.consumed_liters - self.released_liters))


class WaterLedgerSystem:
    """
    Authoritative double-ledger water accounting engine combining:
    1. Tank Ledger (physical balance, inflow, replenishment, reservations, consumption, losses)
    2. Irrigation Ledger (append-only field/schedule/allocation events & reallocations)

    Core invariants (checked on every mutation and via reconcile()):
      physical_balance = initial_water + inflow - consumed - tank_losses >= 0
      outstanding_reservations = sum(res.outstanding_liters) >= 0
      available_unreserved = physical_balance - outstanding_reservations >= 0
      outstanding_reservations <= physical_balance
    """

    def __init__(
        self,
        job_id: str,
        initial_water_liters: float,
        start_time: datetime,
    ) -> None:
        if initial_water_liters < 0:
            raise ValueError("Initial tank balance cannot be negative")
        self.job_id = job_id
        self.initial_water = _r3(initial_water_liters)
        self.total_inflow = 0.0
        self.total_consumed = 0.0
        self.total_losses = 0.0
        self.physical_balance = _r3(initial_water_liters)
        self.reserved_balance = 0.0

        self.reservations: dict[str, WaterReservation] = {}
        self.tank_ledger: list[dict[str, Any]] = []
        self.irrigation_ledger: list[dict[str, Any]] = []
        self._seen_keys: set[str] = set()

        self._append_tank_entry(
            idempotency_key=f"init:{job_id}",
            tick=0,
            ts=start_time,
            event_type="Initial Balance",
            delta_physical=self.initial_water,
            delta_reserved=0.0,
            reason="Initial simulation tank water budget",
        )

    @property
    def available_unreserved(self) -> float:
        return max(0.0, _r3(self.physical_balance - self.reserved_balance))

    def _assert_invariants(self) -> None:
        if self.physical_balance < -0.001:
            raise AssertionError(f"Negative physical balance: {self.physical_balance}")
        if self.reserved_balance < -0.001:
            raise AssertionError(f"Negative reserved balance: {self.reserved_balance}")
        if self.reserved_balance > self.physical_balance + 0.001:
            raise AssertionError(
                f"Reserved balance {self.reserved_balance} exceeds physical balance {self.physical_balance}"
            )
        expected_phys = _r3(self.initial_water + self.total_inflow - self.total_consumed - self.total_losses)
        if abs(expected_phys - self.physical_balance) > 0.02:
            raise AssertionError(
                f"Tank balance drift: expected={expected_phys}, actual={self.physical_balance}"
            )

    def _append_tank_entry(
        self,
        idempotency_key: str,
        tick: int,
        ts: datetime,
        event_type: str,
        delta_physical: float,
        delta_reserved: float,
        reason: str,
    ) -> dict[str, Any] | None:
        tank_key = f"tank:{idempotency_key}"
        if tank_key in self._seen_keys:
            return None
        self._seen_keys.add(tank_key)
        entry = {
            "id": str(uuid.uuid4()),
            "job_id": self.job_id,
            "idempotency_key": tank_key,
            "event_tick": tick,
            "event_timestamp": ts.isoformat(),
            "event_type": event_type,
            "delta_physical_liters": _r3(delta_physical),
            "delta_reserved_liters": _r3(delta_reserved),
            "physical_balance_after": max(0.0, _r3(self.physical_balance)),
            "reserved_balance_after": max(0.0, _r3(self.reserved_balance)),
            "available_unreserved_after": self.available_unreserved,
            "reason": reason,
        }
        self.tank_ledger.append(entry)
        return entry

    def _append_irrigation_entry(
        self,
        idempotency_key: str,
        field_id: str | None,
        schedule_id: str | None,
        allocation_id: str | None,
        tick: int,
        ts: datetime,
        event_type: str,
        requested_liters: float = 0.0,
        reserved_liters: float = 0.0,
        released_liters: float = 0.0,
        reallocated_liters: float = 0.0,
        consumed_liters: float = 0.0,
        previous_status: str = "",
        updated_status: str = "",
        source_field_id: str | None = None,
        destination_field_id: str | None = None,
        reason: str = "",
    ) -> dict[str, Any] | None:
        irr_key = f"irr:{idempotency_key}"
        if irr_key in self._seen_keys:
            return None
        self._seen_keys.add(irr_key)
        entry = {
            "id": str(uuid.uuid4()),
            "job_id": self.job_id,
            "field_id": field_id,
            "schedule_id": schedule_id,
            "allocation_id": allocation_id,
            "idempotency_key": irr_key,
            "event_tick": tick,
            "event_timestamp": ts.isoformat(),
            "event_type": event_type,
            "requested_liters": _r3(requested_liters),
            "reserved_liters": _r3(reserved_liters),
            "released_liters": _r3(released_liters),
            "reallocated_liters": _r3(reallocated_liters),
            "consumed_liters": _r3(consumed_liters),
            "previous_status": previous_status,
            "updated_status": updated_status,
            "source_field_id": source_field_id,
            "destination_field_id": destination_field_id,
            "reason": reason,
        }
        self.irrigation_ledger.append(entry)
        return entry

    def replenish(
        self,
        amount_liters: float,
        tick: int,
        ts: datetime,
        reason: str = "Scheduled tank replenishment",
        idempotency_key: str | None = None,
        is_harvested_rain: bool = False,
    ) -> float:
        amount = _r3(max(0.0, amount_liters))
        if amount <= 0:
            return 0.0
        key = idempotency_key or f"replenish:{tick}:{uuid.uuid4().hex[:8]}"
        self.total_inflow = _r3(self.total_inflow + amount)
        self.physical_balance = _r3(self.physical_balance + amount)
        self._append_tank_entry(
            idempotency_key=key,
            tick=tick,
            ts=ts,
            event_type="Inflow" if is_harvested_rain else "Replenishment",
            delta_physical=amount,
            delta_reserved=0.0,
            reason=reason,
        )
        self._assert_invariants()
        return amount

    def reserve(
        self,
        field_id: str,
        schedule_id: str,
        allocation_id: str | None,
        requested_liters: float,
        amount_liters: float,
        tick: int,
        ts: datetime,
        reason: str,
        idempotency_key: str | None = None,
    ) -> WaterReservation:
        amount = _r3(amount_liters)
        if amount <= 0:
            raise ValueError("Reservation amount must be positive")
        if amount > self.available_unreserved + 0.001:
            raise ValueError(
                f"Insufficient unreserved water ({self.available_unreserved} L) for reservation ({amount} L)"
            )
        amount = min(amount, self.available_unreserved)

        res_id = str(uuid.uuid4())
        res = WaterReservation(
            id=res_id,
            job_id=self.job_id,
            field_id=field_id,
            schedule_id=schedule_id,
            allocation_id=allocation_id,
            reserved_liters=amount,
            status=ReservationStatus.RESERVED,
        )
        self.reservations[res_id] = res
        self.reserved_balance = _r3(self.reserved_balance + amount)

        key = idempotency_key or f"reserve:{schedule_id}:{tick}"
        self._append_tank_entry(
            idempotency_key=key,
            tick=tick,
            ts=ts,
            event_type="Reservation",
            delta_physical=0.0,
            delta_reserved=amount,
            reason=reason,
        )
        self._append_irrigation_entry(
            idempotency_key=key,
            field_id=field_id,
            schedule_id=schedule_id,
            allocation_id=allocation_id,
            tick=tick,
            ts=ts,
            event_type="Allocation Created",
            requested_liters=requested_liters,
            reserved_liters=amount,
            previous_status="Pending",
            updated_status=ReservationStatus.RESERVED.value,
            reason=reason,
        )
        self._assert_invariants()
        return res

    def consume_from_reservation(
        self,
        reservation_id: str,
        amount_liters: float,
        tick: int,
        ts: datetime,
        reason: str = "Active sprinkler irrigation consumption",
        idempotency_key: str | None = None,
    ) -> float:
        res = self.reservations.get(reservation_id)
        if res is None:
            raise KeyError(f"Reservation not found: {reservation_id}")
        consumable = min(_r3(max(0.0, amount_liters)), res.outstanding_liters, self.physical_balance)
        if consumable <= 0:
            return 0.0

        prev_status = res.status.value
        res.consumed_liters = _r3(res.consumed_liters + consumable)
        if res.outstanding_liters <= 0.001:
            validate_transition(res.status, ReservationStatus.CONSUMED, RESERVATION_TRANSITIONS, "Reservation")
            res.status = ReservationStatus.CONSUMED
        else:
            validate_transition(res.status, ReservationStatus.PARTIALLY_CONSUMED, RESERVATION_TRANSITIONS, "Reservation")
            res.status = ReservationStatus.PARTIALLY_CONSUMED

        self.total_consumed = _r3(self.total_consumed + consumable)
        self.physical_balance = max(0.0, _r3(self.physical_balance - consumable))
        self.reserved_balance = max(0.0, _r3(self.reserved_balance - consumable))

        key = idempotency_key or f"consume:{reservation_id}:{tick}"
        self._append_tank_entry(
            idempotency_key=key,
            tick=tick,
            ts=ts,
            event_type="Physical Consumption",
            delta_physical=-consumable,
            delta_reserved=-consumable,
            reason=reason,
        )
        self._append_irrigation_entry(
            idempotency_key=key,
            field_id=res.field_id,
            schedule_id=res.schedule_id,
            allocation_id=res.allocation_id,
            tick=tick,
            ts=ts,
            event_type="Water Consumed",
            consumed_liters=consumable,
            previous_status=prev_status,
            updated_status=res.status.value,
            reason=reason,
        )
        self._assert_invariants()
        return consumable

    def release_reservation(
        self,
        reservation_id: str,
        tick: int,
        ts: datetime,
        reason: str,
        release_amount: float | None = None,
        event_type: str = "Reservation Released",
        target_status: ReservationStatus = ReservationStatus.RELEASED,
        idempotency_key: str | None = None,
    ) -> float:
        res = self.reservations.get(reservation_id)
        if res is None:
            return 0.0
        outstanding = res.outstanding_liters
        if outstanding <= 0.001:
            return 0.0

        to_release = outstanding if release_amount is None else min(outstanding, _r3(max(0.0, release_amount)))
        if to_release <= 0:
            return 0.0

        prev_status = res.status.value
        res.released_liters = _r3(res.released_liters + to_release)
        if res.outstanding_liters <= 0.001:
            validate_transition(res.status, target_status, RESERVATION_TRANSITIONS, "Reservation")
            res.status = target_status

        self.reserved_balance = max(0.0, _r3(self.reserved_balance - to_release))
        key = idempotency_key or f"release:{reservation_id}:{tick}:{uuid.uuid4().hex[:6]}"
        self._append_tank_entry(
            idempotency_key=key,
            tick=tick,
            ts=ts,
            event_type="Reservation Release",
            delta_physical=0.0,
            delta_reserved=-to_release,
            reason=reason,
        )
        self._append_irrigation_entry(
            idempotency_key=key,
            field_id=res.field_id,
            schedule_id=res.schedule_id,
            allocation_id=res.allocation_id,
            tick=tick,
            ts=ts,
            event_type=event_type,
            released_liters=to_release,
            previous_status=prev_status,
            updated_status=res.status.value,
            reason=reason,
        )
        self._assert_invariants()
        return to_release

    def record_reallocation_event(
        self,
        source_field_id: str,
        destination_field_id: str,
        destination_schedule_id: str,
        destination_allocation_id: str | None,
        reallocated_liters: float,
        tick: int,
        ts: datetime,
        reason: str,
    ) -> None:
        self._append_irrigation_entry(
            idempotency_key=f"realloc:{source_field_id}:{destination_field_id}:{tick}:{uuid.uuid4().hex[:6]}",
            field_id=destination_field_id,
            schedule_id=destination_schedule_id,
            allocation_id=destination_allocation_id,
            tick=tick,
            ts=ts,
            event_type="Water Reallocated",
            reallocated_liters=_r3(reallocated_liters),
            reserved_liters=_r3(reallocated_liters),
            previous_status="Released",
            updated_status="Reserved",
            source_field_id=source_field_id,
            destination_field_id=destination_field_id,
            reason=reason,
        )

    def record_schedule_lifecycle_event(
        self,
        field_id: str,
        schedule_id: str,
        tick: int,
        ts: datetime,
        event_type: str,
        previous_status: str,
        updated_status: str,
        reason: str,
    ) -> None:
        self._append_irrigation_entry(
            idempotency_key=f"sched:{schedule_id}:{event_type}:{tick}:{uuid.uuid4().hex[:6]}",
            field_id=field_id,
            schedule_id=schedule_id,
            allocation_id=None,
            tick=tick,
            ts=ts,
            event_type=event_type,
            previous_status=previous_status,
            updated_status=updated_status,
            reason=reason,
        )

    def get_reservation_for_schedule(self, schedule_id: str) -> WaterReservation | None:
        for res in self.reservations.values():
            if res.schedule_id == schedule_id:
                return res
        return None

    def field_outstanding_reserved(self, field_id: str) -> float:
        return _r3(sum(r.outstanding_liters for r in self.reservations.values() if r.field_id == field_id))

    def reconcile(self) -> dict[str, Any]:
        sum_outstanding = _r3(sum(r.outstanding_liters for r in self.reservations.values()))
        sum_consumed = _r3(sum(r.consumed_liters for r in self.reservations.values()))
        expected_phys = _r3(self.initial_water + self.total_inflow - self.total_consumed - self.total_losses)
        expected_avail = _r3(expected_phys - sum_outstanding)

        phys_ok = abs(expected_phys - self.physical_balance) <= 0.02 and self.physical_balance >= -0.001
        res_ok = abs(sum_outstanding - self.reserved_balance) <= 0.02 and self.reserved_balance >= -0.001
        cons_ok = abs(sum_consumed - self.total_consumed) <= 0.02
        avail_ok = expected_avail >= -0.001

        return {
            "is_reconciled": phys_ok and res_ok and cons_ok and avail_ok,
            "initial_water_liters": self.initial_water,
            "total_inflow_liters": self.total_inflow,
            "total_consumed_liters": self.total_consumed,
            "total_losses_liters": self.total_losses,
            "physical_balance_liters": self.physical_balance,
            "reserved_balance_liters": self.reserved_balance,
            "available_unreserved_liters": self.available_unreserved,
            "reservation_outstanding_sum_liters": sum_outstanding,
            "checks": {
                "physical_balance_matches": phys_ok,
                "reserved_balance_matches": res_ok,
                "consumed_sum_matches": cons_ok,
                "non_negative_available": avail_ok,
            },
        }
