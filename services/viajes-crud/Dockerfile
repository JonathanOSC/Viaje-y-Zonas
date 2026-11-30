# CRUD de Viajes y zonas (FastAPI + PostGIS).
# Contexto de build: la raíz del repositorio (usa el requirements.txt raíz).
#   docker build -f services/viajes-crud/Dockerfile -t viajes-crud .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# libpq para psycopg; curl para el healthcheck del contenedor.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

# Dependencias (capa cacheable).
COPY requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# Código del servicio. El WORKDIR se fija en el servicio para que los imports
# `app.*` y Alembic (prepend_sys_path = .) funcionen igual que en local.
COPY services/viajes-crud ./viajes-crud
WORKDIR /srv/viajes-crud

EXPOSE 8100

# Usuario no root.
RUN useradd --create-home appuser && chown -R appuser /srv
USER appuser

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
