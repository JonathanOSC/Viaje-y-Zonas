import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.api.dependencies import get_db
from app.main import app

GATEWAY_SECRET = "test-gateway-secret"
HEADERS = {"X-Gateway-Secret": GATEWAY_SECRET}

pytestmark = pytest.mark.db


@pytest.fixture
def client(engine, monkeypatch):
    monkeypatch.setenv("GATEWAY_SECRET", GATEWAY_SECRET)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def crear_viaje(client, usuario_id, vehiculo_id, inicio_en):
    return client.post(
        "/viajes",
        headers=HEADERS,
        json={
            "usuarioId": usuario_id,
            "vehiculoId": vehiculo_id,
            "inicioEn": inicio_en,
            "origen": {"type": "Point", "coordinates": [-74.0721, 4.7110]},
        },
    )


def test_health_es_publico(client):
    respuesta = client.get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json()["status"] == "UP"
    assert respuesta.json()["service"] == "viajes-zonas-crud"


def test_ready_consulta_la_persistencia(client):
    respuesta = client.get("/ready")
    assert respuesta.status_code == 200
    assert respuesta.json()["status"] == "READY"
    assert respuesta.json()["dependencies"] == {"postgres": "UP"}


def test_rutas_de_viajes_exigen_secreto_del_gateway(client):
    respuesta = client.get("/viajes")
    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "no_autorizado"


def test_crear_viaje_iniciado_con_campos_de_cierre_nulos(client):
    respuesta = crear_viaje(client, "usr-001", "veh-0001", "2026-11-26T14:30:00Z")

    assert respuesta.status_code == 201
    viaje = respuesta.json()
    assert viaje["id"] > 0
    assert viaje["usuarioId"] == "usr-001"
    assert viaje["vehiculoId"] == "veh-0001"
    assert viaje["estado"] == "iniciado"
    assert viaje["finEn"] is None
    assert viaje["destino"] is None
    assert viaje["minutos"] is None
    assert viaje["zonaDestinoId"] is None
    assert viaje["origen"]["coordinates"] == [-74.0721, 4.711]


def test_crear_viaje_rechaza_estado_enviado_por_el_cliente(client):
    respuesta = client.post(
        "/viajes",
        headers=HEADERS,
        json={
            "usuarioId": "usr-001",
            "vehiculoId": "veh-0001",
            "inicioEn": "2026-11-26T14:30:00Z",
            "origen": {"type": "Point", "coordinates": [-74.0721, 4.711]},
            "estado": "finalizado",
        },
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "datos_invalidos"


def test_no_se_permite_un_segundo_viaje_activo_para_el_mismo_vehiculo(client):
    primero = crear_viaje(client, "usr-001", "veh-0001", "2026-11-26T14:30:00Z")
    segundo = crear_viaje(client, "usr-002", "veh-0001", "2026-11-26T14:31:00Z")

    assert primero.status_code == 201
    assert segundo.status_code == 409
    assert segundo.json()["codigo"] == "vehiculo_no_disponible"


def test_obtener_viaje_existente_y_404(client):
    creado = crear_viaje(client, "usr-001", "veh-0001", "2026-11-26T14:30:00Z")
    viaje_id = creado.json()["id"]

    encontrado = client.get(f"/viajes/{viaje_id}", headers=HEADERS)
    no_encontrado = client.get("/viajes/9999", headers=HEADERS)

    assert encontrado.status_code == 200
    assert encontrado.json()["id"] == viaje_id
    assert no_encontrado.status_code == 404
    assert no_encontrado.json()["codigo"] == "viaje_no_encontrado"


def test_filtros_de_listado_se_combinan_con_and_y_paginan_desde_cero(client):
    crear_viaje(client, "usr-a", "veh-a", "2026-11-10T12:00:00Z")
    crear_viaje(client, "usr-a", "veh-b", "2026-11-15T12:00:00Z")
    crear_viaje(client, "usr-b", "veh-a", "2026-11-20T12:00:00Z")

    respuesta = client.get(
        "/viajes",
        headers=HEADERS,
        params={
            "usuarioId": "usr-a",
            "vehiculoId": "veh-a",
            "estado": "iniciado",
            "desde": "2026-11-10T12:00:00Z",
            "hasta": "2026-11-10T12:00:00Z",
            "page": 0,
            "size": 1,
        },
    )

    assert respuesta.status_code == 200
    resultado = respuesta.json()
    assert resultado["totalElements"] == 1
    assert resultado["pageNumber"] == 0
    assert resultado["pageSize"] == 1
    assert resultado["totalPages"] == 1
    assert len(resultado["content"]) == 1
    assert resultado["content"][0]["usuarioId"] == "usr-a"
    assert resultado["content"][0]["vehiculoId"] == "veh-a"


@pytest.mark.parametrize(
    ("params", "campo"),
    [
        ({"page": -1}, "page"),
        ({"size": 0}, "size"),
        ({"sort": "estado,asc"}, "sort"),
        ({"sort": "inicioEn,sideways"}, "sort"),
        (
            {"desde": "2026-11-20T12:00:00Z", "hasta": "2026-11-10T12:00:00Z"},
            "desde",
        ),
    ],
)
def test_listado_rechaza_parametros_invalidos(client, params, campo):
    respuesta = client.get("/viajes", headers=HEADERS, params=params)
    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "parametros_invalidos"
    assert campo in respuesta.json()["detalle"]


def test_listado_ordena_por_campo_permitido(client):
    crear_viaje(client, "usr-a", "veh-a", "2026-11-10T12:00:00Z")
    crear_viaje(client, "usr-b", "veh-b", "2026-11-20T12:00:00Z")

    respuesta = client.get(
        "/viajes",
        headers=HEADERS,
        params={"sort": "inicioEn,desc"},
    )
    assert respuesta.status_code == 200
    assert [viaje["usuarioId"] for viaje in respuesta.json()["content"]] == [
        "usr-b",
        "usr-a",
    ]


def test_patch_modifica_solo_observacion(client):
    viaje = crear_viaje(client, "usr-a", "veh-a", "2026-11-10T12:00:00Z").json()

    respuesta = client.patch(
        f"/viajes/{viaje['id']}",
        headers=HEADERS,
        json={"observacion": "Revisión administrativa"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["observacion"] == "Revisión administrativa"
    assert respuesta.json()["estado"] == "iniciado"


def test_patch_rechaza_campos_protegidos_con_codigo_especifico(client):
    viaje = crear_viaje(client, "usr-a", "veh-a", "2026-11-10T12:00:00Z").json()

    respuesta = client.patch(
        f"/viajes/{viaje['id']}",
        headers=HEADERS,
        json={"usuarioId": "usr-b"},
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "campo_no_modificable"
    assert respuesta.json()["detalle"]["campos"] == ["usuarioId"]


def test_patch_estado_finalizado_sin_datos_de_cierre_es_invalido(client):
    viaje = crear_viaje(client, "usr-a", "veh-a", "2026-11-10T12:00:00Z").json()

    respuesta = client.patch(
        f"/viajes/{viaje['id']}",
        headers=HEADERS,
        json={"estado": "finalizado"},
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "solicitud_invalida"


def test_patch_viaje_inexistente_devuelve_404(client):
    respuesta = client.patch(
        "/viajes/9999",
        headers=HEADERS,
        json={"observacion": "Nota"},
    )
    assert respuesta.status_code == 404
    assert respuesta.json()["codigo"] == "viaje_no_encontrado"


def test_put_y_delete_de_viajes_no_estan_expuestos(client):
    assert client.put("/viajes/1", headers=HEADERS).status_code == 405
    assert client.delete("/viajes/1", headers=HEADERS).status_code == 405


def test_fechas_sin_zona_horaria_se_rechazan(client):
    respuesta = crear_viaje(client, "usr-a", "veh-a", "2026-11-10T12:00:00")
    assert respuesta.status_code == 400
    assert respuesta.json()["codigo"] == "datos_invalidos"
