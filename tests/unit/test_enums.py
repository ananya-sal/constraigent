"""Tests for controlled vocabulary enums and pyramid taxonomy validation.

Covers:
- PYRAMID_TAXONOMY completeness (every tag present, every subtag mapped)
- validate_pyramid_pair for valid and invalid combinations
- Enum string representations for all business and scoring enums
"""

from __future__ import annotations

import pytest

from src.common.enums import (
    ArtifactType,
    ApprovalStatus,
    ConfidenceLevel,
    EligibilityStatus,
    EstimateConfidence,
    FrequencyBand,
    Group,
    Misdiagnosis,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
    TimeLostBand,
    TrendLabel,
    UrgencyFlag,
    PYRAMID_TAXONOMY,
    validate_pyramid_pair,
)


# ---------------------------------------------------------------------------
# PYRAMID_TAXONOMY completeness
# ---------------------------------------------------------------------------

class TestPyramidTaxonomyCoverage:
    """Ensure PYRAMID_TAXONOMY covers every PyramidTag and every PyramidSubtag."""

    def test_taxonomy_covers_every_pyramid_tag(self) -> None:
        """Every member of PyramidTag must be a key in PYRAMID_TAXONOMY."""
        for tag in PyramidTag:
            assert tag in PYRAMID_TAXONOMY, (
                f"PyramidTag.{tag.name} ({tag.value}) is missing from PYRAMID_TAXONOMY"
            )

    def test_no_extra_keys_in_taxonomy(self) -> None:
        """PYRAMID_TAXONOMY should not contain keys beyond what PyramidTag defines."""
        for key in PYRAMID_TAXONOMY:
            assert key in PyramidTag.__members__.values(), (
                f"PYRAMID_TAXONOMY contains unknown key: {key!r}"
            )

    def test_every_subtag_appears_in_exactly_one_tag(self) -> None:
        """Every PyramidSubtag must appear in exactly one tag's valid set."""
        subtag_to_tags: dict[PyramidSubtag, list[PyramidTag]] = {}
        for tag, subtags in PYRAMID_TAXONOMY.items():
            for subtag in subtags:
                subtag_to_tags.setdefault(subtag, []).append(tag)

        # Every subtag must be present
        for subtag in PyramidSubtag:
            assert subtag in subtag_to_tags, (
                f"PyramidSubtag.{subtag.name} ({subtag.value}) is not in any tag's valid set"
            )

        # Each subtag must appear exactly once
        for subtag, tags in subtag_to_tags.items():
            assert len(tags) == 1, (
                f"PyramidSubtag.{subtag.name} appears in multiple tags: "
                f"{[t.value for t in tags]}"
            )

    def test_no_extra_subtags_in_taxonomy(self) -> None:
        """Every subtag listed in PYRAMID_TAXONOMY must be a valid PyramidSubtag member."""
        all_subtags_in_taxonomy = set()
        for subtags in PYRAMID_TAXONOMY.values():
            all_subtags_in_taxonomy.update(subtags)

        for subtag in all_subtags_in_taxonomy:
            assert subtag in PyramidSubtag.__members__.values(), (
                f"PYRAMID_TAXONOMY contains unknown subtag: {subtag!r}"
            )


# ---------------------------------------------------------------------------
# validate_pyramid_pair
# ---------------------------------------------------------------------------

class TestValidatePyramidPair:
    """Test the validate_pyramid_pair function for valid and invalid pairs."""

    def test_all_valid_pairs_succeed(self) -> None:
        """validate_pyramid_pair must not raise for every (tag, subtag) defined in taxonomy."""
        for tag, subtags in PYRAMID_TAXONOMY.items():
            for subtag in subtags:
                # Should not raise
                validate_pyramid_pair(tag, subtag)

    @pytest.mark.parametrize(
        "tag, subtag",
        [
            (PyramidTag.STRATEGY, PyramidSubtag.SKILLS_GAP),
            (PyramidTag.GOVERNANCE, PyramidSubtag.PRIORITIES),
            (PyramidTag.STRUCTURE, PyramidSubtag.WORKLOAD_LOAD),
            (PyramidTag.CAPABILITY, PyramidSubtag.HANDOFFS),
            (PyramidTag.CAPACITY, PyramidSubtag.TOOL_FIT_ADOPTION),
            (PyramidTag.WAYS_OF_WORKING, PyramidSubtag.COMPLIANCE_OVERHEAD),
            (PyramidTag.SYSTEMS, PyramidSubtag.CLARITY),
            (PyramidTag.POLICY, PyramidSubtag.FOCUS_INTERRUPTIONS),
        ],
    )
    def test_invalid_pairs_raise_value_error(
        self, tag: PyramidTag, subtag: PyramidSubtag
    ) -> None:
        """validate_pyramid_pair must raise ValueError for cross-tag subtag usage."""
        with pytest.raises(ValueError, match="not valid for tag"):
            validate_pyramid_pair(tag, subtag)

    def test_error_message_includes_valid_subtags(self) -> None:
        """The error message should list the valid subtags for the given tag."""
        with pytest.raises(ValueError, match="Priorities") as exc_info:
            validate_pyramid_pair(PyramidTag.STRATEGY, PyramidSubtag.SKILLS_GAP)
        # The error message lists valid subtags for Strategy
        error_msg = str(exc_info.value)
        assert "Priorities" in error_msg
        assert "Clarity" in error_msg
        assert "RoadmapAlignment" in error_msg


# ---------------------------------------------------------------------------
# Enum string representations
# ---------------------------------------------------------------------------

class TestEnumStringValues:
    """Verify that every enum member has the expected string value."""

    def test_subsidiary_values(self) -> None:
        expected = {"AVC", "Draftable", "Pathfindr", "Affinda Platform"}
        actual = {member.value for member in Subsidiary}
        assert actual == expected

    def test_group_values(self) -> None:
        expected = {
            "Product",
            "Software/Eng",
            "Sales",
            "Marketing",
            "External Advisory",
            "Internal expert advisory",
        }
        actual = {member.value for member in Group}
        assert actual == expected

    def test_seniority_values(self) -> None:
        expected = {"IC", "Team Leader", "Business Leader"}
        actual = {member.value for member in Seniority}
        assert actual == expected

    def test_pyramid_tag_values(self) -> None:
        expected = {
            "Strategy",
            "Governance",
            "Structure",
            "Capability",
            "Capacity",
            "WaysOfWorking",
            "Systems",
            "Policy",
        }
        actual = {member.value for member in PyramidTag}
        assert actual == expected

    def test_pyramid_subtag_count(self) -> None:
        """There should be exactly 25 subtags (3+3+3+3+3+4+3+3)."""
        assert len(PyramidSubtag) == 25

    def test_time_lost_band_values(self) -> None:
        expected = {"15m", "1h", "HalfDay", "FullDayPlus", "Unknown"}
        actual = {member.value for member in TimeLostBand}
        assert actual == expected

    def test_frequency_band_values(self) -> None:
        expected = {"Monthly", "Weekly", "SeveralPerWeek", "Daily", "Unknown"}
        actual = {member.value for member in FrequencyBand}
        assert actual == expected

    def test_urgency_flag_values(self) -> None:
        expected = {
            "DeliveryBlocked",
            "MilestoneRisk",
            "CustomerChurnRisk",
            "SecurityComplianceRisk",
            "None",
        }
        actual = {member.value for member in UrgencyFlag}
        assert actual == expected

    def test_estimate_confidence_values(self) -> None:
        expected = {"Low", "Med", "High"}
        actual = {member.value for member in EstimateConfidence}
        assert actual == expected

    def test_misdiagnosis_values(self) -> None:
        expected = {"Y", "N", "Unsure"}
        actual = {member.value for member in Misdiagnosis}
        assert actual == expected

    def test_eligibility_status_values(self) -> None:
        expected = {"Eligible", "Ineligible"}
        actual = {member.value for member in EligibilityStatus}
        assert actual == expected

    def test_approval_status_values(self) -> None:
        expected = {"Pending", "Approved", "Discarded", "Expired"}
        actual = {member.value for member in ApprovalStatus}
        assert actual == expected

    def test_confidence_level_values(self) -> None:
        expected = {"Unconfirmed", "Confirmed", "MultiSourceConfirmed"}
        actual = {member.value for member in ConfidenceLevel}
        assert actual == expected

    def test_trend_label_values(self) -> None:
        expected = {"Up", "Down", "Flat"}
        actual = {member.value for member in TrendLabel}
        assert actual == expected

    def test_artifact_type_values(self) -> None:
        expected = {"Notion", "Zendesk", "Other"}
        actual = {member.value for member in ArtifactType}
        assert actual == expected

    def test_all_enums_are_str_enums(self) -> None:
        """All enums should be StrEnums, so their string value equals their value."""
        all_enums = [
            Subsidiary, Group, Seniority, PyramidTag, PyramidSubtag,
            TimeLostBand, FrequencyBand, UrgencyFlag, EstimateConfidence,
            Misdiagnosis, EligibilityStatus, ApprovalStatus, ConfidenceLevel,
            TrendLabel, ArtifactType,
        ]
        for enum_cls in all_enums:
            for member in enum_cls:
                assert str(member) == member.value, (
                    f"{enum_cls.__name__}.{member.name}: "
                    f"str() = {str(member)!r}, value = {member.value!r}"
                )
