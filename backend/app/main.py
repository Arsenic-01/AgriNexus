from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title="Apollo AgriNexus — Digital Twin & Water Ledger API",
    description=(
        "Reliability-Aware Multi-Field Irrigation Decision Support System "
        "(VIT Pune CSE AI&ML Group 15 | Chatake Innoworks Pvt. Ltd.)"
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "apollo-agrinexus-backend"}
