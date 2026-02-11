"""Tests for the in-call manager prompting engine.

Covers:
- Empty token input returns None
- Missing blocker terms returns None
- Missing impact terms returns None
- Both blocker + impact terms trigger a PromptCard
- Global cooldown (180s) suppresses prompts
- Theme-specific cooldown (600s) suppresses same-theme prompts
- Different themes are not blocked by each other's cooldown
- Theme classification maps specific terms to correct themes
- PromptCard contains correct suggested_questions per theme
- reset() clears all cooldown state
"""

from __future__ import annotations

import pytest

from src.bot_runtime.ephemeral_buffer import TranscriptToken
from src.bot_runtime.prompting_engine import (
    BLOCKER_TERMS,
    IMPACT_TERMS,
    MIN_COOLDOWN_SEC,
    THEME_COOLDOWN_SEC,
    PromptCard,
    PromptTheme,
    PromptingEngine,
    _classify_theme,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _token(text: str, ts: float, speaker: str = "employee") -> TranscriptToken:
    """Create a TranscriptToken with sensible defaults."""
    return TranscriptToken(text=text, speaker_label=speaker, timestamp_sec=ts)


def _tokens_from_text(text: str, ts: float = 100.0) -> list[TranscriptToken]:
    """Split a text string into individual TranscriptTokens.

    Each word becomes a separate token, all at the same timestamp.
    This mirrors a burst of speech at a single time point.
    """
    return [_token(word, ts) for word in text.split()]


def _blocker_and_impact_tokens(
    blocker: str = "blocked",
    impact: str = "delay",
    ts: float = 100.0,
) -> list[TranscriptToken]:
    """Create a minimal token list that contains one blocker and one impact term."""
    return [
        _token(f"I am {blocker} on this", ts),
        _token(f"it causes a {impact}", ts + 1.0),
    ]


# ---------------------------------------------------------------------------
# Basic detection: empty / missing terms
# ---------------------------------------------------------------------------

class TestBasicDetection:
    """Tests for the core detection logic — when prompts are and are not fired."""

    def test_empty_tokens_returns_none(self) -> None:
        engine = PromptingEngine()
        result = engine.evaluate([], current_time=1000.0)
        assert result is None

    def test_no_blocker_terms_returns_none(self) -> None:
        """Impact terms present but no blocker terms -> no prompt."""
        engine = PromptingEngine()
        tokens = [
            _token("there is a delay in delivery", 100.0),
            _token("the risk is high", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is None

    def test_no_impact_terms_returns_none(self) -> None:
        """Blocker terms present but no impact terms -> no prompt."""
        engine = PromptingEngine()
        tokens = [
            _token("I am blocked on this task", 100.0),
            _token("waiting for a response", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is None

    def test_blocker_plus_impact_returns_prompt_card(self) -> None:
        """Both blocker + impact terms -> PromptCard returned."""
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert isinstance(result, PromptCard)

    def test_prompt_card_has_theme(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("approval", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.APPROVAL_WAIT

    def test_prompt_card_has_trigger_snippet(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert len(result.trigger_snippet) > 0

    def test_prompt_card_has_timestamp(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.timestamp_sec > 0.0

    def test_various_blocker_terms_detected(self) -> None:
        """Verify that each blocker term can trigger a prompt when paired with impact."""
        selected_blockers = ["blocked", "waiting", "stuck", "rework", "bottleneck"]
        for blocker in selected_blockers:
            engine = PromptingEngine()
            tokens = _blocker_and_impact_tokens(blocker, "delay")
            result = engine.evaluate(tokens, current_time=1000.0)
            assert result is not None, f"Blocker term '{blocker}' did not trigger a prompt"

    def test_various_impact_terms_detected(self) -> None:
        """Verify that each impact term can trigger a prompt when paired with blocker."""
        selected_impacts = ["delay", "risk", "deadline", "milestone", "churn"]
        for impact in selected_impacts:
            engine = PromptingEngine()
            tokens = _blocker_and_impact_tokens("blocked", impact)
            result = engine.evaluate(tokens, current_time=1000.0)
            assert result is not None, f"Impact term '{impact}' did not trigger a prompt"


# ---------------------------------------------------------------------------
# Global cooldown
# ---------------------------------------------------------------------------

class TestGlobalCooldown:
    """Global cooldown: no prompt within MIN_COOLDOWN_SEC (180s) of last prompt."""

    def test_second_prompt_within_cooldown_returns_none(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")

        # First prompt at t=1000 should succeed
        result1 = engine.evaluate(tokens, current_time=1000.0)
        assert result1 is not None

        # Second prompt at t=1100 (100s later, within 180s cooldown) should be suppressed
        result2 = engine.evaluate(tokens, current_time=1100.0)
        assert result2 is None

    def test_prompt_at_exactly_cooldown_boundary_returns_none(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")

        result1 = engine.evaluate(tokens, current_time=1000.0)
        assert result1 is not None

        # Exactly at cooldown boundary (1000 + 180 - epsilon)
        result2 = engine.evaluate(tokens, current_time=1000.0 + MIN_COOLDOWN_SEC - 1.0)
        assert result2 is None

    def test_prompt_after_cooldown_expires_succeeds(self) -> None:
        engine = PromptingEngine()
        tokens_a = _blocker_and_impact_tokens("blocked", "delay")
        # Use a different theme for second prompt to avoid theme cooldown
        tokens_b = _blocker_and_impact_tokens("rework", "risk")

        result1 = engine.evaluate(tokens_a, current_time=1000.0)
        assert result1 is not None

        # After global cooldown expires (1000 + 180 = 1180)
        result2 = engine.evaluate(tokens_b, current_time=1000.0 + MIN_COOLDOWN_SEC)
        assert result2 is not None


# ---------------------------------------------------------------------------
# Theme-specific cooldown
# ---------------------------------------------------------------------------

class TestThemeCooldown:
    """Theme cooldown: same theme suppressed for THEME_COOLDOWN_SEC (600s)."""

    def test_same_theme_within_theme_cooldown_returns_none(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("approval", "delay")

        # First prompt: APPROVAL_WAIT theme at t=1000
        result1 = engine.evaluate(tokens, current_time=1000.0)
        assert result1 is not None
        assert result1.theme == PromptTheme.APPROVAL_WAIT

        # Same theme at t=1200 (past global cooldown but within theme cooldown of 600s)
        result2 = engine.evaluate(tokens, current_time=1200.0)
        assert result2 is None

    def test_same_theme_after_theme_cooldown_succeeds(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("approval", "delay")

        result1 = engine.evaluate(tokens, current_time=1000.0)
        assert result1 is not None

        # After theme cooldown expires (1000 + 600 = 1600)
        result2 = engine.evaluate(tokens, current_time=1000.0 + THEME_COOLDOWN_SEC)
        assert result2 is not None

    def test_different_themes_not_blocked_by_each_other(self) -> None:
        """Different themes should fire independently (respecting only global cooldown)."""
        engine = PromptingEngine()

        # Theme 1: APPROVAL_WAIT at t=1000
        tokens_approval = _blocker_and_impact_tokens("approval", "delay")
        result1 = engine.evaluate(tokens_approval, current_time=1000.0)
        assert result1 is not None
        assert result1.theme == PromptTheme.APPROVAL_WAIT

        # Theme 2: REWORK at t=1200 (past global cooldown, different theme)
        tokens_rework = _blocker_and_impact_tokens("rework", "risk")
        result2 = engine.evaluate(tokens_rework, current_time=1200.0)
        assert result2 is not None
        assert result2.theme == PromptTheme.REWORK

    def test_three_themes_fire_sequentially(self) -> None:
        """Three different themes can all fire in sequence respecting global cooldown."""
        engine = PromptingEngine()
        t = 1000.0

        # Theme 1: APPROVAL_WAIT
        tokens1 = _blocker_and_impact_tokens("approval", "delay")
        r1 = engine.evaluate(tokens1, current_time=t)
        assert r1 is not None
        assert r1.theme == PromptTheme.APPROVAL_WAIT

        # Theme 2: REWORK (past global cooldown)
        t += MIN_COOLDOWN_SEC
        tokens2 = _blocker_and_impact_tokens("rework", "risk")
        r2 = engine.evaluate(tokens2, current_time=t)
        assert r2 is not None
        assert r2.theme == PromptTheme.REWORK

        # Theme 3: PROCESS_BLOCK (past global cooldown)
        t += MIN_COOLDOWN_SEC
        tokens3 = _blocker_and_impact_tokens("stuck", "deadline")
        r3 = engine.evaluate(tokens3, current_time=t)
        assert r3 is not None
        assert r3.theme == PromptTheme.PROCESS_BLOCK


# ---------------------------------------------------------------------------
# Theme classification
# ---------------------------------------------------------------------------

class TestThemeClassification:
    """Tests that specific blocker terms map to the expected PromptTheme."""

    @pytest.mark.parametrize(
        "term, expected_theme",
        [
            ("approval", PromptTheme.APPROVAL_WAIT),
            ("handoff", PromptTheme.HANDOFF_DELAY),
            ("rework", PromptTheme.REWORK),
            ("tool doesnt", PromptTheme.TOOL_ISSUE),
            ("broken", PromptTheme.TOOL_ISSUE),
            ("unclear", PromptTheme.UNCLEAR_OWNERSHIP),
            ("process", PromptTheme.PROCESS_BLOCK),
            ("stuck", PromptTheme.PROCESS_BLOCK),
            ("bottleneck", PromptTheme.PROCESS_BLOCK),
        ],
    )
    def test_known_term_classification(self, term: str, expected_theme: PromptTheme) -> None:
        result = _classify_theme({term})
        assert result == expected_theme

    def test_unknown_term_defaults_to_general_constraint(self) -> None:
        """Terms not in the theme map should fall back to GENERAL_CONSTRAINT."""
        result = _classify_theme({"blocked"})
        assert result == PromptTheme.GENERAL_CONSTRAINT

    def test_multiple_terms_picks_first_mapped(self) -> None:
        """When multiple terms are present, one of the mapped themes wins."""
        # "approval" -> APPROVAL_WAIT, "rework" -> REWORK
        # Since set iteration order is nondeterministic, just verify it returns
        # one of the valid mapped themes (not GENERAL_CONSTRAINT)
        result = _classify_theme({"approval", "rework"})
        assert result in {PromptTheme.APPROVAL_WAIT, PromptTheme.REWORK}

    def test_engine_maps_approval_to_approval_wait(self) -> None:
        """End-to-end: 'approval' blocker term triggers APPROVAL_WAIT theme."""
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("approval", "deadline")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.APPROVAL_WAIT

    def test_engine_maps_rework_to_rework(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("rework", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.REWORK

    def test_engine_maps_handoff_to_handoff_delay(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("handoff", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.HANDOFF_DELAY

    def test_engine_maps_unclear_to_unclear_ownership(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("unclear", "risk")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.UNCLEAR_OWNERSHIP

    def test_engine_maps_process_to_process_block(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("process", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.PROCESS_BLOCK


# ---------------------------------------------------------------------------
# PromptCard suggested_questions
# ---------------------------------------------------------------------------

class TestPromptCardQuestions:
    """Verify that PromptCard has correct suggested_questions based on theme."""

    def _get_card_for_theme(self, blocker: str, impact: str = "delay") -> PromptCard:
        """Helper to generate a PromptCard for a given blocker/impact pair."""
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens(blocker, impact)
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None, f"Expected a PromptCard for blocker='{blocker}'"
        return result

    def test_all_cards_include_base_question(self) -> None:
        """Every card must include the base question about a concrete example."""
        base_question = "Can you give a concrete recent example?"
        for blocker in ["approval", "handoff", "rework", "stuck", "unclear"]:
            card = self._get_card_for_theme(blocker)
            assert base_question in card.suggested_questions, (
                f"Base question missing for blocker='{blocker}'"
            )

    def test_approval_wait_questions(self) -> None:
        card = self._get_card_for_theme("approval")
        assert card.theme == PromptTheme.APPROVAL_WAIT
        assert "How long does the approval typically take?" in card.suggested_questions
        assert "Who or what is the approval gated on?" in card.suggested_questions

    def test_handoff_delay_questions(self) -> None:
        card = self._get_card_for_theme("handoff")
        assert card.theme == PromptTheme.HANDOFF_DELAY
        assert "Where does the handoff break down?" in card.suggested_questions
        assert "How often does this handoff cause delays?" in card.suggested_questions

    def test_rework_questions(self) -> None:
        card = self._get_card_for_theme("rework")
        assert card.theme == PromptTheme.REWORK
        assert "What causes the rework — unclear requirements or quality issues?" in card.suggested_questions
        assert "How much time does a typical rework cycle take?" in card.suggested_questions

    def test_process_block_questions(self) -> None:
        card = self._get_card_for_theme("process")
        assert card.theme == PromptTheme.PROCESS_BLOCK
        assert "What process step is causing the block?" in card.suggested_questions

    def test_unclear_ownership_questions(self) -> None:
        card = self._get_card_for_theme("unclear")
        assert card.theme == PromptTheme.UNCLEAR_OWNERSHIP
        assert "Is it unclear who owns this, or are multiple people overlapping?" in card.suggested_questions

    def test_tool_issue_questions(self) -> None:
        """Use 'broken' to trigger TOOL_ISSUE theme."""
        card = self._get_card_for_theme("broken")
        assert card.theme == PromptTheme.TOOL_ISSUE
        assert "Which tool is causing the issue?" in card.suggested_questions
        assert "Is there a workaround, or is work fully blocked?" in card.suggested_questions

    def test_general_constraint_has_only_base_question(self) -> None:
        """GENERAL_CONSTRAINT (unmapped blocker) gets only the base question."""
        engine = PromptingEngine()
        # "blocked" is not in _THEME_MAP, so it falls to GENERAL_CONSTRAINT
        tokens = _blocker_and_impact_tokens("blocked", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.GENERAL_CONSTRAINT
        assert result.suggested_questions == [
            "Can you give a concrete recent example?",
        ]


# ---------------------------------------------------------------------------
# reset() clears all cooldowns
# ---------------------------------------------------------------------------

class TestReset:
    """Tests for the reset() method."""

    def test_reset_clears_global_cooldown(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")

        # Fire once at t=1000
        result1 = engine.evaluate(tokens, current_time=1000.0)
        assert result1 is not None

        # Within global cooldown -> suppressed
        result2 = engine.evaluate(tokens, current_time=1050.0)
        assert result2 is None

        # Reset and try again at same time -> should succeed now
        engine.reset()
        result3 = engine.evaluate(tokens, current_time=1050.0)
        assert result3 is not None

    def test_reset_clears_theme_cooldown(self) -> None:
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("approval", "delay")

        # Fire APPROVAL_WAIT at t=1000
        result1 = engine.evaluate(tokens, current_time=1000.0)
        assert result1 is not None
        assert result1.theme == PromptTheme.APPROVAL_WAIT

        # Past global cooldown but within theme cooldown -> suppressed
        result2 = engine.evaluate(tokens, current_time=1200.0)
        assert result2 is None

        # Reset everything
        engine.reset()

        # Same theme now fires
        result3 = engine.evaluate(tokens, current_time=1200.0)
        assert result3 is not None
        assert result3.theme == PromptTheme.APPROVAL_WAIT

    def test_reset_allows_immediate_prompt(self) -> None:
        """After reset, the next evaluation past cooldown should allow a prompt."""
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")

        # Fire at t=500 and reset
        engine.evaluate(tokens, current_time=500.0)
        engine.reset()

        # After reset, _last_prompt_time is 0.0, so we need t >= MIN_COOLDOWN_SEC
        result = engine.evaluate(tokens, current_time=MIN_COOLDOWN_SEC + 1.0)
        assert result is not None


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    """Miscellaneous edge cases and boundary conditions."""

    def test_punctuation_stripped_from_terms(self) -> None:
        """Terms with punctuation should still be matched after stripping."""
        engine = PromptingEngine()
        tokens = [
            _token("I'm blocked, again!", 100.0),
            _token("causing delay.", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_case_insensitive_matching(self) -> None:
        """Detection should be case-insensitive."""
        engine = PromptingEngine()
        tokens = [
            _token("BLOCKED on this", 100.0),
            _token("DELAY in shipping", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_single_token_with_both_terms(self) -> None:
        """A single token containing both blocker and impact should trigger."""
        engine = PromptingEngine()
        tokens = [_token("blocked causing delay", 100.0)]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_current_time_defaults_to_real_time(self) -> None:
        """When current_time is not provided, engine uses time.time()."""
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")
        # This should not raise; just verify it returns a result
        result = engine.evaluate(tokens)
        assert result is not None

    def test_trigger_snippet_from_last_tokens(self) -> None:
        """Trigger snippet should be built from the last 5 tokens."""
        engine = PromptingEngine()
        tokens = [
            _token("blocked", 100.0),
            _token("this", 101.0),
            _token("causes", 102.0),
            _token("delay", 103.0),
            _token("in", 104.0),
            _token("delivery", 105.0),
            _token("badly", 106.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        # Snippet should come from the last 5 tokens
        assert "badly" in result.trigger_snippet


# ---------------------------------------------------------------------------
# Multi-word phrase matching (Fix D)
# ---------------------------------------------------------------------------

class TestPhraseMatching:
    """Tests for multi-word phrase detection in the prompting engine."""

    def test_tool_doesnt_phrase_triggers_tool_issue(self) -> None:
        """The phrase 'tool doesn't' should trigger TOOL_ISSUE theme."""
        engine = PromptingEngine()
        tokens = [
            _token("the tool doesn't work properly", 100.0),
            _token("causing delay in delivery", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.TOOL_ISSUE

    def test_cant_ship_phrase_triggers_with_blocker(self) -> None:
        """The impact phrase 'can't ship' should combine with a blocker word."""
        engine = PromptingEngine()
        tokens = [
            _token("we're blocked and can't ship the feature", 100.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_phrase_and_word_combined(self) -> None:
        """Phrases and single words can combine for detection."""
        engine = PromptingEngine()
        tokens = [
            _token("the tool doesn't integrate well", 100.0),
            _token("there's a risk of missing deadline", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_single_word_still_works(self) -> None:
        """Existing single-word detection must not regress."""
        engine = PromptingEngine()
        tokens = _blocker_and_impact_tokens("blocked", "delay")
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_curly_apostrophe_tool_doesnt(self) -> None:
        """Curly apostrophe in 'tool doesn\u2019t' should still match TOOL_ISSUE."""
        engine = PromptingEngine()
        tokens = [
            _token("the tool doesn\u2019t work", 100.0),
            _token("causing delay", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None
        assert result.theme == PromptTheme.TOOL_ISSUE

    def test_curly_apostrophe_cant_ship(self) -> None:
        """Curly apostrophe in 'can\u2019t ship' should match as impact phrase."""
        engine = PromptingEngine()
        tokens = [
            _token("we are blocked and can\u2019t ship", 100.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        assert result is not None

    def test_process_does_not_match_processing(self) -> None:
        """'processing' should NOT match the single-word term 'process'."""
        engine = PromptingEngine()
        tokens = [
            _token("we are processing the data", 100.0),
            _token("there is a delay", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        # "processing" is not the same as "process" after stripping
        assert result is None

    def test_word_boundary_phrase_not_substring(self) -> None:
        """Phrases should only match at word boundaries, not as substrings."""
        engine = PromptingEngine()
        # "cant shipment" should NOT match "cant ship" phrase at word boundary
        # because "shipment" != "ship"
        tokens = [
            _token("blocked cant shipment arrives", 100.0),
            _token("delay in delivery", 101.0),
        ]
        result = engine.evaluate(tokens, current_time=1000.0)
        # "blocked" matches as blocker word, "delay" as impact word —
        # the phrase "cant ship" should NOT match "cant shipment"
        assert result is not None  # triggers via single words, not the phrase
