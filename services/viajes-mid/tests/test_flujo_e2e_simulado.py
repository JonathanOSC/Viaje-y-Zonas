"""Flujo HTTP de viaje completo con Gateway y dependencias simulados.

Nominatim todavía no forma parte de la orquestación del viaje; su adaptador
aislado se valida en test_nominatim.py.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from api.routers.viajes import get_service
from clients.gateway import (
    CuentasClient,
    CuentasMidClient,
    FlotaClient,
    GatewayAuth,
    ViajesClient,
)
from main import app
import services.viaje_service as viaje_service_module
from services.viaje_service import ViajeService


USUARIO_ID = "usuario-e2e"
VEHICULO_ID = "vehiculo-e2e"
VIAJE_ID = 7001
LAT_DESTINO = 4.711
LNG_DESTINO = -74.0702


class GatewaySimulado:
    """Transport simulado para token, Cuentas, Flota y el CRUD de Viajes."""

    def __init__(self) -> None:
        self.fallos: set[str] = set()
        self.zonas: list[dict[str, Any]] = []
        self.localidad: dict[str, Any] = {
            "dentroDeBogota": True,
            "localidad": {"codigo": "11", "nombre": "Suba"},
        }
        self.vehiculo: dict[str, Any] = {
            "id": VEHICULO_ID,
            "estado": "disponible",
            "bateriaPct": 80,
            "ubicacion": {
                "type": "Point",
                "coordinates": [-74.0721, 4.711],
            },
        }
        self.viaje: dict[str, Any] | None = None
        self.llamadas: list[tuple[str, str]] = []
        self.cambios_estado: list[dict[str, Any]] = []
        self.liquidaciones: list[dict[str, Any]] = []
        self.liquidaciones_crud: list[dict[str, Any]] = []

    @staticmethod
    def _json(request: httpx.Request) -> dict[str, Any]:
        return json.loads(request.content) if request.content else {}

    @staticmethod
    def _respuesta(
        request: httpx.Request,
        status_code: int,
        cuerpo: dict[str, Any],
    ) -> httpx.Response:
        return httpx.Response(status_code, json=cuerpo, request=request)

    def _no_disponible(self, request: httpx.Request) -> httpx.Response:
        return self._respuesta(
            request,
            503,
            {"codigo": "servicio_no_disponible", "mensaje": "Falla simulada."},
        )

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method = request.method
        path = request.url.path
        self.llamadas.append((method, path))

        if method == "POST" and path == "/token":
            return self._respuesta(
                request,
                200,
                {"access_token": "token-e2e-simulado", "expires_in": 3600},
            )

        assert request.headers.get("Authorization") == "Bearer token-e2e-simulado"

        if method == "GET" and path == f"/cuentas/usuarios/{USUARIO_ID}/billetera":
            return self._respuesta(
                request,
                200,
                {"cedula": USUARIO_ID, "saldo": 9000, "moneda": "COP"},
            )

        if method == "GET" and path == f"/cuentas/usuarios/{USUARIO_ID}/liquidaciones":
            return self._respuesta(request, 200, list(self.liquidaciones_crud))

        if method == "POST" and path in {
            "/cuentas/liquidaciones",
            "/liquidacion/liquidaciones",
        }:
            body = self._json(request)
            # El cobro (viajeId) va al MID de Cuentas; la pendiente, al CRUD.
            assert ("viajeId" in body) == (path == "/liquidacion/liquidaciones")
            if "viajeId" in body:
                self.liquidaciones.append(body)
                if "liquidacion" in self.fallos:
                    return self._no_disponible(request)
                return self._respuesta(
                    request,
                    200,
                    {
                        "viajeId": body["viajeId"],
                        "tarifaBase": 3000,
                        "recargo": 500,
                        "descuento": 200,
                        "total": 2800,
                        "saldoRestante": 6200,
                    },
                )
            creada = {
                "id": "liq-e2e",
                **body,
                "estado": "pendiente",
            }
            self.liquidaciones_crud.append(creada)
            return self._respuesta(request, 201, creada)

        if method == "GET" and path == f"/flota/vehiculos/{VEHICULO_ID}":
            return self._respuesta(request, 200, dict(self.vehiculo))

        if method == "PATCH" and path == f"/flota/vehiculos/{VEHICULO_ID}/estado":
            body = self._json(request)
            self.cambios_estado.append(body)
            if body.get("estado") == "disponible" and "liberacion" in self.fallos:
                return self._no_disponible(request)
            self.vehiculo.update(body)
            return self._respuesta(request, 200, dict(self.vehiculo))

        if method == "GET" and path == "/flota/localidades/verificar":
            if "localidad" in self.fallos:
                return self._no_disponible(request)
            return self._respuesta(request, 200, dict(self.localidad))

        if method == "POST" and path == "/viajes/viajes":
            body = self._json(request)
            self.viaje = {
                "id": VIAJE_ID,
                **body,
                "estado": "iniciado",
                "finEn": None,
                "destino": None,
                "minutos": None,
                "zonaDestinoId": None,
                "observacion": None,
            }
            return self._respuesta(request, 201, dict(self.viaje))

        if method == "GET" and path == "/viajes/zonas/verificar":
            if "zona" in self.fallos:
                return self._no_disponible(request)
            return self._respuesta(
                request,
                200,
                {
                    "permitida": not any(
                        zona.get("tipo") == "prohibida" for zona in self.zonas
                    ),
                    "zonas": self.zonas,
                },
            )

        if method == "GET" and path == f"/viajes/viajes/{VIAJE_ID}":
            if self.viaje is None:
                return self._respuesta(
                    request,
                    404,
                    {"codigo": "viaje_no_encontrado", "mensaje": "No existe."},
                )
            return self._respuesta(request, 200, dict(self.viaje))

        if method == "PATCH" and path == f"/viajes/viajes/{VIAJE_ID}":
            if self.viaje is None:
                return self._respuesta(
                    request,
                    404,
                    {"codigo": "viaje_no_encontrado", "mensaje": "No existe."},
                )
            self.viaje.update(self._json(request))
            return self._respuesta(request, 200, dict(self.viaje))

        return self._respuesta(
            request,
            404,
            {"codigo": "ruta_simulada_no_encontrada", "path": path},
        )


@pytest.fixture
def flujo_e2e():
    gateway = GatewaySimulado()
    http = httpx.Client(transport=httpx.MockTransport(gateway))
    auth = GatewayAuth(http)
    service = ViajeService(
        cuentas=CuentasClient(http, auth),
        cuentas_mid=CuentasMidClient(http, auth),
        flota=FlotaClient(http, auth),
        viajes=ViajesClient(http, auth),
    )
    app.dependency_overrides[get_service] = lambda: service

    try:
        with TestClient(app) as client:
            yield client, service.viajes, gateway
    finally:
        app.dependency_overrides.pop(get_service, None)
        http.close()


def _fijar_reloj(monkeypatch: pytest.MonkeyPatch) -> tuple[datetime, datetime]:
    inicio = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
    fin = inicio + timedelta(minutes=10, seconds=1)
    instantes = iter((inicio, fin, fin))

    class RelojControlado(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            instante = next(instantes)
            return instante if tz is None else instante.astimezone(tz)

    monkeypatch.setattr(viaje_service_module, "datetime", RelojControlado)
    return inicio, fin


def _parsear_fecha(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


@pytest.mark.parametrize(
    ("zona", "dentro_de_bogota", "multa", "advertencias", "liberar_con_ubicacion"),
    [
        (
            {"id": "zona-recargo", "nombre": "Oriente", "tipo": "recargo"},
            True,
            False,
            [],
            True,
        ),
        (
            {"id": "zona-prohibida", "nombre": "Centro", "tipo": "prohibida"},
            True,
            True,
            [],
            True,
        ),
        (
            {"id": "zona-recargo", "nombre": "Oriente", "tipo": "recargo"},
            False,
            False,
            ["destino_fuera_de_cobertura"],
            False,
        ),
    ],
    ids=["recargo", "prohibida", "fuera-de-localidad"],
)
def test_flujo_e2e_iniciar_consultar_y_finalizar(
    flujo_e2e,
    monkeypatch: pytest.MonkeyPatch,
    zona: dict[str, Any],
    dentro_de_bogota: bool,
    multa: bool,
    advertencias: list[str],
    liberar_con_ubicacion: bool,
):
    inicio_esperado, fin_esperado = _fijar_reloj(monkeypatch)
    client, viajes, gateway = flujo_e2e
    gateway.zonas = [zona]
    gateway.localidad["dentroDeBogota"] = dentro_de_bogota
    if not dentro_de_bogota:
        gateway.localidad["localidad"] = None

    inicio = client.post(
        "/viajes/iniciar",
        json={"usuarioId": USUARIO_ID, "vehiculoId": VEHICULO_ID},
    )
    assert inicio.status_code == 201, inicio.text
    viaje_inicio = inicio.json()["viaje"]
    assert viaje_inicio["estado"] == "iniciado"
    assert inicio.json()["vehiculo"]["estado"] == "en_viaje"

    viaje_activo = viajes.obtener_viaje(str(viaje_inicio["id"]))
    assert viaje_activo["estado"] == "iniciado"
    assert gateway.vehiculo["estado"] == "en_viaje"

    finalizacion = client.post(
        f"/viajes/{viaje_inicio['id']}/finalizar",
        json={"lat": LAT_DESTINO, "lng": LNG_DESTINO},
    )
    assert finalizacion.status_code == 200, finalizacion.text
    respuesta = finalizacion.json()

    assert respuesta["viaje"]["estado"] == "finalizado"
    assert respuesta["viaje"]["zonaDestinoId"] == zona["id"]
    assert respuesta["multa"] is multa
    assert respuesta["minutos"] == 10
    assert _parsear_fecha(respuesta["viaje"]["inicioEn"]) == inicio_esperado
    assert _parsear_fecha(respuesta["viaje"]["finEn"]) == fin_esperado
    assert respuesta["advertencias"] == advertencias
    assert respuesta["flota"]["actualizacion"] == "confirmada"
    assert respuesta["flota"]["detalle"]["estado"] == "disponible"
    assert isinstance(respuesta["flota"]["detalle"]["bateriaPct"], int)
    assert respuesta["liquidacion"] == {
        "estado": "liquidada",
        "desglose": {
            "viajeId": str(VIAJE_ID),
            "tarifaBase": 3000,
            "recargo": 500,
            "descuento": 200,
            "total": 2800,
            "saldoRestante": 6200,
        },
        "detalle": None,
    }

    assert [cambio["estado"] for cambio in gateway.cambios_estado] == [
        "en_viaje",
        "disponible",
    ]
    assert gateway.vehiculo["estado"] == "disponible"
    liberacion = gateway.cambios_estado[-1]
    assert type(liberacion["bateriaPct"]) is int
    assert 0 <= liberacion["bateriaPct"] <= 100
    if liberar_con_ubicacion:
        assert liberacion["ubicacion"] == {
            "type": "Point",
            "coordinates": [LNG_DESTINO, LAT_DESTINO],
        }
    else:
        assert "ubicacion" not in liberacion
        assert gateway.vehiculo["ubicacion"] == {
            "type": "Point",
            "coordinates": [-74.0721, 4.711],
        }

    assert gateway.viaje is not None
    assert gateway.viaje["estado"] == "finalizado"
    assert gateway.viaje["minutos"] == respuesta["minutos"]
    assert gateway.liquidaciones == [{"viajeId": str(VIAJE_ID)}]
    assert ("GET", f"/viajes/viajes/{VIAJE_ID}") in gateway.llamadas
    assert ("PATCH", f"/viajes/viajes/{VIAJE_ID}") in gateway.llamadas


def test_flujo_e2e_degrada_dependencias_y_conserva_el_cierre(
    flujo_e2e,
    monkeypatch: pytest.MonkeyPatch,
):
    _fijar_reloj(monkeypatch)
    client, viajes, gateway = flujo_e2e
    gateway.fallos = {"localidad", "zona", "liberacion", "liquidacion"}

    inicio = client.post(
        "/viajes/iniciar",
        json={"usuarioId": USUARIO_ID, "vehiculoId": VEHICULO_ID},
    )
    assert inicio.status_code == 201, inicio.text
    viaje_id = inicio.json()["viaje"]["id"]
    assert viajes.obtener_viaje(str(viaje_id))["estado"] == "iniciado"

    finalizacion = client.post(
        f"/viajes/{viaje_id}/finalizar",
        json={"lat": LAT_DESTINO, "lng": LNG_DESTINO},
    )
    assert finalizacion.status_code == 200, finalizacion.text
    respuesta = finalizacion.json()

    assert respuesta["viaje"]["estado"] == "finalizado"
    assert respuesta["multa"] is False
    assert respuesta["advertencias"] == [
        "localidad_no_verificada",
        "zona_no_verificada",
        "liberacion_vehiculo_pendiente",
        "liquidacion_pendiente",
    ]
    assert respuesta["liquidacion"]["estado"] == "pendiente"
    assert gateway.viaje is not None
    assert gateway.viaje["estado"] == "finalizado"
    assert gateway.viaje["zonaDestinoId"] is None
    assert gateway.vehiculo["estado"] == "en_viaje"
    assert gateway.cambios_estado[0]["estado"] == "en_viaje"
    intentos_liberacion = gateway.cambios_estado[1:]
    assert intentos_liberacion
    assert all(
        cambio["estado"] == "disponible"
        for cambio in intentos_liberacion
    )
    assert gateway.liquidaciones
    assert all(
        liquidacion == {"viajeId": str(VIAJE_ID)}
        for liquidacion in gateway.liquidaciones
    )
