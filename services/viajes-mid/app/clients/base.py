"""Transporte HTTP comun para los adaptadores de salida del MID.

Centraliza las garantias que pide el Issue #6 para cualquier llamada
consumidor -> gateway:

- Inyecta el Bearer token del gateway (OAuth2 client credentials).
- Aplica timeout y reintentos limitados ante fallos transitorios
  (errores de red y 5xx), con backoff.
- Ante 401 renueva el token y reintenta UNA vez.
- Ante 403 no reintenta (falta de alcance: reintentar no ayuda).
- Traduce cualquier fallo remoto al error comun del clúster
  (`IntegrationError`) sin filtrar secretos ni cabeceras internas.

El consumidor NO envia `X-Gateway-Secret`: esa cabecera la agrega el gateway
al invocar nuestros servicios. Enviarla seria exponer un secreto interno
(y el gateway la descarta de todos modos).
"""

from __future__ import annotations

import logging
import time
from typing import Any, Mapping, Optional

import httpx

from core.config import settings
from core.errors import IntegrationError


logger = logging.getLogger(__name__)


class GatewayAuth:
    """Obtiene, cachea y renueva el token OAuth2 del gateway.

    Guarda el token hasta su vencimiento (`expires_in`) y lo renueva de forma
    anticipada con un margen (`token_renew_leeway_s`), tal como recomienda la
    guia de consumo del gateway ("cachee el token y renuevelo ~1 min antes").
    """

    def __init__(self, client: httpx.Client):
        self._client = client
        self._token: Optional[str] = None
        self._expira_en: float = 0.0  # epoch (segundos) de vencimiento efectivo
        # True cuando el gateway respondio 404 en la ruta de token: no usa OAuth2.
        self._sin_oauth = False

    @property
    def habilitado(self) -> bool:
        """El gateway usa OAuth2 si hay ruta de token y no respondio 404."""
        return bool(settings.gateway_token_url.strip()) and not self._sin_oauth

    def _vigente(self) -> bool:
        return bool(self._token) and time.monotonic() < self._expira_en

    def get_token(self, *, forzar: bool = False) -> Optional[str]:
        """Devuelve un token valido, o None si el gateway no usa OAuth2.

        Pide uno nuevo si expiro o si `forzar`.
        """
        if not self.habilitado:
            return None
        if not forzar and self._vigente():
            return self._token  # type: ignore[return-value]
        return self._solicitar_token()

    def invalidar(self) -> None:
        """Descarta el token en cache (se usa tras un 401)."""
        self._token = None
        self._expira_en = 0.0

    def _solicitar_token(self) -> Optional[str]:
        try:
            resp = self._client.post(
                settings.gateway_token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": settings.gateway_client_id,
                    "client_secret": settings.gateway_client_secret,
                    "scope": settings.token_scope_normalizado,
                },
                timeout=settings.http_timeout_s,
            )
        except httpx.TimeoutException as exc:
            logger.warning(
                "Timeout al solicitar token al gateway.",
                extra={"tipo_error": type(exc).__name__},
            )
            raise IntegrationError(
                codigo="gateway_timeout",
                mensaje="El gateway no respondio a tiempo al solicitar el token",
                status=504,
            ) from exc
        except httpx.HTTPError as exc:
            logger.error(
                "Fallo de red al solicitar token al gateway.",
                extra={"tipo_error": type(exc).__name__},
            )
            raise IntegrationError(
                codigo="gateway_no_disponible",
                mensaje="No se pudo contactar el gateway para obtener el token",
                status=503,
            ) from exc

        if resp.status_code == 404:
            # El gateway no publica una ruta de token (p. ej. Azure API
            # Management sin OAuth2): se sigue sin Bearer.
            logger.warning(
                "El gateway no tiene ruta de token (404); se continua sin OAuth2."
            )
            self._sin_oauth = True
            self.invalidar()
            return None

        if resp.status_code != 200:
            try:
                oauth_error = resp.json().get("error")
            except (ValueError, AttributeError):
                oauth_error = None

            if resp.status_code == 400 and oauth_error == "invalid_scope":
                raise IntegrationError(
                    codigo="alcance_token_invalido",
                    mensaje="El gateway no permite uno o mas scopes solicitados",
                    status=502,
                    detalle={"error": oauth_error},
                )
            if resp.status_code == 401 and oauth_error == "invalid_client":
                raise IntegrationError(
                    codigo="credenciales_gateway_invalidas",
                    mensaje="El gateway rechazo las credenciales del cliente",
                    status=502,
                    detalle={"error": oauth_error},
                )

            # No se filtra el cuerpo completo del gateway.
            raise IntegrationError(
                codigo="token_rechazado",
                mensaje="El gateway rechazo la solicitud de token",
                status=502,
            )

        try:
            datos = resp.json()
            token = datos["access_token"]
            expires_in = int(datos.get("expires_in", 900))
        except (ValueError, KeyError, TypeError) as exc:
            raise IntegrationError(
                codigo="token_invalido",
                mensaje="La respuesta de token del gateway no tiene el formato esperado",
                status=502,
            ) from exc

        margen = min(settings.token_renew_leeway_s, max(expires_in - 1, 0))
        self._token = token
        self._expira_en = time.monotonic() + (expires_in - margen)
        return token


# Codigos que, generados por el gateway, no traen cuerpo JSON (limitacion de
# KrakenD Community). El MID depende del status, no del cuerpo.
_TRADUCCION_STATUS = {
    400: ("peticion_invalida", "La peticion al servicio remoto es invalida", 400),
    403: ("sin_alcance", "El token no tiene el alcance requerido para la ruta", 403),
    404: ("no_encontrado", "El recurso remoto no existe", 404),
    405: ("metodo_no_permitido", "Metodo no permitido en la ruta remota", 502),
    409: ("conflicto", "Conflicto en el servicio remoto", 409),
    429: ("limite_peticiones", "Se supero el limite de peticiones del gateway", 503),
}


class BaseGatewayClient:
    """Base de los clientes que consumen servicios a traves del gateway."""

    def __init__(self, client: httpx.Client, auth: GatewayAuth, base_url: str):
        self._client = client
        self._auth = auth
        self._base_url = base_url.rstrip("/")

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{path.lstrip('/')}"

    def request(
        self,
        metodo: str,
        path: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        json: Optional[Any] = None,
        reintentar_transitorios: bool = True,
    ) -> Any:
        """Ejecuta una llamada resiliente y devuelve el JSON de respuesta.

        Reglas del Issue #6:
        - 401: renueva el token y reintenta una sola vez.
        - 403: no reintenta.
        - Fallos transitorios (red, 5xx): reintenta hasta `http_max_reintentos`.
        - Cualquier fallo se traduce a `IntegrationError`.
        """
        url = self._url(path)
        intentos_transitorios = 0
        ya_renovo_por_401 = False

        while True:
            token = self._auth.get_token()
            headers: dict[str, str] = {}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if settings.gateway_subscription_key:
                headers["Ocp-Apim-Subscription-Key"] = settings.gateway_subscription_key
            try:
                resp = self._client.request(
                    metodo,
                    url,
                    params=params,
                    json=json,
                    headers=headers,
                    timeout=settings.http_timeout_s,
                )
            except httpx.TimeoutException as exc:
                intentos_transitorios += 1
                if (
                    not reintentar_transitorios
                    or intentos_transitorios > settings.http_max_reintentos
                ):
                    raise IntegrationError(
                        codigo="timeout_remoto",
                        mensaje="El servicio remoto no respondio a tiempo",
                        status=504,
                    ) from exc
                self._esperar(intentos_transitorios)
                continue
            except httpx.HTTPError as exc:
                intentos_transitorios += 1
                if (
                    not reintentar_transitorios
                    or intentos_transitorios > settings.http_max_reintentos
                ):
                    raise IntegrationError(
                        codigo="error_red",
                        mensaje="No se pudo contactar el servicio remoto",
                        status=503,
                    ) from exc
                self._esperar(intentos_transitorios)
                continue

            codigo = resp.status_code

            if codigo == 401:
                # Token vencido o invalido: renovar y reintentar una sola vez.
                # Sin OAuth2 no hay token que renovar.
                if ya_renovo_por_401 or not self._auth.habilitado:
                    raise IntegrationError(
                        codigo="no_autorizado",
                        mensaje="El gateway rechazo el token tras renovarlo",
                        status=502,
                    )
                ya_renovo_por_401 = True
                self._auth.invalidar()
                self._auth.get_token(forzar=True)
                continue

            if codigo >= 500:
                # Transitorio del lado del servidor/gateway: reintentar limitado.
                intentos_transitorios += 1
                if (
                    not reintentar_transitorios
                    or intentos_transitorios > settings.http_max_reintentos
                ):
                    raise IntegrationError(
                        codigo="servicio_no_disponible",
                        mensaje="El servicio remoto no esta disponible",
                        status=503,
                    )
                self._esperar(intentos_transitorios)
                continue

            if codigo in _TRADUCCION_STATUS:
                cod, msg, status = _TRADUCCION_STATUS[codigo]
                raise IntegrationError(
                    codigo=cod,
                    mensaje=msg,
                    status=status,
                    detalle=self._detalle_seguro(resp),
                )

            if codigo >= 400:
                raise IntegrationError(
                    codigo="error_remoto",
                    mensaje="Error no esperado del servicio remoto",
                    status=502,
                    detalle={"status": codigo},
                )

            return self._cuerpo(resp)

    @staticmethod
    def _esperar(intento: int) -> None:
        time.sleep(settings.http_backoff_s * intento)

    @staticmethod
    def _cuerpo(resp: httpx.Response) -> Any:
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError:
            return {}

    @staticmethod
    def _detalle_seguro(resp: httpx.Response) -> dict[str, Any]:
        """Extrae solo el 'codigo' del error remoto, nunca cabeceras ni token."""
        try:
            cuerpo = resp.json()
        except ValueError:
            return {}
        if isinstance(cuerpo, dict) and "codigo" in cuerpo:
            return {"codigo_remoto": cuerpo["codigo"]}
        return {}
