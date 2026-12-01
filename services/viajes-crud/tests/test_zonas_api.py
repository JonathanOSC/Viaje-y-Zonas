from __future__ import annotations

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.api.routers.health import SERVICE_NAME
from app.api.routers.zonas import get_zona_service
from app.core.security import require_gateway_secret
from app.main import app
from app.schemas.zona import (
    GeoJsonPolygon,
    ListaZonas,
    Zona,
    ZonaActualizacion,
    ZonaEntrada,
)

POLIGONO = {
    "type": "Polygon",
    "coordinates": [
        [
            [-74.072, 4.710],
            [-74.070, 4.710],
            [-74.070, 4.712],
            [-74.072, 4.712],
            [-74.072, 4.710],
        ]
    ],
}


class ServicioEnMemoria:
    def __init__(self) -> None:
        self.zonas: dict[str, Zona] = {}
        self.siguiente_id = 1

    def listar(self, page: int, size: int, tipo: str | None) -> ListaZonas:
        items = sorted(self.zonas.values(), key=lambda zona: zona.id)
        if tipo:
            items = [zona for zona in items if zona.tipo == tipo]
        start = page * size
        total = len(items)
        return ListaZonas(
            content=items[start : start + size],
            pageNumber=page,
            pageSize=size,
            totalElements=total,
            totalPages=(total + size - 1) // size,
        )

    def obtener(self, zona_id: str) -> Zona:
        from app.core.errors import ApiError

        if zona_id not in self.zonas:
            raise ApiError(404, "zona_no_encontrada", "No se encontró la zona solicitada.")
        return self.zonas[zona_id]

    def crear(self, entrada: ZonaEntrada) -> Zona:
        zona_id = str(self.siguiente_id)
        self.siguiente_id += 1
        zona = Zona(id=zona_id, **entrada.model_dump())
        self.zonas[zona_id] = zona
        return zona

    def reemplazar(self, zona_id: str, entrada: ZonaEntrada) -> Zona:
        self.obtener(zona_id)
        zona = Zona(id=zona_id, **entrada.model_dump())
        self.zonas[zona_id] = zona
        return zona

    def actualizar(self, zona_id: str, entrada: ZonaActualizacion) -> Zona:
        actual = self.obtener(zona_id)
        datos = actual.model_dump()
        datos.update(entrada.model_dump(exclude_unset=True))
        zona = Zona.model_validate(datos)
        self.zonas[zona_id] = zona
        return zona

    def eliminar(self, zona_id: str) -> None:
        self.obtener(zona_id)
        del self.zonas[zona_id]

    def verificar(self, lat: float, lng: float) -> dict:
        def cubre(polygon: GeoJsonPolygon) -> bool:
            ring = polygon.coordinates[0]
            xs = [position[0] for position in ring]
            ys = [position[1] for position in ring]
            return min(xs) <= lng <= max(xs) and min(ys) <= lat <= max(ys)

        zonas = [
            {"id": zona.id, "nombre": zona.nombre, "tipo": zona.tipo}
            for zona in self.zonas.values()
            if cubre(zona.poligono)
        ]
        return {
            "permitida": not any(zona["tipo"] == "prohibida" for zona in zonas),
            "zonas": zonas,
        }


@pytest.fixture
def api_client():
    service = ServicioEnMemoria()
    app.dependency_overrides[get_zona_service] = lambda: service
    app.dependency_overrides[require_gateway_secret] = lambda: None
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def zona(nombre: str = "Zona de prueba", tipo: str = "prohibida") -> dict:
    return {"nombre": nombre, "tipo": tipo, "poligono": deepcopy(POLIGONO)}


def crear_zona(client: TestClient, nombre: str = "Zona de prueba", tipo: str = "prohibida"):
    response = client.post("/zonas", json=zona(nombre, tipo))
    assert response.status_code == 201
    return response.json()


def test_crud_completo_lista_filtrada_y_paginada(api_client: TestClient):
    prohibida = crear_zona(api_client)
    crear_zona(api_client, "Zona de recargo", "recargo")

    listado = api_client.get("/zonas", params={"page": 0, "size": 1})
    assert listado.status_code == 200
    assert listado.json()["totalElements"] == 2
    assert listado.json()["totalPages"] == 2
    assert len(listado.json()["content"]) == 1

    filtrada = api_client.get("/zonas", params={"tipo": "recargo"})
    assert filtrada.status_code == 200
    assert filtrada.json()["content"][0]["tipo"] == "recargo"

    obtenida = api_client.get(f"/zonas/{prohibida['id']}")
    assert obtenida.status_code == 200
    assert obtenida.json()["poligono"]["coordinates"][0][0] == [-74.072, 4.71]

    reemplazada = api_client.put(
        f"/zonas/{prohibida['id']}",
        json=zona("Reemplazada", "parqueo"),
    )
    assert reemplazada.status_code == 200
    assert reemplazada.json()["nombre"] == "Reemplazada"
    assert reemplazada.json()["tipo"] == "parqueo"

    actualizada = api_client.patch(
        f"/zonas/{prohibida['id']}",
        json={"nombre": "Actualizada"},
    )
    assert actualizada.status_code == 200
    assert actualizada.json()["nombre"] == "Actualizada"
    assert actualizada.json()["tipo"] == "parqueo"

    eliminada = api_client.delete(f"/zonas/{prohibida['id']}")
    assert eliminada.status_code == 204
    assert api_client.get(f"/zonas/{prohibida['id']}").status_code == 404


@pytest.mark.parametrize("tipo", ["prohibida", "recargo", "parqueo"])
def test_tipos_de_zona_permitidos(api_client: TestClient, tipo: str):
    assert api_client.post("/zonas", json=zona(tipo=tipo)).status_code == 201


def test_tipo_invalido_y_errores_http_tienen_formato_comun(api_client: TestClient):
    response = api_client.post("/zonas", json=zona(tipo="peligrosa"))
    assert response.status_code == 400
    assert set(response.json()) == {"codigo", "mensaje", "detalle"}
    assert response.json()["codigo"] == "solicitud_invalida"

    missing = api_client.get("/zonas/no-existe")
    assert missing.status_code == 404
    assert set(missing.json()) == {"codigo", "mensaje", "detalle"}
    assert missing.json()["codigo"] == "zona_no_encontrada"


def test_campos_invalidos_en_patch_zona_son_errores_de_solicitud(
    api_client: TestClient,
):
    creada = crear_zona(api_client)
    response = api_client.patch(
        f"/zonas/{creada['id']}",
        json={"tipo": "peligrosa"},
    )

    assert response.status_code == 400
    assert response.json()["codigo"] == "solicitud_invalida"


def test_endpoints_de_zonas_exigen_la_clave_interna_del_gateway(monkeypatch):
    monkeypatch.setenv("GATEWAY_SECRET", "clave-de-prueba")
    app.dependency_overrides[get_zona_service] = lambda: ServicioEnMemoria()
    app.dependency_overrides.pop(require_gateway_secret, None)
    try:
        with TestClient(app) as client:
            missing = client.get("/zonas")
            assert missing.status_code == 401
            assert missing.json()["codigo"] == "no_autorizado"
            assert set(missing.json()) == {"codigo", "mensaje", "detalle"}

            invalid = client.get(
                "/zonas",
                headers={"X-Gateway-Secret": "incorrecta"},
            )
            assert invalid.status_code == 401

            allowed = client.get(
                "/zonas",
                headers={"X-Gateway-Secret": "clave-de-prueba"},
            )
            assert allowed.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_no_acepta_la_clave_de_ejemplo_de_env(monkeypatch):
    monkeypatch.setenv("GATEWAY_SECRET", "replace-me")
    app.dependency_overrides[get_zona_service] = lambda: ServicioEnMemoria()
    app.dependency_overrides.pop(require_gateway_secret, None)
    try:
        with TestClient(app) as client:
            response = client.get(
                "/zonas",
                headers={"X-Gateway-Secret": "replace-me"},
            )
        assert response.status_code == 503
        assert response.json()["codigo"] == "gateway_no_configurado"
        assert set(response.json()) == {"codigo", "mensaje", "detalle"}
    finally:
        app.dependency_overrides.clear()


def test_health_reporta_servicio_vivo(api_client: TestClient):
    response = api_client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "UP"
    assert response.json()["service"] == SERVICE_NAME
    assert response.json()["timestamp"]


def test_openapi_declara_la_clave_interna_solo_en_rutas_de_servicio():
    spec = app.openapi()
    assert spec["components"]["securitySchemes"]["GatewaySecret"]["name"] == "X-Gateway-Secret"
    assert spec["paths"]["/zonas/verificar"]["get"]["security"] == [{"GatewaySecret": []}]
    verify_responses = spec["paths"]["/zonas/verificar"]["get"]["responses"]
    assert {"200", "400", "401", "403"} <= set(verify_responses)
    assert "422" not in verify_responses
    assert "/zonas/{id}" in spec["paths"]
    assert "/zonas/{zona_id}" not in spec["paths"]
    assert spec["paths"]["/health"]["get"].get("security") is None


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("put", "/zonas/no-existe", zona()),
        ("patch", "/zonas/no-existe", {"nombre": "Editada"}),
        ("delete", "/zonas/no-existe", None),
    ],
)
def test_actualizaciones_y_borrado_de_id_inexistente_responden_404(
    api_client: TestClient,
    method: str,
    path: str,
    body: dict | None,
):
    response = api_client.request(method.upper(), path, json=body)
    assert response.status_code == 404
    assert response.json()["codigo"] == "zona_no_encontrada"


@pytest.mark.parametrize(
    ("geometry", "fragment"),
    [
        (
            {
                "type": "Polygon",
                "coordinates": [[[-74, 4], [-73, 4], [-73, 5], [-74, 5]]],
            },
            "cerrado",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [[[-74, 4], [-73, 4], [-74, 4]]],
            },
            "at least 4",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [
                    [[-74, 4], [-73, 5], [-73, 4], [-74, 5], [-74, 4]]
                ],
            },
            None,
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [
                    [[-181, 4], [-73, 4], [-73, 5], [-181, 5], [-181, 4]]
                ],
            },
            "longitud",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [
                    [[-74, 91], [-73, 4], [-73, 5], [-74, 5], [-74, 91]]
                ],
            },
            "latitud",
        ),
        (
            {
                "type": "Polygon",
                "coordinates": [
                    [[4.71, -100], [4.72, -100], [4.72, -99], [4.71, -100]]
                ],
            },
            "latitud",
        ),
    ],
)
def test_geojson_invalido_es_rechazado_con_error_comun(
    api_client: TestClient,
    geometry: dict,
    fragment: str | None,
):
    response = api_client.post("/zonas", json={**zona(), "poligono": geometry})
    assert response.status_code == 400
    assert set(response.json()) == {"codigo", "mensaje", "detalle"}
    assert response.json()["codigo"] == "solicitud_invalida"
    if fragment:
        assert fragment.lower() in response.json()["mensaje"].lower() or any(
            fragment.lower() in mensaje.lower()
            for mensaje in response.json()["detalle"].values()
        )


@pytest.mark.parametrize(
    ("lat", "lng", "status_code"),
    [
        (4.711, -74.071, 200),
        (91, 0, 400),
        (0, 181, 400),
        (None, 0, 400),
        (0, None, 400),
        ("nan", 0, 400),
        ("inf", 0, 400),
        ("no-numero", 0, 400),
    ],
)
def test_verificacion_valida_rangos_y_obligatoriedad(
    api_client: TestClient,
    lat: float | str | None,
    lng: float | str | None,
    status_code: int,
):
    params = {}
    if lat is not None:
        params["lat"] = lat
    if lng is not None:
        params["lng"] = lng
    response = api_client.get("/zonas/verificar", params=params)
    assert response.status_code == status_code
    if status_code == 200:
        assert set(response.json()) == {"permitida", "zonas"}
    else:
        assert response.json()["codigo"] == "parametros_invalidos"


def test_verificacion_considera_recargo_parqueo_y_bordes_sin_prohibir(
    api_client: TestClient,
):
    crear_zona(api_client, "Recargo", "recargo")
    crear_zona(api_client, "Parqueo", "parqueo")

    interior = api_client.get("/zonas/verificar", params={"lat": 4.711, "lng": -74.071})
    assert interior.json() == {
        "permitida": True,
        "zonas": [
            {"id": "1", "nombre": "Recargo", "tipo": "recargo"},
            {"id": "2", "nombre": "Parqueo", "tipo": "parqueo"},
        ],
    }

    borde = api_client.get("/zonas/verificar", params={"lat": 4.710, "lng": -74.072})
    assert borde.json()["permitida"] is True
    assert len(borde.json()["zonas"]) == 2

    fuera = api_client.get("/zonas/verificar", params={"lat": 4.8, "lng": -74.2})
    assert fuera.json() == {"permitida": True, "zonas": []}


def test_verificacion_en_zona_prohibida_devuelve_no_permitida(api_client: TestClient):
    prohibida = crear_zona(api_client, "Prohibida", "prohibida")
    response = api_client.get(
        "/zonas/verificar",
        params={"lat": 4.711, "lng": -74.071},
    )
    assert response.json() == {
        "permitida": False,
        "zonas": [{"id": prohibida["id"], "nombre": "Prohibida", "tipo": "prohibida"}],
    }


def test_coordenadas_no_numericas_o_no_finitas_se_rechazan(api_client: TestClient):
    no_numerica = deepcopy(POLIGONO)
    no_numerica["coordinates"][0][0][0] = "oeste"
    response = api_client.post(
        "/zonas",
        json={**zona(), "poligono": no_numerica},
    )
    assert response.status_code == 400
    assert response.json()["codigo"] == "solicitud_invalida"

    no_finita = (
        '{"nombre":"Zona","tipo":"parqueo","poligono":'
        '{"type":"Polygon","coordinates":[[[NaN,4],[-73,4],[-73,5],'
        '[-74,5],[NaN,4]]]}}'
    )
    response = api_client.post("/zonas", content=no_finita, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert response.json()["codigo"] == "solicitud_invalida"
