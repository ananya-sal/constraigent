"""Analytics query layer — serves the dashboard with rollup data.

All queries operate on the analytics-safe schema. No PII is accessible
through this module. Results are filtered by dimension slices.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from src.common.enums import (
    ConfidenceLevel,
    EvidenceStrength,
    Group,
    OccurrenceStatus,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
)
from src.common.schemas.canonical import CanonicalConstraint
from src.common.schemas.occurrence import ConstraintOccurrence
from src.common.schemas.rollup import RollupMetrics
from src.scoring.rollups import compute_rollups, compute_sliced_rollups


@dataclass
class DashboardFilters:
    """Filters for dashboard queries."""

    time_window_start: date | None = None
    time_window_end: date | None = None
    pyramid_tag: PyramidTag | None = None
    pyramid_subtag: PyramidSubtag | None = None
    subsidiary: Subsidiary | None = None
    group: Group | None = None
    seniority: Seniority | None = None
    confidence_level: ConfidenceLevel | None = None
    status: OccurrenceStatus | None = None


@dataclass
class RollupTableRow:
    """A single row in the rollup table view."""

    pyramid_tag: str
    pyramid_subtag: str
    total_hours: float
    total_priority: float
    unique_people_affected: int
    constraint_count: int


@dataclass
class CanonicalDrilldown:
    """Detailed view of a canonical constraint for drilldown."""

    canonical_id: str
    title: str
    pyramid_tag: str
    pyramid_subtag: str
    confidence_level: str
    total_hours_lost: float
    canonical_priority_score: float
    unique_reporter_count: int
    top_evidence_quotes: list[str]
    trend_label: str


@dataclass
class SubtagDrilldown:
    """Detailed view for a specific tag/subtag combination."""

    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag
    rollup: RollupMetrics | None
    top_canonicals: list[CanonicalConstraint]
    evidence_samples: list[str]


@dataclass
class DashboardData:
    """Complete dashboard response."""

    rollups: list[RollupMetrics] = field(default_factory=list)
    rollup_table: list[RollupTableRow] = field(default_factory=list)
    top_constraints: list[CanonicalDrilldown] = field(default_factory=list)
    total_hours: float = 0.0
    total_priority: float = 0.0
    total_people_affected: int = 0
    total_constraints: int = 0


@dataclass
class OccurrenceListItem:
    """Lightweight occurrence view for the occurrence list endpoint."""

    occurrence_id: str
    meeting_id: str
    pyramid_tag: str
    pyramid_subtag: str
    subsidiary: str
    group: str
    seniority: str
    reported_constraint: str
    evidence_quote_redacted: str | None
    evidence_strength: str
    status: str
    created_at: str


# ---------------------------------------------------------------------------
# Filter helpers
# ---------------------------------------------------------------------------

def _filter_canonicals(
    canonicals: list[CanonicalConstraint],
    filters: DashboardFilters,
) -> list[CanonicalConstraint]:
    """Apply filters to canonical constraints."""
    result = canonicals
    if filters.pyramid_tag is not None:
        result = [c for c in result if c.pyramid_tag == filters.pyramid_tag]
    if filters.pyramid_subtag is not None:
        result = [c for c in result if c.pyramid_subtag == filters.pyramid_subtag]
    if filters.confidence_level is not None:
        result = [c for c in result if c.confidence_level == filters.confidence_level]
    return result


def _filter_occurrences(
    occurrences: list[ConstraintOccurrence],
    filters: DashboardFilters,
    *,
    include_drafts: bool = False,
) -> list[ConstraintOccurrence]:
    """Apply filters to occurrences.

    By default only Published occurrences are returned. Set include_drafts=True
    to include Draft occurrences (for the admin draft queue).
    """
    if include_drafts:
        result = list(occurrences)
    else:
        result = [o for o in occurrences if o.status == OccurrenceStatus.PUBLISHED]
    # Filter by explicit status if set on filters
    if filters.status is not None:
        result = [o for o in result if o.status == filters.status]
    if filters.pyramid_tag is not None:
        result = [o for o in result if o.pyramid_tag == filters.pyramid_tag]
    if filters.pyramid_subtag is not None:
        result = [o for o in result if o.pyramid_subtag == filters.pyramid_subtag]
    if filters.subsidiary is not None:
        result = [o for o in result if o.subsidiary == filters.subsidiary]
    if filters.group is not None:
        result = [o for o in result if o.group == filters.group]
    if filters.seniority is not None:
        result = [o for o in result if o.seniority == filters.seniority]
    if filters.time_window_start is not None:
        result = [o for o in result if o.created_at.date() >= filters.time_window_start]
    if filters.time_window_end is not None:
        result = [o for o in result if o.created_at.date() <= filters.time_window_end]
    return result


def query_rollup_table(
    rollups: list[RollupMetrics],
    filters: DashboardFilters,
) -> list[RollupTableRow]:
    """Filter and return rollup table rows for the dashboard."""
    rows: list[RollupTableRow] = []

    for rollup in rollups:
        if filters.pyramid_tag and rollup.pyramid_tag != filters.pyramid_tag:
            continue
        if filters.pyramid_subtag and rollup.pyramid_subtag != filters.pyramid_subtag:
            continue
        if filters.subsidiary and rollup.subsidiary != filters.subsidiary:
            continue
        if filters.group and rollup.group != filters.group:
            continue
        if filters.seniority and rollup.seniority != filters.seniority:
            continue

        rows.append(RollupTableRow(
            pyramid_tag=rollup.pyramid_tag.value,
            pyramid_subtag=rollup.pyramid_subtag.value,
            total_hours=rollup.rollup_total_hours,
            total_priority=rollup.rollup_total_priority,
            unique_people_affected=rollup.rollup_unique_people_affected,
            constraint_count=rollup.rollup_constraint_count,
        ))

    rows.sort(key=lambda r: r.total_priority, reverse=True)
    return rows


def query_top_constraints(
    canonicals: list[CanonicalConstraint],
    filters: DashboardFilters,
    limit: int = 20,
) -> list[CanonicalDrilldown]:
    """Return top canonical constraints by priority score, filtered."""
    filtered = _filter_canonicals(canonicals, filters)
    filtered.sort(key=lambda c: c.canonical_priority_score, reverse=True)

    return [
        CanonicalDrilldown(
            canonical_id=str(canon.canonical_id),
            title=canon.title,
            pyramid_tag=canon.pyramid_tag.value,
            pyramid_subtag=canon.pyramid_subtag.value,
            confidence_level=canon.confidence_level.value,
            total_hours_lost=canon.total_hours_lost,
            canonical_priority_score=canon.canonical_priority_score,
            unique_reporter_count=canon.unique_reporter_count,
            top_evidence_quotes=canon.top_evidence_quotes[:5],
            trend_label=canon.trend_label.value,
        )
        for canon in filtered[:limit]
    ]


# ---------------------------------------------------------------------------
# AnalyticsStore — in-memory V0 store used by dashboard routes
# ---------------------------------------------------------------------------

class AnalyticsStore:
    """In-memory analytics store for V0. Holds all canonical constraints
    and occurrences, computes rollups on demand. Replace with DB-backed
    queries in production.
    """

    def __init__(self) -> None:
        self._occurrences: list[ConstraintOccurrence] = []
        self._canonicals: list[CanonicalConstraint] = []

    def add_occurrences(self, occurrences: list[ConstraintOccurrence]) -> None:
        self._occurrences.extend(occurrences)

    def add_canonicals(self, canonicals: list[CanonicalConstraint]) -> None:
        self._canonicals.extend(canonicals)

    def _filter_canonicals(self, filters: DashboardFilters) -> list[CanonicalConstraint]:
        return _filter_canonicals(self._canonicals, filters)

    def _filter_occurrences(self, filters: DashboardFilters) -> list[ConstraintOccurrence]:
        return _filter_occurrences(self._occurrences, filters)

    def list_occurrences(
        self,
        filters: DashboardFilters,
        *,
        include_drafts: bool = False,
    ) -> list[OccurrenceListItem]:
        """List occurrences with optional draft inclusion (admin-only)."""
        filtered = _filter_occurrences(
            self._occurrences, filters, include_drafts=include_drafts,
        )
        return [
            OccurrenceListItem(
                occurrence_id=str(occ.occurrence_id),
                meeting_id=occ.meeting_id,
                pyramid_tag=occ.pyramid_tag.value,
                pyramid_subtag=occ.pyramid_subtag.value,
                subsidiary=occ.subsidiary.value,
                group=occ.group.value,
                seniority=occ.seniority.value,
                reported_constraint=occ.reported_constraint,
                evidence_quote_redacted=occ.evidence_quote_redacted if occ.evidence_quote_redacted else None,
                evidence_strength=occ.evidence_strength.value,
                status=occ.status.value,
                created_at=occ.created_at.isoformat(),
            )
            for occ in filtered
        ]

    def query_dashboard(self, filters: DashboardFilters | None = None) -> DashboardData:
        """Main dashboard query — returns rollups and summary totals."""
        filters = filters or DashboardFilters()
        canonicals = self._filter_canonicals(filters)
        occurrences = self._filter_occurrences(filters)

        rollups = compute_rollups(
            canonicals, occurrences,
            time_window_start=filters.time_window_start,
            time_window_end=filters.time_window_end,
        )
        rollup_rows = query_rollup_table(rollups, filters)

        return DashboardData(
            rollups=rollups,
            rollup_table=rollup_rows,
            top_constraints=query_top_constraints(canonicals, filters),
            total_hours=sum(r.rollup_total_hours for r in rollups),
            total_priority=sum(r.rollup_total_priority for r in rollups),
            total_people_affected=sum(r.rollup_unique_people_affected for r in rollups),
            total_constraints=sum(r.rollup_constraint_count for r in rollups),
        )

    def query_sliced(
        self,
        filters: DashboardFilters | None = None,
        slice_by_subsidiary: bool = False,
        slice_by_group: bool = False,
        slice_by_seniority: bool = False,
    ) -> list[RollupMetrics]:
        """Query with business-tag slicing."""
        filters = filters or DashboardFilters()
        canonicals = self._filter_canonicals(filters)
        occurrences = self._filter_occurrences(filters)
        return compute_sliced_rollups(
            canonicals, occurrences,
            slice_by_subsidiary=slice_by_subsidiary,
            slice_by_group=slice_by_group,
            slice_by_seniority=slice_by_seniority,
            time_window_start=filters.time_window_start,
            time_window_end=filters.time_window_end,
        )

    def drilldown(
        self,
        pyramid_tag: PyramidTag,
        pyramid_subtag: PyramidSubtag,
        filters: DashboardFilters | None = None,
    ) -> SubtagDrilldown:
        """Detailed drilldown for a specific tag/subtag."""
        filters = filters or DashboardFilters()
        filters.pyramid_tag = pyramid_tag
        filters.pyramid_subtag = pyramid_subtag

        canonicals = self._filter_canonicals(filters)
        occurrences = self._filter_occurrences(filters)

        rollups = compute_rollups(canonicals, occurrences)
        rollup = rollups[0] if rollups else None

        sorted_canonicals = sorted(
            canonicals, key=lambda c: c.canonical_priority_score, reverse=True,
        )

        evidence: list[str] = []
        for canon in sorted_canonicals[:5]:
            evidence.extend(canon.top_evidence_quotes[:3])

        return SubtagDrilldown(
            pyramid_tag=pyramid_tag,
            pyramid_subtag=pyramid_subtag,
            rollup=rollup,
            top_canonicals=sorted_canonicals[:10],
            evidence_samples=evidence[:15],
        )

    def find_canonical(self, canonical_id: str) -> CanonicalConstraint | None:
        """Find a canonical by ID string."""
        for canon in self._canonicals:
            if str(canon.canonical_id) == canonical_id:
                return canon
        return None

    def rename_canonical(self, canonical_id: str, new_title: str) -> CanonicalConstraint | None:
        """Rename a canonical and recompute its stable_key."""
        from src.scoring.canonicalization import _compute_stable_key

        canon = self.find_canonical(canonical_id)
        if canon is None:
            return None

        old_title = canon.title
        canon.title = new_title
        canon.stable_key = _compute_stable_key(
            canon.pyramid_tag, canon.pyramid_subtag, new_title,
        )
        return canon

    def add_alias(self, canonical_id: str, alias: str) -> CanonicalConstraint | None:
        """Add an alias to a canonical constraint."""
        canon = self.find_canonical(canonical_id)
        if canon is None:
            return None

        if alias not in canon.canonical_aliases:
            canon.canonical_aliases.append(alias)
        return canon

    def merge_canonicals(
        self,
        source_ids: list[str],
        target_id: str,
    ) -> CanonicalConstraint | None:
        """Merge source canonicals into the target canonical.

        Moves all occurrence_ids from sources into target, recomputes metrics,
        and removes source canonicals from the store. Returns the updated target
        or None if target not found.
        """
        from src.scoring.canonicalization import recompute_canonical_metrics

        target = self.find_canonical(target_id)
        if target is None:
            return None

        # Collect sources (skip any not found)
        sources: list[CanonicalConstraint] = []
        for sid in source_ids:
            if sid == target_id:
                continue  # skip self-merge
            canon = self.find_canonical(sid)
            if canon is not None:
                sources.append(canon)

        if not sources:
            return target

        # Merge occurrence IDs and aliases from sources into target
        merged_occ_ids = list(target.occurrence_ids)
        merged_aliases = list(target.canonical_aliases)
        for source in sources:
            merged_occ_ids.extend(source.occurrence_ids)
            for alias in source.canonical_aliases:
                if alias not in merged_aliases:
                    merged_aliases.append(alias)
            # Add source title as alias on target if different
            if source.title != target.title and source.title not in merged_aliases:
                merged_aliases.append(source.title)

        # Gather all occurrences matching the merged IDs
        all_occ_id_strs = {str(oid) for oid in merged_occ_ids}
        matched_occs = [
            o for o in self._occurrences
            if str(o.occurrence_id) in all_occ_id_strs
        ]

        # Update target with merged data
        target.occurrence_ids = merged_occ_ids
        target.canonical_aliases = merged_aliases

        # Recompute metrics if we have occurrences
        if matched_occs:
            updated = recompute_canonical_metrics(target, matched_occs)
            # Copy computed fields back to target in-place
            idx = self._canonicals.index(target)
            self._canonicals[idx] = updated
            target = updated
        else:
            # Even without occurrences, update the counts
            target.unique_reporter_count = sum(
                s.unique_reporter_count for s in sources
            ) + target.unique_reporter_count
            target.artifact_count = sum(
                s.artifact_count for s in sources
            ) + target.artifact_count
            target.total_hours_lost += sum(s.total_hours_lost for s in sources)
            target.base_priority_score += sum(s.base_priority_score for s in sources)

        # Remove source canonicals from store
        self._canonicals = [
            c for c in self._canonicals
            if str(c.canonical_id) not in {str(s.canonical_id) for s in sources}
        ]

        return target

    def split_canonical(
        self,
        canonical_id: str,
        occurrence_ids_to_extract: list[str],
        new_title: str,
    ) -> tuple[CanonicalConstraint, CanonicalConstraint] | None:
        """Split a canonical by extracting some occurrences into a new one.

        Returns (original_updated, new_canonical) or None if not found.
        """
        from src.scoring.canonicalization import (
            _compute_stable_key,
            recompute_canonical_metrics,
        )

        original = self.find_canonical(canonical_id)
        if original is None:
            return None

        extract_set = set(occurrence_ids_to_extract)

        # Validate that the occurrence IDs belong to this canonical
        original_occ_id_strs = {str(oid) for oid in original.occurrence_ids}
        invalid = extract_set - original_occ_id_strs
        if invalid:
            return None  # invalid occurrence IDs

        remaining_ids = [oid for oid in original.occurrence_ids if str(oid) not in extract_set]
        extracted_ids = [oid for oid in original.occurrence_ids if str(oid) in extract_set]

        if not extracted_ids or not remaining_ids:
            return None  # can't split if one side is empty

        # Gather actual occurrence objects
        remaining_occs = [
            o for o in self._occurrences
            if str(o.occurrence_id) in {str(rid) for rid in remaining_ids}
        ]
        extracted_occs = [
            o for o in self._occurrences
            if str(o.occurrence_id) in extract_set
        ]

        # Recompute original with remaining occurrences
        original.occurrence_ids = remaining_ids
        if remaining_occs:
            updated_original = recompute_canonical_metrics(original, remaining_occs)
            idx = self._canonicals.index(original)
            self._canonicals[idx] = updated_original
        else:
            updated_original = original

        # Create new canonical from extracted occurrences
        import uuid
        new_stable_key = _compute_stable_key(
            original.pyramid_tag, original.pyramid_subtag, new_title,
        )
        new_canon = CanonicalConstraint(
            canonical_id=uuid.uuid4(),
            title=new_title,
            pyramid_tag=original.pyramid_tag,
            pyramid_subtag=original.pyramid_subtag,
            occurrence_ids=extracted_ids,
            stable_key=new_stable_key,
        )
        if extracted_occs:
            new_canon = recompute_canonical_metrics(new_canon, extracted_occs)

        self._canonicals.append(new_canon)

        return (updated_original, new_canon)
