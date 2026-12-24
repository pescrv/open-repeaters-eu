FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY db/ /app/db/
COPY api/ /app/api/

RUN pip install --no-cache-dir /app/api \
    && mkdir -p /data/db /data/bundles

ENV DB_PATH=/data/db/repeaters.db \
    BUNDLES_DIR=/data/bundles \
    MIGRATIONS_DIR=/app/db/migrations

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
