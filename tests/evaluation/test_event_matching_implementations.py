"""Confronto tra le implementazioni SciPy e NetworkX del matching SCR."""

import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.evaluation.event_matching import (  # noqa: E402
    match_events_one_to_one,
)
from eda_benchmark.evaluation.event_matching_networkx import (  # noqa: E402
    NETWORKX_STRATEGY,
    match_events_one_to_one_networkx,
)


def _objective(result: object) -> tuple[int, int]:
    matches = result.matches
    return (
        len(matches),
        sum(abs(match.error_samples) for match in matches),
    )


class MatchingImplementationsComparisonTest(unittest.TestCase):
    def test_exposes_networkx_methodology_identifier(self) -> None:
        self.assertEqual(
            NETWORKX_STRATEGY,
            "LIU_HARALICK_2002_NETWORKX_MIN_WEIGHT",
        )

    def test_implementations_have_the_same_optimal_objective(self) -> None:
        cases = (
            ([100, 200, 300], [103, 220, 299], 5),
            ([0, 4], [3, 5], 3),
            ([0, 10], [1, 7, 11], 4),
            ([100], [99, 101], 2),
            ([10, 20, 30], [9, 31], 2),
            ([10, 20], [100, 200], 5),
            ([], [], 5),
            ([], [10], 5),
            ([10], [], 5),
        )

        for ground_truth, detections, tolerance in cases:
            with self.subTest(
                ground_truth=ground_truth,
                detections=detections,
                tolerance=tolerance,
            ):
                scipy_result = match_events_one_to_one(
                    ground_truth,
                    detections,
                    tolerance,
                )
                networkx_result = match_events_one_to_one_networkx(
                    ground_truth,
                    detections,
                    tolerance,
                )

                self.assertEqual(_objective(scipy_result), _objective(networkx_result))
                self.assertEqual(
                    scipy_result.false_positives,
                    networkx_result.false_positives,
                )
                self.assertEqual(
                    scipy_result.false_negatives,
                    networkx_result.false_negatives,
                )

    def test_implementations_return_the_same_unambiguous_pairs(self) -> None:
        scipy_result = match_events_one_to_one(
            ground_truth_peaks=[200, 100],
            detection_peaks=[101, 201],
            tolerance_samples=1,
        )
        networkx_result = match_events_one_to_one_networkx(
            ground_truth_peaks=[200, 100],
            detection_peaks=[101, 201],
            tolerance_samples=1,
        )

        scipy_pairs = {
            (match.ground_truth_index, match.detection_index)
            for match in scipy_result.matches
        }
        networkx_pairs = {
            (match.ground_truth_index, match.detection_index)
            for match in networkx_result.matches
        }
        self.assertEqual(scipy_pairs, networkx_pairs)


if __name__ == "__main__":
    unittest.main()
