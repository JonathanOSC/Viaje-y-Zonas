"""Configuración del servicio MID de Viajes (iniciar/finalizar viaje).

Consume APIs de Cuentas y Flota a través del gateway.
No almacena datos propios de usuarios, billeteras ni vehículos.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
_ENV_FILES = tuple(
    path
    for path in (
        _REPOSITORY_ROOT / ".env.example",
        _REPOSITORY_ROOT / ".env",
    )
    if path.is_file()
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --------------------------------------------------------
    # PERSISTENCIA
    # --------------------------------------------------------

    # El MID puede leer viajes/zonas si necesita.
    # Los adaptadores de salida no dependen directamente de la BD.
    database_url: str = ""
    database_ssl_mode: str = "prefer"
    app_env: str = "local"
    api_mid_port: int = 8101

    # --------------------------------------------------------
    # REGLAS DE NEGOCIO
    # --------------------------------------------------------

    saldo_minimo: int = 5000
    bateria_minima: int = 15
    tarifa_desbloqueo: int = 1000
    tarifa_por_minuto: int = 350
    recargo_zona_pct: int = 20
    descuento_primer_viaje_pct: int = 50
    # Consumo de batería estimado por minuto de viaje (regla de la guía del clúster:
    # bateria_final = bateria - minutos * 0.5), acotado a [0, 100].
    consumo_bateria_por_minuto: float = 0.5

    # --------------------------------------------------------
    # API GATEWAY - OAUTH2 CLIENT CREDENTIALS
    # --------------------------------------------------------

    gateway_url: str = "https://rodar-api-gateway.azure-api.net"
    gateway_client_id: str = "mid-viajes"
    gateway_client_secret: str = "replace-me"
    # Vacío = el gateway no usa OAuth2 (el API Management actual del clúster no
    # tiene ruta /token): no se pide token ni se envía `Authorization`. Si se
    # configura y el gateway responde 404 en esa ruta, se trata igual.
    gateway_token_url: str = ""
    # Llave de suscripción de Azure API Management (`Ocp-Apim-Subscription-Key`).
    # Solo se envía si se configura (cuando el líder del gateway active suscripciones).
    gateway_subscription_key: str = ""

    # Secreto que el gateway agrega como `X-Gateway-Secret` al llamar a este MID.
    # Si está vacío (o es un valor de ejemplo) no se exige, para no romper
    # despliegues que aún no lo configuran.
    gateway_secret: str = Field(
        default="",
        validation_alias=AliasChoices("VIAJES_MID_GATEWAY_SECRET", "GATEWAY_SECRET"),
    )

    # Alcances solicitados al Gateway.
    # NOTA: 'viajes:leer' y 'zonas:leer' deben estar concedidos a la cuenta
    # 'mid-viajes' en clientes.catalogo.json del gateway; si no, el token da
    # 400 invalid_scope. Coordinar con el líder del gateway.
    token_scope: str = (
        "usuarios:leer billetera:escribir "
        "vehiculos:leer vehiculos:escribir "
        "viajes:leer viajes:escribir zonas:leer"
    )

    # Renovación anticipada del token
    token_renew_leeway_s: int = 60

    # Alcances por operación
    scope_billetera_leer: str = "usuarios:leer"
    scope_liquidar: str = "billetera:escribir"
    scope_vehiculo_leer: str = "vehiculos:leer"
    scope_vehiculo_escribir: str = "vehiculos:escribir"
    scope_viaje_leer: str = "viajes:leer"
    scope_viaje_escribir: str = "viajes:escribir"
    scope_zona_leer: str = "zonas:leer"

    # --------------------------------------------------------
    # TRANSPORTE HTTP
    # --------------------------------------------------------

    http_timeout_s: float = 15.0
    http_max_reintentos: int = 2
    http_backoff_s: float = 0.2

    # --------------------------------------------------------
    # SERVICIOS INTEGRADOS A TRAVÉS DEL GATEWAY
    # --------------------------------------------------------

    # Prefijos publicados en el API Management del clúster
    # (https://rodar-api-gateway.azure-api.net):
    #   /cuentas      -> CRUD de Cuentas (billetera, liquidaciones pendientes)
    #   /liquidacion  -> MID de Cuentas (POST /liquidaciones con viajeId)
    #   /flota        -> CRUD de Flota
    #   /viajes       -> CRUD propio de Viajes y zonas (/viajes, /zonas)
    cuentas_url: str = "https://rodar-api-gateway.azure-api.net/cuentas"
    cuentas_mid_url: str = "https://rodar-api-gateway.azure-api.net/liquidacion"
    flota_url: str = "https://rodar-api-gateway.azure-api.net/flota"
    viajes_url: str = "https://rodar-api-gateway.azure-api.net/viajes"

    @property
    def token_scope_normalizado(self) -> str:
        """Devuelve los alcances separados por espacio (formato OAuth2)."""
        return " ".join(self.token_scope.replace(",", " ").split())

    # --------------------------------------------------------
    # POSTGRESQL
    # --------------------------------------------------------

    @property
    def connect_args(self) -> dict:
        args: dict = {}
        if self.database_ssl_mode:
            args["sslmode"] = self.database_ssl_mode
        return args

    # --------------------------------------------------------
    # NOMINATIM / OPENSTREETMAP
    # --------------------------------------------------------

    nominatim_base_url: str
    nominatim_user_agent: str
    nominatim_reverse_path: str

    nominatim_timeout_seconds: float = Field(gt=0, le=30)
    nominatim_max_retries: int = Field(ge=0, le=5)
    nominatim_retry_backoff_seconds: float = Field(ge=0, le=5)
    nominatim_min_interval_seconds: float = Field(ge=1, le=60)
    nominatim_cache_ttl_seconds: int = Field(ge=0, le=604800)
    nominatim_cache_max_entries: int = Field(ge=1, le=10000)

    @field_validator("nominatim_base_url")
    @classmethod
    def validar_url_base(cls, value: str) -> str:
        parsed = urlsplit(value)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "NOMINATIM_BASE_URL debe ser una URL HTTP(S) base válida."
            )

        return value.rstrip("/")

    @field_validator("nominatim_reverse_path")
    @classmethod
    def validar_ruta_reverse(cls, value: str) -> str:
        parsed = urlsplit(value)

        if (
            not value.startswith("/")
            or value.startswith("//")
            or parsed.scheme
            or parsed.netloc
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "NOMINATIM_REVERSE_PATH debe ser una ruta local absoluta sin query."
            )

        return value

    @field_validator("nominatim_user_agent")
    @classmethod
    def validar_user_agent(cls, value: str) -> str:
        value = value.strip()

        if (
            not value
            or "\r" in value
            or "\n" in value
            or ("@" not in value and "contact:" not in value.casefold())
        ):
            raise ValueError(
                "NOMINATIM_USER_AGENT debe identificar el proyecto e incluir un contacto."
            )

        return value


settings = Settings()