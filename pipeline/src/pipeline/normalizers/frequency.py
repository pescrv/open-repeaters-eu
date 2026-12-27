"""Normalización de frecuencias, bandas, duplex y subtonos."""

from __future__ import annotations

import re

_FLOAT_RE = re.compile(r"(\d+(?:\.\d+)?)")


def freq_to_band(freq_mhz: float | None) -> str:
    if not freq_mhz or freq_mhz <= 0:
        return "other"
    if 28.0 <= freq_mhz <= 29.7:
        return "10m"
    if 50.0 <= freq_mhz <= 54.0:
        return "6m"
    if 144.0 <= freq_mhz <= 148.0:
        return "2m"
    if 420.0 <= freq_mhz <= 450.0:
        return "70cm"
    if 1240.0 <= freq_mhz <= 1300.0:
        return "23cm"
    if 2300.0 <= freq_mhz <= 2450.0:
        return "13cm"
    return "other"


def compute_duplex_and_offset(
    rx_freq_mhz: float,
    tx_freq_mhz: float | None,
) -> tuple[float | None, str]:
    """Calcula (offset_mhz, duplex) desde el punto de vista del usuario."""
    if not rx_freq_mhz or rx_freq_mhz <= 0 or not tx_freq_mhz or tx_freq_mhz <= 0:
        return 0.0, ""
    diff = round(tx_freq_mhz - rx_freq_mhz, 6)
    if abs(diff) < 0.0005:
        return 0.0, ""
    if abs(diff) > 20.0:
        return diff, "split"
    return diff, ("+" if diff > 0 else "-")


def parse_tone(raw: str | float | int | None) -> tuple[float | None, str | None]:
    """Parsea una cadena de tono de HearHam/otros en (ctcss_hz, dcs_code)."""
    if raw is None:
        return None, None
    text = str(raw).strip().upper()
    if not text or text in ("NONE", "NO", "CSQ", "OFF", "0", "0.0", "UNKNOWN"):
        return None, None
    if text.startswith("D") or text.startswith("DCS") or text.startswith("DTCS"):
        digits = re.sub(r"\D", "", text)
        if digits:
            return None, digits.zfill(3)[:3]
        return None, None
    match = _FLOAT_RE.search(text)
    if not match:
        return None, None
    val = float(match.group(1))
    if 60.0 <= val <= 260.0:
        return round(val, 1), None
    return None, None


def compute_tone_mode(
    ctcss_tx: float | None,
    ctcss_rx: float | None,
    dcs_code: str | None,
) -> str:
    if dcs_code:
        return "DTCS"
    # Nunca se infiere TSQL: que la fuente dé tono de recepción no garantiza que se emita
    if ctcss_tx:
        return "Tone"
    return ""


def parse_power_watts(raw: str | float | int | None) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else None
    text = str(raw).strip().lower()
    if not text or text in ("unknown", "n/a", "none", "0"):
        return None
    match = _FLOAT_RE.search(text)
    if not match:
        return None
    val = float(match.group(1))
    return val if 0 < val <= 2000 else None
