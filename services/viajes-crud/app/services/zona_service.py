from __future__ import annotations

from app.core.errors import ApiError
from app.repositories.zona_repository import ZonaRepository
from app.schemas.zona import TipoZona, Zona, ZonaActualizacion, ZonaEntrada


class ZonaService:
    def __init__(self, repository: ZonaRepository) -> None:
        self.repository = repository

    def listar(self, page: int, size: int, tipo: TipoZona | None):
        return self.repository.listar(page, size, tipo)

    def obtener(self, zona_id: str) -> Zona:
        zona = self.repository.obtener(zona_id)
        if zona is None:
            raise self._no_encontrada()
        return zona

    def crear(self, entrada: ZonaEntrada) -> Zona:
        self.repository.validar_poligono(entrada.poligono)
        return self.repository.crear(entrada.nombre, entrada.tipo, entrada.poligono)

    def reemplazar(self, zona_id: str, entrada: ZonaEntrada) -> Zona:
        self.obtener(zona_id)
        self.repository.validar_poligono(entrada.poligono)
        zona = self.repository.reemplazar(
            zona_id,
            entrada.nombre,
            entrada.tipo,
            entrada.poligono,
        )
        if zona is None:
            raise self._no_encontrada()
        return zona

    def actualizar(self, zona_id: str, entrada: ZonaActualizacion) -> Zona:
        actual = self.obtener(zona_id)
        datos = {
            "nombre": actual.nombre,
            "tipo": actual.tipo,
            "poligono": actual.poligono,
        }
        datos.update(entrada.model_dump(exclude_unset=True))
        completa = ZonaEntrada.model_validate(datos)
        self.repository.validar_poligono(completa.poligono)
        zona = self.repository.reemplazar(
            zona_id,
            completa.nombre,
            completa.tipo,
            completa.poligono,
        )
        if zona is None:
            raise self._no_encontrada()
        return zona

    def eliminar(self, zona_id: str) -> None:
        if not self.repository.eliminar(zona_id):
            raise self._no_encontrada()

    def verificar(self, lat: float, lng: float) -> dict:
        return self.repository.verificar(lat, lng)

    @staticmethod
    def _no_encontrada() -> ApiError:
        return ApiError(404, "zona_no_encontrada", "No se encontró la zona solicitada.")
