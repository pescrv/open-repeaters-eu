"""Generador de bundles estáticos comprimidos (.json.gz) y manifest.json con SHA-256."""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCOPES: dict[str, str | None] = {
    "es": "ES",
    "pt": "PT",
    "fr": "FR",
    "eu": None,  # Todos los países europeos
}


def _row_to_bundle_item(row: sqlite3.Row) -> dict[str, Any]:
    modes = json.loads(row["modes_json"]) if row["modes_json"] else []
    sources = json.loads(row["sources_json"]) if row["sources_json"] else []
    return {
        "id": row["id"],
        "slug": row["slug"],
        "callsign": row["callsign"],
        "country_code": row["country_code"],
        "region": row["region"],
        "city": row["city"],
        "locator": row["locator"],
        "lat": row["lat"],
        "lon": row["lon"],
        "band": row["band"],
        "rx": row["rx_freq_mhz"],
        "tx": row["tx_freq_mhz"],
        "offset": row["offset_mhz"],
        "duplex": row["duplex"],
        "tone_mode": row["tone_mode"],
        "ctcss_tx": row["ctcss_tx"],
        "ctcss_rx": row["ctcss_rx"],
        "dcs": row["dcs_code"],
        "modes": modes,
        "primary_mode": row["primary_mode"],
        "dmr_id": row["dmr_id"],
        "dmr_cc": row["dmr_cc"],
        "echolink_node": row["echolink_node"],
        "echolink_type": row["echolink_type"],
        "power_w": row["power_watts"],
        "status": row["status"],
        "sources": sources,
        "primary_source": row["primary_source"],
        "last_seen_at": row["last_seen_at"],
        "updated_at": row["updated_at"],
    }


def generate_bundles(conn: sqlite3.Connection, bundles_dir: Path) -> dict[str, Any]:
    """Genera es.json.gz, pt.json.gz, fr.json.gz, eu.json.gz y manifest.json de forma atómica."""
    bundles_dir.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    select_cols = """
        id, slug, callsign, country_code, region, city, locator, lat, lon,
        band, rx_freq_mhz, tx_freq_mhz, offset_mhz, duplex, tone_mode,
        ctcss_tx, ctcss_rx, dcs_code, modes_json, primary_mode,
        dmr_id, dmr_cc, echolink_node, echolink_type, power_watts,
        status, sources_json, primary_source, last_seen_at, updated_at
    """

    manifest_bundles: dict[str, Any] = {}
    for scope, cc in SCOPES.items():
        if cc:
            rows = conn.execute(
                f"SELECT {select_cols} FROM repeaters WHERE is_active = 1 AND country_code = ? ORDER BY callsign, rx_freq_mhz",
                (cc,),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {select_cols} FROM repeaters WHERE is_active = 1 ORDER BY country_code, callsign, rx_freq_mhz"
            ).fetchall()

        payload = {
            "scope": scope,
            "generated_at": generated_at,
            "count": len(rows),
            "repeaters": [_row_to_bundle_item(r) for r in rows],
        }
        raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        gz_bytes = gzip.compress(raw_json, compresslevel=6, mtime=0)
        sha256_json = hashlib.sha256(raw_json).hexdigest()
        sha256_gz = hashlib.sha256(gz_bytes).hexdigest()

        tmp_path = bundles_dir / f".{scope}.json.gz.tmp"
        final_path = bundles_dir / f"{scope}.json.gz"
        tmp_path.write_bytes(gz_bytes)
        tmp_path.replace(final_path)

        manifest_bundles[scope] = {
            "scope": scope,
            "country_code": cc,
            "count": len(rows),
            "size_bytes": len(raw_json),
            "gzip_bytes": len(gz_bytes),
            "sha256": sha256_json,
            "gzip_sha256": sha256_gz,
            "url": f"/api/v1/bundles/{scope}.json",
            "generated_at": generated_at,
        }

    manifest = {
        "schema_version": 1,
        "generator": "CQ Repeaters",
        "generated_at": generated_at,
        "bundles": manifest_bundles,
    }
    tmp_manifest = bundles_dir / ".manifest.json.tmp"
    final_manifest = bundles_dir / "manifest.json"
    tmp_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_manifest.replace(final_manifest)
    return manifest
