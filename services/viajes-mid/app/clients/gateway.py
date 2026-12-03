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
from urllib.parse import quote

import httpx

from clients.base import BaseGatewayClient, GatewayAuth
from core.config import settings

__all__ = [
    "GatewayAuth",
    "CuentasClient",
    "CuentasMidClient",
    "FlotaClient",
    "ViajesClient",
    "crear_clientes",
]


class CuentasClient(BaseGatewayClient):
    """API de Cuentas (usuarios y billetera) via gateway, prefijo `/cuentas`."""

    def __init__(self, client: httpx.Client, auth: GatewayAuth):
        super().__init__(client, auth, settings.cuentas_url)

    def obtener_billetera(self, usuario_id: str) -> dict[str, Any]:
        """GET /cuentas/usuarios/{usuario_id}/billetera (scope usuarios:leer)."""
        return self.request(
            "GET", f"/usuarios/{quote(usuario_id, safe='')}/billetera"
        )

    def listar_liquidaciones(self, usuario_id: str) -> Any:
        """GET /cuentas/usuarios/{usuarioId}/liquidaciones."""
        return self.request(
            "GET",
            f"/usuarios/{quote(usuario_id, safe='')}/liquidaciones",
        )

    def crear_liquidacion(
        self,
        usuario_id: str,
        viaje_id: str,
    ) -> dict[str, Any]:
        """POST /cuentas/liquidaciones, creando la pendiente asociada al viaje."""
        return self.request(
            "POST",
            "/liquidaciones",
            json={"cedula": usuario_id, "referencia": viaje_id},
            reintentar_transitorios=False,
        )


class CuentasMidClient(BaseGatewayClient):
    """MID de liquidaciones de Cuentas, publicado por el Gateway bajo `/liquidacion`.

    Ojo: `POST /cuentas/liquidaciones` va al CRUD de Cuentas (crea la
    liquidacion pendiente con `cedula` y `referencia`); el cobro lo hace el MID
    de Cuentas en `POST /liquidacion/liquidaciones` con `viajeId`.
    """

    def __init__(self, client: httpx.Client, auth: GatewayAuth):
        super().__init__(client, auth, settings.cuentas_mid_url)

    def liquidar(self, viaje_id: str) -> dict[str, Any]:
        """POST /liquidacion/liquidaciones (scope billetera:escribir).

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
        return self.request("GET", f"/vehiculos/{quote(vehiculo_id, safe='')}")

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
        return self.request(
            "PATCH",
            f"/vehiculos/{quote(vehiculo_id, safe='')}/estado",
            json=cuerpo,
        )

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


class ViajesClient(BaseGatewayClient):
    """Acceso al CRUD propio mediante el Gateway, prefijo `/viajes`.

    El gateway quita el prefijo: `/viajes/viajes/{id}` llega al CRUD como
    `/viajes/{id}` y `/viajes/zonas/verificar` como `/zonas/verificar`.
    """

    def __init__(self, client: httpx.Client, auth: GatewayAuth):
        super().__init__(client, auth, settings.viajes_url)

    def crear_viaje(
        self,
        usuario_id: str,
        vehiculo_id: str,
        *,
        inicio_en: str,
        origen: dict[str, Any],
    ) -> dict[str, Any]:
        """POST /viajes/viajes en el gateway (scope viajes:escribir)."""
        return self.request(
            "POST",
            "/viajes",
            json={
                "usuarioId": usuario_id,
                "vehiculoId": vehiculo_id,
                "inicioEn": inicio_en,
                "origen": origen,
            },
        )

    def obtener_viaje(self, viaje_id: str) -> dict[str, Any]:
        """GET /viajes/viajes/{viaje_id} en el gateway (scope viajes:leer)."""
        return self.request("GET", f"/viajes/{quote(str(viaje_id), safe='')}")

    def finalizar_viaje(
        self,
        viaje_id: str,
        *,
        fin_en: str,
        destino: dict[str, Any],
        minutos: int,
        zona_destino_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """PATCH /viajes/{viaje_id} en modo finalización (scope viajes:escribir).

        El gateway expone una única ruta `PATCH /viajes/{id}` hacia el CRUD; la
        finalización se distingue por el cuerpo (`estado = "finalizado"`).
        """
        cuerpo: dict[str, Any] = {
            "estado": "finalizado",
            "finEn": fin_en,
            "destino": destino,
            "minutos": minutos,
        }
        if zona_destino_id is not None:
            cuerpo["zonaDestinoId"] = zona_destino_id
        return self.request(
            "PATCH", f"/viajes/{quote(str(viaje_id), safe='')}", json=cuerpo
        )

    def verificar_zona(self, lat: float, lng: float) -> dict[str, Any]:
        """GET /viajes/zonas/verificar?lat&lng (scope zonas:leer).

        Devuelve `{ "permitida": bool, "zonas": [{id, nombre, tipo}] }`.
        """
        return self.request(
            "GET", "/zonas/verificar", params={"lat": lat, "lng": lng}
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