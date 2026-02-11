"""Tests for the canonicalization engine.

Covers:
- text_similarity: identical strings, completely different strings, partial matches
- cluster_occurrences: grouping similar constraints, keeping different subtags separate
- build_canonical: correct totals, confidence derivation, evidence quotes
- canonicalize: full pipeline end-to-end with a small occurrence set
"""

from __future__ import annotations

import uuid

import pytest

from src.common.enums import (
    ArtifactType,
    ConfidenceLevel,
    EstimateConfidence,
    FrequencyBand,
    Group,
    Misdiagnosis,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
    TimeLostBand,
    TrendLabel,
    UrgencyFlag,
)
from src.common.schemas.occurrence import ArtifactLink, ConstraintOccurrence
from src.scoring.canonicalization import (
    ClusterCandidate,
    build_canonical,
    canonicalize,
    cluster_occurrences,
    text_similarity,
)


# ---------------------------------------------------------------------------
# Test fixture helper
# ---------------------------------------------------------------------------

def make_occurrence(
    *,
    meeting_id: str = "meeting-001",
    reported_constraint: str = "Approval process is too slow",
    observed_symptom: str = "Delays in feature releases",
    hypothesised_root_cause: str = "Hypothesis: too many approval layers",
    pyramid_tag: PyramidTag = PyramidTag.STRATEGY,
    pyramid_subtag: PyramidSubtag = PyramidSubtag.PRIORITIES,
    subsidiary: Subsidiary = Subsidiary.AVC,
    group: Group = Group.SOFTWARE_ENG,
    seniority: Seniority = Seniority.IC,
    time_lost_band: TimeLostBand = TimeLostBand.ONE_HOUR,
    frequency_band: FrequencyBand = FrequencyBand.WEEKLY,
    urgency_flags: frozenset[UrgencyFlag] | None = None,
    importance_multiplier: float = 1.0,
    occurrence_hours_lost: float = 4.0,
    occurrence_priority_score: float = 4.0,
    evidence_quote_redacted: str = "[PERSON] said the approval takes too long",
    artifact_links: list[ArtifactLink] | None = None,
) -> ConstraintOccurrence:
    """Create a ConstraintOccurrence with sensible defaults for testing.

    All required fields are pre-filled. Override any field by keyword argument.
    """
    if urgency_flags is None:
        urgency_flags = frozenset({UrgencyFlag.NONE})
    if artifact_links is None:
        artifact_links = []

    return ConstraintOccurrence(
        occurrence_id=uuid.uuid4(),
        meeting_id=meeting_id,
        segment_id=uuid.uuid4(),
        timecode_start_sec=0.0,
        timecode_end_sec=60.0,
        subsidiary=subsidiary,
        group=group,
        seniority=seniority,
        pyramid_tag=pyramid_tag,
        pyramid_subtag=pyramid_subtag,
        evidence_quote_redacted=evidence_quote_redacted,
        evidence_quote_timecode_sec=10.0,
        reported_constraint=reported_constraint,
        observed_symptom=observed_symptom,
        hypothesised_root_cause=hypothesised_root_cause,
        misdiagnosis=Misdiagnosis.UNSURE,
        time_lost_band=time_lost_band,
        frequency_band=frequency_band,
        urgency_flags=urgency_flags,
        importance_multiplier=importance_multiplier,
        estimate_confidence=EstimateConfidence.HIGH,
        artifact_links=artifact_links,
        occurrence_hours_lost=occurrence_hours_lost,
        occurrence_priority_score=occurrence_priority_score,
    )


# ---------------------------------------------------------------------------
# text_similarity tests
# ---------------------------------------------------------------------------

class TestTextSimilarity:
    """Tests for the text_similarity function."""

    def test_identical_strings_return_1(self) -> None:
        """Identical strings should have similarity of 1.0."""
        assert text_similarity("hello world", "hello world") == 1.0

    def test_identical_strings_case_insensitive(self) -> None:
        """Comparison should be case-insensitive, so same text different case = 1.0."""
        assert text_similarity("Hello World", "hello world") == 1.0

    def test_completely_different_strings_return_low(self) -> None:
        """Completely unrelated strings should return near 0.0."""
        score = text_similarity("abcdefgh", "zyxwvuts")
        assert score < 0.2

    def test_empty_strings_return_1(self) -> None:
        """Two empty strings should be considered identical."""
        assert text_similarity("", "") == 1.0

    def test_one_empty_one_nonempty_return_0(self) -> None:
        """An empty string vs a non-empty string should return 0.0."""
        assert text_similarity("", "something") == 0.0

    def test_partial_overlap(self) -> None:
        """Partially overlapping strings should return a score between 0 and 1."""
        score = text_similarity(
            "Approval process is too slow",
            "Approval process takes forever",
        )
        assert 0.0 < score < 1.0

    def test_very_similar_strings_above_threshold(self) -> None:
        """Very similar strings should score above the default clustering threshold (0.65)."""
        score = text_similarity(
            "Approval process is too slow",
            "The approval process is slow",
        )
        assert score >= 0.65

    def test_similarity_is_symmetric(self) -> None:
        """similarity(a, b) == similarity(b, a)."""
        a = "waiting for deployment pipeline"
        b = "deployment pipeline blocked"
        assert text_similarity(a, b) == text_similarity(b, a)


# ---------------------------------------------------------------------------
# cluster_occurrences tests
# ---------------------------------------------------------------------------

class TestClusterOccurrences:
    """Tests for the cluster_occurrences function."""

    def test_single_occurrence_creates_single_cluster(self) -> None:
        """One occurrence should create exactly one cluster."""
        occ = make_occurrence()
        clusters = cluster_occurrences([occ])
        assert len(clusters) == 1
        assert len(clusters[0].occurrences) == 1
        assert clusters[0].occurrences[0].occurrence_id == occ.occurrence_id

    def test_similar_constraints_grouped_together(self) -> None:
        """Occurrences with similar reported_constraint text should cluster together."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Approval process is too slow",
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="The approval process is slow",
        )
        clusters = cluster_occurrences([occ1, occ2])
        assert len(clusters) == 1
        assert len(clusters[0].occurrences) == 2

    def test_different_constraints_separate_clusters(self) -> None:
        """Occurrences with very different text should form separate clusters."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Approval process is too slow",
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Database performance degradation causing outages",
        )
        clusters = cluster_occurrences([occ1, occ2])
        assert len(clusters) == 2

    def test_different_subtags_keep_separate_even_if_similar_text(self) -> None:
        """Occurrences with different (tag, subtag) must stay in separate clusters,
        even when the reported_constraint text is identical."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Process is too slow",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Process is too slow",
            pyramid_tag=PyramidTag.WAYS_OF_WORKING,
            pyramid_subtag=PyramidSubtag.HANDOFFS,
        )
        clusters = cluster_occurrences([occ1, occ2])
        assert len(clusters) == 2

        # Verify each cluster has the correct tag
        tags = {c.pyramid_tag for c in clusters}
        assert PyramidTag.GOVERNANCE in tags
        assert PyramidTag.WAYS_OF_WORKING in tags

    def test_different_tags_same_text_separate(self) -> None:
        """Same subtag text but different tags -> separate clusters."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Unclear ownership",
            pyramid_tag=PyramidTag.STRUCTURE,
            pyramid_subtag=PyramidSubtag.OWNERSHIP_GAPS_OVERLAP,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Unclear ownership of tasks",
            pyramid_tag=PyramidTag.CAPABILITY,
            pyramid_subtag=PyramidSubtag.ROLE_CLARITY,
        )
        clusters = cluster_occurrences([occ1, occ2])
        assert len(clusters) == 2

    def test_empty_input_returns_empty_clusters(self) -> None:
        """No occurrences -> no clusters."""
        clusters = cluster_occurrences([])
        assert clusters == []

    def test_three_similar_occurrences_one_cluster(self) -> None:
        """Three similar occurrences in the same subtag should cluster together."""
        occs = [
            make_occurrence(
                meeting_id=f"m{i}",
                reported_constraint=text,
            )
            for i, text in enumerate([
                "Approval process is too slow",
                "The approval process is really slow",
                "The approval process takes too long",
            ])
        ]
        clusters = cluster_occurrences(occs)
        assert len(clusters) == 1
        assert len(clusters[0].occurrences) == 3

    def test_custom_threshold(self) -> None:
        """A very high threshold should force even similar texts into separate clusters."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Approval process is too slow",
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="The approval process is slow",
        )
        # With threshold=1.0 only exact matches cluster
        clusters = cluster_occurrences([occ1, occ2], similarity_threshold=1.0)
        assert len(clusters) == 2


# ---------------------------------------------------------------------------
# build_canonical tests
# ---------------------------------------------------------------------------

class TestBuildCanonical:
    """Tests for build_canonical which converts a ClusterCandidate into a CanonicalConstraint."""

    def test_single_occurrence_canonical(self) -> None:
        """Single-occurrence cluster should compute correct totals."""
        occ = make_occurrence(
            meeting_id="m1",
            occurrence_hours_lost=4.0,
            occurrence_priority_score=6.0,
            evidence_quote_redacted="[PERSON] said X",
        )
        cluster = ClusterCandidate(
            title="Test constraint",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrences=[occ],
        )
        canonical = build_canonical(cluster)

        assert canonical.title == "Test constraint"
        assert canonical.pyramid_tag == PyramidTag.STRATEGY
        assert canonical.pyramid_subtag == PyramidSubtag.PRIORITIES
        assert len(canonical.occurrence_ids) == 1
        assert canonical.unique_reporter_count == 1
        assert canonical.artifact_count == 0
        assert canonical.total_hours_lost == 4.0
        assert canonical.base_priority_score == 6.0
        # R=1, A=0 -> Unconfirmed (0.7)
        assert canonical.confidence_level == ConfidenceLevel.UNCONFIRMED
        assert canonical.confidence_multiplier == 0.7
        assert canonical.canonical_priority_score == pytest.approx(6.0 * 0.7)
        assert canonical.top_evidence_quotes == ["[PERSON] said X"]

    def test_multiple_occurrences_sums_correctly(self) -> None:
        """Multiple occurrences should sum hours and priority, and count unique reporters."""
        occ1 = make_occurrence(
            meeting_id="m1",
            occurrence_hours_lost=4.0,
            occurrence_priority_score=6.0,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            occurrence_hours_lost=8.0,
            occurrence_priority_score=12.0,
        )
        occ3 = make_occurrence(
            meeting_id="m3",
            occurrence_hours_lost=2.0,
            occurrence_priority_score=3.0,
        )
        cluster = ClusterCandidate(
            title="Slow approvals",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrences=[occ1, occ2, occ3],
        )
        canonical = build_canonical(cluster)

        assert canonical.unique_reporter_count == 3  # 3 unique meeting_ids
        assert canonical.total_hours_lost == pytest.approx(14.0)
        assert canonical.base_priority_score == pytest.approx(21.0)
        # R=3, A=0 -> MultiSourceConfirmed (1.2)
        assert canonical.confidence_level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert canonical.confidence_multiplier == 1.2
        assert canonical.canonical_priority_score == pytest.approx(21.0 * 1.2)

    def test_artifacts_counted_across_occurrences(self) -> None:
        """Artifact count should sum across all occurrences in the cluster."""
        occ1 = make_occurrence(
            meeting_id="m1",
            artifact_links=[
                ArtifactLink(artifact_type=ArtifactType.NOTION, url="https://notion.so/page1"),
            ],
        )
        occ2 = make_occurrence(
            meeting_id="m1",  # Same meeting = 1 unique reporter
            artifact_links=[
                ArtifactLink(artifact_type=ArtifactType.ZENDESK, url="https://zendesk.com/t1"),
                ArtifactLink(artifact_type=ArtifactType.OTHER, url="https://example.com/doc"),
            ],
        )
        cluster = ClusterCandidate(
            title="Test",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrences=[occ1, occ2],
        )
        canonical = build_canonical(cluster)

        assert canonical.unique_reporter_count == 1  # same meeting_id
        assert canonical.artifact_count == 3  # 1 + 2
        # R=1, A=3: A>=2 -> MultiSourceConfirmed
        assert canonical.confidence_level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED

    def test_evidence_quotes_limited_to_10(self) -> None:
        """top_evidence_quotes should contain at most 10 quotes."""
        occs = [
            make_occurrence(
                meeting_id=f"m{i}",
                evidence_quote_redacted=f"Quote number {i}",
            )
            for i in range(15)
        ]
        cluster = ClusterCandidate(
            title="Many quotes",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrences=occs,
        )
        canonical = build_canonical(cluster)
        assert len(canonical.top_evidence_quotes) == 10

    def test_trend_defaults_to_flat(self) -> None:
        """New canonicals should have flat trend."""
        occ = make_occurrence()
        cluster = ClusterCandidate(
            title="Test",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrences=[occ],
        )
        canonical = build_canonical(cluster)
        assert canonical.trend_label == TrendLabel.FLAT
        assert canonical.week_over_week_delta == 0.0


# ---------------------------------------------------------------------------
# canonicalize full pipeline
# ---------------------------------------------------------------------------

class TestCanonicalizePipeline:
    """End-to-end tests for the full canonicalize pipeline."""

    def test_empty_input(self) -> None:
        """No occurrences -> no canonical constraints."""
        result = canonicalize([])
        assert result == []

    def test_single_occurrence_pipeline(self) -> None:
        """One occurrence -> one canonical constraint."""
        occ = make_occurrence(meeting_id="m1")
        result = canonicalize([occ])
        assert len(result) == 1
        assert result[0].occurrence_ids == [occ.occurrence_id]

    def test_two_similar_occurrences_merge(self) -> None:
        """Two similar occurrences in the same subtag -> one canonical."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Approval process is too slow",
            occurrence_hours_lost=4.0,
            occurrence_priority_score=6.0,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="The approval process is slow",
            occurrence_hours_lost=8.0,
            occurrence_priority_score=12.0,
        )
        result = canonicalize([occ1, occ2])
        assert len(result) == 1

        canonical = result[0]
        assert len(canonical.occurrence_ids) == 2
        assert canonical.unique_reporter_count == 2
        assert canonical.total_hours_lost == pytest.approx(12.0)
        assert canonical.base_priority_score == pytest.approx(18.0)
        # R=2, A=0 -> Confirmed (1.0)
        assert canonical.confidence_level == ConfidenceLevel.CONFIRMED
        assert canonical.canonical_priority_score == pytest.approx(18.0)

    def test_different_subtags_stay_separate(self) -> None:
        """Occurrences in different subtags produce separate canonicals."""
        occ1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Blocked by approvals",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
        )
        occ2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Blocked by approvals",
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.DECISION_RIGHTS,
        )
        result = canonicalize([occ1, occ2])
        assert len(result) == 2

    def test_mixed_occurrences_correct_clustering(self) -> None:
        """Mix of similar and different occurrences clusters correctly."""
        # Group A: two similar occurrences under Strategy/Priorities
        occ_a1 = make_occurrence(
            meeting_id="m1",
            reported_constraint="Unclear strategic priorities",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrence_hours_lost=4.0,
            occurrence_priority_score=4.0,
        )
        occ_a2 = make_occurrence(
            meeting_id="m2",
            reported_constraint="Strategic priorities are unclear",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrence_hours_lost=8.0,
            occurrence_priority_score=8.0,
        )

        # Group B: one occurrence under Capacity/WorkloadLoad
        occ_b1 = make_occurrence(
            meeting_id="m3",
            reported_constraint="Team is overloaded with too many projects",
            pyramid_tag=PyramidTag.CAPACITY,
            pyramid_subtag=PyramidSubtag.WORKLOAD_LOAD,
            occurrence_hours_lost=16.0,
            occurrence_priority_score=24.0,
        )

        # Group C: one occurrence under Strategy/Priorities but different text
        occ_c1 = make_occurrence(
            meeting_id="m4",
            reported_constraint="Deployment pipeline breaks constantly",
            pyramid_tag=PyramidTag.STRATEGY,
            pyramid_subtag=PyramidSubtag.PRIORITIES,
            occurrence_hours_lost=2.0,
            occurrence_priority_score=3.0,
        )

        result = canonicalize([occ_a1, occ_a2, occ_b1, occ_c1])

        # Expect 3 canonicals:
        # 1. Strategy/Priorities cluster of occ_a1 + occ_a2 (similar text)
        # 2. Capacity/WorkloadLoad with occ_b1
        # 3. Strategy/Priorities with occ_c1 (different text from group A)
        assert len(result) == 3

        # Find the merged cluster (should have 2 occurrences)
        merged = [c for c in result if len(c.occurrence_ids) == 2]
        assert len(merged) == 1
        assert merged[0].total_hours_lost == pytest.approx(12.0)
        assert merged[0].base_priority_score == pytest.approx(12.0)

        # Capacity cluster
        capacity_clusters = [
            c for c in result if c.pyramid_tag == PyramidTag.CAPACITY
        ]
        assert len(capacity_clusters) == 1
        assert capacity_clusters[0].total_hours_lost == pytest.approx(16.0)

    def test_all_occurrences_accounted_for(self) -> None:
        """Every input occurrence must appear in exactly one canonical."""
        occs = [
            make_occurrence(
                meeting_id=f"m{i}",
                reported_constraint=f"Constraint variant {i % 3}",
            )
            for i in range(10)
        ]
        result = canonicalize(occs)

        # Collect all occurrence_ids across all canonicals
        all_ids = []
        for canonical in result:
            all_ids.extend(canonical.occurrence_ids)

        input_ids = {occ.occurrence_id for occ in occs}
        result_ids = set(all_ids)

        # Every input ID must appear in the result
        assert input_ids == result_ids
        # No duplicates
        assert len(all_ids) == len(result_ids)
