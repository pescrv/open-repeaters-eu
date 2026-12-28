"""Tests del exportador CHIRP (datos sintéticos)."""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api" / "src"))

from api.services.chirp import render_chirp_csv, tuning_step_khz


def _row(**over):
    row = {
        "callsign": "ED4TST", "rx_freq_mhz": 145.6, "tx_freq_mhz": 145.0, "offset_mhz": -0.6,
        "duplex": "-", "tone_mode": "", "ctcss_tx": None, "ctcss_rx": None, "dcs_code": None,
        "modes_json": '["FM"]', "echolink_node": None, "status": "active",
        "power_watts": 10.0, "city": "Madrid", "primary_source": "hearham",
    }
    row.update(over)
    return row


def _render(*rows, **kw):
    return list(csv.DictReader(io.StringIO(render_chirp_csv(rows, **kw))))


def test_access_tone_is_never_tsql():
    out = _render(_row(tone_mode="TSQL", ctcss_tx=97.4, ctcss_rx=97.4))[0]
    assert (out["Tone"], out["rToneFreq"]) == ("Tone", "97.4")


def test_tone_added_by_override_is_exported():
    # Una corrección comunitaria de ctcss_tx no actualiza tone_mode
    out = _render(_row(ctcss_tx=82.5))[0]
    assert (out["Tone"], out["rToneFreq"]) == ("Tone", "82.5")
    assert "tono desconocido" not in out["Comment"]


def test_missing_tone_is_flagged_and_dcs_is_transmit_only():
    assert _render(_row())[0]["Comment"].startswith("tono desconocido")
    out = _render(_row(dcs_code="23", tone_mode="DTCS"))[0]
    assert (out["Tone"], out["CrossMode"], out["DtcsCode"]) == ("Cross", "DTCS->", "023")


def test_tuning_step_fits_frequency():
    assert tuning_step_khz(145.600) == 12.5
    assert tuning_step_khz(430.985) == 5.0
    assert tuning_step_khz(430.95625) == 6.25


def test_echolink_simplex_excluded_unless_requested():
    node = _row(callsign="EA4TST-R", rx_freq_mhz=430.985, duplex="", offset_mhz=0.0,
                modes_json='["FM","EchoLink"]', echolink_node=1)
    repeater = _row(echolink_node=2, modes_json='["FM","EchoLink"]')
    assert [r["Name"] for r in _render(node, repeater)] == ["ED4TST"]
    included = _render(node, include_echolink=True)[0]
    assert included["Comment"].startswith("Nodo EchoLink simplex sin verificar")
    assert included["TStep"] == "5.00"


def test_power_is_the_radio_setting_not_the_repeater():
    assert _render(_row())[0]["Power"] == "5.0W"
    assert _render(_row(), tx_power_w=25)[0]["Power"] == "25.0W"


def test_inactive_and_digital_only_are_skipped():
    assert _render(_row(status="inactive"), _row(modes_json='["DMR"]')) == []


def test_split_offset_carries_tx_frequency():
    out = _render(_row(duplex="split", tx_freq_mhz=51.0, offset_mhz=-94.6))[0]
    assert out["Offset"] == "51.000000"


def test_iaru_channel_is_included_in_comment_when_standard():
    out = _render(_row(ctcss_tx=88.5, rx_freq_mhz=145.600, offset_mhz=-0.6, duplex="-"))[0]
    assert out["Name"] == "ED4TST"
    assert "R0 · RV48" in out["Comment"]
    assert len(out["Comment"]) <= 80

    # Símplex o offset no estándar no deben llevar canal
    non_std = _render(_row(ctcss_tx=88.5, rx_freq_mhz=145.600, offset_mhz=0.6, duplex="+"))[0]
    assert "RV48" not in non_std["Comment"]
    assert "R0" not in non_std["Comment"]
