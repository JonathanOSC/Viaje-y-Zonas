"""Dependencias HTTP compartidas."""

import secrets
from typing import Annotated

from fastapi import Header

from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.session import get_db


def require_gateway_secret(
    gateway_secret: Annotated[str | None, Header(alias="X-Gateway-Secret")] = None,
) -> None:
    expected_secret = get_settings().gateway_secret
    if not expected_secret:
        raise ApiError(
            503,
            "configuracion_incompleta",
            "El secreto interno del Gateway no está configurado.",
        )
    if gateway_secret is None or not secrets.compare_digest(gateway_secret, expected_secret):
        raise ApiError(
            401,
            "no_autorizado",
            "Falta una cabecera X-Gateway-Secret válida.",
        )


__all__ = ["get_db", "require_gateway_secret"]
