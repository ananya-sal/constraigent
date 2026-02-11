"""Tests for the PII redaction pipeline.

Covers:
- RegexRedactor.redact() replaces email addresses with [EMAIL_REDACTED]
- RegexRedactor.redact() replaces phone numbers with [PHONE_REDACTED]
- Text without PII returns unchanged with entity_count=0
- Multiple emails/phones in one text are all redacted
- create_redactor() factory returns the appropriate redactor based on availability
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from src.processing_pipeline.redaction import (
    PRESIDIO_AVAILABLE,
    RedactionResult,
    RegexRedactor,
    create_redactor,
)


# ---------------------------------------------------------------------------
# RegexRedactor — email redaction
# ---------------------------------------------------------------------------

class TestRegexRedactorEmails:
    """RegexRedactor should replace all email addresses with [EMAIL_REDACTED]."""

    def test_single_email_is_redacted(self) -> None:
        """A single email address in text should be replaced."""
        redactor = RegexRedactor()
        result = redactor.redact("Contact john.doe@example.com for details.")
        assert "[EMAIL_REDACTED]" in result.redacted_text
        assert "john.doe@example.com" not in result.redacted_text
        assert result.entity_count == 1
        assert "EMAIL_ADDRESS" in result.entity_types

    def test_email_with_plus_addressing(self) -> None:
        """Email with + addressing (e.g., user+tag@domain.com) should be redacted."""
        redactor = RegexRedactor()
        result = redactor.redact("Send to user+tag@domain.org please.")
        assert "[EMAIL_REDACTED]" in result.redacted_text
        assert "user+tag@domain.org" not in result.redacted_text

    def test_email_with_subdomain(self) -> None:
        """Email with subdomain should be redacted."""
        redactor = RegexRedactor()
        result = redactor.redact("Email admin@mail.corp.example.co.uk now.")
        assert "[EMAIL_REDACTED]" in result.redacted_text
        assert "admin@mail.corp.example.co.uk" not in result.redacted_text

    def test_multiple_emails_all_redacted(self) -> None:
        """Multiple distinct email addresses in one text should all be redacted."""
        redactor = RegexRedactor()
        text = "CC alice@example.com and bob@company.org on this thread."
        result = redactor.redact(text)
        assert "alice@example.com" not in result.redacted_text
        assert "bob@company.org" not in result.redacted_text
        assert result.entity_count == 2
        assert "EMAIL_ADDRESS" in result.entity_types


# ---------------------------------------------------------------------------
# RegexRedactor — phone redaction
# ---------------------------------------------------------------------------

class TestRegexRedactorPhones:
    """RegexRedactor should replace phone numbers with [PHONE_REDACTED]."""

    def test_us_phone_with_dashes(self) -> None:
        """Standard US phone with dashes should be redacted."""
        redactor = RegexRedactor()
        result = redactor.redact("Call me at 555-123-4567.")
        assert "[PHONE_REDACTED]" in result.redacted_text
        assert "555-123-4567" not in result.redacted_text
        assert result.entity_count >= 1
        assert "PHONE_NUMBER" in result.entity_types

    def test_us_phone_with_parens(self) -> None:
        """Phone number with parenthesized area code should be redacted."""
        redactor = RegexRedactor()
        result = redactor.redact("Ring (555) 123-4567 for support.")
        assert "[PHONE_REDACTED]" in result.redacted_text
        assert "(555) 123-4567" not in result.redacted_text

    def test_phone_with_country_code(self) -> None:
        """Phone number with international prefix should be redacted."""
        redactor = RegexRedactor()
        result = redactor.redact("Her number is +1-555-123-4567.")
        assert "[PHONE_REDACTED]" in result.redacted_text
        assert "555-123-4567" not in result.redacted_text

    def test_multiple_phones_all_redacted(self) -> None:
        """Multiple phone numbers should all be redacted."""
        redactor = RegexRedactor()
        text = "Office: 555-111-2222, Mobile: 555-333-4444."
        result = redactor.redact(text)
        assert "555-111-2222" not in result.redacted_text
        assert "555-333-4444" not in result.redacted_text
        assert result.entity_count >= 2
        assert "PHONE_NUMBER" in result.entity_types


# ---------------------------------------------------------------------------
# RegexRedactor — no PII text
# ---------------------------------------------------------------------------

class TestRegexRedactorNoPII:
    """Text without PII should pass through unchanged with zero entity count."""

    def test_plain_text_unchanged(self) -> None:
        """Ordinary business text should not be modified."""
        redactor = RegexRedactor()
        text = "The sprint retrospective went well. We shipped on time."
        result = redactor.redact(text)
        assert result.redacted_text == text
        assert result.entity_count == 0
        assert result.entity_types == []

    def test_empty_string(self) -> None:
        """Empty string should return empty with zero entities."""
        redactor = RegexRedactor()
        result = redactor.redact("")
        assert result.redacted_text == ""
        assert result.entity_count == 0
        assert result.entity_types == []

    def test_text_with_at_sign_but_not_email(self) -> None:
        """An @ sign that is not part of a valid email should not be redacted."""
        redactor = RegexRedactor()
        text = "The cost is 5 @ $10 each."
        result = redactor.redact(text)
        assert result.redacted_text == text
        assert result.entity_count == 0

    def test_numbers_that_are_not_phones(self) -> None:
        """Short numeric strings that do not match phone patterns should be left alone."""
        redactor = RegexRedactor()
        text = "We had 42 incidents in Q3 2024. Sprint number 17 starts Monday."
        result = redactor.redact(text)
        assert result.redacted_text == text
        assert result.entity_count == 0


# ---------------------------------------------------------------------------
# RegexRedactor — mixed PII
# ---------------------------------------------------------------------------

class TestRegexRedactorMixedPII:
    """Text containing both emails and phone numbers should have all PII redacted."""

    def test_email_and_phone_both_redacted(self) -> None:
        """Both an email and a phone in the same text should be redacted."""
        redactor = RegexRedactor()
        text = "Contact jane@corp.com or call 555-987-6543 for help."
        result = redactor.redact(text)
        assert "jane@corp.com" not in result.redacted_text
        assert "555-987-6543" not in result.redacted_text
        assert "[EMAIL_REDACTED]" in result.redacted_text
        assert "[PHONE_REDACTED]" in result.redacted_text
        assert result.entity_count >= 2
        assert "EMAIL_ADDRESS" in result.entity_types
        assert "PHONE_NUMBER" in result.entity_types

    def test_multiple_emails_and_phones(self) -> None:
        """Multiple emails and phones should all be redacted with correct counts."""
        redactor = RegexRedactor()
        text = (
            "Attendees: a@x.com, b@y.com. "
            "Numbers: 111-222-3333, 444-555-6666."
        )
        result = redactor.redact(text)
        assert "a@x.com" not in result.redacted_text
        assert "b@y.com" not in result.redacted_text
        assert "111-222-3333" not in result.redacted_text
        assert "444-555-6666" not in result.redacted_text
        # 2 emails + 2 phones = 4 entities minimum
        assert result.entity_count >= 4


# ---------------------------------------------------------------------------
# RedactionResult structure
# ---------------------------------------------------------------------------

class TestRedactionResult:
    """Verify the RedactionResult dataclass behaves correctly."""

    def test_default_entity_types_is_empty_list(self) -> None:
        """entity_types should default to an empty list."""
        result = RedactionResult(redacted_text="test", entity_count=0)
        assert result.entity_types == []

    def test_fields_set_correctly(self) -> None:
        """Fields should be accessible after construction."""
        result = RedactionResult(
            redacted_text="redacted",
            entity_count=3,
            entity_types=["EMAIL_ADDRESS", "PHONE_NUMBER"],
        )
        assert result.redacted_text == "redacted"
        assert result.entity_count == 3
        assert len(result.entity_types) == 2


# ---------------------------------------------------------------------------
# create_redactor factory
# ---------------------------------------------------------------------------

class TestCreateRedactorFactory:
    """create_redactor() returns the best available redactor."""

    def test_returns_regex_redactor_when_presidio_unavailable(self) -> None:
        """When PRESIDIO_AVAILABLE is False, factory should return RegexRedactor."""
        with patch("src.processing_pipeline.redaction.PRESIDIO_AVAILABLE", False):
            redactor = create_redactor()
            assert isinstance(redactor, RegexRedactor)

    def test_returns_presidio_redactor_when_available(self) -> None:
        """When PRESIDIO_AVAILABLE is True, factory should return PresidioRedactor.

        We only run this test if presidio is actually installed, otherwise we
        mock the availability flag and the PresidioRedactor constructor.
        """
        if PRESIDIO_AVAILABLE:
            redactor = create_redactor()
            from src.processing_pipeline.redaction import PresidioRedactor
            assert isinstance(redactor, PresidioRedactor)
        else:
            # Presidio not installed — verify that the factory *would* try
            # to create a PresidioRedactor when the flag is True by checking
            # the code path. We mock PresidioRedactor to avoid the RuntimeError.
            with patch(
                "src.processing_pipeline.redaction.PRESIDIO_AVAILABLE", True
            ), patch(
                "src.processing_pipeline.redaction.PresidioRedactor"
            ) as mock_cls:
                mock_cls.return_value = RegexRedactor()  # stand-in
                redactor = create_redactor()
                mock_cls.assert_called_once()

    def test_factory_returns_object_with_redact_method(self) -> None:
        """Regardless of backend, the returned object must have a .redact() method."""
        redactor = create_redactor()
        assert callable(getattr(redactor, "redact", None))

    def test_factory_returns_object_with_reset_counters(self) -> None:
        """Returned redactor must have a .reset_counters() method."""
        redactor = create_redactor()
        assert callable(getattr(redactor, "reset_counters", None))


# ---------------------------------------------------------------------------
# RegexRedactor — reset_counters
# ---------------------------------------------------------------------------

class TestRegexRedactorResetCounters:
    """Verify reset_counters resets the internal person counter."""

    def test_reset_counters_resets_person_counter(self) -> None:
        """After reset, person counter should be back to 0."""
        redactor = RegexRedactor()
        redactor._person_counter = 5
        redactor.reset_counters()
        assert redactor._person_counter == 0
