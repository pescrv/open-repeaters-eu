"""Stub opcional para ANFR Open Data (Francia, Licence Ouverte).

Verificación Fase 0 (2026-12-24):
El endpoint clásico `https://data.anfr.fr/api/explore/v2.1/catalog/datasets/radioamateurs/records`
devolvió HTTP 404. Deshabilitado por defecto hasta confirmar la nueva URL oficial del dataset.
"""

from __future__ import annotations

from pipeline.connectors.base import BaseConnector, NormalizedRecord


class AnfrConnector(BaseConnector):
    name = "anfr"
    enabled_by_default = False
    is_realtime = False
    license_label = "Licence Ouverte v2.0 (Etalab) — endpoint pendiente de verificación"
    source_url = "https://data.anfr.fr/"

    def fetch_raw(self) -> tuple[bytes, str | None]:
        raise NotImplementedError(
            "ANFR Open Data connector is disabled: data.anfr.fr Explore v2.1 API returned 404 during Phase 0 discovery."
        )

    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        return 0, []
