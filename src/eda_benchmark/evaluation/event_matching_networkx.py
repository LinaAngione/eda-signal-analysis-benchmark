"""Implementazione alternativa del matching SCR basata su NetworkX.

Il grafo e' bipartito: un insieme contiene i picchi ground truth e l'altro i
picchi rilevati. Vengono aggiunti soltanto gli archi entro la tolleranza; il
peso di ogni arco e' l'errore temporale assoluto. ``min_weight_matching``
restituisce un matching di cardinalita' massima e, tra questi, quello di peso
minimo. L'obiettivo e' quindi lo stesso dell'implementazione SciPy principale.
"""

from __future__ import annotations

from typing import Sequence

import networkx as nx

from .event_matching_common import (
    EventMatch,
    MatchingResult,
    validate_peaks,
    validate_tolerance_samples,
)


NETWORKX_STRATEGY = "LIU_HARALICK_2002_NETWORKX_MIN_WEIGHT"


def match_events_one_to_one_networkx(
    ground_truth_peaks: Sequence[int],
    detection_peaks: Sequence[int],
    tolerance_samples: int,
) -> MatchingResult:
    """Abbina i picchi tramite un matching pesato su grafo bipartito."""

    validate_tolerance_samples(tolerance_samples)
    ground_truth = validate_peaks(ground_truth_peaks, "Ground truth")
    detections = validate_peaks(detection_peaks, "Rilevamenti")
    sorted_ground_truth = sorted(enumerate(ground_truth), key=lambda item: item[1])
    sorted_detections = sorted(enumerate(detections), key=lambda item: item[1])

    graph = nx.Graph()
    ground_truth_nodes = [("gt", position) for position in range(len(ground_truth))]
    detection_nodes = [
        ("detection", position) for position in range(len(detections))
    ]
    graph.add_nodes_from(ground_truth_nodes, bipartite=0)
    graph.add_nodes_from(detection_nodes, bipartite=1)

    for gt_position, (_, gt_peak) in enumerate(sorted_ground_truth):
        for detection_position, (_, detection_peak) in enumerate(sorted_detections):
            absolute_error = abs(detection_peak - gt_peak)
            if absolute_error <= tolerance_samples:
                graph.add_edge(
                    ("gt", gt_position),
                    ("detection", detection_position),
                    error=absolute_error,
                )

    networkx_matching = nx.min_weight_matching(graph, weight="error")
    matches: list[EventMatch] = []
    for first_node, second_node in networkx_matching:
        if first_node[0] == "gt":
            gt_node, detection_node = first_node, second_node
        else:
            gt_node, detection_node = second_node, first_node

        gt_index, gt_peak = sorted_ground_truth[gt_node[1]]
        detection_index, detection_peak = sorted_detections[detection_node[1]]
        matches.append(
            EventMatch(
                ground_truth_index=gt_index,
                detection_index=detection_index,
                ground_truth_peak_sample=gt_peak,
                detection_peak_sample=detection_peak,
            )
        )

    matches.sort(key=lambda match: match.ground_truth_peak_sample)
    matched_gt = {match.ground_truth_index for match in matches}
    matched_detections = {match.detection_index for match in matches}
    return MatchingResult(
        matches=tuple(matches),
        unmatched_ground_truth_indices=tuple(
            index for index in range(len(ground_truth)) if index not in matched_gt
        ),
        unmatched_detection_indices=tuple(
            index for index in range(len(detections))
            if index not in matched_detections
        ),
    )
