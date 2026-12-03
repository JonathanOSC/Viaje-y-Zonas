"""Pruebas de los adaptadores de salida del MID (Issue #6).

Transporte simulado con httpx.MockTransport: sin red, deterministas.
Validan los criterios de aceptacion del issue.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs

import httpx
import pytest

from clients.gateway import (
    CuentasClient,
    CuentasMidClient,
    FlotaClient,
    GatewayAuth,
    ViajesClient,
)
from core.config import settings
from core.errors import IntegrationError


# --------------------------------------------------------------------------
# Utilidades: un gateway simulado configurable por escenario.
# --------------------------------------------------------------------------

class GatewaySimulado:
    """Registra las peticiones recibidas y responde segun un guion."""

    def __init__(self):
        self.peticiones: list[httpx.Request] = []
        self.tokens_emitidos = 0
        # Guion de respuestas por (metodo, ruta). Cada entrada es una lista que
        # se consume en orden (para simular 401 -> 200, 503 -> 200, etc.).
        self.guion: dict[tuple[str, str], list[httpx.Response]] = {}

    def responder(self, metodo: str, ruta: str, respuestas: list[httpx.Response]):
        self.guion[(metodo, ruta)] = list(respuestas)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.peticiones.append(request)

        if request.url.path == "/token":
            self.tokens_emitidos += 1
            return httpx.Response(
                200,
                json={
                    "access_token": f"token-{self.tokens_emitidos}",
                    "token_type": "Bearer",
                    "expires_in": 900,
                    "scope": "usuarios:leer",
                },
            )

        clave = (request.method, request.url.path)
        cola = self.guion.get(clave)
        if cola:
            return cola.pop(0)
        return httpx.Response(200, json={"ok": True})


def construir(sim: GatewaySimulado):
    """Crea un httpx.Client con el transporte simulado y los adaptadores."""
    transport = httpx.MockTransport(sim.handler)
    client = httpx.Client(transport=transport)
    auth = GatewayAuth(client)
    return (
        client,
        auth,
        CuentasClient(client, auth),
        FlotaClient(client, auth),
        ViajesClient(client, auth),
    )


def _peticiones_a(sim: GatewaySimulado, path: str) -> list[httpx.Request]:
    return [p for p in sim.peticiones if p.url.path == path]


# --------------------------------------------------------------------------
# Token OAuth2: obtencion, cache y renovacion.
# --------------------------------------------------------------------------

def test_token_se_obtiene_y_se_cachea():
    sim = GatewaySimulado()
    client, auth, cuentas, _, _ = construir(sim)
    with client:
        sim.responder("GET", "/cuentas/usuarios/u1/billetera", [
            httpx.Response(200, json={"saldo": 9000}),
            httpx.Response(200, json={"saldo": 9000}),
        ])
        cuentas.obtener_billetera("u1")
        cuentas.obtener_billetera("u1")
    # Un solo token para dos llamadas: se reutiliza.
    assert sim.tokens_emitidos == 1


def test_token_bearer_se_envia_y_no_se_filtra_el_secreto():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        sim.responder("GET", "/cuentas/usuarios/u1/billetera", [
            httpx.Response(200, json={"saldo": 9000}),
        ])
        cuentas.obtener_billetera("u1")

    llamada = _peticiones_a(sim, "/cuentas/usuarios/u1/billetera")[0]
    # Se envia Bearer...
    assert llamada.headers["Authorization"] == "Bearer token-1"
    # ...y NUNCA X-Gateway-Secret (la agrega el gateway, no el consumidor).
    assert "X-Gateway-Secret" not in llamada.headers
    # El client_secret no viaja en las cabeceras de negocio.
    assert settings.gateway_client_secret not in json.dumps(dict(llamada.headers))


def test_token_fallido_se_traduce_sin_filtrar_cuerpo():
    transport = httpx.MockTransport(
        lambda r: httpx.Response(401, json={"error": "invalid_client", "secreto": "x"})
    )
    client = httpx.Client(transport=transport)
    auth = GatewayAuth(client)
    with client:
        with pytest.raises(IntegrationError) as exc:
            auth.get_token()
    assert exc.value.codigo == "credenciales_gateway_invalidas"
    assert exc.value.status == 502


def test_timeout_al_pedir_token_se_distingue_de_fallo_de_conexion():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout simulado", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    auth = GatewayAuth(client)
    with client:
        with pytest.raises(IntegrationError) as exc:
            auth.get_token()

    assert exc.value.codigo == "gateway_timeout"
    assert exc.value.status == 504


def test_scope_no_concedido_se_informa_sin_filtrar_detalle_remoto():
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                400,
                json={
                    "error": "invalid_scope",
                    "error_description": "detalle remoto que no se debe exponer",
                },
            )
        )
    )
    auth = GatewayAuth(client)
    with client:
        with pytest.raises(IntegrationError) as exc:
            auth.get_token()

    assert exc.value.codigo == "alcance_token_invalido"
    assert exc.value.detalle == {"error": "invalid_scope"}
    assert "detalle remoto" not in str(exc.value.detalle)


def test_credenciales_rechazadas_se_informan_sin_exponer_respuesta():
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                401,
                json={
                    "error": "invalid_client",
                    "error_description": "no exponer esta descripcion",
                },
            )
        )
    )
    auth = GatewayAuth(client)
    with client:
        with pytest.raises(IntegrationError) as exc:
            auth.get_token()

    assert exc.value.codigo == "credenciales_gateway_invalidas"
    assert exc.value.detalle == {"error": "invalid_client"}


# --------------------------------------------------------------------------
# 401: renovar y reintentar UNA vez.
# --------------------------------------------------------------------------

def test_401_renueva_token_y_reintenta_una_vez():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        sim.responder("GET", "/cuentas/usuarios/u1/billetera", [
            httpx.Response(401),
            httpx.Response(200, json={"saldo": 5000}),
        ])
        res = cuentas.obtener_billetera("u1")

    assert res == {"saldo": 5000}
    # Dos tokens: el inicial y el renovado tras el 401.
    assert sim.tokens_emitidos == 2
    llamadas = _peticiones_a(sim, "/cuentas/usuarios/u1/billetera")
    assert llamadas[0].headers["Authorization"] == "Bearer token-1"
    assert llamadas[1].headers["Authorization"] == "Bearer token-2"


def test_401_persistente_no_reintenta_mas_de_una_vez():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        sim.responder("GET", "/cuentas/usuarios/u1/billetera", [
            httpx.Response(401),
            httpx.Response(401),
        ])
        with pytest.raises(IntegrationError) as exc:
            cuentas.obtener_billetera("u1")

    assert exc.value.codigo == "no_autorizado"
    # Solo dos intentos de negocio (original + un reintento).
    assert len(_peticiones_a(sim, "/cuentas/usuarios/u1/billetera")) == 2


# --------------------------------------------------------------------------
# 403: no se reintenta.
# --------------------------------------------------------------------------

def test_403_no_reintenta():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    auth = GatewayAuth(client)
    cuentas_mid = CuentasMidClient(client, auth)
    with client:
        sim.responder("POST", "/liquidacion/liquidaciones", [
            httpx.Response(403),
            httpx.Response(200, json={"total": 1}),  # no deberia alcanzarse
        ])
        with pytest.raises(IntegrationError) as exc:
            cuentas_mid.liquidar("via-1")

    assert exc.value.codigo == "sin_alcance"
    assert exc.value.status == 403
    # Un unico intento: 403 no se reintenta.
    assert len(_peticiones_a(sim, "/liquidacion/liquidaciones")) == 1


# --------------------------------------------------------------------------
# Fallos transitorios: 5xx y timeout con reintentos limitados.
# --------------------------------------------------------------------------

def test_5xx_reintenta_y_luego_tiene_exito():
    sim = GatewaySimulado()
    client, _, _, flota, _ = construir(sim)
    with client:
        sim.responder("GET", "/flota/vehiculos/v1", [
            httpx.Response(503),
            httpx.Response(200, json={"estado": "disponible", "bateriaPct": 80}),
        ])
        res = flota.obtener_vehiculo("v1")

    assert res["estado"] == "disponible"
    assert len(_peticiones_a(sim, "/flota/vehiculos/v1")) == 2


def test_5xx_persistente_agota_reintentos_y_traduce_503():
    sim = GatewaySimulado()
    client, _, _, flota, _ = construir(sim)
    with client:
        sim.responder("GET", "/flota/vehiculos/v1", [
            httpx.Response(500), httpx.Response(500),
            httpx.Response(500), httpx.Response(500),
        ])
        with pytest.raises(IntegrationError) as exc:
            flota.obtener_vehiculo("v1")

    assert exc.value.status == 503
    # 1 original + http_max_reintentos.
    assert len(_peticiones_a(sim, "/flota/vehiculos/v1")) == settings.http_max_reintentos + 1


def test_timeout_se_reintenta_y_se_traduce_a_504():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "t", "token_type": "Bearer", "expires_in": 900})
        raise httpx.ConnectTimeout("timeout simulado", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    auth = GatewayAuth(client)
    flota = FlotaClient(client, auth)
    with client:
        with pytest.raises(IntegrationError) as exc:
            flota.obtener_vehiculo("v1")
    assert exc.value.codigo == "timeout_remoto"
    assert exc.value.status == 504


# --------------------------------------------------------------------------
# Traduccion de errores de negocio (404, 409).
# --------------------------------------------------------------------------

def test_404_se_traduce_a_no_encontrado():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        sim.responder("GET", "/cuentas/usuarios/u404/billetera", [httpx.Response(404)])
        with pytest.raises(IntegrationError) as exc:
            cuentas.obtener_billetera("u404")
    assert exc.value.codigo == "no_encontrado"
    assert exc.value.status == 404


def test_409_conserva_solo_el_codigo_remoto_sin_filtrar_el_resto():
    sim = GatewaySimulado()
    client, _, _, flota, _ = construir(sim)
    with client:
        sim.responder("PATCH", "/flota/vehiculos/v1/estado", [
            httpx.Response(409, json={"codigo": "conflicto_estado", "interno": "trace-secreta"}),
        ])
        with pytest.raises(IntegrationError) as exc:
            flota.cambiar_estado("v1", "en_viaje")
    assert exc.value.status == 409
    # Solo se conserva el codigo remoto; no se filtra 'interno'.
    assert exc.value.detalle == {"codigo_remoto": "conflicto_estado"}
    assert "interno" not in json.dumps(exc.value.detalle)


# --------------------------------------------------------------------------
# Rutas publicas correctas (verificadas contra rutas.json del gateway).
# --------------------------------------------------------------------------

def test_rutas_publicas_coinciden_con_el_contrato_del_gateway():
    sim = GatewaySimulado()
    client, _, cuentas, flota, viajes = construir(sim)
    auth = GatewayAuth(client)
    cuentas_mid = CuentasMidClient(client, auth)
    with client:
        sim.responder("GET", "/cuentas/usuarios/u1/billetera", [httpx.Response(200, json={"saldo": 1})])
        sim.responder(
            "POST",
            "/liquidacion/liquidaciones",
            [httpx.Response(200, json={"total": 1})],
        )
        sim.responder("GET", "/flota/vehiculos/v1", [httpx.Response(200, json={"estado": "disponible", "bateriaPct": 9})])
        sim.responder("PATCH", "/flota/vehiculos/v1/estado", [httpx.Response(200, json={"estado": "en_viaje"})])
        sim.responder("GET", "/flota/localidades/verificar", [httpx.Response(200, json={"localidad": "x"})])
        sim.responder(
            "POST",
            "/viajes/viajes",
            [httpx.Response(201, json={"id": 1, "estado": "iniciado"})],
        )

        cuentas.obtener_billetera("u1")
        cuentas_mid.liquidar("via-1")
        flota.obtener_vehiculo("v1")
        flota.cambiar_estado("v1", "en_viaje")
        flota.verificar_localidad(4.711, -74.072)
        viajes.crear_viaje(
            "u1",
            "v1",
            inicio_en="2026-11-30T18:00:00+00:00",
            origen={"type": "Point", "coordinates": [-74.0721, 4.711]},
        )

    rutas = {(p.method, p.url.path) for p in sim.peticiones if p.url.path != "/token"}
    assert rutas == {
        ("GET", "/cuentas/usuarios/u1/billetera"),
        ("POST", "/liquidacion/liquidaciones"),
        ("GET", "/flota/vehiculos/v1"),
        ("PATCH", "/flota/vehiculos/v1/estado"),
        ("GET", "/flota/localidades/verificar"),
        ("POST", "/viajes/viajes"),
    }
    token_payload = parse_qs(_peticiones_a(sim, "/token")[0].content.decode())
    assert "viajes:escribir" in token_payload["scope"][0].split()


def test_liquidar_envia_viajeId_en_el_cuerpo():
    sim = GatewaySimulado()
    client, auth, _, _, _ = construir(sim)
    with client:
        sim.responder("POST", "/liquidacion/liquidaciones", [httpx.Response(200, json={"total": 1})])
        CuentasMidClient(client, auth).liquidar("via-42")
    cuerpo = json.loads(_peticiones_a(sim, "/liquidacion/liquidaciones")[0].content)
    assert cuerpo == {"viajeId": "via-42"}


def test_crud_lista_y_crea_liquidaciones_segun_el_contrato():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        sim.responder(
            "GET",
            "/cuentas/usuarios/1001/liquidaciones",
            [httpx.Response(200, json=[])],
        )
        sim.responder(
            "POST",
            "/cuentas/liquidaciones",
            [httpx.Response(201, json={
                "id": "liq-1",
                "cedula": "1001",
                "referencia": "42",
                "estado": "pendiente",
            })],
        )
        assert cuentas.listar_liquidaciones("1001") == []
        cuentas.crear_liquidacion("1001", "42")

    peticion = _peticiones_a(sim, "/cuentas/liquidaciones")[0]
    assert json.loads(peticion.content) == {
        "cedula": "1001",
        "referencia": "42",
    }


def test_crear_liquidacion_no_reintenta_fallos_transitorios():
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        sim.responder(
            "POST",
            "/cuentas/liquidaciones",
            [httpx.Response(503), httpx.Response(201, json={})],
        )
        with pytest.raises(IntegrationError) as exc:
            cuentas.crear_liquidacion("1001", "42")

    assert exc.value.status == 503
    assert len(_peticiones_a(sim, "/cuentas/liquidaciones")) == 1


def test_verificar_localidad_envia_lat_lng_como_query():
    sim = GatewaySimulado()
    client, _, _, flota, _ = construir(sim)
    with client:
        sim.responder("GET", "/flota/localidades/verificar", [httpx.Response(200, json={})])
        flota.verificar_localidad(4.711, -74.072)
    req = _peticiones_a(sim, "/flota/localidades/verificar")[0]
    assert req.url.params["lat"] == "4.711"
    assert req.url.params["lng"] == "-74.072"


def test_crear_viaje_envia_el_origen_y_la_fecha_al_crud_interno():
    sim = GatewaySimulado()
    client, _, _, _, viajes = construir(sim)
    with client:
        sim.responder(
            "POST",
            "/viajes/viajes",
            [httpx.Response(201, json={"id": 42, "estado": "iniciado"})],
        )
        viajes.crear_viaje(
            "1000000002",
            "veh-0001",
            inicio_en="2026-11-30T18:00:00+00:00",
            origen={"type": "Point", "coordinates": [-74.0721, 4.711]},
        )

    peticion = _peticiones_a(sim, "/viajes/viajes")[0]
    assert json.loads(peticion.content) == {
        "usuarioId": "1000000002",
        "vehiculoId": "veh-0001",
        "inicioEn": "2026-11-30T18:00:00+00:00",
        "origen": {"type": "Point", "coordinates": [-74.0721, 4.711]},
    }


# --------------------------------------------------------------------------
# Gateway sin OAuth2 (Azure API Management del clúster): sin token ni Bearer.
# --------------------------------------------------------------------------

def test_sin_ruta_de_token_no_pide_token_ni_envia_bearer(monkeypatch):
    monkeypatch.setattr(settings, "gateway_token_url", "")
    sim = GatewaySimulado()
    client, _, cuentas, _, _ = construir(sim)
    with client:
        cuentas.obtener_billetera("u1")

    assert _peticiones_a(sim, "/token") == []
    llamada = _peticiones_a(sim, "/cuentas/usuarios/u1/billetera")[0]
    assert "Authorization" not in llamada.headers


def test_token_404_se_interpreta_como_gateway_sin_oauth():
    llamadas: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        if request.url.path == "/token":
            return httpx.Response(404, json={"statusCode": 404})
        return httpx.Response(200, json={"saldo": 9000})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    auth = GatewayAuth(client)
    cuentas = CuentasClient(client, auth)
    with client:
        cuentas.obtener_billetera("u1")
        cuentas.obtener_billetera("u1")

    # Un solo intento de token; luego se sigue sin Bearer.
    assert [r.url.path for r in llamadas].count("/token") == 1
    negocio = [r for r in llamadas if r.url.path != "/token"]
    assert len(negocio) == 2
    assert all("Authorization" not in r.headers for r in negocio)


def test_401_sin_oauth_no_reintenta(monkeypatch):
    llamadas: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        return httpx.Response(401)

    monkeypatch.setattr(settings, "gateway_token_url", "")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    auth = GatewayAuth(client)
    with client:
        with pytest.raises(IntegrationError) as exc:
            CuentasClient(client, auth).obtener_billetera("u1")

    assert exc.value.codigo == "no_autorizado"
    assert len(llamadas) == 1


def test_llave_de_suscripcion_se_envia_si_se_configura(monkeypatch):
    monkeypatch.setattr(settings, "gateway_subscription_key", "llave-apim")
    sim = GatewaySimulado()
    client, _, _, flota, _ = construir(sim)
    with client:
        flota.obtener_vehiculo("v1")

    llamada = _peticiones_a(sim, "/flota/vehiculos/v1")[0]
    assert llamada.headers["Ocp-Apim-Subscription-Key"] == "llave-apim"


def test_rutas_del_api_management():
    sim = GatewaySimulado()
    client, auth, _, _, viajes = construir(sim)
    with client:
        viajes.obtener_viaje("7")
        viajes.verificar_zona(4.711, -74.072)
        CuentasMidClient(client, auth).liquidar("7")

    rutas = {(p.method, p.url.path) for p in sim.peticiones if p.url.path != "/token"}
    assert rutas == {
        ("GET", "/viajes/viajes/7"),
        ("GET", "/viajes/zonas/verificar"),
        ("POST", "/liquidacion/liquidaciones"),
    }
