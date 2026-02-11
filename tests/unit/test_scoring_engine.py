"""Tests for the deterministic scoring engine.

Covers:
- Truth table tests with known inputs and exact expected outputs
- Unknown band defaults and forced Low confidence
- Importance multiplier effect on priority score
- Multiple urgency flags (max wins)
- compute_urgency_multiplier standalone
- Non-negativity property
- Monotonicity: higher bands produce higher or equal hours_lost
"""

from __future__ import annotations

import pytest

from src.common.enums import (
    EstimateConfidence,
    FrequencyBand,
    TimeLostBand,
    UrgencyFlag,
)
from src.scoring.engine import (
    FREQUENCY_MAP,
    TIME_LOST_MAP,
    URGENCY_MAP,
    OccurrenceScores,
    ScoringInputs,
    compute_urgency_multiplier,
    score_occurrence,
)


# ---------------------------------------------------------------------------
# Helper to build ScoringInputs quickly
# ---------------------------------------------------------------------------

def _inputs(
    time: TimeLostBand = TimeLostBand.ONE_HOUR,
    freq: FrequencyBand = FrequencyBand.MONTHLY,
    urgency: frozenset[UrgencyFlag] | None = None,
    importance: float = 1.0,
) -> ScoringInputs:
    if urgency is None:
        urgency = frozenset({UrgencyFlag.NONE})
    return ScoringInputs(
        time_lost_band=time,
        frequency_band=freq,
        urgency_flags=urgency,
        importance_multiplier=importance,
    )


# ---------------------------------------------------------------------------
# Truth table tests
# ---------------------------------------------------------------------------

class TestScoreOccurrenceTruthTable:
    """Exact-output truth table tests from the spec."""

    def test_15m_monthly_none(self) -> None:
        """15m + Monthly + None urgency -> hours=0.25, priority=0.25, confidence=High."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.FIFTEEN_MIN,
            freq=FrequencyBand.MONTHLY,
            urgency=frozenset({UrgencyFlag.NONE}),
        ))
        assert result.hours_lost == 0.25
        assert result.priority_score == 0.25
        assert result.estimate_confidence == EstimateConfidence.HIGH

    def test_1h_weekly_delivery_blocked(self) -> None:
        """1h + Weekly + DeliveryBlocked -> hours=4.0, priority=6.0, confidence=High."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.ONE_HOUR,
            freq=FrequencyBand.WEEKLY,
            urgency=frozenset({UrgencyFlag.DELIVERY_BLOCKED}),
        ))
        assert result.hours_lost == 4.0
        assert result.priority_score == 6.0
        assert result.estimate_confidence == EstimateConfidence.HIGH

    def test_halfday_several_per_week_security_compliance(self) -> None:
        """HalfDay + SeveralPerWeek + SecurityComplianceRisk -> hours=48.0, priority=96.0."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.HALF_DAY,
            freq=FrequencyBand.SEVERAL_PER_WEEK,
            urgency=frozenset({UrgencyFlag.SECURITY_COMPLIANCE_RISK}),
        ))
        assert result.hours_lost == 48.0
        assert result.priority_score == 96.0
        assert result.estimate_confidence == EstimateConfidence.HIGH

    def test_fullday_daily_max_urgency(self) -> None:
        """FullDayPlus + Daily + SecurityComplianceRisk (max urgency) -> hours=160, priority=320."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.FULL_DAY_PLUS,
            freq=FrequencyBand.DAILY,
            urgency=frozenset({UrgencyFlag.SECURITY_COMPLIANCE_RISK}),
        ))
        assert result.hours_lost == 160.0
        assert result.priority_score == 320.0

    def test_unknown_time_monthly(self) -> None:
        """Unknown time + Monthly -> hours=1.0 (default 1h), confidence=Low."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.UNKNOWN,
            freq=FrequencyBand.MONTHLY,
        ))
        assert result.hours_lost == 1.0
        assert result.priority_score == 1.0
        assert result.estimate_confidence == EstimateConfidence.LOW

    def test_1h_unknown_freq(self) -> None:
        """1h + Unknown freq -> hours=4.0 (default weekly=4 mult), confidence=Low."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.ONE_HOUR,
            freq=FrequencyBand.UNKNOWN,
        ))
        assert result.hours_lost == 4.0
        assert result.priority_score == 4.0
        assert result.estimate_confidence == EstimateConfidence.LOW

    def test_unknown_time_unknown_freq(self) -> None:
        """Unknown + Unknown -> both defaults applied, confidence=Low."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.UNKNOWN,
            freq=FrequencyBand.UNKNOWN,
        ))
        # 1.0 (default time) * 4.0 (default freq) = 4.0
        assert result.hours_lost == 4.0
        assert result.priority_score == 4.0
        assert result.estimate_confidence == EstimateConfidence.LOW

    def test_importance_multiplier_scales_priority(self) -> None:
        """importance_multiplier=1.5 should multiply priority but not hours."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.ONE_HOUR,
            freq=FrequencyBand.WEEKLY,
            urgency=frozenset({UrgencyFlag.NONE}),
            importance=1.5,
        ))
        # hours = 1.0 * 4.0 = 4.0
        assert result.hours_lost == 4.0
        # priority = 4.0 * 1.0 (urgency) * 1.5 (importance) = 6.0
        assert result.priority_score == 6.0
        assert result.estimate_confidence == EstimateConfidence.HIGH


# ---------------------------------------------------------------------------
# Multiple urgency flags
# ---------------------------------------------------------------------------

class TestMultipleUrgencyFlags:
    """When multiple urgency flags are present, the max multiplier wins."""

    def test_delivery_blocked_and_milestone_risk(self) -> None:
        """DeliveryBlocked (1.5) + MilestoneRisk (1.7) -> max is 1.7."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.ONE_HOUR,
            freq=FrequencyBand.MONTHLY,
            urgency=frozenset({
                UrgencyFlag.DELIVERY_BLOCKED,
                UrgencyFlag.MILESTONE_RISK,
            }),
        ))
        # hours = 1.0, priority = 1.0 * 1.7 * 1.0 = 1.7
        assert result.hours_lost == 1.0
        assert result.priority_score == pytest.approx(1.7)

    def test_all_urgency_flags_max_is_security(self) -> None:
        """All flags present -> SecurityComplianceRisk (2.0) wins."""
        all_flags = frozenset({
            UrgencyFlag.DELIVERY_BLOCKED,
            UrgencyFlag.MILESTONE_RISK,
            UrgencyFlag.CUSTOMER_CHURN_RISK,
            UrgencyFlag.SECURITY_COMPLIANCE_RISK,
        })
        result = score_occurrence(_inputs(
            time=TimeLostBand.ONE_HOUR,
            freq=FrequencyBand.MONTHLY,
            urgency=all_flags,
        ))
        assert result.priority_score == pytest.approx(2.0)

    def test_none_flag_with_real_flag(self) -> None:
        """If NONE is combined with a real flag, the real flag wins."""
        result = score_occurrence(_inputs(
            time=TimeLostBand.ONE_HOUR,
            freq=FrequencyBand.MONTHLY,
            urgency=frozenset({UrgencyFlag.NONE, UrgencyFlag.CUSTOMER_CHURN_RISK}),
        ))
        # max(1.0, 1.8) = 1.8
        assert result.priority_score == pytest.approx(1.8)


# ---------------------------------------------------------------------------
# compute_urgency_multiplier standalone
# ---------------------------------------------------------------------------

class TestComputeUrgencyMultiplier:
    """Tests for the compute_urgency_multiplier function in isolation."""

    def test_empty_flags_returns_none_multiplier(self) -> None:
        """Empty set should return default (1.0, same as NONE)."""
        assert compute_urgency_multiplier(frozenset()) == 1.0

    def test_single_none_flag(self) -> None:
        assert compute_urgency_multiplier(frozenset({UrgencyFlag.NONE})) == 1.0

    def test_single_delivery_blocked(self) -> None:
        assert compute_urgency_multiplier(frozenset({UrgencyFlag.DELIVERY_BLOCKED})) == 1.5

    def test_single_milestone_risk(self) -> None:
        assert compute_urgency_multiplier(frozenset({UrgencyFlag.MILESTONE_RISK})) == 1.7

    def test_single_customer_churn(self) -> None:
        assert compute_urgency_multiplier(frozenset({UrgencyFlag.CUSTOMER_CHURN_RISK})) == 1.8

    def test_single_security_compliance(self) -> None:
        assert compute_urgency_multiplier(
            frozenset({UrgencyFlag.SECURITY_COMPLIANCE_RISK})
        ) == 2.0

    @pytest.mark.parametrize(
        "flags, expected",
        [
            (frozenset({UrgencyFlag.DELIVERY_BLOCKED, UrgencyFlag.MILESTONE_RISK}), 1.7),
            (
                frozenset({
                    UrgencyFlag.DELIVERY_BLOCKED,
                    UrgencyFlag.CUSTOMER_CHURN_RISK,
                }),
                1.8,
            ),
            (
                frozenset({
                    UrgencyFlag.MILESTONE_RISK,
                    UrgencyFlag.SECURITY_COMPLIANCE_RISK,
                }),
                2.0,
            ),
        ],
    )
    def test_max_wins_parametrized(
        self, flags: frozenset[UrgencyFlag], expected: float
    ) -> None:
        assert compute_urgency_multiplier(flags) == pytest.approx(expected)


# ---------------------------------------------------------------------------
# Property: scores are always non-negative
# ---------------------------------------------------------------------------

class TestNonNegativity:
    """All score outputs must be >= 0 for any valid input combination."""

    @pytest.mark.parametrize("time_band", list(TimeLostBand))
    @pytest.mark.parametrize("freq_band", list(FrequencyBand))
    def test_scores_non_negative(
        self, time_band: TimeLostBand, freq_band: FrequencyBand
    ) -> None:
        result = score_occurrence(_inputs(time=time_band, freq=freq_band))
        assert result.hours_lost >= 0.0
        assert result.priority_score >= 0.0


# ---------------------------------------------------------------------------
# Property: monotonicity — higher bands produce higher or equal hours
# ---------------------------------------------------------------------------

class TestMonotonicity:
    """Higher time/frequency bands should produce higher or equal hours_lost."""

    def test_time_band_monotonicity(self) -> None:
        """Ordered time bands produce non-decreasing hours_lost (Monthly freq held constant)."""
        ordered_time_bands = [
            TimeLostBand.FIFTEEN_MIN,
            TimeLostBand.ONE_HOUR,
            TimeLostBand.HALF_DAY,
            TimeLostBand.FULL_DAY_PLUS,
        ]
        prev_hours = 0.0
        for band in ordered_time_bands:
            result = score_occurrence(_inputs(time=band, freq=FrequencyBand.MONTHLY))
            assert result.hours_lost >= prev_hours, (
                f"hours_lost for {band} ({result.hours_lost}) "
                f"should be >= previous ({prev_hours})"
            )
            prev_hours = result.hours_lost

    def test_frequency_band_monotonicity(self) -> None:
        """Ordered frequency bands produce non-decreasing hours_lost (1h time held constant)."""
        ordered_freq_bands = [
            FrequencyBand.MONTHLY,
            FrequencyBand.WEEKLY,
            FrequencyBand.SEVERAL_PER_WEEK,
            FrequencyBand.DAILY,
        ]
        prev_hours = 0.0
        for band in ordered_freq_bands:
            result = score_occurrence(_inputs(time=TimeLostBand.ONE_HOUR, freq=band))
            assert result.hours_lost >= prev_hours, (
                f"hours_lost for {band} ({result.hours_lost}) "
                f"should be >= previous ({prev_hours})"
            )
            prev_hours = result.hours_lost


# ---------------------------------------------------------------------------
# Confidence derivation at occurrence level
# ---------------------------------------------------------------------------

class TestOccurrenceConfidence:
    """Verify that estimate_confidence is correctly derived from band choices."""

    def test_known_bands_give_high_confidence(self) -> None:
        """When both time and frequency are known, confidence should be High."""
        for time_band in TimeLostBand:
            if time_band == TimeLostBand.UNKNOWN:
                continue
            for freq_band in FrequencyBand:
                if freq_band == FrequencyBand.UNKNOWN:
                    continue
                result = score_occurrence(_inputs(time=time_band, freq=freq_band))
                assert result.estimate_confidence == EstimateConfidence.HIGH, (
                    f"Expected High confidence for {time_band}/{freq_band}"
                )

    def test_unknown_time_forces_low(self) -> None:
        """Unknown time band always forces Low confidence regardless of frequency."""
        for freq_band in FrequencyBand:
            result = score_occurrence(
                _inputs(time=TimeLostBand.UNKNOWN, freq=freq_band)
            )
            assert result.estimate_confidence == EstimateConfidence.LOW

    def test_unknown_freq_forces_low(self) -> None:
        """Unknown frequency band always forces Low confidence regardless of time."""
        for time_band in TimeLostBand:
            result = score_occurrence(
                _inputs(time=time_band, freq=FrequencyBand.UNKNOWN)
            )
            assert result.estimate_confidence == EstimateConfidence.LOW


# ---------------------------------------------------------------------------
# Band lookup table integrity
# ---------------------------------------------------------------------------

class TestBandLookupTables:
    """Verify that the band lookup tables match spec values."""

    def test_time_lost_map_values(self) -> None:
        assert TIME_LOST_MAP[TimeLostBand.FIFTEEN_MIN] == (0.25, False)
        assert TIME_LOST_MAP[TimeLostBand.ONE_HOUR] == (1.0, False)
        assert TIME_LOST_MAP[TimeLostBand.HALF_DAY] == (4.0, False)
        assert TIME_LOST_MAP[TimeLostBand.FULL_DAY_PLUS] == (8.0, False)
        assert TIME_LOST_MAP[TimeLostBand.UNKNOWN] == (1.0, True)

    def test_frequency_map_values(self) -> None:
        assert FREQUENCY_MAP[FrequencyBand.MONTHLY] == (1.0, False)
        assert FREQUENCY_MAP[FrequencyBand.WEEKLY] == (4.0, False)
        assert FREQUENCY_MAP[FrequencyBand.SEVERAL_PER_WEEK] == (12.0, False)
        assert FREQUENCY_MAP[FrequencyBand.DAILY] == (20.0, False)
        assert FREQUENCY_MAP[FrequencyBand.UNKNOWN] == (4.0, True)

    def test_urgency_map_values(self) -> None:
        assert URGENCY_MAP[UrgencyFlag.DELIVERY_BLOCKED] == 1.5
        assert URGENCY_MAP[UrgencyFlag.MILESTONE_RISK] == 1.7
        assert URGENCY_MAP[UrgencyFlag.CUSTOMER_CHURN_RISK] == 1.8
        assert URGENCY_MAP[UrgencyFlag.SECURITY_COMPLIANCE_RISK] == 2.0
        assert URGENCY_MAP[UrgencyFlag.NONE] == 1.0

    def test_time_lost_map_covers_all_bands(self) -> None:
        for band in TimeLostBand:
            assert band in TIME_LOST_MAP

    def test_frequency_map_covers_all_bands(self) -> None:
        for band in FrequencyBand:
            assert band in FREQUENCY_MAP

    def test_urgency_map_covers_all_flags(self) -> None:
        for flag in UrgencyFlag:
            assert flag in URGENCY_MAP
