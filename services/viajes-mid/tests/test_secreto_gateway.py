"""El MID rechaza peticiones sin `X-Gateway-Secret` cuando está configurado."""

from __future__ import annotations

from fastapi.testclient import TestClient

from core.config import settings
from main import app


def test_sin_secreto_configurado_no_se_exige(monkeypatch):
    monkeypatch.setattr(settings, "gateway_secret", "")
    respuesta = TestClient(app).post("/viajes/iniciar", json={})
    # Llega a la validación del cuerpo (400), no a la del secreto.
    assert respuesta.status_code == 400


def test_secreto_configurado_rechaza_peticion_sin_cabecera(monkeypatch):
    monkeypatch.setattr(settings, "gateway_secret", "secreto-gw")
    respuesta = TestClient(app).post("/viajes/iniciar", json={})
    assert respuesta.status_code == 401
    assert respuesta.json()["codigo"] == "no_autorizado"


def test_secreto_configurado_acepta_cabecera_correcta(monkeypatch):
    monkeypatch.setattr(settings, "gateway_secret", "secreto-gw")
    respuesta = TestClient(app).post(
        "/viajes/iniciar",
        json={},
        headers={"X-Gateway-Secret": "secreto-gw"},
    )
    assert respuesta.status_code == 400


def test_health_es_publico(monkeypatch):
    monkeypatch.setattr(settings, "gateway_secret", "secreto-gw")
    assert TestClient(app).get("/health").status_code == 200
