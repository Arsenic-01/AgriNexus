from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    agrinexus_persistence_mode: Literal["local", "supabase"] = "local"
    agrinexus_sqlite_path: str = str(BACKEND_DIR / "agrinexus_local.db")
    agrinexus_jwt_secret: str = "apollo-agrinexus-dev-secret-change-in-prod"
    agrinexus_jwt_algorithm: str = "HS256"
    agrinexus_jwt_expire_minutes: int = 1440
    agrinexus_cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    database_url: str = ""

    max_simulation_days: int = 30
    max_fields_per_farm: int = 24
    max_concurrent_jobs_per_user: int = 3

    artifacts_dir: Path = BACKEND_DIR / "artifacts"
    models_dir: Path = BACKEND_DIR / "artifacts" / "models"
    reports_dir: Path = BACKEND_DIR / "artifacts" / "reports"
    datasets_dir: Path = BACKEND_DIR / "datasets" / "generated"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.agrinexus_cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    settings.datasets_dir.mkdir(parents=True, exist_ok=True)
    return settings
