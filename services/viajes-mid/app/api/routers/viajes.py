"""Endpoints MID: iniciar y finalizar viaje.

Aplica reglas de negocio consumiendo Cuentas y Flota a traves del gateway.
No almacena datos propios de usuarios, billeteras ni vehiculos.

La traduccion de fallos remotos al error comun del clúster la hace la capa de
adaptadores (`clients/`) via `IntegrationError`, y el servicio la convierte en
`HTTPException`. Aqui solo se exponen los endpoints.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterator
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status

from core.config import settings

from schemas import (
    FinalizarViajeRequest,
    FinalizarViajeResponse,
    IniciarViajeRequest,
    IniciarViajeResponse,
)
from services.viaje_service import ViajeService

# Valores de ejemplo que no cuentan como secreto configurado.
_SECRETOS_DE_EJEMPLO = {"", "replace-me"}


def verificar_secreto_gateway(
    x_gateway_secret: Annotated[
        Optional[str], Header(alias="X-Gateway-Secret")
    ] = None,
) -> None:
    """Rechaza con 401 las peticiones sin el `X-Gateway-Secret` del gateway.

    Solo se exige si el secreto está configurado (`GATEWAY_SECRET` o
    `VIAJES_MID_GATEWAY_SECRET`); `/health` queda siempre público.
    """
    esperado = settings.gateway_secret.strip()
    if esperado in _SECRETOS_DE_EJEMPLO:
        return
    if x_gateway_secret is None or not secrets.compare_digest(
        x_gateway_secret.encode("utf-8"), esperado.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "codigo": "no_autorizado",
                "mensaje": "La cabecera X-Gateway-Secret está ausente o no es válida.",
                "detalle": {},
            },
        )


router = APIRouter(
    tags=["viajes-mid"],
    dependencies=[Depends(verificar_secreto_gateway)],
)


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