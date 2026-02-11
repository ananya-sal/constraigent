"""CanonicalConstraint — deduplicated theme grouping multiple occurrences."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field, model_validator

from src.common.enums import (
    ConfidenceLevel,
    PyramidSubtag,
    PyramidTag,
    TrendLabel,
    validate_pyramid_pair,
)


class CanonicalConstraint(BaseModel):
    """A deduplicated constraint theme aggregating multiple occurrences
    across people and sessions.

    Confidence level and multiplier are derived deterministically from
    unique_reporter_count (R) and artifact_count (A).
    Canonical priority score = base_priority_score * confidence_multiplier.
    """

    canonical_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    title: str = Field(min_length=1, max_length=300)

    # --- pyramid ---
    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag

    # --- linked occurrences ---
    occurrence_ids: list[uuid.UUID] = Field(default_factory=list)

    # --- derived counts ---
    unique_reporter_count: int = Field(default=0, ge=0, description="R")
    artifact_count: int = Field(default=0, ge=0, description="A")

    # --- confidence (deterministic) ---
    confidence_level: ConfidenceLevel = ConfidenceLevel.UNCONFIRMED
    confidence_multiplier: float = Field(default=0.7, ge=0)

    # --- totals ---
    total_hours_lost: float = Field(default=0.0, ge=0)
    base_priority_score: float = Field(default=0.0, ge=0)
    canonical_priority_score: float = Field(default=0.0, ge=0)

    # --- evidence ---
    top_evidence_quotes: list[str] = Field(default_factory=list)
    evidence_strength_distribution: dict[str, int] = Field(default_factory=dict)

    # --- stable identity ---
    stable_key: str | None = None

    # --- aliases (for matching + search) ---
    canonical_aliases: list[str] = Field(default_factory=list)

    # --- trends ---
    week_over_week_delta: float = 0.0
    trend_label: TrendLabel = TrendLabel.FLAT

    # --- timestamps ---
    updated_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))

    @model_validator(mode="after")
    def _validate_pyramid_pair(self) -> "CanonicalConstraint":
        validate_pyramid_pair(self.pyramid_tag, self.pyramid_subtag)
        return self
