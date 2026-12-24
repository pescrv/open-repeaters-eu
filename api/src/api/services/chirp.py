"""Generador de CSV compatible con CHIRP (especificación exacta de 17 columnas)."""

from __future__ import annotations

import csv
import io
import json
from typing import Iterable, Mapping, Any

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


def render_chirp_csv(rows: Iterable[Mapping[str, Any]], *, include_digital: bool = False) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CHIRP_COLUMNS)

    location = 0
    for row in rows:
        rx_mhz = float(row.get("rx_freq_mhz") or 0.0)
        if rx_mhz <= 0:
            continue

        modes_raw = row.get("modes_json") or "[]"
        modes = json.loads(modes_raw) if isinstance(modes_raw, str) else list(modes_raw)
        is_fm = "FM" in modes or not modes
        if not include_digital and not is_fm:
            continue

        name = str(row.get("callsign") or "").strip().upper()[:16]
        duplex = str(row.get("duplex") or "")
        offset_abs = abs(float(row.get("offset_mhz") or 0.0))
        if duplex == "":
            offset_abs = 0.0

        tone_mode = str(row.get("tone_mode") or "")
        ctcss_tx = float(row["ctcss_tx"]) if row.get("ctcss_tx") else 88.5
        ctcss_rx = float(row["ctcss_rx"]) if row.get("ctcss_rx") else 88.5
        dcs_code = str(row["dcs_code"]).zfill(3)[:3] if row.get("dcs_code") else "023"

        power_w = row.get("power_watts")
        power_str = f"{int(round(float(power_w)))}W" if power_w else "50W"

        city = str(row.get("city") or "").strip()
        modes_tag = "/".join(modes)
        source = str(row.get("primary_source") or "")
        comment = " · ".join(p for p in [city, modes_tag, source] if p)[:80]

        writer.writerow([
            location,
            name,
            f"{rx_mhz:.6f}",
            duplex,
            f"{offset_abs:.6f}",
            tone_mode,
            f"{ctcss_tx:.1f}",
            f"{ctcss_rx:.1f}",
            dcs_code,
            "NN",
            dcs_code,
            "Tone->Tone",
            "FM",
            "12.50",
            "",
            power_str,
            comment,
        ])
        location += 1

    return buf.getvalue()
