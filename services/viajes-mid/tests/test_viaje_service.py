"""Pruebas del servicio del MID usando adaptadores simulados (sin red).

Validan la orquestacion y, en particular, la degradacion de la liquidacion:
si Cuentas falla, el viaje queda finalizado con advertencia.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from core.errors import IntegrationError
from services.viaje_service import ViajeService


class CuentasFake:
    def __init__(self, billetera=None, liquidar_error=None, liquidacion=None):
        self._billetera = billetera or {"saldo": 9000}
        self._liquidar_error = liquidar_error
        self._liquidacion = liquidacion or {"total": 1350.0}

    def obtener_billetera(self, usuario_id):
        return self._billetera

    def liquidar(self, viaje_id):
        if self._liquidar_error:
            raise self._liquidar_error
        return self._liquidacion


class FlotaFake:
    def __init__(self, vehiculo=None):
        self._vehiculo = vehiculo or {"estado": "disponible", "bateriaPct": 80}
        self.cambios = []

    def obtener_vehiculo(self, vehiculo_id):
        return self._vehiculo

    def cambiar_estado(self, vehiculo_id, estado, **kw):
        self.cambios.append((vehiculo_id, estado))
        return {"estado": estado}


def _service(cuentas, flota):
    return ViajeService(cuentas=cuentas, flota=flota)


def test_iniciar_viaje_ok_reserva_vehiculo():
    flota = FlotaFake()
    svc = _service(CuentasFake(), flota)
    res = svc.iniciar_viaje("u1", "v1")
    assert res["estado"] == "iniciado"
    assert flota.cambios == [("v1", "en_viaje")]


def test_iniciar_viaje_saldo_insuficiente_409():
    svc = _service(CuentasFake(billetera={"saldo": 100}), FlotaFake())
    with pytest.raises(HTTPException) as exc:
        svc.iniciar_viaje("u1", "v1")
    assert exc.value.status_code == 409
    assert exc.value.detail["codigo"] == "saldo_insuficiente"


def test_iniciar_viaje_bateria_insuficiente_409():
    flota = FlotaFake(vehiculo={"estado": "disponible", "bateriaPct": 5})
    svc = _service(CuentasFake(), flota)
    with pytest.raises(HTTPException) as exc:
        svc.iniciar_viaje("u1", "v1")
    assert exc.value.detail["codigo"] == "bateria_insuficiente"
    # No se reservo el vehiculo.
    assert flota.cambios == []


def test_iniciar_viaje_propaga_status_del_adaptador():
    cuentas = CuentasFake()
    cuentas.obtener_billetera = lambda u: (_ for _ in ()).throw(
        IntegrationError("no_encontrado", "Usuario no existe", status=404)
    )
    svc = _service(cuentas, FlotaFake())
    with pytest.raises(HTTPException) as exc:
        svc.iniciar_viaje("u404", "v1")
    assert exc.value.status_code == 404
    assert exc.value.detail["codigo"] == "no_encontrado"


def test_finalizar_viaje_liquida_ok():
    svc = _service(CuentasFake(liquidacion={"total": 1350.0}), FlotaFake())
    res = svc.finalizar_viaje("via-1", 4.711, -74.072)
    assert res["liquidacion"] == {"total": 1350.0}
    assert res["advertencia"] is None


def test_finalizar_viaje_degrada_si_cuentas_falla():
    cuentas = CuentasFake(liquidar_error=IntegrationError("servicio_no_disponible", "x", status=503))
    svc = _service(cuentas, FlotaFake())
    res = svc.finalizar_viaje("via-1", 4.711, -74.072)
    # El viaje no se pierde: queda con advertencia de liquidacion pendiente.
    assert res["advertencia"] == "liquidacion_pendiente"
    assert res["liquidacion"] == {}
