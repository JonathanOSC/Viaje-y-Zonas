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

> **Pendiente de confirmación (criterio de aceptación 8).** El líder del
> Gateway y los equipos de Cuentas y Flota deben confirmar que esta
> configuración corresponde a la versión que se desplegará, y entregar los
> valores reales (`GATEWAY_URL`, `client_id`, `client_secret`) por un canal
> seguro. Hasta entonces, las tres casillas de "Confirmado" siguen en `[ ]`.

## Matriz de rutas y scopes

### Cuentas (prefijo público `/cuentas`)

| Operación | Ruta interna | Ruta pública (gateway) | Método | Scope | Confirmado |
|---|---|---|---|---|---|
| Consultar billetera | `GET /usuarios/{id}/billetera` | `GET /cuentas/usuarios/{usuario_id}/billetera` | GET | `usuarios:leer` | [ ] |
| Liquidar viaje | `POST /liquidaciones` | `POST /cuentas/liquidaciones` | POST | `billetera:escribir` | [ ] |

### Flota (prefijo público `/flota`)

| Operación | Ruta interna | Ruta pública (gateway) | Método | Scope | Confirmado |
|---|---|---|---|---|---|
| Consultar vehículo | `GET /vehiculos/{id}` | `GET /flota/vehiculos/{vehiculo_id}` | GET | `vehiculos:leer` | [ ] |
| Cambiar estado | `PATCH /vehiculos/{id}/estado` | `PATCH /flota/vehiculos/{vehiculo_id}/estado` | PATCH | `vehiculos:escribir` | [ ] |
| Verificar localidad | `GET /localidades/verificar?lat&lng` | `GET /flota/localidades/verificar?lat&lng` | GET | `vehiculos:leer` | [ ] |

> **Contrato real del CRUD de Flota** (verificado contra el código, no solo la
> tabla): `verificar localidad` responde **siempre 200** con
> `{ "dentroDeBogota": bool, "localidad": {"codigo","nombre"} | null }`. Un
> punto fuera de Bogotá da `dentroDeBogota: false` y `localidad: null`, no un
> error. `cambiar estado` repite estado -> `409 transicion_invalida`; enviar
> una `ubicacion` fuera de Bogotá al finalizar da `400 fuera_de_bogota`.

### Scopes que pide el token del MID

El MID solicita un token OAuth2 (client credentials) con el conjunto:

```
usuarios:leer billetera:escribir vehiculos:leer vehiculos:escribir
```

Configurable en `TOKEN_SCOPE`. El gateway exige el scope por ruta; pedir un
subconjunto mayor al de la cuenta del MID da `400 invalid_scope`.

## Gateway: autenticación y seguridad

- **Token**: OAuth2 *client credentials* contra `GATEWAY_TOKEN_URL`. Dura
  ~15 min (`expires_in=900`). Se cachea y se renueva ~1 min antes del
  vencimiento (`TOKEN_RENEW_LEEWAY_S`) o ante un `401`.
- **Bearer**: todas las llamadas consumidor → gateway envían
  `Authorization: Bearer <token>`.
- **`X-Gateway-Secret`**: la agrega **el gateway** al invocar nuestros
  servicios. El MID **no la envía** al consumir; el gateway la descarta si se
  recibe. No se expone al consumidor.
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

`services/viajes-mid/tests/` usa `httpx.MockTransport`: sin red, deterministas.
Cubren token (cache y renovación), `401` (renovar + un reintento), `403` (sin
reintento), `5xx`/timeout con reintentos limitados, traducción de `404`/`409`,
que no se envía `X-Gateway-Secret`, las rutas públicas correctas, y la
degradación de la liquidación.

## Colección Postman

`.postman.json` referencia el workspace y la colección "Rodar Gateway — MID
Viajes (Issue #6)", con una petición por ruta de esta matriz y un "Pedir token"
que guarda el `access_token`. Variables de entorno para `GATEWAY_URL`,
`client_id`/`client_secret` (como *secret*) y scopes.
