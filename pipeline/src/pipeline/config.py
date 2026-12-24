"""Configuración del pipeline ETL vía variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


ALL_EU_COUNTRIES = frozenset({
    "ES", "PT", "FR", "AD", "GI", "MC", "IT", "DE", "GB", "IE", "BE", "NL",
    "LU", "CH", "AT", "LI", "PL", "CZ", "SK", "HU", "RO", "BG", "GR", "HR",
    "SI", "RS", "BA", "ME", "MK", "AL", "XK", "SE", "NO", "FI", "DK", "IS",
    "EE", "LV", "LT", "UA", "MD", "CY", "MT", "SM", "VA",
})


def parse_enabled_countries(raw: str) -> frozenset[str]:
    cleaned = raw.strip().upper()
    if not cleaned or cleaned == "ALL_EU":
        return ALL_EU_COUNTRIES
    return frozenset(c.strip() for c in cleaned.split(",") if c.strip())


@dataclass(frozen=True)
class PipelineConfig:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("DB_PATH", "/data/db/repeaters.db")))
    raw_cache_dir: Path = field(default_factory=lambda: Path(os.environ.get("RAW_CACHE_DIR", "/data/raw_cache")))
    bundles_dir: Path = field(default_factory=lambda: Path(os.environ.get("BUNDLES_DIR", "/data/bundles")))
    migrations_dir: Path = field(default_factory=lambda: Path(os.environ.get("MIGRATIONS_DIR", str(Path(__file__).resolve().parents[4] / "db" / "migrations"))))
    user_agent: str = field(default_factory=lambda: os.environ.get("CONTACT_USER_AGENT", "OpenRepeatersEU/0.1 (+https://github.com/pescrv/open-repeaters-eu)"))
    enabled_countries: frozenset[str] = field(default_factory=lambda: parse_enabled_countries(os.environ.get("ENABLED_COUNTRIES", "ES,PT,FR")))
    etl_cron: str = field(default_factory=lambda: os.environ.get("ETL_CRON", "0 4 * * *"))
    ttl_days: int = field(default_factory=lambda: int(os.environ.get("ECHOLINK_TTL_DAYS", "30")))
    min_ratio: float = field(default_factory=lambda: float(os.environ.get("ETL_MIN_RATIO", "0.70")))
    http_timeout: float = field(default_factory=lambda: float(os.environ.get("ETL_HTTP_TIMEOUT", "45")))
    http_retries: int = field(default_factory=lambda: int(os.environ.get("ETL_HTTP_RETRIES", "3")))
    enable_anfr: bool = field(default_factory=lambda: os.environ.get("ENABLE_ANFR", "false").lower() == "true")
    enable_oevsv: bool = field(default_factory=lambda: os.environ.get("ENABLE_OEVSV", "false").lower() == "true")
