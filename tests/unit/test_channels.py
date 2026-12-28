"""Tests del cálculo y búsqueda de canales IARU Región 1 (RV/RU y R0-R7/R70-R101)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api" / "src"))

from api.services.channels import compute_iaru_channel, parse_channel_query


@pytest.mark.parametrize(
    "rx,off,duplex,expected_code,expected_legacy,expected_label",
    [
        # 2m pasos de 12.5 kHz y R0..R7 / R0X..R7X
        (145.5750, -0.6, "-", "RV46", None, "RV46"),
        (145.5875, -0.6, "-", "RV47", None, "RV47"),
        (145.6000, -0.6, "-", "RV48", "R0", "R0 · RV48"),
        (145.6125, -0.6, "-", "RV49", "R0X", "R0X · RV49"),
        (145.7000, -0.6, "-", "RV56", "R4", "R4 · RV56"),
        (145.7500, -0.6, "-", "RV60", "R6", "R6 · RV60"),
        (145.7750, -0.6, "-", "RV62", "R7", "R7 · RV62"),
        (145.7875, -0.6, "-", "RV63", "R7X", "R7X · RV63"),
        # 70cm pasos de 12.5 kHz y R70..R101
        (438.0000, -7.6, "-", "RU640", None, "RU640"),
        (438.6500, -7.6, "-", "RU692", "R70", "R70 · RU692"),
        (438.6625, -7.6, "-", "RU693", None, "RU693"),
        (439.0000, -7.6, "-", "RU720", "R84", "R84 · RU720"),
        (439.3500, -7.6, "-", "RU748", "R98", "R98 · RU748"),
        (439.4250, -7.6, "-", "RU754", "R101", "R101 · RU754"),
        (439.9875, -7.6, "-", "RU799", None, "RU799"),
    ],
)
def test_iaru_r1_valid_channels(rx, off, duplex, expected_code, expected_legacy, expected_label):
    ch = compute_iaru_channel(rx, off, duplex)
    assert ch is not None
    assert ch.code == expected_code
    assert ch.legacy == expected_legacy
    assert ch.label == expected_label


@pytest.mark.parametrize(
    "rx,off,duplex,el_type",
    [
        # Símplex
        (145.6000, 0.0, "", None),
        (438.6500, 0.0, "", None),
        # Nodo EchoLink enlace (-L)
        (145.6000, -0.6, "-", "L"),
        # Desplazamiento no estándar
        (145.6000, 0.6, "+", None),
        (145.6250, 0.6, "+", None),
        (438.6500, 1.6, "+", None),
        (438.6500, -9.4, "-", None),
        (438.6500, 7.6, "+", None),
        # Fuera de rejilla 12.5 kHz
        (145.6050, -0.6, "-", None),
        (438.6550, -7.6, "-", None),
        # Fuera de rango de repetidores
        (145.5500, -0.6, "-", None),
        (145.8000, -0.6, "-", None),
        (437.9875, -7.6, "-", None),
        (440.0000, -7.6, "-", None),
        # Otra banda
        (51.8500, -0.6, "-", None),
    ],
)
def test_iaru_r1_excluded_cases(rx, off, duplex, el_type):
    assert compute_iaru_channel(rx, off, duplex, echolink_type=el_type) is None


@pytest.mark.parametrize(
    "query,expected",
    [
        ("R0", (145.600, -0.6)),
        ("r0", (145.600, -0.6)),
        ("R-0", (145.600, -0.6)),
        ("R0X", (145.6125, -0.6)),
        ("R7", (145.775, -0.6)),
        ("R7X", (145.7875, -0.6)),
        ("RV48", (145.600, -0.6)),
        ("RV-56", (145.700, -0.6)),
        ("RU692", (438.650, -7.6)),
        ("R70", (438.650, -7.6)),
        ("R84", (439.000, -7.6)),
        ("R98", (439.350, -7.6)),
        ("R101", (439.425, -7.6)),
        ("R8", None),
        ("R69", None),
        ("R102", None),
        ("R70X", None),
        ("RV45", None),
        ("RU639", None),
        ("EA4RKU", None),
    ],
)
def test_parse_channel_query(query, expected):
    assert parse_channel_query(query) == expected
