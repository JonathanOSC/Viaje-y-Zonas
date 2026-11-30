"""Configuración del servicio CRUD de Viajes y zonas."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = (
        "postgresql+psycopg2://viajes_zonas:viajes_zonas_dev@localhost:5433/viajes_zonas"
    )
    gateway_secret: str | None = None


def get_settings() -> Settings:
    return Settings()
