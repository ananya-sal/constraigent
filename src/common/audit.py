"""Audit logging — immutable event log for all privacy-sensitive operations.

Every approval, view, export, and identity access is logged here.
Audit entries are append-only and must never be deleted or modified.

CRITICAL: Raw transcript content must NEVER appear in audit entries.
Log event types and metadata only.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from enum import StrEnum, unique

from pydantic import BaseModel, Field

logger = logging.getLogger("const_agent.audit")


@unique
class AuditAction(StrEnum):
    """Actions that produce audit entries."""

    # Meeting lifecycle
    MEETING_CREATED = "meeting.created"
    MEETING_ELIGIBLE = "meeting.eligible"
    MEETING_INELIGIBLE = "meeting.ineligible"

    # Buffer lifecycle
    BUFFER_CREATED = "buffer.created"
    BUFFER_DESTROYED = "buffer.destroyed"

    # Approval gate
    REVIEW_PACKAGE_GENERATED = "review_package.generated"
    SEGMENTS_APPROVED = "segments.approved"
    SEGMENTS_DISCARDED = "segments.discarded"
    APPROVAL_EXPIRED = "approval.expired"

    # Occurrence lifecycle
    OCCURRENCE_CREATED = "occurrence.created"
    CANONICAL_CREATED = "canonical.created"
    CANONICAL_MERGED = "canonical.merged"
    CANONICAL_SPLIT = "canonical.split"
    CANONICAL_RENAMED = "canonical.renamed"
    CANONICAL_ALIAS_ADDED = "canonical.alias_added"

    # Data access
    IDENTITY_ACCESSED = "identity.accessed"
    DASHBOARD_VIEWED = "dashboard.viewed"
    EXPORT_GENERATED = "export.generated"

    # Insights
    INSIGHTS_GENERATED = "insights.generated"


class AuditEntry(BaseModel):
    """A single immutable audit log entry."""

    entry_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(tz=UTC))
    action: AuditAction
    actor_person_id: uuid.UUID | None = None
    meeting_id: str | None = None
    resource_id: str | None = Field(
        default=None, description="ID of the affected resource (segment, occurrence, etc.)"
    )
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# In-memory audit store (V0). Production → append-only DB table or event stream.
# ---------------------------------------------------------------------------

_audit_log: list[AuditEntry] = []


def log_audit_event(
    action: AuditAction,
    *,
    actor_person_id: uuid.UUID | None = None,
    meeting_id: str | None = None,
    resource_id: str | None = None,
    metadata: dict[str, str | int | float | bool | None] | None = None,
) -> AuditEntry:
    """Append an audit entry. Returns the created entry."""
    entry = AuditEntry(
        action=action,
        actor_person_id=actor_person_id,
        meeting_id=meeting_id,
        resource_id=resource_id,
        metadata=metadata or {},
    )
    _audit_log.append(entry)
    logger.info(
        "AUDIT | %s | actor=%s | meeting=%s | resource=%s",
        entry.action,
        entry.actor_person_id,
        entry.meeting_id,
        entry.resource_id,
    )
    return entry


def get_audit_log() -> list[AuditEntry]:
    """Return the full audit log (read-only snapshot)."""
    return list(_audit_log)


def clear_audit_log() -> None:
    """Clear the in-memory audit log. For testing only."""
    _audit_log.clear()
