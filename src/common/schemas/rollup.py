"""RollupMetrics — aggregated analytics by pyramid tag/subtag and business slices."""

from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field

from src.common.enums import (
    Group,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
)


class RollupMetrics(BaseModel):
    """Materialized or computed rollup for a given dimension slice.

    Dimensions are the group-by keys; measures are the aggregated values.
    Optional slice dims (subsidiary, group, seniority) are None when the
    rollup is across all values of that dimension.
    """

    rollup_id: uuid.UUID = Field(default_factory=uuid.uuid4)

    # --- dimensions ---
    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag
    subsidiary: Subsidiary | None = None
    group: Group | None = None
    seniority: Seniority | None = None
    time_window_start: date | None = None
    time_window_end: date | None = None

    # --- measures ---
    rollup_total_hours: float = Field(default=0.0, ge=0)
    rollup_total_base_priority: float = Field(default=0.0, ge=0)
    rollup_total_priority: float = Field(
        default=0.0,
        ge=0,
        description="Includes canonical confidence multipliers",
    )
    rollup_unique_people_affected: int = Field(default=0, ge=0)
    rollup_constraint_count: int = Field(
        default=0, ge=0, description="Number of canonical constraints"
    )
    top_canonical_constraint_ids: list[uuid.UUID] = Field(default_factory=list)
