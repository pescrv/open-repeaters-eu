"""Planificador ligero sin dependencias externas para ejecutar el ETL al arrancar y según ETL_CRON."""

from __future__ import annotations

import logging
import signal
import sys
import time
from datetime import datetime, timezone

from pipeline.config import PipelineConfig
from pipeline.db import ensure_migrated, open_db
from pipeline.run_etl import run_all

logger = logging.getLogger("pipeline.scheduler")

_STOP = False


def _handle_stop(signum: int, _frame: object) -> None:
    global _STOP
    logger.info("Received signal %s, shutting down scheduler.", signum)
    _STOP = True


def _parse_daily_cron(expr: str) -> tuple[int, int]:
    """Soporta expresiones cron simples tipo 'M H * * *'. Por defecto 04:00 UTC."""
    parts = expr.strip().split()
    if len(parts) == 5:
        try:
            minute = int(parts[0])
            hour = int(parts[1])
            if 0 <= minute <= 59 and 0 <= hour <= 23:
                return hour, minute
        except ValueError:
            pass
    return 4, 0


def _db_has_data(cfg: PipelineConfig) -> bool:
    conn = open_db(cfg.db_path)
    try:
        ensure_migrated(conn, cfg.migrations_dir)
        row = conn.execute("SELECT COUNT(*) FROM repeaters WHERE is_active = 1").fetchone()
        return bool(row and row[0] > 0)
    finally:
        conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    cfg = PipelineConfig()
    target_hour, target_min = _parse_daily_cron(cfg.etl_cron)
    logger.info("Scheduler started (daily run at %02d:%02d UTC, cron=%r)", target_hour, target_min, cfg.etl_cron)

    # Si la DB está vacía o no existen bundles, ejecuta carga inicial al arrancar
    if not _db_has_data(cfg) or not (cfg.bundles_dir / "manifest.json").exists():
        logger.info("Database or manifest missing; running initial ETL now.")
        try:
            run_all(cfg)
        except Exception:
            logger.exception("Initial ETL run failed; scheduler will retry on schedule.")

    last_run_date: str | None = None
    while not _STOP:
        now = datetime.now(timezone.utc)
        today_key = now.strftime("%Y-%m-%d")
        if now.hour == target_hour and now.minute == target_min and last_run_date != today_key:
            last_run_date = today_key
            logger.info("Triggering scheduled ETL run for %s", today_key)
            try:
                run_all(cfg)
            except Exception:
                logger.exception("Scheduled ETL run failed.")
        time.sleep(20)

    sys.exit(0)


if __name__ == "__main__":
    main()
