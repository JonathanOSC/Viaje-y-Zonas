"""Aplicación FastAPI CRUD de Viajes y zonas."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routers import health_router, zonas_router
from app.api.routers.viajes import router as viajes_router
from app.core.errors import ApiError
from app.schemas.error import Error

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Viajes y Zonas — API CRUD",
    description="Persistencia propia de viajes en PostgreSQL y PostGIS.",
    version="1.1.0",
)


app.include_router(health_router)
app.include_router(zonas_router)
app.include_router(viajes_router)


def generar_openapi() -> dict[str, Any]:
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    for path_item in schema["paths"].values():
        for operation in path_item.values():
            if not isinstance(operation, dict):
                continue

            responses = operation.get("responses", {})

            if "422" in responses:
                responses.pop("422")
                responses.setdefault(
                    "400",
                    {
                        "description": "Solicitud inválida",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "$ref": "#/components/schemas/Error"
                                }
                            }
                        },
                    },
                )

    schema["components"]["schemas"]["Error"] = Error.model_json_schema(
        ref_template="#/components/schemas/{model}"
    )

    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = generar_openapi


@app.exception_handler(ApiError)
async def manejar_error_api(
    _request: Request,
    error: ApiError,
) -> JSONResponse:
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
    errores_validacion = error.errors()
    campos_no_permitidos = []

    if (
        request.method == "PATCH"
        and request.url.path.startswith("/viajes/")
        and isinstance(error.body, dict)
    ):
        # Campos admitidos por PATCH /viajes/{id}: observación (edición
        # administrativa) y los de finalización (Issue #8). Deben coincidir con
        # el schema ActualizarViaje.
        campos_permitidos = {
            "observacion",
            "estado",
            "finEn",
            "destino",
            "minutos",
            "zonaDestinoId",
        }
        campos_no_permitidos = sorted(set(error.body) - campos_permitidos)

    if campos_no_permitidos:
        codigo = "campo_no_modificable"
        mensaje = (
            "El campo enviado no puede modificarse mediante el CRUD de viajes."
        )
        detalle: dict[str, Any] = {
            "campos": campos_no_permitidos
        }
    else:
        if request.method == "POST" and request.url.path == "/viajes":
            codigo = "datos_invalidos"
        elif any(
            item["loc"] and item["loc"][0] == "body"
            for item in errores_validacion
        ):
            codigo = "solicitud_invalida"
        else:
            codigo = "parametros_invalidos"
        mensaje = "Los datos enviados no cumplen las reglas de validación."
        detalle = {}

        for item in errores_validacion:
            ubicacion = ".".join(
                str(segmento)
                for segmento in item["loc"]
                if segmento not in {"body", "query", "path", "header"}
            )
            detalle[ubicacion or "solicitud"] = item["msg"]

    return JSONResponse(
        status_code=400,
        content={
            "codigo": codigo,
            "mensaje": mensaje,
            "detalle": detalle,
        },
    )


@app.exception_handler(StarletteHTTPException)
async def manejar_error_http(
    _request: Request,
    error: StarletteHTTPException,
) -> JSONResponse:
    codigos = {
        401: "no_autorizado",
        403: "prohibido",
        404: "recurso_no_encontrado",
        405: "metodo_no_permitido",
    }

    mensajes = {
        401: "La solicitud no está autenticada.",
        403: "No tiene permiso para esta operación.",
        404: "La ruta solicitada no existe.",
        405: "El método HTTP no está disponible para esta ruta.",
    }

    codigo = codigos.get(error.status_code, "error_http")
    mensaje = (
        error.detail
        if isinstance(error.detail, str)
        else mensajes.get(
            error.status_code,
            "No fue posible procesar la solicitud.",
        )
    )

    detalle: dict[str, Any] = {}

    if isinstance(error.detail, dict):
        detalle = error.detail
        mensaje = str(
            error.detail.get(
                "mensaje",
                mensajes.get(error.status_code, mensaje),
            )
        )

    return JSONResponse(
        status_code=error.status_code,
        content={
            "codigo": codigo,
            "mensaje": mensaje,
            "detalle": detalle,
        },
        headers=error.headers,
    )


@app.exception_handler(SQLAlchemyError)
async def manejar_error_de_persistencia(
    _request: Request,
    error: SQLAlchemyError,
) -> JSONResponse:
    logger.exception(
        "Falló una operación de persistencia: %s",
        error,
    )

    es_conexion = isinstance(error, OperationalError)

    return JSONResponse(
        status_code=503 if es_conexion else 500,
        content={
            "codigo": (
                "servicio_no_disponible"
                if es_conexion
                else "error_interno"
            ),
            "mensaje": (
                "La persistencia de viajes no está disponible."
                if es_conexion
                else "No fue posible completar la operación de persistencia."
            ),
            "detalle": (
                {"database": "DOWN"}
                if es_conexion
                else {}
            ),
        },
    )