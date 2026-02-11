"""Tests for the analytics query layer (AnalyticsStore and helpers).

Covers:
- AnalyticsStore starts empty: query_dashboard() returns zeros
- After add_occurrences, occurrences are retrievable
- After add_canonicals, canonicals are retrievable
- _filter_occurrences filters by pyramid_tag, subsidiary, group, seniority
- _filter_canonicals filters by pyramid_tag, confidence_level
- query_dashboard returns correct totals after adding data
- drilldown returns a SubtagDrilldown with correct tag/subtag and evidence samples
- Drilldown for a tag with no data returns empty results
"""

from __future__ import annotations

import pytest

from src.common.enums import (
    ConfidenceLevel,
    FrequencyBand,
    Group,
    OccurrenceStatus,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
    TimeLostBand,
    UrgencyFlag,
)
from src.dashboard.analytics_queries import (
    AnalyticsStore,
    DashboardData,
    DashboardFilters,
    OccurrenceListItem,
    SubtagDrilldown,
)
from src.scoring.canonicalization import canonicalize

# Import the shared test helper from conftest
from tests.conftest import make_occurrence


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_store_with_data() -> AnalyticsStore:
    """Create an AnalyticsStore pre-loaded with a handful of occurrences
    and their derived canonical constraints for reuse across tests.

    Creates:
    - 2 occurrences under Capacity/WorkloadLoad (different meetings -> Confirmed)
    - 1 occurrence under Governance/ApprovalLatency (single meeting -> Unconfirmed)
    - 1 occurrence under Capacity/WorkloadLoad with Draftable subsidiary
    """
    occ1 = make_occurrence(
        meeting_id="meeting-001",
        pyramid_tag=PyramidTag.CAPACITY,
        pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        reported_constraint="Too much work across the board",
        subsidiary=Subsidiary.AVC,
        group=Group.SOFTWARE_ENG,
        seniority=Seniority.IC,
        hours_lost=4.0,
        priority_score=4.0,
        evidence_quote="I spend hours every week on [REDACTED] tasks",
    )
    occ2 = make_occurrence(
        meeting_id="meeting-002",
        pyramid_tag=PyramidTag.CAPACITY,
        pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        reported_constraint="Too much work and not enough time",
        subsidiary=Subsidiary.AVC,
        group=Group.PRODUCT,
        seniority=Seniority.TEAM_LEADER,
        hours_lost=8.0,
        priority_score=8.0,
        evidence_quote="We are running at 120% capacity every sprint",
    )
    occ3 = make_occurrence(
        meeting_id="meeting-003",
        pyramid_tag=PyramidTag.GOVERNANCE,
        pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        reported_constraint="Approvals take way too long",
        subsidiary=Subsidiary.DRAFTABLE,
        group=Group.SOFTWARE_ENG,
        seniority=Seniority.IC,
        hours_lost=2.0,
        priority_score=3.0,
        evidence_quote="Waited three days for a single approval from [REDACTED]",
    )
    occ4 = make_occurrence(
        meeting_id="meeting-004",
        pyramid_tag=PyramidTag.CAPACITY,
        pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        reported_constraint="Too much work piling up",
        subsidiary=Subsidiary.DRAFTABLE,
        group=Group.SOFTWARE_ENG,
        seniority=Seniority.BUSINESS_LEADER,
        hours_lost=6.0,
        priority_score=6.0,
        evidence_quote="[REDACTED] has no bandwidth left for strategic work",
    )

    all_occurrences = [occ1, occ2, occ3, occ4]
    canonicals = canonicalize(all_occurrences)

    store = AnalyticsStore()
    store.add_occurrences(all_occurrences)
    store.add_canonicals(canonicals)
    return store


# ---------------------------------------------------------------------------
# AnalyticsStore empty state
# ---------------------------------------------------------------------------

class TestAnalyticsStoreEmpty:
    """Tests for an empty AnalyticsStore."""

    def test_query_dashboard_returns_zeros_when_empty(self) -> None:
        """A fresh store with no data should return all-zero totals."""
        store = AnalyticsStore()
        result = store.query_dashboard()

        assert isinstance(result, DashboardData)
        assert result.total_hours == 0.0
        assert result.total_priority == 0.0
        assert result.total_people_affected == 0
        assert result.total_constraints == 0
        assert result.rollups == []
        assert result.rollup_table == []
        assert result.top_constraints == []

    def test_query_dashboard_with_filters_returns_zeros_when_empty(self) -> None:
        """Applying filters to an empty store should still return zeros."""
        store = AnalyticsStore()
        filters = DashboardFilters(
            pyramid_tag=PyramidTag.CAPACITY,
            subsidiary=Subsidiary.AVC,
        )
        result = store.query_dashboard(filters)

        assert result.total_hours == 0.0
        assert result.total_constraints == 0


# ---------------------------------------------------------------------------
# add_occurrences / add_canonicals
# ---------------------------------------------------------------------------

class TestAddData:
    """Tests for adding occurrences and canonicals to the store."""

    def test_add_occurrences_makes_them_retrievable(self) -> None:
        """Occurrences added via add_occurrences should appear in unfiltered queries."""
        store = AnalyticsStore()
        occ = make_occurrence(
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        store.add_occurrences([occ])

        # Retrieve with no filter
        retrieved = store._filter_occurrences(DashboardFilters())
        assert len(retrieved) == 1
        assert retrieved[0].occurrence_id == occ.occurrence_id

    def test_add_multiple_occurrences(self) -> None:
        """Multiple calls to add_occurrences should accumulate."""
        store = AnalyticsStore()
        occ1 = make_occurrence(meeting_id="m1")
        occ2 = make_occurrence(meeting_id="m2")

        store.add_occurrences([occ1])
        store.add_occurrences([occ2])

        retrieved = store._filter_occurrences(DashboardFilters())
        assert len(retrieved) == 2

    def test_add_canonicals_makes_them_retrievable(self) -> None:
        """Canonicals added via add_canonicals should appear in unfiltered queries."""
        store = AnalyticsStore()
        occ = make_occurrence(
            meeting_id="m1",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        canonicals = canonicalize([occ])
        store.add_canonicals(canonicals)

        retrieved = store._filter_canonicals(DashboardFilters())
        assert len(retrieved) == 1
        assert retrieved[0].canonical_id == canonicals[0].canonical_id

    def test_add_multiple_canonicals_accumulates(self) -> None:
        """Multiple calls to add_canonicals should accumulate."""
        store = AnalyticsStore()

        occ1 = make_occurrence(
            meeting_id="m1",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
            reported_constraint="Overloaded team",
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
            reported_constraint="Slow approvals blocking delivery",
        )

        store.add_canonicals(canonicalize([occ1]))
        store.add_canonicals(canonicalize([occ2]))

        retrieved = store._filter_canonicals(DashboardFilters())
        assert len(retrieved) == 2


# ---------------------------------------------------------------------------
# _filter_occurrences
# ---------------------------------------------------------------------------

class TestFilterOccurrences:
    """Tests for _filter_occurrences with various dimension filters."""

    def test_filter_by_pyramid_tag(self) -> None:
        """Filtering by pyramid_tag should return only matching occurrences."""
        store = _build_store_with_data()
        filters = DashboardFilters(pyramid_tag=PyramidTag.CAPACITY)

        result = store._filter_occurrences(filters)

        # occ1, occ2, occ4 are Capacity; occ3 is Governance
        assert len(result) == 3
        for occ in result:
            assert occ.pyramid_tag == PyramidTag.CAPACITY

    def test_filter_by_pyramid_tag_no_match(self) -> None:
        """Filtering by a tag with no occurrences should return empty list."""
        store = _build_store_with_data()
        filters = DashboardFilters(pyramid_tag=PyramidTag.SYSTEMS)

        result = store._filter_occurrences(filters)
        assert result == []

    def test_filter_by_subsidiary(self) -> None:
        """Filtering by subsidiary should return only matching occurrences."""
        store = _build_store_with_data()
        filters = DashboardFilters(subsidiary=Subsidiary.AVC)

        result = store._filter_occurrences(filters)

        # occ1 and occ2 are AVC
        assert len(result) == 2
        for occ in result:
            assert occ.subsidiary == Subsidiary.AVC

    def test_filter_by_group(self) -> None:
        """Filtering by group should return only matching occurrences."""
        store = _build_store_with_data()
        filters = DashboardFilters(group=Group.PRODUCT)

        result = store._filter_occurrences(filters)

        # Only occ2 is Product
        assert len(result) == 1
        assert result[0].group == Group.PRODUCT

    def test_filter_by_seniority(self) -> None:
        """Filtering by seniority should return only matching occurrences."""
        store = _build_store_with_data()
        filters = DashboardFilters(seniority=Seniority.IC)

        result = store._filter_occurrences(filters)

        # occ1 and occ3 are IC
        assert len(result) == 2
        for occ in result:
            assert occ.seniority == Seniority.IC

    def test_filter_by_multiple_dimensions(self) -> None:
        """Combining multiple filters should apply all of them (AND logic)."""
        store = _build_store_with_data()
        filters = DashboardFilters(
            pyramid_tag=PyramidTag.CAPACITY,
            subsidiary=Subsidiary.AVC,
        )

        result = store._filter_occurrences(filters)

        # occ1 and occ2 are Capacity+AVC; occ4 is Capacity+Draftable
        assert len(result) == 2
        for occ in result:
            assert occ.pyramid_tag == PyramidTag.CAPACITY
            assert occ.subsidiary == Subsidiary.AVC

    def test_filter_by_tag_and_seniority(self) -> None:
        """Filtering by pyramid_tag and seniority together."""
        store = _build_store_with_data()
        filters = DashboardFilters(
            pyramid_tag=PyramidTag.CAPACITY,
            seniority=Seniority.IC,
        )

        result = store._filter_occurrences(filters)

        # Only occ1 is Capacity+IC
        assert len(result) == 1
        assert result[0].pyramid_tag == PyramidTag.CAPACITY
        assert result[0].seniority == Seniority.IC

    def test_no_filters_returns_all(self) -> None:
        """Empty filters should return all occurrences."""
        store = _build_store_with_data()
        result = store._filter_occurrences(DashboardFilters())
        assert len(result) == 4


# ---------------------------------------------------------------------------
# _filter_canonicals
# ---------------------------------------------------------------------------

class TestFilterCanonicals:
    """Tests for _filter_canonicals with pyramid_tag and confidence_level."""

    def test_filter_by_pyramid_tag(self) -> None:
        """Filtering canonicals by pyramid_tag should return only matching canonicals."""
        store = _build_store_with_data()
        filters = DashboardFilters(pyramid_tag=PyramidTag.GOVERNANCE)

        result = store._filter_canonicals(filters)

        assert len(result) >= 1
        for canon in result:
            assert canon.pyramid_tag == PyramidTag.GOVERNANCE

    def test_filter_by_confidence_level(self) -> None:
        """Filtering by confidence_level should return only matching canonicals."""
        store = _build_store_with_data()

        # The Governance canonical has 1 occurrence from 1 meeting, 0 artifacts
        # -> Unconfirmed
        filters = DashboardFilters(confidence_level=ConfidenceLevel.UNCONFIRMED)
        unconfirmed = store._filter_canonicals(filters)

        for canon in unconfirmed:
            assert canon.confidence_level == ConfidenceLevel.UNCONFIRMED

    def test_filter_by_tag_and_confidence(self) -> None:
        """Combining pyramid_tag and confidence_level filters."""
        store = _build_store_with_data()
        filters = DashboardFilters(
            pyramid_tag=PyramidTag.CAPACITY,
            confidence_level=ConfidenceLevel.UNCONFIRMED,
        )

        result = store._filter_canonicals(filters)

        for canon in result:
            assert canon.pyramid_tag == PyramidTag.CAPACITY
            assert canon.confidence_level == ConfidenceLevel.UNCONFIRMED

    def test_filter_returns_empty_for_nonexistent_tag(self) -> None:
        """Filtering by a tag that has no canonicals returns empty list."""
        store = _build_store_with_data()
        filters = DashboardFilters(pyramid_tag=PyramidTag.POLICY)

        result = store._filter_canonicals(filters)
        assert result == []

    def test_no_filters_returns_all_canonicals(self) -> None:
        """Empty filters should return all canonicals."""
        store = _build_store_with_data()
        result = store._filter_canonicals(DashboardFilters())

        # We have at least 2 canonicals (Capacity cluster + Governance cluster)
        assert len(result) >= 2


# ---------------------------------------------------------------------------
# query_dashboard with data
# ---------------------------------------------------------------------------

class TestQueryDashboardWithData:
    """Tests for query_dashboard when the store contains data."""

    def test_returns_nonzero_totals(self) -> None:
        """After adding occurrences and canonicals, totals should be nonzero."""
        store = _build_store_with_data()
        result = store.query_dashboard()

        assert isinstance(result, DashboardData)
        assert result.total_hours > 0.0
        assert result.total_priority > 0.0
        assert result.total_people_affected > 0
        assert result.total_constraints > 0

    def test_rollups_list_is_populated(self) -> None:
        """Dashboard result should include rollup entries."""
        store = _build_store_with_data()
        result = store.query_dashboard()

        assert len(result.rollups) > 0

    def test_rollup_table_is_populated(self) -> None:
        """Dashboard result should include rollup table rows."""
        store = _build_store_with_data()
        result = store.query_dashboard()

        assert len(result.rollup_table) > 0
        for row in result.rollup_table:
            assert row.pyramid_tag != ""
            assert row.pyramid_subtag != ""

    def test_top_constraints_are_populated(self) -> None:
        """Dashboard result should include top constraint drilldowns."""
        store = _build_store_with_data()
        result = store.query_dashboard()

        assert len(result.top_constraints) > 0

    def test_filtered_dashboard_reduces_totals(self) -> None:
        """Filtering should reduce totals compared to unfiltered."""
        store = _build_store_with_data()

        unfiltered = store.query_dashboard()
        filtered = store.query_dashboard(DashboardFilters(
            pyramid_tag=PyramidTag.GOVERNANCE,
        ))

        # Governance is a subset, so totals should be less than or equal
        assert filtered.total_hours <= unfiltered.total_hours
        assert filtered.total_constraints <= unfiltered.total_constraints

    def test_dashboard_totals_match_rollup_sums(self) -> None:
        """Total hours and priority in DashboardData should equal the sum of rollups."""
        store = _build_store_with_data()
        result = store.query_dashboard()

        expected_hours = sum(r.rollup_total_hours for r in result.rollups)
        expected_priority = sum(r.rollup_total_priority for r in result.rollups)

        assert result.total_hours == pytest.approx(expected_hours)
        assert result.total_priority == pytest.approx(expected_priority)


# ---------------------------------------------------------------------------
# drilldown
# ---------------------------------------------------------------------------

class TestDrilldown:
    """Tests for the drilldown method."""

    def test_drilldown_returns_subtag_drilldown(self) -> None:
        """Drilldown should return a SubtagDrilldown dataclass."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.CAPACITY,
            PyramidSubtag.WORKLOAD_LOAD,
        )

        assert isinstance(result, SubtagDrilldown)

    def test_drilldown_has_correct_tag_and_subtag(self) -> None:
        """The returned drilldown should carry the requested tag and subtag."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.CAPACITY,
            PyramidSubtag.WORKLOAD_LOAD,
        )

        assert result.pyramid_tag == PyramidTag.CAPACITY
        assert result.pyramid_subtag == PyramidSubtag.WORKLOAD_LOAD

    def test_drilldown_includes_evidence_samples(self) -> None:
        """Drilldown for a populated tag/subtag should include evidence samples."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.CAPACITY,
            PyramidSubtag.WORKLOAD_LOAD,
        )

        assert len(result.evidence_samples) > 0
        for quote in result.evidence_samples:
            assert isinstance(quote, str)
            assert len(quote) > 0

    def test_drilldown_includes_rollup(self) -> None:
        """Drilldown for a populated tag/subtag should include a rollup."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.CAPACITY,
            PyramidSubtag.WORKLOAD_LOAD,
        )

        assert result.rollup is not None
        assert result.rollup.rollup_total_hours > 0.0

    def test_drilldown_includes_top_canonicals(self) -> None:
        """Drilldown should include the top canonical constraints for that subtag."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.CAPACITY,
            PyramidSubtag.WORKLOAD_LOAD,
        )

        assert len(result.top_canonicals) > 0
        for canon in result.top_canonicals:
            assert canon.pyramid_tag == PyramidTag.CAPACITY
            assert canon.pyramid_subtag == PyramidSubtag.WORKLOAD_LOAD

    def test_drilldown_no_data_returns_empty(self) -> None:
        """Drilldown for a tag/subtag with no data should return empty results."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.POLICY,
            PyramidSubtag.COMPLIANCE_OVERHEAD,
        )

        assert isinstance(result, SubtagDrilldown)
        assert result.pyramid_tag == PyramidTag.POLICY
        assert result.pyramid_subtag == PyramidSubtag.COMPLIANCE_OVERHEAD
        assert result.rollup is None
        assert result.top_canonicals == []
        assert result.evidence_samples == []

    def test_drilldown_governance_subtag(self) -> None:
        """Drilldown for Governance/ApprovalLatency should return the single canonical."""
        store = _build_store_with_data()
        result = store.drilldown(
            PyramidTag.GOVERNANCE,
            PyramidSubtag.APPROVAL_LATENCY,
        )

        assert result.pyramid_tag == PyramidTag.GOVERNANCE
        assert len(result.top_canonicals) >= 1
        assert len(result.evidence_samples) >= 1

    def test_drilldown_on_empty_store(self) -> None:
        """Drilldown on a completely empty store should return empty results."""
        store = AnalyticsStore()
        result = store.drilldown(
            PyramidTag.CAPACITY,
            PyramidSubtag.WORKLOAD_LOAD,
        )

        assert result.rollup is None
        assert result.top_canonicals == []
        assert result.evidence_samples == []


# ---------------------------------------------------------------------------
# list_occurrences (B1: Draft discovery)
# ---------------------------------------------------------------------------

class TestListOccurrences:
    """Tests for the list_occurrences method with draft/published filtering."""

    def test_list_published_only_by_default(self) -> None:
        """Without include_drafts, only Published occurrences are returned."""
        store = AnalyticsStore()
        pub = make_occurrence(meeting_id="m1", status=OccurrenceStatus.PUBLISHED)
        draft = make_occurrence(meeting_id="m2", status=OccurrenceStatus.DRAFT)
        store.add_occurrences([pub, draft])

        result = store.list_occurrences(DashboardFilters())
        assert len(result) == 1
        assert result[0].status == "Published"

    def test_list_with_include_drafts(self) -> None:
        """include_drafts=True returns both Draft and Published."""
        store = AnalyticsStore()
        pub = make_occurrence(meeting_id="m1", status=OccurrenceStatus.PUBLISHED)
        draft = make_occurrence(meeting_id="m2", status=OccurrenceStatus.DRAFT)
        store.add_occurrences([pub, draft])

        result = store.list_occurrences(DashboardFilters(), include_drafts=True)
        assert len(result) == 2
        statuses = {r.status for r in result}
        assert statuses == {"Published", "Draft"}

    def test_list_with_status_filter_draft(self) -> None:
        """Filtering by Draft status with include_drafts returns only drafts."""
        store = AnalyticsStore()
        pub = make_occurrence(meeting_id="m1", status=OccurrenceStatus.PUBLISHED)
        draft = make_occurrence(meeting_id="m2", status=OccurrenceStatus.DRAFT)
        store.add_occurrences([pub, draft])

        filters = DashboardFilters(status=OccurrenceStatus.DRAFT)
        result = store.list_occurrences(filters, include_drafts=True)
        assert len(result) == 1
        assert result[0].status == "Draft"

    def test_list_returns_occurrence_list_items(self) -> None:
        """Returned items should be OccurrenceListItem dataclass instances."""
        store = AnalyticsStore()
        occ = make_occurrence(meeting_id="m1")
        store.add_occurrences([occ])

        result = store.list_occurrences(DashboardFilters())
        assert len(result) == 1
        item = result[0]
        assert isinstance(item, OccurrenceListItem)
        assert item.meeting_id == "m1"
        assert item.occurrence_id == str(occ.occurrence_id)

    def test_list_respects_tag_filter(self) -> None:
        """Tag filter should be applied to occurrence list."""
        store = AnalyticsStore()
        cap = make_occurrence(
            meeting_id="m1",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        gov = make_occurrence(
            meeting_id="m2",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        store.add_occurrences([cap, gov])

        filters = DashboardFilters(pyramid_tag=PyramidTag.CAPACITY)
        result = store.list_occurrences(filters)
        assert len(result) == 1
        assert result[0].pyramid_tag == "Capacity"

    def test_list_empty_store(self) -> None:
        """Empty store returns empty list."""
        store = AnalyticsStore()
        result = store.list_occurrences(DashboardFilters())
        assert result == []


# ---------------------------------------------------------------------------
# Canonical rename + alias (B4)
# ---------------------------------------------------------------------------

class TestCanonicalRenameAlias:
    """Tests for rename_canonical and add_alias on AnalyticsStore."""

    def _store_with_canonical(self) -> tuple[AnalyticsStore, str]:
        """Create a store with one canonical and return (store, canonical_id)."""
        store = AnalyticsStore()
        occ = make_occurrence(
            meeting_id="m1",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        store.add_occurrences([occ])
        canonicals = canonicalize([occ])
        store.add_canonicals(canonicals)
        return store, str(canonicals[0].canonical_id)

    def test_rename_updates_title_and_key(self) -> None:
        store, cid = self._store_with_canonical()
        canon_before = store.find_canonical(cid)
        old_key = canon_before.stable_key

        result = store.rename_canonical(cid, "Overloaded engineering team")
        assert result is not None
        assert result.title == "Overloaded engineering team"
        assert result.stable_key != old_key

    def test_rename_404_returns_none(self) -> None:
        store, _ = self._store_with_canonical()
        result = store.rename_canonical("nonexistent-id", "New title")
        assert result is None

    def test_add_alias(self) -> None:
        store, cid = self._store_with_canonical()
        result = store.add_alias(cid, "Team overload")
        assert result is not None
        assert "Team overload" in result.canonical_aliases

    def test_add_alias_deduplicates(self) -> None:
        store, cid = self._store_with_canonical()
        store.add_alias(cid, "Team overload")
        store.add_alias(cid, "Team overload")
        canon = store.find_canonical(cid)
        assert canon.canonical_aliases.count("Team overload") == 1

    def test_add_alias_404_returns_none(self) -> None:
        store, _ = self._store_with_canonical()
        result = store.add_alias("nonexistent-id", "Alias")
        assert result is None

    def test_find_canonical_returns_correct_one(self) -> None:
        store, cid = self._store_with_canonical()
        canon = store.find_canonical(cid)
        assert canon is not None
        assert str(canon.canonical_id) == cid

    def test_find_canonical_returns_none_for_missing(self) -> None:
        store, _ = self._store_with_canonical()
        assert store.find_canonical("missing-id") is None


# ---------------------------------------------------------------------------
# Canonical merge (B5)
# ---------------------------------------------------------------------------

class TestCanonicalMerge:
    """Tests for merge_canonicals on AnalyticsStore."""

    def _store_with_two_canonicals(self) -> tuple[AnalyticsStore, str, str]:
        """Create a store with two canonicals (same tag/subtag) and their occurrences."""
        store = AnalyticsStore()
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Slow approvals",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Unclear decision rights",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        store.add_occurrences([occ1, occ2])
        canon1 = canonicalize([occ1])
        canon2 = canonicalize([occ2])
        store.add_canonicals(canon1 + canon2)
        return store, str(canon1[0].canonical_id), str(canon2[0].canonical_id)

    def test_merge_two_canonicals(self) -> None:
        store, cid1, cid2 = self._store_with_two_canonicals()
        assert len(store._canonicals) == 2

        result = store.merge_canonicals([cid2], cid1)
        assert result is not None
        assert len(store._canonicals) == 1
        assert len(result.occurrence_ids) == 2

    def test_merge_recomputes_metrics(self) -> None:
        store, cid1, cid2 = self._store_with_two_canonicals()
        target_before = store.find_canonical(cid1)
        hours_before = target_before.total_hours_lost

        result = store.merge_canonicals([cid2], cid1)
        assert result.total_hours_lost > hours_before

    def test_merge_source_removed(self) -> None:
        store, cid1, cid2 = self._store_with_two_canonicals()
        store.merge_canonicals([cid2], cid1)
        assert store.find_canonical(cid2) is None

    def test_merge_preserves_target_identity(self) -> None:
        store, cid1, cid2 = self._store_with_two_canonicals()
        target_before = store.find_canonical(cid1)
        old_key = target_before.stable_key

        result = store.merge_canonicals([cid2], cid1)
        assert str(result.canonical_id) == cid1
        assert result.stable_key == old_key

    def test_merge_adds_source_title_as_alias(self) -> None:
        store, cid1, cid2 = self._store_with_two_canonicals()
        source_title = store.find_canonical(cid2).title

        result = store.merge_canonicals([cid2], cid1)
        assert source_title in result.canonical_aliases

    def test_merge_404_missing_target(self) -> None:
        store, cid1, cid2 = self._store_with_two_canonicals()
        result = store.merge_canonicals([cid2], "nonexistent")
        assert result is None

    def test_merge_no_sources_returns_target_unchanged(self) -> None:
        store, target_id, _ = self._store_with_two_canonicals()
        result = store.merge_canonicals([], target_id)
        assert result is not None
        assert len(store._canonicals) == 2


# ---------------------------------------------------------------------------
# Canonical split (B5)
# ---------------------------------------------------------------------------

class TestCanonicalSplit:
    """Tests for split_canonical on AnalyticsStore."""

    def _store_with_multi_occ_canonical(self) -> tuple[AnalyticsStore, str, list[str]]:
        """Create a store with one canonical containing two occurrences."""
        store = AnalyticsStore()
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Slow approval process delays",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Slow approval process issues",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        store.add_occurrences([occ1, occ2])
        canons = canonicalize([occ1, occ2])
        # Both should cluster into 1 canonical (similar text)
        assert len(canons) == 1, f"Expected 1 canonical, got {len(canons)}"
        store.add_canonicals(canons)
        cid = str(canons[0].canonical_id)
        occ_ids = [str(oid) for oid in canons[0].occurrence_ids]
        return store, cid, occ_ids

    def test_split_creates_new_canonical(self) -> None:
        store, cid, occ_ids = self._store_with_multi_occ_canonical()
        assert len(store._canonicals) == 1

        result = store.split_canonical(cid, [occ_ids[1]], "Engineering approvals")
        assert result is not None
        original, new = result
        assert len(store._canonicals) == 2
        assert new.title == "Engineering approvals"

    def test_split_recomputes_both(self) -> None:
        store, cid, occ_ids = self._store_with_multi_occ_canonical()
        result = store.split_canonical(cid, [occ_ids[1]], "Engineering approvals")
        assert result is not None
        original, new = result
        assert len(original.occurrence_ids) == 1
        assert len(new.occurrence_ids) == 1

    def test_split_new_has_stable_key(self) -> None:
        store, cid, occ_ids = self._store_with_multi_occ_canonical()
        result = store.split_canonical(cid, [occ_ids[1]], "Engineering approvals")
        assert result is not None
        _original, new = result
        assert new.stable_key is not None
        assert len(new.stable_key) == 16

    def test_split_404_missing(self) -> None:
        store, _, _ = self._store_with_multi_occ_canonical()
        result = store.split_canonical("nonexistent", ["occ-1"], "New title")
        assert result is None

    def test_split_invalid_occurrence_ids(self) -> None:
        store, cid, _ = self._store_with_multi_occ_canonical()
        result = store.split_canonical(cid, ["invalid-occ-id"], "New title")
        assert result is None

    def test_split_cannot_extract_all(self) -> None:
        """Splitting all occurrences should fail (original would be empty)."""
        store, cid, occ_ids = self._store_with_multi_occ_canonical()
        result = store.split_canonical(cid, occ_ids, "All extracted")
        assert result is None
