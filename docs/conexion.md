# Conexión a PostgreSQL — Viajes y zonas

## Resumen

El servicio **Viajes y zonas** utiliza **PostgreSQL** con la extensión **PostGIS** para realizar consultas geoespaciales. Las credenciales y URLs de conexión se proporcionan exclusivamente mediante **variables de entorno** o secretos de la plataforma de despliegue. Nunca se publican secretos en el repositorio.

## Variables de entorno

Copie `.env.example` a `.env` y complete los valores reales antes de ejecutar el servicio.

| Variable | Descripción | Ejemplo local | Requerido |
|---|---|---|---|
| `DATABASE_URL` | URL de conexión SQLAlchemy a PostgreSQL | `postgresql+psycopg://viajes_zonas:viajes_zonas_dev@localhost:5433/viajes_zonas` | Sí |
| `DATABASE_SSL_MODE` | Modo SSL (`prefer`, `require`, `disable`) | `prefer` | No |
| `APP_ENV` | Entorno de ejecución (`local`, `managed`, `production`) | `local` | No |
| `API_CRUD_PORT` | Puerto de la API CRUD | `8100` | No |
| `API_MID_PORT` | Puerto de la API MID | `8101` | No |
| `VIAJES_CRUD_GATEWAY_SECRET` | Secreto que utiliza la API CRUD para validar la cabecera `X-Gateway-Secret` | (secreto de despliegue) | Sí |
| `VIAJES_MID_GATEWAY_SECRET` | Secreto que utiliza la API MID para validar la cabecera `X-Gateway-Secret` | (secreto de despliegue) | Sí |

Las demás variables corresponden a reglas de negocio y configuración del Gateway. Consulte `.env.example` para conocerlas.

Los secretos del CRUD y del MID deben configurarse de acuerdo con el servicio correspondiente. Si Docker Compose utiliza una variable interna llamada `GATEWAY_SECRET`, debe asignarle a cada contenedor el secreto correspondiente.

## Ejecución local (Docker)

```bash
# 1. Copie el ejemplo y complete los valores (nunca suba secretos)
cp .env.example .env

# 2. Levante PostgreSQL + PostGIS local
docker compose up -d

# 3. Verifique que la base de datos esté lista
docker compose exec db pg_isready -U viajes_zonas -d viajes_zonas

# 4. Aplique las migraciones desde una BD vacía
python scripts/apply_migrations.py

# 5. Cargue los datos semilla deterministas
python scripts/seed.py

# 6. Inicie la API CRUD
uvicorn app.main:app --app-dir services/viajes-crud --reload --port 8100
```

La API queda disponible en `http://localhost:8100`. El endpoint `/health` responde con HTTP `200`.

## Base de datos administrada (Azure / producción)

Para una base de datos administrada, por ejemplo Azure Database for PostgreSQL con PostGIS:

1. Cree el servidor y la base de datos en la plataforma.
2. Habilite la extensión `postgis` en la base de datos.
3. Obtenga la cadena de conexión con `sslmode=require`.
4. Defina `DATABASE_URL` como variable de entorno o secreto de la plataforma.
5. Defina `DATABASE_SSL_MODE=require`.
6. Ejecute `python scripts/apply_migrations.py` y `python scripts/seed.py` desde el pipeline o desde una máquina con acceso a la base de datos.

**No guarde cadenas de conexión con contraseñas en el repositorio.** Utilice GitHub Secrets o el almacén de secretos de la plataforma de despliegue.

## Aplicar migraciones y semilla

Desde una base de datos vacía, ejecute las migraciones versionadas mediante Alembic:

```bash
python scripts/apply_migrations.py
```

Después, cargue los datos semilla deterministas:

```bash
python scripts/seed.py
```

Ambos scripts deben ser idempotentes y seguros de volver a ejecutar.

## Reconectar tras un reinicio

La base de datos local utiliza un volumen Docker (`viajes_zonas_data`). Al reiniciar el contenedor, los datos persisten.

Si se elimina el volumen, se debe volver a ejecutar `apply_migrations.py` y `seed.py` para reconstruir el esquema y cargar los datos semilla desde una base de datos vacía.

## Seguridad

- Las credenciales de la base de datos se proporcionan exclusivamente mediante variables de entorno o secretos de la plataforma.
- Las APIs rechazan las peticiones que no incluyan la cabecera `X-Gateway-Secret` agregada por el Gateway.
- El CRUD y el MID validan la cabecera mediante sus respectivos secretos de configuración. No se deben utilizar valores de ejemplo en despliegues reales.
- El secreto no debe exponerse a los clientes externos ni incluirse en respuestas de la API.
- Este servicio no almacena usuarios, billeteras ni vehículos; estos datos pertenecen a Cuentas y Flota y se consultan mediante sus APIs a través del Gateway.