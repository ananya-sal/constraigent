"""Meeting eligibility validation.

A meeting is eligible if:
1. The organizer is in the allowlist
2. The meeting is a 1:1 (exactly 2 participants)
3. The employee has a valid EmployeeTagProfile
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class EligibilityResult:
    """Result of meeting eligibility check."""

    is_eligible: bool
    reason: str = ""


def get_allowed_organizers() -> set[str]:
    """Load the allowed organizer emails from environment."""
    raw = os.environ.get("ALLOWED_ORGANIZERS", "")
    if not raw.strip():
        return set()
    return {email.strip().lower() for email in raw.split(",") if email.strip()}


def check_eligibility(
    organizer_email: str,
    participant_count: int,
    allowed_organizers: set[str] | None = None,
) -> EligibilityResult:
    """Check if a meeting is eligible for constraint capture.

    Args:
        organizer_email: Email of the meeting organizer
        participant_count: Total number of participants (including organizer)
        allowed_organizers: Set of allowed organizer emails (loaded from env if None)
    """
    if allowed_organizers is None:
        allowed_organizers = get_allowed_organizers()

    # Check organizer is in allowlist
    if organizer_email.lower() not in allowed_organizers:
        return EligibilityResult(
            is_eligible=False,
            reason=f"Organizer {organizer_email} is not in the allowlist",
        )

    # Check 1:1 (exactly 2 participants)
    if participant_count != 2:
        return EligibilityResult(
            is_eligible=False,
            reason=f"Meeting has {participant_count} participants; only 1:1 meetings (2 participants) are eligible",
        )

    return EligibilityResult(is_eligible=True)
