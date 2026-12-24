"""Conector BrandMeister v2 (red DMR mundial en vivo, sin autenticación)."""

from __future__ import annotations

import json
from typing import Any

from pipeline.connectors.base import BaseConnector, NormalizedRecord
from pipeline.normalizers.country import (
    classify_country,
    has_non_eu_city_keyword,
    is_european_country,
    normalize_base_callsign,
)
from pipeline.normalizers.frequency import compute_duplex_and_offset, freq_to_band, parse_power_watts
from pipeline.normalizers.geo import coord_matches_country, is_in_europe, is_placeholder_coord
from pipeline.normalizers.maidenhead import (
    extract_locator_and_clean_city,
    latlon_to_locator,
    locator_to_latlon,
)

BRANDMEISTER_API_URL = "https://api.brandmeister.network/v2/device"


class BrandMeisterConnector(BaseConnector):
    name = "brandmeister"
    enabled_by_default = True
    is_realtime = True
    license_label = "BrandMeister Public API v2"
    source_url = "https://api.brandmeister.network/v2/device"

    def fetch_raw(self) -> tuple[bytes, str | None]:
        return self._download_bytes(BRANDMEISTER_API_URL, "brandmeister.json")

    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        items: list[dict[str, Any]] = json.loads(raw_data.decode("utf-8"))
        if not isinstance(items, list):
            raise ValueError("BrandMeister response is not a JSON list")

        records: list[NormalizedRecord] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            lat = _to_float(item.get("lat"))
            lon = _to_float(item.get("lng"))
            dmr_id = _to_int(item.get("id"))
            callsign = str(item.get("callsign") or "").strip().upper()
            if not callsign and dmr_id:
                callsign = str(dmr_id)
            if not callsign:
                continue

            embedded_loc, clean_city = extract_locator_and_clean_city(item.get("city"))
            if has_non_eu_city_keyword(clean_city):
                continue

            country = classify_country(callsign, lat, lon, dmr_id=dmr_id)
            if not is_european_country(country):
                continue

            # Descartar coordenadas placeholder de Pi-Star/MMDVMHost (50,-3 / 0,0 / lat=0 / lon=0)
            bad_coord = (
                lat is None
                or lon is None
                or is_placeholder_coord(lat, lon, strict_zero_axis=True)
                or not is_in_europe(lat, lon)
                or not coord_matches_country(country, lat, lon)
            )
            if bad_coord:
                # Intentar recuperar desde el Maidenhead locator si cae dentro del país
                if embedded_loc and len(embedded_loc) == 6:
                    rec_ll = locator_to_latlon(embedded_loc)
                    if rec_ll and is_in_europe(rec_ll[0], rec_ll[1]) and coord_matches_country(country, rec_ll[0], rec_ll[1]):
                        lat, lon = rec_ll
                    else:
                        continue
                else:
                    continue

            base_cs = normalize_base_callsign(callsign)

            # BrandMeister: tx = repeater TX (user RX), rx = repeater RX (user TX)
            rx_mhz = round(_to_float(item.get("tx")) or 0.0, 6)
            tx_raw = _to_float(item.get("rx"))
            tx_mhz = round(tx_raw, 6) if tx_raw and tx_raw > 0 else None
            offset_mhz, duplex = compute_duplex_and_offset(rx_mhz, tx_mhz)

            locator = embedded_loc if (embedded_loc and len(embedded_loc) == 6) else latlon_to_locator(lat, lon, 6)

            cc = _to_int(item.get("colorcode"))
            status_code = _to_int(item.get("status"))
            last_seen_raw = str(item.get("last_seen") or "").strip()
            last_seen_iso = _to_iso_utc(last_seen_raw)
            status = "inactive" if status_code == 0 else "active"

            hw = str(item.get("hardware") or "").strip()
            linkname = str(item.get("linkname") or "").strip()
            notes_parts = [p for p in [linkname, hw] if p]
            notes = " · ".join(notes_parts) if notes_parts else None

            records.append(
                NormalizedRecord(
                    source_name=self.name,
                    external_id=str(dmr_id or callsign),
                    callsign=callsign,
                    base_callsign=base_cs,
                    country_code=country,
                    lat=round(lat, 6),
                    lon=round(lon, 6),
                    locator=locator,
                    band=freq_to_band(rx_mhz),
                    rx_freq_mhz=rx_mhz,
                    tx_freq_mhz=tx_mhz,
                    offset_mhz=offset_mhz,
                    duplex=duplex,
                    modes=["DMR"],
                    dmr_id=dmr_id,
                    dmr_cc=cc if (cc is not None and 0 <= cc <= 15) else None,
                    city=clean_city,
                    power_watts=parse_power_watts(item.get("pep")),
                    agl_m=_to_float(item.get("agl")),
                    status=status,
                    notes=notes,
                    trustee_group="BrandMeister DMR",
                    last_seen_at=last_seen_iso,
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


def _to_int(val: Any) -> int | None:
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _to_iso_utc(raw: str) -> str | None:
    if not raw:
        return None
    cleaned = raw.replace(" ", "T")
    if not cleaned.endswith("Z"):
        cleaned += "Z"
    return cleaned
