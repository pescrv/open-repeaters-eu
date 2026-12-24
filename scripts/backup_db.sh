#!/usr/bin/env bash
set -euo pipefail

# Copia de seguridad rotativa en caliente de SQLite (segura en modo WAL).
# NUNCA copies el archivo .db en crudo mientras SQLite esté en modo WAL.

DB_PATH="${DB_PATH:-/data/db/repeaters.db}"
BACKUPS_DIR="${BACKUPS_DIR:-/data/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUPS_DIR}/repeaters-${TIMESTAMP}.db"

if [[ ! -f "${DB_PATH}" ]]; then
  echo "[backup] Base de datos no encontrada: ${DB_PATH}" >&2
  exit 1
fi

mkdir -p "${BACKUPS_DIR}"

echo "[backup] Creando snapshot consistente en ${OUT_FILE}..."
sqlite3 "${DB_PATH}" ".backup '${OUT_FILE}'"

# Comprobación de integridad
CHECK="$(sqlite3 "${OUT_FILE}" "PRAGMA integrity_check;")"
if [[ "${CHECK}" != "ok" ]]; then
  echo "[backup] ERROR: fallo de integridad en ${OUT_FILE}: ${CHECK}" >&2
  rm -f "${OUT_FILE}"
  exit 1
fi

gzip -f "${OUT_FILE}"
echo "[backup] Backup completado: ${OUT_FILE}.gz"

# Rotación por antigüedad
find "${BACKUPS_DIR}" -name 'repeaters-*.db.gz' -type f -mtime "+${KEEP_DAYS}" -delete
echo "[backup] Rotación aplicada (retención: ${KEEP_DAYS} días)."
