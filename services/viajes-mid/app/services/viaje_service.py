"""Orquestación del inicio y finalización de viajes."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from math import isfinite
from numbers import Real
from typing import Any, Callable, Optional

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

from clients.gateway import (
    CuentasClient,
    FlotaClient,
    GatewayAuth,
    ViajesClient,
    crear_clientes,
)
from core.config import settings
from core.errors import IntegrationError
from schemas import GeoJsonPoint, ViajeResumen


logger = logging.getLogger(__name__)


class ViajeService:
    def __init__(
        self,
        cuentas: Optional[CuentasClient] = None,
        flota: Optional[FlotaClient] = None,
        viajes: Optional[ViajesClient] = None,
        client: Optional[httpx.Client] = None,
    ):
        self._http: Optional[httpx.Client] = None
        self._owns_http = False

        if cuentas is not None and flota is not None and viajes is not None:
            self.cuentas = cuentas
            self.flota = flota
            self.viajes = viajes
            return

        self._http, auth, cuentas_default, flota_default = crear_clientes(client)
        self._owns_http = client is None
        self.cuentas = cuentas or cuentas_default
        self.flota = flota or flota_default
        self.viajes = viajes or ViajesClient(self._http, auth)

    def close(self) -> None:
        if self._owns_http and self._http is not None:
            self._http.close()

    def iniciar_viaje(self, usuario_id: str, vehiculo_id: str) -> dict[str, Any]:
        billetera = self._consultar_dependencia(
            self.cuentas.obtener_billetera,
            usuario_id,
            codigo_404="usuario_no_encontrado",
            mensaje_404="El usuario no existe.",
        )
        self._validar_billetera(billetera, usuario_id)
        if billetera["saldo"] < settings.saldo_minimo:
            self._error(
                409,
                "saldo_insuficiente",
                "El saldo no alcanza el mínimo requerido para iniciar un viaje.",
            )

        vehiculo = self._consultar_dependencia(
            self.flota.obtener_vehiculo,
            vehiculo_id,
            codigo_404="vehiculo_no_encontrado",
            mensaje_404="El vehículo no existe.",
        )
        origen = self._validar_vehiculo(vehiculo, vehiculo_id)

        try:
            self.flota.cambiar_estado(vehiculo_id, "en_viaje")
        except IntegrationError as exc:
            if exc.status == 404:
                self._error(
                    404,
                    "vehiculo_no_encontrado",
                    "El vehículo no existe.",
                )
            if exc.status == 409:
                self._error(
                    409,
                    "vehiculo_no_disponible",
                    "Otro inicio de viaje reservó el vehículo.",
                )
            self._dependencia_no_disponible(exc)

        inicio_en = datetime.now(timezone.utc).isoformat()
        try:
            viaje_sin_validar = self.viajes.crear_viaje(
                usuario_id,
                vehiculo_id,
                inicio_en=inicio_en,
                origen=origen,
            )
            viaje = ViajeResumen.model_validate(viaje_sin_validar)
        except Exception as exc:
            self._compensar_reserva(vehiculo_id, exc)
            codigo = (
                exc.codigo
                if isinstance(exc, IntegrationError)
                else type(exc).__name__
            )
            logger.error(
                "Fallo al persistir viaje tras reservar vehículo.",
                extra={
                    "incidencia": "persistencia_viaje_fallida",
                    "vehiculo_id": vehiculo_id,
                    "codigo_fallo": codigo,
                },
            )
            if isinstance(exc, IntegrationError) and exc.status == 409:
                self._error(
                    409,
                    "viaje_activo",
                    "Ya existe un viaje activo para el vehículo.",
                )
            if isinstance(exc, IntegrationError) and (
                exc.status in {401, 403, 502, 503, 504} or exc.status >= 500
            ):
                self._dependencia_no_disponible(exc)
            self._error(
                500,
                "persistencia_viaje_fallida",
                "No se pudo persistir el viaje; se intentó liberar el vehículo.",
            )

        return {
            "viaje": viaje.model_dump(mode="json", by_alias=True),
            "vehiculo": {"id": vehiculo_id, "estado": "en_viaje"},
        }

    def finalizar_viaje(
        self,
        viaje_id: str,
        lat: float,
        lng: float,
    ) -> dict[str, Any]:
        liquidacion: dict = {}
        advertencia: Optional[str] = None
        try:
            liquidacion = self.cuentas.liquidar(viaje_id)
        except IntegrationError:
            advertencia = "liquidacion_pendiente"

        return {
            "viaje_id": viaje_id,
            "liquidacion": liquidacion,
            "advertencia": advertencia,
        }

    @staticmethod
    def _validar_billetera(
        billetera: dict[str, Any],
        usuario_id: str,
    ) -> None:
        if not isinstance(billetera, dict):
            ViajeService._respuesta_dependencia_invalida("Cuentas")

        saldo = billetera.get("saldo")
        if (
            isinstance(saldo, bool)
            or not isinstance(saldo, Real)
            or (
                isinstance(saldo, float)
                and not isfinite(saldo)
            )
        ):
            ViajeService._respuesta_dependencia_invalida("Cuentas")
        cedula = billetera.get("cedula")
        if cedula is not None and str(cedula) != usuario_id:
            ViajeService._respuesta_dependencia_invalida("Cuentas")

    @staticmethod
    def _validar_vehiculo(
        vehiculo: dict[str, Any],
        vehiculo_id: str,
    ) -> dict[str, Any]:
        if not isinstance(vehiculo, dict):
            ViajeService._respuesta_dependencia_invalida("Flota")

        if vehiculo.get("id") != vehiculo_id:
            ViajeService._respuesta_dependencia_invalida("Flota")

        estado = vehiculo.get("estado")
        bateria = vehiculo.get("bateriaPct")
        if (
            not isinstance(estado, str)
            or isinstance(bateria, bool)
            or not isinstance(bateria, Real)
            or (
                isinstance(bateria, float)
                and not isfinite(bateria)
            )
            or bateria < 0
            or bateria > 100
        ):
            ViajeService._respuesta_dependencia_invalida("Flota")

        if estado != "disponible":
            ViajeService._error(
                409,
                "vehiculo_no_disponible",
                "El vehículo no está disponible.",
            )
        if bateria < settings.bateria_minima:
            ViajeService._error(
                409,
                "bateria_insuficiente",
                "La batería del vehículo es inferior al mínimo requerido.",
            )

        ubicacion = vehiculo.get("ubicacion")
        coordenadas = (
            ubicacion.get("coordinates") if isinstance(ubicacion, dict) else None
        )
        if (
            not isinstance(ubicacion, dict)
            or ubicacion.get("type") != "Point"
            or not isinstance(coordenadas, (list, tuple))
            or len(coordenadas) != 2
            or any(
                isinstance(coordenada, bool)
                or not isinstance(coordenada, Real)
                or (
                    isinstance(coordenada, float)
                    and not isfinite(coordenada)
                )
                for coordenada in coordenadas
            )
            or not -180 <= coordenadas[0] <= 180
            or not -90 <= coordenadas[1] <= 90
        ):
            ViajeService._respuesta_dependencia_invalida("Flota")

        try:
            return GeoJsonPoint.model_validate(ubicacion).model_dump(mode="json")
        except ValidationError:
            ViajeService._respuesta_dependencia_invalida("Flota")

    def _consultar_dependencia(
        self,
        operacion: Callable[[str], dict[str, Any]],
        identificador: str,
        *,
        codigo_404: str,
        mensaje_404: str,
    ) -> dict[str, Any]:
        try:
            return operacion(identificador)
        except IntegrationError as exc:
            if exc.status == 404:
                self._error(404, codigo_404, mensaje_404)
            self._dependencia_no_disponible(exc)

    def _compensar_reserva(self, vehiculo_id: str, causa: Exception) -> None:
        try:
            self.flota.cambiar_estado(vehiculo_id, "disponible")
        except Exception as exc:
            codigo = (
                exc.codigo
                if isinstance(exc, IntegrationError)
                else type(exc).__name__
            )
            logger.error(
                "INCIDENCIA: no se pudo liberar el vehículo tras fallar "
                "la persistencia del viaje.",
                extra={
                    "incidencia": "compensacion_reserva_fallida",
                    "vehiculo_id": vehiculo_id,
                    "codigo_fallo_persistencia": (
                        causa.codigo
                        if isinstance(causa, IntegrationError)
                        else type(causa).__name__
                    ),
                    "codigo_fallo_compensacion": codigo,
                },
            )

    @staticmethod
    def _respuesta_dependencia_invalida(nombre: str) -> None:
        ViajeService._error(
            503,
            "respuesta_dependencia_invalida",
            f"La respuesta de {nombre} no cumple el contrato esperado.",
        )

    @staticmethod
    def _dependencia_no_disponible(exc: IntegrationError) -> None:
        raise HTTPException(
            status_code=503,
            detail={
                "codigo": "servicio_no_disponible",
                "mensaje": "No se pudo completar una operación con una dependencia.",
                "detalle": {"codigoRemoto": exc.codigo},
            },
        ) from exc

    @staticmethod
    def _error(status: int, codigo: str, mensaje: str) -> None:
        raise HTTPException(
            status_code=status,
            detail={"codigo": codigo, "mensaje": mensaje, "detalle": {}},
        )
