"""Configuracion de pruebas del MID de Viajes.

Las pruebas de los adaptadores de salida NO usan red: montan un
`httpx.MockTransport` que responde segun la ruta solicitada. Asi se validan
token, reintentos, 401/403 y traduccion de errores de forma determinista.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# El codigo del MID usa imports absolutos desde app/ (ver main.py).
_APP_DIR = Path(__file__).resolve().parents[1] / "app"
if str(_APP_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_DIR))


@pytest.fixture(autouse=True)
def _config_gateway(monkeypatch):
    """Fija valores de gateway deterministas para las pruebas."""
    from core.config import settings

    monkeypatch.setattr(settings, "gateway_url", "https://gw.test", raising=False)
    monkeypatch.setattr(settings, "gateway_token_url", "https://gw.test/token", raising=False)
    monkeypatch.setattr(settings, "cuentas_url", "https://gw.test/cuentas", raising=False)
    monkeypatch.setattr(settings, "flota_url", "https://gw.test/flota", raising=False)
    monkeypatch.setattr(settings, "viajes_url", "https://gw.test/viajes", raising=False)
    monkeypatch.setattr(
        settings, "cuentas_mid_url", "https://gw.test/liquidacion", raising=False
    )
    monkeypatch.setattr(settings, "gateway_subscription_key", "", raising=False)
    monkeypatch.setattr(settings, "gateway_secret", "", raising=False)
    monkeypatch.setattr(settings, "gateway_client_id", "mid-viajes", raising=False)
    monkeypatch.setattr(settings, "gateway_client_secret", "secreto-prueba", raising=False)
    monkeypatch.setattr(
        settings,
        "token_scope",
        "usuarios:leer billetera:escribir vehiculos:leer vehiculos:escribir viajes:escribir",
        raising=False,
    )
    monkeypatch.setattr(settings, "http_backoff_s", 0.0, raising=False)
    monkeypatch.setattr(settings, "http_max_reintentos", 2, raising=False)
    yield
