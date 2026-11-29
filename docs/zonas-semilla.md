# Zonas semilla — Acuerdo con Flota

## Resumen

Este documento registra las **4 zonas semilla** deterministas acordadas con el grupo **Flota**
(issue #3), para el grupo **Viajes y zonas**.

Son la **propuesta de Flota** (`ApiFlota`, `docs/semilla.md`): rectángulos sobre la misma
cuadrícula de **Suba (Bogotá)** donde Flota siembra sus 30 vehículos, centrada en
`4.7110, -74.0721`. Comparten bordes pero **no se traslapan**, y dejan una franja sin zona para
poder probar `permitida: true` fuera de todas las zonas.

Las coordenadas están en **GeoJSON [longitud, latitud]**, **SRID 4326** (WGS 84), con anillo
cerrado (primer punto = último punto).

> **Fuente única de verdad:** `services/viajes-crud/app/db/seed.py`. Este documento y
> `scripts/seed.py` deben reflejar exactamente esas coordenadas.

## Zonas semilla

| id | nombre | tipo | recuadro (lng / lat) |
|---|---|---|---|
| `zona-prohibida-centro` | Prohibida Centro | prohibida | lng -74.0719..-74.0714 · lat 4.7107..4.7113 |
| `zona-recargo-oriente` | Recargo Oriente | recargo | lng -74.0710..-74.0694 · lat 4.7086..4.7134 |
| `zona-parqueo-occidente` | Parqueo Occidente | parqueo | lng -74.0748..-74.0730 · lat 4.7086..4.7134 |
| `zona-parqueo-sur` | Parqueo Sur | parqueo | lng -74.0730..-74.0710 · lat 4.7086..4.7100 |

## Detalle de polígonos

### zona-prohibida-centro — Prohibida Centro

Contiene el vehículo `veh-0016` de Flota, para poder ver la regla de descartar por zona
prohibida (pero no contiene a todos, para que la demostración siempre produzca al menos una
recomendación).

```json
{
  "type": "Polygon",
  "coordinates": [[
    [-74.0719, 4.7107],
    [-74.0714, 4.7107],
    [-74.0714, 4.7113],
    [-74.0719, 4.7113],
    [-74.0719, 4.7107]
  ]]
}
```

### zona-recargo-oriente — Recargo Oriente

Aquí se finaliza el viaje en el **paso 7 de la demostración** (aplica el recargo del 20%).

```json
{
  "type": "Polygon",
  "coordinates": [[
    [-74.0710, 4.7086],
    [-74.0694, 4.7086],
    [-74.0694, 4.7134],
    [-74.0710, 4.7134],
    [-74.0710, 4.7086]
  ]]
}
```

### zona-parqueo-occidente — Parqueo Occidente

```json
{
  "type": "Polygon",
  "coordinates": [[
    [-74.0748, 4.7086],
    [-74.0730, 4.7086],
    [-74.0730, 4.7134],
    [-74.0748, 4.7134],
    [-74.0748, 4.7086]
  ]]
}
```

### zona-parqueo-sur — Parqueo Sur

```json
{
  "type": "Polygon",
  "coordinates": [[
    [-74.0730, 4.7086],
    [-74.0710, 4.7086],
    [-74.0710, 4.7100],
    [-74.0730, 4.7100],
    [-74.0730, 4.7086]
  ]]
}
```

## Reglas de negocio por tipo

| Tipo | Significado | Efecto en viajes |
|---|---|---|
| `prohibida` | Zona por la que el scooter no puede andar | `GET /zonas/verificar` devuelve `permitida: false`. Al finalizar un viaje en esta zona se marca `multa: true`. |
| `recargo` | Zona con recargo de tarifa | `GET /zonas/verificar` devuelve `permitida: true`. La liquidación aplica +20%. |
| `parqueo` | Zona donde se puede dejar el vehículo | `GET /zonas/verificar` devuelve `permitida: true`. Sin recargo ni multa. |

## Idempotencia

La semilla se carga con `ON CONFLICT (id) DO UPDATE`, por lo que reejecutar
`python scripts/seed.py` (o `python -m app.db.seed` dentro de `services/viajes-crud`) no duplica
zonas y mantiene los datos deterministas.

## Acuerdo con Flota

Estas coordenadas corresponden a la propuesta de Flota y cubren la misma área donde Flota siembra
sus 30 vehículos. Cualquier cambio debe coordinarse entre ambos grupos y reflejarse en
`services/viajes-crud/app/db/seed.py` (fuente de verdad) y en este documento.
