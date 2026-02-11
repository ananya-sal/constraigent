"""Canonical confidence derivation — deterministic rules.

Confidence level is derived from:
    R = unique employees reporting this canonical constraint
    A = artifact count linked to this canonical constraint

Rules (spec-authoritative):
    Unconfirmed:           R < 2 AND A == 0
    Confirmed:             (R >= 2) OR (R == 1 AND A >= 1)
    MultiSourceConfirmed:  (R >= 3) OR (R >= 2 AND A >= 1) OR (A >= 2)

Multipliers:
    Unconfirmed           = 0.7
    Confirmed             = 1.0
    MultiSourceConfirmed  = 1.2

Canonical score:
    canonical_priority_score = base_priority_score * confidence_multiplier
"""

from __future__ import annotations

from dataclasses import dataclass

from src.common.enums import ConfidenceLevel

# Multiplier lookup
CONFIDENCE_MULTIPLIERS: dict[ConfidenceLevel, float] = {
    ConfidenceLevel.UNCONFIRMED: 0.7,
    ConfidenceLevel.CONFIRMED: 1.0,
    ConfidenceLevel.MULTI_SOURCE_CONFIRMED: 1.2,
}


@dataclass(frozen=True)
class ConfidenceResult:
    """Output of confidence derivation."""

    level: ConfidenceLevel
    multiplier: float


def derive_confidence(unique_reporters: int, artifact_count: int) -> ConfidenceResult:
    """Derive canonical confidence level from reporter count (R) and artifact count (A).

    The rules are evaluated most-specific-first: MultiSourceConfirmed is checked
    before Confirmed, so that the highest applicable level wins.
    """
    if unique_reporters < 0 or artifact_count < 0:
        raise ValueError("unique_reporters and artifact_count must be non-negative")

    r, a = unique_reporters, artifact_count

    # Check MultiSourceConfirmed first (highest tier)
    if r >= 3 or (r >= 2 and a >= 1) or a >= 2:
        level = ConfidenceLevel.MULTI_SOURCE_CONFIRMED
    # Check Confirmed
    elif r >= 2 or (r == 1 and a >= 1):
        level = ConfidenceLevel.CONFIRMED
    # Default: Unconfirmed
    else:
        level = ConfidenceLevel.UNCONFIRMED

    return ConfidenceResult(
        level=level,
        multiplier=CONFIDENCE_MULTIPLIERS[level],
    )


def compute_canonical_score(
    base_priority_score: float,
    unique_reporters: int,
    artifact_count: int,
) -> tuple[float, ConfidenceResult]:
    """Compute canonical_priority_score = base_priority_score * confidence_multiplier.

    Returns (canonical_priority_score, confidence_result).
    """
    confidence = derive_confidence(unique_reporters, artifact_count)
    canonical_score = base_priority_score * confidence.multiplier
    return canonical_score, confidence
