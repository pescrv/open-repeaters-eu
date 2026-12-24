"""Clasificación de país por prioridad: DMR MCC > prefijo ITU > bbox aproximado."""

from __future__ import annotations

import re

# MCC DMR (primeros 3 dígitos del ID de BrandMeister)
DMR_MCC_TO_COUNTRY: dict[str, str] = {
    "202": "GR",
    "204": "NL",
    "206": "BE",
    "208": "FR",
    "212": "MC",
    "213": "AD",
    "214": "ES",
    "216": "HU",
    "218": "BA",
    "219": "HR",
    "220": "RS",
    "222": "IT",
    "226": "RO",
    "228": "CH",
    "230": "CZ",
    "231": "SK",
    "232": "AT",
    "234": "GB",
    "235": "GB",
    "238": "DK",
    "240": "SE",
    "242": "NO",
    "244": "FI",
    "246": "LT",
    "247": "LV",
    "248": "EE",
    "255": "UA",
    "257": "BY",
    "259": "MD",
    "260": "PL",
    "262": "DE",
    "266": "GI",
    "268": "PT",
    "270": "LU",
    "272": "IE",
    "274": "IS",
    "276": "AL",
    "278": "MT",
    "280": "CY",
    "284": "BG",
    "286": "TR",
    "292": "SM",
    "293": "SI",
    "294": "MK",
    "295": "LI",
    "297": "ME",
}

# Prefijos ITU europeos ordenados de mayor a menor longitud en tiempo de consulta
_PREFIX_RULES: list[tuple[str, str]] = [
    ("C3", "AD"),
    ("3A", "MC"),
    ("ZB2", "GI"),
    ("SV", "GR"), ("SW", "GR"), ("SX", "GR"), ("SY", "GR"), ("SZ", "GR"),
    ("OE", "AT"),
    ("HB", "CH"), ("HE", "CH"),
    ("EA", "ES"), ("EB", "ES"), ("EC", "ES"), ("ED", "ES"),
    ("EE", "ES"), ("EF", "ES"), ("EG", "ES"), ("EH", "ES"),
    ("AM", "ES"), ("AN", "ES"), ("AO", "ES"),
    ("CT", "PT"), ("CQ", "PT"), ("CR", "PT"), ("CS", "PT"),
    ("TM", "FR"), ("TK", "FR"), ("TO", "FR"), ("TV", "FR"), ("TX", "FR"),
    ("DA", "DE"), ("DB", "DE"), ("DC", "DE"), ("DD", "DE"), ("DE", "DE"),
    ("DF", "DE"), ("DG", "DE"), ("DH", "DE"), ("DI", "DE"), ("DJ", "DE"),
    ("DK", "DE"), ("DL", "DE"), ("DM", "DE"), ("DN", "DE"), ("DO", "DE"),
    ("DP", "DE"), ("DQ", "DE"), ("DR", "DE"),
    ("ON", "BE"), ("OO", "BE"), ("OP", "BE"), ("OQ", "BE"), ("OR", "BE"), ("OS", "BE"), ("OT", "BE"),
    ("PA", "NL"), ("PB", "NL"), ("PC", "NL"), ("PD", "NL"), ("PE", "NL"), ("PF", "NL"), ("PG", "NL"), ("PH", "NL"), ("PI", "NL"),
    ("LX", "LU"),
    ("EI", "IE"), ("EJ", "IE"),
    ("2E", "GB"), ("2M", "GB"), ("2W", "GB"), ("2I", "GB"),
    ("GA", "GB"), ("GB", "GB"), ("GM", "GB"), ("GW", "GB"), ("GI", "GB"), ("GJ", "GB"), ("GD", "GB"), ("GU", "GB"),
    ("SP", "PL"), ("SQ", "PL"), ("SN", "PL"), ("SO", "PL"), ("3Z", "PL"), ("HF", "PL"),
    ("OK", "CZ"), ("OL", "CZ"),
    ("OM", "SK"),
    ("HA", "HU"), ("HG", "HU"),
    ("YO", "RO"), ("YP", "RO"), ("YQ", "RO"), ("YR", "RO"),
    ("LZ", "BG"),
    ("9A", "HR"),
    ("S5", "SI"),
    ("YU", "RS"), ("YT", "RS"),
    ("E7", "BA"),
    ("4O", "ME"),
    ("Z3", "MK"),
    ("ZA", "AL"),
    ("SA", "SE"), ("SB", "SE"), ("SC", "SE"), ("SD", "SE"), ("SE", "SE"), ("SF", "SE"), ("SG", "SE"), ("SH", "SE"), ("SI", "SE"), ("SJ", "SE"), ("SK", "SE"), ("SL", "SE"), ("SM", "SE"),
    ("LA", "NO"), ("LB", "NO"), ("LC", "NO"), ("LD", "NO"), ("LE", "NO"), ("LF", "NO"), ("LG", "NO"), ("LH", "NO"), ("LI", "NO"), ("LJ", "NO"), ("LK", "NO"), ("LL", "NO"), ("LM", "NO"), ("LN", "NO"),
    ("OF", "FI"), ("OG", "FI"), ("OH", "FI"), ("OI", "FI"),
    ("OU", "DK"), ("OV", "DK"), ("OW", "DK"), ("OZ", "DK"), ("5P", "DK"), ("5Q", "DK"),
    ("TF", "IS"),
    ("ES", "EE"),
    ("YL", "LV"),
    ("LY", "LT"),
    ("UR", "UA"), ("US", "UA"), ("UT", "UA"), ("UU", "UA"), ("UV", "UA"), ("UW", "UA"), ("UX", "UA"), ("UY", "UA"), ("UZ", "UA"), ("EM", "UA"), ("EN", "UA"), ("EO", "UA"),
    ("5B", "CY"),
    ("9H", "MT"),
    ("F", "FR"),
    ("I", "IT"),
    ("G", "GB"), ("M", "GB"),
]
_PREFIX_RULES.sort(key=lambda pair: -len(pair[0]))

_SUFFIX_RE = re.compile(r"[-/](R|L|P|M|B|T)$", re.IGNORECASE)


def normalize_base_callsign(callsign: str) -> str:
    """Devuelve el indicativo base en mayúsculas sin sufijos -R/-L/-P."""
    cs = (callsign or "").strip().upper()
    cs = _SUFFIX_RE.sub("", cs)
    return cs.strip()


def classify_country(
    callsign: str | None,
    lat: float | None = None,
    lon: float | None = None,
    dmr_id: int | None = None,
) -> str:
    if dmr_id and dmr_id >= 200000:
        mcc = str(dmr_id)[:3]
        if mcc in DMR_MCC_TO_COUNTRY:
            return DMR_MCC_TO_COUNTRY[mcc]

    base = normalize_base_callsign(callsign or "")
    if base:
        for prefix, cc in _PREFIX_RULES:
            if base.startswith(prefix):
                return cc

    # Fallback muy grueso solo para casos sin prefijo reconocible
    if lat is not None and lon is not None:
        if 27.5 <= lat <= 29.5 and -18.5 <= lon <= -13.0:
            return "ES"  # Canarias
        if 36.0 <= lat <= 43.8 and -9.6 <= lon <= 3.5:
            return "PT" if lon < -6.3 and 36.9 <= lat <= 42.2 else "ES"
        if 42.3 <= lat <= 51.2 and -5.0 <= lon <= 8.3:
            return "FR"
    return "XX"
