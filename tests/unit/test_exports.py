"""Tests for the CSV export module.

Covers:
- export_occurrences_csv produces valid CSV with correct headers
- CSV does NOT contain "name", "email", or "display_name" columns (privacy check)
- CSV row count matches occurrence count + 1 (header)
- export_canonicals_csv produces valid CSV with correct headers
- export_rollups_csv produces valid CSV with correct headers
- Empty input lists produce CSV with only headers
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime

import pytest

from src.common.enums import (
    ConfidenceLevel,
    FrequencyBand,
    Group,
    PyramidSubtag,
    PyramidTag,
    Seniority,
    Subsidiary,
    TimeLostBand,
    TrendLabel,
    UrgencyFlag,
)
from src.common.schemas.canonical import CanonicalConstraint
from src.common.schemas.rollup import RollupMetrics
from src.dashboard.exports import (
    export_canonicals_csv,
    export_occurrences_csv,
    export_rollups_csv,
)

# Import the test helper from conftest (available as a module-level function)
from tests.conftest import make_occurrence


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_csv(csv_text: str) -> list[list[str]]:
    """Parse a CSV string into a list of rows (each row is a list of strings)."""
    reader = csv.reader(io.StringIO(csv_text))
    return list(reader)


def _make_canonical(
    *,
    title: str = "Unclear ownership of feature X",
    pyramid_tag: PyramidTag = PyramidTag.STRUCTURE,
    pyramid_subtag: PyramidSubtag = PyramidSubtag.OWNERSHIP_GAPS_OVERLAP,
    occurrence_ids: list[uuid.UUID] | None = None,
    unique_reporter_count: int = 2,
    artifact_count: int = 1,
    confidence_level: ConfidenceLevel = ConfidenceLevel.CONFIRMED,
    confidence_multiplier: float = 1.0,
    total_hours_lost: float = 12.0,
    base_priority_score: float = 12.0,
    canonical_priority_score: float = 12.0,
) -> CanonicalConstraint:
    """Create a CanonicalConstraint with sensible defaults for testing."""
    return CanonicalConstraint(
        canonical_id=uuid.uuid4(),
        title=title,
        pyramid_tag=pyramid_tag,
        pyramid_subtag=pyramid_subtag,
        occurrence_ids=occurrence_ids or [uuid.uuid4()],
        unique_reporter_count=unique_reporter_count,
        artifact_count=artifact_count,
        confidence_level=confidence_level,
        confidence_multiplier=confidence_multiplier,
        total_hours_lost=total_hours_lost,
        base_priority_score=base_priority_score,
        canonical_priority_score=canonical_priority_score,
        top_evidence_quotes=["[PERSON_1] said the handoff was unclear"],
        week_over_week_delta=0.0,
        trend_label=TrendLabel.FLAT,
    )


def _make_rollup(
    *,
    pyramid_tag: PyramidTag = PyramidTag.CAPACITY,
    pyramid_subtag: PyramidSubtag = PyramidSubtag.WORKLOAD_LOAD,
    subsidiary: Subsidiary | None = Subsidiary.AVC,
    group: Group | None = Group.SOFTWARE_ENG,
    seniority: Seniority | None = Seniority.IC,
    rollup_total_hours: float = 40.0,
    rollup_total_base_priority: float = 40.0,
    rollup_total_priority: float = 48.0,
    rollup_unique_people_affected: int = 5,
    rollup_constraint_count: int = 3,
) -> RollupMetrics:
    """Create a RollupMetrics with sensible defaults for testing."""
    return RollupMetrics(
        pyramid_tag=pyramid_tag,
        pyramid_subtag=pyramid_subtag,
        subsidiary=subsidiary,
        group=group,
        seniority=seniority,
        time_window_start=date(2025, 1, 1),
        time_window_end=date(2025, 3, 31),
        rollup_total_hours=rollup_total_hours,
        rollup_total_base_priority=rollup_total_base_priority,
        rollup_total_priority=rollup_total_priority,
        rollup_unique_people_affected=rollup_unique_people_affected,
        rollup_constraint_count=rollup_constraint_count,
    )


# ---------------------------------------------------------------------------
# Occurrences CSV
# ---------------------------------------------------------------------------

class TestExportOccurrencesCsv:
    """Tests for export_occurrences_csv."""

    def test_produces_valid_csv_with_correct_headers(self) -> None:
        """The output should be parseable CSV with the expected column headers."""
        occ = make_occurrence()
        csv_text = export_occurrences_csv([occ])
        rows = _parse_csv(csv_text)

        assert len(rows) >= 2  # header + at least 1 data row

        headers = rows[0]
        expected_headers = [
            "occurrence_id",
            "meeting_id",
            "subsidiary",
            "group",
            "seniority",
            "pyramid_tag",
            "pyramid_subtag",
            "reported_constraint",
            "observed_symptom",
            "hypothesised_root_cause",
            "misdiagnosis",
            "time_lost_band",
            "frequency_band",
            "urgency_flags",
            "importance_multiplier",
            "estimate_confidence",
            "occurrence_hours_lost",
            "occurrence_priority_score",
            "evidence_quote_redacted",
            "artifact_count",
            "evidence_strength",
            "status",
            "created_at",
        ]
        assert headers == expected_headers

    def test_csv_does_not_contain_pii_columns(self) -> None:
        """CSV must NOT include 'name', 'email', or 'display_name' columns (privacy)."""
        occ = make_occurrence()
        csv_text = export_occurrences_csv([occ])
        rows = _parse_csv(csv_text)
        headers_lower = [h.lower() for h in rows[0]]

        forbidden_columns = ["name", "email", "display_name", "person_id"]
        for col in forbidden_columns:
            assert col not in headers_lower, (
                f"Privacy violation: column '{col}' must not appear in occurrence exports"
            )

    def test_row_count_matches_occurrence_count_plus_header(self) -> None:
        """Number of CSV rows should equal number of occurrences + 1 (header)."""
        occurrences = [make_occurrence() for _ in range(5)]
        csv_text = export_occurrences_csv(occurrences)
        rows = _parse_csv(csv_text)
        # Filter out any trailing empty rows that csv.reader may produce
        non_empty_rows = [r for r in rows if any(cell.strip() for cell in r)]
        assert len(non_empty_rows) == 5 + 1

    def test_single_occurrence_values_correct(self) -> None:
        """Data row values should match the occurrence fields."""
        occ = make_occurrence(
            subsidiary=Subsidiary.DRAFTABLE,
            group=Group.PRODUCT,
            seniority=Seniority.TEAM_LEADER,
            pyramid_tag=PyramidTag.GOVERNANCE,
            pyramid_subtag=PyramidSubtag.APPROVAL_LATENCY,
            reported_constraint="Slow approvals",
            time_lost_band=TimeLostBand.HALF_DAY,
            frequency_band=FrequencyBand.WEEKLY,
            hours_lost=16.0,
            priority_score=16.0,
        )
        csv_text = export_occurrences_csv([occ])
        rows = _parse_csv(csv_text)
        data = rows[1]
        headers = rows[0]

        # Check specific values by column name
        idx = {h: i for i, h in enumerate(headers)}
        assert data[idx["subsidiary"]] == "Draftable"
        assert data[idx["group"]] == "Product"
        assert data[idx["seniority"]] == "Team Leader"
        assert data[idx["pyramid_tag"]] == "Governance"
        assert data[idx["pyramid_subtag"]] == "ApprovalLatency"
        assert data[idx["reported_constraint"]] == "Slow approvals"
        assert data[idx["time_lost_band"]] == "HalfDay"
        assert data[idx["frequency_band"]] == "Weekly"
        assert data[idx["occurrence_hours_lost"]] == "16.0"
        assert data[idx["occurrence_priority_score"]] == "16.0"

    def test_empty_occurrences_produces_header_only(self) -> None:
        """An empty list of occurrences should produce CSV with only the header row."""
        csv_text = export_occurrences_csv([])
        rows = _parse_csv(csv_text)
        non_empty_rows = [r for r in rows if any(cell.strip() for cell in r)]
        assert len(non_empty_rows) == 1  # header only
        assert rows[0][0] == "occurrence_id"

    def test_urgency_flags_pipe_separated(self) -> None:
        """Multiple urgency flags should be pipe-separated in the CSV."""
        occ = make_occurrence(
            urgency_flags=frozenset({
                UrgencyFlag.DELIVERY_BLOCKED,
                UrgencyFlag.MILESTONE_RISK,
            }),
        )
        csv_text = export_occurrences_csv([occ])
        rows = _parse_csv(csv_text)
        headers = rows[0]
        idx = headers.index("urgency_flags")
        flags_str = rows[1][idx]
        # Both flags should appear, pipe-separated
        flag_values = set(flags_str.split("|"))
        assert "DeliveryBlocked" in flag_values
        assert "MilestoneRisk" in flag_values


# ---------------------------------------------------------------------------
# Canonicals CSV
# ---------------------------------------------------------------------------

class TestExportCanonicalsCsv:
    """Tests for export_canonicals_csv."""

    def test_produces_valid_csv_with_correct_headers(self) -> None:
        """The output should be parseable CSV with the expected column headers."""
        canon = _make_canonical()
        csv_text = export_canonicals_csv([canon])
        rows = _parse_csv(csv_text)

        assert len(rows) >= 2

        expected_headers = [
            "canonical_id",
            "title",
            "pyramid_tag",
            "pyramid_subtag",
            "occurrence_count",
            "unique_reporter_count",
            "artifact_count",
            "confidence_level",
            "confidence_multiplier",
            "total_hours_lost",
            "base_priority_score",
            "canonical_priority_score",
            "trend_label",
            "week_over_week_delta",
            "evidence_strength_distribution",
            "stable_key",
            "canonical_aliases",
            "updated_at",
        ]
        assert rows[0] == expected_headers

    def test_canonical_values_correct(self) -> None:
        """Data row values should match the canonical constraint fields."""
        occ_ids = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
        canon = _make_canonical(
            title="Rework due to unclear specs",
            pyramid_tag=PyramidTag.WAYS_OF_WORKING,
            pyramid_subtag=PyramidSubtag.REWORK_QUALITY_LOOPS,
            occurrence_ids=occ_ids,
            unique_reporter_count=3,
            artifact_count=2,
            confidence_level=ConfidenceLevel.MULTI_SOURCE_CONFIRMED,
            confidence_multiplier=1.2,
            total_hours_lost=24.0,
            base_priority_score=30.0,
            canonical_priority_score=36.0,
        )
        csv_text = export_canonicals_csv([canon])
        rows = _parse_csv(csv_text)
        headers = rows[0]
        data = rows[1]
        idx = {h: i for i, h in enumerate(headers)}

        assert data[idx["title"]] == "Rework due to unclear specs"
        assert data[idx["pyramid_tag"]] == "WaysOfWorking"
        assert data[idx["pyramid_subtag"]] == "ReworkQualityLoops"
        assert data[idx["occurrence_count"]] == "3"
        assert data[idx["unique_reporter_count"]] == "3"
        assert data[idx["artifact_count"]] == "2"
        assert data[idx["confidence_level"]] == "MultiSourceConfirmed"
        assert data[idx["confidence_multiplier"]] == "1.2"
        assert data[idx["total_hours_lost"]] == "24.0"
        assert data[idx["base_priority_score"]] == "30.0"
        assert data[idx["canonical_priority_score"]] == "36.0"
        assert data[idx["trend_label"]] == "Flat"

    def test_empty_canonicals_produces_header_only(self) -> None:
        """An empty list should produce CSV with only the header row."""
        csv_text = export_canonicals_csv([])
        rows = _parse_csv(csv_text)
        non_empty_rows = [r for r in rows if any(cell.strip() for cell in r)]
        assert len(non_empty_rows) == 1
        assert rows[0][0] == "canonical_id"

    def test_row_count_matches_canonical_count_plus_header(self) -> None:
        """Number of CSV rows should equal number of canonicals + 1 (header)."""
        canonicals = [_make_canonical() for _ in range(4)]
        csv_text = export_canonicals_csv(canonicals)
        rows = _parse_csv(csv_text)
        non_empty_rows = [r for r in rows if any(cell.strip() for cell in r)]
        assert len(non_empty_rows) == 4 + 1

    def test_canonicals_csv_does_not_contain_pii_columns(self) -> None:
        """Canonical CSV must not contain PII-related columns."""
        canon = _make_canonical()
        csv_text = export_canonicals_csv([canon])
        rows = _parse_csv(csv_text)
        headers_lower = [h.lower() for h in rows[0]]

        forbidden_columns = ["name", "email", "display_name", "person_id"]
        for col in forbidden_columns:
            assert col not in headers_lower, (
                f"Privacy violation: column '{col}' must not appear in canonical exports"
            )


# ---------------------------------------------------------------------------
# Rollups CSV
# ---------------------------------------------------------------------------

class TestExportRollupsCsv:
    """Tests for export_rollups_csv."""

    def test_produces_valid_csv_with_correct_headers(self) -> None:
        """The output should be parseable CSV with the expected column headers."""
        rollup = _make_rollup()
        csv_text = export_rollups_csv([rollup])
        rows = _parse_csv(csv_text)

        assert len(rows) >= 2

        expected_headers = [
            "pyramid_tag",
            "pyramid_subtag",
            "subsidiary",
            "group",
            "seniority",
            "time_window_start",
            "time_window_end",
            "rollup_total_hours",
            "rollup_total_base_priority",
            "rollup_total_priority",
            "rollup_unique_people_affected",
            "rollup_constraint_count",
        ]
        assert rows[0] == expected_headers

    def test_rollup_values_correct(self) -> None:
        """Data row values should match the rollup fields."""
        rollup = _make_rollup(
            pyramid_tag=PyramidTag.SYSTEMS,
            pyramid_subtag=PyramidSubtag.TOOL_FIT_ADOPTION,
            subsidiary=Subsidiary.PATHFINDR,
            group=Group.SALES,
            seniority=Seniority.BUSINESS_LEADER,
            rollup_total_hours=100.0,
            rollup_total_base_priority=80.0,
            rollup_total_priority=96.0,
            rollup_unique_people_affected=10,
            rollup_constraint_count=7,
        )
        csv_text = export_rollups_csv([rollup])
        rows = _parse_csv(csv_text)
        headers = rows[0]
        data = rows[1]
        idx = {h: i for i, h in enumerate(headers)}

        assert data[idx["pyramid_tag"]] == "Systems"
        assert data[idx["pyramid_subtag"]] == "ToolFitAdoption"
        assert data[idx["subsidiary"]] == "Pathfindr"
        assert data[idx["group"]] == "Sales"
        assert data[idx["seniority"]] == "Business Leader"
        assert data[idx["time_window_start"]] == "2025-01-01"
        assert data[idx["time_window_end"]] == "2025-03-31"
        assert data[idx["rollup_total_hours"]] == "100.0"
        assert data[idx["rollup_total_base_priority"]] == "80.0"
        assert data[idx["rollup_total_priority"]] == "96.0"
        assert data[idx["rollup_unique_people_affected"]] == "10"
        assert data[idx["rollup_constraint_count"]] == "7"

    def test_empty_rollups_produces_header_only(self) -> None:
        """An empty list should produce CSV with only the header row."""
        csv_text = export_rollups_csv([])
        rows = _parse_csv(csv_text)
        non_empty_rows = [r for r in rows if any(cell.strip() for cell in r)]
        assert len(non_empty_rows) == 1
        assert rows[0][0] == "pyramid_tag"

    def test_row_count_matches_rollup_count_plus_header(self) -> None:
        """Number of CSV rows should equal number of rollups + 1 (header)."""
        rollups = [_make_rollup() for _ in range(3)]
        csv_text = export_rollups_csv(rollups)
        rows = _parse_csv(csv_text)
        non_empty_rows = [r for r in rows if any(cell.strip() for cell in r)]
        assert len(non_empty_rows) == 3 + 1

    def test_optional_dimensions_empty_when_none(self) -> None:
        """When optional slice dims are None, CSV should have empty strings."""
        rollup = _make_rollup(
            subsidiary=None,
            group=None,
            seniority=None,
        )
        # Override time window to None as well
        rollup.time_window_start = None
        rollup.time_window_end = None

        csv_text = export_rollups_csv([rollup])
        rows = _parse_csv(csv_text)
        headers = rows[0]
        data = rows[1]
        idx = {h: i for i, h in enumerate(headers)}

        assert data[idx["subsidiary"]] == ""
        assert data[idx["group"]] == ""
        assert data[idx["seniority"]] == ""
        assert data[idx["time_window_start"]] == ""
        assert data[idx["time_window_end"]] == ""

    def test_rollups_csv_does_not_contain_pii_columns(self) -> None:
        """Rollup CSV must not contain PII-related columns."""
        rollup = _make_rollup()
        csv_text = export_rollups_csv([rollup])
        rows = _parse_csv(csv_text)
        headers_lower = [h.lower() for h in rows[0]]

        forbidden_columns = ["name", "email", "display_name", "person_id"]
        for col in forbidden_columns:
            assert col not in headers_lower, (
                f"Privacy violation: column '{col}' must not appear in rollup exports"
            )
