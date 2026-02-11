"""SQLAlchemy 2.0 ORM models for the constraint-agent system.

These models mirror the Pydantic schemas defined in ``src.common.schemas`` and
use the controlled-vocabulary enums from ``src.common.enums``.

Two declarative bases are provided so that Alembic (or any migration tool) can
target them independently:

* **RestrictedBase** (``schema="restricted"``) -- PersonIdentity, EmployeeTagProfile.
  Contains PII; access is limited to HR admin tooling.
* **Base** (``schema="public"``) -- all other entities.  Analytics-safe; never
  contains raw names or emails.

All UUID primary keys use ``postgresql.UUID(as_uuid=True)`` so Python ``uuid.UUID``
objects round-trip transparently with asyncpg.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    func,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
)
from sqlalchemy.types import Enum as SAEnum, JSON

from src.common.enums import (
    ApprovalStatus,
    ConfidenceLevel,
    EligibilityStatus,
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
    TrendLabel,
    UrgencyFlag,
)


# ---------------------------------------------------------------------------
# Naming conventions (keeps Alembic auto-generated names deterministic)
# ---------------------------------------------------------------------------

_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# Separate MetaData objects so each base targets its own PG schema.
_restricted_metadata = MetaData(
    schema="restricted", naming_convention=_NAMING_CONVENTION
)
_public_metadata = MetaData(
    schema="public", naming_convention=_NAMING_CONVENTION
)


# ---------------------------------------------------------------------------
# Declarative bases
# ---------------------------------------------------------------------------

class RestrictedBase(DeclarativeBase):
    """Base for tables in the ``restricted`` PostgreSQL schema (PII data)."""

    metadata = _restricted_metadata


class Base(DeclarativeBase):
    """Base for tables in the ``public`` PostgreSQL schema (analytics-safe)."""

    metadata = _public_metadata


# ---------------------------------------------------------------------------
# Reusable SA Enum types (created once, shared across columns)
# ---------------------------------------------------------------------------
# Using ``create_constraint=True`` and ``native_enum=True`` (the default for
# PostgreSQL) so that the DB enforces the controlled vocabulary.

_subsidiary_enum = SAEnum(Subsidiary, name="subsidiary", create_constraint=True)
_group_enum = SAEnum(Group, name="group_tag", create_constraint=True)
_seniority_enum = SAEnum(Seniority, name="seniority", create_constraint=True)
_pyramid_tag_enum = SAEnum(PyramidTag, name="pyramid_tag", create_constraint=True)
_pyramid_subtag_enum = SAEnum(
    PyramidSubtag, name="pyramid_subtag", create_constraint=True
)
_eligibility_enum = SAEnum(
    EligibilityStatus, name="eligibility_status", create_constraint=True
)
_approval_enum = SAEnum(
    ApprovalStatus, name="approval_status", create_constraint=True
)
_misdiagnosis_enum = SAEnum(
    Misdiagnosis, name="misdiagnosis", create_constraint=True
)
_time_lost_enum = SAEnum(
    TimeLostBand, name="time_lost_band", create_constraint=True
)
_frequency_enum = SAEnum(
    FrequencyBand, name="frequency_band", create_constraint=True
)
_estimate_conf_enum = SAEnum(
    EstimateConfidence, name="estimate_confidence", create_constraint=True
)
_confidence_level_enum = SAEnum(
    ConfidenceLevel, name="confidence_level", create_constraint=True
)
_trend_label_enum = SAEnum(
    TrendLabel, name="trend_label", create_constraint=True
)

sa_evidence_strength = SAEnum(
    "QuoteOnly", "QuotePlusArtifact", "MultiArtifact",
    name="evidencestrength",
    create_constraint=True,
    native_enum=True,
)

sa_occurrence_status = SAEnum(
    "Draft", "Published",
    name="occurrencestatus",
    create_constraint=True,
    native_enum=True,
)


# ===================================================================
# RESTRICTED SCHEMA MODELS
# ===================================================================


class PersonIdentityModel(RestrictedBase):
    """Restricted PII record — maps to ``restricted.person_identities``.

    Only HR admin tooling should query this table.
    """

    __tablename__ = "person_identities"

    person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # --- relationships ---
    tag_profiles: Mapped[List["EmployeeTagProfileModel"]] = relationship(
        back_populates="person", cascade="all, delete-orphan"
    )


class EmployeeTagProfileModel(RestrictedBase):
    """Business tags for an employee — maps to ``restricted.employee_tag_profiles``.

    The tag fields (subsidiary, group, seniority) are analytics-safe.
    The person_id link is restricted.
    """

    __tablename__ = "employee_tag_profiles"

    # Composite PK: person_id + effective_from lets us version tag changes.
    person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("restricted.person_identities.person_id", ondelete="CASCADE"),
        primary_key=True,
    )
    effective_from: Mapped[date] = mapped_column(
        Date, primary_key=True, default=date.today
    )
    subsidiary: Mapped[Subsidiary] = mapped_column(
        _subsidiary_enum, nullable=False
    )
    group: Mapped[Group] = mapped_column(_group_enum, nullable=False)
    seniority: Mapped[Seniority] = mapped_column(
        _seniority_enum, nullable=False
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # --- relationships ---
    person: Mapped["PersonIdentityModel"] = relationship(
        back_populates="tag_profiles"
    )


# ===================================================================
# PUBLIC SCHEMA MODELS
# ===================================================================


class MeetingModel(Base):
    """A 1:1 Teams meeting tracked by the system — maps to ``public.meetings``."""

    __tablename__ = "meetings"

    meeting_id: Mapped[str] = mapped_column(
        String(512), primary_key=True, comment="Graph / Teams meeting ID"
    )
    organizer_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("restricted.person_identities.person_id"),
        nullable=False,
    )
    employee_person_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("restricted.person_identities.person_id"),
        nullable=False,
    )
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    end_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    eligibility_status: Mapped[EligibilityStatus] = mapped_column(
        _eligibility_enum, nullable=False, default=EligibilityStatus.ELIGIBLE
    )
    ineligibility_reason: Mapped[Optional[str]] = mapped_column(
        Text, nullable=True
    )
    approval_status: Mapped[ApprovalStatus] = mapped_column(
        _approval_enum, nullable=False, default=ApprovalStatus.PENDING
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    audit_log_ref: Mapped[Optional[str]] = mapped_column(
        String(2048), nullable=True
    )

    # --- relationships ---
    segments: Mapped[List["ApprovedSegmentModel"]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )
    occurrences: Mapped[List["ConstraintOccurrenceModel"]] = relationship(
        back_populates="meeting", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_meetings_organizer", "organizer_person_id"),
        Index("ix_meetings_employee", "employee_person_id"),
        Index("ix_meetings_approval_status", "approval_status"),
    )


class ApprovedSegmentModel(Base):
    """A time-bounded slice of a meeting transcript approved for persistence.

    Maps to ``public.approved_segments``.
    """

    __tablename__ = "approved_segments"

    segment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    meeting_id: Mapped[str] = mapped_column(
        String(512),
        ForeignKey("public.meetings.meeting_id", ondelete="CASCADE"),
        nullable=False,
    )
    start_timecode_sec: Mapped[float] = mapped_column(Float, nullable=False)
    end_timecode_sec: Mapped[float] = mapped_column(Float, nullable=False)
    raw_transcript_ref: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        comment="URI to restricted raw transcript storage",
    )
    redacted_transcript_ref: Mapped[str] = mapped_column(
        String(2048),
        nullable=False,
        comment="URI to PII-redacted transcript in the analysis store",
    )

    # --- relationships ---
    meeting: Mapped["MeetingModel"] = relationship(back_populates="segments")
    occurrences: Mapped[List["ConstraintOccurrenceModel"]] = relationship(
        back_populates="segment"
    )

    __table_args__ = (
        Index("ix_approved_segments_meeting_id", "meeting_id"),
    )


class ConstraintOccurrenceModel(Base):
    """Core analytical record — a single constraint mention tied to one session.

    Quote-gated: ``evidence_quote_redacted`` and ``evidence_quote_timecode_sec``
    are required. No quote means no occurrence.

    Maps to ``public.constraint_occurrences``.
    """

    __tablename__ = "constraint_occurrences"

    # --- identifiers ---
    occurrence_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    meeting_id: Mapped[str] = mapped_column(
        String(512),
        ForeignKey("public.meetings.meeting_id", ondelete="CASCADE"),
        nullable=False,
    )
    segment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("public.approved_segments.segment_id", ondelete="CASCADE"),
        nullable=False,
    )

    # --- timecodes ---
    timecode_start_sec: Mapped[float] = mapped_column(Float, nullable=False)
    timecode_end_sec: Mapped[float] = mapped_column(Float, nullable=False)

    # --- business tags ---
    subsidiary: Mapped[Subsidiary] = mapped_column(
        _subsidiary_enum, nullable=False
    )
    group: Mapped[Group] = mapped_column(_group_enum, nullable=False)
    seniority: Mapped[Seniority] = mapped_column(
        _seniority_enum, nullable=False
    )

    # --- pyramid ---
    pyramid_tag: Mapped[PyramidTag] = mapped_column(
        _pyramid_tag_enum, nullable=False
    )
    pyramid_subtag: Mapped[PyramidSubtag] = mapped_column(
        _pyramid_subtag_enum, nullable=False
    )

    # --- evidence (quote-gated) ---
    evidence_quote_redacted: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="PII-redacted evidence quote; required for every occurrence",
    )
    evidence_quote_timecode_sec: Mapped[float] = mapped_column(
        Float, nullable=False
    )

    # --- structured meaning ---
    reported_constraint: Mapped[str] = mapped_column(Text, nullable=False)
    observed_symptom: Mapped[str] = mapped_column(Text, nullable=False)
    hypothesised_root_cause: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Explicitly labeled as a hypothesis, never stated as fact",
    )
    misdiagnosis: Mapped[Misdiagnosis] = mapped_column(
        _misdiagnosis_enum, nullable=False, default=Misdiagnosis.UNSURE
    )

    # --- scoring inputs ---
    time_lost_band: Mapped[TimeLostBand] = mapped_column(
        _time_lost_enum, nullable=False, default=TimeLostBand.UNKNOWN
    )
    frequency_band: Mapped[FrequencyBand] = mapped_column(
        _frequency_enum, nullable=False, default=FrequencyBand.UNKNOWN
    )
    urgency_flags: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="JSON array of UrgencyFlag string values",
    )
    importance_multiplier: Mapped[float] = mapped_column(
        Float, nullable=False, default=1.0
    )
    estimate_confidence: Mapped[EstimateConfidence] = mapped_column(
        _estimate_conf_enum, nullable=False, default=EstimateConfidence.LOW
    )

    # --- artifacts ---
    artifact_links: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="JSON array of {artifact_type, url, label} objects",
    )

    evidence_strength: Mapped[str] = mapped_column(
        sa_evidence_strength,
        default="QuoteOnly",
        server_default="QuoteOnly",
        nullable=False,
        comment="Evidence quality: QuoteOnly, QuotePlusArtifact, MultiArtifact",
    )

    status: Mapped[str] = mapped_column(
        sa_occurrence_status,
        default="Draft",
        server_default="Draft",
        nullable=False,
        comment="Lifecycle status: Draft (hidden from analytics), Published (visible)",
    )

    # --- computed (deterministic scoring engine) ---
    occurrence_hours_lost: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    occurrence_priority_score: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )

    # --- timestamps ---
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # --- relationships ---
    meeting: Mapped["MeetingModel"] = relationship(back_populates="occurrences")
    segment: Mapped["ApprovedSegmentModel"] = relationship(
        back_populates="occurrences"
    )

    __table_args__ = (
        Index("ix_occurrences_meeting_id", "meeting_id"),
        Index("ix_occurrences_segment_id", "segment_id"),
        Index("ix_occurrences_pyramid_tag", "pyramid_tag"),
        Index("ix_occurrences_pyramid_subtag", "pyramid_subtag"),
        Index("ix_occurrences_pyramid_tag_subtag", "pyramid_tag", "pyramid_subtag"),
        Index("ix_occurrences_subsidiary", "subsidiary"),
        Index("ix_occurrences_group", "group"),
        Index("ix_occurrences_seniority", "seniority"),
    )


class CanonicalConstraintModel(Base):
    """Deduplicated constraint theme aggregating multiple occurrences.

    Confidence level and multiplier are derived deterministically from
    unique_reporter_count (R) and artifact_count (A).

    Maps to ``public.canonical_constraints``.
    """

    __tablename__ = "canonical_constraints"

    canonical_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)

    # --- pyramid ---
    pyramid_tag: Mapped[PyramidTag] = mapped_column(
        _pyramid_tag_enum, nullable=False
    )
    pyramid_subtag: Mapped[PyramidSubtag] = mapped_column(
        _pyramid_subtag_enum, nullable=False
    )

    # --- linked occurrences ---
    occurrence_ids: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="JSON array of occurrence UUID strings",
    )

    # --- derived counts ---
    unique_reporter_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    artifact_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )

    # --- confidence (deterministic) ---
    confidence_level: Mapped[ConfidenceLevel] = mapped_column(
        _confidence_level_enum, nullable=False, default=ConfidenceLevel.UNCONFIRMED
    )
    confidence_multiplier: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.7
    )

    # --- totals ---
    total_hours_lost: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    base_priority_score: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    canonical_priority_score: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )

    # --- evidence ---
    top_evidence_quotes: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="JSON array of redacted evidence quote strings",
    )

    evidence_strength_distribution: Mapped[dict | None] = mapped_column(
        postgresql.JSON,
        default=dict,
        server_default="{}",
        nullable=True,
        comment="Distribution of evidence strength across linked occurrences",
    )

    stable_key: Mapped[str | None] = mapped_column(
        String(64),
        unique=True,
        nullable=True,
        comment="Deterministic hash for stable canonical identity across runs",
    )

    canonical_aliases: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
        comment="JSON array of alias strings for matching and search",
    )

    # --- trends ---
    week_over_week_delta: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    trend_label: Mapped[TrendLabel] = mapped_column(
        _trend_label_enum, nullable=False, default=TrendLabel.FLAT
    )

    # --- timestamps ---
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        Index("ix_canonical_pyramid_tag", "pyramid_tag"),
        Index("ix_canonical_pyramid_subtag", "pyramid_subtag"),
        Index("ix_canonical_pyramid_tag_subtag", "pyramid_tag", "pyramid_subtag"),
        Index("ix_canonical_confidence_level", "confidence_level"),
        Index("ix_canonical_stable_key", "stable_key"),
    )


class RollupMetricsModel(Base):
    """Aggregated analytics by pyramid tag/subtag and optional business slices.

    May be a materialized view or a computed-on-the-fly snapshot.

    Maps to ``public.rollup_metrics``.
    """

    __tablename__ = "rollup_metrics"

    rollup_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # --- dimensions ---
    pyramid_tag: Mapped[PyramidTag] = mapped_column(
        _pyramid_tag_enum, nullable=False
    )
    pyramid_subtag: Mapped[PyramidSubtag] = mapped_column(
        _pyramid_subtag_enum, nullable=False
    )
    subsidiary: Mapped[Optional[Subsidiary]] = mapped_column(
        _subsidiary_enum, nullable=True
    )
    group: Mapped[Optional[Group]] = mapped_column(
        _group_enum, nullable=True
    )
    seniority: Mapped[Optional[Seniority]] = mapped_column(
        _seniority_enum, nullable=True
    )
    time_window_start: Mapped[Optional[date]] = mapped_column(
        Date, nullable=True
    )
    time_window_end: Mapped[Optional[date]] = mapped_column(
        Date, nullable=True
    )

    # --- measures ---
    rollup_total_hours: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    rollup_total_base_priority: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.0
    )
    rollup_total_priority: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        comment="Includes canonical confidence multipliers",
    )
    rollup_unique_people_affected: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    rollup_constraint_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        comment="Number of canonical constraints in this slice",
    )
    top_canonical_constraint_ids: Mapped[list] = mapped_column(
        JSON,
        nullable=False,
        default=list,
        comment="JSON array of canonical_id UUID strings",
    )

    __table_args__ = (
        Index("ix_rollup_pyramid_tag", "pyramid_tag"),
        Index("ix_rollup_pyramid_subtag", "pyramid_subtag"),
        Index("ix_rollup_pyramid_tag_subtag", "pyramid_tag", "pyramid_subtag"),
        Index("ix_rollup_subsidiary", "subsidiary"),
        Index("ix_rollup_group", "group"),
        Index("ix_rollup_seniority", "seniority"),
    )
