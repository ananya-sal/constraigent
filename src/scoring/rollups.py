"""Rollup computation — aggregates canonical constraints by dimension slices.

Rollups can be computed on-the-fly or materialized. This module provides
the pure computation logic; the persistence layer decides caching strategy.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from src.common.enums import (
    Group,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
)
from src.common.schemas.canonical import CanonicalConstraint
from src.common.schemas.occurrence import ConstraintOccurrence
from src.common.schemas.rollup import RollupMetrics


@dataclass(frozen=True)
class RollupKey:
    """Composite key for a rollup dimension slice."""

    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag
    subsidiary: Subsidiary | None = None
    group: Group | None = None
    seniority: Seniority | None = None


def compute_rollups(
    canonicals: list[CanonicalConstraint],
    occurrences: list[ConstraintOccurrence],
    time_window_start: date | None = None,
    time_window_end: date | None = None,
) -> list[RollupMetrics]:
    """Compute rollup metrics by (pyramid_tag, pyramid_subtag).

    Groups canonical constraints by their tag/subtag and aggregates measures.
    Unique people affected is derived from distinct meeting_ids across
    occurrences linked to each canonical in the group.
    """
    # Index occurrences by occurrence_id for fast lookup
    occ_by_id: dict[uuid.UUID, ConstraintOccurrence] = {
        occ.occurrence_id: occ for occ in occurrences
    }

    # Group canonicals by (tag, subtag)
    groups: dict[tuple[PyramidTag, PyramidSubtag], list[CanonicalConstraint]] = (
        defaultdict(list)
    )
    for canon in canonicals:
        key = (canon.pyramid_tag, canon.pyramid_subtag)
        groups[key].append(canon)

    rollups: list[RollupMetrics] = []

    for (tag, subtag), group_canonicals in groups.items():
        total_hours = 0.0
        total_base_priority = 0.0
        total_priority = 0.0
        unique_meeting_ids: set[str] = set()
        top_ids: list[uuid.UUID] = []

        for canon in group_canonicals:
            total_hours += canon.total_hours_lost
            total_base_priority += canon.base_priority_score
            total_priority += canon.canonical_priority_score

            # Collect unique meeting IDs from linked occurrences
            for occ_id in canon.occurrence_ids:
                occ = occ_by_id.get(occ_id)
                if occ is not None:
                    unique_meeting_ids.add(occ.meeting_id)

        # Top canonicals sorted by canonical_priority_score descending
        sorted_canonicals = sorted(
            group_canonicals,
            key=lambda c: c.canonical_priority_score,
            reverse=True,
        )
        top_ids = [c.canonical_id for c in sorted_canonicals[:10]]

        rollups.append(
            RollupMetrics(
                rollup_id=uuid.uuid4(),
                pyramid_tag=tag,
                pyramid_subtag=subtag,
                time_window_start=time_window_start,
                time_window_end=time_window_end,
                rollup_total_hours=total_hours,
                rollup_total_base_priority=total_base_priority,
                rollup_total_priority=total_priority,
                rollup_unique_people_affected=len(unique_meeting_ids),
                rollup_constraint_count=len(group_canonicals),
                top_canonical_constraint_ids=top_ids,
            )
        )

    return rollups


def compute_sliced_rollups(
    canonicals: list[CanonicalConstraint],
    occurrences: list[ConstraintOccurrence],
    slice_by_subsidiary: bool = False,
    slice_by_group: bool = False,
    slice_by_seniority: bool = False,
    time_window_start: date | None = None,
    time_window_end: date | None = None,
) -> list[RollupMetrics]:
    """Compute rollups with optional business-tag slicing.

    When a slice dimension is enabled, occurrences are partitioned by that
    dimension's value before aggregation. This produces separate rollup
    rows for each unique value of the slicing dimension(s).
    """
    # Index occurrences by occurrence_id
    occ_by_id: dict[uuid.UUID, ConstraintOccurrence] = {
        occ.occurrence_id: occ for occ in occurrences
    }

    # Build composite key for each canonical based on its occurrences' business tags
    # For slicing, we need to split canonical metrics across slices proportionally
    # Simpler V0 approach: attribute each canonical to the most common slice value
    # among its occurrences

    @dataclass
    class SlicedGroup:
        key: RollupKey
        canonicals: list[CanonicalConstraint]
        meeting_ids: set[str]

    groups: dict[RollupKey, SlicedGroup] = {}

    for canon in canonicals:
        # Determine slice values from linked occurrences
        linked_occs = [occ_by_id[oid] for oid in canon.occurrence_ids if oid in occ_by_id]

        # Determine dominant slice values (mode)
        sub_val: Subsidiary | None = None
        grp_val: Group | None = None
        sen_val: Seniority | None = None

        if slice_by_subsidiary and linked_occs:
            sub_val = max(
                set(o.subsidiary for o in linked_occs),
                key=lambda v: sum(1 for o in linked_occs if o.subsidiary == v),
            )
        if slice_by_group and linked_occs:
            grp_val = max(
                set(o.group for o in linked_occs),
                key=lambda v: sum(1 for o in linked_occs if o.group == v),
            )
        if slice_by_seniority and linked_occs:
            sen_val = max(
                set(o.seniority for o in linked_occs),
                key=lambda v: sum(1 for o in linked_occs if o.seniority == v),
            )

        key = RollupKey(
            pyramid_tag=canon.pyramid_tag,
            pyramid_subtag=canon.pyramid_subtag,
            subsidiary=sub_val,
            group=grp_val,
            seniority=sen_val,
        )

        if key not in groups:
            groups[key] = SlicedGroup(key=key, canonicals=[], meeting_ids=set())

        groups[key].canonicals.append(canon)
        for occ in linked_occs:
            groups[key].meeting_ids.add(occ.meeting_id)

    rollups: list[RollupMetrics] = []
    for key, group in groups.items():
        sorted_canonicals = sorted(
            group.canonicals,
            key=lambda c: c.canonical_priority_score,
            reverse=True,
        )

        rollups.append(
            RollupMetrics(
                rollup_id=uuid.uuid4(),
                pyramid_tag=key.pyramid_tag,
                pyramid_subtag=key.pyramid_subtag,
                subsidiary=key.subsidiary,
                group=key.group,
                seniority=key.seniority,
                time_window_start=time_window_start,
                time_window_end=time_window_end,
                rollup_total_hours=sum(c.total_hours_lost for c in group.canonicals),
                rollup_total_base_priority=sum(
                    c.base_priority_score for c in group.canonicals
                ),
                rollup_total_priority=sum(
                    c.canonical_priority_score for c in group.canonicals
                ),
                rollup_unique_people_affected=len(group.meeting_ids),
                rollup_constraint_count=len(group.canonicals),
                top_canonical_constraint_ids=[c.canonical_id for c in sorted_canonicals[:10]],
            )
        )

    return rollups
