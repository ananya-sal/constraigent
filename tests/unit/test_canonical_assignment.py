"""Tests for incremental canonical assignment and stable key computation."""

from __future__ import annotations

import uuid

import pytest

from src.common.enums import (
    ConfidenceLevel,
    PyramidSubtag,
    PyramidTag,
    TrendLabel,
)
from src.common.schemas.canonical import CanonicalConstraint
from src.scoring.canonical_assignment import (
    _merge_distributions,
    assign_occurrences_incrementally,
)
from src.scoring.canonicalization import (
    _compute_stable_key,
    build_canonical,
    canonicalize,
    cluster_occurrences,
)
from tests.conftest import make_occurrence


# ---------------------------------------------------------------------------
# Stable key tests
# ---------------------------------------------------------------------------


class TestStableKey:
    """_compute_stable_key determinism and uniqueness."""

    def test_same_inputs_same_key(self):
        k1 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Too much work")
        k2 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Too much work")
        assert k1 == k2

    def test_case_insensitive_title(self):
        k1 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Too Much Work")
        k2 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "too much work")
        assert k1 == k2

    def test_different_tag_different_key(self):
        k1 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Too much work")
        k2 = _compute_stable_key(PyramidTag.STRUCTURE, PyramidSubtag.SILOS_COLLABORATION, "Too much work")
        assert k1 != k2

    def test_different_subtag_different_key(self):
        k1 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Too much work")
        k2 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.FOCUS_INTERRUPTIONS, "Too much work")
        assert k1 != k2

    def test_different_title_different_key(self):
        k1 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Too much work")
        k2 = _compute_stable_key(PyramidTag.CAPACITY, PyramidSubtag.WORKLOAD_LOAD, "Understaffed team")
        assert k1 != k2

    def test_key_is_16_hex_chars(self):
        k = _compute_stable_key(PyramidTag.GOVERNANCE, PyramidSubtag.DECISION_RIGHTS, "Unclear")
        assert len(k) == 16
        assert all(c in "0123456789abcdef" for c in k)

    def test_build_canonical_sets_stable_key(self):
        occ = make_occurrence(reported_constraint="Slow approvals")
        from src.scoring.canonicalization import ClusterCandidate

        cluster = ClusterCandidate(
            title="Slow approvals",
            pyramid_tag=occ.pyramid_tag,
            pyramid_subtag=occ.pyramid_subtag,
            occurrences=[occ],
        )
        canon = build_canonical(cluster)
        assert canon.stable_key is not None
        assert len(canon.stable_key) == 16


# ---------------------------------------------------------------------------
# Incremental assignment tests
# ---------------------------------------------------------------------------


def _make_canonical(
    title: str,
    tag: PyramidTag = PyramidTag.CAPACITY,
    subtag: PyramidSubtag = PyramidSubtag.WORKLOAD_LOAD,
    occurrence_ids: list | None = None,
    **kwargs,
) -> CanonicalConstraint:
    """Helper to build a CanonicalConstraint for tests."""
    stable_key = _compute_stable_key(tag, subtag, title)
    return CanonicalConstraint(
        canonical_id=uuid.uuid4(),
        title=title,
        pyramid_tag=tag,
        pyramid_subtag=subtag,
        occurrence_ids=occurrence_ids or [uuid.uuid4()],
        unique_reporter_count=kwargs.get("unique_reporter_count", 1),
        artifact_count=kwargs.get("artifact_count", 0),
        confidence_level=kwargs.get("confidence_level", ConfidenceLevel.UNCONFIRMED),
        confidence_multiplier=kwargs.get("confidence_multiplier", 0.7),
        total_hours_lost=kwargs.get("total_hours_lost", 4.0),
        base_priority_score=kwargs.get("base_priority_score", 4.0),
        canonical_priority_score=kwargs.get("canonical_priority_score", 2.8),
        stable_key=stable_key,
        trend_label=TrendLabel.FLAT,
    )


class TestIncrementalAssignment:
    """assign_occurrences_incrementally behavior."""

    def test_empty_new_returns_existing(self):
        existing = [_make_canonical("Too much work")]
        result = assign_occurrences_incrementally([], existing)
        assert len(result) == 1
        assert result[0].title == "Too much work"

    def test_cold_start_no_existing(self):
        """No existing canonicals → full clustering from scratch."""
        occ1 = make_occurrence(reported_constraint="Slow approvals")
        occ2 = make_occurrence(reported_constraint="Slow approval process")
        result = assign_occurrences_incrementally([occ1, occ2], [])
        # Should cluster into 1 canonical (similar text)
        assert len(result) == 1
        assert len(result[0].occurrence_ids) == 2

    def test_new_occ_matches_existing_canonical(self):
        """New occurrence with similar text joins existing canonical."""
        existing_canon = _make_canonical(
            "Too much work",
            unique_reporter_count=1,
            total_hours_lost=4.0,
            base_priority_score=4.0,
        )
        new_occ = make_occurrence(
            reported_constraint="Too much work on plate",
            meeting_id="meeting-002",
        )
        result = assign_occurrences_incrementally([new_occ], [existing_canon])
        assert len(result) == 1
        # Should have the original occurrence_id + the new one
        assert len(result[0].occurrence_ids) == 2
        assert result[0].total_hours_lost > existing_canon.total_hours_lost

    def test_unmatched_occ_creates_new_canonical(self):
        """Occurrence with different tag/subtag creates a new canonical."""
        existing_canon = _make_canonical("Too much work")
        new_occ = make_occurrence(
            reported_constraint="Tools are broken",
            pyramid_tag=PyramidTag.SYSTEMS,
            pyramid_subtag=PyramidSubtag.TOOL_FIT_ADOPTION,
        )
        result = assign_occurrences_incrementally([new_occ], [existing_canon])
        assert len(result) == 2

    def test_dissimilar_text_in_same_subtag_creates_new(self):
        """Even in same subtag, very different text creates a new canonical."""
        existing_canon = _make_canonical("Too much work")
        new_occ = make_occurrence(
            reported_constraint="Completely unrelated topic about policy",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        result = assign_occurrences_incrementally([new_occ], [existing_canon])
        # Should be 2 canonicals since the text is very different
        assert len(result) == 2

    def test_canonical_identity_preserved_across_runs(self):
        """Running twice with incremental data preserves canonical IDs."""
        occ1 = make_occurrence(reported_constraint="Slow approvals", meeting_id="m1")
        first_run = assign_occurrences_incrementally([occ1], [])
        assert len(first_run) == 1
        first_id = first_run[0].canonical_id
        first_key = first_run[0].stable_key

        # Second run with a new occurrence
        occ2 = make_occurrence(reported_constraint="Slow approval process", meeting_id="m2")
        second_run = assign_occurrences_incrementally([occ2], first_run)
        assert len(second_run) == 1
        # Canonical ID and stable_key should be preserved
        assert second_run[0].canonical_id == first_id
        assert second_run[0].stable_key == first_key

    def test_multiple_existing_canonicals_routing(self):
        """Occurrences get routed to the best matching canonical."""
        canon_a = _make_canonical(
            "Slow approval process",
            tag=PyramidTag.GOVERNANCE,
            subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        canon_b = _make_canonical(
            "Unclear decision rights",
            tag=PyramidTag.GOVERNANCE,
            subtag=PyramidSubtag.DECISION_RIGHTS,
        )
        new_occ = make_occurrence(
            reported_constraint="Approval process too slow",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        result = assign_occurrences_incrementally([new_occ], [canon_a, canon_b])
        # Should match canon_a (approval latency), not create new
        approval_canons = [c for c in result if c.pyramid_subtag == PyramidSubtag.APPROVAL_LATENCY]
        assert len(approval_canons) == 1
        assert len(approval_canons[0].occurrence_ids) == 2  # original + new


class TestMergeDistributions:
    """_merge_distributions combining evidence strength counts."""

    def test_merge_empty(self):
        assert _merge_distributions({}, {}) == {}

    def test_merge_one_empty(self):
        a = {"QuoteOnly": 3}
        assert _merge_distributions(a, {}) == {"QuoteOnly": 3}
        assert _merge_distributions({}, a) == {"QuoteOnly": 3}

    def test_merge_overlapping(self):
        a = {"QuoteOnly": 3, "MultiArtifact": 1}
        b = {"QuoteOnly": 2, "QuotePlusArtifact": 1}
        result = _merge_distributions(a, b)
        assert result == {"QuoteOnly": 5, "MultiArtifact": 1, "QuotePlusArtifact": 1}

    def test_merge_does_not_mutate_input(self):
        a = {"QuoteOnly": 1}
        b = {"QuoteOnly": 2}
        _merge_distributions(a, b)
        assert a == {"QuoteOnly": 1}
        assert b == {"QuoteOnly": 2}


# ---------------------------------------------------------------------------
# Alias matching in incremental assignment (B4)
# ---------------------------------------------------------------------------


class TestAliasMatching:
    """Verify that aliases are used for matching in incremental assignment."""

    def test_alias_matches_new_occurrence(self):
        """An alias on a canonical should match new occurrences with similar text."""
        canon = _make_canonical(
            "Slow approval workflow",
            tag=PyramidTag.GOVERNANCE,
            subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        # Add an alias that closely matches what the new occurrence says
        canon.canonical_aliases = ["Approval bottleneck causing delays"]

        new_occ = make_occurrence(
            reported_constraint="Approval bottleneck causing delays in delivery",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        result = assign_occurrences_incrementally([new_occ], [canon])
        # Should match via alias, not create a new canonical
        assert len(result) == 1
        assert len(result[0].occurrence_ids) == 2

    def test_alias_max_score_used(self):
        """When title similarity is low but alias similarity is high, match via alias."""
        canon = _make_canonical(
            "XYZ completely unrelated title",
            tag=PyramidTag.CAPACITY,
            subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        # Title won't match, but alias will
        canon.canonical_aliases = ["Too much work on the team"]

        new_occ = make_occurrence(
            reported_constraint="Too much work on the team right now",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        result = assign_occurrences_incrementally([new_occ], [canon])
        assert len(result) == 1  # matched via alias, not new canonical

    def test_no_alias_no_match_creates_new(self):
        """Without aliases, dissimilar title should create new canonical."""
        canon = _make_canonical(
            "XYZ completely unrelated title",
            tag=PyramidTag.CAPACITY,
            subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        # No aliases set

        new_occ = make_occurrence(
            reported_constraint="Too much work on the team right now",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
        )
        result = assign_occurrences_incrementally([new_occ], [canon])
        assert len(result) == 2  # no match, new canonical created


# ---------------------------------------------------------------------------
# Idempotence tests (B6)
# ---------------------------------------------------------------------------


class TestIdempotence:
    """Verify that canonicalization is idempotent and stable across runs."""

    def test_stable_keys_identical_across_runs(self):
        """Running canonicalize twice on the same data produces identical stable_keys."""
        occ1 = make_occurrence(reported_constraint="Slow approvals", meeting_id="m1")
        occ2 = make_occurrence(reported_constraint="Slow approval process", meeting_id="m2")

        run1 = canonicalize([occ1, occ2])
        run2 = canonicalize([occ1, occ2])

        assert len(run1) == len(run2)
        keys1 = sorted(c.stable_key for c in run1)
        keys2 = sorted(c.stable_key for c in run2)
        assert keys1 == keys2

    def test_canonical_scores_identical_across_runs(self):
        """Canonicalize twice → same scores."""
        occ1 = make_occurrence(
            reported_constraint="Too much work", meeting_id="m1",
            hours_lost=4.0, priority_score=4.0,
        )
        occ2 = make_occurrence(
            reported_constraint="Too much work on plate", meeting_id="m2",
            hours_lost=8.0, priority_score=8.0,
        )

        run1 = canonicalize([occ1, occ2])
        run2 = canonicalize([occ1, occ2])

        for c1, c2 in zip(
            sorted(run1, key=lambda c: c.stable_key),
            sorted(run2, key=lambda c: c.stable_key),
        ):
            assert c1.total_hours_lost == c2.total_hours_lost
            assert c1.base_priority_score == c2.base_priority_score
            assert c1.canonical_priority_score == c2.canonical_priority_score
            assert c1.confidence_level == c2.confidence_level

    def test_incremental_assignment_preserves_identity(self):
        """Three incremental runs should all preserve the same canonical identity."""
        occ1 = make_occurrence(reported_constraint="Slow approvals", meeting_id="m1")
        run1 = assign_occurrences_incrementally([occ1], [])
        first_id = run1[0].canonical_id
        first_key = run1[0].stable_key

        occ2 = make_occurrence(reported_constraint="Slow approval process", meeting_id="m2")
        run2 = assign_occurrences_incrementally([occ2], run1)
        assert run2[0].canonical_id == first_id
        assert run2[0].stable_key == first_key

        occ3 = make_occurrence(reported_constraint="Approval delays", meeting_id="m3")
        run3 = assign_occurrences_incrementally([occ3], run2)
        assert run3[0].canonical_id == first_id
        assert run3[0].stable_key == first_key

    def test_incremental_hours_accumulate(self):
        """Each incremental run should accumulate hours correctly."""
        occ1 = make_occurrence(
            reported_constraint="Slow approvals", meeting_id="m1",
            hours_lost=4.0, priority_score=4.0,
        )
        run1 = assign_occurrences_incrementally([occ1], [])
        hours_after_1 = run1[0].total_hours_lost

        occ2 = make_occurrence(
            reported_constraint="Slow approval process", meeting_id="m2",
            hours_lost=8.0, priority_score=8.0,
        )
        run2 = assign_occurrences_incrementally([occ2], run1)
        hours_after_2 = run2[0].total_hours_lost

        assert hours_after_2 == hours_after_1 + 8.0

    def test_cluster_occurrences_deterministic_cluster_count(self):
        """cluster_occurrences produces same number of clusters and sizes regardless of input order."""
        occ_a = make_occurrence(reported_constraint="Slow approvals", meeting_id="m1")
        occ_b = make_occurrence(reported_constraint="Slow approval process", meeting_id="m2")
        occ_c = make_occurrence(
            reported_constraint="Tools are broken",
            pyramid_tag=PyramidTag.SYSTEMS,
            pyramid_subtag=PyramidSubtag.TOOL_FIT_ADOPTION,
            meeting_id="m3",
        )

        clusters_abc = cluster_occurrences([occ_a, occ_b, occ_c])
        clusters_cba = cluster_occurrences([occ_c, occ_b, occ_a])

        # Same number of clusters
        assert len(clusters_abc) == len(clusters_cba)
        # Same cluster sizes (sorted)
        sizes_abc = sorted(len(c.occurrences) for c in clusters_abc)
        sizes_cba = sorted(len(c.occurrences) for c in clusters_cba)
        assert sizes_abc == sizes_cba
