from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.core.security import require_gateway_secret
from app.db.session import get_db
from app.schemas.error import Error
from app.schemas.zona import (
    ListaZonas,
    TipoZona,
    VerificacionZona,
    Zona,
    ZonaActualizacion,
    ZonaEntrada,
)
from app.services.zona_service import ZonaService

router = APIRouter(
    prefix="/zonas",
    tags=["Zonas"],
    dependencies=[Depends(require_gateway_secret)],
)

_ERROR_RESPONSES = {
    400: {"model": Error, "description": "Solicitud inválida"},
    401: {"model": Error, "description": "Cabecera del gateway ausente o inválida"},
    403: {"model": Error, "description": "Scope insuficiente"},
}


def get_zona_service(db: Session = Depends(get_db)) -> ZonaService:
    from app.repositories.zona_repository import ZonaRepository

    return ZonaService(ZonaRepository(db))


@router.get("", response_model=ListaZonas, responses=_ERROR_RESPONSES)
def listar_zonas(
    page: Annotated[int, Query(ge=0)] = 0,
    size: Annotated[int, Query(ge=1, le=100)] = 10,
    tipo: TipoZona | None = None,
    service: ZonaService = Depends(get_zona_service),
) -> ListaZonas:
    return service.listar(page, size, tipo)


@router.post(
    "",
    response_model=Zona,
    status_code=status.HTTP_201_CREATED,
    responses=_ERROR_RESPONSES,
)
def crear_zona(
    entrada: ZonaEntrada,
    service: ZonaService = Depends(get_zona_service),
) -> Zona:
    return service.crear(entrada)


@router.get("/verificar", response_model=VerificacionZona, responses=_ERROR_RESPONSES)
def verificar_zona(
    lat: Annotated[float, Query(ge=-90, le=90, allow_inf_nan=False)],
    lng: Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)],
    service: ZonaService = Depends(get_zona_service),
) -> dict:
    return service.verificar(lat, lng)


@router.get(
    "/{id}",
    response_model=Zona,
    responses={**_ERROR_RESPONSES, 404: {"model": Error, "description": "Zona no encontrada"}},
)
def obtener_zona(
    id: Annotated[str, Path(min_length=1)],
    service: ZonaService = Depends(get_zona_service),
) -> Zona:
    return service.obtener(id)


@router.put(
    "/{id}",
    response_model=Zona,
    responses={**_ERROR_RESPONSES, 404: {"model": Error, "description": "Zona no encontrada"}},
)
def reemplazar_zona(
    id: Annotated[str, Path(min_length=1)],
    entrada: ZonaEntrada,
    service: ZonaService = Depends(get_zona_service),
) -> Zona:
    return service.reemplazar(id, entrada)


@router.patch(
    "/{id}",
    response_model=Zona,
    responses={**_ERROR_RESPONSES, 404: {"model": Error, "description": "Zona no encontrada"}},
)
def actualizar_zona(
    id: Annotated[str, Path(min_length=1)],
    entrada: ZonaActualizacion,
    service: ZonaService = Depends(get_zona_service),
) -> Zona:
    return service.actualizar(id, entrada)


@router.delete(
    "/{id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        401: _ERROR_RESPONSES[401],
        403: _ERROR_RESPONSES[403],
        404: {"model": Error, "description": "Zona no encontrada"},
    },
)
def eliminar_zona(
    id: Annotated[str, Path(min_length=1)],
    service: ZonaService = Depends(get_zona_service),
) -> Response:
    service.eliminar(id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
