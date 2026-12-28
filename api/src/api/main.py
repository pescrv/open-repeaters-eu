"""Aplicación principal FastAPI de CQ Repeaters."""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from api.config import ApiConfig
from api.db import get_connection
from api.schemas import (
    OVERRIDABLE_FIELDS,
    AdminReviewPayload,
    CommunityReportCreate,
    OverrideUpsertPayload,
)
from api.services.channels import compute_channel_for_row, parse_channel_query
from api.services.chirp import DEFAULT_TX_POWER_W, is_exportable, render_chirp_csv
from api.services.geo import bearing_deg, bounding_box, haversine_km
from api.services.geocode import ForwardGeocoder
from api.services.ratelimit import SlidingWindowRateLimiter

ALLOWED_SCOPES = frozenset({"es", "pt", "fr", "eu"})
_CANONICAL_MODES: dict[str, str] = {
    "fm": "FM",
    "dmr": "DMR",
    "d-star": "D-STAR",
    "dstar": "D-STAR",
    "c4fm": "C4FM",
    "ysf": "C4FM",
    "echolink": "EchoLink",
}
_FREQ_QUERY_RE = re.compile(r"^\s*(\d{2,4}(?:[.,]\d{1,4})?)\s*(?:mhz)?\s*$", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _normalize_mode_param(mode: str | None) -> str | None:
    if not mode or not mode.strip():
        return None
    clean = mode.strip()
    return _CANONICAL_MODES.get(clean.lower(), clean)


def _normalize_band_param(band: str | None) -> str | None:
    if not band or not band.strip():
        return None
    return band.strip().lower()


def _build_search_clause(raw_q: str | None, alias: str = "r") -> tuple[str, list[Any]] | None:
    """Construye filtro SQL seguro para búsqueda por texto, canal IARU (R0/RV48/RU692/R70) o frecuencia."""
    if not raw_q or not raw_q.strip():
        return None
    q = raw_q.strip()

    # 1. Búsqueda por canal IARU R1 (R0, R0X, RV48, RU692, R70..R101)
    ch_match = parse_channel_query(q)
    if ch_match is not None:
        target_rx, target_off = ch_match
        return (
            f"(ABS({alias}.rx_freq_mhz - ?) <= 0.0005 AND {alias}.duplex = '-' "
            f"AND ABS(COALESCE({alias}.offset_mhz, 0.0) - ?) <= 0.002 "
            f"AND UPPER(COALESCE({alias}.echolink_type, '')) != 'L')",
            [target_rx, target_off],
        )

    # 2. Búsqueda por frecuencia (ej. '145.750', '438.65', '438,225')
    fm = _FREQ_QUERY_RE.match(q)
    if fm:
        num_str = fm.group(1).replace(",", ".")
        try:
            freq = float(num_str)
        except ValueError:
            freq = 0.0
        if 25.0 <= freq <= 1300.0:
            dec = len(num_str.split(".")[1]) if "." in num_str else 0
            tol = {0: 0.5, 1: 0.06, 2: 0.006}.get(dec, 0.0006)
            return (f"ABS({alias}.rx_freq_mhz - ?) <= ?", [freq, tol])

    # 3. Texto libre seguro para FTS5 (sin errores 500 por guiones, barras ni operadores)
    tokens = _TOKEN_RE.findall(q)
    if not tokens:
        return None

    # Comprobar si algún token en una búsqueda compuesta es un canal (ej. "R0 Madrid")
    channel_clauses: list[str] = []
    channel_params: list[Any] = []
    text_tokens: list[str] = []
    for tok in tokens:
        parsed = parse_channel_query(tok) if len(tokens) > 1 else None
        if parsed is not None:
            channel_clauses.append(
                f"(ABS({alias}.rx_freq_mhz - ?) <= 0.0005 AND {alias}.duplex = '-' "
                f"AND ABS(COALESCE({alias}.offset_mhz, 0.0) - ?) <= 0.002 "
                f"AND UPPER(COALESCE({alias}.echolink_type, '')) != 'L')"
            )
            channel_params.extend([parsed[0], parsed[1]])
        else:
            text_tokens.append(tok)

    if channel_clauses and text_tokens:
        fts_query = " ".join(f'"{t}"*' for t in text_tokens)
        return (
            f"({' AND '.join(channel_clauses)} AND {alias}.id IN (SELECT rowid FROM repeaters_fts WHERE repeaters_fts MATCH ?))",
            channel_params + [fts_query],
        )

    fts_query = " ".join(f'"{t}"*' for t in tokens)
    like_pat = f"%{q.lower()}%"
    return (
        f"({alias}.id IN (SELECT rowid FROM repeaters_fts WHERE repeaters_fts MATCH ?) "
        f"OR LOWER({alias}.callsign) LIKE ? "
        f"OR LOWER({alias}.modes_json) LIKE ?)",
        [fts_query, like_pat, like_pat],
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["modes"] = json.loads(d.pop("modes_json", "[]") or "[]")
    d["sources"] = json.loads(d.pop("sources_json", "[]") or "[]")
    ch = compute_channel_for_row(d)
    d["channel"] = ch.label if ch else None
    d["channel_code"] = ch.code if ch else None
    d["channel_legacy"] = ch.legacy if ch else None
    return d


def create_app(config: ApiConfig | None = None) -> FastAPI:
    cfg = config or ApiConfig()
    limiter = SlidingWindowRateLimiter()
    geocoder = ForwardGeocoder(cfg.raw_cache_dir)

    app = FastAPI(
        title="CQ Repeaters API",
        version="0.1.0",
        description="API abierta y self-hosted para localización de repetidores de radioaficionado en Europa.",
    )
    app.state.config = cfg
    app.state.limiter = limiter
    app.state.geocoder = geocoder

    app.add_middleware(GZipMiddleware, minimum_size=1000)
    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "If-None-Match"],
        )

    def db_dep() -> sqlite3.Connection:
        return get_connection(cfg.db_path, cfg.migrations_dir)

    def require_admin(authorization: str | None = Header(default=None)) -> str:
        # Fail closed: nunca usar un token por defecto inseguro
        if not cfg.admin_api_token or len(cfg.admin_api_token) < 32:
            raise HTTPException(
                status_code=503,
                detail="Admin API disabled: configure ADMIN_API_TOKEN (>= 32 chars) in .env",
            )
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing Bearer token")
        provided = authorization[7:].strip()
        if not hmac.compare_digest(provided, cfg.admin_api_token):
            raise HTTPException(status_code=403, detail="Invalid admin token")
        return "admin"

    def _check_read_limit(request: Request) -> None:
        ip = _client_ip(request)
        if not limiter.allow(f"read:{ip}", cfg.read_rate_limit_per_min, 60.0):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")

    @app.get("/health")
    @app.get("/api/v1/health")
    def health(conn: sqlite3.Connection = Depends(db_dep)) -> dict[str, Any]:
        try:
            total = conn.execute("SELECT COUNT(*) FROM repeaters WHERE is_active = 1").fetchone()[0]
            return {"status": "ok", "active_repeaters": total, "timestamp": _utc_now()}
        finally:
            conn.close()

    @app.get("/api/v1/status")
    def status(conn: sqlite3.Connection = Depends(db_dep)) -> dict[str, Any]:
        try:
            total = conn.execute("SELECT COUNT(*) FROM repeaters WHERE is_active = 1").fetchone()[0]
            by_country = {
                r["country_code"]: r["cnt"]
                for r in conn.execute(
                    "SELECT country_code, COUNT(*) AS cnt FROM repeaters WHERE is_active = 1 GROUP BY country_code ORDER BY cnt DESC"
                ).fetchall()
            }
            pending_reports = conn.execute(
                "SELECT COUNT(*) FROM community_reports WHERE status = 'pending'"
            ).fetchone()[0]
            overrides_count = conn.execute("SELECT COUNT(*) FROM overrides").fetchone()[0]

            latest_runs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT source_name, started_at, finished_at, status,
                           fetched_count, europe_count, upserted_count, deactivated_count, error_message
                    FROM etl_runs
                    WHERE id IN (SELECT MAX(id) FROM etl_runs GROUP BY source_name)
                    ORDER BY source_name
                    """
                ).fetchall()
            ]
            return {
                "status": "ok",
                "active_repeaters": total,
                "countries": by_country,
                "pending_reports": pending_reports,
                "overrides_count": overrides_count,
                "connectors": latest_runs,
                "features": {
                    "ads_enabled": cfg.ads_enabled,
                    "chirp_export_pro_gate": cfg.chirp_export_pro_gate,
                },
            }
        finally:
            conn.close()

    @app.get("/api/v1/manifest")
    def get_manifest(request: Request, response: Response) -> Response:
        _check_read_limit(request)
        manifest_path = cfg.bundles_dir / "manifest.json"
        if not manifest_path.exists():
            raise HTTPException(status_code=404, detail="Manifest not generated yet. Run pipeline ETL first.")
        raw = manifest_path.read_bytes()
        etag = f'W/"{hashlib.sha256(raw).hexdigest()[:16]}"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag})
        return Response(
            content=raw,
            media_type="application/json",
            headers={"ETag": etag, "Cache-Control": "public, max-age=300"},
        )

    @app.get("/api/v1/bundles/{scope}.json")
    def get_bundle(scope: str, request: Request) -> Response:
        _check_read_limit(request)
        clean_scope = scope.lower().strip()
        if clean_scope not in ALLOWED_SCOPES:
            raise HTTPException(status_code=404, detail=f"Unknown bundle scope '{scope}'")
        gz_path = cfg.bundles_dir / f"{clean_scope}.json.gz"
        if not gz_path.exists():
            raise HTTPException(status_code=404, detail=f"Bundle '{clean_scope}' not generated yet")

        manifest_path = cfg.bundles_dir / "manifest.json"
        etag = None
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                sha = manifest.get("bundles", {}).get(clean_scope, {}).get("sha256")
                if sha:
                    etag = f'W/"{sha[:16]}"'
            except Exception:
                etag = None
        if not etag:
            etag = f'W/"{hashlib.sha256(gz_path.read_bytes()).hexdigest()[:16]}"'

        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag})

        gz_bytes = gz_path.read_bytes()
        accept_encoding = request.headers.get("accept-encoding", "")
        if "gzip" in accept_encoding.lower():
            return Response(
                content=gz_bytes,
                media_type="application/json",
                headers={
                    "Content-Encoding": "gzip",
                    "ETag": etag,
                    "Vary": "Accept-Encoding",
                    "Cache-Control": "public, max-age=600",
                },
            )
        return Response(
            content=gzip.decompress(gz_bytes),
            media_type="application/json",
            headers={
                "ETag": etag,
                "Vary": "Accept-Encoding",
                "Cache-Control": "public, max-age=600",
            },
        )

    @app.get("/api/v1/geocode")
    def geocode(
        request: Request,
        q: str = Query(..., min_length=1, max_length=120),
        country: str | None = Query(default=None, min_length=2, max_length=2),
        limit: int = Query(default=8, ge=1, le=20),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        _check_read_limit(request)
        try:
            results = geocoder.search(q, conn=conn, country=country, limit=limit)
            return {"query": q.strip(), "count": len(results), "results": results}
        finally:
            conn.close()

    @app.get("/api/v1/repeaters/nearby")
    def nearby_repeaters(
        request: Request,
        lat: float = Query(..., ge=-90.0, le=90.0),
        lon: float = Query(..., ge=-180.0, le=180.0),
        radius_km: float = Query(default=80.0, gt=0.0, le=500.0),
        mode: str | None = Query(default=None),
        band: str | None = Query(default=None),
        country: str | None = Query(default=None, min_length=2, max_length=2),
        q: str | None = Query(default=None, max_length=80),
        exclude_hotspots: bool = Query(default=False),
        limit: int = Query(default=100, ge=1, le=500),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        _check_read_limit(request)
        try:
            lat_min, lat_max, lon_min, lon_max = bounding_box(lat, lon, radius_km)
            where = [
                "r.is_active = 1",
                "r.lat BETWEEN ? AND ?",
                "r.lon BETWEEN ? AND ?",
            ]
            params: list[Any] = [lat_min, lat_max, lon_min, lon_max]
            norm_band = _normalize_band_param(band)
            norm_mode = _normalize_mode_param(mode)
            if country:
                where.append("r.country_code = ?")
                params.append(country.strip().upper())
            if norm_band:
                where.append("r.band = ?")
                params.append(norm_band)
            if norm_mode:
                where.append("r.modes_json LIKE ?")
                params.append(f'%"{norm_mode}"%')
            if exclude_hotspots:
                # Coherente con dedup.py: los hotspots personales ya tienen is_active=0;
                # aquí nunca se ocultan repetidores ED de baja potencia ni repetidores MMDVM de >2 W.
                where.append(
                    "NOT (r.primary_source = 'brandmeister' AND COALESCE(r.power_watts, 99) <= 2.0 "
                    "AND UPPER(COALESCE(r.base_callsign, r.callsign)) NOT LIKE 'ED%')"
                )
            search_filter = _build_search_clause(q, alias="r")
            if search_filter is not None:
                where.append(search_filter[0])
                params.extend(search_filter[1])

            sql = f"SELECT r.* FROM repeaters r WHERE {' AND '.join(where)}"
            rows = conn.execute(sql, params).fetchall()
            results: list[dict[str, Any]] = []
            for row in rows:
                dist = haversine_km(lat, lon, row["lat"], row["lon"])
                if dist <= radius_km:
                    item = _row_to_dict(row)
                    item["distance_km"] = round(dist, 2)
                    item["bearing_deg"] = round(bearing_deg(lat, lon, row["lat"], row["lon"]), 1)
                    results.append(item)

            results.sort(key=lambda r: r["distance_km"])
            return {
                "lat": lat,
                "lon": lon,
                "radius_km": radius_km,
                "count": len(results[:limit]),
                "total_in_radius": len(results),
                "repeaters": results[:limit],
            }
        finally:
            conn.close()

    @app.get("/api/v1/repeaters")
    def list_repeaters(
        request: Request,
        country: str | None = Query(default=None, min_length=2, max_length=2),
        mode: str | None = Query(default=None),
        band: str | None = Query(default=None),
        q: str | None = Query(default=None, max_length=80),
        limit: int = Query(default=50, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        _check_read_limit(request)
        try:
            where = ["r.is_active = 1"]
            params: list[Any] = []
            search_filter = _build_search_clause(q, alias="r")
            if search_filter is not None:
                where.append(search_filter[0])
                params.extend(search_filter[1])
            if country:
                where.append("r.country_code = ?")
                params.append(country.strip().upper())
            norm_band = _normalize_band_param(band)
            if norm_band:
                where.append("r.band = ?")
                params.append(norm_band)
            norm_mode = _normalize_mode_param(mode)
            if norm_mode:
                where.append("r.modes_json LIKE ?")
                params.append(f'%"{norm_mode}"%')

            where_sql = " AND ".join(where)
            total = conn.execute(f"SELECT COUNT(*) FROM repeaters r WHERE {where_sql}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT r.* FROM repeaters r WHERE {where_sql} ORDER BY r.callsign, r.rx_freq_mhz LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
            return {
                "count": len(rows),
                "total": total,
                "limit": limit,
                "offset": offset,
                "repeaters": [_row_to_dict(r) for r in rows],
            }
        finally:
            conn.close()

    @app.get("/api/v1/repeaters/{id_or_slug}")
    def get_repeater(
        id_or_slug: str,
        request: Request,
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        _check_read_limit(request)
        try:
            if id_or_slug.isdigit():
                row = conn.execute("SELECT * FROM repeaters WHERE id = ?", (int(id_or_slug),)).fetchone()
            else:
                row = conn.execute("SELECT * FROM repeaters WHERE slug = ?", (id_or_slug,)).fetchone()
            if not row or not row["is_active"]:
                raise HTTPException(status_code=404, detail="Repeater not found")
            data = _row_to_dict(row)
            overrides = [
                dict(o)
                for o in conn.execute(
                    "SELECT field_name, field_value, reason, license, updated_at FROM overrides WHERE repeater_id = ?",
                    (row["id"],),
                ).fetchall()
            ]
            data["overrides"] = overrides
            return data
        finally:
            conn.close()

    @app.get("/api/v1/export/chirp.csv")
    def export_chirp(
        request: Request,
        lat: float | None = Query(default=None, ge=-90.0, le=90.0),
        lon: float | None = Query(default=None, ge=-180.0, le=180.0),
        radius_km: float = Query(default=50.0, gt=0.0, le=500.0),
        country: str | None = Query(default=None, min_length=2, max_length=2),
        include_digital: bool = Query(default=False),
        include_echolink: bool = Query(default=False),
        power_w: float = Query(default=DEFAULT_TX_POWER_W, ge=0.1, le=100.0),
        limit: int | None = Query(default=None, ge=1, le=999),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> Response:
        _check_read_limit(request)
        if cfg.chirp_export_pro_gate:
            raise HTTPException(
                status_code=402,
                detail="CHIRP export pro gate is enabled on this instance.",
            )
        try:
            # El límite se aplica DESPUÉS de filtrar: los hotspots DMR no deben consumir el cupo FM
            def wanted(row: dict[str, Any]) -> bool:
                return is_exportable(row, include_digital=include_digital, include_echolink=include_echolink)

            if lat is not None and lon is not None:
                lat_min, lat_max, lon_min, lon_max = bounding_box(lat, lon, radius_km)
                rows = conn.execute(
                    """
                    SELECT * FROM repeaters
                    WHERE is_active = 1
                      AND rx_freq_mhz > 0
                      AND lat BETWEEN ? AND ?
                      AND lon BETWEEN ? AND ?
                    """,
                    (lat_min, lat_max, lon_min, lon_max),
                ).fetchall()
                nearby = []
                for row in map(dict, rows):
                    d = haversine_km(lat, lon, row["lat"], row["lon"])
                    if d <= radius_km and wanted(row):
                        nearby.append((d, row))
                nearby.sort(key=lambda pair: pair[0])
                export_rows = [pair[1] for pair in nearby[: limit or 200]]
            else:
                sql = "SELECT * FROM repeaters WHERE is_active = 1 AND rx_freq_mhz > 0"
                params: list[Any] = []
                if country:
                    sql += " AND country_code = ?"
                    params.append(country.upper())
                sql += " ORDER BY country_code, callsign, rx_freq_mhz"
                rows = conn.execute(sql, params).fetchall()
                export_rows = [r for r in map(dict, rows) if wanted(r)][: limit or 999]

            csv_text = render_chirp_csv(
                export_rows,
                include_digital=include_digital,
                include_echolink=include_echolink,
                tx_power_w=power_w,
            )
            scope = country.lower() if country and (lat is None or lon is None) else "nearby"
            filename = f"cq-repeaters-chirp-{scope}.csv"
            return Response(
                content=csv_text,
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        finally:
            conn.close()

    @app.post("/api/v1/reports", status_code=201)
    def create_report(
        payload: CommunityReportCreate,
        request: Request,
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        # Honeypot silencioso para bots
        if payload.website:
            return {"status": "accepted", "id": None}

        ip = _client_ip(request)
        if not limiter.allow(f"report:{ip}", cfg.report_rate_limit_per_hour, 3600.0):
            raise HTTPException(status_code=429, detail="Too many reports; try again later.")

        ip_hash = hashlib.sha256(f"{cfg.report_ip_salt}:{ip}".encode("utf-8")).hexdigest()
        try:
            if payload.repeater_id is not None:
                exists = conn.execute("SELECT 1 FROM repeaters WHERE id = ?", (payload.repeater_id,)).fetchone()
                if not exists:
                    raise HTTPException(status_code=404, detail="Referenced repeater_id does not exist")

            cur = conn.execute(
                """
                INSERT INTO community_reports
                    (repeater_id, report_type, proposed_changes_json, comment, reporter_callsign, reporter_ip_hash, status)
                VALUES (?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    payload.repeater_id,
                    payload.report_type,
                    json.dumps(payload.proposed_changes, ensure_ascii=False),
                    payload.comment,
                    payload.reporter_callsign,
                    ip_hash,
                ),
            )
            conn.commit()
            return {"id": cur.lastrowid, "status": "pending"}
        finally:
            conn.close()

    @app.get("/api/v1/admin/reports")
    def admin_list_reports(
        status_filter: str = Query(default="pending", alias="status"),
        _admin: str = Depends(require_admin),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        try:
            rows = conn.execute(
                "SELECT id, repeater_id, report_type, proposed_changes_json, comment, reporter_callsign, status, reviewed_by, reviewed_at, created_at FROM community_reports WHERE status = ? ORDER BY created_at DESC LIMIT 200",
                (status_filter,),
            ).fetchall()
            items = []
            for r in rows:
                d = dict(r)
                d["proposed_changes"] = json.loads(d.pop("proposed_changes_json") or "{}")
                items.append(d)
            return {"count": len(items), "reports": items}
        finally:
            conn.close()

    @app.post("/api/v1/admin/reports/{report_id}/approve")
    def admin_approve_report(
        report_id: int,
        review: AdminReviewPayload,
        _admin: str = Depends(require_admin),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        try:
            rep = conn.execute("SELECT * FROM community_reports WHERE id = ?", (report_id,)).fetchone()
            if not rep:
                raise HTTPException(status_code=404, detail="Report not found")
            if rep["status"] != "pending":
                raise HTTPException(status_code=409, detail=f"Report already {rep['status']}")

            now_iso = _utc_now()
            changes: dict[str, Any] = json.loads(rep["proposed_changes_json"] or "{}")
            repeater_id = rep["repeater_id"]
            applied_fields: list[str] = []

            if repeater_id is not None:
                if rep["report_type"] == "offline":
                    changes["status"] = "inactive"
                elif rep["report_type"] == "online":
                    changes["status"] = "active"

                for field_name, field_value in changes.items():
                    if field_name not in OVERRIDABLE_FIELDS:
                        continue
                    conn.execute(
                        """
                        INSERT INTO overrides (repeater_id, field_name, field_value, reason, license, author, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(repeater_id, field_name) DO UPDATE SET
                            field_value = excluded.field_value,
                            reason = excluded.reason,
                            license = excluded.license,
                            author = excluded.author,
                            updated_at = excluded.updated_at
                        """,
                        (
                            repeater_id,
                            field_name,
                            json.dumps(field_value, ensure_ascii=False),
                            review.reason or rep["comment"] or f"Approved report #{report_id}",
                            review.license,
                            review.reviewed_by,
                            now_iso,
                        ),
                    )
                    conn.execute(
                        f"UPDATE repeaters SET {field_name} = ?, has_override = 1, updated_at = ? WHERE id = ?",
                        (field_value, now_iso, repeater_id),
                    )
                    applied_fields.append(field_name)

            conn.execute(
                "UPDATE community_reports SET status = 'approved', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (review.reviewed_by, now_iso, report_id),
            )
            conn.commit()
            return {"id": report_id, "status": "approved", "applied_fields": applied_fields}
        finally:
            conn.close()

    @app.post("/api/v1/admin/reports/{report_id}/reject")
    def admin_reject_report(
        report_id: int,
        review: AdminReviewPayload,
        _admin: str = Depends(require_admin),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        try:
            rep = conn.execute("SELECT status FROM community_reports WHERE id = ?", (report_id,)).fetchone()
            if not rep:
                raise HTTPException(status_code=404, detail="Report not found")
            if rep["status"] != "pending":
                raise HTTPException(status_code=409, detail=f"Report already {rep['status']}")
            conn.execute(
                "UPDATE community_reports SET status = 'rejected', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (review.reviewed_by, _utc_now(), report_id),
            )
            conn.commit()
            return {"id": report_id, "status": "rejected"}
        finally:
            conn.close()

    @app.get("/api/v1/admin/overrides")
    def admin_list_overrides(
        _admin: str = Depends(require_admin),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        try:
            rows = [dict(r) for r in conn.execute("SELECT * FROM overrides ORDER BY updated_at DESC LIMIT 500").fetchall()]
            return {"count": len(rows), "overrides": rows}
        finally:
            conn.close()

    @app.put("/api/v1/admin/overrides")
    def admin_upsert_override(
        payload: OverrideUpsertPayload,
        _admin: str = Depends(require_admin),
        conn: sqlite3.Connection = Depends(db_dep),
    ) -> dict[str, Any]:
        try:
            exists = conn.execute("SELECT 1 FROM repeaters WHERE id = ?", (payload.repeater_id,)).fetchone()
            if not exists:
                raise HTTPException(status_code=404, detail="Repeater not found")
            now_iso = _utc_now()
            conn.execute(
                """
                INSERT INTO overrides (repeater_id, field_name, field_value, reason, license, author, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(repeater_id, field_name) DO UPDATE SET
                    field_value = excluded.field_value,
                    reason = excluded.reason,
                    license = excluded.license,
                    author = excluded.author,
                    updated_at = excluded.updated_at
                """,
                (
                    payload.repeater_id,
                    payload.field_name,
                    json.dumps(payload.field_value, ensure_ascii=False),
                    payload.reason,
                    payload.license,
                    payload.author,
                    now_iso,
                ),
            )
            conn.execute(
                f"UPDATE repeaters SET {payload.field_name} = ?, has_override = 1, updated_at = ? WHERE id = ?",
                (payload.field_value, now_iso, payload.repeater_id),
            )
            conn.commit()
            return {"status": "ok", "repeater_id": payload.repeater_id, "field_name": payload.field_name}
        finally:
            conn.close()

    return app


app = create_app()
