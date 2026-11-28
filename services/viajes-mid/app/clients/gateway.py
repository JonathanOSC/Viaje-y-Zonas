"""Adaptadores de salida del MID de Viajes.

Clientes HTTP para consumir Cuentas y Flota a traves del API Gateway del
clúster Rodar. La logica de transporte (token, timeout, reintentos, 401/403,
traduccion de errores) vive en `base.py`; aqui solo se declaran las rutas
publicas y los contratos de cada operacion.

Rutas publicas y alcances verificados contra `gateway/settings/rutas.json`
de `NacisCric-2908/ApiGateway` (main). Ver `docs/integraciones-mid.md`.

Ninguna URL de otro servicio esta escrita en duro: todas provienen de
`settings` (variables de entorno).
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from clients.base import BaseGatewayClient, GatewayAuth
from core.config import settings

__all__ = ["GatewayAuth", "CuentasClient", "FlotaClient", "crear_clientes"]


class CuentasClient(BaseGatewayClient):
    """API de Cuentas (usuarios y billetera) via gateway, prefijo `/cuentas`."""

    def __init__(self, client: httpx.Client, auth: GatewayAuth):
        super().__init__(client, auth, settings.cuentas_url)

    def obtener_billetera(self, usuario_id: str) -> dict[str, Any]:
        """GET /cuentas/usuarios/{usuario_id}/billetera (scope usuarios:leer)."""
        return self.request("GET", f"/usuarios/{usuario_id}/billetera")

    def liquidar(self, viaje_id: str) -> dict[str, Any]:
        """POST /cuentas/liquidaciones (scope billetera:escribir).

        Dispara la liquidacion del viaje en el MID de Cuentas. La `referencia`
        natural es el `viajeId`, para que reintentar no cobre dos veces.
        """
        return self.request("POST", "/liquidaciones", json={"viajeId": viaje_id})


class FlotaClient(BaseGatewayClient):
    """API de Flota (vehiculos y localidades) via gateway, prefijo `/flota`."""

    def __init__(self, client: httpx.Client, auth: GatewayAuth):
        super().__init__(client, auth, settings.flota_url)

    def obtener_vehiculo(self, vehiculo_id: str) -> dict[str, Any]:
        """GET /flota/vehiculos/{vehiculo_id} (scope vehiculos:leer)."""
        return self.request("GET", f"/vehiculos/{vehiculo_id}")

    def cambiar_estado(
        self,
        vehiculo_id: str,
        estado: str,
        *,
        ubicacion: Optional[dict] = None,
        bateria_pct: Optional[float] = None,
    ) -> dict[str, Any]:
        """PATCH /flota/vehiculos/{vehiculo_id}/estado (scope vehiculos:escribir).

        Cambio atomico de estado (reserva/liberacion). Permite enviar la nueva
        ubicacion y bateria estimada al finalizar el viaje.
        """
        cuerpo: dict[str, Any] = {"estado": estado}
        if ubicacion is not None:
            cuerpo["ubicacion"] = ubicacion
        if bateria_pct is not None:
            cuerpo["bateriaPct"] = bateria_pct
        return self.request("PATCH", f"/vehiculos/{vehiculo_id}/estado", json=cuerpo)

    def verificar_localidad(self, lat: float, lng: float) -> dict[str, Any]:
        """GET /flota/localidades/verificar?lat&lng (scope vehiculos:leer).

        El CRUD de Flota responde siempre 200 con la forma:
            { "dentroDeBogota": bool, "localidad": {"codigo", "nombre"} | null }
        Un punto fuera de Bogota devuelve `dentroDeBogota: false` y
        `localidad: null` (no es un error). Coordenadas fuera de rango -> 400.
        """
        return self.request(
            "GET", "/localidades/verificar", params={"lat": lat, "lng": lng}
        )


def crear_clientes(
    client: Optional[httpx.Client] = None,
) -> tuple[httpx.Client, GatewayAuth, CuentasClient, FlotaClient]:
    """Arma el transporte y los adaptadores listos para usar.

    Si no se pasa `client`, crea uno con el timeout configurado. Devuelve el
    cliente para que el llamador lo cierre (o lo inyecte en pruebas).
    """
    http = client or httpx.Client(timeout=settings.http_timeout_s)
    auth = GatewayAuth(http)
    return http, auth, CuentasClient(http, auth), FlotaClient(http, auth)
