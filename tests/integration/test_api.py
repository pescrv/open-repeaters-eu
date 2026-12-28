"""Integration tests for FastAPI backend endpoints."""

from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api" / "src"))
sys.path.insert(0, str(ROOT / "pipeline" / "src"))

from api.config import ApiConfig
from api.main import create_app
from pipeline.bundles import generate_bundles
from pipeline.connectors.hearham import HearHamConnector
from pipeline.db import ensure_migrated, open_db
from pipeline.run_etl import ingest_connector, rebuild_repeaters_and_apply_overrides


def _seed_app(tmp_path: Path, admin_token: str = "a" * 40) -> TestClient:
    db_path = tmp_path / "repeaters.db"
    bundles_dir = tmp_path / "bundles"
    conn = open_db(db_path)
    ensure_migrated(conn, ROOT / "db" / "migrations")

    hh = HearHamConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    payload = json.dumps([
        {
            "id": 1,
            "callsign": "EA4RKU",
            "latitude": 40.4168,
            "longitude": -3.7038,
            "city": "Madrid",
            "mode": "FM",
            "encode": "88.5",
            "decode": "88.5",
            "frequency": 145750000,
            "offset": -600000,
            "power": "25W",
            "operational": 1,
        },
        {
            "id": 2,
            "callsign": "EA5RKU",
            "latitude": 39.4699,
            "longitude": -0.3763,
            "city": "Valencia",
            "mode": "DMR",
            "encode": "",
            "decode": "",
            "frequency": 438275000,
            "offset": -7600000,
            "power": "15W",
            "operational": 1,
        },
    ]).encode("utf-8")
    ingest_connector(conn, hh, raw_data=payload)
    rebuild_repeaters_and_apply_overrides(conn)
    generate_bundles(conn, bundles_dir)
    conn.close()

    cfg = ApiConfig(
        db_path=db_path,
        bundles_dir=bundles_dir,
        migrations_dir=ROOT / "db" / "migrations",
        admin_api_token=admin_token,
        report_ip_salt="test-salt",
    )
    return TestClient(create_app(cfg))


def test_health_status_manifest_and_bundle_etag(tmp_path: Path):
    client = _seed_app(tmp_path)

    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["active_repeaters"] == 2

    st = client.get("/api/v1/status")
    assert st.status_code == 200
    assert st.json()["countries"]["ES"] == 2

    m = client.get("/api/v1/manifest")
    assert m.status_code == 200
    etag = m.headers["etag"]
    assert client.get("/api/v1/manifest", headers={"If-None-Match": etag}).status_code == 304

    b = client.get("/api/v1/bundles/es.json")
    assert b.status_code == 200
    assert b.json()["count"] == 2
    b_etag = b.headers["etag"]
    assert client.get("/api/v1/bundles/es.json", headers={"If-None-Match": b_etag}).status_code == 304


def test_nearby_and_chirp_csv_export(tmp_path: Path):
    client = _seed_app(tmp_path)

    r = client.get("/api/v1/repeaters/nearby?lat=40.42&lon=-3.70&radius_km=50")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 1
    assert data["repeaters"][0]["callsign"] == "EA4RKU"
    assert data["repeaters"][0]["distance_km"] < 2.0

    csv_resp = client.get("/api/v1/export/chirp.csv?lat=40.42&lon=-3.70&radius_km=50")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert len(rows[0]) == 17
    assert rows[0][0] == "Location"
    assert rows[1][1] == "EA4RKU"
    assert rows[1][2] == "145.750000"
    assert rows[1][3] == "-"
    assert rows[1][4] == "0.600000"
    assert rows[1][5] == "Tone"
    assert rows[1][6] == "88.5"


def test_chirp_limit_applies_after_filtering_and_filename(tmp_path: Path):
    client = _seed_app(tmp_path)
    # EA5RKU (DMR) ordena después; con radio amplio entran los dos y solo el FM se exporta
    resp = client.get("/api/v1/export/chirp.csv?lat=39.47&lon=-0.376&radius_km=400&limit=1")
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert [r["Name"] for r in rows] == ["EA4RKU"]
    assert 'filename="cq-repeaters-chirp-nearby.csv"' in resp.headers["content-disposition"]
    by_country = client.get("/api/v1/export/chirp.csv?country=ES&limit=1&power_w=50")
    assert next(csv.DictReader(io.StringIO(by_country.text)))["Power"] == "50.0W"


def test_report_submission_and_admin_approval_flow(tmp_path: Path):
    token = "x" * 40
    client = _seed_app(tmp_path, admin_token=token)

    # Admin without token -> 401
    assert client.get("/api/v1/admin/reports").status_code == 401

    rep_id = client.get("/api/v1/repeaters/nearby?lat=40.42&lon=-3.70&radius_km=50").json()["repeaters"][0]["id"]

    # Create community report
    cr = client.post(
        "/api/v1/reports",
        json={
            "repeater_id": rep_id,
            "report_type": "correction",
            "proposed_changes": {"ctcss_tx": 100.0},
            "comment": "Actualizado subtono a 100.0 Hz",
            "reporter_callsign": "EA4ABC",
        },
    )
    assert cr.status_code == 201
    report_id = cr.json()["id"]

    headers = {"Authorization": f"Bearer {token}"}
    lst = client.get("/api/v1/admin/reports?status=pending", headers=headers)
    assert lst.status_code == 200
    assert lst.json()["count"] == 1

    appr = client.post(
        f"/api/v1/admin/reports/{report_id}/approve",
        headers=headers,
        json={"reviewed_by": "moderator", "license": "CC-BY-4.0"},
    )
    assert appr.status_code == 200
    assert "ctcss_tx" in appr.json()["applied_fields"]

    detail = client.get(f"/api/v1/repeaters/{rep_id}").json()
    assert detail["ctcss_tx"] == 100.0
    assert detail["has_override"] == 1
    assert len(detail["overrides"]) == 1


def test_admin_fails_closed_when_token_unset(tmp_path: Path):
    client = _seed_app(tmp_path, admin_token="")
    assert client.get("/api/v1/admin/reports").status_code == 503


def test_search_filters_channels_special_chars_and_geocode(tmp_path: Path):
    db_path = tmp_path / "repeaters.db"
    bundles_dir = tmp_path / "bundles"
    conn = open_db(db_path)
    ensure_migrated(conn, ROOT / "db" / "migrations")

    hh = HearHamConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    payload = json.dumps([
        {
            "id": 10,
            "callsign": "ED4YAB",
            "latitude": 40.4168,
            "longitude": -3.7038,
            "city": "Madrid",
            "mode": "FM",
            "encode": "88.5",
            "decode": "",
            "frequency": 145600000,
            "offset": -600000,
            "power": "25W",
            "operational": 1,
        },
        {
            "id": 11,
            "callsign": "ED5ZAB-R",
            "latitude": 39.4699,
            "longitude": -0.3763,
            "city": "Málaga",
            "mode": "D-STAR",
            "encode": "",
            "decode": "",
            "frequency": 438650000,
            "offset": -7600000,
            "power": "15W",
            "operational": 1,
        },
        {
            "id": 12,
            "callsign": "EA4SMP",
            "latitude": 40.42,
            "longitude": -3.70,
            "city": "Madrid",
            "mode": "FM",
            "encode": "",
            "decode": "",
            "frequency": 145600000,
            "offset": 0,
            "power": "10W",
            "operational": 1,
        },
    ]).encode("utf-8")
    ingest_connector(conn, hh, raw_data=payload)
    rebuild_repeaters_and_apply_overrides(conn)
    generate_bundles(conn, bundles_dir)
    conn.close()

    cfg = ApiConfig(
        db_path=db_path,
        bundles_dir=bundles_dir,
        raw_cache_dir=tmp_path,
        migrations_dir=ROOT / "db" / "migrations",
        admin_api_token="a" * 40,
        report_ip_salt="test-salt",
    )
    client = TestClient(create_app(cfg))

    # Ningún carácter especial debe provocar HTTP 500
    for q in ["ED5ZAB-R", "D-STAR", "40.41,-3.70", "-", "EA4/R"]:
        resp = client.get(f"/api/v1/repeaters?q={q}")
        assert resp.status_code == 200, f"q={q!r} returned {resp.status_code}"

    # Búsqueda con sufijo -R y sin tildes
    r_suffix = client.get("/api/v1/repeaters?q=ED5ZAB-R").json()
    assert [r["callsign"] for r in r_suffix["repeaters"]] == ["ED5ZAB-R"]

    r_accent = client.get("/api/v1/repeaters?q=Malaga").json()
    assert [r["callsign"] for r in r_accent["repeaters"]] == ["ED5ZAB-R"]

    # Búsqueda por canal IARU (R0 / RV48 / R70 / RU692) excluye símplex
    for q_2m in ("R0", "RV48"):
        res = client.get(f"/api/v1/repeaters?q={q_2m}").json()
        assert [r["callsign"] for r in res["repeaters"]] == ["ED4YAB"]
        assert res["repeaters"][0]["channel"] == "R0 · RV48"

    for q_70 in ("R70", "RU692"):
        res = client.get(f"/api/v1/repeaters?q={q_70}").json()
        assert [r["callsign"] for r in res["repeaters"]] == ["ED5ZAB-R"]
        assert res["repeaters"][0]["channel"] == "R70 · RU692"

    # El símplex en 145.600 no debe recibir canal
    simplex = client.get("/api/v1/repeaters?q=EA4SMP").json()["repeaters"][0]
    assert simplex["channel"] is None

    # Geocodificación: coordenadas, locator Maidenhead y ciudad en BD
    g_coords = client.get("/api/v1/geocode?q=40.4168,-3.7038").json()
    assert g_coords["count"] == 1
    assert g_coords["results"][0]["kind"] == "coordinates"

    g_loc = client.get("/api/v1/geocode?q=IN80DJ").json()
    assert g_loc["count"] == 1
    assert g_loc["results"][0]["kind"] == "locator"
    assert 40.0 < g_loc["results"][0]["lat"] < 41.0

    g_city = client.get("/api/v1/geocode?q=Malaga").json()
    assert g_city["count"] >= 1
    assert "Málaga" in g_city["results"][0]["label"]

    # Nearby combinado con banda, modo, país y búsqueda
    nb = client.get("/api/v1/repeaters/nearby?lat=40.4168&lon=-3.7038&radius_km=50&band=2m&mode=FM&country=ES&q=R0").json()
    assert nb["count"] == 1
    assert nb["repeaters"][0]["callsign"] == "ED4YAB"
