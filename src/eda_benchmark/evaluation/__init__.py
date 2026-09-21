"""Evaluation metrics and comparison logic."""

from .event_matching import (
    EventMatch,
    LIU_HARALICK_STRATEGY,
    MatchingResult,
    match_events_one_to_one,
    tolerance_seconds_to_samples,
)
from .metrics import PeakDetectionMetrics, calculate_peak_detection_metrics

__all__ = [
    "EventMatch",
    "LIU_HARALICK_STRATEGY",
    "MatchingResult",
    "PeakDetectionMetrics",
    "calculate_peak_detection_metrics",
    "match_events_one_to_one",
    "tolerance_seconds_to_samples",
]
