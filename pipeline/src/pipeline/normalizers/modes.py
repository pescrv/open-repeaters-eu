"""Normalización estricta de modos de emisión (FM, DMR, D-STAR, C4FM, EchoLink, etc.)."""

from __future__ import annotations

import re

_SPLIT_RE = re.compile(r"[/,;|+]+")

_MODE_ALIASES: dict[str, str] = {
    "FM": "FM",
    "NFM": "FM",
    "FMN": "FM",
    "ANALOG": "FM",
    "ANALOGUE": "FM",
    "DMR": "DMR",
    "D-STAR": "D-STAR",
    "DSTAR": "D-STAR",
    "D STAR": "D-STAR",
    "YSF": "C4FM",
    "C4FM": "C4FM",
    "FUSION": "C4FM",
    "SYSTEM FUSION": "C4FM",
    "ECHOLINK": "EchoLink",
    "ECHO LINK": "EchoLink",
    "P25": "P25",
    "NXDN": "NXDN",
    "M17": "M17",
    "ATV": "ATV",
    "AX25": "AX25",
    "PACKET": "AX25",
    "ALLSTAR": "AllStar",
    "IRLP": "IRLP",
    "TETRA": "TETRA",
}

MODE_PRIORITY: dict[str, int] = {
    "FM": 0,
    "DMR": 1,
    "D-STAR": 2,
    "C4FM": 3,
    "EchoLink": 4,
    "P25": 5,
    "NXDN": 6,
    "M17": 7,
    "AllStar": 8,
    "IRLP": 9,
    "TETRA": 10,
    "AX25": 11,
    "ATV": 12,
}


def normalize_modes(raw_modes: str | list[str] | None) -> list[str]:
    if not raw_modes:
        return []
    tokens: list[str] = []
    if isinstance(raw_modes, str):
        parts = _SPLIT_RE.split(raw_modes)
    else:
        parts = []
        for item in raw_modes:
            if item:
                parts.extend(_SPLIT_RE.split(str(item)))

    seen: set[str] = set()
    for part in parts:
        cleaned = re.sub(r"\s+", " ", part.strip()).upper()
        if not cleaned:
            continue
        canonical = _MODE_ALIASES.get(cleaned)
        if canonical and canonical not in seen:
            seen.add(canonical)
            tokens.append(canonical)
    tokens.sort(key=lambda m: (MODE_PRIORITY.get(m, 99), m))
    return tokens


def pick_primary_mode(modes: list[str]) -> str:
    if not modes:
        return "FM"
    ordered = sorted(modes, key=lambda m: (MODE_PRIORITY.get(m, 99), m))
    return ordered[0]
