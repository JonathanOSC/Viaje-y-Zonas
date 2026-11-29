# Checklist de cierre — Issues #3 y #6

Estado al momento de escribir esto: el código de ambos issues está implementado,
probado y subido. Faltan los pasos de merge y la entrega de credenciales.

## Orden de cierre (importante: el #6 depende del #3)

### 1. Issue #3 — persistencia + zonas (PR #19 → `develop`)
- [ ] CI en verde en el PR #19.
- [ ] Revisión aprobada por el equipo.
- [ ] **Merge** del PR #19 a `develop`.
- [ ] El issue #3 queda cerrado.

### 2. Issue #6 — adaptadores HTTP (PR #20 → actualmente base `feature/issue-3-...`)
- [ ] Esperar a que el #3 esté en `develop` (paso 1).
- [ ] En el PR #20: botón **Edit** → cambiar la base de
      `feature/issue-3-persistencia-viajes-zonas` a **`develop`**.
- [ ] Verificar que GitHub recalcula el diff y sigue sin conflictos.
      (Si aparece conflicto, lo más probable es en archivos del MID; resolver y repushear.)
- [ ] CI en verde.
- [ ] Revisión aprobada.
- [ ] **Merge** del PR #20 a `develop`.
- [ ] El issue #6 queda cerrado (lo cierra el "Cierra #6" del PR).

## Pendientes externos (no bloquean el merge técnico)

- [ ] **Líder del gateway** entrega por canal seguro:
      - `GATEWAY_URL` del despliegue.
      - `client_secret` de la cuenta `mid-viajes`.
- [ ] Cargar esos valores en el `.env` real (nunca en git).
- [ ] Correr la colección Postman "Rodar Gateway - MID Viajes (#6)" contra el
      gateway real y marcar las casillas de la matriz en `docs/integraciones-mid.md`.

## Pendiente para OTRA issue (antes de cerrar los flujos MID)

- [ ] **Seguridad de entrada del MID**: validar la cabecera `X-Gateway-Secret`
      entrante y rechazar con 401 toda petición que no venga del gateway.
      El gateway la envía según `VIAJES_MID_SECRET` (ver `ApiGateway/.env.example`).
      Esto NO es del #6 (adaptadores de salida); es la capa de entrada del MID.

## Datos de referencia confirmados

- `client_id`: `mid-viajes`
- scopes: `usuarios:leer`, `billetera:escribir`, `vehiculos:leer`, `vehiculos:escribir`
  (verificados contra `clientes.catalogo.json` de ApiGateway)
- Token: TTL 900 s (15 min), emisor `rodar-gateway`, audiencia `rodar` (RS256).
- Timeout / reintentos / backoff: 3 s / 2 / 0.2 (estándar del clúster).
