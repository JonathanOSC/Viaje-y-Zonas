from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.error import Error
from app.schemas.health import Health, Ready

router = APIRouter(tags=["Salud"])
SERVICE_NAME = "viajes-zonas-crud"


@router.get("/health", response_model=Health)
def health() -> dict[str, Any]:
    return {
        "status": "UP",
        "service": SERVICE_NAME,
        "timestamp": datetime.now(timezone.utc),
    }


@router.get(
    "/ready",
    response_model=Ready,
    responses={503: {"model": Error, "description": "Persistencia no disponible"}},
)
def ready(db: Session = Depends(get_db)) -> dict[str, Any]:
    db.execute(text("SELECT 1"))
    return {
        "status": "READY",
        "service": SERVICE_NAME,
        "dependencies": {"postgres": "UP"},
    }
