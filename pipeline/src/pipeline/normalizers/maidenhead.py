"""Conversor bidireccional Maidenhead Locator (4/6/8 caracteres) <-> (lat, lon) y limpieza de ciudad."""

from __future__ import annotations

import re

_LOCATOR_RE = re.compile(r"^[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?$")

_PLACEHOLDER_CITIES = frozenset({
    "town",
    "city",
    "somewhere",
    "unknown",
    "none",
    "n/a",
    "na",
    "test",
    "your city",
    "my city",
    "l0c4t0r",
    "town, l0c4t0r",
    "default",
    "home",
})


def locator_to_latlon(locator: str) -> tuple[float, float] | None:
    if not locator:
        return None
    loc = locator.strip().upper()
    if len(loc) not in (4, 6, 8) or not _LOCATOR_RE.match(loc):
        return None

    lon = -180.0 + (ord(loc[0]) - ord("A")) * 20.0 + int(loc[2]) * 2.0
    lat = -90.0 + (ord(loc[1]) - ord("A")) * 10.0 + int(loc[3]) * 1.0
    lon_step = 2.0
    lat_step = 1.0

    if len(loc) >= 6:
        lon += (ord(loc[4]) - ord("A")) * (2.0 / 24.0)
        lat += (ord(loc[5]) - ord("A")) * (1.0 / 24.0)
        lon_step = 2.0 / 24.0
        lat_step = 1.0 / 24.0

    if len(loc) == 8:
        lon += int(loc[6]) * (lon_step / 10.0)
        lat += int(loc[7]) * (lat_step / 10.0)
        lon_step /= 10.0
        lat_step /= 10.0

    return round(lat + lat_step / 2.0, 6), round(lon + lon_step / 2.0, 6)


def latlon_to_locator(lat: float, lon: float, precision: int = 6) -> str:
    if precision not in (4, 6, 8):
        raise ValueError("precision must be 4, 6, or 8")

    adj_lat = max(-89.999999, min(89.999999, float(lat))) + 90.0
    adj_lon = ((float(lon) + 180.0) % 360.0)
    if adj_lon >= 360.0:
        adj_lon = 359.999999

    field_lon = int(adj_lon // 20.0)
    field_lat = int(adj_lat // 10.0)
    adj_lon -= field_lon * 20.0
    adj_lat -= field_lat * 10.0

    square_lon = int(adj_lon // 2.0)
    square_lat = int(adj_lat // 1.0)
    adj_lon -= square_lon * 2.0
    adj_lat -= square_lat * 1.0

    out = f"{chr(ord('A') + field_lon)}{chr(ord('A') + field_lat)}{square_lon}{square_lat}"
    if precision == 4:
        return out

    sub_lon_size = 2.0 / 24.0
    sub_lat_size = 1.0 / 24.0
    sub_lon = min(23, int(adj_lon // sub_lon_size))
    sub_lat = min(23, int(adj_lat // sub_lat_size))
    adj_lon -= sub_lon * sub_lon_size
    adj_lat -= sub_lat * sub_lat_size

    out += f"{chr(ord('A') + sub_lon)}{chr(ord('A') + sub_lat)}"
    if precision == 6:
        return out

    ext_lon = min(9, int(adj_lon // (sub_lon_size / 10.0)))
    ext_lat = min(9, int(adj_lat // (sub_lat_size / 10.0)))
    return f"{out}{ext_lon}{ext_lat}"


_TRAIL_LOC_RE = re.compile(r"[\s,;/-]+\b([A-Ra-r]{2}[0-9]{2}[A-Xa-x]{2}(?:[0-9]{2})?)\b\s*$")


def clean_placeholder_city(city: str | None) -> str | None:
    if not city:
        return None
    text = city.strip()
    low = text.lower()
    if low in _PLACEHOLDER_CITIES or "l0c4" in low or "loc4t0r" in low:
        return None
    # Si es solo un Maidenhead locator (ej. "In80Dj") no lo mostramos como ciudad
    if len(text) in (4, 6, 8) and _LOCATOR_RE.match(text.upper()):
        return None
    return text.title() if text.isupper() and len(text) > 3 else text


def extract_locator_and_clean_city(city: str | None) -> tuple[str | None, str | None]:
    if not city:
        return None, None
    text = city.strip()
    match = _TRAIL_LOC_RE.search(text)
    if match:
        loc = match.group(1).upper()
        cleaned = text[: match.start()].strip(" ,;/-")
        return loc, clean_placeholder_city(cleaned)
    return None, clean_placeholder_city(text)
