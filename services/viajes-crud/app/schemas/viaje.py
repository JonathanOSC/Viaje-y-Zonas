"""Schemas HTTP de viajes, compatibles con el contrato OpenAPI."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Longitud = Annotated[float, Field(ge=-180, le=180)]
Latitud = Annotated[float, Field(ge=-90, le=90)]
EstadoViaje = Literal["iniciado", "finalizado", "cancelado"]
OrdenViajes = Literal[
    "inicioEn,asc",
    "inicioEn,desc",
    "finEn,asc",
    "finEn,desc",
    "id,asc",
    "id,desc",
    "minutos,asc",
    "minutos,desc",
]


class GeoJsonPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Point"]
    coordinates: tuple[Longitud, Latitud]


class CrearViaje(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    usuario_id: str = Field(alias="usuarioId", min_length=1, max_length=64)
    vehiculo_id: str = Field(alias="vehiculoId", min_length=1, max_length=64)
    inicio_en: datetime = Field(alias="inicioEn")
    origen: GeoJsonPoint

    @field_validator("usuario_id", "vehiculo_id")
    @classmethod
    def ids_no_deben_estar_vacios(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El identificador no puede estar vacío.")
        return value

    @field_validator("inicio_en")
    @classmethod
    def inicio_debe_incluir_zona_horaria(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("La fecha debe incluir una zona horaria RFC 3339.")
        return value


class ActualizarObservacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observacion: str = Field(min_length=1, max_length=500)

    @field_validator("observacion")
    @classmethod
    def observacion_no_debe_estar_vacia(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("La observación no puede estar vacía.")
        return value


class ViajeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: int
    usuario_id: str = Field(alias="usuarioId")
    vehiculo_id: str = Field(alias="vehiculoId")
    estado: EstadoViaje
    inicio_en: datetime = Field(alias="inicioEn")
    fin_en: datetime | None = Field(alias="finEn")
    origen: GeoJsonPoint
    destino: GeoJsonPoint | None
    minutos: int | None
    zona_destino_id: str | None = Field(alias="zonaDestinoId")
    observacion: str | None


class ListaViajesResponse(BaseModel):
    content: list[ViajeResponse]
    page_number: int = Field(alias="pageNumber")
    page_size: int = Field(alias="pageSize")
    total_elements: int = Field(alias="totalElements")
    total_pages: int = Field(alias="totalPages")
