"""Tests for the ephemeral buffer — in-memory transcript storage.

Covers:
- EphemeralBuffer creation and basic properties
- Token append, count, and retrieval (recent, window, full text)
- Segment extraction by timecode range
- Constraint candidate storage and retrieval
- Manager input storage and retrieval
- Buffer destruction and post-destroy safety
- Buffer registry: create, get, destroy, active IDs
- Duplicate buffer prevention
- Registry cleanup after destroy
"""

from __future__ import annotations

import pytest

from src.bot_runtime.ephemeral_buffer import (
    ConstraintCandidate,
    EphemeralBuffer,
    ManagerInput,
    TranscriptToken,
    create_buffer,
    destroy_buffer,
    get_active_meeting_ids,
    get_buffer,
    _active_buffers,
    _registry_lock,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _token(text: str, ts: float, speaker: str = "organizer") -> TranscriptToken:
    """Create a TranscriptToken with sensible defaults."""
    return TranscriptToken(text=text, speaker_label=speaker, timestamp_sec=ts)


def _make_tokens(texts: list[str], start_ts: float = 0.0, step: float = 1.0) -> list[TranscriptToken]:
    """Create a sequence of tokens with incrementing timestamps."""
    return [
        _token(text, start_ts + i * step)
        for i, text in enumerate(texts)
    ]


@pytest.fixture(autouse=True)
def _clear_registry():
    """Ensure the global buffer registry is clean before and after each test."""
    with _registry_lock:
        _active_buffers.clear()
    yield
    with _registry_lock:
        _active_buffers.clear()


# ---------------------------------------------------------------------------
# EphemeralBuffer creation
# ---------------------------------------------------------------------------

class TestEphemeralBufferCreation:
    """Tests for buffer initialization and basic properties."""

    def test_creation_sets_meeting_id(self) -> None:
        buf = EphemeralBuffer("meeting-001")
        assert buf.meeting_id == "meeting-001"

    def test_creation_sets_created_at(self) -> None:
        buf = EphemeralBuffer("meeting-001")
        assert buf.created_at > 0.0

    def test_creation_not_destroyed(self) -> None:
        buf = EphemeralBuffer("meeting-001")
        assert buf.is_destroyed is False

    def test_creation_empty_token_count(self) -> None:
        buf = EphemeralBuffer("meeting-001")
        assert buf.token_count == 0

    def test_creation_custom_max_tokens(self) -> None:
        buf = EphemeralBuffer("meeting-001", max_tokens=100)
        # Fill beyond max to verify the ring buffer limit
        for i in range(150):
            buf.append_token(_token(f"word{i}", float(i)))
        assert buf.token_count == 100


# ---------------------------------------------------------------------------
# append_token and token_count
# ---------------------------------------------------------------------------

class TestAppendToken:
    """Tests for adding tokens and counting them."""

    def test_append_single_token(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.append_token(_token("hello", 0.0))
        assert buf.token_count == 1

    def test_append_multiple_tokens(self) -> None:
        buf = EphemeralBuffer("m1")
        tokens = _make_tokens(["one", "two", "three"])
        for t in tokens:
            buf.append_token(t)
        assert buf.token_count == 3

    def test_token_count_reflects_appends(self) -> None:
        buf = EphemeralBuffer("m1")
        assert buf.token_count == 0
        buf.append_token(_token("a", 1.0))
        assert buf.token_count == 1
        buf.append_token(_token("b", 2.0))
        assert buf.token_count == 2

    def test_ring_buffer_evicts_oldest(self) -> None:
        buf = EphemeralBuffer("m1", max_tokens=3)
        for i in range(5):
            buf.append_token(_token(f"t{i}", float(i)))
        assert buf.token_count == 3
        # Oldest tokens (t0, t1) should be evicted; t2, t3, t4 remain
        recent = buf.get_recent_tokens(10)
        texts = [t.text for t in recent]
        assert texts == ["t2", "t3", "t4"]


# ---------------------------------------------------------------------------
# get_recent_tokens
# ---------------------------------------------------------------------------

class TestGetRecentTokens:
    """Tests for retrieving the most recent N tokens."""

    def test_returns_last_n_tokens(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["a", "b", "c", "d", "e"]):
            buf.append_token(t)
        result = buf.get_recent_tokens(3)
        assert len(result) == 3
        assert [t.text for t in result] == ["c", "d", "e"]

    def test_returns_all_when_n_exceeds_count(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["a", "b"]):
            buf.append_token(t)
        result = buf.get_recent_tokens(10)
        assert len(result) == 2
        assert [t.text for t in result] == ["a", "b"]

    def test_returns_empty_list_when_buffer_empty(self) -> None:
        buf = EphemeralBuffer("m1")
        result = buf.get_recent_tokens(5)
        assert result == []

    def test_default_count_is_50(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens([f"w{i}" for i in range(100)]):
            buf.append_token(t)
        result = buf.get_recent_tokens()
        assert len(result) == 50
        # Should be the last 50 tokens
        assert result[0].text == "w50"
        assert result[-1].text == "w99"


# ---------------------------------------------------------------------------
# get_transcript_window
# ---------------------------------------------------------------------------

class TestGetTranscriptWindow:
    """Tests for extracting tokens within a timecode range."""

    def test_filters_by_timecode_range(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["a", "b", "c", "d", "e"], start_ts=10.0, step=5.0):
            buf.append_token(t)
        # Tokens at: 10, 15, 20, 25, 30
        result = buf.get_transcript_window(15.0, 25.0)
        texts = [t.text for t in result]
        assert texts == ["b", "c", "d"]

    def test_inclusive_boundaries(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["x", "y", "z"], start_ts=100.0, step=10.0):
            buf.append_token(t)
        # Tokens at: 100, 110, 120 — request exactly those boundaries
        result = buf.get_transcript_window(100.0, 120.0)
        assert len(result) == 3

    def test_returns_empty_for_no_match(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["a", "b"], start_ts=10.0, step=5.0):
            buf.append_token(t)
        result = buf.get_transcript_window(50.0, 100.0)
        assert result == []

    def test_returns_empty_for_empty_buffer(self) -> None:
        buf = EphemeralBuffer("m1")
        result = buf.get_transcript_window(0.0, 100.0)
        assert result == []


# ---------------------------------------------------------------------------
# get_full_transcript_text
# ---------------------------------------------------------------------------

class TestGetFullTranscriptText:
    """Tests for reconstructing full transcript as plain text."""

    def test_joins_all_tokens(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["Hello", "world", "test"]):
            buf.append_token(t)
        assert buf.get_full_transcript_text() == "Hello world test"

    def test_empty_buffer_returns_empty_string(self) -> None:
        buf = EphemeralBuffer("m1")
        assert buf.get_full_transcript_text() == ""

    def test_single_token(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.append_token(_token("only", 0.0))
        assert buf.get_full_transcript_text() == "only"


# ---------------------------------------------------------------------------
# extract_segment
# ---------------------------------------------------------------------------

class TestExtractSegment:
    """Tests for extracting text segments by timecode range."""

    def test_returns_joined_text_for_range(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["one", "two", "three", "four"], start_ts=0.0, step=10.0):
            buf.append_token(t)
        # Tokens at: 0, 10, 20, 30
        result = buf.extract_segment(10.0, 20.0)
        assert result == "two three"

    def test_returns_empty_string_for_no_match(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["a", "b"], start_ts=0.0, step=1.0):
            buf.append_token(t)
        result = buf.extract_segment(50.0, 100.0)
        assert result == ""

    def test_single_token_in_range(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["x", "y", "z"], start_ts=10.0, step=10.0):
            buf.append_token(t)
        result = buf.extract_segment(20.0, 20.0)
        assert result == "y"


# ---------------------------------------------------------------------------
# Constraint candidate storage
# ---------------------------------------------------------------------------

class TestCandidateStorage:
    """Tests for add_candidate and get_candidates."""

    def test_add_and_retrieve_candidate(self) -> None:
        buf = EphemeralBuffer("m1")
        candidate = ConstraintCandidate(
            trigger_text="blocked on approval",
            timestamp_sec=42.0,
            theme="approval_wait",
        )
        buf.add_candidate(candidate)
        result = buf.get_candidates()
        assert len(result) == 1
        assert result[0].trigger_text == "blocked on approval"
        assert result[0].theme == "approval_wait"

    def test_multiple_candidates(self) -> None:
        buf = EphemeralBuffer("m1")
        for i in range(3):
            buf.add_candidate(ConstraintCandidate(
                trigger_text=f"issue-{i}",
                timestamp_sec=float(i * 10),
                theme=f"theme-{i}",
            ))
        result = buf.get_candidates()
        assert len(result) == 3
        assert [c.trigger_text for c in result] == ["issue-0", "issue-1", "issue-2"]

    def test_get_candidates_returns_copy(self) -> None:
        """Modifying the returned list should not affect the buffer."""
        buf = EphemeralBuffer("m1")
        buf.add_candidate(ConstraintCandidate(trigger_text="x", timestamp_sec=0.0))
        result = buf.get_candidates()
        result.clear()
        assert len(buf.get_candidates()) == 1

    def test_empty_candidates_initially(self) -> None:
        buf = EphemeralBuffer("m1")
        assert buf.get_candidates() == []


# ---------------------------------------------------------------------------
# Manager input storage
# ---------------------------------------------------------------------------

class TestManagerInputStorage:
    """Tests for add_manager_input and get_manager_inputs."""

    def test_add_and_retrieve_input(self) -> None:
        buf = EphemeralBuffer("m1")
        inp = ManagerInput(
            prompt_id="p1",
            timestamp_sec=10.0,
            time_lost_band="1h",
            frequency_band="Weekly",
            urgency_flags=["DeliveryBlocked"],
            evidence_link="https://notion.so/page",
        )
        buf.add_manager_input(inp)
        result = buf.get_manager_inputs()
        assert len(result) == 1
        assert result[0].prompt_id == "p1"
        assert result[0].time_lost_band == "1h"
        assert result[0].frequency_band == "Weekly"
        assert result[0].urgency_flags == ["DeliveryBlocked"]
        assert result[0].evidence_link == "https://notion.so/page"

    def test_multiple_inputs(self) -> None:
        buf = EphemeralBuffer("m1")
        for i in range(4):
            buf.add_manager_input(ManagerInput(
                prompt_id=f"p{i}",
                timestamp_sec=float(i),
            ))
        result = buf.get_manager_inputs()
        assert len(result) == 4

    def test_get_manager_inputs_returns_copy(self) -> None:
        """Modifying the returned list should not affect the buffer."""
        buf = EphemeralBuffer("m1")
        buf.add_manager_input(ManagerInput(prompt_id="p1", timestamp_sec=0.0))
        result = buf.get_manager_inputs()
        result.clear()
        assert len(buf.get_manager_inputs()) == 1

    def test_empty_inputs_initially(self) -> None:
        buf = EphemeralBuffer("m1")
        assert buf.get_manager_inputs() == []


# ---------------------------------------------------------------------------
# Buffer destruction
# ---------------------------------------------------------------------------

class TestBufferDestroy:
    """Tests for the destroy() method and post-destroy behavior."""

    def test_destroy_sets_flag(self) -> None:
        buf = EphemeralBuffer("m1")
        assert buf.is_destroyed is False
        buf.destroy()
        assert buf.is_destroyed is True

    def test_destroy_clears_tokens(self) -> None:
        buf = EphemeralBuffer("m1")
        for t in _make_tokens(["a", "b", "c"]):
            buf.append_token(t)
        assert buf.token_count == 3
        buf.destroy()
        assert buf.token_count == 0

    def test_destroy_clears_candidates(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.add_candidate(ConstraintCandidate(trigger_text="x", timestamp_sec=0.0))
        buf.destroy()
        assert buf.get_candidates() == []

    def test_destroy_clears_manager_inputs(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.add_manager_input(ManagerInput(prompt_id="p1", timestamp_sec=0.0))
        buf.destroy()
        assert buf.get_manager_inputs() == []

    def test_destroy_is_idempotent(self) -> None:
        """Calling destroy() multiple times should not raise."""
        buf = EphemeralBuffer("m1")
        buf.destroy()
        buf.destroy()  # should not raise
        assert buf.is_destroyed is True


# ---------------------------------------------------------------------------
# Operations on destroyed buffer raise RuntimeError
# ---------------------------------------------------------------------------

class TestDestroyedBufferOperations:
    """After destroy(), mutating operations must raise RuntimeError."""

    def test_append_token_raises(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.destroy()
        with pytest.raises(RuntimeError, match="destroyed"):
            buf.append_token(_token("nope", 0.0))

    def test_add_candidate_raises(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.destroy()
        with pytest.raises(RuntimeError, match="destroyed"):
            buf.add_candidate(ConstraintCandidate(trigger_text="x", timestamp_sec=0.0))

    def test_add_manager_input_raises(self) -> None:
        buf = EphemeralBuffer("m1")
        buf.destroy()
        with pytest.raises(RuntimeError, match="destroyed"):
            buf.add_manager_input(ManagerInput(prompt_id="p1", timestamp_sec=0.0))

    def test_read_operations_still_work_after_destroy(self) -> None:
        """Read operations should not raise, they just return empty data."""
        buf = EphemeralBuffer("m1")
        buf.destroy()
        # These should return empty results, not raise
        assert buf.get_recent_tokens(5) == []
        assert buf.get_transcript_window(0.0, 100.0) == []
        assert buf.get_full_transcript_text() == ""
        assert buf.extract_segment(0.0, 100.0) == ""
        assert buf.get_candidates() == []
        assert buf.get_manager_inputs() == []


# ---------------------------------------------------------------------------
# Buffer registry
# ---------------------------------------------------------------------------

class TestBufferRegistry:
    """Tests for the module-level buffer registry functions."""

    def test_create_buffer_returns_buffer(self) -> None:
        buf = create_buffer("mtg-001")
        assert isinstance(buf, EphemeralBuffer)
        assert buf.meeting_id == "mtg-001"

    def test_get_buffer_returns_created_buffer(self) -> None:
        created = create_buffer("mtg-002")
        retrieved = get_buffer("mtg-002")
        assert retrieved is created

    def test_get_buffer_returns_none_for_unknown(self) -> None:
        assert get_buffer("nonexistent") is None

    def test_get_active_meeting_ids(self) -> None:
        create_buffer("a")
        create_buffer("b")
        create_buffer("c")
        ids = get_active_meeting_ids()
        assert set(ids) == {"a", "b", "c"}

    def test_get_active_meeting_ids_empty_initially(self) -> None:
        assert get_active_meeting_ids() == []

    def test_duplicate_creation_raises_value_error(self) -> None:
        create_buffer("mtg-dup")
        with pytest.raises(ValueError, match="already exists"):
            create_buffer("mtg-dup")

    def test_destroy_buffer_removes_from_registry(self) -> None:
        create_buffer("mtg-destroy")
        assert get_buffer("mtg-destroy") is not None
        destroy_buffer("mtg-destroy")
        assert get_buffer("mtg-destroy") is None

    def test_destroy_buffer_destroys_the_buffer_object(self) -> None:
        buf = create_buffer("mtg-destroy2")
        destroy_buffer("mtg-destroy2")
        assert buf.is_destroyed is True

    def test_destroy_buffer_removes_from_active_ids(self) -> None:
        create_buffer("x")
        create_buffer("y")
        destroy_buffer("x")
        assert "x" not in get_active_meeting_ids()
        assert "y" in get_active_meeting_ids()

    def test_destroy_nonexistent_buffer_does_not_raise(self) -> None:
        """Destroying a buffer that does not exist should be a no-op."""
        destroy_buffer("never-created")  # should not raise

    def test_create_after_destroy_is_allowed(self) -> None:
        """After destroying a buffer, a new one can be created for the same meeting."""
        buf1 = create_buffer("reuse")
        destroy_buffer("reuse")
        buf2 = create_buffer("reuse")
        assert buf2 is not buf1
        assert buf2.meeting_id == "reuse"
        assert buf2.is_destroyed is False

    def test_create_buffer_custom_max_tokens(self) -> None:
        buf = create_buffer("custom", max_tokens=10)
        for i in range(20):
            buf.append_token(_token(f"t{i}", float(i)))
        assert buf.token_count == 10
