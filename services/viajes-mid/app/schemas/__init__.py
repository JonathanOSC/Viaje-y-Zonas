"""Esquemas Pydantic de peticion/respuesta del MID de Viajes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IniciarViajeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    usuario_id: str = Field(..., alias="usuarioId", min_length=1, max_length=64)
    vehiculo_id: str = Field(..., alias="vehiculoId", min_length=1, max_length=64)

    @field_validator("usuario_id", "vehiculo_id")
    @classmethod
    def ids_no_deben_estar_vacios(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El identificador no puede estar vacío.")
        return value


class GeoJsonPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Point"]
    coordinates: tuple[float, float]


class ViajeResumen(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: int = Field(gt=0)
    usuario_id: str = Field(alias="usuarioId")
    vehiculo_id: str = Field(alias="vehiculoId")
    estado: Literal["iniciado"]
    inicio_en: datetime = Field(alias="inicioEn")
    fin_en: datetime | None = Field(default=None, alias="finEn")
    origen: GeoJsonPoint
    destino: GeoJsonPoint | None = None
    minutos: int | None = None
    zona_destino_id: str | None = Field(default=None, alias="zonaDestinoId")


class VehiculoReservadoResponse(BaseModel):
    id: str
    estado: Literal["en_viaje"]


class IniciarViajeResponse(BaseModel):
    viaje: ViajeResumen
    vehiculo: VehiculoReservadoResponse


class FinalizarViajeRequest(BaseModel):
    lat: float
    lng: float


class ActualizacionVehiculoResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    vehiculo_id: str | None = Field(default=None, alias="vehiculoId")
    actualizacion: Literal["confirmada", "pendiente", "rechazada"]
    detalle: dict | None = None


class LiquidacionDetalle(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    viaje_id: str = Field(alias="viajeId")
    tarifa_base: int = Field(alias="tarifaBase")
    recargo: int
    descuento: int
    total: int
    saldo_restante: int = Field(alias="saldoRestante")


class LiquidacionFinalizacionResponse(BaseModel):
    estado: Literal["liquidada", "pendiente", "rechazada"]
    desglose: LiquidacionDetalle | None = None
    detalle: dict | None = None


class DireccionDestino(BaseModel):
    """Dirección legible del destino según Nominatim (API de tercero)."""

    estado: Literal["resuelta", "no_encontrada", "degradada"]
    direccion: str | None = None
    atribucion: str | None = None


class FinalizarViajeResponse(BaseModel):
    """Respuesta de finalizar: diferencia viaje, Flota y liquidación (Issue #8)."""

    model_config = ConfigDict(populate_by_name=True)

    viaje: dict
    multa: bool = False
    minutos: int
    flota: ActualizacionVehiculoResponse
    liquidacion: LiquidacionFinalizacionResponse
    advertencias: list[str] = []
    direccion_destino: DireccionDestino | None = Field(
        default=None, alias="direccionDestino"
    )


__all__ = [
    "DireccionDestino",
    "IniciarViajeRequest",
    "GeoJsonPoint",
    "ViajeResumen",
    "VehiculoReservadoResponse",
    "IniciarViajeResponse",
    "FinalizarViajeRequest",
    "ActualizacionVehiculoResponse",
    "LiquidacionDetalle",
    "LiquidacionFinalizacionResponse",
    "FinalizarViajeResponse",
]