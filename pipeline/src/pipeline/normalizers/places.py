"""Reverse geocoder offline basado en GeoNames (CC-BY-4.0).

Convierte coordenadas (lat, lon) en nombres estandarizados tipo 'Cullera, Valencia'
usando cities5000.zip + admin2Codes.txt + admin1CodesASCII.txt cacheados localmente.
Sin límites de API ni scraping.
"""

from __future__ import annotations

import io
import logging
import math
import re
import zipfile
from collections import defaultdict
from pathlib import Path

import httpx

logger = logging.getLogger("pipeline.places")

GEONAMES_CITIES_URL = "https://download.geonames.org/export/dump/cities5000.zip"
GEONAMES_ADMIN1_URL = "https://download.geonames.org/export/dump/admin1CodesASCII.txt"
GEONAMES_ADMIN2_URL = "https://download.geonames.org/export/dump/admin2Codes.txt"

_PREFIX_CLEAN_RE = re.compile(
    r"^(?:Provincia de |Province of |Província de |Département de |Département d'|Departamento de |Región de |Region of |Distrito de )",
    re.IGNORECASE,
)


def _clean_admin_name(raw: str) -> str:
    name = _PREFIX_CLEAN_RE.sub("", (raw or "").strip()).strip()
    return name


class GeoNamesPlacemap:
    """Índice espacial ligero (celdas 0.5°) para lookup instantáneo de municipio y provincia."""

    def __init__(self, cell_size: float = 0.5) -> None:
        self.cell_size = cell_size
        self._grid: dict[tuple[int, int], list[tuple[float, float, str, str, str]]] = defaultdict(list)
        self.count = 0

    def _cell(self, lat: float, lon: float) -> tuple[int, int]:
        return int(math.floor(lat / self.cell_size)), int(math.floor(lon / self.cell_size))

    def load_from_cache(self, cache_dir: Path, user_agent: str = "OpenRepeatersEU/0.1") -> bool:
        geo_dir = cache_dir / "geonames"
        geo_dir.mkdir(parents=True, exist_ok=True)
        cities_zip = geo_dir / "cities5000.zip"
        admin1_txt = geo_dir / "admin1CodesASCII.txt"
        admin2_txt = geo_dir / "admin2Codes.txt"

        try:
            self._ensure_file(GEONAMES_CITIES_URL, cities_zip, user_agent)
            self._ensure_file(GEONAMES_ADMIN1_URL, admin1_txt, user_agent)
            self._ensure_file(GEONAMES_ADMIN2_URL, admin2_txt, user_agent)
        except Exception as exc:
            logger.warning("No se pudo descargar GeoNames: %s", exc)
            return False

        admin1: dict[str, str] = {}
        for line in admin1_txt.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                admin1[parts[0]] = _clean_admin_name(parts[1])

        admin2: dict[str, str] = {}
        for line in admin2_txt.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                admin2[parts[0]] = _clean_admin_name(parts[1])

        loaded = 0
        with zipfile.ZipFile(io.BytesIO(cities_zip.read_bytes())) as zf:
            txt_name = next((n for n in zf.namelist() if n.endswith(".txt")), None)
            if not txt_name:
                return False
            with zf.open(txt_name) as fh:
                for raw_line in fh:
                    parts = raw_line.decode("utf-8", errors="replace").rstrip("\n").split("\t")
                    if len(parts) < 12:
                        continue
                    try:
                        lat = float(parts[4])
                        lon = float(parts[5])
                    except ValueError:
                        continue
                    # Filtrar a Europa ampliada para ahorrar memoria
                    if not (27.0 <= lat <= 72.0 and -32.0 <= lon <= 46.0):
                        continue
                    city = parts[1].strip()
                    cc = parts[8].strip().upper()
                    a1 = parts[10].strip()
                    a2 = parts[11].strip()
                    region = ""
                    if cc and a1 and a2:
                        region = admin2.get(f"{cc}.{a1}.{a2}", "")
                    if not region and cc and a1:
                        region = admin1.get(f"{cc}.{a1}", "")
                    self._grid[self._cell(lat, lon)].append((lat, lon, city, region, cc))
                    loaded += 1

        self.count = loaded
        logger.info("GeoNames cargado: %d municipios europeos", loaded)
        return loaded > 0

    def _ensure_file(self, url: str, dest: Path, user_agent: str) -> None:
        if dest.exists() and dest.stat().st_size > 1000:
            return
        with httpx.Client(timeout=60.0, follow_redirects=True, headers={"User-Agent": user_agent}) as client:
            resp = client.get(url)
            resp.raise_for_status()
            tmp = dest.with_suffix(dest.suffix + ".tmp")
            tmp.write_bytes(resp.content)
            tmp.replace(dest)

    def lookup(self, lat: float, lon: float, max_km: float = 35.0) -> tuple[str | None, str | None]:
        """Devuelve (display_city, region), ej. ('Cullera, Valencia', 'Valencia')."""
        cx, cy = self._cell(lat, lon)
        cos_lat = max(0.1, math.cos(math.radians(lat)))
        best_dist2 = max_km * max_km
        best_city: str | None = None
        best_region: str | None = None

        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for clat, clon, city, region, _cc in self._grid.get((cx + dx, cy + dy), ()):
                    dlat = (clat - lat) * 111.045
                    dlon = (clon - lon) * 111.045 * cos_lat
                    d2 = dlat * dlat + dlon * dlon
                    if d2 < best_dist2:
                        best_dist2 = d2
                        best_city = city
                        best_region = region or None

        if not best_city:
            return None, None
        if best_region and best_region.lower() != best_city.lower():
            return f"{best_city}, {best_region}", best_region
        return best_city, best_region
