"""Test delle metriche calcolate dopo il matching dei picchi SCR."""

import math
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.evaluation.event_matching_common import (  # noqa: E402
    EventMatch,
    MatchingResult,
)
from eda_benchmark.evaluation.metrics import (  # noqa: E402
    calculate_peak_detection_metrics,
)


class PeakDetectionMetricsTest(unittest.TestCase):
    def test_calculates_detection_and_temporal_metrics(self) -> None:
        matching_result = MatchingResult(
            matches=(
                EventMatch(0, 0, 100, 103),
                EventMatch(1, 1, 200, 199),
            ),
            unmatched_ground_truth_indices=(2,),
            unmatched_detection_indices=(2,),
        )

        metrics = calculate_peak_detection_metrics(
            matching_result,
            sampling_rate_hz=10.0,
        )

        self.assertEqual(metrics.true_positives, 2)
        self.assertEqual(metrics.false_positives, 1)
        self.assertEqual(metrics.false_negatives, 1)
        self.assertAlmostEqual(metrics.precision, 2 / 3)
        self.assertAlmostEqual(metrics.recall, 2 / 3)
        self.assertAlmostEqual(metrics.f1_score, 2 / 3)
        self.assertAlmostEqual(metrics.peak_bias_seconds, 0.1)
        self.assertAlmostEqual(metrics.peak_mae_seconds, 0.2)
        self.assertAlmostEqual(
            metrics.peak_rmse_seconds,
            math.sqrt(0.05),
        )

    def test_temporal_metrics_are_undefined_without_matches(self) -> None:
        matching_result = MatchingResult(
            matches=(),
            unmatched_ground_truth_indices=(0,),
            unmatched_detection_indices=(0,),
        )

        metrics = calculate_peak_detection_metrics(
            matching_result,
            sampling_rate_hz=32.0,
        )

        self.assertEqual(metrics.true_positives, 0)
        self.assertEqual(metrics.false_positives, 1)
        self.assertEqual(metrics.false_negatives, 1)
        self.assertEqual(metrics.precision, 0.0)
        self.assertEqual(metrics.recall, 0.0)
        self.assertEqual(metrics.f1_score, 0.0)
        self.assertIsNone(metrics.peak_bias_seconds)
        self.assertIsNone(metrics.peak_mae_seconds)
        self.assertIsNone(metrics.peak_rmse_seconds)

    def test_rejects_invalid_sampling_rates(self) -> None:
        matching_result = MatchingResult((), (), ())

        for sampling_rate in (0, -1, math.inf, math.nan):
            with self.subTest(sampling_rate=sampling_rate):
                with self.assertRaises(ValueError):
                    calculate_peak_detection_metrics(
                        matching_result,
                        sampling_rate_hz=sampling_rate,
                    )

        with self.assertRaises(TypeError):
            calculate_peak_detection_metrics(
                matching_result,
                sampling_rate_hz=True,
            )


if __name__ == "__main__":
    unittest.main()
