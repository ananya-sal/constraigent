"""Ephemeral buffer — in-memory transcript storage with zero-persistence guarantee.

This module implements the privacy contract:
- All transcript data lives in-process memory only
- No durable writes (no disk, no logs, no telemetry)
- Buffer is destroyed on meeting end unless organizer approves
- If the process crashes, all buffered data is lost (this is a feature)

The buffer stores:
- Transcript tokens with timecodes
- Detected constraint candidates (from in-call prompting)
- Manager-provided metadata (from quick-capture buttons)
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from threading import Lock

logger = logging.getLogger("const_agent.buffer")


@dataclass
class TranscriptToken:
    """A single transcript segment with timecode."""

    text: str
    speaker_label: str  # "organizer" or "employee" (never real names in buffer)
    timestamp_sec: float
    confidence: float = 1.0


@dataclass
class ManagerInput:
    """Structured input captured from in-call prompting buttons."""

    prompt_id: str
    timestamp_sec: float
    time_lost_band: str | None = None
    frequency_band: str | None = None
    urgency_flags: list[str] = field(default_factory=list)
    evidence_link: str | None = None
    example_text: str | None = None


@dataclass
class ConstraintCandidate:
    """A potential constraint detected during the call."""

    candidate_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    trigger_text: str = ""
    timestamp_sec: float = 0.0
    theme: str = ""
    manager_inputs: list[ManagerInput] = field(default_factory=list)


class EphemeralBuffer:
    """In-memory ring buffer for a single meeting session.

    Thread-safe. All data is lost if the buffer is destroyed or the process exits.
    """

    def __init__(self, meeting_id: str, max_tokens: int = 50_000) -> None:
        self.meeting_id = meeting_id
        self.created_at = time.time()
        self._lock = Lock()
        self._tokens: deque[TranscriptToken] = deque(maxlen=max_tokens)
        self._candidates: list[ConstraintCandidate] = []
        self._manager_inputs: list[ManagerInput] = []
        self._destroyed = False

    @property
    def is_destroyed(self) -> bool:
        return self._destroyed

    @property
    def token_count(self) -> int:
        with self._lock:
            return len(self._tokens)

    def append_token(self, token: TranscriptToken) -> None:
        """Add a transcript token to the buffer."""
        if self._destroyed:
            raise RuntimeError(f"Buffer for meeting {self.meeting_id} has been destroyed")
        with self._lock:
            self._tokens.append(token)

    def add_candidate(self, candidate: ConstraintCandidate) -> None:
        """Register a constraint candidate detected during the call."""
        if self._destroyed:
            raise RuntimeError(f"Buffer for meeting {self.meeting_id} has been destroyed")
        with self._lock:
            self._candidates.append(candidate)

    def add_manager_input(self, input_data: ManagerInput) -> None:
        """Store manager's structured input from in-call prompting."""
        if self._destroyed:
            raise RuntimeError(f"Buffer for meeting {self.meeting_id} has been destroyed")
        with self._lock:
            self._manager_inputs.append(input_data)

    def get_recent_tokens(self, count: int = 50) -> list[TranscriptToken]:
        """Get the most recent N tokens (for constraint detection window)."""
        with self._lock:
            tokens = list(self._tokens)
            return tokens[-count:]

    def get_transcript_window(
        self, start_sec: float, end_sec: float
    ) -> list[TranscriptToken]:
        """Extract tokens within a timecode range."""
        with self._lock:
            return [
                t for t in self._tokens
                if start_sec <= t.timestamp_sec <= end_sec
            ]

    def get_full_transcript_text(self) -> str:
        """Reconstruct full transcript as plain text. For review package only."""
        with self._lock:
            return " ".join(t.text for t in self._tokens)

    def get_candidates(self) -> list[ConstraintCandidate]:
        """Return all detected constraint candidates."""
        with self._lock:
            return list(self._candidates)

    def get_manager_inputs(self) -> list[ManagerInput]:
        """Return all manager-provided inputs."""
        with self._lock:
            return list(self._manager_inputs)

    def extract_segment(self, start_sec: float, end_sec: float) -> str:
        """Extract a text segment by timecode range. Used during review."""
        tokens = self.get_transcript_window(start_sec, end_sec)
        return " ".join(t.text for t in tokens)

    def destroy(self) -> None:
        """Permanently destroy all buffered data. Irreversible.

        Called when:
        - Meeting ends without approval
        - Organizer discards the review package
        - Approval window expires
        """
        with self._lock:
            self._tokens.clear()
            self._candidates.clear()
            self._manager_inputs.clear()
            self._destroyed = True
        logger.info("Buffer destroyed for meeting %s", self.meeting_id)


# ---------------------------------------------------------------------------
# Buffer registry — tracks active buffers by meeting_id
# ---------------------------------------------------------------------------

_active_buffers: dict[str, EphemeralBuffer] = {}
_registry_lock = Lock()


def create_buffer(meeting_id: str, max_tokens: int = 50_000) -> EphemeralBuffer:
    """Create and register a new ephemeral buffer for a meeting."""
    with _registry_lock:
        if meeting_id in _active_buffers:
            raise ValueError(f"Buffer already exists for meeting {meeting_id}")
        buf = EphemeralBuffer(meeting_id, max_tokens)
        _active_buffers[meeting_id] = buf
        logger.info("Buffer created for meeting %s", meeting_id)
        return buf


def get_buffer(meeting_id: str) -> EphemeralBuffer | None:
    """Retrieve an active buffer by meeting ID."""
    with _registry_lock:
        return _active_buffers.get(meeting_id)


def destroy_buffer(meeting_id: str) -> None:
    """Destroy and deregister a buffer."""
    with _registry_lock:
        buf = _active_buffers.pop(meeting_id, None)
    if buf is not None:
        buf.destroy()


def get_active_meeting_ids() -> list[str]:
    """List all meetings with active buffers."""
    with _registry_lock:
        return list(_active_buffers.keys())
