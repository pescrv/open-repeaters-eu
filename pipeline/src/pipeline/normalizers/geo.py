"""Cálculos geográficos: Haversine, rumbo/acimut inicial y ámbito europeo."""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088

# Ámbito europeo ampliado (incluye Canarias, Azores, Madeira, Islandia y Chipre)
EUROPE_LAT_MIN = 27.5
EUROPE_LAT_MAX = 71.5
EUROPE_LON_MIN = -31.5
EUROPE_LON_MAX = 45.0


def is_valid_coord(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        return False
    if lat == 0.0 and lon == 0.0:
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


def is_in_europe(lat: float, lon: float) -> bool:
    return (
        is_valid_coord(lat, lon)
        and EUROPE_LAT_MIN <= lat <= EUROPE_LAT_MAX
        and EUROPE_LON_MIN <= lon <= EUROPE_LON_MAX
    )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia ortodrómica exacta en kilómetros entre dos coordenadas WGS84."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Acimut/rumbo inicial en grados [0, 360) desde punto 1 hacia punto 2."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    y = math.sin(dlambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlambda)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def bounding_box(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    """Devuelve (lat_min, lat_max, lon_min, lon_max) para prefiltrado SQL."""
    lat_delta = radius_km / 111.045
    cos_lat = max(0.01, math.cos(math.radians(lat)))
    lon_delta = radius_km / (111.045 * cos_lat)
    return (
        max(-90.0, lat - lat_delta),
        min(90.0, lat + lat_delta),
        max(-180.0, lon - lon_delta),
        min(180.0, lon + lon_delta),
    )
