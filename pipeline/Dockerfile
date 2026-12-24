FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY db/ /app/db/
COPY scripts/migrate.py /app/scripts/migrate.py
COPY pipeline/ /app/pipeline/

RUN pip install --no-cache-dir /app/pipeline \
    && mkdir -p /data/db /data/raw_cache /data/bundles /data/backups

ENV DB_PATH=/data/db/repeaters.db \
    RAW_CACHE_DIR=/data/raw_cache \
    BUNDLES_DIR=/data/bundles \
    MIGRATIONS_DIR=/app/db/migrations

CMD ["python", "-m", "pipeline.scheduler"]
