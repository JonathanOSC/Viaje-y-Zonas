from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPOSITORY_ROOT = Path(__file__).resolve().parents[4]
_ENV_FILE = _REPOSITORY_ROOT / ".env"
if not _ENV_FILE.is_file():
    _ENV_FILE = _REPOSITORY_ROOT / ".env.example"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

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
            raise ValueError("NOMINATIM_BASE_URL debe ser una URL HTTP(S) base válida.")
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

