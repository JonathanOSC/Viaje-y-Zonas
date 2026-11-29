# Puntos de prueba — Resultado esperado

## Resumen

Este documento documenta los **puntos de prueba** para la consulta punto-en-polígono mediante el endpoint `GET /zonas/verificar` y sus resultados esperados.

Las pruebas se dividen en dos niveles:

- **Pruebas de puntos:** implementadas en `tests/test_puntos.py`, permiten verificar los casos definidos y sus resultados esperados.
- **Pruebas de integración con PostGIS:** implementadas en `services/viajes-crud/tests/test_zonas_postgis.py`, verifican el comportamiento real del endpoint utilizando PostgreSQL, PostGIS y las zonas semilla.

Los puntos están dentro o fuera de las cuatro zonas semilla acordadas con Flota (ver `docs/zonas-semilla.md`).

## Puntos de prueba

| # | Nombre | lat | lng | Resultado esperado |
|---|---|---|---|---|
| P1 | Dentro zona prohibida | 4.7110 | -74.07165 | `permitida: false`, zona: "Prohibida Centro", tipo: `prohibida` |
| P2 | Dentro zona recargo (paso 7 demo) | 4.7110 | -74.0702 | `permitida: true`, zona: "Recargo Oriente", tipo: `recargo` |
| P3 | Dentro zona parqueo | 4.7092 | -74.0720 | `permitida: true`, zona: "Parqueo Sur", tipo: `parqueo` |
| P4 | Fuera de todas las zonas | 4.7125 | -74.0721 | `permitida: true`, `zonas: []` |
| P5 | Borde compartido entre parqueos | 4.7090 | -74.0730 | `permitida: true`, zonas: "Parqueo Occidente" y "Parqueo Sur" |

## Reglas de verificación

1. **Zona prohibida:** si el punto cae dentro de cualquier zona de tipo `prohibida`, `permitida` debe ser `false`.
2. **Zona de recargo:** si el punto cae dentro de una zona de tipo `recargo`, `permitida` debe ser `true`.
3. **Zona de parqueo:** si el punto cae dentro de una zona de tipo `parqueo`, `permitida` debe ser `true`.
4. **Fuera de todas las zonas:** `permitida` debe ser `true` y `zonas` debe estar vacío.
5. **Borde compartido:** si el punto pertenece a dos zonas de parqueo, deben devolverse ambas zonas, siempre que la operación espacial utilizada considere ese punto dentro de los dos polígonos.

## Cómo ejecutar

### 1. Preparar la base de datos

Levantar PostgreSQL con PostGIS y aplicar las migraciones:

```bash
docker compose up -d

python scripts/apply_migrations.py
python scripts/seed.py
```

### 2. Ejecutar las pruebas de puntos

Desde la raíz del repositorio:

```bash
pytest tests/test_puntos.py -v
```

### 3. Ejecutar las pruebas de integración con PostGIS

Configurar `TEST_DATABASE_URL` para que apunte a una base de datos dedicada de pruebas con PostGIS.

Desde la raíz del repositorio, cambiar al directorio del CRUD:

```bash
cd services/viajes-crud
```

Ejecutar las pruebas:

```bash
pytest tests/test_zonas_postgis.py -v
```

Las pruebas de integración utilizan el esquema definido mediante Alembic en la raíz del repositorio. La base de datos de pruebas debe ser independiente de la base de datos de desarrollo y no debe contener información que se necesite conservar.

## Resultados esperados

Cada prueba verifica que el resultado de la consulta coincida con el comportamiento esperado para el punto evaluado.

Se debe comprobar que:

- `resultado.permitida` coincida con el resultado esperado.
- Las zonas devueltas correspondan a las zonas que contienen el punto.
- El tipo de cada zona coincida con el definido en los datos semilla.
- Los puntos fuera de todas las zonas no produzcan falsos positivos.

## Casos críticos

- **P1 (zona prohibida):** un punto dentro de una zona prohibida no debe estar permitido. Esto valida la regla de negocio fundamental: los scooters no pueden circular por zonas prohibidas.
- **P4 (fuera de todas las zonas):** un punto fuera de todas las zonas debe estar permitido. Esto valida que no se produzcan falsos positivos al consultar las geocercas.
- **P5 (borde compartido):** permite verificar el comportamiento espacial cuando un punto se encuentra en el límite compartido entre dos polígonos de parqueo.