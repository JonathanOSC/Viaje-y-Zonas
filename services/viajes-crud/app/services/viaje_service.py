"""Reglas de aplicación para las consultas y operaciones CRUD de viajes."""

from datetime import datetime
from typing import Any

from app.core.errors import ApiError
from app.repositories.viaje_repository import ViajeRepository
from app.schemas.viaje import ActualizarViaje, CrearViaje


class ViajeService:
    def __init__(self, repository: ViajeRepository) -> None:
        self.repository = repository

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
        for campo, fecha in (("desde", desde), ("hasta", hasta)):
            if fecha is not None and (fecha.tzinfo is None or fecha.utcoffset() is None):
                raise ApiError(
                    400,
                    "parametros_invalidos",
                    f"{campo} debe incluir zona horaria.",
                    {campo: "Debe ser RFC 3339."},
                )
        if desde is not None and hasta is not None and desde > hasta:
            raise ApiError(
                400,
                "parametros_invalidos",
                "desde debe ser menor o igual que hasta.",
                {"desde": "Debe ser menor o igual que hasta."},
            )
        return self.repository.listar(
            usuario_id=usuario_id,
            vehiculo_id=vehiculo_id,
            estado=estado,
            desde=desde,
            hasta=hasta,
            page=page,
            size=size,
            sort=sort,
        )

    def obtener(self, viaje_id: int) -> dict[str, Any]:
        viaje = self.repository.obtener(viaje_id)
        if viaje is None:
            raise ApiError(
                404,
                "viaje_no_encontrado",
                "No existe un viaje con el identificador indicado.",
                {"id": viaje_id},
            )
        return viaje

    def crear(self, datos: CrearViaje) -> dict[str, Any]:
        longitud, latitud = datos.origen.coordinates
        return self.repository.crear(
            usuario_id=datos.usuario_id,
            vehiculo_id=datos.vehiculo_id,
            inicio_en=datos.inicio_en,
            origen_lng=longitud,
            origen_lat=latitud,
        )

    def actualizar(self, viaje_id: int, datos: ActualizarViaje) -> dict[str, Any]:
        """Despacha según el modo del cuerpo: finalización u observación."""
        if datos.estado == "finalizado":
            longitud, latitud = datos.destino.coordinates
            return self.repository.finalizar(
                viaje_id,
                fin_en=datos.fin_en,
                destino_lng=longitud,
                destino_lat=latitud,
                minutos=datos.minutos,
                zona_destino_id=datos.zona_destino_id,
            )

        viaje = self.repository.actualizar_observacion(viaje_id, datos.observacion)
        if viaje is None:
            raise ApiError(
                404,
                "viaje_no_encontrado",
                "No existe un viaje con el identificador indicado.",
                {"id": viaje_id},
            )
        return viaje
