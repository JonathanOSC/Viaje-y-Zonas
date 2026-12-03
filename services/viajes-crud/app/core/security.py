from __future__ import annotations

import os
import secrets

from dotenv import load_dotenv
from fastapi import Depends
from fastapi.security import APIKeyHeader

from app.core.errors import ApiError

load_dotenv()

_gateway_secret_header = APIKeyHeader(
    name="X-Gateway-Secret",
    scheme_name="GatewaySecret",
    description="Cabecera interna que agrega el API Gateway. No es para clientes externos.",
    auto_error=False,
)


def require_gateway_secret(
    candidate: str | None = Depends(_gateway_secret_header),
) -> None:
    expected = os.getenv("GATEWAY_SECRET")
    if not expected or expected == "replace-me":
        raise ApiError(
            503,
            "gateway_no_configurado",
            "La clave interna del API Gateway no está configurada.",
        )
    if candidate is None or not secrets.compare_digest(
        candidate.encode("utf-8"),
        expected.encode("utf-8"),
    ):
        raise ApiError(
            401,
            "no_autorizado",
            "La cabecera X-Gateway-Secret está ausente o no es válida.",
        )
