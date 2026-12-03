"""Endpoints de salud del MID de Viajes.

- `/health`: liveness. Responde 200 si el proceso está vivo. No depende de la BD
  ni del gateway, para que el orquestador no reinicie el contenedor por fallos
  de dependencias externas.
- `/ready`: readiness liviano. Confirma que la configuración mínima necesaria
  para operar está cargada (URLs de Cuentas, Flota y gateway). No hace llamadas
  de red para no acoplar el arranque a que el gateway esté disponible.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter

from core.config import settings

router = APIRouter(tags=["Salud"])
SERVICE_NAME = "viajes-zonas-mid"


@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "UP",
        "service": SERVICE_NAME,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/ready")
def ready() -> dict[str, Any]:
    return {
        "status": "READY",
        "service": SERVICE_NAME,
        "dependencies": {
            "cuentas_url": bool(settings.cuentas_url),
            "flota_url": bool(settings.flota_url),
            "gateway_token_url": bool(settings.gateway_token_url),
        },
    }
