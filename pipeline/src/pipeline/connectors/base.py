"""Interfaz base BaseConnector y dataclass NormalizedRecord."""

from __future__ import annotations

import hashlib
import json
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx


@dataclass
class NormalizedRecord:
    source_name: str
    external_id: str
    callsign: str
    base_callsign: str
    country_code: str
    lat: float
    lon: float
    locator: str
    band: str
    rx_freq_mhz: float = 0.0
    tx_freq_mhz: float | None = None
    offset_mhz: float | None = 0.0
    duplex: str = ""
    tone_mode: str = ""
    ctcss_tx: float | None = None
    ctcss_rx: float | None = None
    dcs_code: str | None = None
    modes: list[str] = field(default_factory=list)
    dmr_id: int | None = None
    dmr_cc: int | None = None
    echolink_node: int | None = None
    echolink_type: str | None = None
    region: str | None = None
    city: str | None = None
    power_watts: float | None = None
    agl_m: float | None = None
    status: str = "active"
    notes: str | None = None
    restriction: str | None = None
    trustee_group: str | None = None
    last_seen_at: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)

    def raw_hash(self) -> str:
        canonical = json.dumps(self.raw_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_normalized_json(self) -> str:
        data = asdict(self)
        data.pop("raw_payload", None)
        return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class BaseConnector(ABC):
    """Clase base abstracta para añadir fuentes abiertas o con permiso escrito."""

    name: str = ""
    enabled_by_default: bool = True
    is_realtime: bool = False  # True para fuentes con last_seen/TTL (EchoLink, BrandMeister)
    license_label: str = ""
    source_url: str = ""

    def __init__(
        self,
        *,
        user_agent: str,
        raw_cache_dir: Path,
        timeout: float = 45.0,
        retries: int = 3,
    ) -> None:
        self.user_agent = user_agent
        self.raw_cache_dir = raw_cache_dir
        self.timeout = timeout
        self.retries = retries

    def _download_bytes(self, url: str, cache_filename: str) -> tuple[bytes, str | None]:
        """Descarga un recurso con reintentos y backoff exponencial, guardando caché local."""
        headers = {"User-Agent": self.user_agent}
        last_err: Exception | None = None
        for attempt in range(1, self.retries + 1):
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=True, headers=headers) as client:
                    resp = client.get(url)
                    resp.raise_for_status()
                    data = resp.content
                    etag = resp.headers.get("etag")
                    self.raw_cache_dir.mkdir(parents=True, exist_ok=True)
                    (self.raw_cache_dir / cache_filename).write_bytes(data)
                    return data, etag
            except Exception as exc:
                last_err = exc
                if attempt < self.retries:
                    time.sleep(min(2.0 ** attempt, 10.0))
        raise RuntimeError(f"[{self.name}] Error descargando {url}: {last_err}") from last_err

    @abstractmethod
    def fetch_raw(self) -> tuple[bytes, str | None]:
        """Descarga la fuente en bruto y devuelve (bytes, etag)."""

    @abstractmethod
    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        """Parsea y filtra a ámbito europeo. Devuelve (fetched_total, registros_europa)."""
