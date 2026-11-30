"""Liveness y readiness del servicio CRUD."""

from datetime import datetime, timezone
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies import get_db

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Salud"])


@router.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "UP",
        "service": "viajes-y-zonas-crud",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/ready")
def ready(session: Session = Depends(get_db)):
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("La comprobación de readiness no pudo consultar PostgreSQL.")
        return JSONResponse(
            status_code=503,
            content={
                "codigo": "servicio_no_disponible",
                "mensaje": "La persistencia de viajes no está disponible.",
                "detalle": {"database": "DOWN"},
            },
        )
    return {
        "status": "READY",
        "service": "viajes-y-zonas-crud",
        "dependencies": {"database": "UP"},
    }
