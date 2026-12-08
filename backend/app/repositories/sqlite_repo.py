from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.agriculture.profiles import CROP_PROFILES, SOIL_PROFILES
from app.core.config import get_settings
from app.core.security import hash_password
from app.farms.generators import build_sample_farm


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteRepository:
    """
    Durable local SQLite persistence repository mirroring the Supabase PostgreSQL schema.
    Uses WAL mode, foreign keys, and BEGIN IMMEDIATE atomic write transactions.
    """

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = str(db_path or get_settings().agrinexus_sqlite_path)
        self._lock = threading.RLock()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_defaults()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE;")
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    @contextmanager
    def read_conn(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                yield conn
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.transaction() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    full_name TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS farms (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    source_type TEXT NOT NULL DEFAULT 'custom',
                    random_seed INTEGER,
                    width_m REAL NOT NULL,
                    length_m REAL NOT NULL,
                    total_area_m2 REAL NOT NULL,
                    pump_capacity_l_min REAL NOT NULL DEFAULT 120.0,
                    rainwater_harvesting_enabled INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS water_tanks (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    x_m REAL NOT NULL,
                    y_m REAL NOT NULL,
                    radius_m REAL NOT NULL DEFAULT 3.0,
                    capacity_liters REAL NOT NULL,
                    initial_level_liters REAL NOT NULL,
                    operational_status TEXT NOT NULL DEFAULT 'Available',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS fields (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    boundary_coords TEXT NOT NULL,
                    x_m REAL NOT NULL,
                    y_m REAL NOT NULL,
                    width_m REAL NOT NULL,
                    length_m REAL NOT NULL,
                    area_m2 REAL NOT NULL,
                    crop_type TEXT NOT NULL,
                    soil_type TEXT NOT NULL,
                    growth_stage TEXT NOT NULL DEFAULT 'mid',
                    root_depth_m REAL NOT NULL,
                    initial_vwc REAL NOT NULL,
                    target_vwc_min REAL NOT NULL,
                    target_vwc_max REAL NOT NULL,
                    field_capacity REAL NOT NULL,
                    wilting_point REAL NOT NULL,
                    saturation_point REAL NOT NULL,
                    operational_status TEXT NOT NULL DEFAULT 'Available',
                    water_status TEXT NOT NULL DEFAULT 'Healthy',
                    archived INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sensors (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
                    field_id TEXT REFERENCES fields(id) ON DELETE CASCADE,
                    tank_id TEXT REFERENCES water_tanks(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    sensor_type TEXT NOT NULL,
                    x_m REAL NOT NULL,
                    y_m REAL NOT NULL,
                    z_m REAL NOT NULL DEFAULT 0.2,
                    unit TEXT NOT NULL,
                    sampling_interval_sec INTEGER NOT NULL DEFAULT 300,
                    latest_reading REAL,
                    latest_timestamp TEXT,
                    reliability_score REAL NOT NULL DEFAULT 100.0,
                    validity_status TEXT NOT NULL DEFAULT 'Valid',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sprinklers (
                    id TEXT PRIMARY KEY,
                    farm_id TEXT NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
                    field_id TEXT NOT NULL REFERENCES fields(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    x_m REAL NOT NULL,
                    y_m REAL NOT NULL,
                    coverage_radius_m REAL NOT NULL,
                    flow_rate_l_min REAL NOT NULL,
                    efficiency REAL NOT NULL DEFAULT 0.85,
                    operational_status TEXT NOT NULL DEFAULT 'Idle',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS simulation_jobs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    farm_id TEXT NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Draft',
                    research_outcome TEXT NOT NULL DEFAULT 'Not Evaluated',
                    algorithm TEXT NOT NULL DEFAULT 'proposed',
                    random_seed INTEGER NOT NULL DEFAULT 42,
                    start_sim_time TEXT NOT NULL,
                    duration_days INTEGER NOT NULL DEFAULT 7,
                    tick_minutes INTEGER NOT NULL DEFAULT 5,
                    current_tick INTEGER NOT NULL DEFAULT 0,
                    total_ticks INTEGER NOT NULL,
                    current_sim_time TEXT NOT NULL,
                    sim_speed REAL NOT NULL DEFAULT 1.0,
                    initial_water_budget_l REAL NOT NULL,
                    max_pump_capacity_l_min REAL NOT NULL,
                    forecast_horizon_hours INTEGER NOT NULL DEFAULT 12,
                    weather_profile TEXT NOT NULL DEFAULT 'temperate_mixed',
                    config_json TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    locked_by TEXT,
                    locked_at TEXT,
                    execution_time_sec REAL,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS job_checkpoints (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
                    tick INTEGER NOT NULL,
                    sim_time TEXT NOT NULL,
                    state_blob TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE (job_id, tick)
                );

                CREATE TABLE IF NOT EXISTS job_events (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
                    tick INTEGER NOT NULL,
                    sim_time TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    field_id TEXT,
                    message TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS job_results (
                    job_id TEXT PRIMARY KEY REFERENCES simulation_jobs(id) ON DELETE CASCADE,
                    summary_json TEXT NOT NULL,
                    field_summaries_json TEXT NOT NULL,
                    metrics_json TEXT NOT NULL,
                    plots_json TEXT NOT NULL,
                    telemetry_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS irrigation_ledger (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
                    field_id TEXT,
                    schedule_id TEXT,
                    allocation_id TEXT,
                    idempotency_key TEXT NOT NULL,
                    event_tick INTEGER NOT NULL,
                    event_timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    requested_liters REAL NOT NULL DEFAULT 0,
                    reserved_liters REAL NOT NULL DEFAULT 0,
                    released_liters REAL NOT NULL DEFAULT 0,
                    reallocated_liters REAL NOT NULL DEFAULT 0,
                    consumed_liters REAL NOT NULL DEFAULT 0,
                    previous_status TEXT NOT NULL DEFAULT '',
                    updated_status TEXT NOT NULL DEFAULT '',
                    source_field_id TEXT,
                    destination_field_id TEXT,
                    reason TEXT NOT NULL,
                    UNIQUE (job_id, idempotency_key)
                );

                CREATE TABLE IF NOT EXISTS tank_ledger (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
                    idempotency_key TEXT NOT NULL,
                    event_tick INTEGER NOT NULL,
                    event_timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    delta_physical_liters REAL NOT NULL DEFAULT 0,
                    delta_reserved_liters REAL NOT NULL DEFAULT 0,
                    physical_balance_after REAL NOT NULL,
                    reserved_balance_after REAL NOT NULL,
                    available_unreserved_after REAL NOT NULL,
                    reason TEXT NOT NULL,
                    UNIQUE (job_id, idempotency_key)
                );

                CREATE TABLE IF NOT EXISTS detected_sensor_faults (
                    id TEXT PRIMARY KEY,
                    job_id TEXT NOT NULL REFERENCES simulation_jobs(id) ON DELETE CASCADE,
                    sensor_id TEXT NOT NULL,
                    field_id TEXT,
                    fault_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL,
                    detection_tick INTEGER NOT NULL,
                    detection_time TEXT NOT NULL,
                    resolution_tick INTEGER,
                    resolution_time TEXT,
                    reliability_score REAL NOT NULL,
                    observed_value REAL,
                    expected_value REAL,
                    expected_lower REAL,
                    expected_upper REAL,
                    supporting_evidence_json TEXT NOT NULL,
                    possible_cause TEXT NOT NULL,
                    suggested_solution TEXT NOT NULL,
                    irrigation_impact TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                    farm_id TEXT NOT NULL REFERENCES farms(id) ON DELETE CASCADE,
                    scenario_name TEXT NOT NULL,
                    seeds_json TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    plot_path TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )

    def _seed_defaults(self) -> None:
        with self.transaction() as conn:
            count = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
            if count == 0:
                now = _utc_now_iso()
                demo_id = "00000000-0000-4000-8000-000000000001"
                conn.execute(
                    "INSERT INTO profiles (id, email, full_name, password_hash, role, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (demo_id, "demo@agrinexus.local", "Apollo Researcher (Group 15)", hash_password("AgriNexus2026!"), "user", now, now),
                )
                from app.farms.generators import build_starter_sample_farms
                for sample_bundle in build_starter_sample_farms(owner_id=demo_id):
                    self._insert_farm_bundle(conn, sample_bundle)

    def _insert_farm_bundle(self, conn: sqlite3.Connection, bundle: dict[str, Any]) -> str:
        now = _utc_now_iso()
        f = bundle["farm"]
        conn.execute(
            """
            INSERT INTO farms (id, owner_id, name, description, source_type, random_seed, width_m, length_m, total_area_m2, pump_capacity_l_min, rainwater_harvesting_enabled, archived, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f["id"], f["owner_id"], f["name"], f.get("description", ""), f.get("source_type", "custom"),
                f.get("random_seed"), f["width_m"], f["length_m"], f["total_area_m2"],
                f.get("pump_capacity_l_min", 120.0), int(bool(f.get("rainwater_harvesting_enabled", False))),
                0, now, now,
            ),
        )
        for t in bundle.get("tanks", []):
            conn.execute(
                """
                INSERT INTO water_tanks (id, farm_id, name, x_m, y_m, radius_m, capacity_liters, initial_level_liters, operational_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (t["id"], f["id"], t["name"], t["x_m"], t["y_m"], t.get("radius_m", 3.0), t["capacity_liters"], t["initial_level_liters"], t.get("operational_status", "Available"), now),
            )
        for fld in bundle.get("fields", []):
            conn.execute(
                """
                INSERT INTO fields (id, farm_id, name, boundary_coords, x_m, y_m, width_m, length_m, area_m2, crop_type, soil_type, growth_stage, root_depth_m, initial_vwc, target_vwc_min, target_vwc_max, field_capacity, wilting_point, saturation_point, operational_status, water_status, archived, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    fld["id"], f["id"], fld["name"], json.dumps(fld["boundary_coords"]),
                    fld["x_m"], fld["y_m"], fld["width_m"], fld["length_m"], fld["area_m2"],
                    fld["crop_type"], fld["soil_type"], fld.get("growth_stage", "mid"),
                    fld["root_depth_m"], fld["initial_vwc"], fld["target_vwc_min"], fld["target_vwc_max"],
                    fld["field_capacity"], fld["wilting_point"], fld["saturation_point"],
                    fld.get("operational_status", "Available"), fld.get("water_status", "Healthy"),
                    now, now,
                ),
            )
        for s in bundle.get("sensors", []):
            conn.execute(
                """
                INSERT INTO sensors (id, farm_id, field_id, tank_id, name, sensor_type, x_m, y_m, z_m, unit, sampling_interval_sec, latest_reading, latest_timestamp, reliability_score, validity_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    s["id"], f["id"], s.get("field_id"), s.get("tank_id"), s["name"], s["sensor_type"],
                    s["x_m"], s["y_m"], s.get("z_m", 0.2), s["unit"], s.get("sampling_interval_sec", 300),
                    s.get("latest_reading"), s.get("latest_timestamp"), s.get("reliability_score", 100.0),
                    s.get("validity_status", "Valid"), now,
                ),
            )
        for sp in bundle.get("sprinklers", []):
            conn.execute(
                """
                INSERT INTO sprinklers (id, farm_id, field_id, name, x_m, y_m, coverage_radius_m, flow_rate_l_min, efficiency, operational_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sp["id"], f["id"], sp["field_id"], sp["name"], sp["x_m"], sp["y_m"],
                    sp["coverage_radius_m"], sp["flow_rate_l_min"], sp.get("efficiency", 0.85),
                    sp.get("operational_status", "Idle"), now,
                ),
            )
        return str(f["id"])

    # --- User & Auth Queries ---
    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute("SELECT * FROM profiles WHERE lower(email) = lower(?)", (email,)).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute("SELECT id, email, full_name, role, created_at FROM profiles WHERE id = ?", (user_id,)).fetchone()
            return dict(row) if row else None

    def create_user(self, email: str, password: str, full_name: str = "") -> dict[str, Any]:
        uid = str(uuid.uuid4())
        now = _utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO profiles (id, email, full_name, password_hash, role, created_at, updated_at) VALUES (?, ?, ?, ?, 'user', ?, ?)",
                (uid, email.lower().strip(), full_name.strip(), hash_password(password), now, now),
            )
        return {"id": uid, "email": email.lower().strip(), "full_name": full_name.strip(), "role": "user", "created_at": now}

    def get_user_auth_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute("SELECT * FROM profiles WHERE id = ?", (user_id,)).fetchone()
            return dict(row) if row else None

    def update_user(
        self,
        user_id: str,
        full_name: str | None = None,
        email: str | None = None,
        new_password_hash: str | None = None,
    ) -> dict[str, Any] | None:
        now = _utc_now_iso()
        fields_sql = ["updated_at = ?"]
        params: list[Any] = [now]
        if full_name is not None:
            fields_sql.append("full_name = ?")
            params.append(full_name.strip())
        if email is not None:
            fields_sql.append("email = ?")
            params.append(email.lower().strip())
        if new_password_hash is not None:
            fields_sql.append("password_hash = ?")
            params.append(new_password_hash)
        params.append(user_id)
        with self.transaction() as conn:
            res = conn.execute(f"UPDATE profiles SET {', '.join(fields_sql)} WHERE id = ?", tuple(params))
            if res.rowcount == 0:
                return None
        return self.get_user_by_id(user_id)

    def delete_user(self, user_id: str) -> bool:
        with self.transaction() as conn:
            res = conn.execute("DELETE FROM profiles WHERE id = ?", (user_id,))
            return res.rowcount > 0

    # --- Farm Queries ---
    def archive_farm(self, farm_id: str, owner_id: str) -> bool:
        with self.transaction() as conn:
            res = conn.execute(
                "UPDATE farms SET archived = 1, updated_at = ? WHERE id = ? AND owner_id = ?",
                (_utc_now_iso(), farm_id, owner_id),
            )
            return res.rowcount > 0

    def list_farms(self, owner_id: str, include_archived: bool = False) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            q = "SELECT * FROM farms WHERE owner_id = ?"
            if not include_archived:
                q += " AND archived = 0"
            q += " ORDER BY created_at DESC"
            farms = [dict(r) for r in conn.execute(q, (owner_id,)).fetchall()]
            for fm in farms:
                fm["rainwater_harvesting_enabled"] = bool(fm["rainwater_harvesting_enabled"])
                fm["archived"] = bool(fm["archived"])
                fm["field_count"] = conn.execute("SELECT COUNT(*) FROM fields WHERE farm_id = ? AND archived = 0", (fm["id"],)).fetchone()[0]
                fm["sensor_count"] = conn.execute("SELECT COUNT(*) FROM sensors WHERE farm_id = ?", (fm["id"],)).fetchone()[0]
                fm["sprinkler_count"] = conn.execute("SELECT COUNT(*) FROM sprinklers WHERE farm_id = ?", (fm["id"],)).fetchone()[0]
            return farms

    def get_farm_bundle(self, farm_id: str, owner_id: str | None = None) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            if owner_id:
                farm = conn.execute("SELECT * FROM farms WHERE id = ? AND owner_id = ?", (farm_id, owner_id)).fetchone()
            else:
                farm = conn.execute("SELECT * FROM farms WHERE id = ?", (farm_id,)).fetchone()
            if not farm:
                return None
            fm = dict(farm)
            fm["rainwater_harvesting_enabled"] = bool(fm["rainwater_harvesting_enabled"])
            fm["archived"] = bool(fm["archived"])
            tanks = [dict(r) for r in conn.execute("SELECT * FROM water_tanks WHERE farm_id = ?", (farm_id,)).fetchall()]
            fields = []
            for r in conn.execute("SELECT * FROM fields WHERE farm_id = ? AND archived = 0 ORDER BY name", (farm_id,)).fetchall():
                d = dict(r)
                d["boundary_coords"] = json.loads(d["boundary_coords"])
                d["archived"] = bool(d["archived"])
                fields.append(d)
            sensors = [dict(r) for r in conn.execute("SELECT * FROM sensors WHERE farm_id = ? ORDER BY name", (farm_id,)).fetchall()]
            sprinklers = [dict(r) for r in conn.execute("SELECT * FROM sprinklers WHERE farm_id = ? ORDER BY name", (farm_id,)).fetchall()]
            return {"farm": fm, "tanks": tanks, "fields": fields, "sensors": sensors, "sprinklers": sprinklers}

    def save_farm_bundle(self, bundle: dict[str, Any]) -> dict[str, Any]:
        with self.transaction() as conn:
            fid = self._insert_farm_bundle(conn, bundle)
        return self.get_farm_bundle(fid) or bundle

    def update_farm_spatial(
        self,
        farm_id: str,
        owner_id: str,
        fields_payload: list[dict[str, Any]],
        sensors_payload: list[dict[str, Any]],
        sprinklers_payload: list[dict[str, Any]],
        tanks_payload: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        now = _utc_now_iso()
        with self.transaction() as conn:
            owner_check = conn.execute("SELECT id FROM farms WHERE id = ? AND owner_id = ?", (farm_id, owner_id)).fetchone()
            if not owner_check:
                return None

            # Replace fields/sensors/sprinklers cleanly for spatial editor saves
            conn.execute("DELETE FROM sprinklers WHERE farm_id = ?", (farm_id,))
            conn.execute("DELETE FROM sensors WHERE farm_id = ?", (farm_id,))
            conn.execute("DELETE FROM fields WHERE farm_id = ?", (farm_id,))
            if tanks_payload is not None:
                conn.execute("DELETE FROM water_tanks WHERE farm_id = ?", (farm_id,))
                for t in tanks_payload:
                    conn.execute(
                        "INSERT INTO water_tanks (id, farm_id, name, x_m, y_m, radius_m, capacity_liters, initial_level_liters, operational_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (t.get("id") or str(uuid.uuid4()), farm_id, t["name"], t["x_m"], t["y_m"], t.get("radius_m", 3.5), t["capacity_liters"], t["initial_level_liters"], t.get("operational_status", "Available"), now),
                    )

            total_area = 0.0
            for fld in fields_payload:
                crop = CROP_PROFILES.get(fld["crop_type"], CROP_PROFILES["wheat"])
                soil = SOIL_PROFILES.get(fld["soil_type"], SOIL_PROFILES["loam"])
                area = float(fld["area_m2"])
                total_area += area
                conn.execute(
                    """
                    INSERT INTO fields (id, farm_id, name, boundary_coords, x_m, y_m, width_m, length_m, area_m2, crop_type, soil_type, growth_stage, root_depth_m, initial_vwc, target_vwc_min, target_vwc_max, field_capacity, wilting_point, saturation_point, operational_status, water_status, archived, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        fld.get("id") or str(uuid.uuid4()), farm_id, fld["name"], json.dumps(fld["boundary_coords"]),
                        fld["x_m"], fld["y_m"], fld["width_m"], fld["length_m"], area,
                        fld["crop_type"], fld["soil_type"], fld.get("growth_stage", "mid"),
                        fld.get("root_depth_m", crop.root_depth_m), fld.get("initial_vwc", 0.24),
                        fld.get("target_vwc_min", crop.target_vwc_min), fld.get("target_vwc_max", crop.target_vwc_max),
                        fld.get("field_capacity", soil.field_capacity), fld.get("wilting_point", soil.wilting_point),
                        fld.get("saturation_point", soil.saturation_point),
                        fld.get("operational_status", "Available"), fld.get("water_status", "Healthy"),
                        now, now,
                    ),
                )

            for s in sensors_payload:
                conn.execute(
                    "INSERT INTO sensors (id, farm_id, field_id, tank_id, name, sensor_type, x_m, y_m, z_m, unit, sampling_interval_sec, latest_reading, reliability_score, validity_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        s.get("id") or str(uuid.uuid4()), farm_id, s.get("field_id"), s.get("tank_id"),
                        s["name"], s["sensor_type"], s["x_m"], s["y_m"], s.get("z_m", 0.2),
                        s["unit"], s.get("sampling_interval_sec", 300), s.get("latest_reading"),
                        s.get("reliability_score", 100.0), s.get("validity_status", "Valid"), now,
                    ),
                )

            for sp in sprinklers_payload:
                conn.execute(
                    "INSERT INTO sprinklers (id, farm_id, field_id, name, x_m, y_m, coverage_radius_m, flow_rate_l_min, efficiency, operational_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        sp.get("id") or str(uuid.uuid4()), farm_id, sp["field_id"], sp["name"],
                        sp["x_m"], sp["y_m"], sp["coverage_radius_m"], sp["flow_rate_l_min"],
                        sp.get("efficiency", 0.85), sp.get("operational_status", "Idle"), now,
                    ),
                )

            conn.execute("UPDATE farms SET total_area_m2 = ?, updated_at = ? WHERE id = ?", (round(total_area, 2), now, farm_id))
        return self.get_farm_bundle(farm_id, owner_id)

    # --- Job Persistence & Locking ---
    def create_job(self, job_record: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO simulation_jobs (
                    id, owner_id, farm_id, name, status, research_outcome, algorithm, random_seed,
                    start_sim_time, duration_days, tick_minutes, current_tick, total_ticks,
                    current_sim_time, sim_speed, initial_water_budget_l, max_pump_capacity_l_min,
                    forecast_horizon_hours, weather_profile, config_json, snapshot_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_record["id"], job_record["owner_id"], job_record["farm_id"], job_record["name"],
                    job_record["status"], job_record["research_outcome"], job_record["algorithm"],
                    job_record["random_seed"], job_record["start_sim_time"], job_record["duration_days"],
                    job_record["tick_minutes"], job_record["current_tick"], job_record["total_ticks"],
                    job_record["current_sim_time"], job_record["sim_speed"],
                    job_record["initial_water_budget_l"], job_record["max_pump_capacity_l_min"],
                    job_record["forecast_horizon_hours"], job_record["weather_profile"],
                    json.dumps(job_record["config"]), json.dumps(job_record["snapshot"]), now, now,
                ),
            )
        return self.get_job(job_record["id"])  # type: ignore[return-value]

    def get_job(self, job_id: str, owner_id: str | None = None) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            if owner_id:
                row = conn.execute("SELECT * FROM simulation_jobs WHERE id = ? AND owner_id = ?", (job_id, owner_id)).fetchone()
            else:
                row = conn.execute("SELECT * FROM simulation_jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["config"] = json.loads(d.pop("config_json"))
            d["snapshot"] = json.loads(d.pop("snapshot_json"))
            return d

    def list_jobs(self, owner_id: str) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            rows = conn.execute("SELECT * FROM simulation_jobs WHERE owner_id = ? ORDER BY created_at DESC", (owner_id,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["config"] = json.loads(d.pop("config_json"))
                d.pop("snapshot_json", None)
                out.append(d)
            return out

    def acquire_job_lock(self, job_id: str, worker_id: str) -> bool:
        now = _utc_now_iso()
        with self.transaction() as conn:
            row = conn.execute("SELECT locked_by FROM simulation_jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                return False
            if row["locked_by"] and row["locked_by"] != worker_id:
                return False
            conn.execute("UPDATE simulation_jobs SET locked_by = ?, locked_at = ?, updated_at = ? WHERE id = ?", (worker_id, now, now, job_id))
            return True

    def release_job_lock(self, job_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("UPDATE simulation_jobs SET locked_by = NULL, locked_at = NULL, updated_at = ? WHERE id = ?", (_utc_now_iso(), job_id))

    def update_job_progress(
        self,
        job_id: str,
        status: str,
        current_tick: int,
        current_sim_time: str,
        research_outcome: str | None = None,
        execution_time_sec: float | None = None,
        error_message: str | None = None,
        sim_speed: float | None = None,
    ) -> None:
        now = _utc_now_iso()
        with self.transaction() as conn:
            fields_sql = ["status = ?", "current_tick = ?", "current_sim_time = ?", "updated_at = ?"]
            params: list[Any] = [status, current_tick, current_sim_time, now]
            if research_outcome is not None:
                fields_sql.append("research_outcome = ?")
                params.append(research_outcome)
            if execution_time_sec is not None:
                fields_sql.append("execution_time_sec = ?")
                params.append(execution_time_sec)
            if error_message is not None:
                fields_sql.append("error_message = ?")
                params.append(error_message)
            if sim_speed is not None:
                fields_sql.append("sim_speed = ?")
                params.append(sim_speed)
            params.append(job_id)
            conn.execute(f"UPDATE simulation_jobs SET {', '.join(fields_sql)} WHERE id = ?", tuple(params))

    def update_job_metadata(
        self,
        job_id: str,
        owner_id: str,
        name: str | None = None,
        algorithm: str | None = None,
        sim_speed: float | None = None,
        initial_water_budget_l: float | None = None,
    ) -> dict[str, Any] | None:
        fields_sql = ["updated_at = ?"]
        params: list[Any] = [_utc_now_iso()]
        if name is not None:
            fields_sql.append("name = ?")
            params.append(name.strip())
        if algorithm is not None:
            fields_sql.append("algorithm = ?")
            params.append(algorithm)
        if sim_speed is not None:
            fields_sql.append("sim_speed = ?")
            params.append(float(sim_speed))
        if initial_water_budget_l is not None:
            fields_sql.append("initial_water_budget_l = ?")
            params.append(float(initial_water_budget_l))
        params.extend([job_id, owner_id])
        with self.transaction() as conn:
            res = conn.execute(
                f"UPDATE simulation_jobs SET {', '.join(fields_sql)} WHERE id = ? AND owner_id = ?",
                tuple(params),
            )
            if res.rowcount == 0:
                return None
        return self.get_job(job_id, owner_id)

    def delete_job(self, job_id: str, owner_id: str) -> bool:
        with self.transaction() as conn:
            res = conn.execute(
                "DELETE FROM simulation_jobs WHERE id = ? AND owner_id = ?",
                (job_id, owner_id),
            )
            return res.rowcount > 0

    def save_checkpoint(self, job_id: str, tick: int, sim_time: str, state_blob: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO job_checkpoints (id, job_id, tick, sim_time, state_blob, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), job_id, tick, sim_time, json.dumps(state_blob), _utc_now_iso()),
            )

    def get_latest_checkpoint(self, job_id: str) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute("SELECT * FROM job_checkpoints WHERE job_id = ? ORDER BY tick DESC LIMIT 1", (job_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["state_blob"] = json.loads(d["state_blob"])
            return d

    def persist_job_artifacts(
        self,
        job_id: str,
        summary: dict[str, Any],
        field_summaries: list[dict[str, Any]],
        metrics: dict[str, Any],
        plots: dict[str, str],
        telemetry: dict[str, Any],
        tank_ledger: list[dict[str, Any]],
        irrigation_ledger: list[dict[str, Any]],
        detected_faults: list[dict[str, Any]],
        job_events: list[dict[str, Any]],
    ) -> None:
        now = _utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO job_results (job_id, summary_json, field_summaries_json, metrics_json, plots_json, telemetry_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (job_id, json.dumps(summary), json.dumps(field_summaries), json.dumps(metrics), json.dumps(plots), json.dumps(telemetry), now),
            )
            conn.execute("DELETE FROM tank_ledger WHERE job_id = ?", (job_id,))
            for r in tank_ledger:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO tank_ledger (id, job_id, idempotency_key, event_tick, event_timestamp, event_type, delta_physical_liters, delta_reserved_liters, physical_balance_after, reserved_balance_after, available_unreserved_after, reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (r["id"], job_id, r["idempotency_key"], r["event_tick"], r["event_timestamp"], r["event_type"], r["delta_physical_liters"], r["delta_reserved_liters"], r["physical_balance_after"], r["reserved_balance_after"], r["available_unreserved_after"], r["reason"]),
                )
            conn.execute("DELETE FROM irrigation_ledger WHERE job_id = ?", (job_id,))
            for r in irrigation_ledger:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO irrigation_ledger (id, job_id, field_id, schedule_id, allocation_id, idempotency_key, event_tick, event_timestamp, event_type, requested_liters, reserved_liters, released_liters, reallocated_liters, consumed_liters, previous_status, updated_status, source_field_id, destination_field_id, reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (r["id"], job_id, r.get("field_id"), r.get("schedule_id"), r.get("allocation_id"), r["idempotency_key"], r["event_tick"], r["event_timestamp"], r["event_type"], r["requested_liters"], r["reserved_liters"], r["released_liters"], r["reallocated_liters"], r["consumed_liters"], r["previous_status"], r["updated_status"], r.get("source_field_id"), r.get("destination_field_id"), r["reason"]),
                )
            conn.execute("DELETE FROM detected_sensor_faults WHERE job_id = ?", (job_id,))
            for f in detected_faults:
                conn.execute(
                    """
                    INSERT INTO detected_sensor_faults (id, job_id, sensor_id, field_id, fault_type, severity, status, detection_tick, detection_time, resolution_tick, resolution_time, reliability_score, observed_value, expected_value, expected_lower, expected_upper, supporting_evidence_json, possible_cause, suggested_solution, irrigation_impact)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (f["id"], job_id, f["sensor_id"], f.get("field_id"), f["fault_type"], f["severity"], f["status"], f["detection_tick"], f["detection_time"], f.get("resolution_tick"), f.get("resolution_time"), f["reliability_score"], f.get("observed_value"), f.get("expected_value"), f.get("expected_lower"), f.get("expected_upper"), json.dumps(f.get("supporting_evidence", {})), f["possible_cause"], f["suggested_solution"], f["irrigation_impact"]),
                )
            conn.execute("DELETE FROM job_events WHERE job_id = ?", (job_id,))
            for ev in job_events:
                conn.execute(
                    "INSERT INTO job_events (id, job_id, tick, sim_time, event_type, severity, field_id, message, metadata_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (ev["id"], job_id, ev["tick"], ev["sim_time"], ev["event_type"], ev["severity"], ev.get("field_id"), ev["message"], json.dumps(ev.get("metadata", {}))),
                )

    def get_job_results(self, job_id: str) -> dict[str, Any] | None:
        with self.read_conn() as conn:
            row = conn.execute("SELECT * FROM job_results WHERE job_id = ?", (job_id,)).fetchone()
            if not row:
                return None
            return {
                "job_id": row["job_id"],
                "summary": json.loads(row["summary_json"]),
                "field_summaries": json.loads(row["field_summaries_json"]),
                "metrics": json.loads(row["metrics_json"]),
                "plots": json.loads(row["plots_json"]),
                "telemetry": json.loads(row["telemetry_json"]),
                "created_at": row["created_at"],
            }

    def get_tank_ledger(self, job_id: str) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM tank_ledger WHERE job_id = ? ORDER BY event_tick ASC", (job_id,)).fetchall()]

    def get_irrigation_ledger(self, job_id: str) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM irrigation_ledger WHERE job_id = ? ORDER BY event_tick ASC", (job_id,)).fetchall()]

    def get_detected_faults(self, job_id: str) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            out = []
            for r in conn.execute("SELECT * FROM detected_sensor_faults WHERE job_id = ? ORDER BY detection_tick ASC", (job_id,)).fetchall():
                d = dict(r)
                d["supporting_evidence"] = json.loads(d.pop("supporting_evidence_json"))
                out.append(d)
            return out

    def get_dashboard_stats(self, user_id: str, role: str) -> dict[str, Any]:
        with self.read_conn() as conn:
            total_farms = conn.execute("SELECT COUNT(*) FROM farms WHERE owner_id = ? AND archived = 0", (user_id,)).fetchone()[0]
            total_fields = conn.execute(
                "SELECT COUNT(*) FROM fields fld JOIN farms fm ON fld.farm_id = fm.id WHERE fm.owner_id = ? AND fm.archived = 0 AND fld.archived = 0",
                (user_id,),
            ).fetchone()[0]
            jobs = conn.execute("SELECT status, research_outcome FROM simulation_jobs WHERE owner_id = ?", (user_id,)).fetchall()
            status_counts: dict[str, int] = {}
            outcome_counts: dict[str, int] = {}
            for j in jobs:
                status_counts[j["status"]] = status_counts.get(j["status"], 0) + 1
                outcome_counts[j["research_outcome"]] = outcome_counts.get(j["research_outcome"], 0) + 1
            total_users = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] if role == "admin" else None
            return {
                "total_users": total_users,
                "total_farms": total_farms,
                "total_fields": total_fields,
                "total_jobs": len(jobs),
                "running_jobs": status_counts.get("Running", 0),
                "completed_jobs": status_counts.get("Completed", 0),
                "failed_jobs": status_counts.get("Failed", 0),
                "passed_evaluations": outcome_counts.get("Passed", 0),
                "failed_evaluations": outcome_counts.get("Failed Validation", 0) + outcome_counts.get("Completed with Warnings", 0),
            }

    def save_benchmark_run(self, record: dict[str, Any]) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_runs (id, owner_id, farm_id, scenario_name, seeds_json, config_json, results_json, plot_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["id"], record["owner_id"], record["farm_id"], record["scenario_name"],
                    json.dumps(record["seeds"]), json.dumps(record["config"]), json.dumps(record["results"]),
                    record.get("plot_path"), _utc_now_iso(),
                ),
            )

    def list_benchmarks(self, owner_id: str) -> list[dict[str, Any]]:
        with self.read_conn() as conn:
            out = []
            for r in conn.execute("SELECT * FROM benchmark_runs WHERE owner_id = ? ORDER BY created_at DESC", (owner_id,)).fetchall():
                out.append({
                    "id": r["id"],
                    "farm_id": r["farm_id"],
                    "scenario_name": r["scenario_name"],
                    "seeds": json.loads(r["seeds_json"]),
                    "config": json.loads(r["config_json"]),
                    "results": json.loads(r["results_json"]),
                    "plot_path": r["plot_path"],
                    "created_at": r["created_at"],
                })
            return out
