"""Modelos de persistencia del CRUD."""

from app.models.base import Base
from app.models.viaje import Viaje
from app.models.zona import Zona

__all__ = ["Base", "Viaje", "Zona"]
