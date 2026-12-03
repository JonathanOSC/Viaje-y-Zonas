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
    CuentasMidClient,
    FlotaClient,
    ViajesClient,
    crear_clientes,
)
from core.config import settings
from core.errors import IntegrationError
from schemas import GeoJsonPoint, ViajeResumen


logger = logging.getLogger(__name__)

# API de tercero (Nominatim): una sola instancia por proceso para compartir la
# caché y el límite de una petición por segundo entre peticiones.
_geocodificador_compartido: Any = None

_ESTADOS_DIRECCION = {
    "resolved": "resuelta",
    "not_found": "no_encontrada",
    "degraded": "degradada",
}


def _geocodificador_por_defecto() -> Any:
    global _geocodificador_compartido
    if _geocodificador_compartido is None:
        try:
            from app.integrations.nominatim import NominatimAdapter

            _geocodificador_compartido = NominatimAdapter()
        except Exception as exc:  # configuración ausente: se sigue sin dirección
            logger.warning(
                "Nominatim no está configurado; se finaliza sin dirección legible.",
                extra={"tipo_error": type(exc).__name__},
            )
            return None
    return _geocodificador_compartido


class ViajeService:
    def __init__(
        self,
        cuentas: Optional[CuentasClient] = None,
        cuentas_mid: Optional[CuentasMidClient] = None,
        flota: Optional[FlotaClient] = None,
        viajes: Optional[ViajesClient] = None,
        client: Optional[httpx.Client] = None,
        geocodificador: Any = None,
    ):
        self._http: Optional[httpx.Client] = None
        self._owns_http = False
        # Con clientes inyectados (pruebas) solo se geocodifica si se inyecta uno.
        self.geocodificador = geocodificador

        if cuentas is not None and flota is not None and viajes is not None:
            if cuentas_mid is None:
                raise ValueError(
                    "Debe inyectarse cuentas_mid cuando se inyectan los otros clientes."
                )
            self.cuentas = cuentas
            self.cuentas_mid = cuentas_mid
            self.flota = flota
            self.viajes = viajes
            return

        self._http, auth, cuentas_default, flota_default = crear_clientes(client)
        self._owns_http = client is None
        self.cuentas = cuentas or cuentas_default
        self.cuentas_mid = cuentas_mid or CuentasMidClient(self._http, auth)
        self.flota = flota or flota_default
        self.viajes = viajes or ViajesClient(self._http, auth)
        if self.geocodificador is None:
            self.geocodificador = _geocodificador_por_defecto()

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
        self._validar_sin_liquidacion_pendiente(usuario_id)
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

        try:
            liquidacion = self.cuentas.crear_liquidacion(
                usuario_id,
                str(viaje.id),
            )
        except IntegrationError as exc:
            logger.error(
                "El viaje se persistió, pero no se pudo crear su liquidación pendiente.",
                extra={
                    "incidencia": "liquidacion_inicio_no_creada",
                    "viaje_id": viaje.id,
                    "codigo": exc.codigo,
                },
            )
            self._error(
                503,
                "liquidacion_no_creada",
                "El viaje se registró, pero no se pudo crear su liquidación pendiente.",
                detalle={"viajeId": str(viaje.id)},
            )
        self._validar_liquidacion_creada(
            liquidacion,
            usuario_id=usuario_id,
            viaje_id=str(viaje.id),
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
        """Orquesta el cierre de un viaje (contrato del Issue #8).

        Secuencia: consultar viaje -> verificar localidad (Flota) y zona propia ->
        calcular minutos y batería -> persistir el cierre en el CRUD (atómico) ->
        liberar el vehículo -> disparar la liquidación. Las fallas que ocurren
        DESPUÉS de persistir el cierre no revierten el viaje: se reportan como
        advertencias (liberación o liquidación pendientes).
        """
        advertencias: list[str] = []

        # 1. Consultar el viaje y validar que esté 'iniciado'.
        viaje = self._consultar_dependencia(
            self.viajes.obtener_viaje,
            viaje_id,
            codigo_404="viaje_no_encontrado",
            mensaje_404="El viaje no existe.",
        )
        estado = viaje.get("estado")
        if estado != "iniciado":
            self._error(
                409,
                "viaje_no_finalizable",
                "El viaje no está en estado 'iniciado'.",
            )
        vehiculo_id = viaje.get("vehiculoId") or viaje.get("vehiculo_id")
        inicio_en = self._parsear_fecha(viaje.get("inicioEn") or viaje.get("inicio_en"))

        # 2. Verificar localidad en Flota (fuera de Bogotá no bloquea el cierre).
        dentro_de_bogota = True
        try:
            localidad = self.flota.verificar_localidad(lat, lng)
            dentro_de_bogota = bool(localidad.get("dentroDeBogota", True))
        except IntegrationError as exc:
            # Si Flota no responde para verificar localidad, no bloqueamos el cierre;
            # lo tratamos como ubicación no confirmada.
            logger.warning(
                "No se pudo verificar la localidad en Flota.",
                extra={"incidencia": "localidad_no_verificada", "codigo": exc.codigo},
            )
            advertencias.append("localidad_no_verificada")
        if not dentro_de_bogota:
            advertencias.append("destino_fuera_de_cobertura")

        # 3. Verificar zona propia (multa si es prohibida; zona de destino si aplica).
        multa = False
        zona_destino_id: Optional[str] = None
        try:
            verificacion = self.viajes.verificar_zona(lat, lng)
            zonas = verificacion.get("zonas") or []
            if any(z.get("tipo") == "prohibida" for z in zonas):
                multa = True
            if zonas:
                # La zona de destino registrada es la primera que contiene el punto.
                zona_destino_id = zonas[0].get("id")
        except IntegrationError as exc:
            logger.warning(
                "No se pudo verificar la zona de destino.",
                extra={"incidencia": "zona_no_verificada", "codigo": exc.codigo},
            )
            advertencias.append("zona_no_verificada")

        # 4. Calcular minutos según la política acordada y batería estimada.
        minutos = self._calcular_minutos(inicio_en)
        bateria_estimada = self._bateria_estimada(viaje, vehiculo_id, minutos)

        # 5. Persistir el cierre en el CRUD (transición atómica iniciado -> finalizado).
        #    A partir de aquí, un fallo NO revierte el viaje: se reporta.
        fin_en = datetime.now(timezone.utc).isoformat()
        destino = {"type": "Point", "coordinates": [lng, lat]}
        viaje_finalizado = self._consultar_dependencia(
            lambda _: self.viajes.finalizar_viaje(
                viaje_id,
                fin_en=fin_en,
                destino=destino,
                minutos=minutos,
                zona_destino_id=zona_destino_id,
            ),
            viaje_id,
            codigo_404="viaje_no_encontrado",
            mensaje_404="El viaje no existe.",
            codigo_409="viaje_no_finalizable",
            mensaje_409="El viaje ya fue finalizado.",
        )

        # 6. Liberar el vehículo en Flota (fallo parcial -> advertencia, no revierte).
        flota_estado = "pendiente"
        flota_detalle: dict[str, Any] = {}
        if vehiculo_id:
            try:
                kwargs: dict[str, Any] = {"bateria_pct": bateria_estimada}
                # No enviar ubicación fuera de Bogotá: el CRUD de Flota la rechaza (400).
                if dentro_de_bogota:
                    kwargs["ubicacion"] = destino
                flota_detalle = self.flota.cambiar_estado(
                    vehiculo_id,
                    "disponible",
                    **kwargs,
                )
                if (
                    isinstance(flota_detalle, dict)
                    and flota_detalle.get("estado") == "disponible"
                ):
                    flota_estado = "confirmada"
                else:
                    flota_estado = "rechazada"
                    advertencias.append("respuesta_liberacion_vehiculo_invalida")
            except IntegrationError as exc:
                logger.error(
                    "No se pudo liberar el vehículo tras finalizar el viaje.",
                    extra={
                        "incidencia": "liberacion_vehiculo_pendiente",
                        "vehiculo_id": vehiculo_id,
                        "codigo": exc.codigo,
                    },
                )
                if exc.status in {400, 404, 409}:
                    flota_estado = "rechazada"
                    advertencias.append("liberacion_vehiculo_rechazada")
                    flota_detalle = {
                        "codigo": exc.codigo,
                        "mensaje": exc.mensaje,
                    }
                else:
                    flota_estado = "pendiente"
                    advertencias.append("liberacion_vehiculo_pendiente")
                    flota_detalle = {
                        "codigo": exc.codigo,
                        "mensaje": exc.mensaje,
                    }

        # 7. Disparar la liquidación en Cuentas (fallo parcial -> pendiente).
        liquidacion: dict[str, Any] = {}
        liquidacion_estado = "pendiente"
        try:
            liquidacion = self.cuentas_mid.liquidar(viaje_id)
            liquidacion_estado = "liquidada"
        except IntegrationError as exc:
            codigo_remoto = exc.detalle.get("codigo_remoto")
            if exc.status == 409 and codigo_remoto == "saldo_insuficiente":
                logger.warning(
                    "La liquidación permanece pendiente por saldo insuficiente.",
                    extra={
                        "incidencia": "liquidacion_pendiente",
                        "codigo": codigo_remoto,
                    },
                )
                liquidacion_estado = "pendiente"
                advertencias.append("liquidacion_pendiente")
                liquidacion = {
                    "codigo": codigo_remoto,
                    "mensaje": exc.mensaje,
                }
            elif exc.status in {400, 404, 409}:
                logger.error(
                    "Cuentas rechazó la liquidación tras finalizar el viaje.",
                    extra={"incidencia": "liquidacion_rechazada", "codigo": exc.codigo},
                )
                liquidacion_estado = "rechazada"
                advertencias.append("liquidacion_rechazada")
                liquidacion = {
                    "codigo": exc.codigo,
                    "mensaje": exc.mensaje,
                }
            else:
                logger.error(
                    "La liquidación quedó pendiente tras finalizar el viaje.",
                    extra={"incidencia": "liquidacion_pendiente", "codigo": exc.codigo},
                )
                liquidacion_estado = "pendiente"
                advertencias.append("liquidacion_pendiente")
                liquidacion = {
                    "codigo": exc.codigo,
                    "mensaje": exc.mensaje,
                }

        # 8. Dirección legible del destino (API de tercero, Nominatim). Nunca
        #    bloquea el cierre: si falla, se informa degradada.
        direccion_destino = self._direccion_destino(lat, lng)
        if direccion_destino is not None and direccion_destino["estado"] == "degradada":
            advertencias.append("direccion_no_disponible")

        # 9. Respuesta que diferencia viaje, actualización de Flota y liquidación.
        return {
            "direccionDestino": direccion_destino,
            "viaje": viaje_finalizado,
            "multa": multa,
            "minutos": minutos,
            "flota": {
                "vehiculoId": vehiculo_id,
                "actualizacion": flota_estado,
                "detalle": flota_detalle or None,
            },
            "liquidacion": {
                "estado": liquidacion_estado,
                "desglose": liquidacion if liquidacion_estado == "liquidada" else None,
                "detalle": liquidacion if liquidacion_estado != "liquidada" else None,
            },
            "advertencias": advertencias,
        }

    def _direccion_destino(self, lat: float, lng: float) -> Optional[dict[str, Any]]:
        if self.geocodificador is None:
            return None
        try:
            resultado = self.geocodificador.reverse(lat, lng)
        except Exception as exc:
            logger.warning(
                "No se pudo obtener la dirección del destino.",
                extra={"incidencia": "direccion_no_disponible", "tipo_error": type(exc).__name__},
            )
            return {"estado": "degradada", "direccion": None, "atribucion": None}
        return {
            "estado": _ESTADOS_DIRECCION.get(resultado.status, "degradada"),
            "direccion": resultado.display_name,
            "atribucion": resultado.attribution,
        }

    # ----------------------------------------------------------------------
    # Cálculos de negocio del cierre.
    # ----------------------------------------------------------------------

    @staticmethod
    def _parsear_fecha(valor: Any) -> datetime:
        if isinstance(valor, datetime):
            dt = valor
        elif isinstance(valor, str):
            try:
                dt = datetime.fromisoformat(valor.replace("Z", "+00:00"))
            except ValueError:
                ViajeService._respuesta_dependencia_invalida("CRUD de viajes")
        else:
            ViajeService._respuesta_dependencia_invalida("CRUD de viajes")
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

    @staticmethod
    def _calcular_minutos(inicio_en: datetime) -> int:
        """Minutos transcurridos según la regla común: descarta segundos sobrantes."""
        ahora = datetime.now(timezone.utc)
        segundos = (ahora - inicio_en).total_seconds()
        if segundos <= 0:
            return 0
        return int(segundos // 60)

    @staticmethod
    def _bateria_estimada(
        viaje: dict[str, Any],
        vehiculo_id: Optional[str],
        minutos: int,
    ) -> int:
        """bateria_final = bateria_inicial - minutos * consumo, acotada a [0, 100].

        Si no se conoce la batería inicial del viaje, se asume el consumo sobre 100
        como estimación conservadora. Devuelve un entero (lo que Flota espera).
        """
        inicial = viaje.get("bateriaPct")
        if not isinstance(inicial, Real) or isinstance(inicial, bool):
            inicial = 100.0
        estimada = float(inicial) - minutos * settings.consumo_bateria_por_minuto
        estimada = max(0.0, min(100.0, estimada))
        return int(estimada)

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

    def _validar_sin_liquidacion_pendiente(self, usuario_id: str) -> None:
        try:
            liquidaciones = self.cuentas.listar_liquidaciones(usuario_id)
        except IntegrationError as exc:
            if exc.status == 404:
                self._error(404, "usuario_no_encontrado", "El usuario no existe.")
            self._dependencia_no_disponible(exc)

        if not isinstance(liquidaciones, list):
            self._respuesta_dependencia_invalida("Cuentas")

        for liquidacion in liquidaciones:
            if not isinstance(liquidacion, dict):
                self._respuesta_dependencia_invalida("Cuentas")
            estado = liquidacion.get("estado")
            if not isinstance(estado, str) or estado.casefold() not in {
                "pendiente",
                "realizada",
            }:
                self._respuesta_dependencia_invalida("Cuentas")
            if estado.casefold() == "pendiente":
                self._error(
                    409,
                    "liquidacion_pendiente",
                    "No se puede iniciar un viaje mientras exista una liquidación pendiente.",
                )

    @staticmethod
    def _validar_liquidacion_creada(
        liquidacion: Any,
        *,
        usuario_id: str,
        viaje_id: str,
    ) -> None:
        if (
            not isinstance(liquidacion, dict)
            or str(liquidacion.get("referencia", "")) != viaje_id
            or str(liquidacion.get("estado", "")).casefold() != "pendiente"
            or (
                liquidacion.get("cedula") is not None
                and str(liquidacion["cedula"]) != usuario_id
            )
        ):
            logger.error(
                "La respuesta de creación de liquidación no confirma su vínculo con el viaje.",
                extra={
                    "incidencia": "respuesta_liquidacion_invalida",
                    "viaje_id": viaje_id,
                },
            )
            ViajeService._error(
                503,
                "respuesta_dependencia_invalida",
                "Cuentas no confirmó la liquidación pendiente asociada al viaje.",
                detalle={"viajeId": viaje_id},
            )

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
        codigo_409: Optional[str] = None,
        mensaje_409: Optional[str] = None,
    ) -> dict[str, Any]:
        try:
            return operacion(identificador)
        except IntegrationError as exc:
            if exc.status == 404:
                self._error(404, codigo_404, mensaje_404)
            if exc.status == 409 and codigo_409 is not None:
                self._error(409, codigo_409, mensaje_409 or "Conflicto.")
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
        status_code = 504 if exc.status == 504 else 503
        raise HTTPException(
            status_code=status_code,
            detail={
                "codigo": (
                    "tiempo_espera_dependencia"
                    if status_code == 504
                    else "servicio_no_disponible"
                ),
                "mensaje": (
                    "Una dependencia no respondió a tiempo."
                    if status_code == 504
                    else "No se pudo completar una operación con una dependencia."
                ),
                "detalle": {"codigoRemoto": exc.codigo},
            },
        ) from exc

    @staticmethod
    def _error(
        status: int,
        codigo: str,
        mensaje: str,
        *,
        detalle: Optional[dict[str, Any]] = None,
    ) -> None:
        raise HTTPException(
            status_code=status,
            detail={
                "codigo": codigo,
                "mensaje": mensaje,
                "detalle": detalle or {},
            },
        )
