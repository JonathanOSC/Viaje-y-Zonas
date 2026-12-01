"""Endpoints CRUD de viajes."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_gateway_secret
from app.repositories.viaje_repository import ViajeRepository
from app.schemas.viaje import (
    ActualizarViaje,
    CrearViaje,
    EstadoViaje,
    ListaViajesResponse,
    OrdenViajes,
    ViajeResponse,
)
from app.services.viaje_service import ViajeService

router = APIRouter(
    prefix="/viajes",
    tags=["Viajes"],
    dependencies=[Depends(require_gateway_secret)],
)


def get_service(session: Annotated[Session, Depends(get_db)]) -> ViajeService:
    return ViajeService(ViajeRepository(session))


@router.get("", response_model=ListaViajesResponse)
def listar_viajes(
    service: Annotated[ViajeService, Depends(get_service)],
    usuario_id: Annotated[str | None, Query(alias="usuarioId")] = None,
    vehiculo_id: Annotated[str | None, Query(alias="vehiculoId")] = None,
    estado: EstadoViaje | None = None,
    desde: datetime | None = None,
    hasta: datetime | None = None,
    page: Annotated[int, Query(ge=0)] = 0,
    size: Annotated[int, Query(gt=0, le=100)] = 10,
    sort: OrdenViajes = "inicioEn,desc",
) -> dict:
    return service.listar(
        usuario_id=usuario_id,
        vehiculo_id=vehiculo_id,
        estado=estado,
        desde=desde,
        hasta=hasta,
        page=page,
        size=size,
        sort=sort,
    )


@router.get("/{viaje_id}", response_model=ViajeResponse)
def obtener_viaje(
    viaje_id: Annotated[int, Path(ge=1)],
    service: Annotated[ViajeService, Depends(get_service)],
) -> dict:
    return service.obtener(viaje_id)


@router.post("", response_model=ViajeResponse, status_code=status.HTTP_201_CREATED)
def crear_viaje(
    datos: CrearViaje,
    service: Annotated[ViajeService, Depends(get_service)],
) -> dict:
    return service.crear(datos)


@router.patch("/{viaje_id}", response_model=ViajeResponse)
def actualizar_viaje(
    viaje_id: Annotated[int, Path(ge=1)],
    datos: ActualizarViaje,
    service: Annotated[ViajeService, Depends(get_service)],
) -> dict:
    """Actualiza un viaje.

    Dos modos según el cuerpo (el gateway expone esta única ruta `PATCH /viajes/{id}`):
    - Observación administrativa: `{ "observacion": "..." }`.
    - Finalización (la dispara el MID): `{ "estado": "finalizado", "finEn", "destino",
      "minutos", "zonaDestinoId"? }`. La transición `iniciado -> finalizado` es atómica:
      404 si no existe, 409 si no estaba `iniciado` (evita doble cierre).
    """
    return service.actualizar(viaje_id, datos)
