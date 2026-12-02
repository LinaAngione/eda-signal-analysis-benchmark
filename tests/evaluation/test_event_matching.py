"""Test del matching temporale uno-a-uno degli eventi SCR."""

import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import (  # noqa: E402
    LIU_HARALICK_STRATEGY,
    match_events_one_to_one,
)

from eda_benchmark.evaluation.matching_evaluation.event_matching_common import tolerance_seconds_to_samples


class EventMatchingTest(unittest.TestCase):
    def test_exposes_the_methodology_identifier(self) -> None:
        self.assertEqual(
            LIU_HARALICK_STRATEGY,
            "LIU_HARALICK_2002_OPTIMAL_ONE_TO_ONE",
        )

    def test_matches_only_events_inside_the_tolerance(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[100, 200, 300],
            detection_peaks=[103, 220, 299],
            tolerance_samples=5,
        )

        self.assertEqual(result.true_positives, 2)
        self.assertEqual(result.false_positives, 1)
        self.assertEqual(result.false_negatives, 1)
        self.assertEqual([match.error_samples for match in result.matches], [3, -1])

    def test_never_reuses_the_same_event(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[100],
            detection_peaks=[99, 101],
            tolerance_samples=2,
        )

        self.assertEqual(result.true_positives, 1)
        self.assertEqual(result.false_positives, 1)
        self.assertEqual(result.false_negatives, 0)

    def test_maximizes_matches_before_minimizing_error(self) -> None:
        # Un greedy basato sulla coppia piu' vicina sceglierebbe 4 <-> 3 e
        # perderebbe la coppia 0 <-> 3. La soluzione globale trova 2 match.
        result = match_events_one_to_one(
            ground_truth_peaks=[0, 4],
            detection_peaks=[3, 5],
            tolerance_samples=3,
        )

        self.assertEqual(result.true_positives, 2)
        self.assertEqual(
            [
                (match.ground_truth_peak_sample, match.detection_peak_sample)
                for match in result.matches
            ],
            [(0, 3), (4, 5)],
        )

    def test_minimizes_total_error_when_match_count_is_equal(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[0, 10],
            detection_peaks=[1, 7, 11],
            tolerance_samples=4,
        )

        self.assertEqual(result.true_positives, 2)
        self.assertEqual(
            [
                (match.ground_truth_peak_sample, match.detection_peak_sample)
                for match in result.matches
            ],
            [(0, 1), (10, 11)],
        )

    def test_preserves_original_indices_for_unsorted_inputs(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[200, 100],
            detection_peaks=[101, 201],
            tolerance_samples=1,
        )

        self.assertEqual(
            [
                (match.ground_truth_index, match.detection_index)
                for match in result.matches
            ],
            [(1, 0), (0, 1)],
        )

    def test_tolerance_boundary_is_inclusive(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[100],
            detection_peaks=[105],
            tolerance_samples=5,
        )

        self.assertEqual(result.true_positives, 1)
        self.assertEqual(result.false_positives, 0)
        self.assertEqual(result.false_negatives, 0)

    def test_ghost_pairs_are_reported_as_unmatched(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[10, 20],
            detection_peaks=[100, 200],
            tolerance_samples=5,
        )

        self.assertEqual(result.true_positives, 0)
        self.assertEqual(result.false_positives, 2)
        self.assertEqual(result.false_negatives, 2)

    def test_handles_more_ground_truth_events_than_detections(self) -> None:
        result = match_events_one_to_one(
            ground_truth_peaks=[10, 20, 30],
            detection_peaks=[9, 31],
            tolerance_samples=2,
        )

        self.assertEqual(result.true_positives, 2)
        self.assertEqual(result.false_positives, 0)
        self.assertEqual(result.false_negatives, 1)
        self.assertEqual(result.unmatched_ground_truth_indices, (1,))

    def test_handles_empty_event_sets(self) -> None:
        no_events = match_events_one_to_one([], [], tolerance_samples=5)
        detections_only = match_events_one_to_one([], [10], tolerance_samples=5)
        ground_truth_only = match_events_one_to_one([10], [], tolerance_samples=5)

        self.assertEqual(no_events.true_positives, 0)
        self.assertEqual(no_events.matches, ())
        self.assertEqual(no_events.unmatched_ground_truth_indices, ())
        self.assertEqual(no_events.unmatched_detection_indices, ())
        self.assertEqual(detections_only.false_positives, 1)
        self.assertEqual(ground_truth_only.false_negatives, 1)

    def test_converts_seconds_without_exceeding_the_requested_tolerance(self) -> None:
        self.assertEqual(tolerance_seconds_to_samples(0.75, 32.0), 24)
        self.assertEqual(tolerance_seconds_to_samples(0.10, 32.0), 3)


if __name__ == "__main__":
    unittest.main()
