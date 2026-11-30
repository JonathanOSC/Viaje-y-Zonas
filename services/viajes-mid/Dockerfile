# MID de Viajes (FastAPI). Consume Cuentas y Flota a través del gateway.
# Contexto de build: la raíz del repositorio.
#   docker build -f services/viajes-mid/Dockerfile -t viajes-mid .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# curl para el healthcheck del contenedor. El MID no usa BD, no necesita libpq.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

# Dependencias del MID (capa cacheable).
COPY services/viajes-mid/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# Código del servicio. app/main.py añade app/ al sys.path para los imports absolutos.
COPY services/viajes-mid ./viajes-mid
WORKDIR /srv/viajes-mid

EXPOSE 8101

RUN useradd --create-home appuser && chown -R appuser /srv
USER appuser

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8101"]
