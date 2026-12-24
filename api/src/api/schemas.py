"""Modelos Pydantic de entrada y salida."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


OVERRIDABLE_FIELDS = frozenset({
    "callsign",
    "country_code",
    "region",
    "city",
    "locator",
    "lat",
    "lon",
    "band",
    "rx_freq_mhz",
    "tx_freq_mhz",
    "offset_mhz",
    "duplex",
    "tone_mode",
    "ctcss_tx",
    "ctcss_rx",
    "dcs_code",
    "modes_json",
    "primary_mode",
    "dmr_id",
    "dmr_cc",
    "echolink_node",
    "echolink_type",
    "power_watts",
    "agl_m",
    "status",
    "notes",
    "restriction",
    "trustee_group",
    "is_active",
})


class CommunityReportCreate(BaseModel):
    repeater_id: int | None = None
    report_type: Literal["correction", "offline", "online", "new_repeater", "duplicate"]
    proposed_changes: dict[str, Any] = Field(default_factory=dict)
    comment: str | None = Field(default=None, max_length=1000)
    reporter_callsign: str | None = Field(default=None, max_length=20)
    website: str | None = Field(default=None, max_length=200)  # honeypot anti-spam

    @field_validator("reporter_callsign")
    @classmethod
    def clean_callsign(cls, v: str | None) -> str | None:
        if not v:
            return None
        return v.strip().upper()[:20]

    @field_validator("proposed_changes")
    @classmethod
    def validate_changes(cls, v: dict[str, Any]) -> dict[str, Any]:
        if len(v) > 20:
            raise ValueError("Too many fields in proposed_changes")
        return v


class AdminReviewPayload(BaseModel):
    reviewed_by: str = Field(default="admin", max_length=80)
    license: str = Field(default="CC-BY-4.0", max_length=40)
    reason: str | None = Field(default=None, max_length=500)


class OverrideUpsertPayload(BaseModel):
    repeater_id: int
    field_name: str
    field_value: Any
    reason: str | None = Field(default=None, max_length=500)
    license: str = Field(default="CC-BY-4.0", max_length=40)
    author: str = Field(default="admin", max_length=80)

    @field_validator("field_name")
    @classmethod
    def validate_field_name(cls, v: str) -> str:
        if v not in OVERRIDABLE_FIELDS:
            raise ValueError(f"Field '{v}' is not allowed in overrides")
        return v
