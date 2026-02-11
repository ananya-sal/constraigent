"""ConstraintOccurrence — the core analytical record.

Every occurrence is quote-gated: it MUST have an evidence_quote_redacted and
a timecode. No quote → no occurrence.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field, model_validator

from src.common.enums import (
    ArtifactType,
    EstimateConfidence,
    EvidenceStrength,
    FrequencyBand,
    Group,
    Misdiagnosis,
    OccurrenceStatus,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
    TimeLostBand,
    UrgencyFlag,
    validate_pyramid_pair,
)


class ArtifactLink(BaseModel):
    """A link to external evidence (Notion page, Zendesk ticket, etc.)."""

    artifact_type: ArtifactType
    url: str = Field(min_length=1)
    label: str | None = None


class ConstraintOccurrence(BaseModel):
    """A single constraint mention tied to one employee session.

    Deterministic computed fields (occurrence_hours_lost, occurrence_priority_score)
    are populated by the scoring engine, not set manually.
    """

    # --- identifiers ---
    occurrence_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    meeting_id: str
    segment_id: uuid.UUID

    # --- timecodes ---
    timecode_start_sec: float = Field(ge=0)
    timecode_end_sec: float = Field(ge=0)

    # --- business tags ---
    subsidiary: Subsidiary
    group: Group
    seniority: Seniority

    # --- pyramid ---
    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag

    # --- evidence (quote-gated) ---
    evidence_quote_redacted: str = Field(
        min_length=1,
        description="PII-redacted evidence quote. Required for every occurrence.",
    )
    evidence_quote_timecode_sec: float = Field(ge=0)

    # --- structured meaning ---
    reported_constraint: str = Field(min_length=1)
    observed_symptom: str = Field(min_length=1)
    hypothesised_root_cause: str = Field(
        min_length=1,
        description="Explicitly labeled as a hypothesis, never stated as fact.",
    )
    misdiagnosis: Misdiagnosis = Misdiagnosis.UNSURE

    # --- scoring inputs ---
    time_lost_band: TimeLostBand = TimeLostBand.UNKNOWN
    frequency_band: FrequencyBand = FrequencyBand.UNKNOWN
    urgency_flags: frozenset[UrgencyFlag] = frozenset({UrgencyFlag.NONE})
    importance_multiplier: float = Field(default=1.0, ge=0.1, le=5.0)
    estimate_confidence: EstimateConfidence = EstimateConfidence.LOW

    # --- artifacts ---
    artifact_links: list[ArtifactLink] = Field(default_factory=list)

    # --- evidence quality ---
    evidence_strength: EvidenceStrength = EvidenceStrength.QUOTE_ONLY

    # --- lifecycle ---
    status: OccurrenceStatus = OccurrenceStatus.DRAFT

    # --- computed (set by scoring engine) ---
    occurrence_hours_lost: float = Field(default=0.0, ge=0)
    occurrence_priority_score: float = Field(default=0.0, ge=0)

    # --- timestamps ---
    created_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))

    @model_validator(mode="after")
    def _validate_pyramid_pair(self) -> "ConstraintOccurrence":
        validate_pyramid_pair(self.pyramid_tag, self.pyramid_subtag)
        return self

    @model_validator(mode="after")
    def _validate_timecodes(self) -> "ConstraintOccurrence":
        if self.timecode_end_sec < self.timecode_start_sec:
            raise ValueError("timecode_end_sec must be >= timecode_start_sec")
        return self
