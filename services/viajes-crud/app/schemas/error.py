from typing import Any

from pydantic import BaseModel, Field


class Error(BaseModel):
    codigo: str
    mensaje: str
    detalle: dict[str, Any] = Field(default_factory=dict)
