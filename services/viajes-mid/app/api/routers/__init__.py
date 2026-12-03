"""__init__ del paquete routers del servicio MID (exporta routers)."""

from api.routers.health import router as health_router  # noqa: F401
from api.routers.viajes import router as viajes_router  # noqa: F401
