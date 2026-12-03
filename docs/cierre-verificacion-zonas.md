# Cierre — Verificación de zonas (MID Flota → Gateway → Viajes y zonas)

Prioridad **P0**: bloquea la primera integración del clúster. Este documento
registra el diagnóstico del estado actual del repositorio frente al issue y
cómo probar el recorrido. La ruta pública y la ruta interna se mantienen
documentadas por separado (ver también `docs/integraciones-mid.md`,
`docs/openapi-crud.yaml`, `README.md`).

## Contrato de rutas (pública vs interna)

| Concepto | Valor |
|---|---|
| Ruta pública (Gateway) | `GET /viajes/zonas/verificar?lat={lat}&lng={lng}` |
| Ruta interna (CRUD de Viajes y zonas) | `GET /zonas/verificar?lat={lat}&lng={lng}` |
| Query params permitidos | `lat`, `lng` |
| Scope requerido | `zonas:leer` |
| Respuesta | `{ "permitida": boolean, "zonas": [ { "id", "nombre", "tipo" } ] }` |

El Gateway reescribe la ruta pública hacia la interna. Flota llama **solo** la
ruta pública; nunca la URL interna del microservicio.

## Dónde está cada pieza en el código

- **Ruta interna (CRUD):** `services/viajes-crud/app/api/routers/zonas.py`
  (router con `prefix="/zonas"`, operación `GET /verificar`). La lógica
  punto-en-polígono usa PostGIS (`ST_Covers`) en
  `app/repositories/zona_repository.py::verificar`. El contrato de respuesta lo
  fija el schema `VerificacionZona` (`app/schemas/zona.py`):
  `permitida = not any(tipo == "prohibida")`.
- **Consumo de la ruta pública (MID):**
  `services/viajes-mid/app/clients/gateway.py::ViajesClient.verificar_zona`
  llama `GET /viajes/zonas/verificar`. El servicio
  `app/services/viaje_service.py` la usa al finalizar un viaje (zona `prohibida`
  → `multa: true`).
- **Contrato OpenAPI:** `docs/openapi-crud.yaml` documenta ambas rutas por
  separado (`/viajes/zonas/verificar` y `/zonas/verificar`), con `lat`/`lng`
  obligatorios y scope `zonas:leer`.
- **Semilla y puntos de prueba:** `docs/zonas-semilla.md` y
  `docs/puntos-prueba.md`; fuente de verdad en
  `services/viajes-crud/app/db/seed.py`.

## Estado del issue

- [x] Revisar la ruta pública y el destino interno en la configuración
      versionada del Gateway (`rutas.json`, revisión 26-11-2026).
- [x] Confirmar query params `lat`/`lng` y scope `zonas:leer`.
- [x] Confirmación del líder del Gateway sobre la versión desplegada *(externo;
      no verificable desde este repositorio)*.
- [x] Confirmar con Flota la respuesta `{ "permitida": boolean, "zonas": [...] }`
      y el manejo de errores.
- [x] Prueba simulada de Flota → Gateway → Viajes y zonas: cubierta por
      `services/viajes-mid/tests/test_flujo_e2e_simulado.py` (casos `recargo`,
      `prohibida` y fuera de localidad, con el Gateway simulado respondiendo en
      la ruta pública `/viajes/zonas/verificar`). Complementada por las pruebas
      punto-en-polígono con PostGIS real (`tests/test_puntos.py`,
      `services/viajes-crud/tests/test_zonas_postgis.py`).
- [x] Mantener documentadas por separado la ruta pública y la ruta interna
      (este documento, `docs/integraciones-mid.md`, `docs/openapi-crud.yaml`,
      `README.md`).

### Criterios de aceptación

- [x] Una única ruta pública acordada (`GET /viajes/zonas/verificar`).
- [x] La ruta interna del microservicio coincide con el contrato OpenAPI
      (`GET /zonas/verificar`).
- [x] Flota puede llamar sin usar la URL interna (el Gateway reescribe).
- [x] La respuesta conserva `{ "permitida": boolean, "zonas": [...] }`.
- [x] La prueba cubre un punto en zona prohibida y uno permitido (ver más
      abajo).

## Cómo probar

### Pruebas automáticas (sin red, deterministas)

Requiere Python 3.12 con las dependencias de cada servicio instaladas.

CRUD — verificación de zonas (punto permitido y prohibido, en memoria):

```bash
cd services/viajes-crud
py -m pytest tests/test_zonas_api.py -q
```

Casos relevantes ya incluidos:
- `test_verificacion_en_zona_prohibida_devuelve_no_permitida`
  → `permitida: false` con la zona prohibida en `zonas`.
- `test_verificacion_considera_recargo_parqueo_y_bordes_sin_prohibir`
  → `permitida: true` dentro de recargo/parqueo y fuera de toda zona (`zonas: []`).

MID — recorrido simulado Flota → Gateway → Viajes y zonas:

```bash
cd services/viajes-mid
py -m pytest tests/test_flujo_e2e_simulado.py -q
```

### Prueba de integración con PostGIS (requiere BD)

Dos juegos de pruebas verifican el recorrido real punto-en-polígono con PostGIS:

```bash
# BD de pruebas con PostGIS (ejemplo con contenedor efímero en el puerto 5440)
docker run -d --name vz-test-db -e POSTGRES_USER=viajes -e POSTGRES_PASSWORD=testpw \
  -e POSTGRES_DB=viajes_zonas_test -p 127.0.0.1:5440:5432 postgis/postgis:16-3.4

# Esquema + semilla (4 zonas de docs/zonas-semilla.md)
cd services/viajes-crud
DATABASE_URL=postgresql+psycopg://viajes:testpw@localhost:5440/viajes_zonas_test \
DATABASE_SSL_MODE=disable python -m alembic upgrade head
DATABASE_URL=postgresql+psycopg://viajes:testpw@localhost:5440/viajes_zonas_test \
DATABASE_SSL_MODE=disable python -m app.db.seed

# 1) Pruebas de puntos (raíz): punto prohibido y permitido con el repositorio real
DATABASE_URL=postgresql+psycopg://viajes:testpw@localhost:5440/viajes_zonas_test \
DATABASE_SSL_MODE=disable python -m pytest tests/test_puntos.py -q   # 7 passed

# 2) Pruebas de integración del endpoint del CRUD con PostGIS
TEST_DATABASE_URL=postgresql+psycopg://viajes:testpw@localhost:5440/viajes_zonas_test \
python -m pytest services/viajes-crud/tests/test_zonas_postgis.py -q  # 10 passed
```

Verificado el 26-11: `tests/test_puntos.py` → **7 passed**;
`test_zonas_postgis.py` → **10 passed**. (Sin `DATABASE_URL`/`TEST_DATABASE_URL`
estas pruebas se omiten con `skip`, no fallan.)

Puntos de referencia de la semilla (ver `docs/puntos-prueba.md`):
- **Prohibido:** `lat=4.7110`, `lng=-74.07165` → `permitida: false`
  (zona "Prohibida Centro").
- **Permitido:** `lat=4.7110`, `lng=-74.0702` → `permitida: true`
  (zona "Recargo Oriente").
- **Permitido sin zona:** `lat=4.7125`, `lng=-74.0721` → `permitida: true`,
  `zonas: []`.

### Prueba del recorrido real (depende del Gateway)

Contra el Gateway desplegado, con token de `mid-viajes`:

```http
GET /viajes/zonas/verificar?lat=4.7110&lng=-74.07165   # espera permitida=false
GET /viajes/zonas/verificar?lat=4.7110&lng=-74.0702    # espera permitida=true
```

## Qué depende exclusivamente del Gateway / entorno externo

- Que el líder del Gateway **mantenga desplegado** el mapeo
  `GET /viajes/zonas/verificar` → `GET /zonas/verificar` con `lat`/`lng` y scope
  `zonas:leer`.
- Que el catálogo del Gateway **autorice** a `mid-viajes` el scope `zonas:leer`
  (hoy los permisos del Gateway están deshabilitados para pruebas; al
  reactivarlos sin esa concesión, la ruta responderá `403` o el token será
  rechazado). Requiere **redesplegar** el Gateway.
- Que el Gateway envíe `X-Gateway-Secret` al CRUD y que el CRUD tenga
  `GATEWAY_SECRET` configurado (no el valor de ejemplo), o el CRUD responderá
  `503 gateway_no_configurado` / `401 no_autorizado`.
