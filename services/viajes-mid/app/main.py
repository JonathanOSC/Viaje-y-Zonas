"""Aplicación FastAPI del servicio MID de Viajes (iniciar/finalizar viaje).

Consume Cuentas y Flota a través del gateway.
No almacena datos propios de usuarios, billeteras ni vehículos.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

# Asegurar que el directorio app/ esté en el path para importaciones absolutas
_APP_DIR = Path(__file__).resolve().parent
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))

# Observabilidad: enviar los logs de la app a stdout para que el orquestador
# (Azure Container Apps) los recoja. Sin esto, los logger.warning/error de los
# adaptadores no se veían, solo las líneas de acceso de uvicorn. El nivel se
# controla con LOG_LEVEL (por defecto INFO). No se tocan los loggers de uvicorn.
_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, _LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    stream=sys.stdout,
)

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api.routers import health_router, viajes_router
from core.errors import IntegrationError

app = FastAPI(
    title="Viajes y zonas — MID",
    description=(
        "MID de Viajes: inicia y finaliza viajes, consume Cuentas y Flota, "
        "y persiste mediante el CRUD propio."
    ),
    version="1.1.0",
)

app.include_router(health_router)
app.include_router(viajes_router)


@app.exception_handler(HTTPException)
async def manejar_error_http(_request: Request, exc: HTTPException) -> JSONResponse:
    detalle = exc.detail
    if isinstance(detalle, dict) and {"codigo", "mensaje"}.issubset(detalle):
        cuerpo = {
            "codigo": detalle["codigo"],
            "mensaje": detalle["mensaje"],
            "detalle": detalle.get("detalle", {}),
        }
    else:
        cuerpo = {
            "codigo": "solicitud_invalida",
            "mensaje": str(detalle),
            "detalle": {},
        }
    return JSONResponse(
        status_code=exc.status_code,
        content=cuerpo,
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def manejar_validacion(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    campos = {
        ".".join(str(parte) for parte in error["loc"]): error["msg"]
        for error in exc.errors()
    }
    return JSONResponse(
        status_code=400,
        content={
            "codigo": "solicitud_invalida",
            "mensaje": "La solicitud contiene datos inválidos.",
            "detalle": {"campos": campos},
        },
    )


_logger = logging.getLogger("viajes-mid")


@app.exception_handler(IntegrationError)
async def manejar_error_integracion(
    request: Request,
    exc: IntegrationError,
) -> JSONResponse:
    # Observabilidad: registrar qué dependencia falló y con qué código antes de
    # devolver el 503 genérico. Incluye el traceback para ver la URL/causa real.
    _logger.error(
        "IntegrationError al llamar una dependencia: codigo=%s status=%s detalle=%s ruta=%s %s",
        exc.codigo,
        getattr(exc, "status", "?"),
        getattr(exc, "detalle", {}),
        request.method,
        request.url.path,
        exc_info=True,
    )
    return JSONResponse(
        status_code=503,
        content={
            "codigo": "servicio_no_disponible",
            "mensaje": "No se pudo completar una operación con una dependencia.",
            "detalle": {"codigoRemoto": exc.codigo},
        },
    )
