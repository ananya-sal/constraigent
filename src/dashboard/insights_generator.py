"""LLM insights generator — per tag/subtag narrative summaries.

Strict anti-hallucination contract:
- Must not create new causes; only summarize hypotheses from the data
- Must not output PII
- Must not state certainty if confidence is Unconfirmed
- Every claim must trace to provided evidence

Inputs: redacted evidence quotes + structured measures
Outputs: bounded insight sections (themes, variations, impacts, evidence, gaps)
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field

from src.common.enums import ConfidenceLevel, PyramidSubtag, PyramidTag

logger = logging.getLogger("const_agent.insights")


@dataclass
class CanonicalSummary:
    """Summary of a single canonical constraint for insight generation."""

    title: str
    confidence_level: ConfidenceLevel
    unique_reporter_count: int
    total_hours_lost: float
    canonical_priority_score: float
    top_quotes: list[str] = field(default_factory=list)
    urgency_distribution: dict[str, int] = field(default_factory=dict)
    time_band_distribution: dict[str, int] = field(default_factory=dict)
    frequency_band_distribution: dict[str, int] = field(default_factory=dict)


@dataclass
class InsightInput:
    """Structured input for the insights generator."""

    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag

    # Structured measures
    canonical_count: int = 0
    total_hours_lost: float = 0.0
    total_base_priority: float = 0.0
    total_canonical_priority: float = 0.0
    unique_reporters: int = 0

    # Per-canonical summaries
    canonical_summaries: list[CanonicalSummary] = field(default_factory=list)


@dataclass
class InsightOutput:
    """Bounded output from the insights generator."""

    pyramid_tag: PyramidTag
    pyramid_subtag: PyramidSubtag

    # Required sections
    what_people_experience: str = ""
    common_variations: str = ""
    what_it_affects: str = ""
    representative_evidence: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)

    # Metadata
    data_quality_note: str = ""
    canonical_count: int = 0
    unique_reporters: int = 0


# ---------------------------------------------------------------------------
# System prompt for insight generation
# ---------------------------------------------------------------------------

INSIGHTS_SYSTEM_PROMPT = """You are an organizational insights analyst. You are generating a
summary of organizational constraints for a specific category.

STRICT RULES:
1. ONLY summarize what appears in the provided evidence and metrics.
2. Do NOT invent new causes, patterns, or hypotheses not present in the data.
3. Do NOT output any personally identifiable information (PII).
4. If a constraint has confidence_level="Unconfirmed", use hedging language:
   "Reports suggest...", "Initial data indicates...", "One report mentions..."
5. For "Confirmed" constraints, you may say "Multiple reports indicate..."
6. For "MultiSourceConfirmed", you may say "Consistent evidence shows..."
7. Every claim must be traceable to a provided quote or metric.
8. Keep each section concise (2-4 sentences for themes, 1-2 for variations).

OUTPUT FORMAT: JSON object with these exact keys:
- what_people_experience: string (2-4 sentences on themes)
- common_variations: string (differences/disagreements, or "No significant variations observed")
- what_it_affects: string (milestones, delivery, churn, compliance — from urgency data)
- representative_evidence: array of 3-5 short quote excerpts
- open_questions: array of 1-3 questions about what data is missing
- data_quality_note: string (brief note on confidence levels and data coverage)
"""


def _build_user_prompt(input_data: InsightInput) -> str:
    """Build the user prompt with structured data and evidence."""
    lines = [
        f"Generate insights for category: {input_data.pyramid_tag} / {input_data.pyramid_subtag}",
        "",
        "AGGREGATE METRICS:",
        f"- Total canonical constraints: {input_data.canonical_count}",
        f"- Total hours lost (estimated): {input_data.total_hours_lost:.1f}",
        f"- Total priority score: {input_data.total_canonical_priority:.1f}",
        f"- Unique people reporting: {input_data.unique_reporters}",
        "",
        "INDIVIDUAL CONSTRAINTS:",
    ]

    for i, cs in enumerate(input_data.canonical_summaries, 1):
        lines.append(f"\n--- Constraint {i}: {cs.title} ---")
        lines.append(f"Confidence: {cs.confidence_level}")
        lines.append(f"Reporters: {cs.unique_reporter_count}")
        lines.append(f"Hours lost: {cs.total_hours_lost:.1f}")
        lines.append(f"Priority score: {cs.canonical_priority_score:.1f}")

        if cs.urgency_distribution:
            lines.append(f"Urgency flags: {cs.urgency_distribution}")
        if cs.time_band_distribution:
            lines.append(f"Time lost distribution: {cs.time_band_distribution}")
        if cs.frequency_band_distribution:
            lines.append(f"Frequency distribution: {cs.frequency_band_distribution}")

        if cs.top_quotes:
            lines.append("Evidence quotes:")
            for q in cs.top_quotes[:5]:
                lines.append(f'  - "{q}"')

    return "\n".join(lines)


def _parse_insights_response(
    response_text: str,
    input_data: InsightInput,
) -> InsightOutput:
    """Parse LLM response into InsightOutput."""
    text = response_text.strip()
    if text.startswith("```"):
        text_lines = text.split("\n")
        text = "\n".join(text_lines[1:-1])

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        logger.error("Failed to parse insights response as JSON")
        return InsightOutput(
            pyramid_tag=input_data.pyramid_tag,
            pyramid_subtag=input_data.pyramid_subtag,
            data_quality_note="Failed to parse LLM response",
        )

    return InsightOutput(
        pyramid_tag=input_data.pyramid_tag,
        pyramid_subtag=input_data.pyramid_subtag,
        what_people_experience=data.get("what_people_experience", ""),
        common_variations=data.get("common_variations", ""),
        what_it_affects=data.get("what_it_affects", ""),
        representative_evidence=data.get("representative_evidence", []),
        open_questions=data.get("open_questions", []),
        data_quality_note=data.get("data_quality_note", ""),
        canonical_count=input_data.canonical_count,
        unique_reporters=input_data.unique_reporters,
    )


def _validate_output(output: InsightOutput, input_data: InsightInput) -> None:
    """Post-generation validation — flag issues via data_quality_note.

    Checks:
    1. No PII patterns in output text
    2. Representative evidence quotes appear in input data
    """
    email_pattern = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}")
    phone_pattern = re.compile(
        r"\+?\d{1,3}[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}"
    )

    all_text = " ".join([
        output.what_people_experience,
        output.common_variations,
        output.what_it_affects,
        " ".join(output.representative_evidence),
        " ".join(output.open_questions),
    ])

    warnings: list[str] = []

    if email_pattern.search(all_text):
        logger.warning("PII detected in insights output: email pattern found")
        warnings.append("Possible PII (email) detected in output.")

    if phone_pattern.search(all_text):
        logger.warning("PII detected in insights output: phone pattern found")
        warnings.append("Possible PII (phone) detected in output.")

    # Citation grounding check
    input_quotes: set[str] = set()
    for cs in input_data.canonical_summaries:
        input_quotes.update(cs.top_quotes)

    for evidence in output.representative_evidence:
        found = any(evidence in q or q in evidence for q in input_quotes)
        if not found:
            logger.warning(
                "Ungrounded evidence in insights output: '%s'",
                evidence[:80],
            )

    if warnings:
        output.data_quality_note += " WARNING: " + "; ".join(warnings)


async def generate_insights(
    insight_input: InsightInput,
    anthropic_client: object | None = None,
) -> InsightOutput:
    """Generate narrative insights for a (tag, subtag) from structured data.

    Args:
        insight_input: Structured measures and evidence for one tag/subtag
        anthropic_client: Anthropic API client (injected for testability)

    Returns:
        Bounded insight output with anti-hallucination guardrails
    """
    if anthropic_client is None:
        if os.environ.get("APP_ENV") == "production":
            raise RuntimeError(
                "LLM client required in production mode. "
                "Set ANTHROPIC_API_KEY or provide an anthropic_client."
            )
        logger.warning("No Anthropic client provided — returning empty insights")
        return InsightOutput(
            pyramid_tag=insight_input.pyramid_tag,
            pyramid_subtag=insight_input.pyramid_subtag,
            data_quality_note="Insights unavailable: no LLM client configured",
        )

    if not insight_input.canonical_summaries:
        return InsightOutput(
            pyramid_tag=insight_input.pyramid_tag,
            pyramid_subtag=insight_input.pyramid_subtag,
            data_quality_note="No constraint data available for this category",
        )

    user_prompt = _build_user_prompt(insight_input)

    try:
        _model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5-20250929")
        response = await anthropic_client.messages.create(  # type: ignore[union-attr]
            model=_model,
            max_tokens=2048,
            system=INSIGHTS_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )

        response_text = response.content[0].text  # type: ignore[union-attr]
        output = _parse_insights_response(response_text, insight_input)

        # Post-generation validation
        _validate_output(output, insight_input)

        return output

    except Exception:
        logger.exception(
            "Insights generation failed for %s/%s",
            insight_input.pyramid_tag,
            insight_input.pyramid_subtag,
        )
        return InsightOutput(
            pyramid_tag=insight_input.pyramid_tag,
            pyramid_subtag=insight_input.pyramid_subtag,
            data_quality_note="Insights generation failed — see logs",
        )
