"""Carga los datos semilla de Viajes y zonas.

Fuente única de verdad: `services/viajes-crud/app/db/seed.py`. Este script es
solo un atajo desde la raíz del repo (p. ej. `python scripts/seed.py`) que
delega en esa implementación, para no duplicar las coordenadas de las zonas.

Las 4 zonas (1 prohibida, 1 recargo, 2 parqueo) son la propuesta de Flota
(ApiFlota, docs/semilla.md) sobre la cuadrícula de Suba donde Flota siembra sus
30 vehículos. Idempotente: reejecutar no duplica zonas.

Uso:
    DATABASE_URL=postgresql+psycopg://... python scripts/seed.py
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # noqa: BLE001 - dotenv es opcional
    pass

from sqlalchemy import create_engine

# Cargar el módulo de semilla del servicio por ruta de archivo, sin depender de
# que services/viajes-crud esté en sys.path (son paquetes distintos).
_SEED_PATH = (
    Path(__file__).resolve().parents[1]
    / "services"
    / "viajes-crud"
    / "app"
    / "db"
    / "seed.py"
)


def _cargar_semilla():
    spec = importlib.util.spec_from_file_location("viajes_crud_seed", _SEED_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - ruta inválida
        raise RuntimeError(f"No se pudo cargar la semilla desde {_SEED_PATH}")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def main() -> int:
    url = os.getenv("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL no está definida.", file=sys.stderr)
        return 1

    semilla = _cargar_semilla()
    engine = create_engine(url)
    try:
        cantidad = semilla.sembrar(engine)
    finally:
        engine.dispose()
    print(f"Semilla cargada: {cantidad} zonas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
