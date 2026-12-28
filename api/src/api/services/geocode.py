"""Geocodificación directa local (coordenadas, locator Maidenhead, GeoNames EU y lugares de la BD)."""

from __future__ import annotations

import io
import re
import sqlite3
import threading
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LOCATOR_RE = re.compile(r"^[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?$")
_COORDS_RE = re.compile(
    r"^\s*([+-]?\d{1,2}(?:[.,]\d+)?)\s*([NS])?\s*[,;\s]\s*([+-]?\d{1,3}(?:[.,]\d+)?)\s*([EW])?\s*$",
    re.IGNORECASE,
)
_PREFIX_CLEAN_RE = re.compile(
    r"^(?:Provincia de |Province of |Província de |Département de |Département d'|Departamento de |Región de |Region of |Distrito de )",
    re.IGNORECASE,
)


def fold_text(value: str) -> str:
    """Normaliza texto a minúsculas sin tildes ni espacios redundantes."""
    nfd = unicodedata.normalize("NFD", (value or "").strip())
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", stripped).lower().strip()


def parse_coordinates(query: str) -> tuple[float, float] | None:
    """Parsea '40.4168, -3.7038', '40.4168 -3.7038', '40.41N 3.70W'."""
    m = _COORDS_RE.match(query or "")
    if not m:
        return None
    lat_s, ns, lon_s, ew = m.groups()
    try:
        lat = float(lat_s.replace(",", "."))
        lon = float(lon_s.replace(",", "."))
    except ValueError:
        return None
    if ns:
        lat = -abs(lat) if ns.upper() == "S" else abs(lat)
    if ew:
        lon = -abs(lon) if ew.upper() == "W" else abs(lon)
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return round(lat, 6), round(lon, 6)


def locator_to_latlon(locator: str) -> tuple[float, float] | None:
    """Convierte locator Maidenhead de 4, 6 u 8 caracteres a (lat, lon) del centro."""
    loc = (locator or "").strip().upper()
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


@dataclass(frozen=True)
class _CityEntry:
    name: str
    folded_name: str
    folded_alts: tuple[str, ...]
    region: str
    country_code: str
    lat: float
    lon: float
    population: int

    def label(self) -> str:
        parts = [self.name]
        if self.region and fold_text(self.region) != self.folded_name:
            parts.append(self.region)
        base = ", ".join(parts)
        return f"{base} ({self.country_code})" if self.country_code else base


class ForwardGeocoder:
    """Índice ligero en memoria de ciudades europeas GeoNames (carga perezosa)."""

    def __init__(self, raw_cache_dir: Path) -> None:
        self._raw_cache_dir = raw_cache_dir
        self._loaded = False
        self._lock = threading.Lock()
        self._cities: list[_CityEntry] = []

    def _ensure_loaded(self) -> None:
        if self._loaded:
            return
        with self._lock:
            if self._loaded:
                return
            self._load_geonames()
            self._loaded = True

    def _load_geonames(self) -> None:
        geo_dir = self._raw_cache_dir / "geonames"
        cities_zip = geo_dir / "cities5000.zip"
        if not cities_zip.exists():
            return

        admin1: dict[str, str] = {}
        admin1_txt = geo_dir / "admin1CodesASCII.txt"
        if admin1_txt.exists():
            for line in admin1_txt.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split("\t")
                if len(parts) >= 2:
                    admin1[parts[0]] = _PREFIX_CLEAN_RE.sub("", parts[1].strip()).strip()

        admin2: dict[str, str] = {}
        admin2_txt = geo_dir / "admin2Codes.txt"
        if admin2_txt.exists():
            for line in admin2_txt.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split("\t")
                if len(parts) >= 2:
                    admin2[parts[0]] = _PREFIX_CLEAN_RE.sub("", parts[1].strip()).strip()

        entries: list[_CityEntry] = []
        try:
            with zipfile.ZipFile(cities_zip) as zf:
                txt_name = next((n for n in zf.namelist() if n.endswith(".txt")), None)
                if not txt_name:
                    return
                with zf.open(txt_name) as fh:
                    for line in io.TextIOWrapper(fh, encoding="utf-8", errors="replace"):
                        parts = line.rstrip("\n").split("\t")
                        if len(parts) < 15:
                            continue
                        try:
                            lat = float(parts[4])
                            lon = float(parts[5])
                        except ValueError:
                            continue
                        # Europa + Canarias + Azores + Madeira + Islandia
                        if not (27.0 <= lat <= 72.0 and -32.0 <= lon <= 46.0):
                            continue
                        name = parts[1].strip()
                        ascii_name = parts[2].strip()
                        alt_raw = parts[3]
                        cc = parts[8].strip().upper()
                        a1_key = f"{cc}.{parts[10].strip()}"
                        a2_key = f"{a1_key}.{parts[11].strip()}"
                        region = admin2.get(a2_key) or admin1.get(a1_key) or ""
                        try:
                            pop = int(parts[14] or "0")
                        except ValueError:
                            pop = 0

                        folded_name = fold_text(name)
                        alts: set[str] = set()
                        if ascii_name:
                            fa = fold_text(ascii_name)
                            if fa and fa != folded_name:
                                alts.add(fa)
                        if alt_raw:
                            for alt in alt_raw.split(","):
                                fa = fold_text(alt)
                                if fa and len(fa) >= 2 and fa != folded_name:
                                    alts.add(fa)
                        entries.append(
                            _CityEntry(
                                name=name,
                                folded_name=folded_name,
                                folded_alts=tuple(alts),
                                region=region,
                                country_code=cc,
                                lat=round(lat, 5),
                                lon=round(lon, 5),
                                population=pop,
                            )
                        )
        except Exception:
            return

        # Ordenar por población descendente una sola vez para priorizar capitales/ciudades grandes
        entries.sort(key=lambda e: e.population, reverse=True)
        self._cities = entries

    def search(
        self,
        query: str,
        conn: sqlite3.Connection | None = None,
        country: str | None = None,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        raw = (query or "").strip()
        if not raw:
            return []

        # 1. Coordenadas directas
        coords = parse_coordinates(raw)
        if coords is not None:
            lat, lon = coords
            return [{
                "label": f"{lat:.4f}, {lon:.4f}",
                "name": f"{lat:.4f}, {lon:.4f}",
                "region": "",
                "country_code": "",
                "lat": lat,
                "lon": lon,
                "kind": "coordinates",
            }]

        # 2. Locator Maidenhead (4, 6 u 8 caracteres)
        loc_coords = locator_to_latlon(raw)
        if loc_coords is not None:
            lat, lon = loc_coords
            loc_up = raw.upper()
            return [{
                "label": f"Locator {loc_up} ({lat:.3f}, {lon:.3f})",
                "name": loc_up,
                "region": "",
                "country_code": "",
                "lat": lat,
                "lon": lon,
                "kind": "locator",
            }]

        q = fold_text(raw)
        if len(q) < 2:
            return []

        cc_filter = country.strip().upper() if country else None
        self._ensure_loaded()

        # 3. GeoNames EU
        scored: list[tuple[int, int, _CityEntry]] = []
        for entry in self._cities:
            if cc_filter and entry.country_code != cc_filter:
                continue
            rank: int | None = None
            if entry.folded_name == q:
                rank = 0
            elif q in entry.folded_alts:
                rank = 1
            elif entry.folded_name.startswith(q):
                rank = 2
            elif any(a.startswith(q) for a in entry.folded_alts):
                rank = 3
            elif q in entry.folded_name:
                rank = 4
            elif entry.region and fold_text(entry.region).startswith(q):
                rank = 5
            if rank is not None:
                scored.append((rank, -entry.population, entry))

        scored.sort(key=lambda item: (item[0], item[1]))
        results: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()
        for _, _, entry in scored:
            dedup = (entry.folded_name, entry.country_code)
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)
            results.append({
                "label": entry.label(),
                "name": entry.name,
                "region": entry.region,
                "country_code": entry.country_code,
                "lat": entry.lat,
                "lon": entry.lon,
                "kind": "city",
            })
            if len(results) >= limit:
                return results

        # 4. Fallback/complemento desde lugares de la BD de repetidores (montes, pueblos pequeños o entorno de tests)
        if conn is not None and len(results) < limit:
            sql = """
                SELECT city, region, country_code, AVG(lat) AS lat, AVG(lon) AS lon, COUNT(*) AS cnt
                FROM repeaters
                WHERE is_active = 1 AND (city IS NOT NULL OR region IS NOT NULL)
            """
            params: list[Any] = []
            if cc_filter:
                sql += " AND country_code = ?"
                params.append(cc_filter)
            sql += " GROUP BY city, region, country_code ORDER BY cnt DESC"

            db_scored: list[tuple[int, int, dict[str, Any]]] = []
            for row in conn.execute(sql, params).fetchall():
                city = (row["city"] or "").strip()
                region = (row["region"] or "").strip()
                cc = (row["country_code"] or "").strip().upper()
                fc = fold_text(city)
                fr = fold_text(region)
                rank = None
                if fc == q or fr == q:
                    rank = 0
                elif fc.startswith(q) or fr.startswith(q):
                    rank = 1
                elif q in fc or q in fr:
                    rank = 2
                if rank is None:
                    continue
                name = city or region
                dedup = (fold_text(name.split(",")[0]), cc)
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)
                label = f"{name} ({cc})" if cc else name
                db_scored.append((
                    rank,
                    -int(row["cnt"]),
                    {
                        "label": label,
                        "name": name,
                        "region": region,
                        "country_code": cc,
                        "lat": round(float(row["lat"]), 5),
                        "lon": round(float(row["lon"]), 5),
                        "kind": "repeater_place",
                    },
                ))
            db_scored.sort(key=lambda item: (item[0], item[1]))
            for _, _, item in db_scored:
                results.append(item)
                if len(results) >= limit:
                    break

        return results
