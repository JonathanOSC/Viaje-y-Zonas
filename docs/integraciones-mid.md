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
> el catálogo. El MID además solicita `viajes:escribir` para su llamada
> interna al CRUD; esa concesión está pendiente de autorización del líder del
> Gateway. El token dura `TOKEN_TTL_S=900` (15 min), emisor `rodar-gateway`,
> audiencia `rodar` (RS256; el gateway lo valida, el MID no).
>
> El catálogo actual tampoco concede `viajes:leer` ni `zonas:leer`, que el MID
> necesita para consultar viajes y verificar zonas. Deben autorizarse junto
> con `viajes:escribir` para que el conjunto `TOKEN_SCOPE` completo sea válido.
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

El inicio necesita consultar las liquidaciones y crear una pendiente con
`referencia` igual al ID del viaje. El catálogo del Gateway aún no publica
estas dos operaciones CRUD.

### MID de Liquidaciones de Cuentas

| Operación | Ruta interna | Ruta pública (gateway) | Método | Scope | Confirmado |
|---|---|---|---|---|---|
| Liquidar viaje | `POST /liquidaciones` con `viajeId` | `POST /cuentas/liquidaciones` | POST | `billetera:escribir` | [x] |

La ruta está publicada por el Gateway hacia el MID de liquidaciones. Si Cuentas
rechaza el cobro por saldo insuficiente, la liquidación se conserva pendiente;
los fallos transitorios también se reportan como pendientes, sin afirmar que
hubo cobro.

El método `POST /cuentas/liquidaciones` está asignado al MID en el catálogo
actual. No se puede usar esa misma combinación de método y ruta para el CRUD:
el líder del Gateway debe publicar rutas CRUD distintas antes de habilitar la
consulta y creación de pendientes al iniciar.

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

### Scopes que pide el token del MID

El MID solicita un token OAuth2 (client credentials) con el conjunto:

```
usuarios:leer billetera:escribir vehiculos:leer vehiculos:escribir viajes:escribir
```

Configurable en `TOKEN_SCOPE`. El Gateway debe conceder `viajes:escribir` al
cliente MID para la llamada interna al CRUD; confirmar esa autorización con su
líder antes de integrar contra el Gateway compartido. El Gateway exige el scope
por ruta; pedir un alcance no concedido da `400 invalid_scope`.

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
