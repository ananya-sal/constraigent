"""Scoring package — deterministic scoring, confidence, canonicalization, rollups."""

from src.scoring.canonicalization import canonicalize
from src.scoring.confidence import compute_canonical_score, derive_confidence
from src.scoring.engine import OccurrenceScores, ScoringInputs, score_occurrence
from src.scoring.rollups import compute_rollups, compute_sliced_rollups

__all__ = [
    "OccurrenceScores",
    "ScoringInputs",
    "canonicalize",
    "compute_canonical_score",
    "compute_rollups",
    "compute_sliced_rollups",
    "derive_confidence",
    "score_occurrence",
]
