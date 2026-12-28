"""Listados españoles importados desde CSV locales (DATA_DIR/imports/<fuente>.csv).

Cada fichero es una fuente distinta, para que cada repetidor muestre de qué web sale.
No se incluyen RepeaterBook ni URCAT: ambos exigen autorización para redistribuir.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from pipeline.connectors.base import BaseConnector, NormalizedRecord
from pipeline.normalizers.country import normalize_base_callsign
from pipeline.normalizers.frequency import compute_duplex_and_offset, compute_tone_mode, freq_to_band
from pipeline.normalizers.maidenhead import latlon_to_locator
from pipeline.normalizers.modes import normalize_modes

LISTING_SOURCES: dict[str, str] = {
    "ure": "https://www.ure.es/repetidores/",
    "ea4gax": "http://ea4gax.es/ea4gax/repetidores/Repetidores_432.pdf",
    "ea1aoc": "http://ea1aoc.com/listado-repetidores-432mhz/",
    "ctcaib": "https://urp.ctcaib.es/repetidores-y-dmr/",
    "ea5urr": "https://www.ea5urr.org/repetidor-ure-san-vicente/",
    "ea3fhp": "https://ea3fhp.cat/wp-content/uploads/2019/01/repetidors-i-hotspots-digitals-de-catalunya-.pdf",
    "radioid": "https://radioid.net/api/dmr/repeater/?country=Spain",
    "ea5yc": "https://www.ea5yc.com/repetidores-144",
    "ea1kn": "https://www.qsl.net/ea1kn/var/Repetidores_VHF_144-146_Mhz.html",
    "ea4t": "https://ea4t.es/listado-de-repetidores-de-vhf",
    "ea5pg": "https://www.ea5pg.es/repetidores-vhf-uhf-espanol/",
    "ea4ffi": "https://ea4ffi.ure.es/",
    "ea7eer": "https://ea7eerblog.wordpress.com/repetidores-uhf/",
    "ure_pdf_2019": "https://www.ure.es/wp-content/uploads/wpforo/default_attachments/1574468519-REPETIDORES-RADIOAFICIONADOS-Espaoles-EA1DVY.pdf",
}


class ListingConnector(BaseConnector):
    license_label = "Listado publicado sin licencia explícita; se atribuye a su web de origen"

    def __init__(self, name: str, imports_dir: Path, **kwargs) -> None:
        super().__init__(**kwargs)
        self.name = name
        self.source_url = LISTING_SOURCES[name]
        self.path = imports_dir / f"{name}.csv"

    def fetch_raw(self) -> tuple[bytes, str | None]:
        return self.path.read_bytes(), None

    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        rows = list(csv.DictReader(io.StringIO(raw_data.decode("utf-8"))))
        records: list[NormalizedRecord] = []
        for row in rows:
            rx = float(row["rx_mhz"])
            tx = float(row["tx_mhz"]) if row["tx_mhz"] else None
            offset, duplex = compute_duplex_and_offset(rx, tx)
            tone = float(row["ctcss"]) if row["ctcss"] else None
            lat, lon = float(row["lat"]), float(row["lon"])
            records.append(
                NormalizedRecord(
                    source_name=self.name,
                    external_id=row["external_id"],
                    callsign=row["callsign"],
                    base_callsign=normalize_base_callsign(row["callsign"]),
                    country_code="ES",
                    lat=lat,
                    lon=lon,
                    locator=row["locator"] or latlon_to_locator(lat, lon, 6),
                    band=freq_to_band(rx),
                    rx_freq_mhz=rx,
                    tx_freq_mhz=tx,
                    offset_mhz=offset,
                    duplex=duplex,
                    tone_mode=compute_tone_mode(tone, None, None),
                    ctcss_tx=tone,
                    modes=normalize_modes([m for m in row["modes"].split(";") if m]),
                    dmr_cc=int(row["dmr_cc"]) if row["dmr_cc"].isdigit() else None,
                    city=row["city"] or None,
                    region=row["region"] or None,
                    status=row["status"],
                    notes=row.get("notes") or None,
                    raw_payload=row,
                )
            )
        return len(rows), records
