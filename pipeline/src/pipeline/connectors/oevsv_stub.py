"""Stub opcional para ÖVSV (Austria).

Verificación Fase 0 (2026-12-24):
`https://repeater.oevsv.at/en/list` es una SPA Angular sin API REST pública documentada ni URL CSV directa.
Deshabilitado por defecto hasta confirmar acceso/exportación abierta oficial.
"""

from __future__ import annotations

from pipeline.connectors.base import BaseConnector, NormalizedRecord


class OevsvConnector(BaseConnector):
    name = "oevsv"
    enabled_by_default = False
    is_realtime = False
    license_label = "ÖVSV — sin API pública documentada"
    source_url = "https://repeater.oevsv.at/en/list"

    def fetch_raw(self) -> tuple[bytes, str | None]:
        raise NotImplementedError(
            "ÖVSV connector is disabled: repeater.oevsv.at has no documented public REST/CSV API."
        )

    def parse(self, raw_data: bytes) -> tuple[int, list[NormalizedRecord]]:
        return 0, []
