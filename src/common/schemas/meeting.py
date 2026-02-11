"""Meeting and ApprovedSegment schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from src.common.enums import ApprovalStatus, EligibilityStatus


class Meeting(BaseModel):
    """Represents a 1:1 Teams meeting tracked by the system."""

    meeting_id: str = Field(description="Graph/Teams meeting ID")
    organizer_person_id: uuid.UUID
    employee_person_id: uuid.UUID
    start_time: datetime
    end_time: datetime | None = None
    eligibility_status: EligibilityStatus = EligibilityStatus.ELIGIBLE
    ineligibility_reason: str | None = None
    approval_status: ApprovalStatus = ApprovalStatus.PENDING
    approved_at: datetime | None = None
    audit_log_ref: str | None = None


class ApprovedSegment(BaseModel):
    """A time-bounded slice of the meeting transcript that the organizer
    approved for persistence. Only approved segments leave the ephemeral buffer.
    """

    segment_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    meeting_id: str
    start_timecode_sec: float = Field(ge=0)
    end_timecode_sec: float = Field(ge=0)
    raw_transcript_ref: str = Field(
        description="URI to restricted raw transcript storage"
    )
    redacted_transcript_ref: str = Field(
        description="URI to PII-redacted transcript in the analysis store"
    )
