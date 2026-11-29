"""Error comun del clúster y la excepcion de integracion del MID.

Formato de error acordado en el clúster Rodar:
    { "codigo": "...", "mensaje": "...", "detalle": {} }

`IntegrationError` traduce fallos remotos (de Cuentas, Flota o Gateway) a ese
formato comun sin filtrar secretos ni cabeceras internas.
"""

from __future__ import annotations

from typing import Any, Optional


class IntegrationError(Exception):
    """Fallo al consumir un servicio externo a traves del gateway.

    No expone cabeceras, tokens ni el secreto del gateway: solo un codigo
    estable, un mensaje legible y un `status` HTTP sugerido para el MID.
    """

    def __init__(
        self,
        codigo: str,
        mensaje: str,
        status: int = 502,
        detalle: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.status = status
        self.detalle = detalle or {}

    def to_error_comun(self) -> dict[str, Any]:
        """Devuelve el cuerpo en el formato de error comun del clúster."""
        return {"codigo": self.codigo, "mensaje": self.mensaje, "detalle": self.detalle}

    def __repr__(self) -> str:  # pragma: no cover - ayuda de depuracion
        return f"IntegrationError(codigo={self.codigo!r}, status={self.status})"
