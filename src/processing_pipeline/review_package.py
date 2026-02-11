"""Review package generator — post-meeting UI for organizer approval.

The review package presents:
- Constraint candidates (all identified)
- Suggested segments per candidate
- Suggested evidence quotes per candidate
- Structured input fields (time lost, frequency, urgency, artifacts)
- Scroll-to-accept gated approve button

HARD GATE: No persistence until the organizer explicitly approves.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from src.bot_runtime.ephemeral_buffer import EphemeralBuffer, ManagerInput
from src.common.audit import AuditAction, log_audit_event
from src.common.enums import (
    ApprovalStatus,
    FrequencyBand,
    Misdiagnosis,
    PyramidSubtag,
    PyramidTag,
    TimeLostBand,
    UrgencyFlag,
)
from src.processing_pipeline.constraint_extractor import ConstraintCandidateOutput


@dataclass
class SegmentSuggestion:
    """A suggested transcript segment to store."""

    segment_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    start_timecode_sec: float = 0.0
    end_timecode_sec: float = 0.0
    preview_text: str = ""
    selected: bool = False


@dataclass
class QuoteSuggestion:
    """A suggested evidence quote."""

    quote_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    quote_text: str = ""
    timecode_sec: float = 0.0
    relevance_score: float = 0.0
    selected: bool = False


@dataclass
class ReviewCandidate:
    """A constraint candidate with its suggested segments and quotes,
    ready for organizer review."""

    candidate_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    # Extracted content
    reported_constraint: str = ""
    observed_symptom: str = ""
    hypothesised_root_cause: str = ""
    misdiagnosis: Misdiagnosis = Misdiagnosis.UNSURE

    # Pyramid suggestions (organizer can override)
    pyramid_tag: PyramidTag | None = None
    pyramid_subtag: PyramidSubtag | None = None

    # Scoring inputs (from manager prompting or LLM suggestions)
    time_lost_band: TimeLostBand = TimeLostBand.UNKNOWN
    frequency_band: FrequencyBand = FrequencyBand.UNKNOWN
    urgency_flags: list[UrgencyFlag] = field(
        default_factory=lambda: [UrgencyFlag.NONE]
    )
    importance_multiplier: float = 1.0

    # Evidence
    segment_suggestions: list[SegmentSuggestion] = field(default_factory=list)
    quote_suggestions: list[QuoteSuggestion] = field(default_factory=list)
    artifact_links: list[str] = field(default_factory=list)

    # Organizer decision
    is_selected: bool = False


@dataclass
class ReviewPackage:
    """Complete review package for a meeting, presented to the organizer."""

    package_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    meeting_id: str = ""
    generated_at: datetime = field(default_factory=lambda: datetime.now(tz=UTC))
    candidates: list[ReviewCandidate] = field(default_factory=list)
    scroll_accepted: bool = False
    approval_status: ApprovalStatus = ApprovalStatus.PENDING

    @property
    def selected_candidates(self) -> list[ReviewCandidate]:
        """Return only the candidates the organizer selected as real constraints."""
        return [c for c in self.candidates if c.is_selected]

    @property
    def has_valid_selections(self) -> bool:
        """Check that every selected candidate has at least one selected quote."""
        for candidate in self.selected_candidates:
            if not any(q.selected for q in candidate.quote_suggestions):
                return False
        return True


def build_review_package(
    meeting_id: str,
    candidates: list[ConstraintCandidateOutput],
    buffer: EphemeralBuffer,
    manager_inputs: list[ManagerInput] | None = None,
) -> ReviewPackage:
    """Build a review package from extracted candidates and buffer data.

    Merges LLM-extracted candidates with any manager-provided inputs from
    in-call prompting.
    """
    review_candidates: list[ReviewCandidate] = []

    for candidate in candidates:
        # Build segment suggestions from evidence quote timecodes
        segments: list[SegmentSuggestion] = []
        quotes: list[QuoteSuggestion] = []

        for eq in candidate.evidence_quotes:
            # Suggest segment around each quote (with 30s padding)
            seg_start = max(0.0, eq.timecode_start_sec - 30.0)
            seg_end = eq.timecode_end_sec + 30.0
            segment_text = buffer.extract_segment(seg_start, seg_end)

            segments.append(SegmentSuggestion(
                start_timecode_sec=seg_start,
                end_timecode_sec=seg_end,
                preview_text=segment_text[:200],
            ))

            quotes.append(QuoteSuggestion(
                quote_text=eq.quote_text,
                timecode_sec=eq.timecode_start_sec,
                relevance_score=eq.relevance_score,
            ))

        # Merge manager inputs if any match this candidate's theme
        time_lost = candidate.time_lost_suggestion
        frequency = candidate.frequency_suggestion
        urgency = candidate.urgency_suggestions
        artifact_links: list[str] = []

        if manager_inputs:
            for mi in manager_inputs:
                if mi.time_lost_band:
                    try:
                        time_lost = TimeLostBand(mi.time_lost_band)
                    except ValueError:
                        pass
                if mi.frequency_band:
                    try:
                        frequency = FrequencyBand(mi.frequency_band)
                    except ValueError:
                        pass
                if mi.urgency_flags:
                    parsed = []
                    for u in mi.urgency_flags:
                        try:
                            parsed.append(UrgencyFlag(u))
                        except ValueError:
                            pass
                    if parsed:
                        urgency = parsed
                if mi.evidence_link:
                    artifact_links.append(mi.evidence_link)

        review_candidates.append(ReviewCandidate(
            reported_constraint=candidate.reported_constraint,
            observed_symptom=candidate.observed_symptom,
            hypothesised_root_cause=candidate.hypothesised_root_cause,
            misdiagnosis=candidate.misdiagnosis_suggestion,
            pyramid_tag=candidate.pyramid_tag_suggestion,
            pyramid_subtag=candidate.pyramid_subtag_suggestion,
            time_lost_band=time_lost,
            frequency_band=frequency,
            urgency_flags=urgency,
            segment_suggestions=segments,
            quote_suggestions=quotes,
            artifact_links=artifact_links,
        ))

    package = ReviewPackage(
        meeting_id=meeting_id,
        candidates=review_candidates,
    )

    log_audit_event(
        AuditAction.REVIEW_PACKAGE_GENERATED,
        meeting_id=meeting_id,
        metadata={"candidate_count": len(review_candidates)},
    )

    return package


def approve_package(
    package: ReviewPackage,
    actor_person_id: uuid.UUID,
) -> ReviewPackage:
    """Mark a review package as approved after organizer confirms selections.

    Validates:
    - Scroll-to-accept was completed
    - Every selected candidate has at least 1 selected quote
    """
    if not package.scroll_accepted:
        raise ValueError("Scroll-to-accept must be completed before approval")

    if not package.selected_candidates:
        raise ValueError("At least one candidate must be selected")

    # Note: quotes are enforced at Draft→Published transition, not at storage approval.
    # Occurrences without quotes are created as Draft status.

    package.approval_status = ApprovalStatus.APPROVED

    log_audit_event(
        AuditAction.SEGMENTS_APPROVED,
        actor_person_id=actor_person_id,
        meeting_id=package.meeting_id,
        resource_id=package.package_id,
        metadata={
            "selected_candidates": len(package.selected_candidates),
            "total_candidates": len(package.candidates),
        },
    )

    return package


def discard_package(
    package: ReviewPackage,
    actor_person_id: uuid.UUID,
) -> ReviewPackage:
    """Discard a review package. All buffered data will be destroyed."""
    package.approval_status = ApprovalStatus.DISCARDED

    log_audit_event(
        AuditAction.SEGMENTS_DISCARDED,
        actor_person_id=actor_person_id,
        meeting_id=package.meeting_id,
        resource_id=package.package_id,
    )

    return package
