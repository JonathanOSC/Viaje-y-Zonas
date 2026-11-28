"""Esquemas Pydantic de peticion/respuesta del MID de Viajes."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class IniciarViajeRequest(BaseModel):
    usuario_id: str = Field(..., alias="usuarioId")
    vehiculo_id: str = Field(..., alias="vehiculoId")

    model_config = {"populate_by_name": True}


class IniciarViajeResponse(BaseModel):
    viaje_id: str
    estado: str
    mensaje: str


class FinalizarViajeRequest(BaseModel):
    lat: float
    lng: float


class FinalizarViajeResponse(BaseModel):
    viaje_id: str
    liquidacion: dict = {}
    advertencia: Optional[str] = None


__all__ = [
    "IniciarViajeRequest",
    "IniciarViajeResponse",
    "FinalizarViajeRequest",
    "FinalizarViajeResponse",
]
