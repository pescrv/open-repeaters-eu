"""Conector EchoLink KMZ (nodos RF geolocalizados en vivo, filtrados a -R y -L)."""

from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone

from pipeline.connectors.base import BaseConnector, NormalizedRecord
from pipeline.normalizers.country import classify_country, is_european_country, normalize_base_callsign
from pipeline.normalizers.frequency import freq_to_band
from pipeline.normalizers.geo import coord_matches_country, is_in_europe
from pipeline.normalizers.maidenhead import clean_placeholder_city, latlon_to_locator

ECHOLINK_KMZ_URL = "https://www.echolink.org/node_location.kmz"

# Ejemplo de descripción real: "IO93sa Cranwell [0/20] (430.063) 377545"
_LOC_RE = re.compile(r"\b([A-Ra-r]{2}[0-9]{2}[A-Xa-x]{2})\b")
_FREQ_RE = re.compile(r"\((\d{2,4}(?:\.\d+)?)\)")
_NODE_RE = re.compile(r"(\d{3,7})\s*$")
_BRACKET_RE = re.compile(r"\[[^\]]*\]")


class EchoLinkConnector(BaseConnector):
    name = "echolink"
    enabled_by_default = True
    is_realtime = True
    license_label = "EchoLink Public KMZ feed (RF nodes -R/-L only)"
    source_url = "https://www.echolink.org/node_location.kmz"

    def fetch_raw(self) -> tuple[bytes, str | None]:
        return self._download_bytes(ECHOLINK_KMZ_URL, "echolink.kmz")

    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        kml_bytes = _extract_kml(raw_data)
        root = ET.fromstring(kml_bytes)

        # Soporta KML con o sin namespace
        placemarks = [el for el in root.iter() if el.tag.endswith("Placemark")]
        records: list[NormalizedRecord] = []

        for pm in placemarks:
            name = _child_text(pm, "name").strip().upper()
            # Restricción obligatoria: SOLO nodos RF con sufijo -R o -L
            if not (name.endswith("-R") or name.endswith("-L")):
                continue

            coords_text = _descendant_text(pm, "coordinates").strip()
            lon_lat = _parse_coordinates(coords_text)
            if not lon_lat:
                continue
            lat, lon = lon_lat
            if not is_in_europe(lat, lon):
                continue

            desc = _child_text(pm, "description").strip()
            loc_match = _LOC_RE.search(desc)
            locator = loc_match.group(1).upper() if loc_match else latlon_to_locator(lat, lon, 6)

            freq_match = _FREQ_RE.search(desc)
            rx_mhz = round(float(freq_match.group(1)), 6) if freq_match else 0.0

            node_match = _NODE_RE.search(desc)
            node_id = int(node_match.group(1)) if node_match else None

            city = clean_placeholder_city(_extract_city(desc))
            base_cs = normalize_base_callsign(name)
            echolink_type = "R" if name.endswith("-R") else "L"
            country = classify_country(name, lat, lon)
            if not is_european_country(country) or not coord_matches_country(country, lat, lon):
                continue
            ext_id = str(node_id) if node_id is not None else name

            records.append(
                NormalizedRecord(
                    source_name=self.name,
                    external_id=ext_id,
                    callsign=name,
                    base_callsign=base_cs,
                    country_code=country,
                    lat=round(lat, 6),
                    lon=round(lon, 6),
                    locator=locator,
                    band=freq_to_band(rx_mhz),
                    rx_freq_mhz=rx_mhz,
                    tx_freq_mhz=None,
                    offset_mhz=0.0,
                    duplex="",
                    modes=["FM", "EchoLink"] if rx_mhz > 0 else ["EchoLink"],
                    echolink_node=node_id,
                    echolink_type=echolink_type,
                    city=city,
                    status="active",
                    notes=desc or None,
                    trustee_group="EchoLink",
                    last_seen_at=now_iso,
                    raw_payload={"name": name, "description": desc, "coordinates": coords_text},
                )
            )
        return len(placemarks), records


def _extract_kml(kmz_bytes: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(kmz_bytes)) as zf:
        for entry in zf.namelist():
            if entry.lower().endswith(".kml"):
                return zf.read(entry)
    raise ValueError("KMZ archive does not contain any .kml file")


def _child_text(parent: ET.Element, tag_suffix: str) -> str:
    for child in parent:
        if child.tag.endswith(tag_suffix) and child.text:
            return child.text
    return ""


def _descendant_text(parent: ET.Element, tag_suffix: str) -> str:
    for el in parent.iter():
        if el.tag.endswith(tag_suffix) and el.text:
            return el.text
    return ""


def _parse_coordinates(text: str) -> tuple[float, float] | None:
    if not text:
        return None
    parts = text.split(",")
    if len(parts) < 2:
        return None
    try:
        lon = float(parts[0].strip())
        lat = float(parts[1].strip())
        return lat, lon
    except ValueError:
        return None


def _extract_city(desc: str) -> str | None:
    if not desc:
        return None
    cleaned = _LOC_RE.sub("", desc)
    cleaned = _BRACKET_RE.sub("", cleaned)
    cleaned = _FREQ_RE.sub("", cleaned)
    cleaned = _NODE_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;-")
    return cleaned or None
