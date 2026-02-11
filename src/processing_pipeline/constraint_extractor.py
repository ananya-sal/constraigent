"""Constraint candidate extractor — LLM-based extraction from redacted transcripts.

Input: redacted transcript text for approved segments + meeting context
Output: structured constraint candidates with evidence quotes, pyramid suggestions,
        and scoring input suggestions.

Hard rules:
- Must not invent external facts
- Must only refer to content in the transcript
- Must keep hypotheses labeled as hypotheses
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field

from src.common.enums import (
    FrequencyBand,
    Misdiagnosis,
    PyramidSubtag,
    PyramidTag,
    TimeLostBand,
    UrgencyFlag,
)

logger = logging.getLogger("const_agent.extractor")


@dataclass
class EvidenceQuoteCandidate:
    """A candidate evidence quote with timecode."""

    quote_text: str
    timecode_start_sec: float
    timecode_end_sec: float
    relevance_score: float = 0.0  # 0-1, constraint-likelihood ranking


@dataclass
class ConstraintCandidateOutput:
    """Structured output for a single constraint candidate."""

    reported_constraint: str
    observed_symptom: str
    hypothesised_root_cause: str
    misdiagnosis_suggestion: Misdiagnosis = Misdiagnosis.UNSURE

    # Pyramid suggestions
    pyramid_tag_suggestion: PyramidTag | None = None
    pyramid_subtag_suggestion: PyramidSubtag | None = None

    # Scoring suggestions (organizer confirms/edits during review)
    time_lost_suggestion: TimeLostBand = TimeLostBand.UNKNOWN
    frequency_suggestion: FrequencyBand = FrequencyBand.UNKNOWN
    urgency_suggestions: list[UrgencyFlag] = field(
        default_factory=lambda: [UrgencyFlag.NONE]
    )

    # Evidence quotes
    evidence_quotes: list[EvidenceQuoteCandidate] = field(default_factory=list)


@dataclass
class ExtractionContext:
    """Context provided to the extractor alongside the transcript."""

    subsidiary: str
    group: str
    seniority: str
    meeting_id: str
    manager_captured_inputs: dict[str, str | list[str]] | None = None


# ---------------------------------------------------------------------------
# System prompt for constraint extraction
# ---------------------------------------------------------------------------

EXTRACTION_SYSTEM_PROMPT = """You are an organizational constraint analyst. You are analyzing
a redacted transcript from a 1:1 meeting between a manager and an employee.

Your task is to identify all organizational constraints mentioned in the conversation.

RULES:
1. Only identify constraints that are explicitly discussed or clearly implied in the transcript.
2. Do NOT invent causes, facts, or details not present in the transcript.
3. Label all root causes as HYPOTHESES — never state them as confirmed facts.
4. Use only the provided pyramid taxonomy for tag/subtag suggestions.
5. The transcript has been PII-redacted. Do not attempt to re-identify anyone.
6. Extract exact quotes from the transcript as evidence.

For each constraint candidate, provide:
- reported_constraint: What the person explicitly described as the problem
- observed_symptom: The objective observable impact
- hypothesised_root_cause: Your hypothesis about the underlying cause (label as hypothesis)
- misdiagnosis_suggestion: Y/N/Unsure — whether the reported cause might be wrong
- pyramid_tag_suggestion: Best-fit tag from the taxonomy
- pyramid_subtag_suggestion: Best-fit subtag for the chosen tag
- time_lost_suggestion: Estimated time lost per occurrence (15m/1h/HalfDay/FullDayPlus/Unknown)
- frequency_suggestion: How often this occurs (Monthly/Weekly/SeveralPerWeek/Daily/Unknown)
- urgency_suggestions: List of applicable urgency flags
- evidence_quotes: List of exact quotes from the transcript with timecodes

OUTPUT FORMAT: JSON array of constraint candidate objects.
"""

PYRAMID_TAXONOMY_PROMPT = """
PYRAMID TAXONOMY (use these exact values):

Strategy: Priorities, Clarity, RoadmapAlignment
Governance: DecisionRights, ApprovalLatency, AccountabilityEscalation
Structure: OwnershipGapsOverlap, SilosCollaboration, CoordinationOverhead
Capability: SkillsGap, RoleClarity, EnablementDocs
Capacity: WorkloadLoad, FocusInterruptions, Sustainability
WaysOfWorking: PlanningCadence, Handoffs, InterTeamCoordination, ReworkQualityLoops
Systems: ToolFitAdoption, AutomationManualWork, ReliabilityAccessData
Policy: ComplianceOverhead, PolicyAmbiguity, GuardrailDesign
"""


async def extract_constraints(
    redacted_transcript: str,
    context: ExtractionContext,
    anthropic_client: object | None = None,
) -> list[ConstraintCandidateOutput]:
    """Extract constraint candidates from a redacted transcript using Claude.

    Args:
        redacted_transcript: PII-redacted transcript text
        context: Meeting context (business tags, manager inputs)
        anthropic_client: Anthropic API client (injected for testability)

    Returns:
        List of structured constraint candidates
    """
    if anthropic_client is None:
        if os.environ.get("APP_ENV") == "production":
            raise RuntimeError(
                "LLM client required in production mode. "
                "Set ANTHROPIC_API_KEY or provide an anthropic_client."
            )
        logger.warning("No Anthropic client provided — returning empty candidates")
        return []

    user_prompt = f"""Analyze this redacted meeting transcript and identify all organizational constraints.

MEETING CONTEXT:
- Subsidiary: {context.subsidiary}
- Group: {context.group}
- Seniority: {context.seniority}

{PYRAMID_TAXONOMY_PROMPT}

TRANSCRIPT:
---
{redacted_transcript}
---

Identify ALL constraint candidates. Return a JSON array."""

    try:
        # Type-ignore: anthropic_client is duck-typed for testability
        _model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929")
        response = await anthropic_client.messages.create(  # type: ignore[union-attr]
            model=_model,
            max_tokens=4096,
            system=EXTRACTION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        # Parse response
        response_text = response.content[0].text  # type: ignore[union-attr]
        candidates = _parse_extraction_response(response_text)
        logger.info(
            "Extracted %d constraint candidates for meeting %s",
            len(candidates),
            context.meeting_id,
        )
        return candidates

    except Exception:
        logger.exception("Constraint extraction failed for meeting %s", context.meeting_id)
        return []


def _parse_extraction_response(response_text: str) -> list[ConstraintCandidateOutput]:
    """Parse LLM JSON response into structured candidates."""
    # Extract JSON from response (may be wrapped in markdown code blocks)
    text = response_text.strip()
    if text.startswith("```"):
        # Remove markdown code block wrapper
        lines = text.split("\n")
        text = "\n".join(lines[1:-1])

    try:
        raw_candidates = json.loads(text)
    except json.JSONDecodeError:
        logger.error("Failed to parse extraction response as JSON")
        return []

    if not isinstance(raw_candidates, list):
        raw_candidates = [raw_candidates]

    candidates: list[ConstraintCandidateOutput] = []
    for raw in raw_candidates:
        try:
            evidence_quotes = [
                EvidenceQuoteCandidate(
                    quote_text=eq.get("quote_text", ""),
                    timecode_start_sec=float(eq.get("timecode_start_sec", 0)),
                    timecode_end_sec=float(eq.get("timecode_end_sec", 0)),
                    relevance_score=float(eq.get("relevance_score", 0.5)),
                )
                for eq in raw.get("evidence_quotes", [])
            ]

            # Parse urgency suggestions
            urgency_raw = raw.get("urgency_suggestions", ["None"])
            urgency_flags = []
            for u in urgency_raw:
                try:
                    urgency_flags.append(UrgencyFlag(u))
                except ValueError:
                    urgency_flags.append(UrgencyFlag.NONE)

            # Parse pyramid suggestions
            tag = None
            subtag = None
            try:
                tag = PyramidTag(raw.get("pyramid_tag_suggestion", ""))
            except ValueError:
                pass
            try:
                subtag = PyramidSubtag(raw.get("pyramid_subtag_suggestion", ""))
            except ValueError:
                pass

            candidate = ConstraintCandidateOutput(
                reported_constraint=raw.get("reported_constraint", ""),
                observed_symptom=raw.get("observed_symptom", ""),
                hypothesised_root_cause=raw.get("hypothesised_root_cause", ""),
                misdiagnosis_suggestion=Misdiagnosis(
                    raw.get("misdiagnosis_suggestion", "Unsure")
                ),
                pyramid_tag_suggestion=tag,
                pyramid_subtag_suggestion=subtag,
                time_lost_suggestion=TimeLostBand(
                    raw.get("time_lost_suggestion", "Unknown")
                ),
                frequency_suggestion=FrequencyBand(
                    raw.get("frequency_suggestion", "Unknown")
                ),
                urgency_suggestions=urgency_flags or [UrgencyFlag.NONE],
                evidence_quotes=evidence_quotes,
            )
            candidates.append(candidate)
        except (ValueError, KeyError, TypeError):
            logger.warning("Skipping malformed constraint candidate: %s", raw)
            continue

    return candidates
