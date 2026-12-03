from __future__ import annotations

import math
import time
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import Callable, Literal, Mapping

import httpx

from app.core.config import Settings

NOMINATIM_ATTRIBUTION = "© OpenStreetMap contributors"


def _normalizar_address(raw_address: object) -> dict[str, str]:
    """Conserva el bloque `address` completo de Nominatim.

    Mantiene **todas** las claves presentes (incluidas `ISO3166-2-lvl4`,
    `region`, `neighbourhood`, `suburb`, etc.), normalizando a `str` cualquier
    valor escalar (p. ej. un `postcode` numérico) y descartando solo las claves
    cuyo valor sea una estructura anidada (dict/list) o nula, que no caben en un
    mapeo plano de dirección.
    """
    if not isinstance(raw_address, dict):
        return {}

    address: dict[str, str] = {}
    for key, value in raw_address.items():
        if not isinstance(key, str):
            continue
        if isinstance(value, str):
            address[key] = value
        elif isinstance(value, bool):
            # bool es subclase de int; se trata como escalar textual explícito.
            address[key] = "true" if value else "false"
        elif isinstance(value, (int, float)):
            if isinstance(value, float) and not math.isfinite(value):
                continue
            address[key] = str(value)
        # dict, list, None y otros tipos no escalares se descartan.
    return address


@dataclass(frozen=True, slots=True)
class ReverseGeocodeResult:
    status: Literal["resolved", "not_found", "degraded"]
    provider: Literal["nominatim"]
    display_name: str | None
    address: Mapping[str, str]
    attribution: str | None


class NominatimAdapter:
    """Cliente reverse-geocoding con límites, caché y degradación segura."""

    def __init__(
        self,
        config: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config if config is not None else Settings()
        self._clock = clock
        self._sleep = sleeper
        self._client = httpx.Client(
            base_url=f"{self.config.nominatim_base_url}/",
            headers={
                "User-Agent": self.config.nominatim_user_agent,
                "Accept": "application/json",
                "Accept-Language": "es",
            },
            timeout=self.config.nominatim_timeout_seconds,
            transport=transport,
        )
        self._cache: OrderedDict[
            tuple[float, float],
            tuple[float, ReverseGeocodeResult],
        ] = OrderedDict()
        self._cache_lock = Lock()
        self._rate_limit_lock = Lock()
        self._last_request_at: float | None = None

    def reverse(self, lat: float, lon: float) -> ReverseGeocodeResult:
        self._validar_coordenadas(lat, lon)
        cache_key = (lat, lon)

        cached = self._obtener_cache(cache_key)
        if cached is not None:
            return self._copiar(cached)

        response = self._solicitar(lat, lon)
        if response is None:
            return self._resultado_degradado()

        try:
            payload = response.json()
        except ValueError:
            return self._resultado_degradado()

        if not isinstance(payload, dict):
            return self._resultado_degradado()
        if "error" in payload:
            provider_error = payload["error"]
            if (
                isinstance(provider_error, str)
                and provider_error.strip().casefold().startswith("unable to geocode")
            ):
                return self._guardar_cache(
                    cache_key,
                    ReverseGeocodeResult(
                        status="not_found",
                        provider="nominatim",
                        display_name=None,
                        address={},
                        attribution=None,
                    ),
                )
            return self._resultado_degradado()

        display_name = payload.get("display_name")
        if not isinstance(display_name, str) or not display_name.strip():
            return self._resultado_degradado()

        address = _normalizar_address(payload.get("address"))
        result = ReverseGeocodeResult(
            status="resolved",
            provider="nominatim",
            display_name=display_name,
            address=address,
            attribution=NOMINATIM_ATTRIBUTION,
        )
        return self._guardar_cache(cache_key, result)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> NominatimAdapter:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @staticmethod
    def _validar_coordenadas(lat: float, lon: float) -> None:
        if (
            isinstance(lat, bool)
            or isinstance(lon, bool)
            or not isinstance(lat, (int, float))
            or not isinstance(lon, (int, float))
            or not math.isfinite(lat)
            or not math.isfinite(lon)
            or not -90 <= lat <= 90
            or not -180 <= lon <= 180
        ):
            raise ValueError("Las coordenadas deben estar dentro de los rangos WGS84.")

    def _solicitar(self, lat: float, lon: float) -> httpx.Response | None:
        for attempt in range(self.config.nominatim_max_retries + 1):
            self._esperar_limite()
            try:
                response = self._client.get(
                    self.config.nominatim_reverse_path,
                    params={
                        "format": "jsonv2",
                        "lat": lat,
                        "lon": lon,
                        "addressdetails": 1,
                    },
                )
            except httpx.TransportError:
                if attempt < self.config.nominatim_max_retries:
                    self._sleep(self._backoff(attempt))
                    continue
                return None

            if response.status_code == 429:
                return None
            if response.status_code >= 500:
                if attempt < self.config.nominatim_max_retries:
                    self._sleep(self._backoff(attempt))
                    continue
                return None
            if response.status_code != 200:
                return None
            return response
        return None

    def _esperar_limite(self) -> None:
        with self._rate_limit_lock:
            now = self._clock()
            if self._last_request_at is not None:
                elapsed = now - self._last_request_at
                delay = self.config.nominatim_min_interval_seconds - elapsed
                if delay > 0:
                    self._sleep(delay)
            self._last_request_at = self._clock()

    def _backoff(self, attempt: int) -> float:
        return min(
            self.config.nominatim_retry_backoff_seconds * (2**attempt),
            5.0,
        )

    def _obtener_cache(
        self,
        key: tuple[float, float],
    ) -> ReverseGeocodeResult | None:
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, result = entry
            if expires_at <= self._clock():
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return result

    def _guardar_cache(
        self,
        key: tuple[float, float],
        result: ReverseGeocodeResult,
    ) -> ReverseGeocodeResult:
        if self.config.nominatim_cache_ttl_seconds == 0:
            return self._copiar(result)
        with self._cache_lock:
            self._cache[key] = (
                self._clock() + self.config.nominatim_cache_ttl_seconds,
                result,
            )
            self._cache.move_to_end(key)
            while len(self._cache) > self.config.nominatim_cache_max_entries:
                self._cache.popitem(last=False)
        return self._copiar(result)

    @staticmethod
    def _copiar(result: ReverseGeocodeResult) -> ReverseGeocodeResult:
        return ReverseGeocodeResult(
            status=result.status,
            provider=result.provider,
            display_name=result.display_name,
            address=dict(result.address),
            attribution=result.attribution,
        )

    @staticmethod
    def _resultado_degradado() -> ReverseGeocodeResult:
        return ReverseGeocodeResult(
            status="degraded",
            provider="nominatim",
            display_name=None,
            address={},
            attribution=None,
        )
