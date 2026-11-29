# Viajes y zonas — Clúster Rodar

Microservicios responsables de la administración de viajes y geocercas, y de la coordinación del inicio y finalización de viajes dentro de la plataforma de micromovilidad Rodar.

## Alcance del grupo

El grupo entrega dos APIs:

- **CRUD de Viajes y Zonas:** persistencia propia en PostgreSQL, consultas paginadas, validaciones geográficas y administración de zonas.
- **MID de Viajes:** orquesta el ciclo de vida del viaje y consume Cuentas y Flota a través del API Gateway.

El contrato OpenAPI acordado es la fuente de verdad para rutas, modelos, scopes, respuestas y errores. No se debe acceder directamente a la base de datos de otro grupo.

## Flujo principal

1. Iniciar viaje: validar usuario y saldo en Cuentas, consultar y reservar el vehículo en Flota, y persistir el viaje.
2. Finalizar viaje: verificar localidad con Flota, verificar geocercas propias, persistir el cierre, liberar el vehículo y solicitar la liquidación a Cuentas.
3. Manejar errores parciales sin afirmar que una liberación o liquidación se completó cuando el servicio dependiente no la confirmó.

## Integraciones

| Consumidor / proveedor | Operación |
| --- | --- |
| MID Flota → Viajes y zonas | `GET /zonas/verificar?lat&lng` |
| MID Cuentas → Viajes y zonas | `GET /viajes/{id}`, `GET /zonas/{id}` |
| MID Viajes → Cuentas | `GET /usuarios/{id}/billetera`, `POST /liquidaciones` |
| MID Viajes → Flota | `GET /vehiculos/{id}`, `PATCH /vehiculos/{id}/estado`, `GET /localidades/verificar` |

Las llamadas entre servicios pasan por el gateway. El gateway agrega `X-Gateway-Secret`; no se expone a consumidores.

## Documentación del repositorio

- [Issue #2: incorporar y validar contratos OpenAPI CRUD y MID](https://github.com/JonathanOSC/Viaje-y-Zonas/issues/2) — contratos OpenAPI versionados; pendientes la revisión cruzada y los acuerdos del Gateway.
- [Contrato OpenAPI CRUD](docs/openapi-crud.yaml).
- [Contrato OpenAPI MID](docs/openapi-mid.yaml).
- [Contribución y Pull Requests](CONTRIBUTING.md).
- [Configuración de GitHub, tablero y protección de ramas](docs/GITHUB_WORKFLOW.md).

## Estado del desarrollo

El repositorio se encuentra en fase inicial. La documentación entregada ya fija el saldo mínimo de **5.000 COP**, la batería mínima de **15 %**, la reserva atómica de Flota, la tarifa base y los recargos/promociones descritos por el clúster. Antes de implementar deben acordarse el redondeo exacto de minutos, el cuerpo definitivo de liquidación, la exposición interna de `POST /viajes`, los scopes y credenciales del Gateway, la administración de zonas y el API de tercero que consumirá el MID. Las decisiones pendientes se registran en el ADR y deben resolverse por Issue.

## Flujo de trabajo

- `main`: estable.
- `develop`: integración.
- ramas `feature/*`, `fix/*`, `test/*`, `docs/*` y `chore/*`: trabajo por Issue.
- Todo cambio entra mediante Pull Request revisado y CI aprobado.

Ver [CONTRIBUTING.md](CONTRIBUTING.md) y [docs/GITHUB_WORKFLOW.md](docs/GITHUB_WORKFLOW.md).

## Requisitos del proyecto

Cada grupo debe entregar CRUD, MID (mínimo dos endpoints), contratos OpenAPI, persistencia propia, pruebas, pipeline, consumo de API de tercero y documentación para la integración a través del gateway. La sustentación requiere que cada integrante pueda explicar y modificar lo implementado.

## Ficha técnica: Nominatim (OpenStreetMap)

- **Decisión del grupo:** Nominatim fue aprobado para geocodificación inversa. Este cambio entrega el adaptador aislado; su invocación desde un flujo de negocio del MID queda para el issue/branch que implemente esa orquestación.
- **Nombre y enlace oficial:** Nominatim, servicio de geocodificación de OpenStreetMap. [API de reverse geocoding](https://nominatim.org/release-docs/latest/api/Reverse/) y [política de uso](https://operations.osmfoundation.org/policies/nominatim/).
- **Finalidad y regla funcional:** resolver una coordenada GPS a un nombre de lugar y componentes de dirección para apoyar la presentación y trazabilidad del viaje. La respuesta identifica el objeto de OpenStreetMap más cercano; no es una dirección garantizada para el punto exacto ni reemplaza las geocercas de PostGIS/Flota.
- **Datos que consume el MID:** latitud y longitud WGS84 del punto consultado. El adaptador solicita a Nominatim un nombre legible y componentes de dirección; no envía identificadores de usuario, viajes ni otros datos personales.
- **Razón de selección y alternativas:** Nominatim resuelve geocodificación inversa con datos abiertos y sin una clave o costo por solicitud en el servidor público, adecuada para el uso moderado de este proyecto. Las APIs comerciales de mapas pueden ofrecer cuotas/SLA y soporte según su plan, pero implican credenciales y costos sujetos a proveedor. Una instancia propia de Nominatim permite mayor control, a cambio de infraestructura y operación. Una API de clima no responde a la necesidad de convertir coordenadas en lugares.
- **Límites y costo:** el servidor público de Nominatim no ofrece SLA y su política establece un máximo de una solicitud por segundo por aplicación, uso moderado, identificación del cliente y caché. No se debe usar para autocomplete ni geocodificación masiva. El adaptador limita llamadas a una por segundo por instancia, aplica caché acotada y reintentos finitos. El servicio público no cobra por solicitud; capacidad y condiciones pueden cambiar, por lo que debe revisarse su política antes de desplegar.
- **Autenticación e identificación:** el endpoint público no requiere API key. `NOMINATIM_USER_AGENT` configura un User-Agent identificable con un contacto del proyecto. No se incluyen credenciales en el repositorio.
- **Configuración:** URL, User-Agent, ruta reverse, timeout, reintentos, espera entre solicitudes y caché se obtienen de variables de entorno o de `.env`; no hay valores configurables del proveedor codificados en la aplicación. Si `.env` no existe, la configuración carga `.env.example` para facilitar pruebas locales; las variables de entorno tienen prioridad.
- **Atribución:** las respuestas resueltas incluyen `© OpenStreetMap contributors`. Ver [copyright y atribución OSM](https://www.openstreetmap.org/copyright).
- **Resiliencia y degradación:** timeout explícito, hasta dos reintentos con backoff acotado y caché en memoria con TTL/tamaño configurables. Si el proveedor no responde, falla o limita el tráfico, el adaptador devuelve `status="degraded"` con los campos de dirección vacíos; si no existe resultado, devuelve `status="not_found"`. No expone cuerpo, URL, excepción ni detalles internos del proveedor. El MID debe tratar ambos estados como ausencia de geocodificación y no basar decisiones de viaje o geocerca en esa respuesta.
- **Uso al desplegar:** conservar una única instancia compartida del adaptador por proceso. Si se ejecutan múltiples procesos o réplicas contra el servidor público, hace falta un limitador compartido entre ellos o cambiar a una instancia/proveedor apropiado; los límites locales de cada proceso por sí solos no coordinan ese tráfico.

La integración se mantiene aislada en `services/viajes-mid/app/integrations/` y aún no añade una ruta pública: el contrato `docs/openapi-mid.yaml` no define un endpoint de geocodificación.

Con las dependencias instaladas, ejecutar `python -m pytest -q` desde `services/viajes-mid`. Las pruebas usan `httpx.MockTransport` y no requieren acceso a internet.
