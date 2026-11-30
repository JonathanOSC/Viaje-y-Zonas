"""Sesiones SQLAlchemy para PostgreSQL."""

from __future__ import annotations

import os
from functools import lru_cache
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ApiError


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ApiError(
            503,
            "base_de_datos_no_disponible",
            "DATABASE_URL no está definida.",
        )

    connect_args: dict[str, str] = {}
    ssl_mode = os.getenv("DATABASE_SSL_MODE")
    if ssl_mode:
        connect_args["sslmode"] = ssl_mode

    return create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


def get_db() -> Generator[Session, None, None]:
    session = sessionmaker(
        bind=get_engine(),
        expire_on_commit=False,
    )()
    try:
        yield session
    finally:
        session.close()