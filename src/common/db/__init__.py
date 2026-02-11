"""Database layer — SQLAlchemy 2.0 ORM models and async connection utilities.

This package provides:
- ``models``: Declarative ORM models mirroring the Pydantic schemas.
- ``connection``: Async engine / session factories backed by asyncpg.

Two declarative bases are exposed:
- ``Base`` (public schema) for Meeting, ApprovedSegment, ConstraintOccurrence,
  CanonicalConstraint, and RollupMetrics.
- ``RestrictedBase`` (restricted schema) for PersonIdentity and EmployeeTagProfile.
"""

from src.common.db.models import (
    ApprovedSegmentModel,
    Base,
    CanonicalConstraintModel,
    ConstraintOccurrenceModel,
    EmployeeTagProfileModel,
    MeetingModel,
    PersonIdentityModel,
    RestrictedBase,
    RollupMetricsModel,
)

__all__ = [
    "ApprovedSegmentModel",
    "Base",
    "CanonicalConstraintModel",
    "ConstraintOccurrenceModel",
    "EmployeeTagProfileModel",
    "MeetingModel",
    "PersonIdentityModel",
    "RestrictedBase",
    "RollupMetricsModel",
]
