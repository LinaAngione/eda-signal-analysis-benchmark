"""Tipi e validazioni condivisi dalle implementazioni del matching SCR."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class EventMatch:
    """Una coppia ground truth-tool selezionata dal matching."""

    ground_truth_index: int
    detection_index: int
    ground_truth_peak_sample: int
    detection_peak_sample: int

    @property
    def error_samples(self) -> int:
        """Errore con segno, definito come tool meno ground truth."""

        return self.detection_peak_sample - self.ground_truth_peak_sample


@dataclass(frozen=True)
class MatchingResult:
    """Risultato completo del matching per un segnale e un tool."""

    matches: tuple[EventMatch, ...]
    unmatched_ground_truth_indices: tuple[int, ...]
    unmatched_detection_indices: tuple[int, ...]

    @property
    def true_positives(self) -> int:
        return len(self.matches)

    @property
    def false_negatives(self) -> int:
        return len(self.unmatched_ground_truth_indices)

    @property
    def false_positives(self) -> int:
        return len(self.unmatched_detection_indices)

    @property
    def precision(self) -> float | None:
        denominator = self.true_positives + self.false_positives
        return None if denominator == 0 else self.true_positives / denominator

    @property
    def recall(self) -> float | None:
        denominator = self.true_positives + self.false_negatives
        return None if denominator == 0 else self.true_positives / denominator

    @property
    def f1_score(self) -> float | None:
        denominator = (
            2 * self.true_positives
            + self.false_positives
            + self.false_negatives
        )
        return None if denominator == 0 else 2 * self.true_positives / denominator


def tolerance_seconds_to_samples(
    tolerance_seconds: float,
    sampling_rate_hz: float,
) -> int:
    """Converte una tolleranza temporale nel massimo errore intero ammesso."""

    if not math.isfinite(tolerance_seconds) or tolerance_seconds < 0:
        raise ValueError("La tolleranza in secondi deve essere finita e non negativa.")
    if not math.isfinite(sampling_rate_hz) or sampling_rate_hz <= 0:
        raise ValueError("La frequenza di campionamento deve essere finita e positiva.")

    # Gli errori tra picchi sono numeri interi di campioni. floor evita di
    # ammettere un errore temporale leggermente superiore alla tolleranza.
    return math.floor(tolerance_seconds * sampling_rate_hz + 1e-12)


def validate_peaks(peaks: Sequence[int], label: str) -> tuple[int, ...]:
    values = tuple(peaks)
    if any(isinstance(value, bool) or not isinstance(value, int) for value in values):
        raise TypeError(f"{label}: tutti i picchi devono essere campioni interi.")
    if any(value < 0 for value in values):
        raise ValueError(f"{label}: i campioni dei picchi non possono essere negativi.")
    if len(set(values)) != len(values):
        raise ValueError(f"{label}: i campioni dei picchi devono essere univoci.")
    return values


def validate_tolerance_samples(tolerance_samples: int) -> None:
    if isinstance(tolerance_samples, bool) or not isinstance(tolerance_samples, int):
        raise TypeError(
            "La tolleranza deve essere espressa come numero intero di campioni."
        )
    if tolerance_samples < 0:
        raise ValueError("La tolleranza in campioni non puo' essere negativa.")
