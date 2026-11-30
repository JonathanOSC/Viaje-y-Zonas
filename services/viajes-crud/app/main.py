"""Aplicación FastAPI CRUD de Viajes y zonas."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routers.health import router as health_router
from app.api.routers.viajes import router as viajes_router
from app.core.errors import ApiError

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Viajes y Zonas — API CRUD",
    description="Persistencia propia de viajes en PostgreSQL y PostGIS.",
    version="1.1.0",
)


@app.exception_handler(ApiError)
async def manejar_error_api(_request: Request, error: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={
            "codigo": error.codigo,
            "mensaje": error.mensaje,
            "detalle": error.detalle,
        },
    )


@app.exception_handler(RequestValidationError)
async def manejar_error_validacion(
    request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    campos_no_permitidos = []
    if request.method == "PATCH" and isinstance(error.body, dict):
        campos_no_permitidos = sorted(set(error.body) - {"observacion"})
    if campos_no_permitidos:
        codigo = "campo_no_modificable"
        mensaje = "El campo enviado no puede modificarse mediante el CRUD de viajes."
        detalle: dict[str, Any] = {"campos": campos_no_permitidos}
    else:
        codigo = (
            "datos_invalidos"
            if request.method == "POST" and request.url.path == "/viajes"
            else "parametros_invalidos"
        )
        mensaje = "Los datos enviados no cumplen las reglas de validación."
        detalle = {}
        for item in error.errors():
            ubicacion = ".".join(
                str(segmento)
                for segmento in item["loc"]
                if segmento not in {"body", "query", "path", "header"}
            )
            detalle[ubicacion or "solicitud"] = item["msg"]
    return JSONResponse(
        status_code=400,
        content={"codigo": codigo, "mensaje": mensaje, "detalle": detalle},
    )


@app.exception_handler(StarletteHTTPException)
async def manejar_error_http(
    _request: Request,
    error: StarletteHTTPException,
) -> JSONResponse:
    codigos = {
        401: ("no_autorizado", "La solicitud no está autenticada."),
        403: ("prohibido", "No tiene permiso para esta operación."),
        404: ("recurso_no_encontrado", "La ruta solicitada no existe."),
        405: ("metodo_no_permitido", "El método HTTP no está disponible para esta ruta."),
    }
    codigo, mensaje = codigos.get(
        error.status_code,
        ("error_http", "No fue posible procesar la solicitud."),
    )
    return JSONResponse(
        status_code=error.status_code,
        content={"codigo": codigo, "mensaje": mensaje, "detalle": {}},
    )


@app.exception_handler(SQLAlchemyError)
async def manejar_error_de_persistencia(
    _request: Request,
    error: SQLAlchemyError,
) -> JSONResponse:
    logger.exception("Falló una operación de persistencia: %s", error)
    es_conexion = isinstance(error, OperationalError)
    return JSONResponse(
        status_code=503 if es_conexion else 500,
        content={
            "codigo": "servicio_no_disponible" if es_conexion else "error_interno",
            "mensaje": (
                "La persistencia de viajes no está disponible."
                if es_conexion
                else "No fue posible completar la operación de persistencia."
            ),
            "detalle": {"database": "DOWN"} if es_conexion else {},
        },
    )


app.include_router(health_router)
app.include_router(viajes_router)
