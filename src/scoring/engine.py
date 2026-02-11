"""Deterministic scoring engine — pure functions, zero LLM dependency.

This module implements the authoritative scoring rules from the spec.
All functions are pure (no side effects, no I/O) and fully unit-testable.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.common.enums import (
    EstimateConfidence,
    FrequencyBand,
    TimeLostBand,
    UrgencyFlag,
)

# ---------------------------------------------------------------------------
# Band lookup tables (authoritative, spec-defined)
# ---------------------------------------------------------------------------

# TimeLostBand → (hours, forces_low_confidence)
TIME_LOST_MAP: dict[TimeLostBand, tuple[float, bool]] = {
    TimeLostBand.FIFTEEN_MIN: (0.25, False),
    TimeLostBand.ONE_HOUR: (1.0, False),
    TimeLostBand.HALF_DAY: (4.0, False),
    TimeLostBand.FULL_DAY_PLUS: (8.0, False),
    TimeLostBand.UNKNOWN: (1.0, True),  # default + forces Low confidence
}

# FrequencyBand → (monthly_multiplier, forces_low_confidence)
FREQUENCY_MAP: dict[FrequencyBand, tuple[float, bool]] = {
    FrequencyBand.MONTHLY: (1.0, False),
    FrequencyBand.WEEKLY: (4.0, False),
    FrequencyBand.SEVERAL_PER_WEEK: (12.0, False),
    FrequencyBand.DAILY: (20.0, False),
    FrequencyBand.UNKNOWN: (4.0, True),  # default + forces Low confidence
}

# UrgencyFlag → multiplier (use max across all flags)
URGENCY_MAP: dict[UrgencyFlag, float] = {
    UrgencyFlag.DELIVERY_BLOCKED: 1.5,
    UrgencyFlag.MILESTONE_RISK: 1.7,
    UrgencyFlag.CUSTOMER_CHURN_RISK: 1.8,
    UrgencyFlag.SECURITY_COMPLIANCE_RISK: 2.0,
    UrgencyFlag.NONE: 1.0,
}


# ---------------------------------------------------------------------------
# Scoring input / output data classes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ScoringInputs:
    """All inputs needed to compute an occurrence's deterministic score."""

    time_lost_band: TimeLostBand
    frequency_band: FrequencyBand
    urgency_flags: frozenset[UrgencyFlag]
    importance_multiplier: float = 1.0


@dataclass(frozen=True)
class OccurrenceScores:
    """Computed outputs for a single occurrence."""

    hours_lost: float
    priority_score: float
    estimate_confidence: EstimateConfidence


# ---------------------------------------------------------------------------
# Core scoring function
# ---------------------------------------------------------------------------

def score_occurrence(inputs: ScoringInputs) -> OccurrenceScores:
    """Compute deterministic scores for a single constraint occurrence.

    Formula:
        occurrence_hours_lost = time_hours * frequency_multiplier
        occurrence_priority_score = hours_lost * urgency_multiplier * importance_multiplier

    Confidence is forced to Low if either time or frequency is Unknown.
    """
    time_hours, time_forces_low = TIME_LOST_MAP[inputs.time_lost_band]
    freq_multiplier, freq_forces_low = FREQUENCY_MAP[inputs.frequency_band]

    # Urgency: take the max multiplier across all flags
    urgency_multiplier = max(
        (URGENCY_MAP[flag] for flag in inputs.urgency_flags),
        default=URGENCY_MAP[UrgencyFlag.NONE],
    )

    hours_lost = time_hours * freq_multiplier
    priority_score = hours_lost * urgency_multiplier * inputs.importance_multiplier

    # Confidence derivation
    if time_forces_low or freq_forces_low:
        confidence = EstimateConfidence.LOW
    else:
        confidence = EstimateConfidence.HIGH

    return OccurrenceScores(
        hours_lost=hours_lost,
        priority_score=priority_score,
        estimate_confidence=confidence,
    )


def compute_urgency_multiplier(flags: frozenset[UrgencyFlag]) -> float:
    """Return the max urgency multiplier for a set of flags."""
    return max(
        (URGENCY_MAP[flag] for flag in flags),
        default=URGENCY_MAP[UrgencyFlag.NONE],
    )
