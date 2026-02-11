"""Shared test fixtures for the constraint agent test suite."""

from __future__ import annotations

import os
import uuid
from datetime import datetime

import pytest

from src.common.enums import (
    EstimateConfidence,
    EvidenceStrength,
    FrequencyBand,
    Group,
    Misdiagnosis,
    OccurrenceStatus,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
    TimeLostBand,
    UrgencyFlag,
)
from src.common.schemas.occurrence import ConstraintOccurrence


@pytest.fixture(autouse=True)
def _enable_dev_auth_bypass(monkeypatch):
    """Enable dev auth bypass for all tests so auth doesn't block requests."""
    monkeypatch.setenv("ALLOW_DEV_AUTH_BYPASS", "true")


def make_occurrence(
    *,
    meeting_id: str = "meeting-001",
    pyramid_tag: PyramidTag = PyramidTag.CAPACITY,
    pyramid_subtag: PyramidSubtag = PyramidSubtag.WORKLOAD_LOAD,
    reported_constraint: str = "Too much work",
    observed_symptom: str = "Missed deadlines",
    hypothesised_root_cause: str = "Hypothesis: understaffing",
    subsidiary: Subsidiary = Subsidiary.AVC,
    group: Group = Group.SOFTWARE_ENG,
    seniority: Seniority = Seniority.IC,
    time_lost_band: TimeLostBand = TimeLostBand.ONE_HOUR,
    frequency_band: FrequencyBand = FrequencyBand.WEEKLY,
    urgency_flags: frozenset[UrgencyFlag] | None = None,
    importance_multiplier: float = 1.0,
    evidence_quote: str = "I spend at least an hour every week on [REDACTED]",
    hours_lost: float = 4.0,
    priority_score: float = 4.0,
    artifact_links: list | None = None,
    evidence_strength: EvidenceStrength = EvidenceStrength.QUOTE_ONLY,
    status: OccurrenceStatus = OccurrenceStatus.PUBLISHED,
) -> ConstraintOccurrence:
    """Create a ConstraintOccurrence with sensible defaults for testing."""
    if urgency_flags is None:
        urgency_flags = frozenset({UrgencyFlag.NONE})
    return ConstraintOccurrence(
        occurrence_id=uuid.uuid4(),
        meeting_id=meeting_id,
        segment_id=uuid.uuid4(),
        timecode_start_sec=60.0,
        timecode_end_sec=120.0,
        subsidiary=subsidiary,
        group=group,
        seniority=seniority,
        pyramid_tag=pyramid_tag,
        pyramid_subtag=pyramid_subtag,
        evidence_quote_redacted=evidence_quote,
        evidence_quote_timecode_sec=75.0,
        reported_constraint=reported_constraint,
        observed_symptom=observed_symptom,
        hypothesised_root_cause=hypothesised_root_cause,
        misdiagnosis=Misdiagnosis.UNSURE,
        time_lost_band=time_lost_band,
        frequency_band=frequency_band,
        urgency_flags=urgency_flags,
        importance_multiplier=importance_multiplier,
        estimate_confidence=EstimateConfidence.HIGH,
        artifact_links=artifact_links or [],
        evidence_strength=evidence_strength,
        status=status,
        occurrence_hours_lost=hours_lost,
        occurrence_priority_score=priority_score,
    )
