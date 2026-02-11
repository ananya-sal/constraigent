"""Restricted identity schemas — PersonIdentity and EmployeeTagProfile.

These models live in the restricted trust boundary. They MUST NOT appear in
analytics queries, CSV exports, or any user-facing surface except the HR admin
identity management UI.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from pydantic import BaseModel, EmailStr, Field

from src.common.enums import Group, Seniority, Subsidiary


class PersonIdentity(BaseModel):
    """Restricted PII record. Stored in the identity-only schema."""

    person_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    display_name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    created_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))


class EmployeeTagProfile(BaseModel):
    """Business tags for an employee. The tag fields (subsidiary, group, seniority)
    are analytics-safe and used without the person's name in dashboards.
    The person_id links to the restricted PersonIdentity table.
    """

    person_id: uuid.UUID
    subsidiary: Subsidiary
    group: Group
    seniority: Seniority
    active: bool = True
    effective_from: date = Field(default_factory=date.today)
