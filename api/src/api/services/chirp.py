"""Generador de CSV compatible con CHIRP (17 columnas) para CQ Repeaters."""

from __future__ import annotations

import csv
import io
import json
from typing import Iterable, Mapping, Any

from api.services.channels import compute_channel_for_row

CHIRP_COLUMNS = [
    "Location",
    "Name",
    "Frequency",
    "Duplex",
    "Offset",
    "Tone",
    "rToneFreq",
    "cToneFreq",
    "DtcsCode",
    "DtcsPolarity",
    "RxDtcsCode",
    "CrossMode",
    "Mode",
    "TStep",
    "Skip",
    "Power",
    "Comment",
]


DEFAULT_TX_POWER_W = 5.0

# Pasos de sintonía en Hz, por orden de preferencia: se usa el primero que contiene la frecuencia.
_TSTEPS_HZ = (12500, 5000, 6250)


def _modes(row: Mapping[str, Any]) -> list[str]:
    raw = row.get("modes_json") or "[]"
    return json.loads(raw) if isinstance(raw, str) else list(raw)


def is_echolink_simplex(row: Mapping[str, Any]) -> bool:
    """Nodo EchoLink sin desplazamiento: no es un repetidor y sus datos no están verificados."""
    if str(row.get("duplex") or ""):
        return False
    return row.get("echolink_node") is not None or "EchoLink" in _modes(row)


def is_exportable(
    row: Mapping[str, Any], *, include_digital: bool = False, include_echolink: bool = False
) -> bool:
    if float(row.get("rx_freq_mhz") or 0.0) <= 0 or row.get("status") == "inactive":
        return False
    modes = _modes(row)
    if not include_digital and modes and "FM" not in modes:
        return False
    return include_echolink or not is_echolink_simplex(row)


def tuning_step_khz(freq_mhz: float) -> float:
    hz = round(freq_mhz * 1_000_000)
    return next((step / 1000 for step in _TSTEPS_HZ if hz % step == 0), 5.0)


def render_chirp_csv(
    rows: Iterable[Mapping[str, Any]],
    *,
    include_digital: bool = False,
    include_echolink: bool = False,
    tx_power_w: float = DEFAULT_TX_POWER_W,
) -> str:
    """Renderiza el CSV. `tx_power_w` es la potencia del equipo del usuario, no la del repetidor."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CHIRP_COLUMNS)

    location = 0
    for row in rows:
        if not is_exportable(row, include_digital=include_digital, include_echolink=include_echolink):
            continue

        rx_mhz = float(row["rx_freq_mhz"])
        name = str(row.get("callsign") or "").strip().upper()[:16]
        duplex = str(row.get("duplex") or "")
        if duplex == "split":
            # En CHIRP, "split" lleva en Offset la frecuencia de transmisión
            offset = float(row.get("tx_freq_mhz") or rx_mhz)
        else:
            offset = abs(float(row.get("offset_mhz") or 0.0)) if duplex else 0.0

        # Solo tono de transmisión (acceso). Nunca TSQL: silenciaría la recepción si el
        # repetidor no devuelve subtono. Se decide por los valores y no por `tone_mode`,
        # para que una corrección que solo añada `ctcss_tx` llegue al CSV.
        ctcss = float(row["ctcss_tx"]) if row.get("ctcss_tx") else None
        dcs_code = str(row["dcs_code"]).zfill(3)[:3] if row.get("dcs_code") else None
        cross_mode = "Tone->Tone"
        if dcs_code:
            tone_mode, cross_mode = "Cross", "DTCS->"
        else:
            tone_mode = "Tone" if ctcss else ""

        modes = _modes(row)
        note = ""
        if is_echolink_simplex(row):
            note = "Nodo EchoLink simplex sin verificar"
        elif duplex and not ctcss and not dcs_code and (not modes or "FM" in modes):
            note = "tono desconocido"
        ch = compute_channel_for_row(row)
        ch_label = ch.label if ch else ""
        city = str(row.get("city") or "").strip()
        source = str(row.get("primary_source") or "")
        comment = " · ".join(p for p in [note, ch_label, city, "/".join(modes), source] if p)[:80]

        writer.writerow([
            location,
            name,
            f"{rx_mhz:.6f}",
            duplex,
            f"{offset:.6f}",
            tone_mode,
            f"{ctcss or 88.5:.1f}",
            f"{ctcss or 88.5:.1f}",
            dcs_code or "023",
            "NN",
            dcs_code or "023",
            cross_mode,
            "FM",
            f"{tuning_step_khz(rx_mhz):.2f}",
            "",
            f"{tx_power_w:.1f}W",
            comment,
        ])
        location += 1

    return buf.getvalue()
