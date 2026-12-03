"""Modelo SQLAlchemy mínimo de Zona para la relación de Viaje."""

from geoalchemy2 import Geometry
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Zona(Base):
    __tablename__ = "zonas"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(200), nullable=False)
    tipo: Mapped[str] = mapped_column(String(20), nullable=False)
    poligono = mapped_column(
        Geometry("POLYGON", srid=4326, spatial_index=False),
        nullable=False,
    )
