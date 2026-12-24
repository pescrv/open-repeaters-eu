"""Clasificación de país por prioridad: DMR MCC > prefijo ITU (EU y no-EU) > bbox aproximado."""

from __future__ import annotations

import re

# MCC DMR europeos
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

EUROPEAN_CODES: frozenset[str] = frozenset(DMR_MCC_TO_COUNTRY.values()) | frozenset({"XX"})

# MCC DMR claramente NO europeos (para evitar falsos positivos por coordenadas placeholder)
NON_EU_DMR_MCCS: dict[str, str] = {
    "302": "CA",
    "310": "US", "311": "US", "312": "US", "313": "US", "314": "US", "315": "US", "316": "US",
    "334": "MX",
    "404": "IN", "405": "IN",
    "440": "JP", "441": "JP",
    "450": "KR",
    "454": "HK",
    "460": "CN",
    "466": "TW",
    "505": "AU",
    "510": "ID",
    "515": "PH",
    "520": "TH",
    "530": "NZ",
    "722": "AR",
    "724": "BR",
    "730": "CL",
    "732": "CO",
}

# Prefijos ITU NO europeos frecuentes en feeds globales (evita que BI1*/BG1*/KD9* entren en ES/FR)
_NON_EU_PREFIX_RULES: list[tuple[str, str]] = [
    ("BI", "CN"), ("BG", "CN"), ("BH", "CN"), ("BD", "CN"), ("BA", "CN"), ("BR", "CN"), ("BT", "CN"), ("BV", "CN"), ("BX", "CN"),
    ("VR2", "HK"),
    ("JA", "JP"), ("JB", "JP"), ("JC", "JP"), ("JD", "JP"), ("JE", "JP"), ("JF", "JP"), ("JG", "JP"), ("JH", "JP"),
    ("JI", "JP"), ("JJ", "JP"), ("JK", "JP"), ("JL", "JP"), ("JM", "JP"), ("JN", "JP"), ("JO", "JP"), ("JP", "JP"),
    ("JQ", "JP"), ("JR", "JP"), ("JS", "JP"),
    ("VE", "CA"), ("VA", "CA"), ("VY", "CA"),
    ("VK", "AU"),
    ("ZL", "NZ"),
    ("PY", "BR"), ("PU", "BR"),
    ("HL", "KR"), ("DS", "KR"),
    ("VU", "IN"),
    ("HS", "TH"),
    ("DU", "PH"),
    ("YB", "ID"), ("YC", "ID"), ("YD", "ID"), ("YE", "ID"),
    ("KD", "US"), ("KE", "US"), ("KF", "US"), ("KG", "US"), ("KI", "US"), ("KJ", "US"), ("KK", "US"),
    ("KM", "US"), ("KN", "US"), ("KO", "US"), ("KP", "US"), ("KR", "US"), ("KS", "US"), ("KT", "US"),
    ("KU", "US"), ("KV", "US"), ("KW", "US"), ("KX", "US"), ("KY", "US"), ("KZ", "US"),
    ("KC", "US"), ("KB", "US"), ("KA", "US"),
    ("WA", "US"), ("WB", "US"), ("WC", "US"), ("WD", "US"), ("WE", "US"), ("WF", "US"), ("WG", "US"),
    ("WH", "US"), ("WI", "US"), ("WJ", "US"), ("WK", "US"), ("WL", "US"), ("WM", "US"), ("WN", "US"),
    ("WO", "US"), ("WP", "US"), ("WQ", "US"), ("WR", "US"), ("WS", "US"), ("WT", "US"), ("WU", "US"),
    ("WV", "US"), ("WW", "US"), ("WX", "US"), ("WY", "US"), ("WZ", "US"),
    ("N0", "US"), ("N1", "US"), ("N2", "US"), ("N3", "US"), ("N4", "US"), ("N5", "US"), ("N6", "US"), ("N7", "US"), ("N8", "US"), ("N9", "US"),
    ("K0", "US"), ("K1", "US"), ("K2", "US"), ("K3", "US"), ("K4", "US"), ("K5", "US"), ("K6", "US"), ("K7", "US"), ("K8", "US"), ("K9", "US"),
    ("W0", "US"), ("W1", "US"), ("W2", "US"), ("W3", "US"), ("W4", "US"), ("W5", "US"), ("W6", "US"), ("W7", "US"), ("W8", "US"), ("W9", "US"),
    ("AA", "US"), ("AB", "US"), ("AC", "US"), ("AD", "US"), ("AE", "US"), ("AF", "US"), ("AG", "US"), ("AI", "US"), ("AJ", "US"), ("AK", "US"), ("AL", "US"),
    ("XE", "MX"), ("XF", "MX"),
]

# Prefijos ITU europeos
_EU_PREFIX_RULES: list[tuple[str, str]] = [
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

_ALL_PREFIX_RULES = sorted(_NON_EU_PREFIX_RULES + _EU_PREFIX_RULES, key=lambda pair: -len(pair[0]))

_SUFFIX_RE = re.compile(r"[-/](R|L|P|M|B|T)$", re.IGNORECASE)

# Palabras clave de ciudades claramente no europeas (para filtrar registros con coordenadas falsas)
NON_EU_CITY_KEYWORDS = (
    "beijing", "pekin", "shanghai", "shenzhen", "guangzhou", "chengdu", "wuhan", "hangzhou",
    "tianjin", "nanjing", "chongqing", "suzhou", "xian", "china",
    "illinois", "california", "texas", "florida", "ohio", "new york", "michigan", "virginia",
    "tokyo", "osaka", "yokohama", "sydney", "melbourne", "toronto", "vancouver",
)


def normalize_base_callsign(callsign: str) -> str:
    cs = (callsign or "").strip().upper()
    cs = _SUFFIX_RE.sub("", cs)
    return cs.strip()


def is_european_country(cc: str) -> bool:
    return cc.upper() in EUROPEAN_CODES


def has_non_eu_city_keyword(city: str | None) -> bool:
    if not city:
        return False
    low = city.lower()
    return any(kw in low for kw in NON_EU_CITY_KEYWORDS)


def classify_country(
    callsign: str | None,
    lat: float | None = None,
    lon: float | None = None,
    dmr_id: int | None = None,
) -> str:
    # 1. DMR MCC (europeos y no europeos)
    if dmr_id and dmr_id >= 200000:
        mcc = str(dmr_id)[:3]
        if mcc in DMR_MCC_TO_COUNTRY:
            return DMR_MCC_TO_COUNTRY[mcc]
        if mcc in NON_EU_DMR_MCCS:
            return NON_EU_DMR_MCCS[mcc]

    # 2. Prefijo ITU (más largo primero; detecta CN, US, CA, JP, etc.)
    base = normalize_base_callsign(callsign or "")
    if base:
        for prefix, cc in _ALL_PREFIX_RULES:
            if base.startswith(prefix):
                return cc

    # 3. Fallback bbox europeo solo si el indicativo no fue reconocido
    if lat is not None and lon is not None:
        if 27.5 <= lat <= 29.5 and -18.5 <= lon <= -13.0:
            return "ES"
        if 36.0 <= lat <= 43.8 and -9.6 <= lon <= 3.5:
            return "PT" if lon < -6.3 and 36.9 <= lat <= 42.2 else "ES"
        if 42.3 <= lat <= 51.2 and -5.0 <= lon <= 8.3:
            return "FR"
    return "XX"
