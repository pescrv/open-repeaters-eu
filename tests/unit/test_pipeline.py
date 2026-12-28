"""Unit tests for the CQ Repeaters ETL pipeline.

Uses clearly separated synthetic fixtures inside tests/fixtures/ — never used in production.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline" / "src"))

from pipeline.bundles import generate_bundles
from pipeline.connectors.brandmeister import BrandMeisterConnector
from pipeline.connectors.echolink import EchoLinkConnector
from pipeline.connectors.hearham import HearHamConnector
from pipeline.db import ensure_migrated, open_db
from pipeline.dedup import make_dedup_key, merge_records
from pipeline.normalizers.country import classify_country, normalize_base_callsign
from pipeline.normalizers.frequency import compute_duplex_and_offset, freq_to_band, parse_tone
from pipeline.normalizers.geo import bearing_deg, haversine_km
from pipeline.normalizers.maidenhead import (
    extract_locator_and_clean_city,
    latlon_to_locator,
    locator_to_latlon,
)
from pipeline.normalizers.modes import normalize_modes, pick_primary_mode
from pipeline.run_etl import ingest_connector, rebuild_repeaters_and_apply_overrides


def _make_kmz(kml_text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml", kml_text.encode("utf-8"))
    return buf.getvalue()


def test_maidenhead_roundtrip_and_edges():
    # Madrid ~40.4168, -3.7038 -> IN80DK
    loc6 = latlon_to_locator(40.4168, -3.7038, 6)
    assert loc6 == "IN80DK"
    lat, lon = locator_to_latlon("IN80DK")
    assert abs(lat - 40.4168) < 0.05
    assert abs(lon - (-3.7038)) < 0.05

    # 4-char and 8-char
    assert len(latlon_to_locator(40.4168, -3.7038, 4)) == 4
    assert len(latlon_to_locator(40.4168, -3.7038, 8)) == 8
    assert locator_to_latlon("IN80") is not None
    assert locator_to_latlon("IN80DK12") is not None
    assert locator_to_latlon("INVALID") is None

    # Edge clamping (no IndexError at 180.0 / 90.0 / -90.0)
    assert len(latlon_to_locator(90.0, 180.0, 6)) == 6
    assert len(latlon_to_locator(-90.0, -180.0, 6)) == 6


def test_extract_locator_from_brandmeister_city():
    loc, city = extract_locator_and_clean_city("BENIDORM, IM98WN")
    assert loc == "IM98WN"
    assert city == "Benidorm"

    loc2, city2 = extract_locator_and_clean_city("Madrid")
    assert loc2 is None
    assert city2 == "Madrid"


def test_haversine_and_bearing():
    # Madrid (40.4168, -3.7038) -> Valencia (39.4699, -0.3763) ~303 km ESE (~110 deg)
    dist = haversine_km(40.4168, -3.7038, 39.4699, -0.3763)
    brg = bearing_deg(40.4168, -3.7038, 39.4699, -0.3763)
    assert 295.0 < dist < 312.0
    assert 100.0 < brg < 120.0
    assert haversine_km(40.0, -3.0, 40.0, -3.0) == pytest.approx(0.0, abs=1e-6)


def test_mode_normalization():
    assert normalize_modes("DMR    ") == ["DMR"]
    assert normalize_modes("YSF/FM ") == ["FM", "C4FM"]
    assert normalize_modes("D-star / DSTAR") == ["D-STAR"]
    assert normalize_modes("NFM") == ["FM"]
    assert pick_primary_mode(["EchoLink", "DMR", "FM"]) == "FM"


def test_country_classification():
    assert classify_country("EA4RKU", 40.4, -3.7) == "ES"
    assert classify_country("CT1ABC", 38.7, -9.1) == "PT"
    assert classify_country("F5XYZ", 48.8, 2.3) == "FR"
    assert classify_country("ED5ZAG", 38.5, -0.1, dmr_id=214004) == "ES"
    assert classify_country("UNKNOWN", 39.0, -0.3, dmr_id=268123) == "PT"
    assert normalize_base_callsign("ea4rku-r") == "EA4RKU"


def test_frequency_and_tone():
    assert freq_to_band(145.750) == "2m"
    assert freq_to_band(438.275) == "70cm"
    assert freq_to_band(51.850) == "6m"
    offset, duplex = compute_duplex_and_offset(145.750, 145.150)
    assert offset == pytest.approx(-0.6)
    assert duplex == "-"
    assert parse_tone("88.5") == (88.5, None)
    assert parse_tone("D023N") == (None, "023")
    assert parse_tone("none") == (None, None)


def test_echolink_kmz_filters_rf_only(tmp_path: Path):
    kml = """<?xml version="1.0" encoding="UTF-8"?>
    <kml xmlns="http://www.opengis.net/kml/2.2"><Document>
      <Placemark>
        <name>EA4TST-R</name>
        <description>IN80dk Madrid [0/10] (145.750) 123456</description>
        <Point><coordinates>-3.7038,40.4168,0</coordinates></Point>
      </Placemark>
      <Placemark>
        <name>EA4USER</name>
        <description>Plain user node without -R/-L suffix 999999</description>
        <Point><coordinates>-3.7038,40.4168,0</coordinates></Point>
      </Placemark>
      <Placemark>
        <name>W1AW-R</name>
        <description>Outside Europe [0/10] (146.880) 555555</description>
        <Point><coordinates>-72.72,41.71,0</coordinates></Point>
      </Placemark>
    </Document></kml>"""
    conn = EchoLinkConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    total, recs = conn.parse(_make_kmz(kml))
    assert total == 3
    assert len(recs) == 1
    assert recs[0].callsign == "EA4TST-R"
    assert recs[0].base_callsign == "EA4TST"
    assert recs[0].echolink_node == 123456
    assert recs[0].echolink_type == "R"
    assert recs[0].rx_freq_mhz == pytest.approx(145.75)
    assert recs[0].country_code == "ES"


def test_dedup_merge_and_override_persistence(tmp_path: Path):
    db_path = tmp_path / "test.db"
    conn = open_db(db_path)
    ensure_migrated(conn, ROOT / "db" / "migrations")

    hh = HearHamConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    bm = BrandMeisterConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    el = EchoLinkConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)

    hh_payload = json.dumps([
        {
            "id": 1001,
            "callsign": "EA4TST",
            "latitude": 40.4168,
            "longitude": -3.7038,
            "city": "Madrid",
            "group": "EchoLink",
            "internet_node": "123456",
            "mode": "YSF/FM ",
            "encode": "88.5",
            "decode": "88.5",
            "frequency": 438275000,
            "offset": -7600000,
            "description": "Test multi-mode repeater",
            "power": "25W",
            "operational": 1,
            "restriction": "",
        }
    ]).encode("utf-8")

    bm_payload = json.dumps([
        {
            "id": 214099,
            "callsign": "EA4TST",
            "linkname": "MMDVM",
            "hardware": "RD625",
            "tx": "438.2750",
            "rx": "430.6750",
            "colorcode": 1,
            "status": 3,
            "lat": 40.4169,
            "lng": -3.7039,
            "city": "MADRID, IN80DK",
            "pep": 50,
            "agl": 20,
            "last_seen": "2026-12-24 12:00:00",
        }
    ]).encode("utf-8")

    el_payload = _make_kmz("""<kml><Document>
      <Placemark>
        <name>EA4TST-R</name>
        <description>IN80dk Madrid [0/10] (438.275) 123456</description>
        <Point><coordinates>-3.70,40.42,0</coordinates></Point>
      </Placemark>
    </Document></kml>""")

    ingest_connector(conn, hh, raw_data=hh_payload)
    ingest_connector(conn, bm, raw_data=bm_payload)
    ingest_connector(conn, el, raw_data=el_payload)
    stats = rebuild_repeaters_and_apply_overrides(conn)

    assert stats["total_groups"] == 1
    row = conn.execute("SELECT * FROM repeaters").fetchone()
    assert row is not None
    modes = json.loads(row["modes_json"])
    assert set(modes) == {"FM", "DMR", "C4FM", "EchoLink"}
    assert row["dmr_id"] == 214099
    assert row["dmr_cc"] == 1
    assert row["echolink_node"] == 123456
    assert row["ctcss_tx"] == pytest.approx(88.5)
    assert row["power_watts"] == pytest.approx(50.0)  # BrandMeister wins for power
    orig_slug = row["slug"]

    # Insert an override and verify re-running ETL NEVER overwrites it
    conn.execute(
        "INSERT INTO overrides (repeater_id, field_name, field_value, reason, license) VALUES (?, ?, ?, ?, ?)",
        (row["id"], "city", json.dumps("Madrid Centro (Verificado)"), "Community fix", "CC-BY-4.0"),
    )
    ingest_connector(conn, hh, raw_data=hh_payload)
    rebuild_repeaters_and_apply_overrides(conn)

    row2 = conn.execute("SELECT * FROM repeaters WHERE id = ?", (row["id"],)).fetchone()
    assert row2["city"] == "Madrid Centro (Verificado)"
    assert row2["has_override"] == 1
    assert row2["slug"] == orig_slug

    # Bundles + manifest SHA-256 check
    bundles_dir = tmp_path / "bundles"
    manifest = generate_bundles(conn, bundles_dir)
    assert manifest["bundles"]["es"]["count"] == 1
    es_gz = (bundles_dir / "es.json.gz").read_bytes()
    es_raw = gzip.decompress(es_gz)
    assert hashlib.sha256(es_raw).hexdigest() == manifest["bundles"]["es"]["sha256"]
    conn.close()


def test_threshold_guard_aborts_truncated_feed(tmp_path: Path):
    db_path = tmp_path / "guard.db"
    conn = open_db(db_path)
    ensure_migrated(conn, ROOT / "db" / "migrations")

    hh = HearHamConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    big_items = [
        {
            "id": i,
            "callsign": f"EA4T{i:02d}",
            "latitude": 40.4,
            "longitude": -3.7,
            "city": "Madrid",
            "mode": "FM",
            "frequency": 145600000 + i * 12500,
            "offset": -600000,
            "operational": 1,
        }
        for i in range(120)
    ]
    res1 = ingest_connector(conn, hh, raw_data=json.dumps(big_items).encode("utf-8"), min_ratio=0.70)
    assert res1["status"] == "success"
    assert res1["europe"] == 120

    # Feed drops to 10 records (< 70% of 120) -> must abort without deleting rows
    res2 = ingest_connector(conn, hh, raw_data=json.dumps(big_items[:10]).encode("utf-8"), min_ratio=0.70)
    assert res2["status"] == "aborted_threshold"
    active_count = conn.execute("SELECT COUNT(*) FROM source_records WHERE is_active = 1").fetchone()[0]
    assert active_count == 120
    conn.close()


def test_brandmeister_rejects_beijing_and_placeholders(tmp_path: Path):
    bm = BrandMeisterConnector(user_agent="test/0.1", raw_cache_dir=tmp_path)
    payload = json.dumps([
        # Beijing with missing lon=0.0 landing near Valencia
        {"id": 460001, "callsign": "BI1FRI", "tx": "438.5", "rx": "430.9", "lat": 39.5512, "lng": 0.0, "city": "BeiJing", "status": 3},
        # Beijing with Pi-Star dummy (50.0, -3.0)
        {"id": 208999, "callsign": "BG1UHX", "tx": "438.5", "rx": "430.9", "lat": 50.0, "lng": -3.0, "city": "Beijing", "status": 3},
        # Spanish callsign with Pi-Star dummy (50.0, -3.0) and no locator
        {"id": 214555, "callsign": "EA4BAD", "tx": "438.5", "rx": "430.9", "lat": 50.0, "lng": -3.0, "city": "Town, L0C4T0R", "status": 3},
        # Valid Spanish repeater with clean city + locator
        {"id": 214004, "callsign": "ED5ZAG", "tx": "438.2750", "rx": "430.6750", "colorcode": 1, "lat": 38.55899, "lng": -0.102, "city": "BENIDORM, IM98WN", "pep": 10, "status": 3},
    ]).encode("utf-8")

    total, recs = bm.parse(payload)
    assert total == 4
    assert len(recs) == 1
    assert recs[0].callsign == "ED5ZAG"
    assert recs[0].country_code == "ES"
    assert recs[0].city == "Benidorm"


def test_merge_hides_personal_hotspots():
    from pipeline.connectors.base import NormalizedRecord
    from pipeline.dedup import merge_records

    def rec(**kw):
        base = dict(source_name="brandmeister", external_id="1", callsign="EA1AAA", base_callsign="EA1AAA",
                    country_code="ES", lat=40.0, lon=-3.0, locator="IN80AA", band="70cm",
                    rx_freq_mhz=438.2, tx_freq_mhz=430.6, offset_mhz=-7.6, modes=["FM", "DMR"])
        return NormalizedRecord(**{**base, **kw})

    assert merge_records("k", [rec(dmr_id=214006, power_watts=15.0)])["is_active"] == 1
    assert merge_records("k", [rec(dmr_id=214123401)])["is_active"] == 0
    assert merge_records("k", [rec(dmr_id=214006, offset_mhz=0.0, tx_freq_mhz=438.2)])["is_active"] == 0
    assert merge_records("k", [rec(dmr_id=214006, power_watts=1.0)])["is_active"] == 0


def test_merge_hides_simplex_and_links():
    from pipeline.connectors.base import NormalizedRecord
    from pipeline.dedup import merge_records

    def rec(**kw):
        base = dict(source_name="hearham", external_id="1", callsign="EA1AAA", base_callsign="EA1AAA",
                    country_code="ES", lat=40.0, lon=-3.0, locator="IN80AA", band="2m",
                    rx_freq_mhz=145.6, tx_freq_mhz=145.0, offset_mhz=-0.6, modes=["FM"])
        return NormalizedRecord(**{**base, **kw})

    assert merge_records("k", [rec()])["is_active"] == 1
    assert merge_records("k", [rec(offset_mhz=0.0, tx_freq_mhz=145.6)])["is_active"] == 0
    assert merge_records("k", [rec(echolink_type="L")])["is_active"] == 0


def test_merge_publishes_only_fm_dual_band():
    from pipeline.connectors.base import NormalizedRecord
    from pipeline.dedup import merge_records

    def rec(**kw):
        base = dict(source_name="hearham", external_id="1", callsign="ED1AAA", base_callsign="ED1AAA",
                    country_code="ES", lat=40.0, lon=-3.0, locator="IN80AA", band="2m",
                    rx_freq_mhz=145.6, tx_freq_mhz=145.0, offset_mhz=-0.6, modes=["FM"])
        return NormalizedRecord(**{**base, **kw})

    assert merge_records("k", [rec(modes=["FM", "C4FM"])])["is_active"] == 1
    assert merge_records("k", [rec(modes=["DMR"])])["is_active"] == 0
    assert merge_records("k", [rec(band="6m", rx_freq_mhz=51.95, tx_freq_mhz=51.35)])["is_active"] == 0
