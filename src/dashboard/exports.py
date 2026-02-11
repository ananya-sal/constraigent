"""CSV export module — analytics-safe exports with no PII.

Exports:
1. Occurrences CSV (no names, only business tags + pyramid + scores)
2. Canonical constraints CSV
3. Rollups CSV

All exports are audit-logged.
"""

from __future__ import annotations

import csv
import io
import json
import uuid

from src.common.audit import AuditAction, log_audit_event
from src.common.schemas.canonical import CanonicalConstraint
from src.common.schemas.occurrence import ConstraintOccurrence
from src.common.schemas.rollup import RollupMetrics


def export_occurrences_csv(
    occurrences: list[ConstraintOccurrence],
    actor_person_id: uuid.UUID | None = None,
) -> str:
    """Export occurrences as CSV. NO NAMES — only business tags and scores."""
    output = io.StringIO()
    writer = csv.writer(output)

    headers = [
        "occurrence_id",
        "meeting_id",
        "subsidiary",
        "group",
        "seniority",
        "pyramid_tag",
        "pyramid_subtag",
        "reported_constraint",
        "observed_symptom",
        "hypothesised_root_cause",
        "misdiagnosis",
        "time_lost_band",
        "frequency_band",
        "urgency_flags",
        "importance_multiplier",
        "estimate_confidence",
        "occurrence_hours_lost",
        "occurrence_priority_score",
        "evidence_quote_redacted",
        "artifact_count",
        "evidence_strength",
        "status",
        "created_at",
    ]
    writer.writerow(headers)

    for occ in occurrences:
        writer.writerow([
            str(occ.occurrence_id),
            occ.meeting_id,
            occ.subsidiary.value,
            occ.group.value,
            occ.seniority.value,
            occ.pyramid_tag.value,
            occ.pyramid_subtag.value,
            occ.reported_constraint,
            occ.observed_symptom,
            occ.hypothesised_root_cause,
            occ.misdiagnosis.value,
            occ.time_lost_band.value,
            occ.frequency_band.value,
            "|".join(f.value for f in occ.urgency_flags),
            occ.importance_multiplier,
            occ.estimate_confidence.value,
            occ.occurrence_hours_lost,
            occ.occurrence_priority_score,
            occ.evidence_quote_redacted,
            len(occ.artifact_links),
            str(occ.evidence_strength.value),
            str(occ.status.value),
            occ.created_at.isoformat(),
        ])

    if actor_person_id is not None:
        log_audit_event(
            AuditAction.EXPORT_GENERATED,
            actor_person_id=actor_person_id,
            metadata={"export_type": "occurrences", "row_count": len(occurrences)},
        )

    return output.getvalue()


def export_canonicals_csv(
    canonicals: list[CanonicalConstraint],
    actor_person_id: uuid.UUID | None = None,
) -> str:
    """Export canonical constraints as CSV."""
    output = io.StringIO()
    writer = csv.writer(output)

    headers = [
        "canonical_id",
        "title",
        "pyramid_tag",
        "pyramid_subtag",
        "occurrence_count",
        "unique_reporter_count",
        "artifact_count",
        "confidence_level",
        "confidence_multiplier",
        "total_hours_lost",
        "base_priority_score",
        "canonical_priority_score",
        "trend_label",
        "week_over_week_delta",
        "evidence_strength_distribution",
        "stable_key",
        "canonical_aliases",
        "updated_at",
    ]
    writer.writerow(headers)

    for canon in canonicals:
        writer.writerow([
            str(canon.canonical_id),
            canon.title,
            canon.pyramid_tag.value,
            canon.pyramid_subtag.value,
            len(canon.occurrence_ids),
            canon.unique_reporter_count,
            canon.artifact_count,
            canon.confidence_level.value,
            canon.confidence_multiplier,
            canon.total_hours_lost,
            canon.base_priority_score,
            canon.canonical_priority_score,
            canon.trend_label.value,
            canon.week_over_week_delta,
            json.dumps(canon.evidence_strength_distribution) if canon.evidence_strength_distribution else "",
            canon.stable_key or "",
            "|".join(canon.canonical_aliases) if canon.canonical_aliases else "",
            canon.updated_at.isoformat(),
        ])

    if actor_person_id is not None:
        log_audit_event(
            AuditAction.EXPORT_GENERATED,
            actor_person_id=actor_person_id,
            metadata={"export_type": "canonicals", "row_count": len(canonicals)},
        )

    return output.getvalue()


def export_rollups_csv(
    rollups: list[RollupMetrics],
    actor_person_id: uuid.UUID | None = None,
) -> str:
    """Export rollup metrics as CSV."""
    output = io.StringIO()
    writer = csv.writer(output)

    headers = [
        "pyramid_tag",
        "pyramid_subtag",
        "subsidiary",
        "group",
        "seniority",
        "time_window_start",
        "time_window_end",
        "rollup_total_hours",
        "rollup_total_base_priority",
        "rollup_total_priority",
        "rollup_unique_people_affected",
        "rollup_constraint_count",
    ]
    writer.writerow(headers)

    for r in rollups:
        writer.writerow([
            r.pyramid_tag.value,
            r.pyramid_subtag.value,
            r.subsidiary.value if r.subsidiary else "",
            r.group.value if r.group else "",
            r.seniority.value if r.seniority else "",
            r.time_window_start.isoformat() if r.time_window_start else "",
            r.time_window_end.isoformat() if r.time_window_end else "",
            r.rollup_total_hours,
            r.rollup_total_base_priority,
            r.rollup_total_priority,
            r.rollup_unique_people_affected,
            r.rollup_constraint_count,
        ])

    if actor_person_id is not None:
        log_audit_event(
            AuditAction.EXPORT_GENERATED,
            actor_person_id=actor_person_id,
            metadata={"export_type": "rollups", "row_count": len(rollups)},
        )

    return output.getvalue()
