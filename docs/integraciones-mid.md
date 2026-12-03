# Integraciones de salida del MID de Viajes (Issue #6)

Adaptadores HTTP que el MID de Viajes usa para consumir **Cuentas** y **Flota**
a través del **API Gateway** del clúster Rodar. La lógica de negocio no conoce
el transporte: toda llamada pasa por `clients/base.py` (token, timeout,
reintentos, 401/403, traducción de errores) y los adaptadores de
`clients/gateway.py`.

## Fuente de verdad

Las rutas públicas y los scopes de esta matriz se contrastaron contra
`gateway/settings/rutas.json` de **`NacisCric-2908/ApiGateway`** en `main`
(revisión del 26-11-2026).

> **Confirmado contra el catálogo oficial del gateway.** El `client_id` y los
> scopes del MID de Viajes se verificaron contra `clientes.catalogo.json` de
> `NacisCric-2908/ApiGateway` (rama `develop`):
>
> ```
> client_id: mid-viajes
> alcances externos confirmados: usuarios:leer, billetera:escribir,
> vehiculos:leer, vehiculos:escribir
> ```
>
> `GATEWAY_CLIENT_ID` y los cuatro alcances externos confirmados coinciden con
> el catálogo. El MID además solicita `viajes:leer`, `viajes:escribir` y
> `zonas:leer` para consultar viajes, persistir en el CRUD propio y verificar
> zonas; esas concesiones están pendientes de autorización del líder del
> Gateway. El token dura `TOKEN_TTL_S=900` (15 min), emisor `rodar-gateway`,
> audiencia `rodar` (RS256; el gateway lo valida, el MID no).
>
> Los permisos por scope del Gateway están **deshabilitados temporalmente para
> pruebas**. Antes de reactivarlos, el catálogo debe autorizar esos tres scopes
> adicionales a `mid-viajes` y redesplegarse, o el token será rechazado. Ver la
> sección "Scopes que pide el token del MID".
>
> **Pendiente (no es contrato, es entrega de credenciales):** el líder del
> gateway debe entregar por canal seguro la `GATEWAY_URL` desplegada y el
> `client_secret` de `mid-viajes`. Las casillas "Confirmado" quedan listas para
> marcar cuando ese intercambio ocurra.
>
> La persistencia del inicio también requiere que el Gateway conceda
> `viajes:escribir` al `mid-viajes` y enrute `POST /viajes` al CRUD propio.
> Esta es una ruta interna: no debe exponerse a clientes finales.

## Matriz de rutas y scopes

### Cuentas (prefijo público `/cuentas`)

| Operación | Ruta interna | Ruta pública (gateway) | Método | Scope | Confirmado |
|---|---|---|---|---|---|
| Consultar billetera | `GET /usuarios/{id}/billetera` | `GET /cuentas/usuarios/{usuario_id}/billetera` | GET | `usuarios:leer` | [x] |
| Consultar liquidaciones del usuario | `GET /usuarios/{usuarioId}/liquidaciones` | No publicada actualmente | GET | `usuarios:leer` | [ ] |
| Crear liquidación pendiente | `POST /liquidaciones` con `cedula` y `referencia` | No publicada actualmente | POST | `billetera:escribir` | [ ] |

> **Contrato actual del Gateway para liquidaciones (26-11-2026).** El único
> endpoint de liquidaciones publicado por el Gateway es
> `POST /cuentas/liquidaciones`, que consulta por **ID de usuario** y enruta
> hacia el **CRUD de Cuentas** (servicio de otro equipo del clúster, fuera de
> este repositorio). **No existe un endpoint de "liquidaciones pendientes"**
> como recurso publicado: la noción de "pendiente" es un estado del registro de
> liquidación, no una ruta aparte. Este repositorio **solo consume** esas rutas;
> no implementa ningún CRUD de cuentas ni de liquidaciones.

El inicio de viaje consulta las liquidaciones del usuario y crea una pendiente
con `referencia` igual al ID del viaje (ver `CuentasClient` en
`clients/gateway.py`). Ambas operaciones dependen de que el líder del Gateway
publique las rutas CRUD correspondientes; mientras tanto el catálogo del Gateway
aún no las expone, y el flujo de inicio quedará bloqueado hasta esa publicación.

### MID de Liquidaciones de Cuentas

| Operación | Ruta interna | Ruta pública (gateway) | Método | Scope | Confirmado |
|---|---|---|---|---|---|
| Liquidar viaje | `POST /liquidaciones` con `viajeId` | `POST /cuentas/liquidaciones` | POST | `billetera:escribir` | [x] |

La ruta `POST /cuentas/liquidaciones` que usa la **finalización** (cuerpo con
`viajeId`, ver `CuentasMidClient`) está publicada por el Gateway. Si Cuentas
rechaza el cobro por saldo insuficiente, la liquidación se conserva pendiente;
los fallos transitorios también se reportan como pendientes, sin afirmar que
hubo cobro.

> **Nota sobre la colisión de método y ruta.** `POST /cuentas/liquidaciones` se
> distingue por el **cuerpo**: `{ "viajeId": ... }` es el disparo de cobro del
> MID de liquidaciones; `{ "cedula", "referencia" }` es la creación de pendiente
> del CRUD de Cuentas. El líder del Gateway debe confirmar cómo se resuelve ese
> solape (por ejemplo, rutas distintas) antes de habilitar la creación y
> consulta de pendientes al iniciar. El acceso de liquidaciones de Cuentas va del
> Gateway **hacia el CRUD de Cuentas**, nunca hacia este MID.

### Persistencia propia de Viajes

| Operación | Ruta | Método | Scope | Uso |
|---|---|---|---|---|
| Crear viaje iniciado | `POST /viajes` | POST | `viajes:escribir` | Ruta interna del CRUD, invocada por el MID tras reservar el vehículo |

El MID toma `origen` de `ubicacion` del vehículo en Flota (GeoJSON con
coordenadas `[longitud, latitud]`) y genera `inicioEn` en UTC. La billetera de
Cuentas se interpreta desde su campo `saldo` en COP; el inicio se permite si
es igual o superior a `SALDO_MINIMO`.

### Flota (prefijo público `/flota`)

| Operación | Ruta interna | Ruta pública (gateway) | Método | Scope | Confirmado |
|---|---|---|---|---|---|
| Consultar vehículo | `GET /vehiculos/{id}` | `GET /flota/vehiculos/{vehiculo_id}` | GET | `vehiculos:leer` | [x] |
| Cambiar estado | `PATCH /vehiculos/{id}/estado` | `PATCH /flota/vehiculos/{vehiculo_id}/estado` | PATCH | `vehiculos:escribir` | [x] |
| Verificar localidad | `GET /localidades/verificar?lat&lng` | `GET /flota/localidades/verificar?lat&lng` | GET | `vehiculos:leer` | [x] |

> **Contrato real del CRUD de Flota** (verificado contra el código, no solo la
> tabla): `verificar localidad` responde **siempre 200** con
> `{ "dentroDeBogota": bool, "localidad": {"codigo","nombre"} | null }`. Un
> punto fuera de Bogotá da `dentroDeBogota: false` y `localidad: null`, no un
> error. `cambiar estado` repite estado -> `409 transicion_invalida`; enviar
> una `ubicacion` fuera de Bogotá al finalizar da `400 fuera_de_bogota`.

### Verificación de zonas (ruta propia de Viajes y zonas)

Integración P0 del clúster: **MID Flota → Gateway → Viajes y zonas**. La ruta
pública y la ruta interna se mantienen **documentadas por separado** porque no
coinciden: el Gateway reescribe la pública hacia la interna.

| Concepto | Valor |
|---|---|
| Ruta pública (Gateway) | `GET /viajes/zonas/verificar?lat={lat}&lng={lng}` |
| Ruta interna (CRUD de Viajes y zonas) | `GET /zonas/verificar?lat={lat}&lng={lng}` |
| Query params permitidos | `lat`, `lng` |
| Scope requerido | `zonas:leer` |
| Respuesta | `{ "permitida": boolean, "zonas": [ { "id", "nombre", "tipo" } ] }` |
| Confirmado contra `rutas.json` del Gateway | [x] |

- **Punto permitido:** si el punto no cae en ninguna zona `prohibida`,
  `permitida = true` (incluye el caso `zonas: []` fuera de toda zona, y las zonas
  `recargo`/`parqueo`).
- **Punto prohibido:** si cae en alguna zona `prohibida`, `permitida = false` y
  la zona aparece en `zonas`.

El MID consume **solo** la ruta pública (ver `ViajesClient.verificar_zona` en
`clients/gateway.py`). La ruta interna `/zonas/verificar` la implementa el CRUD
de este repositorio (`services/viajes-crud`, router `zonas.py` con prefijo
`/zonas`) y coincide con el contrato OpenAPI (`docs/openapi-crud.yaml`) y con la
semilla acordada con Flota (`docs/zonas-semilla.md`, `docs/puntos-prueba.md`).

### Scopes que pide el token del MID

El MID solicita un token OAuth2 (client credentials) con el conjunto
(`TOKEN_SCOPE` en `.env.example` y `core/config.py`):

```
usuarios:leer billetera:escribir vehiculos:leer vehiculos:escribir viajes:leer viajes:escribir zonas:leer
```

**Dónde se validan los scopes.** El backend (CRUD y MID) **no valida scopes
internamente**: la autorización por scope es responsabilidad del **Gateway**. El
CRUD solo valida la cabecera interna `X-Gateway-Secret` en su entrada (ver
`core/security.py`); el MID únicamente **solicita** el token con el conjunto de
scopes y adjunta el Bearer. Pedir un alcance no concedido da `400 invalid_scope`
al pedir el token; una ruta sin scope concedido da `403` (no se reintenta).

> **Estado del Gateway (pruebas).** Los permisos por scope del Gateway están
> **deshabilitados temporalmente para pruebas**, por lo que hoy el recorrido
> funciona aunque el catálogo no conceda todos los alcances. Para el despliegue
> real, el catálogo `clientes.catalogo.json` debe **autorizar** a `mid-viajes`
> los scopes `viajes:leer`, `viajes:escribir` y `zonas:leer` (además de los
> cuatro ya confirmados) y **redesplegarse**; de lo contrario, al reactivar los
> permisos el token será rechazado (`400 invalid_scope`) o la ruta responderá
> `403`. Esto depende exclusivamente del Gateway y no se puede resolver desde
> este repositorio.

## Gateway: autenticación y seguridad

- **Token**: OAuth2 *client credentials* contra `GATEWAY_TOKEN_URL`. Dura
  ~15 min (`expires_in=900`). Se cachea y se renueva ~1 min antes del
  vencimiento (`TOKEN_RENEW_LEEWAY_S`) o ante un `401`.
- **Bearer**: todas las llamadas consumidor → gateway envían
  `Authorization: Bearer <token>`.
- **`X-Gateway-Secret`**: la agrega **el gateway** al invocar nuestros
  servicios. El MID **no la envía** al consumir; el gateway la descarta si se
  recibe. No se expone al consumidor.
  - *Nota de alcance:* validar esa cabecera en la **entrada** del MID (rechazar
    con 401 las peticiones sin el `GATEWAY_SECRET` correcto) es la capa de
    entrada del MID, **no** estos adaptadores de salida. El gateway la configura
    con `VIAJES_MID_URL` / `VIAJES_MID_SECRET` (ver `ApiGateway/.env.example`).
    Queda como pendiente de otra issue (seguridad de entrada del MID).
- Los errores que genera el propio gateway (`401/403/429/500`) **no traen
  cuerpo JSON** (limitación de KrakenD Community). Los adaptadores dependen del
  código de estado, no del cuerpo.

## Resiliencia (criterios 3, 4, 5, 6)

| Situación | Comportamiento del adaptador |
|---|---|
| Token vencido / `401` | Renueva el token y reintenta **una** vez. Si el segundo intento vuelve a dar `401`, traduce a error y no insiste. |
| `403` (sin scope) | **No** reintenta: reintentar no agrega permisos. |
| `5xx` o error de red | Reintenta hasta `HTTP_MAX_REINTENTOS` con backoff. Al agotarse, traduce a `503`. |
| Timeout | Reintenta limitado; al agotarse, traduce a `504`. |
| `404`, `409`, `400` | Traduce al error común conservando solo el `codigo` remoto. |

Todos los fallos se traducen al **error común del clúster**
(`{ "codigo", "mensaje", "detalle" }`) sin filtrar tokens, cabeceras ni el
secreto del gateway.

## Variables de entorno

Ver `.env.example`. Las sensibles (`GATEWAY_CLIENT_SECRET`) viajan por
variables de entorno / secretos de la plataforma, nunca en el código ni en git.

## Pruebas (criterio 7)

`services/viajes-mid/tests/` usa fakes y `httpx.MockTransport`: sin red,
deterministas. Cubren la secuencia saldo → vehículo → reserva → persistencia,
validaciones, concurrencia, compensación, token (caché y renovación), fallos
de Gateway, que no se envía `X-Gateway-Secret`, rutas y payloads.

## Colección Postman

`.postman.json` referencia el workspace y la colección "Rodar Gateway — MID
Viajes (Issue #6)", con una petición por ruta de esta matriz y un "Pedir token"
que guarda el `access_token`. Variables de entorno para `GATEWAY_URL`,
`client_id`/`client_secret` (como *secret*) y scopes.
