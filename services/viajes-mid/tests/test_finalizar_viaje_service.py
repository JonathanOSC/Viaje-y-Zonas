"""Pruebas de la orquestación de finalización de viaje (Issue #8).

Sin red: Cuentas, Flota y el CRUD de viajes se simulan con dobles. Cubren los
escenarios que exige el contrato: viaje inexistente (404), estado inválido y
doble finalización (409), destino fuera de Bogotá, zona prohibida (multa),
y fallos parciales de Flota y Cuentas tras persistir el cierre.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from core.errors import IntegrationError
from services.viaje_service import ViajeService

# Punto de destino de prueba (dentro de Bogotá, zona de recargo de la semilla).
LAT, LNG = 4.711, -74.0702
INICIO = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()


class CuentasFake:
    def __init__(self, liquidar_error=None, liquidacion=None):
        self.liquidar_error = liquidar_error
        self.liquidacion = {
            "viajeId": "42",
            "tarifaBase": 3000,
            "recargo": 1000,
            "descuento": 500,
            "total": 3500,
            "saldoRestante": 6500,
        } if liquidacion is None else liquidacion
        self.liquidado = []

    def obtener_billetera(self, usuario_id):  # no se usa al finalizar
        return {"cedula": usuario_id, "saldo": 9000}

    def liquidar(self, viaje_id):
        self.liquidado.append(viaje_id)
        if self.liquidar_error:
            raise self.liquidar_error
        return self.liquidacion


class FlotaFake:
    def __init__(self, dentro_de_bogota=True, localidad_error=None, liberacion_error=None):
        self.dentro_de_bogota = dentro_de_bogota
        self.localidad_error = localidad_error
        self.liberacion_error = liberacion_error
        self.liberaciones = []

    def verificar_localidad(self, lat, lng):
        if self.localidad_error:
            raise self.localidad_error
        return {
            "dentroDeBogota": self.dentro_de_bogota,
            "localidad": {"codigo": "11", "nombre": "Suba"} if self.dentro_de_bogota else None,
        }

    def cambiar_estado(self, vehiculo_id, estado, **kwargs):
        if self.liberacion_error:
            raise self.liberacion_error
        self.liberaciones.append((vehiculo_id, estado, kwargs))
        return {"estado": estado}


class ViajesFake:
    def __init__(
        self,
        viaje=None,
        obtener_error=None,
        finalizar_error=None,
        zonas=None,
        zona_error=None,
    ):
        self.viaje = viaje if viaje is not None else {
            "id": 42,
            "usuarioId": "u1",
            "vehiculoId": "v1",
            "estado": "iniciado",
            "inicioEn": INICIO,
            "bateriaPct": 80,
            "origen": {"type": "Point", "coordinates": [LNG, LAT]},
        }
        self.obtener_error = obtener_error
        self.finalizar_error = finalizar_error
        self.zonas = zonas if zonas is not None else []
        self.zona_error = zona_error
        self.finalizados = []

    def obtener_viaje(self, viaje_id):
        if self.obtener_error:
            raise self.obtener_error
        return dict(self.viaje)

    def finalizar_viaje(self, viaje_id, *, fin_en, destino, minutos, zona_destino_id=None):
        if self.finalizar_error:
            raise self.finalizar_error
        self.finalizados.append((viaje_id, minutos, zona_destino_id))
        return {
            **self.viaje,
            "estado": "finalizado",
            "finEn": fin_en,
            "destino": destino,
            "minutos": minutos,
            "zonaDestinoId": zona_destino_id,
        }

    def verificar_zona(self, lat, lng):
        if self.zona_error:
            raise self.zona_error
        return {"permitida": not any(z["tipo"] == "prohibida" for z in self.zonas), "zonas": self.zonas}


def _service(cuentas=None, flota=None, viajes=None):
    cuentas = cuentas or CuentasFake()
    return ViajeService(
        cuentas=cuentas,
        cuentas_mid=cuentas,
        flota=flota or FlotaFake(),
        viajes=viajes or ViajesFake(),
    )


# --------------------------------------------------------------------------
# Camino feliz
# --------------------------------------------------------------------------

def test_finalizar_ok_persiste_libera_y_liquida():
    cuentas = CuentasFake()
    flota = FlotaFake()
    viajes = ViajesFake()
    res = _service(cuentas, flota, viajes).finalizar_viaje("42", LAT, LNG)

    assert res["viaje"]["estado"] == "finalizado"
    assert res["minutos"] >= 1
    assert res["flota"]["actualizacion"] == "confirmada"
    assert res["liquidacion"]["estado"] == "liquidada"
    assert res["advertencias"] == []
    # Persistió el cierre, liberó el vehículo y liquidó.
    assert viajes.finalizados and viajes.finalizados[0][0] == "42"
    assert flota.liberaciones and flota.liberaciones[0][1] == "disponible"
    assert cuentas.liquidado == ["42"]


def test_minutos_descarta_segundos_sobrantes():
    viaje = {
        "id": 1, "usuarioId": "u1", "vehiculoId": "v1", "estado": "iniciado",
        "inicioEn": (datetime.now(timezone.utc) - timedelta(seconds=61)).isoformat(),
        "bateriaPct": 50, "origen": {"type": "Point", "coordinates": [LNG, LAT]},
    }
    res = _service(viajes=ViajesFake(viaje=viaje)).finalizar_viaje("1", LAT, LNG)
    assert res["minutos"] == 1  # 61s -> 1 minuto


# --------------------------------------------------------------------------
# Validaciones de estado
# --------------------------------------------------------------------------

def test_viaje_inexistente_da_404():
    viajes = ViajesFake(obtener_error=IntegrationError("no_encontrado", "no existe", status=404))
    with pytest.raises(HTTPException) as exc:
        _service(viajes=viajes).finalizar_viaje("999", LAT, LNG)
    assert exc.value.status_code == 404
    assert exc.value.detail["codigo"] == "viaje_no_encontrado"


def test_viaje_ya_finalizado_da_409_sin_persistir():
    viaje = {
        "id": 1, "usuarioId": "u1", "vehiculoId": "v1", "estado": "finalizado",
        "inicioEn": INICIO, "bateriaPct": 50, "origen": {"type": "Point", "coordinates": [LNG, LAT]},
    }
    viajes = ViajesFake(viaje=viaje)
    with pytest.raises(HTTPException) as exc:
        _service(viajes=viajes).finalizar_viaje("1", LAT, LNG)
    assert exc.value.status_code == 409
    assert viajes.finalizados == []  # no intentó persistir


def test_doble_finalizacion_concurrente_da_409_en_persistencia():
    # El CRUD responde 409 en la transición atómica (otro cierre ganó).
    viajes = ViajesFake(finalizar_error=IntegrationError("conflicto", "ya finalizado", status=409))
    with pytest.raises(HTTPException) as exc:
        _service(viajes=viajes).finalizar_viaje("42", LAT, LNG)
    assert exc.value.status_code == 409
    assert exc.value.detail["codigo"] == "viaje_no_finalizable"


# --------------------------------------------------------------------------
# Zona y localidad
# --------------------------------------------------------------------------

def test_zona_prohibida_marca_multa_pero_finaliza():
    viajes = ViajesFake(zonas=[{"id": "z-proh", "nombre": "Centro", "tipo": "prohibida"}])
    res = _service(viajes=viajes).finalizar_viaje("42", LAT, LNG)
    assert res["multa"] is True
    assert res["viaje"]["estado"] == "finalizado"  # no bloquea


def test_zona_recargo_registra_zona_destino():
    viajes = ViajesFake(zonas=[{"id": "z-recargo", "nombre": "Oriente", "tipo": "recargo"}])
    res = _service(viajes=viajes).finalizar_viaje("42", LAT, LNG)
    assert res["multa"] is False
    assert viajes.finalizados[0][2] == "z-recargo"  # zona_destino_id persistido


def test_destino_fuera_de_bogota_advierte_y_libera_sin_ubicacion():
    flota = FlotaFake(dentro_de_bogota=False)
    res = _service(flota=flota, viajes=ViajesFake()).finalizar_viaje("42", LAT, LNG)
    assert "destino_fuera_de_cobertura" in res["advertencias"]
    # Liberó el vehículo SIN ubicación (el CRUD de Flota rechaza fuera de Bogotá).
    _, estado, kwargs = flota.liberaciones[0]
    assert estado == "disponible"
    assert "ubicacion" not in kwargs


# --------------------------------------------------------------------------
# Fallos parciales (después de persistir el cierre, no se revierte)
# --------------------------------------------------------------------------

def test_liberacion_vehiculo_falla_no_revierte_y_advierte():
    flota = FlotaFake(liberacion_error=IntegrationError("servicio_no_disponible", "x", status=503))
    viajes = ViajesFake()
    res = _service(flota=flota, viajes=viajes).finalizar_viaje("42", LAT, LNG)
    assert res["viaje"]["estado"] == "finalizado"  # el viaje NO se revierte
    assert res["flota"]["actualizacion"] == "pendiente"
    assert "liberacion_vehiculo_pendiente" in res["advertencias"]


def test_liberacion_vehiculo_rechazada_se_distingue_de_un_fallo_temporal():
    flota = FlotaFake(
        liberacion_error=IntegrationError(
            "transicion_invalida",
            "El estado actual no permite liberar.",
            status=409,
        )
    )
    res = _service(flota=flota, viajes=ViajesFake()).finalizar_viaje("42", LAT, LNG)
    assert res["flota"]["actualizacion"] == "rechazada"
    assert "liberacion_vehiculo_rechazada" in res["advertencias"]
    assert "liberacion_vehiculo_pendiente" not in res["advertencias"]


def test_cuentas_caida_deja_liquidacion_pendiente():
    cuentas = CuentasFake(liquidar_error=IntegrationError("servicio_no_disponible", "x", status=503))
    res = _service(cuentas=cuentas, viajes=ViajesFake()).finalizar_viaje("42", LAT, LNG)
    assert res["liquidacion"]["estado"] == "pendiente"
    assert "liquidacion_pendiente" in res["advertencias"]
    assert res["viaje"]["estado"] == "finalizado"  # el viaje queda cerrado


def test_cuentas_rechaza_liquidacion_y_no_la_marca_pendiente():
    cuentas = CuentasFake(
        liquidar_error=IntegrationError(
            "conflicto",
            "El saldo no alcanza.",
            status=409,
            detalle={"codigo_remoto": "saldo_insuficiente"},
        )
    )
    res = _service(cuentas=cuentas, viajes=ViajesFake()).finalizar_viaje("42", LAT, LNG)
    assert res["liquidacion"]["estado"] == "pendiente"
    assert res["liquidacion"]["desglose"] is None
    assert "liquidacion_pendiente" in res["advertencias"]
    assert "liquidacion_rechazada" not in res["advertencias"]


def test_flota_localidad_caida_no_bloquea_cierre():
    flota = FlotaFake(localidad_error=IntegrationError("servicio_no_disponible", "x", status=503))
    res = _service(flota=flota, viajes=ViajesFake()).finalizar_viaje("42", LAT, LNG)
    assert "localidad_no_verificada" in res["advertencias"]
    assert res["viaje"]["estado"] == "finalizado"


def test_zona_no_verificable_no_bloquea_cierre():
    viajes = ViajesFake(zona_error=IntegrationError("servicio_no_disponible", "x", status=503))
    res = _service(viajes=viajes).finalizar_viaje("42", LAT, LNG)
    assert "zona_no_verificada" in res["advertencias"]
    assert res["viaje"]["estado"] == "finalizado"


def test_bateria_estimada_se_acota_y_es_entero():
    viaje = {
        "id": 1, "usuarioId": "u1", "vehiculoId": "v1", "estado": "iniciado",
        "inicioEn": (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),
        "bateriaPct": 3, "origen": {"type": "Point", "coordinates": [LNG, LAT]},
    }
    flota = FlotaFake()
    _service(flota=flota, viajes=ViajesFake(viaje=viaje)).finalizar_viaje("1", LAT, LNG)
    _, _, kwargs = flota.liberaciones[0]
    bateria = kwargs["bateria_pct"]
    assert isinstance(bateria, int)
    assert 0 <= bateria <= 100  # 3 - 10*0.5 = -2 -> acotado a 0


# --------------------------------------------------------------------------
# API de tercero (Nominatim): dirección legible del destino, sin bloquear.
# --------------------------------------------------------------------------

class _Resultado:
    def __init__(self, status, display_name=None, attribution=None):
        self.status, self.display_name, self.attribution = status, display_name, attribution


class GeocodificadorFake:
    def __init__(self, resultado=None, error=None):
        self.resultado, self.error, self.llamadas = resultado, error, []

    def reverse(self, lat, lon):
        self.llamadas.append((lat, lon))
        if self.error:
            raise self.error
        return self.resultado


def _service_con_geocodificador(geo):
    cuentas = CuentasFake()
    return ViajeService(
        cuentas=cuentas, cuentas_mid=cuentas, flota=FlotaFake(), viajes=ViajesFake(),
        geocodificador=geo,
    )


def test_finalizar_incluye_la_direccion_del_destino():
    geo = GeocodificadorFake(_Resultado("resolved", "Calle 145, Suba, Bogotá", "© OpenStreetMap"))
    resp = _service_con_geocodificador(geo).finalizar_viaje("42", LAT, LNG)

    assert resp["direccionDestino"] == {
        "estado": "resuelta",
        "direccion": "Calle 145, Suba, Bogotá",
        "atribucion": "© OpenStreetMap",
    }
    assert geo.llamadas == [(LAT, LNG)]
    assert "direccion_no_disponible" not in resp["advertencias"]


def test_si_nominatim_falla_el_viaje_igual_finaliza_y_se_advierte():
    geo = GeocodificadorFake(error=RuntimeError("caido"))
    resp = _service_con_geocodificador(geo).finalizar_viaje("42", LAT, LNG)

    assert resp["direccionDestino"]["estado"] == "degradada"
    assert "direccion_no_disponible" in resp["advertencias"]
    assert resp["liquidacion"]["estado"] == "liquidada"
