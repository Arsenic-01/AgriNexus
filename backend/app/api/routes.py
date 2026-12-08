from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import FileResponse, StreamingResponse

from app.agriculture.geometry import (
    analyze_sprinkler_coverage,
    point_in_polygon,
    polygon_area,
    polygons_overlap,
    rect_to_polygon,
    suggest_sensor_placements,
    suggest_sprinkler_placements,
)
from app.agriculture.profiles import CROP_PROFILES, SENSOR_PHYSICAL_BOUNDS, SENSOR_UNITS, SOIL_PROFILES
from app.benchmarks.scenarios import build_mandatory_scenarios, run_comparative_benchmark
from app.core.config import get_settings
from app.core.security import AuthenticatedUser, create_access_token, get_current_user, hash_password, verify_password
from app.core.state_machines import JobStatus, ResearchOutcome, SENSOR_FAULT_TRANSITIONS, SensorFaultStatus, validate_transition
from app.farms.generators import build_random_farm, build_sample_farm
from app.jobs.controller import JobController
from app.ml.models import ModelRegistry
from app.ml.train_pipeline import run_full_training_and_evaluation
from app.reports.generator import export_rows_to_csv
from app.repositories.sqlite_repo import SQLiteRepository
from app.schemas.api import (
    BenchmarkRunRequest,
    CreateJobRequest,
    CustomFarmCreateRequest,
    FaultInjectRequest,
    FaultStatusUpdateRequest,
    JobUpdateRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RainfallEventRequest,
    RandomFarmRequest,
    RegisterRequest,
    ReplenishRequest,
    SpatialUpdateRequest,
    SpeedUpdateRequest,
)
from app.sensors.fault_simulator import FAULT_TYPES

repo = SQLiteRepository()
model_registry = ModelRegistry()
controller = JobController(repo=repo, model_registry=model_registry)

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------
# 1. Authentication & Dashboard
# ------------------------------------------------------------------
@router.post("/auth/register", status_code=201)
def register(req: RegisterRequest) -> dict[str, Any]:
    existing = repo.get_user_by_email(req.email)
    if existing:
        raise HTTPException(status_code=409, detail="Account with this email already exists")
    user = repo.create_user(email=req.email, password=req.password, full_name=req.full_name)
    # Seed a sample farm for new users so they can run simulations immediately
    sample = build_sample_farm(owner_id=user["id"])
    repo.save_farm_bundle(sample)
    token = create_access_token(user_id=user["id"], email=user["email"], role=user["role"])
    return {"access_token": token, "token_type": "bearer", "user": user}


@router.post("/auth/login")
def login(req: LoginRequest) -> dict[str, Any]:
    user = repo.get_user_by_email(req.email)
    if not user or not verify_password(req.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user_id=user["id"], email=user["email"], role=user["role"])
    safe_user = {k: v for k, v in user.items() if k != "password_hash"}
    return {"access_token": token, "token_type": "bearer", "user": safe_user}


@router.get("/auth/me")
def me(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    u = repo.get_user_by_id(current_user.id)
    if not u:
        raise HTTPException(status_code=404, detail="Profile not found")
    return u


@router.patch("/auth/me")
def update_me(req: ProfileUpdateRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    auth_row = repo.get_user_auth_by_id(current_user.id)
    if not auth_row:
        raise HTTPException(status_code=404, detail="Profile not found")

    if req.email is not None:
        normalized = req.email.lower().strip()
        existing = repo.get_user_by_email(normalized)
        if existing and existing["id"] != current_user.id:
            raise HTTPException(status_code=409, detail="Email is already in use by another account")

    new_hash: str | None = None
    if req.new_password is not None:
        if not req.current_password or not verify_password(req.current_password, auth_row["password_hash"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        new_hash = hash_password(req.new_password)

    updated = repo.update_user(
        current_user.id,
        full_name=req.full_name,
        email=req.email,
        new_password_hash=new_hash,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Profile not found")

    token = create_access_token(user_id=updated["id"], email=updated["email"], role=updated["role"])
    return {"user": updated, "access_token": token}


@router.delete("/auth/me")
def delete_me(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    deleted = repo.delete_user(current_user.id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Profile not found")
    return {"status": "deleted", "user_id": current_user.id}


@router.get("/dashboard/stats")
def dashboard_stats(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    stats = repo.get_dashboard_stats(current_user.id, current_user.role)
    recent_jobs = repo.list_jobs(current_user.id)[:8]
    farms = repo.list_farms(current_user.id)
    return {
        "stats": stats,
        "recent_jobs": recent_jobs,
        "farms": farms[:6],
        "model_status": model_registry.manifest.get("status", "training_required"),
        "model_versions": model_registry.active_versions(),
    }


@router.get("/reference/profiles")
def get_reference_profiles() -> dict[str, Any]:
    return {
        "crops": {k: vars(v) for k, v in CROP_PROFILES.items()},
        "soils": {k: vars(v) for k, v in SOIL_PROFILES.items()},
        "sensor_units": SENSOR_UNITS,
        "sensor_bounds": SENSOR_PHYSICAL_BOUNDS,
        "fault_types": list(FAULT_TYPES),
        "weather_profiles": ["temperate_mixed", "hot_dry", "sunny", "cloudy_humid", "monsoon_rain"],
        "algorithms": [
            {"id": "proposed", "name": "Method C — Apollo AgriNexus (Reliability-Aware)"},
            {"id": "soil_threshold", "name": "Baseline B — Soil Moisture Threshold"},
            {"id": "fixed_schedule", "name": "Baseline A — Fixed Schedule"},
        ],
    }


# ------------------------------------------------------------------
# 2. Farms & Spatial Editor
# ------------------------------------------------------------------
@router.get("/farms")
def list_farms(current_user: AuthenticatedUser = Depends(get_current_user)) -> list[dict[str, Any]]:
    return repo.list_farms(current_user.id)


@router.post("/farms/sample", status_code=201)
def create_sample_farm(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    bundle = build_sample_farm(owner_id=current_user.id)
    return repo.save_farm_bundle(bundle)


@router.post("/farms/random", status_code=201)
def create_random_farm(req: RandomFarmRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    bundle = build_random_farm(owner_id=current_user.id, seed=req.seed, num_fields=req.num_fields, name=req.name)
    return repo.save_farm_bundle(bundle)


@router.post("/farms", status_code=201)
def create_custom_farm(req: CustomFarmCreateRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    fid = str(uuid.uuid4())
    tank_id = str(uuid.uuid4())
    fld_id = str(uuid.uuid4())
    crop = CROP_PROFILES["wheat"]
    soil = SOIL_PROFILES["loam"]
    poly = rect_to_polygon(16.0, 10.0, 30.0, 32.0)
    bundle = {
        "farm": {
            "id": fid,
            "owner_id": current_user.id,
            "name": req.name,
            "description": req.description or "Custom user-configured farm",
            "source_type": "custom",
            "random_seed": None,
            "width_m": req.width_m,
            "length_m": req.length_m,
            "total_area_m2": round(polygon_area(poly), 2),
            "pump_capacity_l_min": req.pump_capacity_l_min,
            "rainwater_harvesting_enabled": req.rainwater_harvesting_enabled,
            "archived": False,
        },
        "tanks": [{
            "id": tank_id,
            "farm_id": fid,
            "name": "Primary Water Tank",
            "x_m": 6.0,
            "y_m": round(req.length_m * 0.5, 1),
            "radius_m": 3.5,
            "capacity_liters": 3000.0,
            "initial_level_liters": 1000.0,
            "operational_status": "Available",
        }],
        "fields": [{
            "id": fld_id,
            "farm_id": fid,
            "name": "Field 1",
            "boundary_coords": poly,
            "x_m": 16.0,
            "y_m": 10.0,
            "width_m": 30.0,
            "length_m": 32.0,
            "area_m2": round(polygon_area(poly), 2),
            "crop_type": "wheat",
            "soil_type": "loam",
            "growth_stage": "mid",
            "root_depth_m": crop.root_depth_m,
            "initial_vwc": 0.23,
            "target_vwc_min": crop.target_vwc_min,
            "target_vwc_max": crop.target_vwc_max,
            "field_capacity": soil.field_capacity,
            "wilting_point": soil.wilting_point,
            "saturation_point": soil.saturation_point,
            "operational_status": "Available",
            "water_status": "Water Required",
        }],
        "sensors": [
            {"id": str(uuid.uuid4()), "farm_id": fid, "field_id": fld_id, "name": "SM-1A", "sensor_type": "soil_moisture", "x_m": 31.0, "y_m": 26.0, "z_m": 0.2, "unit": "% VWC", "latest_reading": 23.0, "reliability_score": 100.0, "validity_status": "Valid"},
            {"id": str(uuid.uuid4()), "farm_id": fid, "field_id": None, "name": "TEMP-01", "sensor_type": "temperature", "x_m": 6.0, "y_m": 12.0, "z_m": 1.5, "unit": "°C", "latest_reading": 26.0, "reliability_score": 100.0, "validity_status": "Valid"},
            {"id": str(uuid.uuid4()), "farm_id": fid, "field_id": None, "name": "HUM-01", "sensor_type": "humidity", "x_m": 6.0, "y_m": 16.0, "z_m": 1.5, "unit": "%", "latest_reading": 58.0, "reliability_score": 100.0, "validity_status": "Valid"},
            {"id": str(uuid.uuid4()), "farm_id": fid, "field_id": None, "name": "RAIN-01", "sensor_type": "rainfall", "x_m": 6.0, "y_m": 20.0, "z_m": 1.5, "unit": "mm", "latest_reading": 0.0, "reliability_score": 100.0, "validity_status": "Valid"},
            {"id": str(uuid.uuid4()), "farm_id": fid, "field_id": None, "name": "WIND-01", "sensor_type": "wind_speed", "x_m": 6.0, "y_m": 24.0, "z_m": 1.5, "unit": "m/s", "latest_reading": 2.4, "reliability_score": 100.0, "validity_status": "Valid"},
        ],
        "sprinklers": [
            {"id": str(uuid.uuid4()), "farm_id": fid, "field_id": fld_id, "name": "SP-1A", "x_m": 31.0, "y_m": 26.0, "coverage_radius_m": 13.0, "flow_rate_l_min": 24.0, "efficiency": 0.85, "operational_status": "Idle"},
        ],
    }
    return repo.save_farm_bundle(bundle)


@router.get("/farms/{farm_id}")
def get_farm(farm_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    bundle = repo.get_farm_bundle(farm_id, current_user.id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Farm not found")
    return bundle


@router.delete("/farms/{farm_id}")
def delete_farm(farm_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    ok = repo.archive_farm(farm_id, current_user.id)
    if not ok:
        raise HTTPException(status_code=404, detail="Farm not found")
    return {"archived": True, "farm_id": farm_id}


@router.put("/farms/{farm_id}/spatial")
def update_farm_spatial(
    farm_id: str,
    req: SpatialUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    settings = get_settings()
    if len(req.fields) > settings.max_fields_per_farm:
        raise HTTPException(status_code=400, detail=f"Maximum {settings.max_fields_per_farm} fields permitted per farm")

    # Validate field geometry & non-overlapping boundaries
    polys: list[tuple[str, list[list[float]]]] = []
    field_map: dict[str, dict[str, Any]] = {}
    for fld in req.fields:
        if not fld.get("boundary_coords"):
            fld["boundary_coords"] = rect_to_polygon(float(fld["x_m"]), float(fld["y_m"]), float(fld["width_m"]), float(fld["length_m"]))
        area = polygon_area(fld["boundary_coords"])
        if area <= 1.0:
            raise HTTPException(status_code=400, detail=f"Field '{fld.get('name')}' has invalid polygon area")
        fld["area_m2"] = round(area, 2)
        fid = str(fld.get("id") or uuid.uuid4())
        fld["id"] = fid
        field_map[fid] = fld
        polys.append((fld.get("name", fid), fld["boundary_coords"]))

    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            if polygons_overlap(polys[i][1], polys[j][1]):
                raise HTTPException(
                    status_code=400,
                    detail=f"Spatial overlap detected between '{polys[i][0]}' and '{polys[j][0]}'",
                )

    # Validate field-level sensors & sprinklers lie inside their associated field
    for s in req.sensors:
        fid = s.get("field_id")
        if fid and fid in field_map:
            if not point_in_polygon(float(s["x_m"]), float(s["y_m"]), field_map[fid]["boundary_coords"]):
                raise HTTPException(
                    status_code=400,
                    detail=f"Sensor '{s.get('name')}' is positioned outside field '{field_map[fid]['name']}'",
                )
        s.setdefault("unit", SENSOR_UNITS.get(s["sensor_type"], ""))

    for sp in req.sprinklers:
        fid = sp.get("field_id")
        if not fid or fid not in field_map:
            raise HTTPException(status_code=400, detail=f"Sprinkler '{sp.get('name')}' must belong to a valid field")
        if not point_in_polygon(float(sp["x_m"]), float(sp["y_m"]), field_map[fid]["boundary_coords"]):
            raise HTTPException(
                status_code=400,
                detail=f"Sprinkler '{sp.get('name')}' is positioned outside field '{field_map[fid]['name']}'",
            )

    updated = repo.update_farm_spatial(farm_id, current_user.id, req.fields, req.sensors, req.sprinklers, req.tanks)
    if not updated:
        raise HTTPException(status_code=404, detail="Farm not found")
    return updated


@router.get("/farms/{farm_id}/coverage-check")
def check_farm_coverage(farm_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    bundle = repo.get_farm_bundle(farm_id, current_user.id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Farm not found")

    field_analyses = []
    for fld in bundle["fields"]:
        fid = fld["id"]
        f_sensors = [s for s in bundle["sensors"] if s.get("field_id") == fid]
        f_sprinklers = [sp for sp in bundle["sprinklers"] if sp.get("field_id") == fid]
        cov = analyze_sprinkler_coverage(fld["boundary_coords"], f_sprinklers)
        s_adv = suggest_sensor_placements(fld["boundary_coords"], f_sensors)
        sp_adv = suggest_sprinkler_placements(fld["boundary_coords"])
        field_analyses.append({
            "field_id": fid,
            "field_name": fld["name"],
            "sprinkler_coverage": cov,
            "sensor_advisor": s_adv,
            "suggested_sprinklers": sp_adv,
        })
    return {"farm_id": farm_id, "fields": field_analyses}


# ------------------------------------------------------------------
# 3. Simulation Jobs & Real-time Streaming
# ------------------------------------------------------------------
@router.get("/jobs")
def list_jobs(current_user: AuthenticatedUser = Depends(get_current_user)) -> list[dict[str, Any]]:
    return repo.list_jobs(current_user.id)


@router.post("/jobs", status_code=201)
async def create_job(req: CreateJobRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    settings = get_settings()
    if req.duration_days > settings.max_simulation_days:
        raise HTTPException(status_code=400, detail=f"Duration cannot exceed {settings.max_simulation_days} days")

    bundle = repo.get_farm_bundle(req.farm_id, current_user.id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Selected farm not found")

    total_area_m2 = sum(float(f["area_m2"]) for f in bundle["fields"])
    recommended_budget_l = round(total_area_m2 * 12.0 * (req.duration_days / 7.0), 1)
    budget_warning = None
    if req.initial_water_budget_l < recommended_budget_l * 0.45:
        budget_warning = (
            f"Water budget ({req.initial_water_budget_l:.0f} L) is significantly below estimated "
            f"{req.duration_days}-day multi-field demand (~{recommended_budget_l:.0f} L for {total_area_m2:.0f} m²); "
            "scarcity prioritization will apply."
        )

    start_dt = (
        datetime.fromisoformat(req.start_sim_time.replace("Z", "+00:00"))
        if req.start_sim_time
        else datetime(2026, 7, 1, 6, 0, tzinfo=timezone.utc)
    )
    total_ticks = (req.duration_days * 24 * 60) // req.tick_minutes
    job_id = str(uuid.uuid4())
    record = {
        "id": job_id,
        "owner_id": current_user.id,
        "farm_id": req.farm_id,
        "name": req.name,
        "status": JobStatus.DRAFT.value,
        "research_outcome": ResearchOutcome.NOT_EVALUATED.value,
        "algorithm": req.algorithm,
        "random_seed": req.random_seed,
        "start_sim_time": start_dt.isoformat(),
        "duration_days": req.duration_days,
        "tick_minutes": req.tick_minutes,
        "current_tick": 0,
        "total_ticks": total_ticks,
        "current_sim_time": start_dt.isoformat(),
        "sim_speed": req.sim_speed,
        "initial_water_budget_l": req.initial_water_budget_l,
        "max_pump_capacity_l_min": req.max_pump_capacity_l_min,
        "forecast_horizon_hours": req.forecast_horizon_hours,
        "weather_profile": req.weather_profile,
        "config": {
            "weather_events": req.weather_events,
            "fault_config": req.fault_config,
            "water_replenishments": req.water_replenishments,
            "sensor_noise_scale": req.sensor_noise_scale,
            "model_versions": model_registry.active_versions(),
        },
        "snapshot": bundle,
    }
    created = repo.create_job(record)
    if req.start_immediately:
        await controller.start_job(job_id, current_user.id, fast_mode=req.fast_mode)
        created = repo.get_job(job_id, current_user.id) or created
    return {"job": created, "budget_warning": budget_warning, "recommended_budget_l": recommended_budget_l}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.patch("/jobs/{job_id}")
def update_job(
    job_id: str,
    req: JobUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] != JobStatus.DRAFT.value and (
        req.algorithm is not None or req.initial_water_budget_l is not None
    ):
        raise HTTPException(
            status_code=400,
            detail="Algorithm and initial water budget can only be changed while job is in Draft status",
        )
    if req.sim_speed is not None:
        controller.set_speed(job_id, req.sim_speed)
    updated = repo.update_job_metadata(
        job_id=job_id,
        owner_id=current_user.id,
        name=req.name,
        algorithm=req.algorithm,
        sim_speed=req.sim_speed,
        initial_water_budget_l=req.initial_water_budget_l,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Job not found")
    return updated


@router.delete("/jobs/{job_id}")
async def delete_job(
    job_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] == JobStatus.RUNNING.value:
        await controller.cancel_job(job_id, current_user.id)
    controller._engines.pop(job_id, None)
    deleted = repo.delete_job(job_id, current_user.id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Job not found")
    return {"status": "deleted", "job_id": job_id}


@router.post("/jobs/{job_id}/start")
async def start_job(
    job_id: str,
    fast_mode: bool = Query(default=False),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return await controller.start_job(job_id, current_user.id, fast_mode=fast_mode)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/jobs/{job_id}/pause")
async def pause_job(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return await controller.pause_job(job_id, current_user.id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/step")
async def step_job(
    job_id: str,
    steps: int = Query(default=6, ge=1, le=288),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return await controller.step_job(job_id, current_user.id, steps=steps)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return await controller.cancel_job(job_id, current_user.id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/speed")
def update_speed(job_id: str, req: SpeedUpdateRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    controller.set_speed(job_id, req.sim_speed)
    repo.update_job_progress(job_id, job["status"], job["current_tick"], job["current_sim_time"], sim_speed=req.sim_speed)
    return {"job_id": job_id, "sim_speed": req.sim_speed}


@router.post("/jobs/{job_id}/duplicate", status_code=201)
def duplicate_job(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    orig = repo.get_job(job_id, current_user.id)
    if not orig:
        raise HTTPException(status_code=404, detail="Job not found")
    new_id = str(uuid.uuid4())
    copy_rec = {
        "id": new_id,
        "owner_id": current_user.id,
        "farm_id": orig["farm_id"],
        "name": f"{orig['name']} (Copy)",
        "status": JobStatus.DRAFT.value,
        "research_outcome": ResearchOutcome.NOT_EVALUATED.value,
        "algorithm": orig["algorithm"],
        "random_seed": orig["random_seed"],
        "start_sim_time": orig["start_sim_time"],
        "duration_days": orig["duration_days"],
        "tick_minutes": orig["tick_minutes"],
        "current_tick": 0,
        "total_ticks": orig["total_ticks"],
        "current_sim_time": orig["start_sim_time"],
        "sim_speed": orig["sim_speed"],
        "initial_water_budget_l": orig["initial_water_budget_l"],
        "max_pump_capacity_l_min": orig["max_pump_capacity_l_min"],
        "forecast_horizon_hours": orig["forecast_horizon_hours"],
        "weather_profile": orig["weather_profile"],
        "config": orig["config"],
        "snapshot": orig["snapshot"],
    }
    return repo.create_job(copy_rec)


@router.post("/jobs/{job_id}/events/rainfall")
def inject_rainfall(job_id: str, req: RainfallEventRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return controller.inject_event(job_id, current_user.id, "rainfall", req.model_dump(exclude_none=True))
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/events/fault")
def inject_fault(job_id: str, req: FaultInjectRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] in (JobStatus.COMPLETED.value, JobStatus.CANCELLED.value, JobStatus.FAILED.value):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot inject live fault into a {job['status']} job. Duplicate or create an active job first.",
        )
    try:
        return controller.inject_event(job_id, current_user.id, "sensor_fault", req.model_dump(exclude_none=True))
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.post("/jobs/{job_id}/events/replenish")
def inject_replenish(job_id: str, req: ReplenishRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    try:
        return controller.inject_event(job_id, current_user.id, "replenish", req.model_dump())
    except KeyError:
        raise HTTPException(status_code=404, detail="Job not found")


@router.get("/jobs/{job_id}/live")
def get_job_live(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return controller.get_live_state(job)


@router.get("/jobs/{job_id}/stream")
async def stream_job(job_id: str, token: str = Query(default="")) -> StreamingResponse:
    from app.core.security import decode_access_token
    if not token:
        raise HTTPException(status_code=401, detail="Query token required for SSE stream")
    payload = decode_access_token(token)
    job = repo.get_job(job_id, str(payload.get("sub")))
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    q = controller.subscribe(job_id)

    async def event_gen():
        try:
            initial = controller.get_live_state(job)
            yield f"data: {json.dumps({'type': 'init', 'state': initial})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    yield "event: ping\ndata: {}\n\n"
        finally:
            controller.unsubscribe(job_id, q)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.get("/jobs/{job_id}/results")
def get_job_results(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    res = repo.get_job_results(job_id)
    if not res:
        raise HTTPException(status_code=404, detail="Job results not available yet (run job to completion)")
    return res


@router.get("/jobs/{job_id}/operational-summary")
def get_operational_summary(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    """Answers all 12 Mandatory Operational Questions from Section 24 directly from live/persisted job data."""
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    live = controller.get_live_state(job)
    faults = repo.get_detected_faults(job_id) or live.get("active_faults", [])
    tank_l = repo.get_tank_ledger(job_id)
    irr_l = repo.get_irrigation_ledger(job_id)

    currently_irrigating = [f for f in live["fields"] if f["is_irrigating"]]
    upcoming_schedules = [s for s in live["schedules"] if s["status"] in ("Scheduled", "Pending")]

    return {
        "q1_currently_irrigating": currently_irrigating,
        "q2_upcoming_irrigation": upcoming_schedules,
        "q3_field_count": len(live["fields"]),
        "q4_field_locations": [{"id": f["id"], "name": f["name"], "x_m": f["x_m"], "y_m": f["y_m"], "area_m2": f["area_m2"]} for f in live["fields"]],
        "q5_sensor_positions": [{"id": s["id"], "name": s["name"], "type": s["sensor_type"], "field_id": s.get("field_id"), "x_m": s["x_m"], "y_m": s["y_m"]} for s in live["sensors"]],
        "q6_sprinkler_positions": [{"id": sp["id"], "name": sp["name"], "field_id": sp["field_id"], "x_m": sp["x_m"], "y_m": sp["y_m"], "radius_m": sp["coverage_radius_m"]} for sp in live["sprinklers"]],
        "q7_faulty_sensors_now": [f for f in faults if f["status"] != "Resolved"],
        "q8_fault_history": faults,
        "q9_ledgers": {"tank_ledger_count": len(tank_l), "irrigation_ledger_count": len(irr_l), "tank_latest": live["tank"]},
        "q10_entity_statuses": {"job_status": job["status"], "research_outcome": job["research_outcome"], "fields": {f["name"]: f["water_status"] for f in live["fields"]}},
        "q11_reallocations": live.get("reallocations", []),
        "q12_optimization_suggestions": [ev["message"] for ev in live.get("recent_events", [])[-10:]],
    }


@router.get("/jobs/{job_id}/ledger/tank")
def get_tank_ledger(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    rows = repo.get_tank_ledger(job_id)
    if not rows and job_id in controller._engines:
        rows = controller._engines[job_id].ledger.tank_ledger
    return {"entries": rows}


@router.get("/jobs/{job_id}/ledger/irrigation")
def get_irrigation_ledger(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    rows = repo.get_irrigation_ledger(job_id)
    if not rows and job_id in controller._engines:
        rows = controller._engines[job_id].ledger.irrigation_ledger
    return {"entries": rows}


@router.get("/jobs/{job_id}/faults")
def get_faults(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> list[dict[str, Any]]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    rows = repo.get_detected_faults(job_id)
    if not rows and job_id in controller._engines:
        rows = controller._engines[job_id].detected_fault_rows
    return rows


@router.patch("/jobs/{job_id}/faults/{fault_id}")
def update_fault_status(
    job_id: str,
    fault_id: str,
    req: FaultStatusUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    try:
        with repo.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM detected_sensor_faults WHERE id = ? AND job_id = ?",
                (fault_id, job_id),
            ).fetchone()
            if row:
                validate_transition(
                    SensorFaultStatus(row["status"]),
                    SensorFaultStatus(req.status),
                    SENSOR_FAULT_TRANSITIONS,
                    "SensorFault",
                )
                conn.execute("UPDATE detected_sensor_faults SET status = ? WHERE id = ?", (req.status, fault_id))
                if job_id in controller._engines:
                    for item in controller._engines[job_id].detected_fault_rows:
                        if item["id"] == fault_id:
                            item["status"] = req.status
                return {"id": fault_id, "status": req.status}

        # Fallback to live in-memory engine fault list for running/paused jobs
        if job_id in controller._engines:
            for item in controller._engines[job_id].detected_fault_rows:
                if item["id"] == fault_id:
                    validate_transition(
                        SensorFaultStatus(item["status"]),
                        SensorFaultStatus(req.status),
                        SENSOR_FAULT_TRANSITIONS,
                        "SensorFault",
                    )
                    item["status"] = req.status
                    return {"id": fault_id, "status": req.status}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    raise HTTPException(status_code=404, detail="Fault record not found")


@router.get("/jobs/{job_id}/plots/{plot_key}")
def get_job_plot(job_id: str, plot_key: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> FileResponse:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    res = repo.get_job_results(job_id)
    if not res or plot_key not in res.get("plots", {}):
        raise HTTPException(status_code=404, detail="Plot not found")
    path = Path(res["plots"][plot_key])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Plot file missing on disk")
    return FileResponse(path, media_type="image/png")


@router.get("/jobs/{job_id}/export/csv")
def export_job_csv(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> Response:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    res = repo.get_job_results(job_id)
    if not res:
        raise HTTPException(status_code=404, detail="Results not ready")
    csv_text = export_rows_to_csv(res["field_summaries"])
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=agrinexus_{job_id[:8]}_summary.csv"},
    )


@router.get("/jobs/{job_id}/export/json")
def export_job_json(job_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> Response:
    job = repo.get_job(job_id, current_user.id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    res = repo.get_job_results(job_id)
    if not res:
        raise HTTPException(status_code=404, detail="Results not ready")
    return Response(
        content=json.dumps(res, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename=agrinexus_{job_id[:8]}_report.json"},
    )


# ------------------------------------------------------------------
# 4. ML & Comparative Benchmarking
# ------------------------------------------------------------------
@router.get("/ml/models")
def get_ml_models() -> dict[str, Any]:
    return {
        "manifest": model_registry.manifest,
        "is_trained": model_registry.is_trained,
        "active_versions": model_registry.active_versions(),
    }


@router.post("/ml/train")
def train_models(current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    manifest = run_full_training_and_evaluation()
    model_registry.load()
    return manifest


@router.get("/benchmarks/scenarios")
def list_scenarios(farm_id: str | None = None, current_user: AuthenticatedUser = Depends(get_current_user)) -> list[dict[str, Any]]:
    farms = repo.list_farms(current_user.id)
    target_fid = farm_id or (farms[0]["id"] if farms else None)
    if not target_fid:
        return []
    bundle = repo.get_farm_bundle(target_fid, current_user.id)
    if not bundle:
        return []
    return build_mandatory_scenarios(bundle)


@router.post("/benchmarks/run")
def run_benchmark(req: BenchmarkRunRequest, current_user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    bundle = repo.get_farm_bundle(req.farm_id, current_user.id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Farm not found")

    base_cfg = {
        "duration_days": req.duration_days,
        "initial_water_budget_l": req.initial_water_budget_l,
        "weather_profile": req.weather_profile,
        "fault_config": req.fault_config,
        "weather_events": req.weather_events,
    }
    scenario_name = req.scenario_name
    if req.scenario_id:
        scenarios = build_mandatory_scenarios(bundle)
        match = next((s for s in scenarios if s["id"] == req.scenario_id), None)
        if match:
            base_cfg.update(match["config"])
            scenario_name = match["name"]

    result = run_comparative_benchmark(
        farm_bundle=bundle,
        base_config=base_cfg,
        seeds=req.seeds,
        scenario_name=scenario_name,
        model_registry=model_registry,
    )
    repo.save_benchmark_run({
        "id": result["id"],
        "owner_id": current_user.id,
        "farm_id": req.farm_id,
        "scenario_name": scenario_name,
        "seeds": req.seeds,
        "config": base_cfg,
        "results": result,
        "plot_path": result["plot_path"],
    })
    return result


@router.get("/benchmarks")
def list_benchmarks(current_user: AuthenticatedUser = Depends(get_current_user)) -> list[dict[str, Any]]:
    return repo.list_benchmarks(current_user.id)


@router.get("/benchmarks/{bench_id}/plot")
def get_benchmark_plot(bench_id: str, current_user: AuthenticatedUser = Depends(get_current_user)) -> FileResponse:
    rows = repo.list_benchmarks(current_user.id)
    match = next((r for r in rows if r["id"] == bench_id), None)
    if not match or not match.get("plot_path"):
        raise HTTPException(status_code=404, detail="Benchmark plot not found")
    p = Path(match["plot_path"])
    if not p.exists():
        raise HTTPException(status_code=404, detail="Plot file missing")
    return FileResponse(p, media_type="image/png")
