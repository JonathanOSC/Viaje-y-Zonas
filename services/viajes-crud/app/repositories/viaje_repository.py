"""Acceso a datos PostgreSQL para la entidad Viaje."""

from datetime import datetime
from typing import Any

from geoalchemy2.elements import WKTElement
from sqlalchemy import JSON, func, insert, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models.viaje import Viaje

_CAMPOS_ORDEN = {
    "inicioEn": Viaje.inicio_en,
    "finEn": Viaje.fin_en,
    "id": Viaje.id,
    "minutos": Viaje.minutos,
}


def _columnas_viaje():
    return (
        Viaje.id,
        Viaje.usuario_id.label("usuarioId"),
        Viaje.vehiculo_id.label("vehiculoId"),
        Viaje.estado,
        Viaje.inicio_en.label("inicioEn"),
        Viaje.fin_en.label("finEn"),
        func.ST_AsGeoJSON(Viaje.origen).cast(JSON).label("origen"),
        func.ST_AsGeoJSON(Viaje.destino).cast(JSON).label("destino"),
        Viaje.minutos,
        Viaje.zona_destino_id.label("zonaDestinoId"),
        Viaje.observacion,
    )


class ViajeRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def listar(
        self,
        *,
        usuario_id: str | None,
        vehiculo_id: str | None,
        estado: str | None,
        desde: datetime | None,
        hasta: datetime | None,
        page: int,
        size: int,
        sort: str,
    ) -> dict[str, Any]:
        consulta = select(*_columnas_viaje())
        conteo = select(func.count()).select_from(Viaje)
        condiciones = []
        if usuario_id is not None:
            condiciones.append(Viaje.usuario_id == usuario_id)
        if vehiculo_id is not None:
            condiciones.append(Viaje.vehiculo_id == vehiculo_id)
        if estado is not None:
            condiciones.append(Viaje.estado == estado)
        if desde is not None:
            condiciones.append(Viaje.inicio_en >= desde)
        if hasta is not None:
            condiciones.append(Viaje.inicio_en <= hasta)
        if condiciones:
            consulta = consulta.where(*condiciones)
            conteo = conteo.where(*condiciones)

        campo, direccion = sort.split(",", maxsplit=1)
        columna = _CAMPOS_ORDEN[campo]
        orden = columna.asc() if direccion == "asc" else columna.desc()
        consulta = consulta.order_by(orden.nulls_last())
        if campo != "id":
            consulta = consulta.order_by(Viaje.id.desc())

        total = self.session.scalar(conteo) or 0
        viajes = self.session.execute(
            consulta.limit(size).offset(page * size)
        ).mappings().all()
        return {
            "content": [dict(viaje) for viaje in viajes],
            "pageNumber": page,
            "pageSize": size,
            "totalElements": total,
            "totalPages": (total + size - 1) // size,
        }

    def obtener(self, viaje_id: int) -> dict[str, Any] | None:
        viaje = self.session.execute(
            select(*_columnas_viaje()).where(Viaje.id == viaje_id)
        ).mappings().one_or_none()
        return dict(viaje) if viaje is not None else None

    def crear(
        self,
        *,
        usuario_id: str,
        vehiculo_id: str,
        inicio_en: datetime,
        origen_lng: float,
        origen_lat: float,
    ) -> dict[str, Any]:
        try:
            resultado = self.session.execute(
                insert(Viaje)
                .values(
                    usuario_id=usuario_id,
                    vehiculo_id=vehiculo_id,
                    estado="iniciado",
                    inicio_en=inicio_en,
                    origen=WKTElement(f"POINT({origen_lng} {origen_lat})", srid=4326),
                    fin_en=None,
                    destino=None,
                    minutos=None,
                    zona_destino_id=None,
                )
                .returning(Viaje.id)
            )
            viaje_id = resultado.scalar_one()
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            if constraint == "viajes_un_activo_por_vehiculo_uidx":
                raise ApiError(
                    409,
                    "vehiculo_no_disponible",
                    "El vehículo ya tiene un viaje iniciado.",
                    {"vehiculoId": vehiculo_id},
                ) from error
            raise ApiError(
                409,
                "conflicto_de_persistencia",
                "No fue posible registrar el viaje por un conflicto de datos.",
            ) from error
        except OperationalError as error:
            self.session.rollback()
            raise ApiError(
                503,
                "servicio_no_disponible",
                "La persistencia de viajes no está disponible.",
                {"database": "DOWN"},
            ) from error

        viaje = self.obtener(viaje_id)
        if viaje is None:
            raise ApiError(
                500,
                "error_interno",
                "El viaje se guardó, pero no pudo consultarse su representación.",
            )
        return viaje

    def actualizar_observacion(self, viaje_id: int, observacion: str) -> dict[str, Any] | None:
        resultado = self.session.execute(
            update(Viaje)
            .where(Viaje.id == viaje_id)
            .values(observacion=observacion)
        )
        if resultado.rowcount == 0:
            self.session.rollback()
            return None
        self.session.commit()
        return self.obtener(viaje_id)

    def finalizar(
        self,
        viaje_id: int,
        *,
        fin_en: datetime,
        destino_lng: float,
        destino_lat: float,
        minutos: int,
        zona_destino_id: str | None,
    ) -> dict[str, Any]:
        """Cierra un viaje con una transición atómica `iniciado -> finalizado`.

        El `WHERE ... AND estado = 'iniciado'` hace la operación idempotente
        frente a cierres concurrentes: solo la primera petición afecta filas.
        Distingue 404 (no existe) de 409 (no estaba iniciado) consultando el
        estado actual cuando el UPDATE no cambia nada.
        """
        try:
            resultado = self.session.execute(
                update(Viaje)
                .where(Viaje.id == viaje_id, Viaje.estado == "iniciado")
                .values(
                    estado="finalizado",
                    fin_en=fin_en,
                    destino=WKTElement(
                        f"POINT({destino_lng} {destino_lat})", srid=4326
                    ),
                    minutos=minutos,
                    zona_destino_id=zona_destino_id,
                )
            )
        except OperationalError as error:
            self.session.rollback()
            raise ApiError(
                503,
                "servicio_no_disponible",
                "La persistencia de viajes no está disponible.",
                {"database": "DOWN"},
            ) from error

        if resultado.rowcount == 0:
            # No se actualizó: o no existe, o no estaba 'iniciado'.
            self.session.rollback()
            actual = self.obtener(viaje_id)
            if actual is None:
                raise ApiError(
                    404,
                    "viaje_no_encontrado",
                    "No existe un viaje con el identificador indicado.",
                    {"id": viaje_id},
                )
            raise ApiError(
                409,
                "viaje_no_finalizable",
                "El viaje no está en estado 'iniciado'.",
                {"id": viaje_id, "estadoActual": actual["estado"]},
            )

        self.session.commit()
        return self.obtener(viaje_id)
