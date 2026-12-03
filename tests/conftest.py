"""Configuración de pruebas para Viajes y zonas.

Las pruebas de punto-en-polígono se ejecutan contra la base de datos real
(PostgreSQL + PostGIS) cuando `DATABASE_URL` está definida. Sin esa variable se
omiten, porque la verificación de geocercas depende de operadores espaciales de
PostGIS y no se simula aquí.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Generator

import pytest
from sqlalchemy.orm import Session, sessionmaker

# El código del CRUD usa imports absolutos desde `app/` (igual que su propio
# conftest). El paquete vive en `services/viajes-crud`, cuyo nombre con guion no
# es importable como módulo, así que se agrega su carpeta al sys.path.
_CRUD_DIR = Path(__file__).resolve().parents[1] / "services" / "viajes-crud"
if str(_CRUD_DIR) not in sys.path:
    sys.path.insert(0, str(_CRUD_DIR))

from app.db.session import get_engine  # noqa: E402
from app.repositories import ZonaRepository  # noqa: E402


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Sesión de BD para pruebas. Requiere DATABASE_URL definida."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL no definida; omite pruebas de BD")

    connection = get_engine().connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def zona_repo(db_session: Session) -> ZonaRepository:
    return ZonaRepository(db_session)
