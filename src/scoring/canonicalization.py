"""Canonicalization engine — clusters occurrences into canonical constraints.

V0 strategy: rule-based grouping by (pyramid_tag, pyramid_subtag) + text
similarity on reported_constraint. HR can merge/split later (audited).

V1 will upgrade to embedding-based clustering.
"""

from __future__ import annotations

import hashlib
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from src.common.enums import ConfidenceLevel, PyramidSubtag, PyramidTag, TrendLabel
from src.common.schemas.canonical import CanonicalConstraint
from src.common.schemas.occurrence import ConstraintOccurrence
from src.scoring.confidence import CONFIDENCE_MULTIPLIERS, derive_confidence


@dataclass
class ClusterCandidate:
    """Intermediate representation during clustering."""

    title: str
    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag
    occurrences: list[ConstraintOccurrence] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Text similarity (V0 — SequenceMatcher; V1 → embeddings)
# ---------------------------------------------------------------------------

def text_similarity(a: str, b: str) -> float:
    """Compute normalized similarity between two strings (0.0–1.0)."""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def _compute_stable_key(
    pyramid_tag: PyramidTag,
    pyramid_subtag: PyramidSubtag,
    title: str,
) -> str:
    """Compute a deterministic stable key for a canonical constraint.

    The key is derived from the pyramid tag, subtag, and lowercased title.
    Returns a 16-character hex string (first 16 chars of SHA-256).
    """
    raw = f"{pyramid_tag.value}|{pyramid_subtag.value}|{title.lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Clustering
# ---------------------------------------------------------------------------

DEFAULT_SIMILARITY_THRESHOLD = 0.65


def cluster_occurrences(
    occurrences: list[ConstraintOccurrence],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> list[ClusterCandidate]:
    """Group occurrences into cluster candidates.

    Algorithm:
    1. Partition by (pyramid_tag, pyramid_subtag).
    2. Within each partition, greedily cluster by text similarity of
       reported_constraint. If similarity >= threshold, merge into
       existing cluster; otherwise start a new cluster.
    """
    # Partition by taxonomy
    partitions: dict[tuple[PyramidTag, PyramidSubtag], list[ConstraintOccurrence]] = (
        defaultdict(list)
    )
    for occ in occurrences:
        key = (occ.pyramid_tag, occ.pyramid_subtag)
        partitions[key].append(occ)

    clusters: list[ClusterCandidate] = []

    for (tag, subtag), partition in partitions.items():
        partition_clusters: list[ClusterCandidate] = []

        for occ in partition:
            best_match: ClusterCandidate | None = None
            best_score = 0.0

            for cluster in partition_clusters:
                score = text_similarity(occ.reported_constraint, cluster.title)
                if score > best_score:
                    best_score = score
                    best_match = cluster

            if best_match is not None and best_score >= similarity_threshold:
                best_match.occurrences.append(occ)
            else:
                # New cluster — use this occurrence's reported_constraint as title
                new_cluster = ClusterCandidate(
                    title=occ.reported_constraint,
                    pyramid_tag=tag,
                    pyramid_subtag=subtag,
                    occurrences=[occ],
                )
                partition_clusters.append(new_cluster)

        clusters.extend(partition_clusters)

    return clusters


# ---------------------------------------------------------------------------
# Build CanonicalConstraint from cluster
# ---------------------------------------------------------------------------

def build_canonical(cluster: ClusterCandidate) -> CanonicalConstraint:
    """Convert a ClusterCandidate into a fully scored CanonicalConstraint."""
    occurrence_ids = [occ.occurrence_id for occ in cluster.occurrences]

    # Unique reporters = unique (meeting_id) as proxy for unique employees
    # In production, this would resolve to unique employee_person_id via Meeting lookup
    unique_meetings = {occ.meeting_id for occ in cluster.occurrences}
    unique_reporter_count = len(unique_meetings)

    # Artifact count across all occurrences
    artifact_count = sum(len(occ.artifact_links) for occ in cluster.occurrences)

    # Totals
    total_hours = sum(occ.occurrence_hours_lost for occ in cluster.occurrences)
    base_priority = sum(occ.occurrence_priority_score for occ in cluster.occurrences)

    # Confidence
    conf = derive_confidence(unique_reporter_count, artifact_count)
    canonical_priority = base_priority * conf.multiplier

    # Top evidence quotes (up to 10)
    top_quotes = [
        occ.evidence_quote_redacted
        for occ in cluster.occurrences
        if occ.evidence_quote_redacted
    ][:10]

    stable_key = _compute_stable_key(cluster.pyramid_tag, cluster.pyramid_subtag, cluster.title)

    return CanonicalConstraint(
        canonical_id=uuid.uuid4(),
        title=cluster.title,
        pyramid_tag=cluster.pyramid_tag,
        pyramid_subtag=cluster.pyramid_subtag,
        occurrence_ids=occurrence_ids,
        unique_reporter_count=unique_reporter_count,
        artifact_count=artifact_count,
        confidence_level=conf.level,
        confidence_multiplier=conf.multiplier,
        total_hours_lost=total_hours,
        base_priority_score=base_priority,
        canonical_priority_score=canonical_priority,
        top_evidence_quotes=top_quotes,
        stable_key=stable_key,
        week_over_week_delta=0.0,
        trend_label=TrendLabel.FLAT,
    )


def recompute_canonical_metrics(
    canonical: CanonicalConstraint,
    occurrences: list[ConstraintOccurrence],
) -> CanonicalConstraint:
    """Recompute all derived metrics on a canonical from its occurrences.

    Used after merge/split operations to ensure metrics are consistent.
    Preserves canonical_id, title, pyramid_tag/subtag, stable_key, and aliases.
    """
    occurrence_ids = [occ.occurrence_id for occ in occurrences]
    unique_meetings = {occ.meeting_id for occ in occurrences}
    unique_reporter_count = len(unique_meetings)
    artifact_count = sum(len(occ.artifact_links) for occ in occurrences)

    total_hours = sum(occ.occurrence_hours_lost for occ in occurrences)
    base_priority = sum(occ.occurrence_priority_score for occ in occurrences)

    conf = derive_confidence(unique_reporter_count, artifact_count)
    canonical_priority = base_priority * conf.multiplier

    top_quotes = [
        occ.evidence_quote_redacted
        for occ in occurrences
        if occ.evidence_quote_redacted
    ][:10]

    # Recompute evidence strength distribution
    from collections import Counter
    strength_dist: dict[str, int] = dict(
        Counter(occ.evidence_strength.value for occ in occurrences)
    )

    return canonical.model_copy(update={
        "occurrence_ids": occurrence_ids,
        "unique_reporter_count": unique_reporter_count,
        "artifact_count": artifact_count,
        "confidence_level": conf.level,
        "confidence_multiplier": conf.multiplier,
        "total_hours_lost": total_hours,
        "base_priority_score": base_priority,
        "canonical_priority_score": canonical_priority,
        "top_evidence_quotes": top_quotes,
        "evidence_strength_distribution": strength_dist,
    })


def canonicalize(
    occurrences: list[ConstraintOccurrence],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> list[CanonicalConstraint]:
    """Full pipeline: cluster occurrences → build canonical constraints."""
    clusters = cluster_occurrences(occurrences, similarity_threshold)
    return [build_canonical(c) for c in clusters]
