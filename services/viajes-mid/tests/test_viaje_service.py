"""Pruebas de orquestación del MID con Cuentas, Flota y CRUD simulados."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from core.errors import IntegrationError
from services.viaje_service import ViajeService


ORIGEN = {"type": "Point", "coordinates": [-74.0721, 4.711]}


class CuentasFake:
    def __init__(
        self,
        billetera=None,
        error=None,
        eventos=None,
        liquidar_error=None,
        liquidacion=None,
        liquidaciones=None,
        crear_liquidacion_error=None,
    ):
        self.billetera = {"cedula": "u1", "saldo": 9000, "moneda": "COP"} if billetera is None else billetera
        self.error = error
        self.eventos = eventos if eventos is not None else []
        self.liquidar_error = liquidar_error
        self.liquidacion = {"total": 1350} if liquidacion is None else liquidacion
        self.liquidaciones = [] if liquidaciones is None else liquidaciones
        self.crear_liquidacion_error = crear_liquidacion_error
        self.liquidaciones_creadas = []

    def obtener_billetera(self, usuario_id):
        self.eventos.append(("cuentas", usuario_id))
        if self.error:
            raise self.error
        return self.billetera

    def listar_liquidaciones(self, usuario_id):
        self.eventos.append(("liquidaciones", usuario_id))
        return self.liquidaciones

    def crear_liquidacion(self, usuario_id, viaje_id):
        self.eventos.append(("liquidacion_crear", usuario_id, viaje_id))
        if self.crear_liquidacion_error:
            raise self.crear_liquidacion_error
        liquidacion = {
            "id": "liq-1",
            "cedula": usuario_id,
            "referencia": viaje_id,
            "estado": "pendiente",
        }
        self.liquidaciones_creadas.append(liquidacion)
        return liquidacion

    def liquidar(self, viaje_id):
        if self.liquidar_error:
            raise self.liquidar_error
        return self.liquidacion


class FlotaFake:
    def __init__(
        self,
        vehiculo=None,
        error_vehiculo=None,
        error_reserva=None,
        error_liberacion=None,
        eventos=None,
        barrera_lectura=None,
    ):
        self.vehiculo = {
            "id": "v1",
            "estado": "disponible",
            "bateriaPct": 80,
            "ubicacion": ORIGEN,
        } if vehiculo is None else dict(vehiculo)
        self.error_vehiculo = error_vehiculo
        self.error_reserva = error_reserva
        self.error_liberacion = error_liberacion
        self.eventos = eventos if eventos is not None else []
        self.barrera_lectura = barrera_lectura
        self.cambios = []
        self._lock = threading.Lock()

    def obtener_vehiculo(self, vehiculo_id):
        self.eventos.append(("flota_consultar", vehiculo_id))
        if self.barrera_lectura:
            self.barrera_lectura.wait(timeout=3)
        if self.error_vehiculo:
            raise self.error_vehiculo
        return dict(self.vehiculo)

    def cambiar_estado(self, vehiculo_id, estado, **kwargs):
        self.eventos.append(("flota_estado", vehiculo_id, estado))
        with self._lock:
            if estado == "en_viaje":
                if self.error_reserva:
                    raise self.error_reserva
                if self.vehiculo["estado"] != "disponible":
                    raise IntegrationError(
                        "conflicto",
                        "El vehículo ya no está disponible.",
                        status=409,
                    )
            elif self.error_liberacion:
                raise self.error_liberacion
            self.vehiculo["estado"] = estado
            self.cambios.append((vehiculo_id, estado))
        return {"estado": estado}


class ViajesFake:
    def __init__(self, error=None, eventos=None):
        self.error = error
        self.eventos = eventos if eventos is not None else []
        self.creados = []

    def crear_viaje(self, usuario_id, vehiculo_id, *, inicio_en, origen):
        self.eventos.append(("crud_crear", usuario_id, vehiculo_id))
        if self.error:
            raise self.error
        viaje = {
            "id": 42,
            "usuarioId": usuario_id,
            "vehiculoId": vehiculo_id,
            "estado": "iniciado",
            "inicioEn": inicio_en,
            "finEn": None,
            "origen": origen,
            "destino": None,
            "minutos": None,
            "zonaDestinoId": None,
        }
        self.creados.append(viaje)
        return viaje


def _service(cuentas=None, flota=None, viajes=None):
    cuentas = cuentas or CuentasFake()
    return ViajeService(
        cuentas=cuentas,
        cuentas_mid=cuentas,
        flota=flota or FlotaFake(),
        viajes=viajes or ViajesFake(),
    )


def test_iniciar_viaje_valida_reserva_y_persiste_en_orden():
    eventos = []
    cuentas = CuentasFake(eventos=eventos)
    flota = FlotaFake(eventos=eventos)
    viajes = ViajesFake(eventos=eventos)

    respuesta = _service(cuentas, flota, viajes).iniciar_viaje("u1", "v1")

    assert [evento[0] for evento in eventos] == [
        "cuentas",
        "liquidaciones",
        "flota_consultar",
        "flota_estado",
        "crud_crear",
        "liquidacion_crear",
    ]
    assert eventos[3] == ("flota_estado", "v1", "en_viaje")
    assert respuesta["viaje"]["estado"] == "iniciado"
    assert respuesta["viaje"]["origen"] == ORIGEN
    assert respuesta["vehiculo"] == {"id": "v1", "estado": "en_viaje"}
    assert flota.cambios == [("v1", "en_viaje")]
    assert len(viajes.creados) == 1
    assert cuentas.liquidaciones_creadas == [{
        "id": "liq-1",
        "cedula": "u1",
        "referencia": "42",
        "estado": "pendiente",
    }]


def test_saldo_minimo_exactamente_permite_iniciar():
    respuesta = _service(
        cuentas=CuentasFake(billetera={"saldo": 5000})
    ).iniciar_viaje("u1", "v1")
    assert respuesta["viaje"]["estado"] == "iniciado"


def test_billetera_de_cuentas_con_formato_real_y_campos_adicionales():
    billetera = {
        "cedula": "1000000002",
        "saldo": 50000,
        "moneda": "COP",
        "liquidacion_pendiente": False,
    }

    respuesta = _service(cuentas=CuentasFake(billetera=billetera)).iniciar_viaje(
        "1000000002",
        "v1",
    )

    assert respuesta["viaje"]["usuarioId"] == "1000000002"


def test_liquidacion_pendiente_bloquea_inicio_antes_de_consultar_flota():
    eventos = []
    cuentas = CuentasFake(
        eventos=eventos,
        liquidaciones=[{
            "id": "liq-1",
            "cedula": "u1",
            "referencia": "viaje-anterior",
            "estado": "pendiente",
        }],
    )
    flota = FlotaFake(eventos=eventos)
    viajes = ViajesFake(eventos=eventos)

    with pytest.raises(HTTPException) as exc:
        _service(cuentas, flota, viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 409
    assert exc.value.detail["codigo"] == "liquidacion_pendiente"
    assert [evento[0] for evento in eventos] == ["cuentas", "liquidaciones"]
    assert not flota.cambios
    assert not viajes.creados


def test_fallo_al_crear_liquidacion_se_expone_despues_de_persistir_viaje():
    cuentas = CuentasFake(
        crear_liquidacion_error=IntegrationError(
            "servicio_no_disponible",
            "Cuentas no disponible.",
            status=503,
        )
    )
    flota = FlotaFake()
    viajes = ViajesFake()

    with pytest.raises(HTTPException) as exc:
        _service(cuentas, flota, viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "liquidacion_no_creada"
    assert exc.value.detail["detalle"]["viajeId"] == "42"
    assert viajes.creados[0]["estado"] == "iniciado"
    assert flota.vehiculo["estado"] == "en_viaje"

def test_saldo_insuficiente_no_consulta_flota_ni_persiste():
    eventos = []
    flota = FlotaFake(eventos=eventos)
    viajes = ViajesFake(eventos=eventos)
    service = _service(CuentasFake(billetera={"saldo": 4999}, eventos=eventos), flota, viajes)

    with pytest.raises(HTTPException) as exc:
        service.iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 409
    assert exc.value.detail["codigo"] == "saldo_insuficiente"
    assert eventos == [("cuentas", "u1"), ("liquidaciones", "u1")]
    assert not flota.cambios
    assert not viajes.creados


def test_respuesta_de_billetera_sin_saldo_devuelve_503():
    with pytest.raises(HTTPException) as exc:
        _service(cuentas=CuentasFake(billetera={"cedula": "u1"})).iniciar_viaje(
            "u1",
            "v1",
        )

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "respuesta_dependencia_invalida"


def test_usuario_inexistente_devuelve_404_y_no_consulta_flota():
    eventos = []
    cuentas = CuentasFake(
        error=IntegrationError("no_encontrado", "No existe.", status=404),
        eventos=eventos,
    )
    flota = FlotaFake(eventos=eventos)

    with pytest.raises(HTTPException) as exc:
        _service(cuentas, flota, ViajesFake(eventos=eventos)).iniciar_viaje("u404", "v1")

    assert exc.value.status_code == 404
    assert exc.value.detail["codigo"] == "usuario_no_encontrado"
    assert eventos == [("cuentas", "u404")]


def test_error_de_cuentas_se_traduce_a_503():
    cuentas = CuentasFake(
        error=IntegrationError("error_red", "No conecta.", status=502)
    )

    with pytest.raises(HTTPException) as exc:
        _service(cuentas=cuentas).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "servicio_no_disponible"


def test_vehiculo_inexistente_devuelve_404_sin_reservar():
    flota = FlotaFake(
        error_vehiculo=IntegrationError("no_encontrado", "No existe.", status=404)
    )
    viajes = ViajesFake()

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v404")

    assert exc.value.status_code == 404
    assert exc.value.detail["codigo"] == "vehiculo_no_encontrado"
    assert not flota.cambios
    assert not viajes.creados


def test_vehiculo_no_disponible_no_se_reserva_ni_persiste():
    flota = FlotaFake(vehiculo={**FlotaFake().vehiculo, "estado": "mantenimiento"})
    viajes = ViajesFake()

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 409
    assert exc.value.detail["codigo"] == "vehiculo_no_disponible"
    assert not flota.cambios
    assert not viajes.creados


def test_bateria_menor_al_minimo_no_reserva_ni_persiste():
    flota = FlotaFake(vehiculo={**FlotaFake().vehiculo, "bateriaPct": 14})
    viajes = ViajesFake()

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 409
    assert exc.value.detail["codigo"] == "bateria_insuficiente"
    assert not flota.cambios
    assert not viajes.creados


def test_bateria_exactamente_en_el_minimo_permita_el_inicio():
    flota = FlotaFake(vehiculo={**FlotaFake().vehiculo, "bateriaPct": 15})
    respuesta = _service(flota=flota).iniciar_viaje("u1", "v1")
    assert respuesta["vehiculo"]["estado"] == "en_viaje"
    assert flota.cambios == [("v1", "en_viaje")]


def test_fallo_de_flota_devuelve_503_y_no_persiste():
    flota = FlotaFake(
        error_vehiculo=IntegrationError("servicio_no_disponible", "Flota caída.", status=503)
    )
    viajes = ViajesFake()

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "servicio_no_disponible"
    assert not viajes.creados
    assert not flota.cambios


def test_fallo_al_reservar_devuelve_503_y_no_persiste():
    flota = FlotaFake(
        error_reserva=IntegrationError("flota_caida", "No conecta.", status=503)
    )
    viajes = ViajesFake()

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "servicio_no_disponible"
    assert not viajes.creados


def test_respuesta_invalida_de_flota_falla_como_503_antes_de_reservar():
    flota = FlotaFake(vehiculo={"estado": "disponible", "bateriaPct": 80})

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "respuesta_dependencia_invalida"
    assert not flota.cambios


def test_reserva_en_conflicto_concurrente_devuelve_409_y_no_persiste():
    barrera = threading.Barrier(2)
    eventos = []
    cuentas = CuentasFake(eventos=eventos)
    flota = FlotaFake(eventos=eventos, barrera_lectura=barrera)
    viajes = ViajesFake(eventos=eventos)
    service = _service(cuentas, flota, viajes)

    def iniciar():
        try:
            return service.iniciar_viaje("u1", "v1")
        except HTTPException as error:
            return error

    with ThreadPoolExecutor(max_workers=2) as executor:
        resultados = list(executor.map(lambda _: iniciar(), range(2)))

    exitos = [resultado for resultado in resultados if not isinstance(resultado, HTTPException)]
    errores = [resultado for resultado in resultados if isinstance(resultado, HTTPException)]
    assert len(exitos) == 1
    assert len(errores) == 1
    assert errores[0].status_code == 409
    assert errores[0].detail["codigo"] == "vehiculo_no_disponible"
    assert len(viajes.creados) == 1
    assert flota.vehiculo["estado"] == "en_viaje"


def test_fallo_de_persistencia_compensa_liberando_el_vehiculo():
    flota = FlotaFake()
    viajes = ViajesFake(
        error=IntegrationError("servicio_no_disponible", "CRUD caído.", status=503)
    )

    with pytest.raises(HTTPException) as exc:
        _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v1")

    assert exc.value.status_code == 503
    assert exc.value.detail["codigo"] == "servicio_no_disponible"
    assert flota.cambios == [("v1", "en_viaje"), ("v1", "disponible")]
    assert flota.vehiculo["estado"] == "disponible"


def test_fallo_de_compensacion_registra_incidencia(caplog):
    flota = FlotaFake(
        error_liberacion=IntegrationError("flota_caida", "No conecta.", status=503)
    )
    viajes = ViajesFake(
        error=IntegrationError("crud_caido", "No conecta.", status=503)
    )

    with caplog.at_level(logging.ERROR):
        with pytest.raises(HTTPException):
            _service(flota=flota, viajes=viajes).iniciar_viaje("u1", "v1")

    assert "INCIDENCIA" in caplog.text
    assert "no se pudo liberar" in caplog.text
    assert flota.vehiculo["estado"] == "en_viaje"


# Nota (Issue #8): las pruebas de finalización que había aquí (placeholder que
# solo liquidaba) se reemplazaron por la orquestación completa en
# test_finalizar_viaje_service.py, que cubre persistencia del cierre, zona,
# localidad, batería y fallos parciales.
