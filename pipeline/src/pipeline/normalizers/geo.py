"""Cálculos geográficos, validación de coordenadas placeholder y sobres por país."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088

# Ámbito europeo ampliado (incluye Canarias, Azores, Madeira, Islandia y Chipre)
EUROPE_LAT_MIN = 27.5
EUROPE_LAT_MAX = 71.5
EUROPE_LON_MIN = -31.5
EUROPE_LON_MAX = 45.0

# Sobres geográficos aproximados para detectar coordenadas erróneas/placeholder por país
COUNTRY_ENVELOPES: dict[str, list[tuple[float, float, float, float]]] = {
    "ES": [
        (35.0, 44.0, -10.0, 4.6),   # Península y Baleares
        (27.4, 29.6, -18.6, -13.0), # Islas Canarias
    ],
    "PT": [
        (36.7, 42.3, -9.8, -6.0),   # Continental
        (32.2, 33.3, -17.5, -16.0), # Madeira
        (36.8, 39.9, -31.5, -24.5), # Azores
    ],
    "FR": [
        (41.2, 51.3, -5.5, 9.8),    # Francia metropolitana + Córcega
    ],
    "GB": [(49.7, 61.0, -8.8, 2.2)],
    "IE": [(51.2, 55.6, -10.8, -5.8)],
    "DE": [(47.1, 55.2, 5.7, 15.2)],
    "IT": [(35.3, 47.2, 6.5, 18.8)],
    "AT": [(46.2, 49.1, 9.4, 17.3)],
    "CH": [(45.7, 47.9, 5.8, 10.6)],
    "BE": [(49.4, 51.6, 2.4, 6.5)],
    "NL": [(50.6, 53.7, 3.2, 7.4)],
}


def is_placeholder_coord(lat: float, lon: float, *, strict_zero_axis: bool = False) -> bool:
    """Detecta coordenadas ficticias habituales de Pi-Star / MMDVMHost / formularios vacíos."""
    # (0, 0) Null Island
    if abs(lat) < 0.001 and abs(lon) < 0.001:
        return True
    # (50.0, -3.0) IO80MA — default de Pi-Star / MMDVMHost
    if abs(lat - 50.0) < 0.005 and abs(lon - (-3.0)) < 0.005:
        return True
    # (53.0, -3.0) IO83MA — otro default frecuente
    if abs(lat - 53.0) < 0.005 and abs(lon - (-3.0)) < 0.005:
        return True
    # En fuentes DMR/hotspots, lat=0.0 o lon=0.0 exacto suele ser campo sin rellenar (ej. Beijing -> 39.55, 0.0)
    if strict_zero_axis and (abs(lat) < 0.0001 or abs(lon) < 0.0001):
        return True
    return False


def is_valid_coord(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        return False
    if is_placeholder_coord(lat, lon):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


def is_in_europe(lat: float, lon: float) -> bool:
    return (
        is_valid_coord(lat, lon)
        and EUROPE_LAT_MIN <= lat <= EUROPE_LAT_MAX
        and EUROPE_LON_MIN <= lon <= EUROPE_LON_MAX
    )


def coord_matches_country(country_code: str, lat: float, lon: float) -> bool:
    """Comprueba que las coordenadas caen dentro del sobre geográfico del país (si está definido)."""
    envelopes = COUNTRY_ENVELOPES.get(country_code.upper())
    if not envelopes:
        return True
    return any(
        lat_min <= lat <= lat_max and lon_min <= lon <= lon_max
        for lat_min, lat_max, lon_min, lon_max in envelopes
    )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * Math_sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def Math_sin(x: float) -> float:
    return math.sin(x)


def bounding_box(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    lat_delta = radius_km / 111.045
    cos_lat = max(0.01, math.cos(math.radians(lat)))
    lon_delta = radius_km / (111.045 * cos_lat)
    return (
        max(-90.0, lat - lat_delta),
        min(90.0, lat + lat_delta),
        max(-180.0, lon - lon_delta),
        min(180.0, lon + lon_delta),
    )
