"""Endpoints MID: iniciar y finalizar viaje.

Aplica reglas de negocio consumiendo Cuentas y Flota a traves del gateway.
No almacena datos propios de usuarios, billeteras ni vehiculos.

La traduccion de fallos remotos al error comun del clúster la hace la capa de
adaptadores (`clients/`) via `IntegrationError`, y el servicio la convierte en
`HTTPException`. Aqui solo se exponen los endpoints.
"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Depends, status

from schemas import (
    FinalizarViajeRequest,
    FinalizarViajeResponse,
    IniciarViajeRequest,
    IniciarViajeResponse,
)
from services.viaje_service import ViajeService

router = APIRouter(tags=["viajes-mid"])


def get_service() -> Iterator[ViajeService]:
    service = ViajeService()
    try:
        yield service
    finally:
        service.close()


@router.post(
    "/viajes/iniciar",
    response_model=IniciarViajeResponse,
    status_code=status.HTTP_201_CREATED,
)
def iniciar_viaje(
    datos: IniciarViajeRequest,
    service: ViajeService = Depends(get_service),
):
    """Inicia un viaje: valida saldo (Cuentas), vehiculo y bateria (Flota),
    reserva el vehiculo y crea el viaje."""
    return service.iniciar_viaje(datos.usuario_id, datos.vehiculo_id)


@router.post(
    "/viajes/{viaje_id}/finalizar",
    response_model=FinalizarViajeResponse,
)
def finalizar_viaje(
    viaje_id: str,
    datos: FinalizarViajeRequest,
    service: ViajeService = Depends(get_service),
):
    """Finaliza un viaje y dispara la liquidacion en Cuentas (con degradacion)."""
    return service.finalizar_viaje(viaje_id, datos.lat, datos.lng)