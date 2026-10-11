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
    tolerance_seconds_to_samples,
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

    # Nel paper le coppie incompatibili ricevono un costo finito ma molto
    # grande. Il +1 rende la priorita' lessicografica rigorosa anche quando
    # tutte le coppie valide hanno errore esattamente pari alla tolleranza.

    #Numero massimo di coppie valide possibili, per calcolare il costo di una ghost pair(coppia incompatibile)
    maximum_pair_count = min(gt_count, detection_count)
    #Una coppia è valida quando l'errore temporale assoluto è minore o uguale alla tolleranza,
    # quindi il massimo errore assoluto possibile per una coppia valida è la tolleranza stessa. 
    # Il costo di una ghost pair deve essere maggiore del massimo errore totale possibile
    # per tutte le coppie valide, quindi si calcola come maximum_pair_count * tolerance_samples + 1.
    ghost_cost = maximum_pair_count * tolerance_samples + 1

    # Calcolo della matrice dei costi:
    # costruisce una matrice contenente la distanza tra ogni picco ground truth e ogni picco rilevato.
    # Le righe rappresentano i picchi ground truth e le colonne rappresentano i picchi rilevati.
    # Per esempio, absolute_errors[i][j] rappresenta l'errore assoluto tra il picco ground truth i e il picco rilevato j.
    # Il valore sarà il costo(distanza)
    absolute_errors = [
        [
            abs(detection_peak - gt_peak)
            for _, detection_peak in sorted_detections
        ]
        for _, gt_peak in sorted_ground_truth
    ]

    # Costruzione della matrice dei costi finale:
    # La matrice dei costi finale viene costruita sostituendo gli errori assoluti, di prima, che superano la tolleranza, con il costo di una ghost pair.
    # In questo modo, la matrice dei costi finale contiene i costi per tutte le coppie valide e
    # assegna un costo elevato alle coppie incompatibili, garantendo che l'algoritmo di assegnamento minimizzi il numero di coppie incompatibili.
    cost_matrix = [
        [
            error if error <= tolerance_samples else ghost_cost
            for error in row
        ]
        for row in absolute_errors
    ]

    #Assegnamento ottimale dei picchi ground truth ai picchi rilevati:
    # Utilizza l'algoritmo di assegnamento lineare (linear_sum_assignment) per trovare 
    # l'assegnamento ottimale dei picchi ground truth ai picchi rilevati,
    #  minimizzando il costo totale. L'algoritmo restituisce due array: gt_positions e detection_positions, 
    # che contengono gli indici dei picchi ground truth e dei picchi rilevati assegnati tra loro.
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

        #Ogni coppi valida trovata viene salvata come oggetto EventMatch, che contiene gli indici e i picchi corrispondenti.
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
