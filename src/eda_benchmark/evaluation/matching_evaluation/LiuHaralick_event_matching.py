"""Matching ottimo uno-a-uno tra picchi SCR ground truth e rilevati.

La formulazione segue Liu e Haralick (2002): le coppie entro la soglia
temporale sono associazioni valide, mentre quelle oltre soglia sono ``ghost
pairs`` con una penalita' sufficientemente grande. L'assegnamento a costo
minimo massimizza cosi' il numero di coppie valide e, a parita', minimizza
l'errore temporale totale.

Riferimento:
    G. Liu e R. M. Haralick, "Optimal matching problem in detection and
    recognition performance evaluation", Pattern Recognition 35(10), 2002.
    https://doi.org/10.1016/S0031-3203(01)00204-7
"""

from __future__ import annotations

from typing import Sequence

from scipy.optimize import linear_sum_assignment

from .event_matching_common import (
    EventMatch,
    MatchingResult,
    validate_peaks,
    validate_tolerance_samples,
)


LIU_HARALICK_STRATEGY = "LIU_HARALICK_2002_OPTIMAL_ONE_TO_ONE"


def match_events_one_to_one(
    ground_truth_peaks: Sequence[int],
    detection_peaks: Sequence[int],
    tolerance_samples: int,
) -> MatchingResult:
    """Abbina i picchi con il metodo ottimo di Liu e Haralick (2002).

    L'ottimizzazione ha due obiettivi, applicati in quest'ordine:

    1. massimizzare il numero di coppie valide (veri positivi);
    2. tra le soluzioni con lo stesso numero di coppie, minimizzare la somma
       degli errori temporali assoluti.

    Il costo di una coppia valida e' la distanza temporale assoluta. Le coppie
    oltre la tolleranza ricevono il costo costante di una ``ghost pair``. Tale
    costo e' strettamente maggiore del massimo costo complessivo di tutte le
    coppie valide, cosi' l'assegnamento non puo' sacrificare un vero positivo
    soltanto per ridurre l'errore di localizzazione.

    Gli eventi vengono ordinati internamente nel tempo per rendere
    deterministiche le parita', ma gli indici nel risultato si riferiscono
    sempre alle sequenze ricevute in ingresso. La soglia e' inclusiva, come
    nella relazione di compatibilita' q(k, l) <= epsilon del paper.
    """

    validate_tolerance_samples(tolerance_samples)

    ground_truth = validate_peaks(ground_truth_peaks, "Ground truth")
    detections = validate_peaks(detection_peaks, "Rilevamenti")
    sorted_ground_truth = sorted(enumerate(ground_truth), key=lambda item: item[1])
    sorted_detections = sorted(enumerate(detections), key=lambda item: item[1])

    gt_count = len(sorted_ground_truth)
    detection_count = len(sorted_detections)

    if gt_count == 0 or detection_count == 0:
        return MatchingResult(
            matches=(),
            unmatched_ground_truth_indices=tuple(range(gt_count)),
            unmatched_detection_indices=tuple(range(detection_count)),
        )

    # La penalita' supera il massimo errore totale delle coppie valide:
    # perdere un abbinamento non puo' ridurre il costo dell'assegnamento.
    maximum_pair_count = min(gt_count, detection_count)
    ghost_cost = maximum_pair_count * tolerance_samples + 1

    # Righe: eventi ground truth; colonne: eventi rilevati.
    absolute_errors = [
        [
            abs(detection_peak - gt_peak)
            for _, detection_peak in sorted_detections
        ]
        for _, gt_peak in sorted_ground_truth
    ]

    # Le coppie oltre la tolleranza ricevono la penalita' delle ghost pairs.
    cost_matrix = [
        [
            error if error <= tolerance_samples else ghost_cost
            for error in row
        ]
        for row in absolute_errors
    ]

    gt_positions, detection_positions = linear_sum_assignment(cost_matrix)
    matches = []
    for gt_position, detection_position in zip(
        gt_positions.tolist(),
        detection_positions.tolist(),
    ):
        if absolute_errors[gt_position][detection_position] > tolerance_samples:
            continue
        gt_index, gt_peak = sorted_ground_truth[gt_position]
        detection_index, detection_peak = sorted_detections[detection_position]

        matches.append(
            EventMatch(
                ground_truth_index=gt_index,
                detection_index=detection_index,
                ground_truth_peak_sample=gt_peak,
                detection_peak_sample=detection_peak,
            )
        )

    matched_gt = {match.ground_truth_index for match in matches}
    matched_detections = {match.detection_index for match in matches}

    return MatchingResult(
        matches=tuple(matches),
        unmatched_ground_truth_indices=tuple(
            index for index in range(len(ground_truth)) if index not in matched_gt
        ),
        unmatched_detection_indices=tuple(
            index for index in range(len(detections)) if index not in matched_detections
        ),
    )
