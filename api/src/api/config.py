"""Configuración de la API FastAPI vía variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _parse_csv_env(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class ApiConfig:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("DB_PATH", "/data/db/repeaters.db")))
    bundles_dir: Path = field(default_factory=lambda: Path(os.environ.get("BUNDLES_DIR", "/data/bundles")))
    raw_cache_dir: Path = field(default_factory=lambda: Path(os.environ.get("RAW_CACHE_DIR", "/data/raw_cache")))
    migrations_dir: Path = field(default_factory=lambda: Path(os.environ.get("MIGRATIONS_DIR", str(Path(__file__).resolve().parents[4] / "db" / "migrations"))))
    admin_api_token: str = field(default_factory=lambda: os.environ.get("ADMIN_API_TOKEN", ""))
    report_ip_salt: str = field(default_factory=lambda: os.environ.get("REPORT_IP_SALT", "default-ephemeral-salt"))
    cors_origins: list[str] = field(default_factory=lambda: _parse_csv_env(os.environ.get("CORS_ORIGINS", "")))
    ads_enabled: bool = field(default_factory=lambda: os.environ.get("ADS_ENABLED", "false").lower() == "true")
    chirp_export_pro_gate: bool = field(default_factory=lambda: os.environ.get("CHIRP_EXPORT_PRO_GATE", "false").lower() == "true")
    report_rate_limit_per_hour: int = field(default_factory=lambda: int(os.environ.get("REPORT_RATE_LIMIT_PER_HOUR", "10")))
    read_rate_limit_per_min: int = field(default_factory=lambda: int(os.environ.get("READ_RATE_LIMIT_PER_MIN", "120")))
