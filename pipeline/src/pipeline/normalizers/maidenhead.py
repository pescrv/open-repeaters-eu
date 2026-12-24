"""Conversor bidireccional Maidenhead Locator (4/6/8 caracteres) <-> (lat, lon)."""

from __future__ import annotations

import re

_LOCATOR_RE = re.compile(r"^[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?$")


def locator_to_latlon(locator: str) -> tuple[float, float] | None:
    """Convierte un locator Maidenhead de 4, 6 u 8 caracteres al centro de la cuadrícula."""
    if not locator:
        return None
    loc = locator.strip().upper()
    if len(loc) not in (4, 6, 8) or not _LOCATOR_RE.match(loc):
        return None

    lon = -180.0
    lat = -90.0

    # Field (2 chars: A-R)
    lon += (ord(loc[0]) - ord("A")) * 20.0
    lat += (ord(loc[1]) - ord("A")) * 10.0

    # Square (2 digits: 0-9)
    lon += int(loc[2]) * 2.0
    lat += int(loc[3]) * 1.0

    lon_step = 2.0
    lat_step = 1.0

    if len(loc) >= 6:
        # Subsquare (2 chars: A-X)
        lon += (ord(loc[4]) - ord("A")) * (2.0 / 24.0)
        lat += (ord(loc[5]) - ord("A")) * (1.0 / 24.0)
        lon_step = 2.0 / 24.0
        lat_step = 1.0 / 24.0

    if len(loc) == 8:
        # Extended square (2 digits: 0-9)
        lon += int(loc[6]) * (lon_step / 10.0)
        lat += int(loc[7]) * (lat_step / 10.0)
        lon_step /= 10.0
        lat_step /= 10.0

    return round(lat + lat_step / 2.0, 6), round(lon + lon_step / 2.0, 6)


def latlon_to_locator(lat: float, lon: float, precision: int = 6) -> str:
    """Convierte coordenadas (lat, lon) a Maidenhead Locator de 4, 6 u 8 caracteres."""
    if precision not in (4, 6, 8):
        raise ValueError("precision must be 4, 6, or 8")

    # Clamp lat and normalize lon into valid half-open interval to avoid index overflow at 180.0/90.0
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


def extract_locator_and_clean_city(city: str | None) -> tuple[str | None, str | None]:
    """Extrae un Maidenhead locator embebido en `city` (ej. 'BENIDORM, IM98WN') y limpia la ciudad."""
    if not city:
        return None, None
    text = city.strip()
    match = _TRAIL_LOC_RE.search(text)
    if match:
        loc = match.group(1).upper()
        cleaned = text[: match.start()].strip(" ,;/-")
        return loc, (cleaned.title() if cleaned.isupper() else cleaned) or None
    return None, (text.title() if text.isupper() and len(text) > 3 else text)
