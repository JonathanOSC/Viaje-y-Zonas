"""Schemas de request y response del CRUD."""
from app.schemas.error import Error
from app.schemas.zona import (
    GeoJsonPolygon,
    ListaZonas,
    TipoZona,
    VerificacionZona,
    Zona,
    ZonaActualizacion,
    ZonaEntrada,
    ZonaResumen,
)

__all__ = [
    "Error",
    "GeoJsonPolygon",
    "ListaZonas",
    "TipoZona",
    "VerificacionZona",
    "Zona",
    "ZonaActualizacion",
    "ZonaEntrada",
    "ZonaResumen",
]
