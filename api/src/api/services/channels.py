"""Cálculo y búsqueda de canales de repetidor según el plan de bandas IARU Región 1."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

_CHANNEL_QUERY_RE = re.compile(
    r"^\s*(?:(RV|RU)\s*-?\s*(\d{2,3})|R\s*-?\s*(\d{1,3})(X)?)\s*$",
    re.IGNORECASE,
)

# Tolerancias en Hz / MHz
_GRID_STEP_HZ = 12_500
_GRID_TOL_HZ = 500
_OFFSET_TOL_MHZ = 0.002


@dataclass(frozen=True)
class IaruChannel:
    code: str            # p.ej. "RV48", "RU692"
    legacy: str | None   # p.ej. "R0", "R0X", "R70" o None
    label: str           # p.ej. "R0 · RV48", "RV46", "R70 · RU692", "RU640"


def compute_iaru_channel(
    rx_freq_mhz: float | None,
    offset_mhz: float | None,
    duplex: str | None,
    echolink_type: str | None = None,
) -> IaruChannel | None:
    """Devuelve el canal IARU R1 (RV/RU y R clásico) solo para repetidores en rejilla con offset estándar."""
    if rx_freq_mhz is None or offset_mhz is None:
        return None
    if str(duplex or "").strip() != "-":
        return None
    if str(echolink_type or "").strip().upper() == "L":
        return None

    rx = float(rx_freq_mhz)
    off = float(offset_mhz)
    if rx <= 0.0:
        return None

    rx_hz = round(rx * 1_000_000)

    # 2 m: 145.5750 – 145.7875 MHz, paso 12.5 kHz, offset estándar -600 kHz
    if 145_575_000 - _GRID_TOL_HZ <= rx_hz <= 145_787_500 + _GRID_TOL_HZ:
        if abs(off - (-0.6)) > _OFFSET_TOL_MHZ:
            return None
        delta = rx_hz - 145_000_000
        rv_num = round(delta / _GRID_STEP_HZ)
        if not (46 <= rv_num <= 63):
            return None
        if abs(delta - rv_num * _GRID_STEP_HZ) > _GRID_TOL_HZ:
            return None
        code = f"RV{rv_num}"
        legacy: str | None = None
        if 48 <= rv_num <= 63:
            idx = (rv_num - 48) // 2
            legacy = f"R{idx}" if rv_num % 2 == 0 else f"R{idx}X"
        label = f"{legacy} · {code}" if legacy else code
        return IaruChannel(code=code, legacy=legacy, label=label)

    # 70 cm: 438.0000 – 439.9875 MHz, paso 12.5 kHz, offset estándar -7.6 MHz
    if 438_000_000 - _GRID_TOL_HZ <= rx_hz <= 439_987_500 + _GRID_TOL_HZ:
        if abs(off - (-7.6)) > _OFFSET_TOL_MHZ:
            return None
        delta = rx_hz - 430_000_000
        ru_num = round(delta / _GRID_STEP_HZ)
        if not (640 <= ru_num <= 799):
            return None
        if abs(delta - ru_num * _GRID_STEP_HZ) > _GRID_TOL_HZ:
            return None
        code = f"RU{ru_num}"
        legacy = None
        if 692 <= ru_num <= 754 and ru_num % 2 == 0:
            legacy = f"R{70 + (ru_num - 692) // 2}"
        label = f"{legacy} · {code}" if legacy else code
        return IaruChannel(code=code, legacy=legacy, label=label)

    return None


def compute_channel_for_row(row: Mapping[str, Any]) -> IaruChannel | None:
    rx = row.get("rx_freq_mhz") if "rx_freq_mhz" in row else row.get("rx")
    off = row.get("offset_mhz") if "offset_mhz" in row else row.get("offset")
    return compute_iaru_channel(
        rx_freq_mhz=rx,
        offset_mhz=off,
        duplex=row.get("duplex"),
        echolink_type=row.get("echolink_type"),
    )


def parse_channel_query(query: str) -> tuple[float, float] | None:
    """Interpreta una búsqueda de canal IARU ('R0', 'R0X', 'RV48', 'RU692', 'R70'..) -> (rx_mhz, offset_mhz)."""
    if not query:
        return None
    m = _CHANNEL_QUERY_RE.match(query)
    if not m:
        return None
    prefix, num_str, r_num_str, x_flag = m.groups()
    if prefix:
        p = prefix.upper()
        n = int(num_str)
        if p == "RV" and 46 <= n <= 63:
            return round(145.0 + n * 0.0125, 6), -0.6
        if p == "RU" and 640 <= n <= 799:
            return round(430.0 + n * 0.0125, 6), -7.6
        return None

    r_num = int(r_num_str)
    if 0 <= r_num <= 7:
        rv = 48 + r_num * 2 + (1 if x_flag else 0)
        return round(145.0 + rv * 0.0125, 6), -0.6
    if not x_flag and 70 <= r_num <= 101:
        ru = 692 + (r_num - 70) * 2
        return round(430.0 + ru * 0.0125, 6), -7.6
    return None
