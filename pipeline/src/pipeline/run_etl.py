"""Orquestador principal del ETL: descarga, valida umbral, fusiona, reaplica overrides y genera bundles."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pipeline.bundles import generate_bundles
from pipeline.config import PipelineConfig
from pipeline.connectors.anfr_stub import AnfrConnector
from pipeline.connectors.base import BaseConnector, NormalizedRecord
from pipeline.connectors.brandmeister import BrandMeisterConnector
from pipeline.connectors.echolink import EchoLinkConnector
from pipeline.connectors.hearham import HearHamConnector
from pipeline.connectors.listings import LISTING_SOURCES, ListingConnector
from pipeline.connectors.oevsv_stub import OevsvConnector
from pipeline.db import ensure_migrated, open_db
from pipeline.dedup import OVERRIDABLE_FIELDS, make_dedup_key, merge_records
from pipeline.normalizers.places import GeoNamesPlacemap

logger = logging.getLogger("pipeline.etl")


def build_connectors(cfg: PipelineConfig) -> list[BaseConnector]:
    kwargs = dict(
        user_agent=cfg.user_agent,
        raw_cache_dir=cfg.raw_cache_dir,
        timeout=cfg.http_timeout,
        retries=cfg.http_retries,
    )
    connectors: list[BaseConnector] = [
        HearHamConnector(**kwargs),
        BrandMeisterConnector(**kwargs),
        EchoLinkConnector(**kwargs),
    ]
    imports_dir = cfg.raw_cache_dir.parent / "imports"
    connectors += [
        ListingConnector(name, imports_dir, **kwargs)
        for name in LISTING_SOURCES
        if (imports_dir / f"{name}.csv").is_file()
    ]
    if cfg.enable_anfr:
        connectors.append(AnfrConnector(**kwargs))
    if cfg.enable_oevsv:
        connectors.append(OevsvConnector(**kwargs))
    return connectors


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _previous_valid_count(conn: sqlite3.Connection, source_name: str) -> int:
    row = conn.execute(
        """
        SELECT europe_count FROM etl_runs
        WHERE source_name = ? AND status = 'success'
        ORDER BY id DESC LIMIT 1
        """,
        (source_name,),
    ).fetchone()
    return int(row[0]) if row else 0


def ingest_connector(
    conn: sqlite3.Connection,
    connector: BaseConnector,
    *,
    raw_data: bytes,
    etag: str | None = None,
    min_ratio: float = 0.70,
    ttl_days: int = 30,
) -> dict[str, Any]:
    """Ingesta un único conector con guarda de umbral mínimo y soft-deactivation."""
    started_at = _utc_now()
    run_id = conn.execute(
        "INSERT INTO etl_runs (source_name, started_at, status) VALUES (?, ?, 'running')",
        (connector.name, started_at),
    ).lastrowid

    try:
        fetched_count, records = connector.parse(raw_data)
        europe_count = len(records)
        prev_count = _previous_valid_count(conn, connector.name)

        # Regla crítica de resiliencia: abortar si devuelve menos del umbral mínimo esperado
        if prev_count >= 100 and europe_count < int(prev_count * min_ratio):
            msg = f"Threshold guard aborted: got {europe_count} (< {min_ratio:.0%} of previous {prev_count})"
            logger.warning("[%s] %s", connector.name, msg)
            conn.execute(
                """
                UPDATE etl_runs
                SET finished_at = ?, status = 'aborted_threshold',
                    fetched_count = ?, europe_count = ?, error_message = ?
                WHERE id = ?
                """,
                (_utc_now(), fetched_count, europe_count, msg, run_id),
            )
            return {"source": connector.name, "status": "aborted_threshold", "fetched": fetched_count, "europe": europe_count}

        now_iso = _utc_now()
        upserted = 0
        seen_ids: set[str] = set()

        conn.execute("BEGIN IMMEDIATE")
        try:
            for rec in records:
                seen_ids.add(rec.external_id)
                raw_json = json.dumps(rec.raw_payload, ensure_ascii=False, separators=(",", ":"))
                norm_json = rec.to_normalized_json()
                raw_hash = rec.raw_hash()
                last_seen = rec.last_seen_at or now_iso

                conn.execute(
                    """
                    INSERT INTO source_records
                        (source_name, external_id, callsign, raw_hash, raw_payload, normalized_payload, is_active, first_seen_at, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                    ON CONFLICT(source_name, external_id) DO UPDATE SET
                        callsign = excluded.callsign,
                        raw_hash = excluded.raw_hash,
                        raw_payload = excluded.raw_payload,
                        normalized_payload = excluded.normalized_payload,
                        is_active = 1,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (connector.name, rec.external_id, rec.callsign, raw_hash, raw_json, norm_json, now_iso, last_seen),
                )
                upserted += 1

            # Gestión de purga lógica (is_active = 0)
            deactivated = 0
            if connector.is_realtime:
                cutoff = (datetime.now(timezone.utc) - timedelta(days=ttl_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
                cur = conn.execute(
                    """
                    UPDATE source_records
                    SET is_active = 0
                    WHERE source_name = ? AND is_active = 1 AND last_seen_at < ?
                    """,
                    (connector.name, cutoff),
                )
                deactivated = cur.rowcount
            elif seen_ids:
                # Para fuentes no en tiempo real (catálogo completo), desactivar lo que ya no viene
                existing = conn.execute(
                    "SELECT external_id FROM source_records WHERE source_name = ? AND is_active = 1",
                    (connector.name,),
                ).fetchall()
                missing = [(connector.name, row[0]) for row in existing if row[0] not in seen_ids]
                if missing:
                    conn.executemany(
                        "UPDATE source_records SET is_active = 0 WHERE source_name = ? AND external_id = ?",
                        missing,
                    )
                    deactivated = len(missing)

            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

        conn.execute(
            """
            UPDATE etl_runs
            SET finished_at = ?, status = 'success',
                fetched_count = ?, europe_count = ?,
                upserted_count = ?, deactivated_count = ?, dataset_etag = ?
            WHERE id = ?
            """,
            (_utc_now(), fetched_count, europe_count, upserted, deactivated, etag, run_id),
        )
        return {
            "source": connector.name,
            "status": "success",
            "fetched": fetched_count,
            "europe": europe_count,
            "upserted": upserted,
            "deactivated": deactivated,
        }
    except Exception as exc:
        logger.exception("[%s] ETL failed", connector.name)
        conn.execute(
            "UPDATE etl_runs SET finished_at = ?, status = 'failed', error_message = ? WHERE id = ?",
            (_utc_now(), str(exc)[:1000], run_id),
        )
        return {"source": connector.name, "status": "failed", "error": str(exc)}


def _record_from_normalized_json(raw_json: str) -> NormalizedRecord:
    data = json.loads(raw_json)
    return NormalizedRecord(**data, raw_payload={})


def rebuild_repeaters_and_apply_overrides(
    conn: sqlite3.Connection,
    placemap: GeoNamesPlacemap | None = None,
) -> dict[str, int]:
    """Reconstruye `repeaters` desde `source_records` activos, preservando slugs y reaplicando `overrides`."""
    rows = conn.execute(
        "SELECT id, source_name, external_id, normalized_payload FROM source_records WHERE is_active = 1"
    ).fetchall()

    grouped: dict[str, list[tuple[int, NormalizedRecord]]] = {}
    for row in rows:
        rec = _record_from_normalized_json(row["normalized_payload"])
        key = make_dedup_key(rec)
        grouped.setdefault(key, []).append((row["id"], rec))

    conn.execute("BEGIN IMMEDIATE")
    try:
        # Preservar slugs existentes por dedup_key para mantener URLs SEO estables
        existing_rows = conn.execute("SELECT id, dedup_key, slug FROM repeaters").fetchall()
        existing_by_key = {r["dedup_key"]: (r["id"], r["slug"]) for r in existing_rows}
        used_slugs = {r["slug"]: r["dedup_key"] for r in existing_rows}

        now_iso = _utc_now()
        seen_keys: set[str] = set()
        inserted = 0
        updated = 0

        for dedup_key, items in grouped.items():
            seen_keys.add(dedup_key)
            src_ids = [sr_id for sr_id, _ in items]
            recs = [rec for _, rec in items]
            merged = merge_records(dedup_key, recs)

            # Estandarizar lugar geográfico ('Cullera, Valencia') desde GeoNames offline
            if placemap and placemap.count > 0:
                std_city, std_region = placemap.lookup(merged["lat"], merged["lon"])
                if std_city:
                    merged["city"] = std_city
                if std_region:
                    merged["region"] = std_region

            if dedup_key in existing_by_key:
                rep_id, stable_slug = existing_by_key[dedup_key]
                merged["slug"] = stable_slug
                cols = [k for k in merged.keys() if k != "dedup_key"]
                assignments = ", ".join(f"{c} = ?" for c in cols)
                vals = [merged[c] for c in cols] + [now_iso, rep_id]
                conn.execute(
                    f"UPDATE repeaters SET {assignments}, updated_at = ? WHERE id = ?",
                    vals,
                )
                updated += 1
            else:
                slug = merged["slug"]
                if slug in used_slugs and used_slugs[slug] != dedup_key:
                    short_hash = hashlib.sha1(dedup_key.encode("utf-8")).hexdigest()[:6]
                    slug = f"{slug}-{short_hash}"
                    merged["slug"] = slug
                used_slugs[slug] = dedup_key

                cols = list(merged.keys())
                placeholders = ", ".join("?" for _ in cols)
                col_names = ", ".join(cols)
                cur = conn.execute(
                    f"INSERT INTO repeaters ({col_names}, created_at, updated_at) VALUES ({placeholders}, ?, ?)",
                    [merged[c] for c in cols] + [now_iso, now_iso],
                )
                rep_id = int(cur.lastrowid)
                existing_by_key[dedup_key] = (rep_id, slug)
                inserted += 1

            conn.executemany(
                "UPDATE source_records SET repeater_id = ? WHERE id = ?",
                [(rep_id, sr_id) for sr_id in src_ids],
            )

        # Desactivar lógicamente repetidores sin ninguna fuente activa
        deactivated = 0
        for dedup_key, (rep_id, _) in existing_by_key.items():
            if dedup_key not in seen_keys:
                cur = conn.execute(
                    "UPDATE repeaters SET is_active = 0, status = 'inactive', updated_at = ? WHERE id = ? AND is_active = 1",
                    (now_iso, rep_id),
                )
                deactivated += cur.rowcount

        # Reaplicar SIEMPRE overrides aprobados (nunca pueden ser sobrescritos por el ETL)
        override_rows = conn.execute(
            "SELECT repeater_id, field_name, field_value FROM overrides ORDER BY id ASC"
        ).fetchall()
        touched_rep_ids: set[int] = set()
        for ov in override_rows:
            field_name = ov["field_name"]
            if field_name not in OVERRIDABLE_FIELDS:
                continue
            val = json.loads(ov["field_value"]) if ov["field_value"] is not None else None
            conn.execute(
                f"UPDATE repeaters SET {field_name} = ?, has_override = 1, updated_at = ? WHERE id = ?",
                (val, now_iso, ov["repeater_id"]),
            )
            touched_rep_ids.add(int(ov["repeater_id"]))

        # Reconstruir índice FTS5
        conn.execute("INSERT INTO repeaters_fts(repeaters_fts) VALUES('rebuild')")
        conn.execute("COMMIT")
        return {
            "inserted": inserted,
            "updated": updated,
            "deactivated": deactivated,
            "overrides_applied": len(override_rows),
            "total_groups": len(grouped),
        }
    except Exception:
        conn.execute("ROLLBACK")
        raise


def run_all(cfg: PipelineConfig, only_source: str | None = None, full_refresh: bool = False) -> dict[str, Any]:
    conn = open_db(cfg.db_path)
    try:
        ensure_migrated(conn, cfg.migrations_dir)
        connectors = build_connectors(cfg)
        if only_source:
            connectors = [c for c in connectors if c.name == only_source]
            if not connectors:
                raise ValueError(f"Unknown or disabled connector: {only_source}")

        results: list[dict[str, Any]] = []
        for connector in connectors:
            try:
                raw_data, etag = connector.fetch_raw()
                if full_refresh:
                    conn.execute("UPDATE source_records SET is_active = 0 WHERE source_name = ?", (connector.name,))
                res = ingest_connector(
                    conn,
                    connector,
                    raw_data=raw_data,
                    etag=etag,
                    min_ratio=0.0 if full_refresh else cfg.min_ratio,
                    ttl_days=cfg.ttl_days,
                )
                results.append(res)
                logger.info("Connector %s -> %s", connector.name, res)
            except Exception as exc:
                logger.exception("Connector %s fetch failed", connector.name)
                conn.execute(
                    "INSERT INTO etl_runs (source_name, started_at, finished_at, status, error_message) VALUES (?, ?, ?, 'failed', ?)",
                    (connector.name, _utc_now(), _utc_now(), str(exc)[:1000]),
                )
                results.append({"source": connector.name, "status": "failed", "error": str(exc)})

        placemap = GeoNamesPlacemap()
        placemap.load_from_cache(cfg.raw_cache_dir, user_agent=cfg.user_agent)
        merge_stats = rebuild_repeaters_and_apply_overrides(conn, placemap=placemap)
        manifest = generate_bundles(conn, cfg.bundles_dir)
        logger.info("Merge stats: %s | Bundles generated: %s", merge_stats, list(manifest["bundles"].keys()))
        return {"connectors": results, "merge": merge_stats, "manifest_generated_at": manifest["generated_at"]}
    finally:
        conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Run CQ Repeaters ETL pipeline")
    parser.add_argument("--source", default=None, help="Run a single connector (hearham, brandmeister, echolink)")
    parser.add_argument("--db", default=None, help="Override DB_PATH")
    parser.add_argument("--bundles-dir", default=None, help="Override BUNDLES_DIR")
    parser.add_argument("--full-refresh", action="store_true", help="Deactivate stale source_records before re-ingesting (preserves overrides and slugs)")
    args = parser.parse_args()

    cfg = PipelineConfig()
    if args.db:
        cfg = PipelineConfig(
            db_path=Path(args.db),
            raw_cache_dir=cfg.raw_cache_dir,
            bundles_dir=Path(args.bundles_dir) if args.bundles_dir else cfg.bundles_dir,
            migrations_dir=cfg.migrations_dir,
            user_agent=cfg.user_agent,
            enabled_countries=cfg.enabled_countries,
            etl_cron=cfg.etl_cron,
            ttl_days=cfg.ttl_days,
            min_ratio=cfg.min_ratio,
        )
    elif args.bundles_dir:
        cfg = PipelineConfig(bundles_dir=Path(args.bundles_dir))

    summary = run_all(cfg, only_source=args.source, full_refresh=args.full_refresh)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
