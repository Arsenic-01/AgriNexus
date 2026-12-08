from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(min_length=4, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, min_length=4, max_length=120)
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=6, max_length=128)


class JobUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    algorithm: Literal["proposed", "fixed_schedule", "soil_threshold"] | None = None
    sim_speed: float | None = Field(default=None, gt=0.1, le=100.0)
    initial_water_budget_l: float | None = Field(default=None, ge=0.0, le=500000.0)


class RandomFarmRequest(BaseModel):
    seed: int = 101
    num_fields: int = Field(default=4, ge=2, le=12)
    name: str | None = None


class CustomFarmCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    width_m: float = Field(default=120.0, gt=10.0, le=2000.0)
    length_m: float = Field(default=90.0, gt=10.0, le=2000.0)
    pump_capacity_l_min: float = Field(default=120.0, gt=5.0, le=2000.0)
    rainwater_harvesting_enabled: bool = False


class SpatialUpdateRequest(BaseModel):
    fields: list[dict[str, Any]]
    sensors: list[dict[str, Any]]
    sprinklers: list[dict[str, Any]]
    tanks: list[dict[str, Any]] | None = None


class CreateJobRequest(BaseModel):
    farm_id: str
    name: str = Field(min_length=2, max_length=140)
    algorithm: Literal["proposed", "fixed_schedule", "soil_threshold"] = "proposed"
    duration_days: int = Field(default=7, ge=1, le=30)
    tick_minutes: Literal[5, 10, 15, 30, 60] = 5
    initial_water_budget_l: float = Field(default=1000.0, ge=0.0, le=500000.0)
    max_pump_capacity_l_min: float = Field(default=120.0, gt=1.0, le=2000.0)
    forecast_horizon_hours: int = Field(default=12, ge=1, le=48)
    weather_profile: str = "temperate_mixed"
    random_seed: int = 42
    sim_speed: float = Field(default=8.0, gt=0.1, le=100.0)
    sensor_noise_scale: float = Field(default=1.0, ge=0.0, le=5.0)
    start_sim_time: str | None = None
    weather_events: list[dict[str, Any]] = Field(default_factory=list)
    fault_config: list[dict[str, Any]] = Field(default_factory=list)
    water_replenishments: list[dict[str, Any]] = Field(default_factory=list)
    start_immediately: bool = False
    fast_mode: bool = False


class SpeedUpdateRequest(BaseModel):
    sim_speed: float = Field(gt=0.1, le=100.0)


class RainfallEventRequest(BaseModel):
    start_tick: int | None = None
    end_tick: int | None = None
    condition: str = "heavy_rain"
    rainfall_mm_per_hour: float = Field(default=20.0, ge=0.1, le=200.0)
    field_ids: list[str] = Field(default_factory=list)
    unexpected: bool = True


class FaultInjectRequest(BaseModel):
    sensor_id: str
    fault_type: str = "spike"
    start_tick: int | None = None
    end_tick: int | None = None
    severity: float = Field(default=1.2, ge=0.2, le=3.0)


class ReplenishRequest(BaseModel):
    amount_liters: float = Field(gt=0.0, le=100000.0)
    reason: str = "Manual reservoir replenishment"


class FaultStatusUpdateRequest(BaseModel):
    status: Literal["Detected", "Acknowledged", "Under Verification", "Resolved"]


class BenchmarkRunRequest(BaseModel):
    farm_id: str
    scenario_id: str | None = None
    scenario_name: str = "7-Day Comparative Evaluation"
    seeds: list[int] = Field(default_factory=lambda: [42, 101, 202])
    duration_days: int = Field(default=5, ge=1, le=14)
    initial_water_budget_l: float = Field(default=1000.0, ge=50.0, le=100000.0)
    weather_profile: str = "temperate_mixed"
    fault_config: list[dict[str, Any]] = Field(default_factory=list)
    weather_events: list[dict[str, Any]] = Field(default_factory=list)
