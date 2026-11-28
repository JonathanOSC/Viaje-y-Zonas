"""Configuración del servicio MID de Viajes (iniciar/finalizar viaje).

Consume APIs de Cuentas y Flota a través del gateway.
No almacena datos propios de usuarios, billeteras ni vehículos.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Persistencia (el MID también puede leer viajes/zonas si necesita).
    # Vacío por defecto: los adaptadores de salida no dependen de la BD.
    database_url: str = ""
    database_ssl_mode: str = "prefer"
    app_env: str = "local"
    api_mid_port: int = 8101

    # Reglas de negocio
    saldo_minimo: int = 5000
    bateria_minima: int = 15
    tarifa_desbloqueo: int = 1000
    tarifa_por_minuto: int = 350
    recargo_zona_pct: int = 20
    descuento_primer_viaje_pct: int = 50

    # API Gateway (OAuth2 client credentials)
    gateway_url: str = "https://gateway.example.test"
    gateway_client_id: str = "viajes-mid-client"
    gateway_client_secret: str = "replace-me"
    gateway_token_url: str = "https://gateway.example.test/token"
    # Alcance total que pide el MID de Viajes al gateway (separado por comas o espacios).
    token_scope: str = "usuarios:leer billetera:escribir vehiculos:leer vehiculos:escribir"
    # Segundos antes del vencimiento del token en los que se renueva de forma anticipada.
    token_renew_leeway_s: int = 60

    # Alcances por operación (declarados; el gateway los exige por ruta).
    scope_billetera_leer: str = "usuarios:leer"
    scope_liquidar: str = "billetera:escribir"
    scope_vehiculo_leer: str = "vehiculos:leer"
    scope_vehiculo_escribir: str = "vehiculos:escribir"

    # Transporte HTTP: tiempo máximo de espera y reintentos de fallos transitorios.
    # Alineado con el estándar del clúster (CRUD y MID de Flota): 3s / 2 / 0.2.
    http_timeout_s: float = 3.0
    http_max_reintentos: int = 2
    http_backoff_s: float = 0.2

    # URLs públicas de los servicios integrados (a través del gateway).
    # Ninguna URL de otro servicio va escrita en duro en el código.
    cuentas_url: str = "https://gateway.example.test/cuentas"
    flota_url: str = "https://gateway.example.test/flota"

    @property
    def token_scope_normalizado(self) -> str:
        """Devuelve los alcances separados por espacio (formato OAuth2)."""
        return " ".join(self.token_scope.replace(",", " ").split())

    @property
    def connect_args(self) -> dict:
        args: dict = {}
        if self.database_ssl_mode:
            args["sslmode"] = self.database_ssl_mode
        return args


settings = Settings()
