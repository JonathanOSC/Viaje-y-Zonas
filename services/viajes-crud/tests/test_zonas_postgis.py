from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.db.seed import PUNTOS_DE_PRUEBA, sembrar
from app.core.security import require_gateway_secret
from app.db.session import get_db
from app.main import app

pytestmark = pytest.mark.db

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


@pytest.fixture
def postgis_client(engine) -> Generator[TestClient, None, None]:
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def database_session() -> Generator[Session, None, None]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = database_session
    app.dependency_overrides[require_gateway_secret] = lambda: None
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def crear_zona(client: TestClient, nombre: str, tipo: str) -> dict:
    response = client.post(
        "/zonas",
        json={"nombre": nombre, "tipo": tipo, "poligono": POLIGONO},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_postgis_prohibe_solo_cuando_coincide_zona_prohibida(
    postgis_client: TestClient,
):
    ready = postgis_client.get("/ready")
    assert ready.status_code == 200
    assert ready.json()["status"] == "READY"

    prohibida = crear_zona(postgis_client, "Zona prohibida", "prohibida")

    dentro = postgis_client.get(
        "/zonas/verificar",
        params={"lat": 4.711, "lng": -74.071},
    )
    assert dentro.status_code == 200
    assert dentro.json() == {
        "permitida": False,
        "zonas": [
            {
                "id": prohibida["id"],
                "nombre": "Zona prohibida",
                "tipo": "prohibida",
            }
        ],
    }

    fuera = postgis_client.get(
        "/zonas/verificar",
        params={"lat": 4.8, "lng": -74.2},
    )
    assert fuera.status_code == 200
    assert fuera.json() == {"permitida": True, "zonas": []}


def test_postgis_incluye_el_borde_del_poligono(postgis_client: TestClient):
    crear_zona(postgis_client, "Zona de borde", "parqueo")
    response = postgis_client.get(
        "/zonas/verificar",
        params={"lat": 4.710, "lng": -74.072},
    )
    assert response.status_code == 200
    assert response.json()["permitida"] is True
    assert response.json()["zonas"][0]["nombre"] == "Zona de borde"


@pytest.mark.parametrize("tipo", ["recargo", "parqueo"])
def test_postgis_recargo_y_parqueo_no_prohiben(
    postgis_client: TestClient,
    tipo: str,
):
    zona = crear_zona(postgis_client, f"Zona {tipo}", tipo)
    response = postgis_client.get(
        "/zonas/verificar",
        params={"lat": 4.711, "lng": -74.071},
    )
    assert response.status_code == 200
    assert response.json() == {
        "permitida": True,
        "zonas": [{"id": zona["id"], "nombre": f"Zona {tipo}", "tipo": tipo}],
    }


def test_postgis_rechaza_hueco_fuera_del_anillo_exterior(
    postgis_client: TestClient,
):
    poligono_invalido = {
        "type": "Polygon",
        "coordinates": [
            [
                [-74.072, 4.710],
                [-74.070, 4.710],
                [-74.070, 4.712],
                [-74.072, 4.712],
                [-74.072, 4.710],
            ],
            [
                [-74.069, 4.710],
                [-74.068, 4.710],
                [-74.068, 4.711],
                [-74.069, 4.711],
                [-74.069, 4.710],
            ],
        ],
    }
    response = postgis_client.post(
        "/zonas",
        json={
            "nombre": "Polígono inválido",
            "tipo": "parqueo",
            "poligono": poligono_invalido,
        },
    )
    assert response.status_code == 400
    assert response.json()["codigo"] == "geometria_invalida"
    assert response.json()["detalle"]["razon"]


@pytest.mark.parametrize(
    "punto",
    PUNTOS_DE_PRUEBA,
    ids=[punto["caso"] for punto in PUNTOS_DE_PRUEBA],
)
def test_endpoint_verifica_las_zonas_semilla_acordadas_con_flota(
    postgis_client: TestClient,
    engine,
    punto: dict,
):
    assert sembrar(engine) == 4
    response = postgis_client.get(
        "/zonas/verificar",
        params={"lat": punto["lat"], "lng": punto["lng"]},
    )
    assert response.status_code == 200
    assert set(response.json()) == {"permitida", "zonas"}
    assert response.json()["permitida"] is punto["permitida"]
    assert [zona["nombre"] for zona in response.json()["zonas"]] == punto["zonas"]
