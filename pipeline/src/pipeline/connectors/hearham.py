"""Conector HearHam (base analógica y multimodo global abierta)."""

from __future__ import annotations

import json
import re
from typing import Any

from pipeline.connectors.base import BaseConnector, NormalizedRecord
from pipeline.normalizers.country import classify_country, is_european_country, normalize_base_callsign
from pipeline.normalizers.frequency import (
    compute_duplex_and_offset,
    compute_tone_mode,
    freq_to_band,
    parse_power_watts,
    parse_tone,
)
from pipeline.normalizers.geo import coord_matches_country, is_in_europe
from pipeline.normalizers.maidenhead import clean_placeholder_city, latlon_to_locator
from pipeline.normalizers.modes import normalize_modes

HEARHAM_API_URL = "https://hearham.com/api/repeaters/v1"
_DIGITS_RE = re.compile(r"^\d+$")


class HearHamConnector(BaseConnector):
    name = "hearham"
    enabled_by_default = True
    is_realtime = False
    license_label = "Open API (free online/offline use with attribution)"
    source_url = "https://hearham.com/api/repeaters/v1"

    def fetch_raw(self) -> tuple[bytes, str | None]:
        return self._download_bytes(HEARHAM_API_URL, "hearham.json")

    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        items: list[dict[str, Any]] = json.loads(raw_data.decode("utf-8"))
        if not isinstance(items, list):
            raise ValueError("HearHam response is not a JSON list")

        records: list[NormalizedRecord] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            lat = _to_float(item.get("latitude"))
            lon = _to_float(item.get("longitude"))
            if lat is None or lon is None or not is_in_europe(lat, lon):
                continue

            callsign = str(item.get("callsign") or "").strip().upper()
            if not callsign:
                continue
            base_cs = normalize_base_callsign(callsign)

            freq_hz = _to_float(item.get("frequency")) or 0.0
            offset_hz = _to_float(item.get("offset")) or 0.0
            rx_mhz = round(freq_hz / 1_000_000.0, 6) if freq_hz > 0 else 0.0
            tx_mhz = round((freq_hz + offset_hz) / 1_000_000.0, 6) if rx_mhz > 0 else None
            offset_mhz, duplex = compute_duplex_and_offset(rx_mhz, tx_mhz)

            ctcss_tx, dcs_tx = parse_tone(item.get("encode"))
            ctcss_rx, dcs_rx = parse_tone(item.get("decode"))
            dcs_code = dcs_tx or dcs_rx
            tone_mode = compute_tone_mode(ctcss_tx, ctcss_rx, dcs_code)

            modes = normalize_modes(item.get("mode"))
            group = str(item.get("group") or "").strip() or None
            internet_node = str(item.get("internet_node") or "").strip()
            echolink_node: int | None = None
            echolink_type: str | None = None
            if group and "ECHOLINK" in group.upper() and _DIGITS_RE.match(internet_node):
                echolink_node = int(internet_node)
                if "EchoLink" not in modes:
                    modes.append("EchoLink")
                if callsign.endswith("-R"):
                    echolink_type = "R"
                elif callsign.endswith("-L"):
                    echolink_type = "L"

            if not modes:
                modes = ["FM"]

            city_raw = clean_placeholder_city(str(item.get("city") or "").strip() or None)
            desc = str(item.get("description") or "").strip() or None
            restriction = str(item.get("restriction") or "").strip() or None
            operational = item.get("operational")
            status = "active" if str(operational) in ("1", "True", "true") else "inactive"
            country = classify_country(callsign, lat, lon)
            if not is_european_country(country) or not coord_matches_country(country, lat, lon):
                continue

            records.append(
                NormalizedRecord(
                    source_name=self.name,
                    external_id=str(item.get("id")),
                    callsign=callsign,
                    base_callsign=base_cs,
                    country_code=country,
                    lat=round(lat, 6),
                    lon=round(lon, 6),
                    locator=latlon_to_locator(lat, lon, 6),
                    band=freq_to_band(rx_mhz),
                    rx_freq_mhz=rx_mhz,
                    tx_freq_mhz=tx_mhz,
                    offset_mhz=offset_mhz,
                    duplex=duplex,
                    tone_mode=tone_mode,
                    ctcss_tx=ctcss_tx,
                    ctcss_rx=ctcss_rx,
                    dcs_code=dcs_code,
                    modes=modes,
                    echolink_node=echolink_node,
                    echolink_type=echolink_type,
                    city=city_raw,
                    power_watts=parse_power_watts(item.get("power")),
                    status=status,
                    notes=desc,
                    restriction=restriction,
                    trustee_group=group,
                    raw_payload=item,
                )
            )
        return len(items), records


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None
