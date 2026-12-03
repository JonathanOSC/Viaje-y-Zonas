
# Viajes y zonas — Clúster Rodar

Microservicios responsables de la administración de viajes y geocercas, y de la coordinación del inicio y finalización de viajes dentro de la plataforma de micromovilidad Rodar.

El grupo administra sus propias tablas `viajes` y `zonas` sobre PostgreSQL con la extensión PostGIS para realizar consultas geográficas punto-en-polígono.

## Alcance del grupo

El grupo entrega dos APIs:

- **CRUD de Viajes y Zonas:** administra la persistencia propia en PostgreSQL, las consultas paginadas, las validaciones geográficas y la administración de zonas.
- **MID de Viajes:** coordina el ciclo de vida de los viajes y consume los servicios de Cuentas y Flota a través del API Gateway.

El contrato OpenAPI acordado es la fuente de verdad para rutas, modelos, scopes, respuestas y errores. No se debe acceder directamente a la base de datos de otro grupo.

## Componentes entregados

| Componente | Descripción |
|---|---|
| API CRUD (`services/viajes-crud/`) | Administración de viajes y zonas, consultas, filtros y paginación. |
| API MID (`services/viajes-mid/`) | Orquestación del inicio y finalización de viajes. |
| Persistencia | PostgreSQL con PostGIS y credenciales configuradas mediante variables de entorno. |
| Migraciones | Alembic versionado y aplicable desde una base de datos vacía. |
| Semilla | Datos deterministas con cuatro zonas acordadas con Flota. |
| Índices | Índices por `usuario_id`, `estado`, fechas y geometrías mediante GIST. |
| Consultas geográficas | Uso de `ST_Contains` y `ST_Within` para verificar zonas mediante `GET /zonas/verificar`. |

## Flujo principal

1. **Iniciar viaje:** validar el usuario y su saldo en Cuentas, consultar y reservar el vehículo en Flota y persistir el viaje.
2. **Finalizar viaje:** verificar la localidad con Flota, verificar las geocercas propias, persistir el cierre, liberar el vehículo y solicitar la liquidación a Cuentas.
3. **Manejo de errores:** gestionar los errores parciales sin afirmar que una liberación de vehículo o liquidación se completó cuando el servicio dependiente no la confirmó.

## Integraciones

| Consumidor / proveedor | Operación |
|---|---|
| MID Flota → Viajes y Zonas | `GET /zonas/verificar?lat&lng` |
| MID Cuentas → Viajes y Zonas | `GET /viajes/{id}`, `GET /zonas/{id}` |
| MID Viajes → Cuentas | `GET /usuarios/{id}/billetera`, `POST /liquidaciones` |
| MID Viajes → Flota | `GET /vehiculos/{id}`, `PATCH /vehiculos/{id}/estado`, `GET /localidades/verificar` |

Las llamadas entre servicios pasan por el API Gateway, de acuerdo con las rutas y permisos definidos para cada integración. El Gateway agrega el encabezado `X-Gateway-Secret` a las solicitudes dirigidas a los servicios; este secreto no se expone a los consumidores.

Para la verificación de zonas, la ruta pública configurada en el Gateway es:

```http
GET /viajes/zonas/verificar?lat={lat}&lng={lng}
```

Esta ruta se redirige internamente al endpoint del CRUD:

```http
GET /zonas/verificar?lat={lat}&lng={lng}
```

## Estructura del repositorio

```text
.
├── docker-compose.yml              # Orquesta db + migrate + crud + mid
├── .env.example                    # Variables de entorno sin secretos
├── .dockerignore                   # Contexto de build mínimo
├── requirements.txt                # Dependencias Python (base del repo)
├── services/
│   ├── viajes-crud/                # API CRUD de Viajes y Zonas
│   │   ├── Dockerfile              # Imagen del CRUD
│   │   ├── alembic.ini             # Configuración de Alembic
│   │   ├── alembic/                # Migraciones versionadas
│   │   └── app/
│   │       ├── api/routers/        # Endpoints: zonas y health
│   │       ├── core/               # Configuración y seguridad
│   │       ├── schemas/            # Esquemas Pydantic
│   │       ├── repositories/       # Acceso a datos (SQL + PostGIS)
│   │       ├── services/           # Lógica de aplicación
│   │       └── db/                 # Sesión SQLAlchemy y semilla
│   └── viajes-mid/                 # API MID de Viajes
│       ├── Dockerfile              # Imagen del MID
│       └── app/
│           ├── api/routers/        # Endpoints: iniciar y finalizar
│           ├── core/               # Configuración
│           ├── schemas/            # Esquemas Pydantic
│           ├── services/           # Lógica de negocio
│           ├── clients/            # Clientes HTTP a Cuentas y Flota
│           └── integrations/       # Integraciones mediante Gateway
├── scripts/
│   ├── apply_migrations.py         # Aplica migraciones Alembic
│   └── seed.py                     # Carga datos semilla
├── tests/
│   ├── conftest.py
│   └── test_puntos.py              # Puntos de prueba geográficos
└── docs/
    ├── conexion.md                 # Conexión local y administrada
    ├── zonas-semilla.md            # Zonas semilla acordadas con Flota
    ├── puntos-prueba.md            # Puntos de prueba y resultados esperados
    ├── evaluacion-postgis.md       # Evaluación de PostGIS
    ├── openapi-crud.yaml           # Contrato OpenAPI de la API CRUD
    └── openapi-mid.yaml            # Contrato OpenAPI de la API MID
```

## Ejecución en local

### 1. Configurar variables de entorno

Copiar el archivo de ejemplo y completar los valores correspondientes:

```bash
cp .env.example .env
```

No se deben subir archivos `.env` ni credenciales reales al repositorio.

### 2. Levantar todo el entorno con un solo comando

```bash
docker compose up --build
```

Esto construye y arranca, en orden, con healthchecks que garantizan la secuencia:

1. **db** — PostgreSQL + PostGIS (volumen persistente `viajes_zonas_data`).
2. **migrate** — espera a la BD, aplica las migraciones Alembic y carga la semilla de zonas. Es un contenedor de un solo uso: se ejecuta y termina.
3. **crud** — API CRUD de Viajes y zonas, en `http://localhost:8100`.
4. **mid** — API MID de Viajes, en `http://localhost:8101`.

Verificar que están arriba:

```bash
docker compose ps
curl http://localhost:8100/health
curl http://localhost:8101/health
```

El endpoint `/health` (liveness) responde `200` sin tocar dependencias. Ambos servicios exponen además `/ready` (readiness): el del CRUD verifica la conexión a PostgreSQL; el del MID confirma que la configuración de dependencias está cargada.

Parar o reiniciar:

```bash
docker compose down       # detiene y elimina contenedores (conserva la BD)
docker compose down -v    # además borra el volumen (reinicia la BD desde cero)
```

Reiniciar los servicios **no** borra la base de datos: el volumen la conserva.

#### Variables de entorno

Todas las URLs de dependencias (gateway, Cuentas, Flota) y los secretos se inyectan por entorno; no hay nada escrito en duro. El compose trae valores de desarrollo por defecto, así que levanta sin `.env`. Para apuntar a servicios reales, copie `.env.example` a `.env` y complete los valores. **`.env` está ignorado por Git**; solo se versiona `.env.example`. Ningún valor por defecto sirve en producción.

### Alternativa: ejecución manual (sin Docker)

```bash
# Con una BD PostGIS ya disponible y DATABASE_URL exportada:
cd services/viajes-crud
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload --port 8100
```

## Ejecución de pruebas

Las pruebas del servicio CRUD se ejecutan desde el directorio `services/viajes-crud`:

```bash
cd services/viajes-crud
pytest
```

Las pruebas HTTP y de validación funcionan sin PostgreSQL. Las pruebas de persistencia y geocercas requieren que `TEST_DATABASE_URL` apunte a una base de datos dedicada con PostGIS.

Estas pruebas reinicializan el esquema definido en `services/viajes-crud/alembic/`, igual que el servicio CRUD.

Las pruebas del MID simulan Cuentas, Flota, Gateway y el CRUD; no requieren
credenciales ni servicios remotos:

```powershell
Push-Location services\viajes-mid
python -m pip install -r requirements.txt
python -m pytest -q
Pop-Location
```

Para ejecutar únicamente el flujo E2E simulado (desde la raíz del repositorio):

```powershell
Push-Location services\viajes-mid
python -m pytest tests\test_flujo_e2e_simulado.py -q
Pop-Location
```

También se puede correr en Docker, sin arrancar CRUD ni depender de credenciales
productivas. Desde la raíz, reconstruye la imagen para incluir las pruebas actuales:

```powershell
docker compose build mid
docker compose run --rm --no-deps mid pytest tests/test_flujo_e2e_simulado.py -q
```

Para probar el flujo contra servicios reales, ejecuta el MID en
`http://localhost:8101` y configura credenciales OAuth2 válidas, los servicios
de Cuentas/Flota y el Gateway. El MID también necesita el scope
`viajes:escribir` concedido por el líder del Gateway para invocar
internamente `POST /viajes`; esa ruta no debe exponerse a clientes finales.
En Postman, usa `POST http://localhost:8101/viajes/iniciar` con **Body → raw →
JSON**:

```json
{
  "usuarioId": "1000000002",
  "vehiculoId": "veh-0001"
}
```

El MID toma el origen y batería desde Flota, consulta `saldo` en Cuentas y
genera `inicioEn`. Las pruebas locales automatizadas simulan esas dependencias;
la solicitud de Postman solo completará el flujo si el Gateway, sus scopes y
las APIs reales están configurados. No envíes secretos del MID en Postman.

## Repositorios relacionados — Clúster Rodar

- **Gateway:** `gateway/` (KrakenD + tokens). Enruta las solicitudes hacia los servicios del grupo.
- **Flota:** administra el CRUD de vehículos y el MID de recomendación.
- **Cuentas:** administra el CRUD de usuarios y billeteras, y el MID de liquidación.

Este grupo no almacena usuarios, billeteras ni vehículos. Estos datos pertenecen a Cuentas y Flota, y se consultan mediante sus APIs a través del Gateway.

## Documentación del repositorio

- [Issue #2: incorporar y validar contratos OpenAPI CRUD y MID](https://github.com/JonathanOSC/Viaje-y-Zonas/issues/2) — seguimiento de contratos y acuerdos de integración.
- [Issue #9: seleccionar, justificar e integrar una API de tercero](https://github.com/JonathanOSC/Viaje-y-Zonas/issues/9) — selección e integración de Nominatim.
- [Contrato OpenAPI CRUD](docs/openapi-crud.yaml).
- [Contrato OpenAPI MID](docs/openapi-mid.yaml).
- [Contribución y Pull Requests](CONTRIBUTING.md).
- [Configuración de GitHub, tablero y protección de ramas](docs/GITHUB_WORKFLOW.md).

## Probar localmente la API CRUD de viajes

En PowerShell, desde la raíz del repositorio:

```powershell
python -m pip install -r services\viajes-crud\requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# Si ya existe .env, no se sobrescribe. Añade esta variable solo si falta:
if (-not (Select-String -Path .env -Pattern '^GATEWAY_SECRET=' -Quiet)) {
    Add-Content .env 'GATEWAY_SECRET=replace-with-a-local-development-secret'
}

docker compose up -d db
Push-Location services\viajes-crud
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --port 8100
```

La API CRUD queda en `http://localhost:8100`. `/health` y `/ready` son públicos. Mantén esta terminal abierta mientras haces las pruebas. Para detener Uvicorn, presiona `Ctrl+C`.

### Autenticación local y Postman

En local, usa el valor de `GATEWAY_SECRET` que aparece en tu archivo `.env`. Si lo copiaste de `.env.example`, el valor es:

```text
replace-with-a-local-development-secret
```

Ese es únicamente un valor de desarrollo local; puedes cambiarlo por otro secreto local, pero el header enviado debe coincidir exactamente con el valor de `GATEWAY_SECRET` en `.env`. No uses ni publiques credenciales del Gateway o secretos de producción.

En Postman, para las rutas `/viajes`, agrega este header:

| Key | Value |
|---|---|
| `X-Gateway-Secret` | El valor local configurado en `GATEWAY_SECRET` |

`/health` y `/ready` no requieren el header. Swagger UI está disponible en `http://localhost:8100/docs`. En producción, el Gateway agrega `X-Gateway-Secret` al llamar al servicio y valida los scopes OAuth2; las pruebas locales directas al CRUD validan solo el secreto compartido.

En otra terminal, desde la raíz, ejecuta las pruebas contra una base PostGIS **dedicada**, que el fixture limpia al iniciar:

```powershell
$testDb = (docker compose exec -T db psql -U viajes_zonas -tAc "SELECT 1 FROM pg_database WHERE datname = 'viajes_zonas_test'" | Out-String).Trim()
if ($testDb -ne "1") {
    docker compose exec -T db createdb -U viajes_zonas viajes_zonas_test
}
$env:TEST_DATABASE_URL = "postgresql+psycopg2://viajes_zonas:viajes_zonas_dev@localhost:5433/viajes_zonas_test"
Push-Location services\viajes-crud
python -m pytest
Pop-Location
```

Si `viajes_zonas_test` ya existe, no vuelvas a crearla; verifica que sea una base local dedicada a pruebas antes de ejecutar pytest.

## Estado del desarrollo

El repositorio se encuentra en fase de desarrollo. La documentación establece como referencias iniciales:

- Saldo mínimo: **5.000 COP**.
- Batería mínima del vehículo: **15 %**.
- Reserva atómica del vehículo en Flota.
- Tarifa base, recargos y promociones descritos por el clúster.

La API de terceros seleccionada por el grupo es **Nominatim (OpenStreetMap)**, aprobada para geocodificación inversa. El adaptador está en `services/viajes-mid/app/integrations/` y lo usa `POST /viajes/{id}/finalizar` para devolver `direccionDestino` (dirección legible del punto final); si Nominatim falla, el viaje igual finaliza y se advierte `direccion_no_disponible`.

Antes de implementar las reglas definitivas deben acordarse el redondeo exacto de minutos, el cuerpo definitivo de liquidación, la exposición interna de `POST /viajes`, los scopes y credenciales del Gateway y la administración de zonas.

Las decisiones pendientes se registran en el ADR correspondiente y deben resolverse mediante los Issues del repositorio.

## Flujo de trabajo

El desarrollo se organiza mediante las siguientes ramas:

- `main`: rama estable.
- `develop`: rama de integración.
- `feature/*`, `fix/*`, `test/*`, `docs/*` y `chore/*`: ramas de trabajo asociadas a Issues.

Todo cambio debe integrarse mediante un Pull Request revisado y con las comprobaciones de CI aprobadas.

Consultar [CONTRIBUTING.md](CONTRIBUTING.md) y [docs/GITHUB_WORKFLOW.md](docs/GITHUB_WORKFLOW.md) para conocer las reglas de colaboración.

## Requisitos del proyecto

Cada grupo debe entregar:

- API CRUD con persistencia propia.
- API MID con al menos dos endpoints.
- Contratos OpenAPI.
- Pruebas automatizadas.
- Pipeline de CI/CD.
- Consumo de una API de terceros.
- Documentación para la integración mediante el API Gateway.

La sustentación requiere que cada integrante pueda explicar y modificar los componentes implementados.

## Ficha técnica: Nominatim (OpenStreetMap)

- **Decisión del grupo:** Nominatim fue aprobado para geocodificación inversa. El MID lo invoca al finalizar un viaje (campo `direccionDestino`), sin bloquear el cierre si el proveedor falla.
- **Nombre y enlace oficial:** Nominatim, servicio de geocodificación de OpenStreetMap. [API de reverse geocoding](https://nominatim.org/release-docs/latest/api/Reverse/) y [política de uso](https://operations.osmfoundation.org/policies/nominatim/).
- **Finalidad y regla funcional:** resolver una coordenada GPS a un nombre de lugar y componentes de dirección para apoyar la presentación y trazabilidad del viaje. La respuesta identifica el objeto de OpenStreetMap más cercano; no es una dirección garantizada para el punto exacto ni reemplaza las geocercas de PostGIS o Flota.
- **Datos que consume el MID:** latitud y longitud WGS84 del punto consultado. El adaptador solicita a Nominatim un nombre legible y componentes de dirección; no envía identificadores de usuario, viajes ni otros datos personales.
- **Bloque `address`:** el adaptador conserva el bloque `address` **completo** de la respuesta de Nominatim, con todas las claves presentes para el punto consultado (`road`, `neighbourhood`, `suburb`, `city`, `state`, `ISO3166-2-lvl4`, `region`, `postcode`, `country`, `country_code` y cualquier otra clave que devuelva el proveedor). Los valores escalares se normalizan a texto (por ejemplo, un `postcode` numérico se expone como string) y las claves cuyo valor sea una estructura anidada o nula se descartan, ya que `address` es un mapeo plano. Los campos opcionales ausentes simplemente no aparecen; el adaptador no inventa ni exige claves.
- **Razón de selección y alternativas:** Nominatim resuelve geocodificación inversa con datos abiertos y sin una clave o costo por solicitud en el servidor público, adecuada para el uso moderado de este proyecto. Las APIs comerciales de mapas pueden ofrecer cuotas, SLA y soporte según su plan, pero implican credenciales y costos sujetos al proveedor. Una instancia propia de Nominatim permite mayor control, a cambio de infraestructura y operación. Una API de clima no responde a la necesidad de convertir coordenadas en lugares.
- **Límites y costo:** el servidor público de Nominatim no ofrece SLA y su política establece un máximo de una solicitud por segundo por aplicación, uso moderado, identificación del cliente y caché. No se debe usar para autocomplete ni geocodificación masiva. El adaptador limita llamadas a una por segundo por instancia, aplica caché acotada y reintentos finitos. El servicio público no cobra por solicitud; capacidad y condiciones pueden cambiar, por lo que debe revisarse su política antes de desplegar.
- **Autenticación e identificación:** el endpoint público no requiere API key. `NOMINATIM_USER_AGENT` configura un User-Agent identificable con un contacto del proyecto. No se incluyen credenciales en el repositorio.
- **Configuración:** URL, User-Agent, ruta reverse, timeout, reintentos, espera entre solicitudes y caché se obtienen de variables de entorno o de `.env`; no hay valores configurables del proveedor codificados en la aplicación. `.env.example` aporta valores predeterminados y `.env` los sobrescribe cuando existe; las variables de entorno tienen prioridad.
- **Atribución:** las respuestas resueltas incluyen `© OpenStreetMap contributors`. Ver [copyright y atribución OSM](https://www.openstreetmap.org/copyright).
- **Resiliencia y degradación:** timeout explícito, hasta dos reintentos con backoff acotado y caché en memoria con TTL y tamaño configurables. Si el proveedor no responde, falla o limita el tráfico, el adaptador devuelve `status="degraded"` con los campos de dirección vacíos; si no existe resultado, devuelve `status="not_found"`. No expone cuerpo, URL, excepción ni detalles internos del proveedor. El MID debe tratar ambos estados como ausencia de geocodificación y no basar decisiones de viaje o geocerca en esa respuesta.
- **Uso al desplegar:** conservar una única instancia compartida del adaptador por proceso. Si se ejecutan múltiples procesos o réplicas contra el servidor público, hace falta un limitador compartido entre ellos o cambiar a una instancia o proveedor apropiado; los límites locales de cada proceso por sí solos no coordinan ese tráfico.

La integración se mantiene aislada en `services/viajes-mid/app/integrations/` y aún no añade una ruta pública: el contrato `docs/openapi-mid.yaml` no define un endpoint de geocodificación.

Con las dependencias instaladas, ejecutar `python -m pytest -q` desde `services/viajes-mid`. Las pruebas usan `httpx.MockTransport` y no requieren acceso a internet.

## Integración y despliegue continuo (CI/CD)

Pipelines en `.github/workflows/` con GitHub Actions. Por regla del proyecto,
ningún workflow usa el evento `push`.

### `ci.yml` — al abrir, sincronizar o reabrir un Pull Request

Cuatro verificaciones que deben pasar para poder fusionar (activar "required
status checks" en la protección de `develop` y `main`):

- **test-crud**: pruebas del CRUD contra un PostgreSQL + PostGIS efímero (service
  container), con `TEST_DATABASE_URL`.
- **test-mid**: pruebas del MID sin red (adaptadores simulados con `httpx.MockTransport`).
- **lint**: Ruff sobre `services/` y validación de los contratos OpenAPI
  (`docs/openapi-crud.yaml`, `docs/openapi-mid.yaml`) con Redocly.
- **build**: construcción de las imágenes Docker de CRUD y MID (no publica).

### `deploy.yml` — al fusionar un PR a `main`

Se dispara con `pull_request` cerrado y `merged == true`. Publica las imágenes en
**Azure Container Registry (ACR)**, despliega cada servicio en **Azure Container
Apps (ACA)** y ejecuta una prueba de humo (`/health` = 200) de CRUD y MID.

**Plataforma:** ACA + ACR + Azure Database for PostgreSQL, según el diagrama de
arquitectura del clúster. Se despliega un servicio por API (CRUD y MID por
separado), cada uno con su imagen y su ruta en el gateway. Direcciones por el
FQDN estable que entrega ACA, no por IP.

**Estado:** `ci.yml` está operativo. `deploy.yml` queda listo pero **pendiente de
crear la infraestructura en Azure** (ACR, entorno y Container Apps, PostgreSQL) y
de cargar los GitHub Secrets documentados en el encabezado de `deploy.yml`
(`AZURE_CREDENTIALS`, `ACR_*`, `AZURE_RESOURCE_GROUP`, `ACA_APP_*`, URLs y
secretos del gateway). Hasta entonces, el despliegue y el smoke test no tienen
destino real.

### Ejecución local de las verificaciones

```bash
# Lint de código
pip install ruff && ruff check services

# Pruebas del MID (sin red)
cd services/viajes-mid && python -m pytest -q

# Pruebas del CRUD (requieren PostgreSQL + PostGIS y TEST_DATABASE_URL)
cd services/viajes-crud && python -m pytest -q

# Construcción de imágenes
docker build -f services/viajes-crud/Dockerfile -t viajes-crud:local .
docker build -f services/viajes-mid/Dockerfile  -t viajes-mid:local  .
```
