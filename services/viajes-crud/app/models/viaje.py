"""Modelo SQLAlchemy de la entidad propia Viaje."""

from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Viaje(Base):
    __tablename__ = "viajes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    usuario_id: Mapped[str] = mapped_column(String(64), nullable=False)
    vehiculo_id: Mapped[str] = mapped_column(String(64), nullable=False)
    estado: Mapped[str] = mapped_column(String(12), nullable=False, default="iniciado")
    inicio_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fin_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origen = mapped_column(Geometry("POINT", srid=4326, spatial_index=False), nullable=False)
    destino = mapped_column(Geometry("POINT", srid=4326, spatial_index=False))
    minutos: Mapped[int | None] = mapped_column(Integer)
    zona_destino_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("zonas.id", ondelete="SET NULL"),
    )
    observacion: Mapped[str | None] = mapped_column(String(500))
