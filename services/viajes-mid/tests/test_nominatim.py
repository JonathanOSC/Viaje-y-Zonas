from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from app.integrations.nominatim import NOMINATIM_ATTRIBUTION, NominatimAdapter

_RESPONSE = {
    "display_name": "Calle 1, Bogotá, Colombia",
    "address": {
        "road": "Calle 1",
        "neighbourhood": "La Candelaria",
        "suburb": "Santa Fe",
        "city": "Bogotá",
        "state": "Bogotá D.C.",
        "ISO3166-2-lvl4": "CO-DC",
        "region": "RAP (Especial) Central",
        "postcode": 110111,
        "country": "Colombia",
        "country_code": "co",
        # Valores no escalares/nulos: deben descartarse al aplanar el address.
        "coordinates": {"lat": 4.711, "lon": -74.071},
        "alt_names": ["Bogota", "Santafe"],
        "house_number": None,
    },
}


class FakeClock:
    def __init__(self) -> None:
        self.value = 100.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.value += seconds


def settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "nominatim_base_url": "https://nominatim.test",
        "nominatim_user_agent": "Viajes-y-Zonas-Test/1.0 (contact: test@example.org)",
        "nominatim_reverse_path": "/reverse",
        "nominatim_timeout_seconds": 0.5,
        "nominatim_max_retries": 2,
        "nominatim_retry_backoff_seconds": 0.1,
        "nominatim_min_interval_seconds": 1.0,
        "nominatim_cache_ttl_seconds": 60,
        "nominatim_cache_max_entries": 2,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_reverse_geocoding_mapea_respuesta_y_envia_identificacion():
    requests: list[httpx.Request] = []
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_RESPONSE)

    with NominatimAdapter(
        settings(nominatim_reverse_path="/custom-reverse"),
        transport=httpx.MockTransport(handler),
        clock=clock.now,
        sleeper=clock.sleep,
    ) as adapter:
        result = adapter.reverse(4.711, -74.071)

    assert result.status == "resolved"
    assert result.provider == "nominatim"
    assert result.display_name == _RESPONSE["display_name"]
    # Se conserva el bloque address completo: todas las claves escalares,
    # incluidas las estructuradas del punto consultado y las "extra".
    assert result.address == {
        "road": "Calle 1",
        "neighbourhood": "La Candelaria",
        "suburb": "Santa Fe",
        "city": "Bogotá",
        "state": "Bogotá D.C.",
        "ISO3166-2-lvl4": "CO-DC",
        "region": "RAP (Especial) Central",
        "postcode": "110111",  # numérico normalizado a string
        "country": "Colombia",
        "country_code": "co",
    }
    # Las estructuras anidadas y los nulos no caben en el mapeo plano.
    assert "coordinates" not in result.address
    assert "alt_names" not in result.address
    assert "house_number" not in result.address
    assert result.attribution == NOMINATIM_ATTRIBUTION
    assert requests[0].url.path == "/custom-reverse"
    assert requests[0].url.params["format"] == "jsonv2"
    assert requests[0].url.params["lat"] == "4.711"
    assert requests[0].url.params["lon"] == "-74.071"
    assert requests[0].headers["User-Agent"].startswith("Viajes-y-Zonas-Test")


def test_address_parcial_conserva_solo_las_claves_presentes():
    """Campos opcionales ausentes: el adaptador no inventa ni exige claves."""
    parcial = {
        "display_name": "Zona rural",
        "address": {
            "country": "Colombia",
            "country_code": "co",
            "ISO3166-2-lvl4": "CO-CUN",
        },
    }

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=parcial)

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
        clock=FakeClock().now,
        sleeper=FakeClock().sleep,
    ) as adapter:
        result = adapter.reverse(4.5, -74.2)

    assert result.status == "resolved"
    assert result.address == {
        "country": "Colombia",
        "country_code": "co",
        "ISO3166-2-lvl4": "CO-CUN",
    }


def test_resuelto_sin_bloque_address_devuelve_address_vacio():
    """Respuesta resuelta pero sin `address`: address vacío, sin fallar."""
    sin_address = {"display_name": "Punto en el mar"}

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=sin_address)

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
        clock=FakeClock().now,
        sleeper=FakeClock().sleep,
    ) as adapter:
        result = adapter.reverse(4.5, -74.2)

    assert result.status == "resolved"
    assert result.address == {}


def test_cache_evita_llamadas_repetidas_y_expira_por_ttl():
    clock = FakeClock()
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_RESPONSE)

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
        clock=clock.now,
        sleeper=clock.sleep,
    ) as adapter:
        first = adapter.reverse(4.711001, -74.071001)
        cached = adapter.reverse(4.711001, -74.071001)
        clock.value += 61
        expired = adapter.reverse(4.711001, -74.071001)

    assert first.status == cached.status == expired.status == "resolved"
    assert calls == 2


def test_timeout_reintenta_de_forma_limitada_y_devuelve_degradacion_sin_detalles():
    clock = FakeClock()
    requests = 0
    secret_provider_message = "secret-token at https://internal.example/private"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        raise httpx.ReadTimeout(secret_provider_message, request=request)

    with NominatimAdapter(
        settings(nominatim_max_retries=2),
        transport=httpx.MockTransport(handler),
        clock=clock.now,
        sleeper=clock.sleep,
    ) as adapter:
        result = adapter.reverse(4.711, -74.071)

    assert requests == 3
    assert result.status == "degraded"
    assert result.display_name is None
    assert result.address == {}
    assert secret_provider_message not in repr(result)


def test_error_del_proveedor_no_filtra_cuerpo_ni_reintenta_4xx():
    calls = 0
    provider_body = "api-key=private internal-host"

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(403, text=provider_body)

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
        clock=FakeClock().now,
        sleeper=FakeClock().sleep,
    ) as adapter:
        result = adapter.reverse(4.711, -74.071)

    assert calls == 1
    assert result.status == "degraded"
    assert provider_body not in repr(result)


def test_5xx_se_reintenta_y_429_se_degrada_sin_reintento():
    clock = FakeClock()
    calls_5xx = 0

    def temporary_failure(_: httpx.Request) -> httpx.Response:
        nonlocal calls_5xx
        calls_5xx += 1
        if calls_5xx == 1:
            return httpx.Response(503, text="internal provider detail")
        return httpx.Response(200, json=_RESPONSE)

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(temporary_failure),
        clock=clock.now,
        sleeper=clock.sleep,
    ) as adapter:
        result = adapter.reverse(4.711, -74.071)

    assert result.status == "resolved"
    assert calls_5xx == 2

    calls_429 = 0

    def rate_limited(_: httpx.Request) -> httpx.Response:
        nonlocal calls_429
        calls_429 += 1
        return httpx.Response(429, text="rate limit details")

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(rate_limited),
        clock=clock.now,
        sleeper=clock.sleep,
    ) as adapter:
        limited = adapter.reverse(4.711, -74.071)

    assert calls_429 == 1
    assert limited.status == "degraded"


def test_respeta_intervalo_y_limita_tamano_cache():
    clock = FakeClock()
    calls = 0
    config = settings(nominatim_cache_max_entries=1)

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_RESPONSE)

    with NominatimAdapter(
        config,
        transport=httpx.MockTransport(handler),
        clock=clock.now,
        sleeper=clock.sleep,
    ) as adapter:
        adapter.reverse(4.711, -74.071)
        adapter.reverse(4.712, -74.072)
        adapter.reverse(4.711, -74.071)

    assert calls == 3
    assert clock.value >= 102
    assert clock.sleeps and clock.sleeps[0] >= 1


def test_sin_resultado_se_marca_no_encontrado():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": "Unable to geocode"})

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
        clock=FakeClock().now,
        sleeper=FakeClock().sleep,
    ) as adapter:
        result = adapter.reverse(4.711, -74.071)

    assert result.status == "not_found"
    assert result.display_name is None


def test_error_no_reconocido_del_proveedor_se_marca_degradado():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": "Internal provider failure"})

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
        clock=FakeClock().now,
        sleeper=FakeClock().sleep,
    ) as adapter:
        result = adapter.reverse(4.711, -74.071)

    assert result.status == "degraded"
    assert result.display_name is None


@pytest.mark.parametrize(
    ("lat", "lon"),
    [(float("nan"), 0), (0, float("inf")), (91, 0), (0, 181)],
)
def test_rechaza_coordenadas_invalidas_sin_llamar_al_proveedor(lat: float, lon: float):
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json=_RESPONSE)

    with NominatimAdapter(
        settings(),
        transport=httpx.MockTransport(handler),
    ) as adapter:
        with pytest.raises(ValueError):
            adapter.reverse(lat, lon)

    assert calls == 0


def test_validacion_de_agente_y_configuracion_de_usuario_agent():
    with pytest.raises(ValueError, match="contacto"):
        Settings(
            _env_file=None,
            nominatim_base_url="https://nominatim.example.test",
            nominatim_user_agent="python-httpx",
            nominatim_reverse_path="/reverse",
        )


def test_url_base_debe_provenir_de_configuracion_externa(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("NOMINATIM_BASE_URL", raising=False)
    monkeypatch.delenv("nominatim_base_url", raising=False)

    with pytest.raises(ValueError, match="nominatim_base_url"):
        Settings(_env_file=None)


def test_configuracion_lee_variables_de_entorno_y_normaliza_url(
    monkeypatch: pytest.MonkeyPatch,
):
    values = {
        "NOMINATIM_BASE_URL": "https://nominatim.example.test/",
        "NOMINATIM_USER_AGENT": "Viajes-Test/1.0 (contact: test@example.org)",
        "NOMINATIM_REVERSE_PATH": "/lookup",
        "NOMINATIM_TIMEOUT_SECONDS": "2",
        "NOMINATIM_MAX_RETRIES": "1",
        "NOMINATIM_RETRY_BACKOFF_SECONDS": "0.1",
        "NOMINATIM_MIN_INTERVAL_SECONDS": "1.5",
        "NOMINATIM_CACHE_TTL_SECONDS": "60",
        "NOMINATIM_CACHE_MAX_ENTRIES": "25",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)

    configured = Settings(_env_file=None)

    assert configured.nominatim_base_url == "https://nominatim.example.test"
    assert configured.nominatim_reverse_path == "/lookup"
    assert configured.nominatim_timeout_seconds == 2
    assert configured.nominatim_max_retries == 1
    assert configured.nominatim_min_interval_seconds == 1.5
    assert configured.nominatim_cache_ttl_seconds == 60
    assert configured.nominatim_cache_max_entries == 25


def test_archivo_env_fallback_selecciona_env_o_env_example(
    monkeypatch: pytest.MonkeyPatch,
):
    env_files = Settings.model_config["env_file"]
    if not env_files:
        pytest.skip("La imagen del MID recibe la configuración por entorno, sin archivos .env.")

    repository_root = env_files[0].parent
    env_file = repository_root / ".env"
    env_example = repository_root / ".env.example"
    expected = (env_example, env_file) if env_file.is_file() else (env_example,)

    assert env_files == expected

    for name in (
        "NOMINATIM_BASE_URL",
        "NOMINATIM_USER_AGENT",
        "NOMINATIM_REVERSE_PATH",
    ):
        monkeypatch.delenv(name, raising=False)

    configured = Settings(_env_file=env_example)
    assert configured.nominatim_base_url == "https://nominatim.openstreetmap.org"
    assert configured.nominatim_reverse_path == "/reverse"
