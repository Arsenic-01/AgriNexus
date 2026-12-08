from __future__ import annotations

from enum import Enum
from typing import TypeVar


class JobStatus(str, Enum):
    DRAFT = "Draft"
    QUEUED = "Queued"
    RUNNING = "Running"
    PAUSED = "Paused"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


class ResearchOutcome(str, Enum):
    NOT_EVALUATED = "Not Evaluated"
    PASSED = "Passed"
    FAILED_VALIDATION = "Failed Validation"
    COMPLETED_WITH_WARNINGS = "Completed with Warnings"


class FieldOperationalStatus(str, Enum):
    AVAILABLE = "Available"
    UNAVAILABLE = "Unavailable"
    MAINTENANCE = "Maintenance"
    DISABLED = "Disabled"


class FieldWaterStatus(str, Enum):
    HEALTHY = "Healthy"
    WATER_REQUIRED = "Water Required"
    CRITICAL = "Critical"
    SATURATED = "Saturated"
    UNKNOWN = "Unknown"


class SensorStatus(str, Enum):
    VALID = "Valid"
    INVALID = "Invalid"
    DEGRADED = "Degraded"
    OFFLINE = "Offline"
    UNDER_REVIEW = "Under Review"


class SprinklerStatus(str, Enum):
    IDLE = "Idle"
    ACTIVE = "Active"
    UNAVAILABLE = "Unavailable"
    FAULTY = "Faulty"
    MAINTENANCE = "Maintenance"


class ScheduleStatus(str, Enum):
    PENDING = "Pending"
    SCHEDULED = "Scheduled"
    ACTIVE = "Active"
    PAUSED = "Paused"
    FROZEN = "Frozen"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"
    FAILED = "Failed"


class ReservationStatus(str, Enum):
    RESERVED = "Reserved"
    PARTIALLY_CONSUMED = "Partially Consumed"
    RELEASED = "Released"
    CONSUMED = "Consumed"
    CANCELLED = "Cancelled"


class SensorFaultStatus(str, Enum):
    DETECTED = "Detected"
    ACKNOWLEDGED = "Acknowledged"
    UNDER_VERIFICATION = "Under Verification"
    RESOLVED = "Resolved"


JOB_TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.DRAFT: {JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.CANCELLED},
    JobStatus.QUEUED: {JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.FAILED},
    JobStatus.RUNNING: {JobStatus.PAUSED, JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED},
    JobStatus.PAUSED: {JobStatus.RUNNING, JobStatus.CANCELLED, JobStatus.FAILED},
    JobStatus.COMPLETED: set(),
    JobStatus.FAILED: {JobStatus.QUEUED},
    JobStatus.CANCELLED: set(),
}

SCHEDULE_TRANSITIONS: dict[ScheduleStatus, set[ScheduleStatus]] = {
    ScheduleStatus.PENDING: {ScheduleStatus.SCHEDULED, ScheduleStatus.ACTIVE, ScheduleStatus.FROZEN, ScheduleStatus.CANCELLED, ScheduleStatus.FAILED},
    ScheduleStatus.SCHEDULED: {ScheduleStatus.ACTIVE, ScheduleStatus.PAUSED, ScheduleStatus.FROZEN, ScheduleStatus.CANCELLED, ScheduleStatus.FAILED},
    ScheduleStatus.ACTIVE: {ScheduleStatus.PAUSED, ScheduleStatus.FROZEN, ScheduleStatus.COMPLETED, ScheduleStatus.CANCELLED, ScheduleStatus.FAILED},
    ScheduleStatus.PAUSED: {ScheduleStatus.ACTIVE, ScheduleStatus.SCHEDULED, ScheduleStatus.FROZEN, ScheduleStatus.CANCELLED, ScheduleStatus.FAILED},
    ScheduleStatus.FROZEN: {ScheduleStatus.SCHEDULED, ScheduleStatus.PENDING, ScheduleStatus.CANCELLED},
    ScheduleStatus.COMPLETED: set(),
    ScheduleStatus.CANCELLED: set(),
    ScheduleStatus.FAILED: set(),
}

RESERVATION_TRANSITIONS: dict[ReservationStatus, set[ReservationStatus]] = {
    ReservationStatus.RESERVED: {ReservationStatus.PARTIALLY_CONSUMED, ReservationStatus.CONSUMED, ReservationStatus.RELEASED, ReservationStatus.CANCELLED},
    ReservationStatus.PARTIALLY_CONSUMED: {ReservationStatus.CONSUMED, ReservationStatus.RELEASED, ReservationStatus.CANCELLED},
    ReservationStatus.RELEASED: set(),
    ReservationStatus.CONSUMED: set(),
    ReservationStatus.CANCELLED: set(),
}

SENSOR_FAULT_TRANSITIONS: dict[SensorFaultStatus, set[SensorFaultStatus]] = {
    SensorFaultStatus.DETECTED: {SensorFaultStatus.ACKNOWLEDGED, SensorFaultStatus.UNDER_VERIFICATION, SensorFaultStatus.RESOLVED},
    SensorFaultStatus.ACKNOWLEDGED: {SensorFaultStatus.UNDER_VERIFICATION, SensorFaultStatus.RESOLVED},
    SensorFaultStatus.UNDER_VERIFICATION: {SensorFaultStatus.ACKNOWLEDGED, SensorFaultStatus.RESOLVED, SensorFaultStatus.DETECTED},
    SensorFaultStatus.RESOLVED: {SensorFaultStatus.DETECTED, SensorFaultStatus.ACKNOWLEDGED, SensorFaultStatus.UNDER_VERIFICATION},
}

E = TypeVar("E", bound=Enum)


def validate_transition(current: E, target: E, table: dict[E, set[E]], entity_name: str) -> E:
    if current == target:
        return target
    allowed = table.get(current, set())
    if target not in allowed:
        raise ValueError(
            f"Invalid {entity_name} transition: {current.value} -> {target.value}"
        )
    return target
