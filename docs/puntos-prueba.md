# Puntos de prueba — Resultado esperado

## Resumen

Este documento documenta los **puntos de prueba** para la consulta punto-en-polígono
(`GET /zonas/verificar`) y su **resultado esperado**. El endpoint real con PostGIS y estas
zonas semilla se prueba en `services/viajes-crud/tests/test_zonas_postgis.py`.

Los puntos están dentro o fuera de las 4 zonas semilla acordadas con Flota (ver
`docs/zonas-semilla.md`).

## Puntos de prueba

| # | Nombre | lat | lng | Resultado esperado |
|---|---|---|---|---|
| P1 | Dentro zona prohibida | 4.7110 | -74.07165 | `permitida: false`, zona: "Prohibida Centro", tipo: `prohibida` |
| P2 | Dentro zona recargo (paso 7 demo) | 4.7110 | -74.0702 | `permitida: true`, zona: "Recargo Oriente", tipo: `recargo` |
| P3 | Dentro zona parqueo | 4.7092 | -74.0720 | `permitida: true`, zona: "Parqueo Sur", tipo: `parqueo` |
| P4 | Fuera de todas las zonas | 4.7125 | -74.0721 | `permitida: true`, `zonas: []` |
| P5 | Borde compartido entre parqueos | 4.7090 | -74.0730 | `permitida: true`, zonas: "Parqueo Occidente" y "Parqueo Sur" |

## Reglas de verificación

1. **Zona prohibida**: si el punto cae dentro de cualquier zona de tipo `prohibida`, `permitida` = `false`.
2. **Zona recargo / parqueo**: `permitida` = `true`.
3. **Fuera de todas las zonas**: `permitida` = `true` y `zonas` vacío.

## Cómo ejecutar

```bash
# Desde la raíz: crea la base dedicada de pruebas y configura TEST_DATABASE_URL.
# Luego, desde services/viajes-crud:
cd services/viajes-crud

# Ejecutar pruebas
pytest tests/test_zonas_postgis.py -v
```

Cada prueba verifica que `resultado.permitida` coincida con lo esperado y que las zonas
devueltas incluyan las esperadas con el tipo correcto.

## Casos críticos

- **P1 (prohibida)**: Un punto dentro de zona prohibida **no debe** ser permitida. Esto valida
  la regla de negocio fundamental: los scooters no pueden andar en zonas prohibidas.
- **P4 (fuera de todas)**: Un punto fuera de todas las zonas **debe** ser permitida. Esto valida
  que no haya falsos positivos al consultar zonas.
