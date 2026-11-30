"""Routers HTTP del servicio CRUD."""

from app.api.routers.health import router as health_router
from app.api.routers.zonas import router as zonas_router

__all__ = ["health_router", "zonas_router"]