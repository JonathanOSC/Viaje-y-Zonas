from __future__ import annotations

import json
from math import ceil
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.schemas.zona import GeoJsonPolygon, ListaZonas, TipoZona, Zona, ZonaResumen


_COLUMNAS_ZONA = "id, nombre, tipo, ST_AsGeoJSON(poligono) AS poligono"


class ZonaRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    @staticmethod
    def _zona(row: Any) -> Zona:
        return Zona(
            id=row["id"],
            nombre=row["nombre"],
            tipo=row["tipo"],
            poligono=json.loads(row["poligono"]),
        )

    def listar(self, page: int, size: int, tipo: TipoZona | None) -> ListaZonas:
        where = " WHERE tipo = :tipo" if tipo else ""
        params: dict[str, Any] = {"limit": size, "offset": page * size}
        if tipo:
            params["tipo"] = tipo

        total = self.session.execute(
            text(f"SELECT count(*) FROM zonas{where}"),
            params,
        ).scalar_one()
        rows = self.session.execute(
            text(
                f"SELECT {_COLUMNAS_ZONA} FROM zonas{where} "
                "ORDER BY id LIMIT :limit OFFSET :offset"
            ),
            params,
        ).mappings()
        return ListaZonas(
            content=[self._zona(row) for row in rows],
            pageNumber=page,
            pageSize=size,
            totalElements=total,
            totalPages=ceil(total / size) if total else 0,
        )

    def obtener(self, zona_id: str) -> Zona | None:
        row = self.session.execute(
            text(f"SELECT {_COLUMNAS_ZONA} FROM zonas WHERE id = :id"),
            {"id": zona_id},
        ).mappings().one_or_none()
        return self._zona(row) if row else None

    def validar_poligono(self, poligono: GeoJsonPolygon) -> None:
        geojson = poligono.model_dump_json()
        row = self.session.execute(
            text(
                """
                WITH geometria AS (
                    SELECT ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326) AS valor
                )
                SELECT ST_IsValid(valor) AS valido,
                       ST_IsValidReason(valor) AS razon,
                       ST_IsEmpty(valor) AS vacio
                FROM geometria
                """
            ),
            {"geojson": geojson},
        ).mappings().one()
        if row["vacio"] or not row["valido"]:
            raise ApiError(
                400,
                "geometria_invalida",
                "El polígono no es válido.",
                {"razon": row["razon"]},
            )

    def crear(self, nombre: str, tipo: TipoZona, poligono: GeoJsonPolygon) -> Zona:
        zona_id = str(uuid4())
        self.session.execute(
            text(
                """
                INSERT INTO zonas (id, nombre, tipo, poligono)
                VALUES (
                    :id, :nombre, :tipo,
                    ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)
                )
                """
            ),
            {
                "id": zona_id,
                "nombre": nombre,
                "tipo": tipo,
                "geojson": poligono.model_dump_json(),
            },
        )
        self.session.commit()
        zona = self.obtener(zona_id)
        if zona is None:
            raise RuntimeError("La zona creada no pudo recuperarse de la base de datos.")
        return zona

    def reemplazar(
        self,
        zona_id: str,
        nombre: str,
        tipo: TipoZona,
        poligono: GeoJsonPolygon,
    ) -> Zona | None:
        result = self.session.execute(
            text(
                """
                UPDATE zonas
                SET nombre = :nombre, tipo = :tipo,
                    poligono = ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326)
                WHERE id = :id
                """
            ),
            {
                "id": zona_id,
                "nombre": nombre,
                "tipo": tipo,
                "geojson": poligono.model_dump_json(),
            },
        )
        if not result.rowcount:
            self.session.rollback()
            return None
        self.session.commit()
        return self.obtener(zona_id)

    def eliminar(self, zona_id: str) -> bool:
        result = self.session.execute(
            text("DELETE FROM zonas WHERE id = :id"),
            {"id": zona_id},
        )
        if not result.rowcount:
            self.session.rollback()
            return False
        self.session.commit()
        return True

    def verificar(self, lat: float, lng: float) -> dict[str, Any]:
        rows = self.session.execute(
            text(
                """
                SELECT id, nombre, tipo
                FROM zonas
                WHERE ST_Covers(
                    poligono,
                    ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)
                )
                ORDER BY id
                """
            ),
            {"lat": lat, "lng": lng},
        ).mappings()
        zonas = [ZonaResumen(**row) for row in rows]
        return {
            "permitida": not any(zona.tipo == "prohibida" for zona in zonas),
            "zonas": zonas,
        }
