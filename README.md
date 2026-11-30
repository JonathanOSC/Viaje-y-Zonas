# Grupo Viajes y zonas — Persistencia propia (PostgreSQL + PostGIS)

Servicio **CRUD de Viajes y zonas** del clúster **Rodar**. Administra las tablas propias `viajes` y `zonas` sobre
**PostgreSQL administrado** con la extensión **PostGIS** para consultas punto-en-polígono (geocercas).

## Qué entrega este grupo (issue #3)

| Componente | Descripción |
|---|---|
| API CRUD (`services/viajes-crud/`) | `viajes` y `zonas`: crear, leer, actualizar, borrar, filtros y paginación |
| API MID (`services/viajes-mid/`) | Iniciar y finalizar viaje (consume Cuentas y Flota a través del gateway) |
| Persistencia | PostgreSQL administrado, credenciales por variables de entorno |
| Migraciones | Alembic versionadas, aplicables desde una BD vacía |
| Semilla | Datos semilla deterministas (4 zonas acordadas con Flota) |
| Índices | Por `usuario_id`, `estado`, fechas y geometrías (GIST) |
| PostGIS | `ST_Contains` / `ST_Within` para `GET /zonas/verificar` |

## Estructura

```
.
├── docker-compose.yml              # PostGIS local para desarrollo
├── .env.example                    # Variables de entorno (sin secretos)
├── requirements.txt
├── Dockerfile
├── alembic.ini                     # Configuración de Alembic
├── alembic/                        # Migraciones versionadas (Alembic)
├── services/
│   ├── viajes-crud/                # API CRUD de Viajes y zonas (FastAPI + SQLAlchemy)
│   │   └── app/
│   │       ├── api/routers/        # Endpoints: zonas, viajes, health
│   │       ├── core/               # Configuración
│   │       ├── models/             # Modelos SQLAlchemy (zona, viaje)
│   │       ├── schemas/            # Esquemas Pydantic de petición/respuesta
│   │       ├── repositories/       # Acceso a datos (CRUD SQL)
│   │       ├── services/           # Lógica de aplicación
│   │       └── db/                 # Sesión y base de SQLAlchemy
│   └── viajes-mid/                 # API MID de Viajes (iniciar/finalizar viaje)
│       └── app/
│           ├── api/routers/        # Endpoints: iniciar, finalizar
│           ├── core/               # Configuración
│           ├── schemas/            # Esquemas Pydantic
│           ├── services/           # Lógica de negocio (reglas de viaje)
│           ├── clients/            # Clientes HTTP a Cuentas y Flota
│           └── integrations/       # Integraciones mediante gateway
├── scripts/
│   ├── apply_migrations.py         # Aplica migraciones Alembic sobre una BD vacía
│   └── seed.py                     # Carga datos semilla deterministas
├── tests/
│   ├── conftest.py
│   └── test_puntos.py              # Puntos de prueba con resultado esperado
└── docs/
    ├── conexion.md                 # Conexión local y administrada (sin secretos)
    ├── zonas-semilla.md            # Zonas semilla acordadas con Flota
    ├── puntos-prueba.md            # Puntos de prueba y resultado esperado
    ├── evaluacion-postgis.md       # Evaluación de PostGIS vs alternativa
    └── openapi.json                # Contrato OpenAPI aprobado
```

Para levantar la API localmente, sigue la sección **Probar localmente la API CRUD de viajes**.

## Repositorios relacionados (clúster Rodar)

- **Gateway:** `gateway/` (KrakenD + tokens) — enruta `/viajes` a este servicio.
- **Flota:** CRUD de vehículos (no relacional) y MID de recomendación.
- **Cuentas:** CRUD de usuarios/billetera y MID de liquidación.

Este servicio **no almacena** usuarios, billeteras ni vehículos; esos datos pertenecen a Cuentas y Flota y se consumen por sus APIs a través del gateway.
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

La API CRUD queda en `http://localhost:8100`. `/health` y `/ready` son públicos.
Mantén esta terminal abierta mientras haces las pruebas. Para detener Uvicorn,
presiona `Ctrl+C`.

### Autenticación local y Postman

En local, usa el valor de `GATEWAY_SECRET` que aparece en tu archivo `.env`.
Si lo copiaste de `.env.example`, el valor es:

```text
replace-with-a-local-development-secret
```

Ese es únicamente un valor de desarrollo local; puedes cambiarlo por otro
secreto local, pero el header enviado debe coincidir exactamente con el valor
de `GATEWAY_SECRET` en `.env`. No uses ni publiques credenciales del Gateway o
secretos de producción.

En Postman, para las rutas `/viajes`, agrega este header:

| Key | Value |
|---|---|
| `X-Gateway-Secret` | El valor local configurado en `GATEWAY_SECRET` |

`/health` y `/ready` no requieren el header. Swagger UI está disponible en
`http://localhost:8100/docs`. En producción, el Gateway agrega
`X-Gateway-Secret` al llamar al servicio y valida los scopes OAuth2; las pruebas
locales directas al CRUD validan solo el secreto compartido.

En otra terminal, desde la raíz, ejecuta las pruebas contra una base PostGIS
**dedicada**, que el fixture limpia al iniciar:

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

Si `viajes_zonas_test` ya existe, no vuelvas a crearla; verifica que sea una
base local dedicada a pruebas antes de ejecutar pytest.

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
