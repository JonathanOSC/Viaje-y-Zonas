"""Servicio de lógica de negocio: iniciar y finalizar viaje (MID).

Reglas (ver guia del clúster, seccion 6.2):
- Saldo minimo para iniciar (consulta a Cuentas via gateway).
- Vehiculo disponible y bateria suficiente (consulta a Flota via gateway).
- Reserva atomica del vehiculo (cambia a en_viaje en Flota).
- Liquidacion al finalizar (dispara POST /liquidaciones en Cuentas).
- Degradacion: si Cuentas o Flota no responden al iniciar, el viaje no se crea.
  Si Cuentas no responde al liquidar, el viaje queda finalizado con liquidacion
  pendiente.

Este MID no almacena datos propios de usuarios, billeteras ni vehiculos;
delega en Cuentas y Flota a traves del gateway mediante los adaptadores de
salida (`clients/`). La verificacion de zona del punto final la resuelve el
CRUD propio de Viajes y zonas y queda fuera de este issue.
"""

from __future__ import annotations

from typing import Optional

import httpx
from fastapi import HTTPException

from clients.gateway import CuentasClient, FlotaClient, crear_clientes
from core.config import settings
from core.errors import IntegrationError


class ViajeService:
    def __init__(
        self,
        cuentas: Optional[CuentasClient] = None,
        flota: Optional[FlotaClient] = None,
        client: Optional[httpx.Client] = None,
    ):
        if cuentas is not None and flota is not None:
            self._http = client
            self.cuentas = cuentas
            self.flota = flota
        else:
            self._http, _auth, self.cuentas, self.flota = crear_clientes(client)

    def iniciar_viaje(self, usuario_id: str, vehiculo_id: str) -> dict:
        # 1. Saldo minimo (Cuentas)
        billetera = self._traducir(self.cuentas.obtener_billetera, usuario_id)
        if billetera.get("saldo", 0) < settings.saldo_minimo:
            raise HTTPException(
                status_code=409,
                detail={
                    "codigo": "saldo_insuficiente",
                    "mensaje": "Saldo insuficiente para iniciar viaje",
                },
            )

        # 2. Vehiculo disponible y bateria suficiente (Flota)
        vehiculo = self._traducir(self.flota.obtener_vehiculo, vehiculo_id)
        if vehiculo.get("estado") != "disponible":
            raise HTTPException(
                status_code=409,
                detail={
                    "codigo": "vehiculo_no_disponible",
                    "mensaje": "El vehiculo no esta disponible",
                },
            )
        if vehiculo.get("bateriaPct", 0) < settings.bateria_minima:
            raise HTTPException(
                status_code=409,
                detail={
                    "codigo": "bateria_insuficiente",
                    "mensaje": "Bateria insuficiente para iniciar viaje",
                },
            )

        # 3. Reservar vehiculo (cambio atomico a en_viaje en Flota)
        self._traducir(self.flota.cambiar_estado, vehiculo_id, "en_viaje")

        # 4. Crear viaje (se delega al CRUD de viajes).
        import uuid

        viaje_id = str(uuid.uuid4())
        return {
            "viaje_id": viaje_id,
            "estado": "iniciado",
            "mensaje": "Viaje iniciado correctamente",
        }

    def finalizar_viaje(self, viaje_id: str, lat: float, lng: float) -> dict:
        # (El guardado del viaje y la verificacion de zona los resuelve el CRUD.)

        # Liquidacion (Cuentas via gateway, con degradacion): despues de guardar
        # el viaje, si Cuentas no responde el viaje queda finalizado con
        # liquidacion pendiente (no se pierde por una falla ajena).
        liquidacion: dict = {}
        advertencia: Optional[str] = None
        try:
            liquidacion = self.cuentas.liquidar(viaje_id)
        except IntegrationError:
            advertencia = "liquidacion_pendiente"

        return {
            "viaje_id": viaje_id,
            "liquidacion": liquidacion,
            "advertencia": advertencia,
        }

    @staticmethod
    def _traducir(func, *args):
        """Ejecuta un adaptador y convierte `IntegrationError` en `HTTPException`.

        Mantiene el formato de error comun y no filtra secretos: solo pasa el
        codigo, mensaje y status que ya sanea el adaptador.
        """
        try:
            return func(*args)
        except IntegrationError as exc:
            raise HTTPException(
                status_code=exc.status,
                detail=exc.to_error_comun(),
            ) from exc