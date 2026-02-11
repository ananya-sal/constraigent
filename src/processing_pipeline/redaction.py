"""PII redaction pipeline using Microsoft Presidio.

Two-stage redaction:
1. Pre-LLM: redact transcript before sending to constraint extractor
2. Pre-storage: re-redact evidence quotes before persistence (belt + suspenders)

Replaces PII with typed placeholders: [PERSON_1], [EMAIL_REDACTED], [PHONE_REDACTED], etc.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Presidio imports are optional — fallback to regex-based redaction if not installed
try:
    from presidio_analyzer import AnalyzerEngine, RecognizerResult
    from presidio_anonymizer import AnonymizerEngine
    from presidio_anonymizer.entities import OperatorConfig

    PRESIDIO_AVAILABLE = True
except ImportError:
    PRESIDIO_AVAILABLE = False


@dataclass
class RedactionResult:
    """Output of the redaction pipeline."""

    redacted_text: str
    entity_count: int
    entity_types: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Presidio-based redactor (production)
# ---------------------------------------------------------------------------

class PresidioRedactor:
    """PII redactor using Microsoft Presidio NER."""

    def __init__(self, language: str = "en") -> None:
        if not PRESIDIO_AVAILABLE:
            raise RuntimeError(
                "Presidio is not installed. Install with: "
                "pip install presidio-analyzer presidio-anonymizer"
            )
        self._analyzer = AnalyzerEngine()
        self._anonymizer = AnonymizerEngine()
        self._language = language
        self._person_counter = 0

    def redact(self, text: str) -> RedactionResult:
        """Redact all PII from text using Presidio NER."""
        results: list[RecognizerResult] = self._analyzer.analyze(
            text=text,
            language=self._language,
            entities=[
                "PERSON",
                "EMAIL_ADDRESS",
                "PHONE_NUMBER",
                "LOCATION",
                "CREDIT_CARD",
                "IP_ADDRESS",
                "US_SSN",
                "UK_NHS",
            ],
        )

        # Build operator config for each entity type
        operators: dict[str, OperatorConfig] = {}
        for entity_type in {r.entity_type for r in results}:
            placeholder = f"[{entity_type.upper()}_REDACTED]"
            if entity_type == "PERSON":
                self._person_counter += 1
                placeholder = f"[PERSON_{self._person_counter}]"
            operators[entity_type] = OperatorConfig(
                "replace", {"new_value": placeholder}
            )

        anonymized = self._anonymizer.anonymize(
            text=text,
            analyzer_results=results,
            operators=operators,
        )

        return RedactionResult(
            redacted_text=anonymized.text,
            entity_count=len(results),
            entity_types=list({r.entity_type for r in results}),
        )

    def reset_counters(self) -> None:
        """Reset person counters between meetings."""
        self._person_counter = 0


# ---------------------------------------------------------------------------
# Regex-based fallback redactor (dev / when Presidio is unavailable)
# ---------------------------------------------------------------------------

# Common PII patterns
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
_PHONE_PATTERN = re.compile(
    r"(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}"
)
# Simple name pattern: capitalized words that aren't common English words
_COMMON_WORDS = frozenset({
    "the", "and", "for", "are", "but", "not", "you", "all", "can", "had",
    "her", "was", "one", "our", "out", "day", "get", "has", "him", "his",
    "how", "its", "may", "new", "now", "old", "see", "way", "who", "did",
    "let", "say", "she", "too", "use", "monday", "tuesday", "wednesday",
    "thursday", "friday", "saturday", "sunday", "january", "february",
    "march", "april", "june", "july", "august", "september", "october",
    "november", "december", "team", "meeting", "project", "sprint",
    "delivery", "blocked", "approval", "unknown", "none",
})


class RegexRedactor:
    """Lightweight regex-based PII redactor for development/testing."""

    def __init__(self) -> None:
        self._person_counter = 0

    def redact(self, text: str) -> RedactionResult:
        """Redact PII using regex patterns."""
        entity_count = 0
        entity_types: list[str] = []
        result = text

        # Redact emails
        emails = _EMAIL_PATTERN.findall(result)
        if emails:
            result = _EMAIL_PATTERN.sub("[EMAIL_REDACTED]", result)
            entity_count += len(emails)
            entity_types.append("EMAIL_ADDRESS")

        # Redact phone numbers
        phones = _PHONE_PATTERN.findall(result)
        if phones:
            result = _PHONE_PATTERN.sub("[PHONE_REDACTED]", result)
            entity_count += len(phones)
            entity_types.append("PHONE_NUMBER")

        return RedactionResult(
            redacted_text=result,
            entity_count=entity_count,
            entity_types=entity_types,
        )

    def reset_counters(self) -> None:
        self._person_counter = 0


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_redactor() -> PresidioRedactor | RegexRedactor:
    """Create the best available redactor."""
    if PRESIDIO_AVAILABLE:
        return PresidioRedactor()
    return RegexRedactor()
