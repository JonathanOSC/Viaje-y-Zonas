"""Schemas HTTP de viajes, compatibles con el contrato OpenAPI."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class ActualizarViaje(BaseModel):
    """Cuerpo de `PATCH /viajes/{id}`. Admite dos modos mutuamente excluyentes:

    - Observación administrativa: solo `observacion`.
    - Finalización (la dispara el MID): `estado = "finalizado"` con `finEn`,
      `destino`, `minutos` y, opcionalmente, `zonaDestinoId`.

    El gateway expone una única ruta `PATCH /viajes/{id}` hacia el CRUD, por eso
    ambos modos conviven en el mismo endpoint.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    observacion: str | None = Field(default=None, min_length=1, max_length=500)
    estado: Literal["finalizado"] | None = None
    fin_en: datetime | None = Field(default=None, alias="finEn")
    destino: GeoJsonPoint | None = None
    minutos: int | None = Field(default=None, ge=0)
    zona_destino_id: str | None = Field(default=None, alias="zonaDestinoId", max_length=64)

    @field_validator("observacion")
    @classmethod
    def observacion_no_vacia(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("La observación no puede estar vacía.")
        return value

    @field_validator("fin_en")
    @classmethod
    def fin_con_zona_horaria(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("La fecha debe incluir una zona horaria RFC 3339.")
        return value

    @model_validator(mode="after")
    def validar_modo(self) -> "ActualizarViaje":
        es_finalizacion = self.estado == "finalizado"
        campos_cierre = (self.fin_en, self.destino, self.minutos)

        if es_finalizacion:
            if self.observacion is not None:
                raise ValueError(
                    "No combine 'observacion' con la finalización del viaje."
                )
            if any(campo is None for campo in campos_cierre):
                raise ValueError(
                    "Finalizar requiere 'estado=finalizado', 'finEn', 'destino' y 'minutos'."
                )
            return self

        # Modo observación: no deben venir campos de cierre.
        if any(campo is not None for campo in campos_cierre) or self.zona_destino_id is not None:
            raise ValueError(
                "Los campos de finalización requieren 'estado=finalizado'."
            )
        if self.observacion is None:
            raise ValueError("Debe enviar 'observacion' o los datos de finalización.")
        return self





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
