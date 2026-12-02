"""Test delle metriche calcolate dalle viste SQLite del benchmark."""

import math
import sqlite3
import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.data_management.dataset.init_database import SCHEMA_SQL  # noqa: E402
from eda_benchmark.data_management.benchmark.init_tool_database import TOOL_SCHEMA_SQL  # noqa: E402


ERROR_FIELDS = (
    "peak_mae_s", "peak_rmse_s", "peak_bias_s",
    "amplitude_mae_us", "amplitude_rmse_us", "amplitude_bias_us",
)


class DatabaseMetricsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA_SQL + TOOL_SCHEMA_SQL)
        self.connection.executescript("""
            INSERT INTO edart_configuration (
                edart_configuration_id, scenario_code, description,
                planned_signal_count, lambda_scr_s, duration_s,
                sampling_rate_hz
            ) VALUES (1, 'TEST', 'Scenario di test', 1, 10, 120, 32);
            INSERT INTO generation (
                generation_id, edart_configuration_id, generation_index, seed,
                generated_at,
                actual_artifact_count, status
            ) VALUES (1, 1, 1, 1234, '2026-10-11T12:00:00', 0, 'COMPLETED');
            INSERT INTO eda_signal (
                signal_id, generation_id, sample_count, file_path
            ) VALUES (1, 1, 3840, 'signals/test.npz');
            INSERT INTO eda_tool (tool_id, tool_code, name)
            VALUES (1, 'NEUROKIT2', 'NeuroKit2');
            INSERT INTO tool_configuration (
                tool_configuration_id, tool_id, configuration_name, tool_version,
                algorithm, sampling_rate_hz, peak_field, amplitude_field
            ) VALUES (1, 1, 'test', 'test', 'test', 32, 'SCR_Peaks', 'SCR_Amplitude');
            INSERT INTO tool_execution (
                execution_id, signal_id, tool_configuration_id,
                started_at, finished_at, execution_time_ms, status
            ) VALUES (1, 1, 1, '2026-10-11T12:01:00', '2026-10-11T12:01:01', 10, 'COMPLETED');
            INSERT INTO evaluation_configuration (
                evaluation_configuration_id, name, peak_tolerance_s, matching_strategy
            ) VALUES (1, 'test-500-ms', 0.5, 'LIU_HARALICK_2002_OPTIMAL_ONE_TO_ONE');
            INSERT INTO execution_evaluation (
                evaluation_id, execution_id, evaluation_configuration_id
            ) VALUES (1, 1, 1);
        """)

    def insert_events(self, ground_truth, detections, pairs=()) -> None:
        self.connection.executemany(
            """INSERT INTO ground_truth_scr_event (
                ground_truth_event_id, signal_id, event_number, driver_sample,
                peak_sample_gt, amplitude_gt_us
            ) VALUES (?, 1, ?, ?, ?, ?)""",
            [(number, number, peak - 1, peak, amplitude)
             for number, (peak, amplitude) in enumerate(ground_truth, start=1)],
        )
        self.connection.executemany(
            """INSERT INTO detected_scr_event (
                detected_event_id, execution_id, event_number, peak_sample, amplitude_us
            ) VALUES (?, 1, ?, ?, ?)""",
            [(number, number, peak, amplitude)
             for number, (peak, amplitude) in enumerate(detections, start=1)],
        )
        self.connection.executemany(
            """INSERT INTO event_match (
                evaluation_id, ground_truth_event_id, detected_event_id
            ) VALUES (1, ?, ?)""", pairs,
        )
        self.assertEqual(self.connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def metrics(self) -> sqlite3.Row:
        return self.connection.execute(
            "SELECT * FROM evaluation_metrics_view WHERE evaluation_id = 1"
        ).fetchone()

    def test_metrics_use_matched_pairs_and_preserve_error_signs(self) -> None:
        self.insert_events(
            [(100, 0.5), (200, 1.0), (300, 0.8)],
            [(103, 0.7), (199, 0.6), (600, 5.0), (700, 7.0)],
            [(1, 1), (2, 2)],
        )
        metrics = self.metrics()
        self.assertEqual(
            tuple(metrics[name] for name in (
                "ground_truth_event_count", "detected_event_count", "true_positives",
                "false_positives", "false_negatives",
            )), (3, 4, 2, 2, 1),
        )
        self.assertAlmostEqual(metrics["precision"], 0.5)
        self.assertAlmostEqual(metrics["recall"], 2 / 3)
        self.assertAlmostEqual(metrics["f1_score"], 4 / 7)
        self.assertAlmostEqual(metrics["peak_bias_s"], 1 / 32)
        self.assertAlmostEqual(metrics["peak_mae_s"], 2 / 32)
        self.assertAlmostEqual(metrics["peak_rmse_s"], math.sqrt(5) / 32)
        self.assertAlmostEqual(metrics["amplitude_bias_us"], -0.1)
        self.assertAlmostEqual(metrics["amplitude_mae_us"], 0.3)
        self.assertAlmostEqual(metrics["amplitude_rmse_us"], math.sqrt(0.1))
        errors = self.connection.execute(
            """SELECT peak_error_samples, peak_error_s, amplitude_error_us
               FROM event_comparison_view ORDER BY ground_truth_event_number"""
        ).fetchall()
        self.assertEqual(len(errors), 2)
        for row, samples, amplitude in zip(errors, (3, -1), (0.2, -0.4)):
            self.assertEqual(row[0], samples)
            self.assertAlmostEqual(row[1], samples / 32)
            self.assertAlmostEqual(row[2], amplitude)

    def test_errors_are_null_without_matches(self) -> None:
        self.insert_events([(100, 0.5)], [(200, 0.7)])
        metrics = self.metrics()
        for name in ("precision", "recall", "f1_score"):
            self.assertEqual(metrics[name], 0.0)
        for name in ERROR_FIELDS:
            self.assertIsNone(metrics[name])

    def test_recall_is_null_without_ground_truth(self) -> None:
        self.insert_events([], [(100, 0.7)])
        metrics = self.metrics()
        self.assertEqual(metrics["precision"], 0.0)
        self.assertIsNone(metrics["recall"])
        self.assertEqual(metrics["f1_score"], 0.0)

    def test_precision_is_null_without_detections(self) -> None:
        self.insert_events([(100, 0.5)], [])
        metrics = self.metrics()
        self.assertIsNone(metrics["precision"])
        self.assertEqual(metrics["recall"], 0.0)
        self.assertEqual(metrics["f1_score"], 0.0)

    def test_all_scores_are_null_when_both_event_sets_are_empty(self) -> None:
        self.insert_events([], [])
        metrics = self.metrics()
        for name in ("precision", "recall", "f1_score", *ERROR_FIELDS):
            self.assertIsNone(metrics[name])

    def test_position_match_with_missing_amplitude(self) -> None:
        self.insert_events([(100, 0.5), (200, 0.8)], [(103, None), (201, 1.0)], [(1, 1), (2, 2)])
        metrics = self.metrics()
        self.assertEqual(metrics["true_positives"], 2)
        self.assertEqual(metrics["f1_score"], 1)
        self.assertEqual(metrics["matched_amplitude_count"], 1)
        self.assertAlmostEqual(metrics["peak_mae_s"], 2 / 32)
        self.assertAlmostEqual(metrics["amplitude_mae_us"], 0.2)
        self.connection.execute("UPDATE detected_scr_event SET amplitude_us = NULL")
        self.assertEqual(self.metrics()["matched_amplitude_count"], 0)
        self.assertIsNone(self.metrics()["amplitude_mae_us"])
        self.assertEqual(self.metrics()["true_positives"], 2)

    def test_perfect_match_has_unit_scores_and_zero_errors(self) -> None:
        self.insert_events([(100, 0.5)], [(100, 0.5)], [(1, 1)])
        metrics = self.metrics()
        for name in ("precision", "recall", "f1_score"):
            self.assertEqual(metrics[name], 1.0)
        for name in ERROR_FIELDS:
            self.assertEqual(metrics[name], 0.0)

    def test_views_reflect_updates_and_negative_peak_time_bias(self) -> None:
        self.insert_events([(100, 0.5)], [(103, 0.7)], [(1, 1)])
        self.assertAlmostEqual(self.metrics()["peak_bias_s"], 3 / 32)
        self.connection.execute(
            "UPDATE detected_scr_event SET peak_sample = 99, amplitude_us = 0.6"
        )
        metrics = self.metrics()
        self.assertAlmostEqual(metrics["peak_bias_s"], -1 / 32)
        self.assertAlmostEqual(metrics["peak_mae_s"], 1 / 32)
        self.assertAlmostEqual(metrics["peak_rmse_s"], 1 / 32)
        self.assertAlmostEqual(metrics["amplitude_bias_us"], 0.1)


if __name__ == "__main__":
    unittest.main()
