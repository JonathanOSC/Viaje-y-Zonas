from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    field_validator,
    model_validator,
)

TipoZona = Literal["prohibida", "recargo", "parqueo"]
Posicion = tuple[StrictFloat | StrictInt, StrictFloat | StrictInt]


class GeoJsonPolygon(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["Polygon"]
    coordinates: Annotated[
        list[Annotated[list[Posicion], Field(min_length=4)]],
        Field(min_length=1),
    ]

    @field_validator("coordinates", mode="before")
    @classmethod
    def validar_coordenadas(cls, rings: object) -> object:
        if not isinstance(rings, list):
            return rings
        for ring_index, ring in enumerate(rings):
            if not isinstance(ring, list):
                continue
            for position_index, position in enumerate(ring):
                if not isinstance(position, (list, tuple)) or len(position) != 2:
                    continue
                for axis, value in enumerate(position):
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise ValueError(
                            f"Coordenada no numérica en anillo {ring_index}, posición "
                            f"{position_index}."
                        )
                    if isinstance(value, float) and not math.isfinite(value):
                        raise ValueError("Las coordenadas deben ser valores finitos.")
                    lower, upper = (-180, 180) if axis == 0 else (-90, 90)
                    if not lower <= value <= upper:
                        etiqueta = "longitud" if axis == 0 else "latitud"
                        raise ValueError(
                            f"La {etiqueta} debe estar entre {lower} y {upper}."
                        )
        return rings

    @model_validator(mode="after")
    def validar_anillos_cerrados(self) -> GeoJsonPolygon:
        for index, ring in enumerate(self.coordinates):
            if ring[0] != ring[-1]:
                raise ValueError(f"El anillo {index} debe estar cerrado.")
            if self._anillo_se_autointersecta(ring):
                raise ValueError(f"El anillo {index} se autointersecta.")
        for first_index, first_ring in enumerate(self.coordinates):
            for second_index in range(first_index + 1, len(self.coordinates)):
                if self._anillos_se_intersectan(
                    first_ring,
                    self.coordinates[second_index],
                ):
                    raise ValueError(
                        f"Los anillos {first_index} y {second_index} se intersectan."
                    )
        return self

    @classmethod
    def _anillo_se_autointersecta(cls, ring: list[Posicion]) -> bool:
        segment_count = len(ring) - 1
        for first in range(segment_count):
            for second in range(first + 1, segment_count):
                if second == first + 1 or (first == 0 and second == segment_count - 1):
                    continue
                if cls._segmentos_se_intersectan(
                    ring[first],
                    ring[first + 1],
                    ring[second],
                    ring[second + 1],
                ):
                    return True
        return False

    @classmethod
    def _anillos_se_intersectan(
        cls,
        first_ring: list[Posicion],
        second_ring: list[Posicion],
    ) -> bool:
        return any(
            cls._segmentos_se_intersectan(
                first_ring[first],
                first_ring[first + 1],
                second_ring[second],
                second_ring[second + 1],
            )
            for first in range(len(first_ring) - 1)
            for second in range(len(second_ring) - 1)
        )

    @staticmethod
    def _segmentos_se_intersectan(
        a: Posicion,
        b: Posicion,
        c: Posicion,
        d: Posicion,
    ) -> bool:
        def orientacion(p: Posicion, q: Posicion, r: Posicion) -> float:
            return (q[1] - p[1]) * (r[0] - q[0]) - (q[0] - p[0]) * (r[1] - q[1])

        def en_segmento(p: Posicion, q: Posicion, r: Posicion) -> bool:
            return (
                min(p[0], r[0]) <= q[0] <= max(p[0], r[0])
                and min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
            )

        o1 = orientacion(a, b, c)
        o2 = orientacion(a, b, d)
        o3 = orientacion(c, d, a)
        o4 = orientacion(c, d, b)

        if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
            return True
        return (
            (o1 == 0 and en_segmento(a, c, b))
            or (o2 == 0 and en_segmento(a, d, b))
            or (o3 == 0 and en_segmento(c, a, d))
            or (o4 == 0 and en_segmento(c, b, d))
        )


class ZonaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[str, Field(min_length=1, max_length=200)]
    tipo: TipoZona
    poligono: GeoJsonPolygon

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("El nombre no puede estar vacío.")
        return value


class ZonaActualizacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    tipo: TipoZona | None = None
    poligono: GeoJsonPolygon | None = None

    @field_validator("nombre")
    @classmethod
    def validar_nombre(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("El nombre no puede estar vacío.")
        return value

    @model_validator(mode="after")
    def exigir_campos(self) -> ZonaActualizacion:
        if not self.model_fields_set:
            raise ValueError("Debe enviar al menos un campo para actualizar.")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Los campos enviados no pueden ser nulos.")
        return self


class Zona(BaseModel):
    id: str
    nombre: str
    tipo: TipoZona
    poligono: GeoJsonPolygon


class ZonaResumen(BaseModel):
    id: str
    nombre: str
    tipo: TipoZona


class ListaZonas(BaseModel):
    content: list[Zona]
    page_number: int = Field(alias="pageNumber", ge=0)
    page_size: int = Field(alias="pageSize", ge=1)
    total_elements: int = Field(alias="totalElements", ge=0)
    total_pages: int = Field(alias="totalPages", ge=0)


class VerificacionZona(BaseModel):
    permitida: bool
    zonas: list[ZonaResumen]
