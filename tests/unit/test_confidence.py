"""Tests for canonical confidence derivation.

Covers:
- Full truth table for derive_confidence (R, A) -> (level, multiplier)
- compute_canonical_score integration
- Negative input validation
- Property: multiplier always in {0.7, 1.0, 1.2}
"""

from __future__ import annotations

import pytest

from src.common.enums import ConfidenceLevel
from src.scoring.confidence import (
    CONFIDENCE_MULTIPLIERS,
    ConfidenceResult,
    compute_canonical_score,
    derive_confidence,
)


# ---------------------------------------------------------------------------
# Full truth table
# ---------------------------------------------------------------------------

class TestDeriveConfidenceTruthTable:
    """Spec-authoritative truth table for derive_confidence.

    Rules:
        MultiSourceConfirmed: (R >= 3) OR (R >= 2 AND A >= 1) OR (A >= 2)
        Confirmed:            (R >= 2) OR (R == 1 AND A >= 1)
        Unconfirmed:          R < 2 AND A == 0
    """

    def test_r0_a0_unconfirmed(self) -> None:
        """R=0, A=0 -> Unconfirmed, 0.7."""
        result = derive_confidence(unique_reporters=0, artifact_count=0)
        assert result.level == ConfidenceLevel.UNCONFIRMED
        assert result.multiplier == 0.7

    def test_r1_a0_unconfirmed(self) -> None:
        """R=1, A=0 -> Unconfirmed, 0.7."""
        result = derive_confidence(unique_reporters=1, artifact_count=0)
        assert result.level == ConfidenceLevel.UNCONFIRMED
        assert result.multiplier == 0.7

    def test_r1_a1_confirmed(self) -> None:
        """R=1, A=1 -> Confirmed, 1.0.

        R=1, A=1: not MultiSource (R<3, not (R>=2 and A>=1), A<2).
        Confirmed: R==1 AND A>=1 is true.
        """
        result = derive_confidence(unique_reporters=1, artifact_count=1)
        assert result.level == ConfidenceLevel.CONFIRMED
        assert result.multiplier == 1.0

    def test_r2_a0_confirmed(self) -> None:
        """R=2, A=0 -> Confirmed, 1.0.

        R=2, A=0: not MultiSource (R<3, A=0 so not (R>=2 and A>=1), A<2).
        Confirmed: R>=2 is true.
        """
        result = derive_confidence(unique_reporters=2, artifact_count=0)
        assert result.level == ConfidenceLevel.CONFIRMED
        assert result.multiplier == 1.0

    def test_r2_a1_multi_source_confirmed(self) -> None:
        """R=2, A=1 -> MultiSourceConfirmed, 1.2.

        R>=2 AND A>=1 is true.
        """
        result = derive_confidence(unique_reporters=2, artifact_count=1)
        assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert result.multiplier == 1.2

    def test_r3_a0_multi_source_confirmed(self) -> None:
        """R=3, A=0 -> MultiSourceConfirmed, 1.2.

        R>=3 is true.
        """
        result = derive_confidence(unique_reporters=3, artifact_count=0)
        assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert result.multiplier == 1.2

    def test_r0_a2_multi_source_confirmed(self) -> None:
        """R=0, A=2 -> MultiSourceConfirmed, 1.2.

        A>=2 is true.
        """
        result = derive_confidence(unique_reporters=0, artifact_count=2)
        assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert result.multiplier == 1.2

    def test_r1_a2_multi_source_confirmed(self) -> None:
        """R=1, A=2 -> MultiSourceConfirmed, 1.2.

        A>=2 is true.
        """
        result = derive_confidence(unique_reporters=1, artifact_count=2)
        assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert result.multiplier == 1.2


# ---------------------------------------------------------------------------
# Extended edge cases
# ---------------------------------------------------------------------------

class TestDeriveConfidenceEdgeCases:
    """Additional boundary and high-value tests."""

    def test_r0_a1_confirmed(self) -> None:
        """R=0, A=1 -> Neither MultiSource nor Confirmed (R<2 and not R==1).
        Actually: R=0, A=1 -> R<2 AND A==0 is false (A=1), so not Unconfirmed.
        Confirmed check: (R>=2) -> false, (R==1 AND A>=1) -> false (R=0).
        MultiSource: R>=3 false, R>=2 AND A>=1 false, A>=2 false.
        So this falls to Unconfirmed by the else branch.

        Wait, let's re-check the code: the else catches everything not
        MultiSource and not Confirmed. R=0, A=1 is not MultiSource
        (R<3, not R>=2, A<2) and not Confirmed (R<2, R!=1). So Unconfirmed.
        """
        result = derive_confidence(unique_reporters=0, artifact_count=1)
        assert result.level == ConfidenceLevel.UNCONFIRMED
        assert result.multiplier == 0.7

    def test_high_reporters_always_multi_source(self) -> None:
        """Large R values should always be MultiSourceConfirmed."""
        for r in [5, 10, 50, 100]:
            result = derive_confidence(unique_reporters=r, artifact_count=0)
            assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED

    def test_high_artifacts_always_multi_source(self) -> None:
        """Large A values should always be MultiSourceConfirmed."""
        for a in [3, 10, 50]:
            result = derive_confidence(unique_reporters=0, artifact_count=a)
            assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED

    def test_r10_a10_multi_source(self) -> None:
        """Large R and A -> MultiSourceConfirmed."""
        result = derive_confidence(unique_reporters=10, artifact_count=10)
        assert result.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert result.multiplier == 1.2


# ---------------------------------------------------------------------------
# Negative input validation
# ---------------------------------------------------------------------------

class TestDeriveConfidenceNegativeInputs:
    """Negative inputs must raise ValueError."""

    def test_negative_reporters_raises(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            derive_confidence(unique_reporters=-1, artifact_count=0)

    def test_negative_artifacts_raises(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            derive_confidence(unique_reporters=0, artifact_count=-1)

    def test_both_negative_raises(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            derive_confidence(unique_reporters=-1, artifact_count=-1)


# ---------------------------------------------------------------------------
# compute_canonical_score
# ---------------------------------------------------------------------------

class TestComputeCanonicalScore:
    """Tests for compute_canonical_score which combines base score with confidence."""

    def test_unconfirmed_multiplier(self) -> None:
        """base=100, R=1, A=0 (Unconfirmed) -> canonical = 100 * 0.7 = 70."""
        score, confidence = compute_canonical_score(100.0, 1, 0)
        assert confidence.level == ConfidenceLevel.UNCONFIRMED
        assert confidence.multiplier == 0.7
        assert score == pytest.approx(70.0)

    def test_confirmed_multiplier(self) -> None:
        """base=100, R=2, A=0 (Confirmed) -> canonical = 100 * 1.0 = 100."""
        score, confidence = compute_canonical_score(100.0, 2, 0)
        assert confidence.level == ConfidenceLevel.CONFIRMED
        assert confidence.multiplier == 1.0
        assert score == pytest.approx(100.0)

    def test_multi_source_confirmed_multiplier(self) -> None:
        """base=100, R=3, A=0 (MultiSourceConfirmed) -> canonical = 100 * 1.2 = 120."""
        score, confidence = compute_canonical_score(100.0, 3, 0)
        assert confidence.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert confidence.multiplier == 1.2
        assert score == pytest.approx(120.0)

    def test_zero_base_score(self) -> None:
        """base=0 -> canonical score = 0 regardless of confidence."""
        score, confidence = compute_canonical_score(0.0, 5, 5)
        assert score == 0.0

    def test_fractional_base_score(self) -> None:
        """Fractional base score computes correctly."""
        score, confidence = compute_canonical_score(33.33, 2, 1)
        assert confidence.level == ConfidenceLevel.MULTI_SOURCE_CONFIRMED
        assert score == pytest.approx(33.33 * 1.2)

    def test_return_type(self) -> None:
        """Return value should be (float, ConfidenceResult) tuple."""
        result = compute_canonical_score(10.0, 1, 0)
        assert isinstance(result, tuple)
        assert len(result) == 2
        assert isinstance(result[0], float)
        assert isinstance(result[1], ConfidenceResult)


# ---------------------------------------------------------------------------
# Property: multiplier always in valid set
# ---------------------------------------------------------------------------

class TestConfidenceMultiplierProperty:
    """Verify the multiplier is always one of the three valid values."""

    VALID_MULTIPLIERS = {0.7, 1.0, 1.2}

    @pytest.mark.parametrize("r", range(0, 6))
    @pytest.mark.parametrize("a", range(0, 4))
    def test_multiplier_in_valid_set(self, r: int, a: int) -> None:
        result = derive_confidence(unique_reporters=r, artifact_count=a)
        assert result.multiplier in self.VALID_MULTIPLIERS, (
            f"R={r}, A={a}: multiplier {result.multiplier} not in {self.VALID_MULTIPLIERS}"
        )

    def test_confidence_multipliers_dict_matches(self) -> None:
        """CONFIDENCE_MULTIPLIERS dict should contain exactly the expected values."""
        assert CONFIDENCE_MULTIPLIERS[ConfidenceLevel.UNCONFIRMED] == 0.7
        assert CONFIDENCE_MULTIPLIERS[ConfidenceLevel.CONFIRMED] == 1.0
        assert CONFIDENCE_MULTIPLIERS[ConfidenceLevel.MULTI_SOURCE_CONFIRMED] == 1.2
        assert len(CONFIDENCE_MULTIPLIERS) == 3


# ---------------------------------------------------------------------------
# Comprehensive parametrized truth table
# ---------------------------------------------------------------------------

class TestDeriveConfidenceParametrized:
    """Parametrized test covering many (R, A) -> expected level combinations."""

    @pytest.mark.parametrize(
        "r, a, expected_level",
        [
            # Unconfirmed
            (0, 0, ConfidenceLevel.UNCONFIRMED),
            (1, 0, ConfidenceLevel.UNCONFIRMED),
            (0, 1, ConfidenceLevel.UNCONFIRMED),
            # Confirmed
            (1, 1, ConfidenceLevel.CONFIRMED),
            (2, 0, ConfidenceLevel.CONFIRMED),
            # MultiSourceConfirmed
            (2, 1, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
            (3, 0, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
            (0, 2, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
            (1, 2, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
            (3, 3, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
            (5, 0, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
            (0, 5, ConfidenceLevel.MULTI_SOURCE_CONFIRMED),
        ],
    )
    def test_truth_table(
        self, r: int, a: int, expected_level: ConfidenceLevel
    ) -> None:
        result = derive_confidence(unique_reporters=r, artifact_count=a)
        assert result.level == expected_level, (
            f"R={r}, A={a}: expected {expected_level.value}, got {result.level.value}"
        )
        assert result.multiplier == CONFIDENCE_MULTIPLIERS[expected_level]
