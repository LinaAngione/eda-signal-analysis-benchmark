"""Metriche di valutazione calcolate dopo il matching dei picchi SCR."""

from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Real

from .event_matching_common import MatchingResult


@dataclass(frozen=True)
class PeakDetectionMetrics:
    """Metriche di rilevamento e localizzazione per un singolo segnale.

    Le metriche temporali sono espresse in secondi e sono calcolate soltanto
    sulle coppie abbinate, cioe' sui veri positivi. Il bias usa la convenzione
    ``tempo_tool - tempo_ground_truth``: un valore positivo indica quindi che
    il tool localizza mediamente i picchi in ritardo.
    """

    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float | None
    recall: float | None
    f1_score: float | None
    peak_bias_seconds: float | None
    peak_mae_seconds: float | None
    peak_rmse_seconds: float | None


def calculate_peak_detection_metrics(
    matching_result: MatchingResult,
    sampling_rate_hz: float,
) -> PeakDetectionMetrics:
    """Calcola le metriche a partire dal risultato del matching uno-a-uno.

    ``precision``, ``recall`` e ``f1_score`` restano ``None`` quando il loro
    denominatore e' zero. Analogamente, bias, MAE e RMSE sono ``None`` quando
    non esistono coppie abbinate: in assenza di veri positivi l'errore di
    localizzazione temporale non e' definito.
    """

    if isinstance(sampling_rate_hz, bool) or not isinstance(sampling_rate_hz, Real):
        raise TypeError(
            "La frequenza di campionamento deve essere un numero reale."
        )
    sampling_rate = float(sampling_rate_hz)
    if not math.isfinite(sampling_rate) or sampling_rate <= 0:
        raise ValueError(
            "La frequenza di campionamento deve essere finita e positiva."
        )

    errors_seconds = tuple(
        match.error_samples / sampling_rate
        for match in matching_result.matches
    )

    if errors_seconds:
        match_count = len(errors_seconds)
        peak_bias_seconds = sum(errors_seconds) / match_count
        peak_mae_seconds = (
            sum(abs(error) for error in errors_seconds) / match_count
        )
        peak_rmse_seconds = math.sqrt(
            sum(error * error for error in errors_seconds) / match_count
        )
    else:
        peak_bias_seconds = None
        peak_mae_seconds = None
        peak_rmse_seconds = None

    return PeakDetectionMetrics(
        true_positives=matching_result.true_positives,
        false_positives=matching_result.false_positives,
        false_negatives=matching_result.false_negatives,
        precision=matching_result.precision,
        recall=matching_result.recall,
        f1_score=matching_result.f1_score,
        peak_bias_seconds=peak_bias_seconds,
        peak_mae_seconds=peak_mae_seconds,
        peak_rmse_seconds=peak_rmse_seconds,
    )
