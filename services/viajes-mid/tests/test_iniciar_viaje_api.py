from __future__ import annotations

from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.routers.viajes import get_service
from main import app


@pytest.fixture
def api_client():
    service = Mock()
    app.dependency_overrides[get_service] = lambda: service
    with TestClient(app) as client:
        yield client, service
    app.dependency_overrides.clear()


def test_post_iniciar_responde_201_con_viaje_y_vehiculo(api_client):
    client, service = api_client
    service.iniciar_viaje.return_value = {
        "viaje": {
            "id": 42,
            "usuarioId": "1000000002",
            "vehiculoId": "veh-0001",
            "estado": "iniciado",
            "inicioEn": "2026-11-30T23:00:00Z",
            "finEn": None,
            "origen": {"type": "Point", "coordinates": [-74.0721, 4.711]},
            "destino": None,
            "minutos": None,
            "zonaDestinoId": None,
        },
        "vehiculo": {"id": "veh-0001", "estado": "en_viaje"},
    }

    response = client.post(
        "/viajes/iniciar",
        json={"usuarioId": "1000000002", "vehiculoId": "veh-0001"},
    )

    assert response.status_code == 201
    assert response.json()["viaje"]["id"] == 42
    assert response.json()["vehiculo"] == {
        "id": "veh-0001",
        "estado": "en_viaje",
    }
    service.iniciar_viaje.assert_called_once_with("1000000002", "veh-0001")


def test_post_iniciar_devuelve_error_comun_top_level(api_client):
    client, service = api_client
    service.iniciar_viaje.side_effect = HTTPException(
        status_code=409,
        detail={
            "codigo": "saldo_insuficiente",
            "mensaje": "Saldo insuficiente.",
            "detalle": {},
        },
    )

    response = client.post(
        "/viajes/iniciar",
        json={"usuarioId": "1000000002", "vehiculoId": "veh-0001"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "codigo": "saldo_insuficiente",
        "mensaje": "Saldo insuficiente.",
        "detalle": {},
    }


def test_post_iniciar_rechaza_ids_vacios_con_error_comun(api_client):
    client, service = api_client

    response = client.post(
        "/viajes/iniciar",
        json={"usuarioId": " ", "vehiculoId": "veh-0001"},
    )

    assert response.status_code == 400
    assert response.json()["codigo"] == "solicitud_invalida"
    service.iniciar_viaje.assert_not_called()
