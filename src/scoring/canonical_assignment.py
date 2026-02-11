"""Incremental canonical assignment — stable identity across runs.

Instead of re-clustering everything from scratch (which produces new canonical IDs),
this module matches new occurrences against existing canonicals first, only clustering
unmatched leftovers into new canonicals.

This ensures:
- Existing canonical IDs and stable_keys persist across runs
- New occurrences attach to existing canonicals when appropriate
- Trend charts and analytics remain stable over time
"""

from __future__ import annotations

from collections import defaultdict

from src.common.enums import PyramidSubtag, PyramidTag
from src.common.schemas.canonical import CanonicalConstraint
from src.common.schemas.occurrence import ConstraintOccurrence
from src.scoring.canonicalization import (
    ClusterCandidate,
    DEFAULT_SIMILARITY_THRESHOLD,
    build_canonical,
    cluster_occurrences,
    text_similarity,
)


def assign_occurrences_incrementally(
    new_occurrences: list[ConstraintOccurrence],
    existing_canonicals: list[CanonicalConstraint],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> list[CanonicalConstraint]:
    """Assign new occurrences to existing canonicals or create new ones.

    Algorithm:
    1. Partition new occurrences by (tag, subtag).
    2. For each new occurrence, find the best-matching existing canonical
       in the same (tag, subtag) partition by text similarity.
    3. If match >= threshold → append occurrence to that canonical.
    4. Unmatched occurrences → cluster among themselves using existing algorithm.
    5. Build new canonicals for new clusters (with stable_key).
    6. Recompute metrics for updated existing canonicals.
    7. Return all canonicals (updated existing + new).

    Args:
        new_occurrences: Occurrences to assign (not yet linked to any canonical)
        existing_canonicals: Currently persisted canonicals
        similarity_threshold: Min text similarity to match an existing canonical

    Returns:
        Complete list of canonicals (updated + new)
    """
    if not new_occurrences:
        return list(existing_canonicals)

    # Cold start: no existing canonicals — use full clustering
    if not existing_canonicals:
        clusters = cluster_occurrences(new_occurrences, similarity_threshold)
        return [build_canonical(c) for c in clusters]

    # Index existing canonicals by (tag, subtag)
    canonical_index: dict[tuple[PyramidTag, PyramidSubtag], list[CanonicalConstraint]] = (
        defaultdict(list)
    )
    for canon in existing_canonicals:
        key = (canon.pyramid_tag, canon.pyramid_subtag)
        canonical_index[key].append(canon)

    # Track which occurrences get assigned vs unmatched
    assigned: dict[str, list[ConstraintOccurrence]] = defaultdict(list)  # canonical stable_key → occs
    unmatched: list[ConstraintOccurrence] = []

    for occ in new_occurrences:
        key = (occ.pyramid_tag, occ.pyramid_subtag)
        candidates = canonical_index.get(key, [])

        best_canon: CanonicalConstraint | None = None
        best_score = 0.0

        for canon in candidates:
            # Match against title and all aliases, take max score
            score = text_similarity(occ.reported_constraint, canon.title)
            for alias in canon.canonical_aliases:
                alias_score = text_similarity(occ.reported_constraint, alias)
                if alias_score > score:
                    score = alias_score
            if score > best_score:
                best_score = score
                best_canon = canon

        if best_canon is not None and best_score >= similarity_threshold:
            # Assign to existing canonical
            canon_key = best_canon.stable_key or str(best_canon.canonical_id)
            assigned[canon_key].append(occ)
        else:
            unmatched.append(occ)

    # Rebuild existing canonicals that received new occurrences
    updated_canonicals: list[CanonicalConstraint] = []
    for canon in existing_canonicals:
        canon_key = canon.stable_key or str(canon.canonical_id)
        new_occs = assigned.get(canon_key, [])
        if new_occs:
            # Rebuild with all occurrences (existing IDs + new)
            all_occ_ids = list(canon.occurrence_ids) + [o.occurrence_id for o in new_occs]
            # Create a synthetic cluster with all occurrences for rebuild
            cluster = ClusterCandidate(
                title=canon.title,
                pyramid_tag=canon.pyramid_tag,
                pyramid_subtag=canon.pyramid_subtag,
                occurrences=new_occs,  # Only new occs for metric delta
            )
            rebuilt = build_canonical(cluster)
            # Preserve identity and merge metrics
            updated = canon.model_copy(update={
                "occurrence_ids": all_occ_ids,
                "unique_reporter_count": canon.unique_reporter_count + rebuilt.unique_reporter_count,
                "artifact_count": canon.artifact_count + rebuilt.artifact_count,
                "total_hours_lost": canon.total_hours_lost + rebuilt.total_hours_lost,
                "base_priority_score": canon.base_priority_score + rebuilt.base_priority_score,
                # Recompute confidence with updated counts
                "top_evidence_quotes": (
                    canon.top_evidence_quotes + rebuilt.top_evidence_quotes
                )[:10],
                "evidence_strength_distribution": _merge_distributions(
                    canon.evidence_strength_distribution,
                    rebuilt.evidence_strength_distribution,
                ),
            })
            # Recompute confidence level with updated counts
            from src.scoring.confidence import derive_confidence
            conf = derive_confidence(updated.unique_reporter_count, updated.artifact_count)
            updated = updated.model_copy(update={
                "confidence_level": conf.level,
                "confidence_multiplier": conf.multiplier,
                "canonical_priority_score": updated.base_priority_score * conf.multiplier,
            })
            updated_canonicals.append(updated)
        else:
            updated_canonicals.append(canon)

    # Cluster unmatched occurrences into new canonicals
    new_canonicals: list[CanonicalConstraint] = []
    if unmatched:
        new_clusters = cluster_occurrences(unmatched, similarity_threshold)
        new_canonicals = [build_canonical(c) for c in new_clusters]

    return updated_canonicals + new_canonicals


def _merge_distributions(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    """Merge two evidence strength distributions by summing counts."""
    merged = dict(a)
    for key, count in b.items():
        merged[key] = merged.get(key, 0) + count
    return merged
