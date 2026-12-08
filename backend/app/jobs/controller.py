from __future__ import annotations

import asyncio
import copy
import time
import uuid
from typing import Any

from app.core.state_machines import JOB_TRANSITIONS, JobStatus, validate_transition
from app.ml.models import ModelRegistry
from app.reports.generator import generate_job_plots
from app.repositories.sqlite_repo import SQLiteRepository
from app.simulation.engine import SimulationEngine


class JobController:
    """
    Coordinates durable simulation execution, pausing, resuming, stepping,
    speed changes, live SSE subscribers, checkpointing, and final report persistence.
    Enforces single-worker locking per job.
    """

    def __init__(self, repo: SQLiteRepository, model_registry: ModelRegistry) -> None:
        self.repo = repo
        self.model_registry = model_registry
        self._engines: dict[str, SimulationEngine] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._speeds: dict[str, float] = {}
        self._pause_flags: dict[str, bool] = {}
        self._cancel_flags: dict[str, bool] = {}
        self._subscribers: dict[str, set[asyncio.Queue]] = {}
        self.worker_id = f"worker-{uuid.uuid4().hex[:8]}"

    def subscribe(self, job_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=50)
        self._subscribers.setdefault(job_id, set()).add(q)
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue) -> None:
        subs = self._subscribers.get(job_id)
        if subs and q in subs:
            subs.discard(q)

    async def _broadcast(self, job_id: str, payload: dict[str, Any]) -> None:
        for q in list(self._subscribers.get(job_id, set())):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def _get_or_init_engine(self, job: dict[str, Any]) -> SimulationEngine:
        job_id = job["id"]
        if job_id in self._engines:
            return self._engines[job_id]

        snap = job["snapshot"]
        cfg = copy.deepcopy(job["config"])
        cfg["random_seed"] = job["random_seed"]
        cfg["algorithm"] = job["algorithm"]
        cfg["duration_days"] = job["duration_days"]
        cfg["tick_minutes"] = job["tick_minutes"]
        cfg["start_sim_time"] = job["start_sim_time"]
        cfg["initial_water_budget_l"] = job["initial_water_budget_l"]
        cfg["max_pump_capacity_l_min"] = job["max_pump_capacity_l_min"]
        cfg["forecast_horizon_hours"] = job["forecast_horizon_hours"]
        cfg["weather_profile"] = job["weather_profile"]

        engine = SimulationEngine(
            job_id=job_id,
            farm_snapshot=snap["farm"],
            fields_snapshot=snap["fields"],
            sensors_snapshot=snap["sensors"],
            sprinklers_snapshot=snap["sprinklers"],
            tanks_snapshot=snap.get("tanks", []),
            config=cfg,
            model_registry=self.model_registry,
        )

        # Restore from checkpoint if job had progressed before pause/restart
        ckpt = self.repo.get_latest_checkpoint(job_id)
        if ckpt and ckpt["tick"] > 0:
            # Deterministic fast-forward up to checkpoint tick to rebuild exact runtime histories
            while engine.current_tick < ckpt["tick"]:
                engine.step_tick()

        self._engines[job_id] = engine
        return engine

    def get_live_state(self, job: dict[str, Any]) -> dict[str, Any]:
        job_id = job["id"]
        if job_id in self._engines:
            state = self._engines[job_id].snapshot_live_state()
            state["status"] = job["status"]
            state["research_outcome"] = job["research_outcome"]
            state["sim_speed"] = self._speeds.get(job_id, job["sim_speed"])
            return state
        # If completed, return stored results summary + last telemetry
        res = self.repo.get_job_results(job_id)
        if res:
            engine = self._get_or_init_engine(job) if job["status"] in ("Paused", "Draft", "Queued") else None
            if engine:
                st = engine.snapshot_live_state()
                st["status"] = job["status"]
                st["research_outcome"] = job["research_outcome"]
                return st
        engine = self._get_or_init_engine(job)
        st = engine.snapshot_live_state()
        st["status"] = job["status"]
        st["research_outcome"] = job["research_outcome"]
        return st

    async def start_job(self, job_id: str, owner_id: str, fast_mode: bool = False) -> dict[str, Any]:
        job = self.repo.get_job(job_id, owner_id)
        if not job:
            raise KeyError("Job not found")
        cur_status = JobStatus(job["status"])
        validate_transition(cur_status, JobStatus.RUNNING, JOB_TRANSITIONS, "SimulationJob")

        if not self.repo.acquire_job_lock(job_id, self.worker_id):
            raise RuntimeError("Job is already locked by another active worker")

        self._pause_flags[job_id] = False
        self._cancel_flags[job_id] = False
        self._speeds[job_id] = 1000.0 if fast_mode else float(job.get("sim_speed", 8.0))
        engine = self._get_or_init_engine(job)

        self.repo.update_job_progress(
            job_id=job_id,
            status=JobStatus.RUNNING.value,
            current_tick=engine.current_tick,
            current_sim_time=engine.current_sim_time.isoformat(),
        )

        if fast_mode:
            await self._execute_loop(job_id, fast_mode=True)
        else:
            if job_id in self._tasks and not self._tasks[job_id].done():
                return self.get_live_state(self.repo.get_job(job_id) or job)
            self._tasks[job_id] = asyncio.create_task(self._execute_loop(job_id, fast_mode=False))

        updated = self.repo.get_job(job_id) or job
        return self.get_live_state(updated)

    async def _execute_loop(self, job_id: str, fast_mode: bool = False) -> None:
        engine = self._engines[job_id]
        t0 = time.perf_counter()
        try:
            while engine.current_tick < engine.total_ticks:
                if self._cancel_flags.get(job_id):
                    self.repo.save_checkpoint(job_id, engine.current_tick, engine.current_sim_time.isoformat(), engine.export_checkpoint())
                    self.repo.update_job_progress(job_id, JobStatus.CANCELLED.value, engine.current_tick, engine.current_sim_time.isoformat())
                    await self._broadcast(job_id, {"type": "status", "status": JobStatus.CANCELLED.value, "state": engine.snapshot_live_state()})
                    return

                if self._pause_flags.get(job_id):
                    self.repo.save_checkpoint(job_id, engine.current_tick, engine.current_sim_time.isoformat(), engine.export_checkpoint())
                    self.repo.update_job_progress(job_id, JobStatus.PAUSED.value, engine.current_tick, engine.current_sim_time.isoformat())
                    await self._broadcast(job_id, {"type": "status", "status": JobStatus.PAUSED.value, "state": engine.snapshot_live_state()})
                    return

                # Execute batch of ticks per yield for responsiveness
                batch = 24 if fast_mode else max(1, min(12, int(self._speeds.get(job_id, 4.0))))
                live = None
                for _ in range(batch):
                    if engine.current_tick >= engine.total_ticks:
                        break
                    live = engine.step_tick()

                # Checkpoint every ~144 ticks (12 simulated hours at 5-min ticks)
                if engine.current_tick % 144 == 0:
                    self.repo.save_checkpoint(job_id, engine.current_tick, engine.current_sim_time.isoformat(), engine.export_checkpoint())
                    self.repo.update_job_progress(job_id, JobStatus.RUNNING.value, engine.current_tick, engine.current_sim_time.isoformat())

                if not fast_mode and live is not None:
                    live["status"] = JobStatus.RUNNING.value
                    await self._broadcast(job_id, {"type": "tick", "state": live})
                    speed = max(0.5, self._speeds.get(job_id, 4.0))
                    await asyncio.sleep(max(0.02, 0.25 / speed))
                elif fast_mode:
                    await asyncio.sleep(0)

            # Completed all ticks -> finalize results, Matplotlib plots, and ledgers
            final = engine.build_final_results()
            plots = generate_job_plots(
                job_id=job_id,
                field_history=engine.field_history_rows,
                sensor_readings=engine.sensor_reading_rows,
                sensor_predictions=engine.sensor_prediction_rows,
                tank_ledger=engine.ledger.tank_ledger,
                field_summaries=final["field_summaries"],
                classification_metrics=final["metrics"]["classification"],
                fields_meta=engine.fields,
            )
            telemetry = {
                "field_history": engine.field_history_rows[-600:],
                "weather_observations": engine.weather_obs_rows[-300:],
                "weather_forecasts": engine.weather_forecast_rows[-120:],
                "sensor_predictions": engine.sensor_prediction_rows[-500:],
                "soil_predictions": engine.soil_prediction_rows[-300:],
                "recommendations": engine.recommendation_rows[-300:],
                "decisions": engine.decision_rows[-300:],
                "reallocations": engine.reallocation_events,
                "schedules": engine.snapshot_live_state()["schedules"],
            }
            self.repo.persist_job_artifacts(
                job_id=job_id,
                summary=final["summary"],
                field_summaries=final["field_summaries"],
                metrics=final["metrics"],
                plots=plots,
                telemetry=telemetry,
                tank_ledger=engine.ledger.tank_ledger,
                irrigation_ledger=engine.ledger.irrigation_ledger,
                detected_faults=engine.detected_fault_rows,
                job_events=engine.job_events,
            )
            self.repo.save_checkpoint(job_id, engine.current_tick, engine.current_sim_time.isoformat(), engine.export_checkpoint())
            self.repo.update_job_progress(
                job_id=job_id,
                status=JobStatus.COMPLETED.value,
                current_tick=engine.current_tick,
                current_sim_time=engine.current_sim_time.isoformat(),
                research_outcome=final["summary"]["research_outcome"],
                execution_time_sec=round(time.perf_counter() - t0, 3),
            )
            done_state = engine.snapshot_live_state()
            done_state["status"] = JobStatus.COMPLETED.value
            done_state["research_outcome"] = final["summary"]["research_outcome"]
            await self._broadcast(job_id, {"type": "completed", "state": done_state, "results": final})
        except Exception as exc:
            self.repo.update_job_progress(
                job_id=job_id,
                status=JobStatus.FAILED.value,
                current_tick=engine.current_tick,
                current_sim_time=engine.current_sim_time.isoformat(),
                error_message=str(exc),
            )
            await self._broadcast(job_id, {"type": "failed", "error": str(exc)})
        finally:
            self.repo.release_job_lock(job_id)

    async def pause_job(self, job_id: str, owner_id: str) -> dict[str, Any]:
        job = self.repo.get_job(job_id, owner_id)
        if not job:
            raise KeyError("Job not found")
        self._pause_flags[job_id] = True
        if job_id in self._engines:
            eng = self._engines[job_id]
            self.repo.save_checkpoint(job_id, eng.current_tick, eng.current_sim_time.isoformat(), eng.export_checkpoint())
            self.repo.update_job_progress(job_id, JobStatus.PAUSED.value, eng.current_tick, eng.current_sim_time.isoformat())
        self.repo.release_job_lock(job_id)
        return self.get_live_state(self.repo.get_job(job_id) or job)

    async def step_job(self, job_id: str, owner_id: str, steps: int = 1) -> dict[str, Any]:
        job = self.repo.get_job(job_id, owner_id)
        if not job:
            raise KeyError("Job not found")
        engine = self._get_or_init_engine(job)
        for _ in range(max(1, min(288, steps))):
            if engine.current_tick < engine.total_ticks:
                engine.step_tick()
        new_status = JobStatus.COMPLETED.value if engine.current_tick >= engine.total_ticks else JobStatus.PAUSED.value
        self.repo.save_checkpoint(job_id, engine.current_tick, engine.current_sim_time.isoformat(), engine.export_checkpoint())
        self.repo.update_job_progress(job_id, new_status, engine.current_tick, engine.current_sim_time.isoformat())
        live = engine.snapshot_live_state()
        live["status"] = new_status
        await self._broadcast(job_id, {"type": "tick", "state": live})
        return live

    async def cancel_job(self, job_id: str, owner_id: str) -> dict[str, Any]:
        job = self.repo.get_job(job_id, owner_id)
        if not job:
            raise KeyError("Job not found")
        self._cancel_flags[job_id] = True
        self.repo.update_job_progress(job_id, JobStatus.CANCELLED.value, job["current_tick"], job["current_sim_time"])
        self.repo.release_job_lock(job_id)
        return self.get_live_state(self.repo.get_job(job_id) or job)

    def set_speed(self, job_id: str, speed: float) -> None:
        self._speeds[job_id] = max(0.5, min(100.0, float(speed)))

    def inject_event(self, job_id: str, owner_id: str, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        job = self.repo.get_job(job_id, owner_id)
        if not job:
            raise KeyError("Job not found")
        engine = self._get_or_init_engine(job)
        if kind == "rainfall":
            engine.inject_rainfall_event(payload)
        elif kind == "sensor_fault":
            engine.inject_sensor_fault(payload)
        elif kind == "replenish":
            amt = float(payload.get("amount_liters", 500.0))
            engine.ledger.replenish(amt, engine.current_tick, engine.current_sim_time, reason=str(payload.get("reason", "Manual tank replenishment")))
        return engine.snapshot_live_state()
