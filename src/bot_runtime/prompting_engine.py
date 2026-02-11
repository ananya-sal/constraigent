"""In-call manager prompting engine — detects constraints and nudges follow-up.

Conservative detection: requires at least 1 blocker term + 1 impact term.
Cooldown: max once per 3-5 minutes, never repeated on the same theme in
a short window.

Prompts are private to the organizer (manager) and appear as quick-capture
cards with buttons for time lost, frequency, urgency, and evidence links.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from enum import StrEnum, unique

from src.bot_runtime.ephemeral_buffer import TranscriptToken


# ---------------------------------------------------------------------------
# Text normalization
# ---------------------------------------------------------------------------

def _normalize_text(text: str) -> str:
    """Normalize text for matching: replace curly apostrophes, remove all
    apostrophes, collapse whitespace, lowercase."""
    # Replace curly/smart apostrophes with straight
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    # Remove all apostrophes
    text = text.replace("'", "")
    # Collapse whitespace and lowercase
    return " ".join(text.lower().split())


# ---------------------------------------------------------------------------
# Trigger vocabulary (all terms stored in normalized form — no apostrophes)
# ---------------------------------------------------------------------------

# Single-word terms matched via token set intersection
BLOCKER_WORDS: frozenset[str] = frozenset({
    "blocked", "waiting", "approval", "handoff", "unclear",
    "cant", "rework", "process",
    "stuck", "bottleneck", "blocker", "hold-up", "holdup",
    "slow", "delayed", "broken",
})

# Multi-word phrases matched via word-boundary regex on joined window text
BLOCKER_PHRASES: frozenset[str] = frozenset({
    "tool doesnt",
})

IMPACT_WORDS: frozenset[str] = frozenset({
    "delay", "risk", "deadline", "customer",
    "sprint", "milestone", "slipping", "overdue", "late",
    "churn", "security", "compliance", "incident", "escalation",
    "behind", "missed",
})

IMPACT_PHRASES: frozenset[str] = frozenset({
    "cant ship",
})

# Combined sets (for backward compatibility with tests importing BLOCKER_TERMS/IMPACT_TERMS)
BLOCKER_TERMS: frozenset[str] = BLOCKER_WORDS | BLOCKER_PHRASES
IMPACT_TERMS: frozenset[str] = IMPACT_WORDS | IMPACT_PHRASES

# Pre-compiled word-boundary regex patterns for phrase matching
_PHRASE_PATTERNS: dict[str, re.Pattern[str]] = {
    phrase: re.compile(r"\b" + re.escape(phrase) + r"\b")
    for phrase in BLOCKER_PHRASES | IMPACT_PHRASES
}


@unique
class PromptTheme(StrEnum):
    """Broad themes for deduplicating prompts."""

    PROCESS_BLOCK = "process_block"
    TOOL_ISSUE = "tool_issue"
    HANDOFF_DELAY = "handoff_delay"
    APPROVAL_WAIT = "approval_wait"
    REWORK = "rework"
    UNCLEAR_OWNERSHIP = "unclear_ownership"
    GENERAL_CONSTRAINT = "general_constraint"


# Mapping specific blocker terms to themes (normalized form — no apostrophes)
_THEME_MAP: dict[str, PromptTheme] = {
    "approval": PromptTheme.APPROVAL_WAIT,
    "handoff": PromptTheme.HANDOFF_DELAY,
    "rework": PromptTheme.REWORK,
    "tool doesnt": PromptTheme.TOOL_ISSUE,
    "broken": PromptTheme.TOOL_ISSUE,
    "unclear": PromptTheme.UNCLEAR_OWNERSHIP,
    "process": PromptTheme.PROCESS_BLOCK,
    "stuck": PromptTheme.PROCESS_BLOCK,
    "bottleneck": PromptTheme.PROCESS_BLOCK,
}


@dataclass
class PromptCard:
    """A prompt to show to the manager in the Teams chat."""

    theme: PromptTheme
    trigger_snippet: str
    timestamp_sec: float
    suggested_questions: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Detection engine
# ---------------------------------------------------------------------------

# Cooldown between prompts (seconds)
MIN_COOLDOWN_SEC: float = 180.0  # 3 minutes
MAX_COOLDOWN_SEC: float = 300.0  # 5 minutes
THEME_COOLDOWN_SEC: float = 600.0  # 10 minutes per theme

# Window of recent tokens to analyze
TOKEN_WINDOW_SIZE: int = 50  # roughly 30 seconds of speech


def _tokenize_window(tokens: list[TranscriptToken]) -> set[str]:
    """Extract normalized words from a token window."""
    words: set[str] = set()
    for token in tokens:
        normalized = _normalize_text(token.text)
        for word in normalized.split():
            words.add(word.strip(".,!?;:\"()-"))
    return words


def _build_window_text(tokens: list[TranscriptToken]) -> str:
    """Join token texts into a single normalized string for phrase matching."""
    return _normalize_text(" ".join(t.text for t in tokens))


def _match_phrases(window_text: str, phrases: frozenset[str]) -> set[str]:
    """Find multi-word phrases via word-boundary regex match."""
    matched: set[str] = set()
    for phrase in phrases:
        pattern = _PHRASE_PATTERNS.get(phrase)
        if pattern and pattern.search(window_text):
            matched.add(phrase)
    return matched


def _classify_theme(matched_blockers: set[str]) -> PromptTheme:
    """Map detected blocker terms to a theme."""
    for term in matched_blockers:
        if term in _THEME_MAP:
            return _THEME_MAP[term]
    return PromptTheme.GENERAL_CONSTRAINT


def _build_prompt_card(
    theme: PromptTheme,
    trigger_snippet: str,
    timestamp_sec: float,
) -> PromptCard:
    """Build the prompt card content based on detected theme."""
    base_questions = [
        "Can you give a concrete recent example?",
    ]

    theme_questions: dict[PromptTheme, list[str]] = {
        PromptTheme.APPROVAL_WAIT: [
            "How long does the approval typically take?",
            "Who or what is the approval gated on?",
        ],
        PromptTheme.HANDOFF_DELAY: [
            "Where does the handoff break down?",
            "How often does this handoff cause delays?",
        ],
        PromptTheme.REWORK: [
            "What causes the rework — unclear requirements or quality issues?",
            "How much time does a typical rework cycle take?",
        ],
        PromptTheme.TOOL_ISSUE: [
            "Which tool is causing the issue?",
            "Is there a workaround, or is work fully blocked?",
        ],
        PromptTheme.UNCLEAR_OWNERSHIP: [
            "Is it unclear who owns this, or are multiple people overlapping?",
        ],
        PromptTheme.PROCESS_BLOCK: [
            "What process step is causing the block?",
        ],
    }

    questions = base_questions + theme_questions.get(theme, [])

    return PromptCard(
        theme=theme,
        trigger_snippet=trigger_snippet,
        timestamp_sec=timestamp_sec,
        suggested_questions=questions,
    )


class PromptingEngine:
    """Stateful engine that evaluates transcript windows and decides
    whether to prompt the manager.

    Thread-safe usage: call evaluate() from the transcript processing loop.
    """

    def __init__(self) -> None:
        self._last_prompt_time: float = 0.0
        self._theme_cooldowns: dict[PromptTheme, float] = {}

    def evaluate(
        self,
        recent_tokens: list[TranscriptToken],
        current_time: float | None = None,
    ) -> PromptCard | None:
        """Evaluate the recent token window for constraint signals.

        Returns a PromptCard if a prompt should be shown, or None.
        """
        if not recent_tokens:
            return None

        now = current_time if current_time is not None else time.time()

        # Global cooldown check
        if now - self._last_prompt_time < MIN_COOLDOWN_SEC:
            return None

        words = _tokenize_window(recent_tokens)
        window_text = _build_window_text(recent_tokens)

        # Require at least 1 blocker + 1 impact (words OR phrases)
        matched_blockers = (words & BLOCKER_WORDS) | _match_phrases(window_text, BLOCKER_PHRASES)
        matched_impacts = (words & IMPACT_WORDS) | _match_phrases(window_text, IMPACT_PHRASES)

        if not matched_blockers or not matched_impacts:
            return None

        # Classify theme and check theme-specific cooldown
        theme = _classify_theme(matched_blockers)
        if theme in self._theme_cooldowns:
            last_theme_time = self._theme_cooldowns[theme]
            if now - last_theme_time < THEME_COOLDOWN_SEC:
                return None

        # Build trigger snippet from the most recent tokens
        snippet_tokens = recent_tokens[-5:]
        trigger_snippet = " ".join(t.text for t in snippet_tokens)

        # Record cooldowns
        self._last_prompt_time = now
        self._theme_cooldowns[theme] = now

        timestamp = recent_tokens[-1].timestamp_sec if recent_tokens else 0.0

        return _build_prompt_card(theme, trigger_snippet, timestamp)

    def reset(self) -> None:
        """Reset all cooldown state. For testing."""
        self._last_prompt_time = 0.0
        self._theme_cooldowns.clear()
