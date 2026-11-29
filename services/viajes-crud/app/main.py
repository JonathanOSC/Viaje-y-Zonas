from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.api.routers import health_router, zonas_router
from app.core.errors import ApiError
from app.schemas.error import Error

app = FastAPI(
    title="Viajes y zonas — CRUD",
    description="Administración de zonas geográficas y verificación PostGIS.",
    version="1.1.0",
)

app.include_router(zonas_router)
app.include_router(health_router)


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
                                "schema": {"$ref": "#/components/schemas/Error"}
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
async def manejar_error_api(_request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "codigo": exc.codigo,
            "mensaje": exc.mensaje,
            "detalle": exc.detalle,
        },
    )


@app.exception_handler(RequestValidationError)
async def manejar_validacion(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errores = [
        {
            "campo": ".".join(str(parte) for parte in error["loc"]),
            "mensaje": error["msg"],
        }
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=400,
        content={
            "codigo": "solicitud_invalida",
            "mensaje": "La solicitud contiene datos inválidos.",
            "detalle": {"errores": errores},
        },
    )


@app.exception_handler(StarletteHTTPException)
async def manejar_http_error(
    _request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    codigos = {
        401: "no_autorizado",
        403: "prohibido",
        404: "recurso_no_encontrado",
        405: "metodo_no_permitido",
    }
    mensajes = {
        401: "Autenticación requerida.",
        403: "No tiene permiso para esta operación.",
        404: "No se encontró el recurso solicitado.",
        405: "Método HTTP no permitido.",
    }
    mensaje = exc.detail if isinstance(exc.detail, str) else mensajes.get(
        exc.status_code, "La solicitud no pudo completarse."
    )
    detalle: dict[str, Any] = {}
    if isinstance(exc.detail, dict):
        detalle = exc.detail
        mensaje = str(exc.detail.get("mensaje", mensajes.get(exc.status_code, mensaje)))
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "codigo": codigos.get(exc.status_code, "error_http"),
            "mensaje": mensaje,
            "detalle": detalle,
        },
        headers=exc.headers,
    )


@app.exception_handler(SQLAlchemyError)
async def manejar_error_bd(_request: Request, _exc: SQLAlchemyError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "codigo": "base_de_datos_no_disponible",
            "mensaje": "No fue posible completar la operación de persistencia.",
            "detalle": {},
        },
    )
