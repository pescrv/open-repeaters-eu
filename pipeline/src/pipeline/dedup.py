"""Deduplicación, fusión por prioridad de fuentes y generación de slugs estables."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from pipeline.connectors.base import NormalizedRecord
from pipeline.normalizers.modes import normalize_modes, pick_primary_mode

_SLUG_RE = re.compile(r"[^a-z0-9]+")

# Prioridad de fuentes para campos generales
SOURCE_PRIORITY: dict[str, int] = {
    "ure": -1,
    "hearham": 0,
    "brandmeister": 1,
    "echolink": 2,
    "anfr": 3,
    "oevsv": 4,
}

# Listados importados (ver connectors/listings.py) y, de ellos, los que se mantienen al día
LISTING_NAMES: frozenset[str] = frozenset({
    "ure", "radioid", "ea5yc", "ctcaib", "ea5urr",
    "ea1kn", "ea4t", "ea5pg", "ea4ffi", "ea7eer", "ure_pdf_2019", "ea4gax", "ea1aoc", "ea3fhp",
})
CURRENT_SOURCES: frozenset[str] = frozenset({"ure", "radioid", "ea5yc", "ctcaib", "ea5urr", "brandmeister"})

# Campos permitidos en la tabla overrides (whitelist estricta)
OVERRIDABLE_FIELDS: frozenset[str] = frozenset({
    "callsign",
    "country_code",
    "region",
    "city",
    "locator",
    "lat",
    "lon",
    "band",
    "rx_freq_mhz",
    "tx_freq_mhz",
    "offset_mhz",
    "duplex",
    "tone_mode",
    "ctcss_tx",
    "ctcss_rx",
    "dcs_code",
    "modes_json",
    "primary_mode",
    "dmr_id",
    "dmr_cc",
    "echolink_node",
    "echolink_type",
    "power_watts",
    "agl_m",
    "status",
    "notes",
    "restriction",
    "trustee_group",
    "is_active",
})


def make_dedup_key(rec: NormalizedRecord) -> str:
    """Clave de deduplicación agrupando por indicativo base y frecuencia redondeada a 1.25 kHz."""
    base = rec.base_callsign.upper().strip()
    if rec.rx_freq_mhz and rec.rx_freq_mhz > 0:
        rx_hz = rec.rx_freq_mhz * 1_000_000.0
        bucket_hz = int(round(rx_hz / 1250.0) * 1250)
        return f"{base}|{bucket_hz}"
    if rec.echolink_node is not None:
        return f"{base}|EL|{rec.echolink_node}"
    return f"{base}|LOC|{rec.locator}"


def make_slug(country_code: str, callsign: str, rx_freq_mhz: float, echolink_node: int | None, dedup_key: str) -> str:
    """Genera un slug determinista y legible para URLs SEO."""
    cc = _SLUG_RE.sub("", country_code.lower()) or "xx"
    cs = _SLUG_RE.sub("-", callsign.lower()).strip("-") or "rep"
    if rx_freq_mhz and rx_freq_mhz > 0:
        suffix = str(int(round(rx_freq_mhz * 1000.0)))
    elif echolink_node is not None:
        suffix = f"el{echolink_node}"
    else:
        suffix = hashlib.sha1(dedup_key.encode("utf-8")).hexdigest()[:6]
    return f"{cc}-{cs}-{suffix}"


def _pick_first_by_priority(
    records: list[NormalizedRecord],
    attr: str,
    priority: list[str],
) -> Any:
    by_src: dict[str, list[NormalizedRecord]] = {}
    for r in records:
        by_src.setdefault(r.source_name, []).append(r)

    for src in priority:
        for r in by_src.get(src, []):
            val = getattr(r, attr)
            if val is not None and val != "" and val != 0.0:
                return val

    for r in records:
        val = getattr(r, attr)
        if val is not None and val != "" and val != 0.0:
            return val
    return None


def merge_records(dedup_key: str, records: list[NormalizedRecord]) -> dict[str, Any]:
    """Fusiona múltiples NormalizedRecord del mismo repetidor respetando prioridad por campo."""
    if not records:
        raise ValueError("Cannot merge empty record list")

    ordered = sorted(records, key=lambda r: SOURCE_PRIORITY.get(r.source_name, 99))
    primary = ordered[0]
    sources = sorted({r.source_name for r in ordered}, key=lambda s: SOURCE_PRIORITY.get(s, 99))

    # Fusión de modos
    raw_modes: list[str] = []
    for r in ordered:
        raw_modes.extend(r.modes)
    modes = normalize_modes(raw_modes) or ["FM"]
    primary_mode = pick_primary_mode(modes)

    # Prioridades específicas por campo
    fm_prio = ["ure", "hearham", "brandmeister", "echolink", "anfr", "oevsv"]
    dmr_prio = ["brandmeister", "hearham", "anfr", "oevsv"]
    el_prio = ["echolink", "hearham"]
    geo_prio = ["ure", "hearham", "brandmeister", "anfr", "oevsv", "echolink"]

    lat = _pick_first_by_priority(ordered, "lat", geo_prio) or primary.lat
    lon = _pick_first_by_priority(ordered, "lon", geo_prio) or primary.lon
    locator = _pick_first_by_priority(ordered, "locator", geo_prio) or primary.locator
    city = _pick_first_by_priority(ordered, "city", geo_prio)
    region = _pick_first_by_priority(ordered, "region", geo_prio)
    country_code = _pick_first_by_priority(ordered, "country_code", dmr_prio) or primary.country_code

    rx_freq_mhz = _pick_first_by_priority(ordered, "rx_freq_mhz", fm_prio) or 0.0
    tx_freq_mhz = _pick_first_by_priority(ordered, "tx_freq_mhz", fm_prio)
    offset_mhz = _pick_first_by_priority(ordered, "offset_mhz", fm_prio)
    duplex = _pick_first_by_priority(ordered, "duplex", fm_prio) or ""
    if offset_mhz is None:
        offset_mhz = 0.0

    ctcss_tx = _pick_first_by_priority(ordered, "ctcss_tx", fm_prio)
    ctcss_rx = _pick_first_by_priority(ordered, "ctcss_rx", fm_prio)
    dcs_code = _pick_first_by_priority(ordered, "dcs_code", fm_prio)
    tone_mode = _pick_first_by_priority(ordered, "tone_mode", fm_prio) or ""

    dmr_id = _pick_first_by_priority(ordered, "dmr_id", dmr_prio)
    dmr_cc = _pick_first_by_priority(ordered, "dmr_cc", dmr_prio)
    if dmr_cc is None:
        # colorcode 0 is valid! Check explicitly
        for src in dmr_prio:
            for r in ordered:
                if r.source_name == src and r.dmr_cc is not None:
                    dmr_cc = r.dmr_cc
                    break
            if dmr_cc is not None:
                break

    echolink_node = _pick_first_by_priority(ordered, "echolink_node", el_prio)
    echolink_type = _pick_first_by_priority(ordered, "echolink_type", el_prio)

    power_watts = _pick_first_by_priority(ordered, "power_watts", dmr_prio)
    agl_m = _pick_first_by_priority(ordered, "agl_m", dmr_prio)

    notes = _pick_first_by_priority(ordered, "notes", fm_prio)
    restriction = _pick_first_by_priority(ordered, "restriction", fm_prio)
    trustee_group = _pick_first_by_priority(ordered, "trustee_group", fm_prio)

    # Estado: activo si al menos una fuente lo reporta activo
    statuses = [r.status for r in ordered]
    status = next((s for s in ("active", "inactive") if s in statuses), statuses[0] if statuses else "active")

    # Última vez visto: máximo timestamp ISO
    last_seens = [r.last_seen_at for r in ordered if r.last_seen_at]
    last_seen_at = max(last_seens) if last_seens else None

    # Por confirmar: solo listados antiguos o secundarios y nadie lo declara activo.
    # Se conserva en la base, pero no sale en la app, los bundles ni CHIRP.
    pending = (
        bool(LISTING_NAMES.intersection(sources))
        and not CURRENT_SOURCES.intersection(sources)
        and status != "active"
    )
    if pending:
        status = "unverified"

    # Solo repetidores: fuera símplex y enlaces -L (suelen ser estaciones particulares en domicilios).
    node = abs(float(offset_mhz)) < 0.001 or echolink_type == "L"

    # La app es para walkies FM de doble banda (Baofeng): solo FM en 2 m y 70 cm.
    unusable = "FM" not in modes or not (136 <= float(rx_freq_mhz) <= 174 or 400 <= float(rx_freq_mhz) <= 520)

    # Hotspots personales: solo BrandMeister y con ID de usuario (7+ cifras), símplex o 2 W o menos.
    # Pueden estar en domicilios, así que no se publican.
    hotspot = sources == ["brandmeister"] and (
        (dmr_id is not None and int(dmr_id) > 999_999)
        or abs(float(offset_mhz)) < 0.001
        # ED = licencia de estación desatendida en España: poca potencia no la convierte en hotspot
        or (power_watts is not None and float(power_watts) <= 2.0 and not records[0].base_callsign.startswith("ED"))
    )

    callsign = primary.callsign
    base_callsign = primary.base_callsign
    slug = make_slug(country_code, callsign, rx_freq_mhz, echolink_node, dedup_key)

    return {
        "slug": slug,
        "dedup_key": dedup_key,
        "callsign": callsign,
        "base_callsign": base_callsign,
        "country_code": country_code,
        "region": region,
        "city": city,
        "locator": locator,
        "lat": round(float(lat), 6),
        "lon": round(float(lon), 6),
        "band": primary.band if rx_freq_mhz == primary.rx_freq_mhz else _band_fallback(ordered, rx_freq_mhz),
        "rx_freq_mhz": round(float(rx_freq_mhz), 6),
        "tx_freq_mhz": round(float(tx_freq_mhz), 6) if tx_freq_mhz is not None else None,
        "offset_mhz": round(float(offset_mhz), 6),
        "duplex": duplex,
        "tone_mode": tone_mode,
        "ctcss_tx": float(ctcss_tx) if ctcss_tx is not None else None,
        "ctcss_rx": float(ctcss_rx) if ctcss_rx is not None else None,
        "dcs_code": str(dcs_code) if dcs_code else None,
        "modes_json": json.dumps(modes, ensure_ascii=False, separators=(",", ":")),
        "primary_mode": primary_mode,
        "dmr_id": int(dmr_id) if dmr_id is not None else None,
        "dmr_cc": int(dmr_cc) if dmr_cc is not None else None,
        "echolink_node": int(echolink_node) if echolink_node is not None else None,
        "echolink_type": echolink_type,
        "power_watts": float(power_watts) if power_watts is not None else None,
        "agl_m": float(agl_m) if agl_m is not None else None,
        "status": status,
        "notes": notes,
        "restriction": restriction,
        "trustee_group": trustee_group,
        "sources_json": json.dumps(sources, ensure_ascii=False, separators=(",", ":")),
        "primary_source": sources[0],
        "last_seen_at": last_seen_at,
        "is_active": 0 if pending or hotspot or node or unusable else 1,
    }


def _band_fallback(ordered: list[NormalizedRecord], rx_freq_mhz: float) -> str:
    for r in ordered:
        if r.rx_freq_mhz == rx_freq_mhz and r.band != "other":
            return r.band
    return ordered[0].band
