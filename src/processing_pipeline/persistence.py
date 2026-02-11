"""Persistence pipeline — stores only organizer-approved data.

This is the gate between the ephemeral world (buffer) and durable storage.
Only approved segments and their redacted evidence make it through.

Flow:
1. Receive approved ReviewPackage
2. Persist approved segments (raw + redacted transcript refs)
3. Create ConstraintOccurrence records with deterministic scores
4. Destroy the ephemeral buffer
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

from src.bot_runtime.ephemeral_buffer import EphemeralBuffer, destroy_buffer
from src.common.audit import AuditAction, log_audit_event
from src.common.enums import (
    ArtifactType,
    EstimateConfidence,
    EvidenceStrength,
    OccurrenceStatus,
    PyramidSubtag,
    PyramidTag,
)
from src.common.storage import BlobStorage, create_blob_storage
from src.common.schemas.meeting import ApprovedSegment
from src.common.schemas.occurrence import ArtifactLink, ConstraintOccurrence
from src.processing_pipeline.redaction import RedactionResult, create_redactor
from src.processing_pipeline.review_package import ReviewCandidate, ReviewPackage
from src.scoring.engine import ScoringInputs, score_occurrence

logger = logging.getLogger("const_agent.persistence")


def persist_approved_package(
    package: ReviewPackage,
    buffer: EphemeralBuffer,
    subsidiary: str,
    group: str,
    seniority: str,
    blob_storage: BlobStorage | None = None,
) -> tuple[list[ApprovedSegment], list[ConstraintOccurrence]]:
    """Persist approved segments and create occurrence records.

    Args:
        package: The organizer-approved review package
        buffer: The meeting's ephemeral buffer (will be destroyed after)
        subsidiary: Employee's subsidiary tag
        group: Employee's group tag
        seniority: Employee's seniority tag
        blob_storage: Blob storage backend (created from env if None)

    Returns:
        Tuple of (approved_segments, constraint_occurrences)
    """
    from src.common.enums import FrequencyBand, Group, Seniority, Subsidiary, TimeLostBand

    if package.approval_status.value != "Approved":
        raise ValueError("Cannot persist a non-approved package")

    if blob_storage is None:
        blob_storage = create_blob_storage()

    redactor = create_redactor()
    segments: list[ApprovedSegment] = []
    occurrences: list[ConstraintOccurrence] = []

    for candidate in package.selected_candidates:
        # Get selected segments
        selected_segments = [s for s in candidate.segment_suggestions if s.selected]
        # Get selected quotes
        selected_quotes = [q for q in candidate.quote_suggestions if q.selected]

        if not selected_quotes:
            logger.warning(
                "Skipping candidate '%s' — no selected quotes",
                candidate.reported_constraint,
            )
            continue

        # Persist each selected segment
        for seg in selected_segments:
            raw_text = buffer.extract_segment(seg.start_timecode_sec, seg.end_timecode_sec)
            redaction_result: RedactionResult = redactor.redact(raw_text)

            segment_id = uuid.uuid4()
            raw_path = f"restricted/{package.meeting_id}/{segment_id}.txt"
            redacted_path = f"analysis/{package.meeting_id}/{segment_id}.txt"
            raw_ref = blob_storage.write(raw_path, raw_text.encode("utf-8"))
            redacted_ref = blob_storage.write(
                redacted_path, redaction_result.redacted_text.encode("utf-8")
            )

            approved_seg = ApprovedSegment(
                segment_id=segment_id,
                meeting_id=package.meeting_id,
                start_timecode_sec=seg.start_timecode_sec,
                end_timecode_sec=seg.end_timecode_sec,
                raw_transcript_ref=raw_ref,
                redacted_transcript_ref=redacted_ref,
            )
            segments.append(approved_seg)

        # Use first selected segment for occurrence linkage
        primary_segment_id = segments[-1].segment_id if segments else uuid.uuid4()

        # Redact the primary evidence quote
        primary_quote = selected_quotes[0]
        quote_redaction = redactor.redact(primary_quote.quote_text)

        # Compute deterministic score
        scoring_inputs = ScoringInputs(
            time_lost_band=TimeLostBand(candidate.time_lost_band),
            frequency_band=FrequencyBand(candidate.frequency_band),
            urgency_flags=frozenset(candidate.urgency_flags),
            importance_multiplier=candidate.importance_multiplier,
        )
        scores = score_occurrence(scoring_inputs)

        # Determine estimate_confidence: if manager provided explicit inputs, use
        # the engine's derivation; otherwise force Low
        estimate_confidence = scores.estimate_confidence

        # Parse pyramid tag/subtag (validated by the model)
        pyramid_tag = candidate.pyramid_tag or PyramidTag.CAPACITY
        pyramid_subtag = candidate.pyramid_subtag or PyramidSubtag.WORKLOAD_LOAD

        # Build artifact links
        artifact_links = [
            ArtifactLink(artifact_type=ArtifactType.OTHER, url=url)
            for url in candidate.artifact_links
            if url
        ]

        # Determine timecode range from selected quotes
        quote_timecodes = [q.timecode_sec for q in selected_quotes]
        min_timecode = min(quote_timecodes) if quote_timecodes else 0.0
        max_timecode = max(quote_timecodes) if quote_timecodes else 0.0

        # Compute evidence strength from artifacts
        n_artifacts = len(artifact_links)
        if n_artifacts >= 2:
            evidence_strength = EvidenceStrength.MULTI_ARTIFACT
        elif n_artifacts == 1:
            evidence_strength = EvidenceStrength.QUOTE_PLUS_ARTIFACT
        else:
            evidence_strength = EvidenceStrength.QUOTE_ONLY

        # Determine status: Published if quotes selected, Draft otherwise
        status = OccurrenceStatus.PUBLISHED if selected_quotes else OccurrenceStatus.DRAFT

        occurrence = ConstraintOccurrence(
            occurrence_id=uuid.uuid4(),
            meeting_id=package.meeting_id,
            segment_id=primary_segment_id,
            timecode_start_sec=min_timecode,
            timecode_end_sec=max(max_timecode, min_timecode + 1.0),
            subsidiary=Subsidiary(subsidiary),
            group=Group(group),
            seniority=Seniority(seniority),
            pyramid_tag=pyramid_tag,
            pyramid_subtag=pyramid_subtag,
            evidence_quote_redacted=quote_redaction.redacted_text,
            evidence_quote_timecode_sec=primary_quote.timecode_sec,
            reported_constraint=candidate.reported_constraint,
            observed_symptom=candidate.observed_symptom,
            hypothesised_root_cause=candidate.hypothesised_root_cause,
            misdiagnosis=candidate.misdiagnosis,
            time_lost_band=TimeLostBand(candidate.time_lost_band),
            frequency_band=FrequencyBand(candidate.frequency_band),
            urgency_flags=frozenset(candidate.urgency_flags),
            importance_multiplier=candidate.importance_multiplier,
            estimate_confidence=estimate_confidence,
            artifact_links=artifact_links,
            evidence_strength=evidence_strength,
            status=status,
            occurrence_hours_lost=scores.hours_lost,
            occurrence_priority_score=scores.priority_score,
        )
        occurrences.append(occurrence)

        log_audit_event(
            AuditAction.OCCURRENCE_CREATED,
            meeting_id=package.meeting_id,
            resource_id=str(occurrence.occurrence_id),
            metadata={
                "pyramid_tag": pyramid_tag.value,
                "pyramid_subtag": pyramid_subtag.value,
                "hours_lost": scores.hours_lost,
                "priority_score": scores.priority_score,
            },
        )

    # Destroy the ephemeral buffer — data is now persisted
    destroy_buffer(package.meeting_id)

    logger.info(
        "Persisted %d segments and %d occurrences for meeting %s",
        len(segments),
        len(occurrences),
        package.meeting_id,
    )

    return segments, occurrences
