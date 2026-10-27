"""Test dello schema SQLite dedicato ai tool EDA."""

from __future__ import annotations

import contextlib
import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIRECTORY = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.benchmark.init_tool_database import (  # noqa: E402
    initialize_tool_database,
)
from eda_benchmark.data_management.benchmark.validate_tool_database import (  # noqa: E402
    validate_tool_database,
)
from eda_benchmark.data_management.dataset.init_database import (  # noqa: E402
    initialize_database,
)
from eda_benchmark.data_management.function_db.function_db import refresh_completed_timing  # noqa: E402
from eda_benchmark.pipelines.common_tool.common_tool import PipelineResult  # noqa: E402
from eda_benchmark.pipelines.common_tool.run_tool_benchmark import (  # noqa: E402
    TOOL_RUNNERS,
    run_benchmark,
)


class ToolDatabaseTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = (
            Path(self.temporary_directory.name) / "eda_dataset.sqlite3"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(self.database_path)
            initialize_tool_database(self.database_path)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def insert_example(self) -> tuple[int, int, int]:
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO edart_configuration (
                    edart_configuration_id, scenario_code, description,
                    planned_signal_count, lambda_scr_s, duration_s,
                    sampling_rate_hz
                ) VALUES (1, 'TEST', 'Scenario di test', 1, 10, 120, 32)
                """
            )
            connection.execute(
                """
                INSERT INTO generation (
                    generation_id, edart_configuration_id, generation_index, seed,
                    generated_at, actual_scr_count,
                    actual_artifact_count, status
                ) VALUES (1, 1, 1, 1234, '2026-09-04T12:00:00', 1, 0,
                          'COMPLETED')
                """
            )
            connection.execute(
                """
                INSERT INTO eda_signal (
                    signal_id, generation_id, sample_count,
                    data_format, file_path
                ) VALUES (1, 1, 100, 'NPZ', 'signals/test.npz')
                """
            )
            connection.execute(
                """
                INSERT INTO ground_truth_scr_event (
                    ground_truth_event_id, signal_id, event_number, driver_sample,
                    onset_sample_gt, peak_sample_gt, amplitude_gt_us
                ) VALUES (1, 1, 1, 10, 10, 20, 0.5)
                """
            )
            tool_id = connection.execute(
                "SELECT tool_id FROM eda_tool WHERE tool_code = 'NEUROKIT2'"
            ).fetchone()[0]
            config_id = connection.execute(
                """
                INSERT INTO tool_configuration (
                    tool_id, configuration_name, tool_version, algorithm,
                    sampling_rate_hz, peak_field, amplitude_field,
                    parameters_json, environment_json
                ) VALUES (?, 'default-test', 'test', 'neurokit', 32,
                          'SCR_Peaks', 'SCR_Amplitude',
                          '{"amplitude_min": 0.1}', '{"python": "test"}')
                """,
                (tool_id,),
            ).lastrowid
            execution_id = connection.execute(
                """
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, started_at, finished_at,
                    execution_time_ms, status
                ) VALUES (1, ?, '2026-09-04T12:01:00',
                          '2026-09-04T12:01:01', 10, 'COMPLETED')
                """,
                (config_id,),
            ).lastrowid
            matched_event_id = connection.execute(
                """
                INSERT INTO detected_scr_event (
                    execution_id, event_number, peak_sample, amplitude_us
                ) VALUES (?, 1, 21, 0.6)
                """,
                (execution_id,),
            ).lastrowid
            connection.execute(
                """
                INSERT INTO detected_scr_event (
                    execution_id, event_number, peak_sample, amplitude_us
                ) VALUES (?, 2, 50, 0.3)
                """,
                (execution_id,),
            )
            evaluation_config_id = connection.execute(
                """
                INSERT INTO evaluation_configuration (
                    name, peak_tolerance_s, matching_strategy
                ) VALUES ('test-500-ms', 0.5, 'MINIMA_DISTANZA_UNO_A_UNO')
                """
            ).lastrowid
            evaluation_id = connection.execute(
                """
                INSERT INTO execution_evaluation (
                    execution_id, evaluation_configuration_id
                ) VALUES (?, ?)
                """,
                (execution_id, evaluation_config_id),
            ).lastrowid
            connection.execute(
                """
                INSERT INTO event_match (
                    evaluation_id, ground_truth_event_id, detected_event_id
                ) VALUES (?, 1, ?)
                """,
                (evaluation_id, matched_event_id),
            )
        return execution_id, evaluation_id, matched_event_id

    def test_initialization_is_idempotent_and_registers_two_tools(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_tool_database(self.database_path)

        with contextlib.closing(self.connect()) as connection, connection:
            tools = connection.execute(
                "SELECT tool_code FROM eda_tool ORDER BY tool_code"
            ).fetchall()
            base_tables = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name IN (
                    'edart_configuration', 'generation',
                    'eda_signal', 'ground_truth_scr_event'
                )
                """
            ).fetchall()
        self.assertEqual(tools, [("LEDALAB",), ("NEUROKIT2",)])
        self.assertEqual(len(base_tables), 4)

    def test_tool_events_contain_peak_and_amplitude_but_not_onset(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(detected_scr_event)")
            }
        self.assertIn("peak_sample", columns)
        self.assertIn("amplitude_us", columns)
        self.assertFalse(any("onset" in column.lower() for column in columns))

    def test_tool_configuration_does_not_duplicate_amplitude_definition(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(tool_configuration)"
                )
            }
        self.assertIn("amplitude_field", columns)
        self.assertNotIn("definizione_ampiezza", columns)

    def test_views_derive_detection_and_error_metrics(self) -> None:
        self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            event_comparison = connection.execute(
                """
                SELECT peak_error_samples, peak_error_s,
                       amplitude_error_us
                FROM event_comparison_view
                """
            ).fetchone()
            metrics = connection.execute(
                """
                SELECT tool_configuration_id,
                       ground_truth_event_count, detected_event_count, true_positives,
                       false_positives, false_negatives, precision, recall,
                       f1_score, peak_bias_s, peak_mae_s, peak_rmse_s,
                       amplitude_mae_us
                FROM evaluation_metrics_view
                """
            ).fetchone()

        self.assertEqual(event_comparison[0], 1)
        self.assertAlmostEqual(event_comparison[1], 1 / 32)
        self.assertAlmostEqual(event_comparison[2], 0.1)
        self.assertEqual(metrics[0], 1)
        self.assertEqual(metrics[1:6], (1, 2, 1, 1, 0))
        self.assertAlmostEqual(metrics[6], 0.5)
        self.assertAlmostEqual(metrics[7], 1.0)
        self.assertAlmostEqual(metrics[8], 2 / 3)
        self.assertAlmostEqual(metrics[9], 1 / 32)
        self.assertAlmostEqual(metrics[10], 1 / 32)
        self.assertAlmostEqual(metrics[11], 1 / 32)
        self.assertAlmostEqual(metrics[12], 0.1)

    def test_constraints_reject_out_of_range_peak_and_distant_match(self) -> None:
        execution_id, evaluation_id, _ = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO detected_scr_event (
                        execution_id, event_number,
                        peak_sample, amplitude_us
                    ) VALUES (?, 3, 100, 0.2)
                    """,
                    (execution_id,),
                )

            distant_event_id = connection.execute(
                """
                SELECT detected_event_id
                FROM detected_scr_event
                WHERE execution_id = ? AND peak_sample = 50
                """,
                (execution_id,),
            ).fetchone()[0]
            connection.execute("DELETE FROM event_match")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO event_match (
                        evaluation_id, ground_truth_event_id, detected_event_id
                    ) VALUES (?, 1, ?)
                    """,
                    (evaluation_id, distant_event_id),
                )

    def test_read_only_validator_accepts_coherent_results(self) -> None:
        self.insert_example()
        result = validate_tool_database(self.database_path)
        self.assertEqual(result["tool"], 2)
        self.assertEqual(result["eventi_tool"], 2)
        self.assertEqual(result["abbinamenti"], 1)

    def test_timing_refresh_preserves_events_and_matches(self) -> None:
        execution_id, evaluation_id, match_id = self.insert_example()
        result_path = Path(self.temporary_directory.name) / "new_result.json"
        refresh_completed_timing(
            self.database_path,
            execution_id,
            "2026-09-28T12:00:00+00:00",
            12.5,
            result_path,
            [(1, 21, 21 / 32, 0.6), (2, 50, 50 / 32, 0.3)],
        )
        with contextlib.closing(self.connect()) as connection:
            time_ms = connection.execute(
                "SELECT execution_time_ms FROM tool_execution "
                "WHERE execution_id = ?", (execution_id,)
            ).fetchone()[0]
            events = connection.execute(
                "SELECT COUNT(*) FROM detected_scr_event "
                "WHERE execution_id = ?", (execution_id,)
            ).fetchone()[0]
            matches = connection.execute(
                "SELECT match_id FROM event_match "
                "WHERE evaluation_id = ?", (evaluation_id,)
            ).fetchall()
        self.assertEqual(time_ms, 12.5)
        self.assertEqual(events, 2)
        self.assertEqual(matches, [(match_id,)])

    def test_timing_refresh_rejects_changed_detections(self) -> None:
        execution_id, _, _ = self.insert_example()
        with self.assertRaisesRegex(ValueError, "sono cambiati"):
            refresh_completed_timing(
                self.database_path,
                execution_id,
                "2026-09-28T12:00:00+00:00",
                12.5,
                Path(self.temporary_directory.name) / "new_result.json",
                [(1, 22, 22 / 32, 0.6), (2, 50, 50 / 32, 0.3)],
            )
        with contextlib.closing(self.connect()) as connection:
            time_ms = connection.execute(
                "SELECT execution_time_ms FROM tool_execution "
                "WHERE execution_id = ?", (execution_id,)
            ).fetchone()[0]
        self.assertEqual(time_ms, 10)

    def test_benchmark_refreshes_completed_ledalab_execution(self) -> None:
        execution_id, evaluation_id, match_id = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            ledalab_id = connection.execute(
                "SELECT tool_id FROM eda_tool WHERE tool_code = 'LEDALAB'"
            ).fetchone()[0]
            connection.execute(
                "UPDATE tool_configuration SET tool_id = ? WHERE tool_configuration_id = "
                "(SELECT tool_configuration_id FROM tool_execution "
                "WHERE execution_id = ?)",
                (ledalab_id, execution_id),
            )

        def fake_runner(database_path, signal_id, output_directory,
                        configuration, ledalab_directory, matlab_executable):
            output_directory.mkdir(parents=True)
            result_path = output_directory / "result.json"
            result_path.write_text("{}", encoding="utf-8")
            return (
                result_path,
                [(1, 21, 21 / 32, 0.6), (2, 50, 50 / 32, 0.3)],
                "test",
                12.5,
            )

        with patch.dict(TOOL_RUNNERS, {"LEDALAB": fake_runner}):
            with contextlib.redirect_stdout(io.StringIO()):
                failed_count = run_benchmark(
                    self.database_path,
                    ("LEDALAB",),
                    Path(self.temporary_directory.name) / "outputs",
                    signal_id=1,
                    refresh_ledalab_timing=True,
                )

        with contextlib.closing(self.connect()) as connection:
            execution = connection.execute(
                "SELECT execution_time_ms, output_path FROM "
                "tool_execution WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
            matches = connection.execute(
                "SELECT match_id FROM event_match "
                "WHERE evaluation_id = ?", (evaluation_id,)
            ).fetchall()
        self.assertEqual(failed_count, 0)
        self.assertEqual(execution[0], 12.5)
        self.assertTrue(Path(execution[1]).is_file())
        self.assertEqual(matches, [(match_id,)])

    def test_benchmark_rejects_sampling_rate_mismatch_before_running(self) -> None:
        execution_id, evaluation_id, match_id = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                """
                UPDATE tool_configuration
                SET sampling_rate_hz = 64
                WHERE tool_configuration_id = (
                    SELECT tool_configuration_id FROM tool_execution
                    WHERE execution_id = ?
                )
                """,
                (execution_id,),
            )

        with self.assertRaisesRegex(
            ValueError,
            r"segnale 1: configurazione tool 64 Hz, scenario 32 Hz",
        ):
            run_benchmark(
                self.database_path,
                ("NEUROKIT2",),
                Path(self.temporary_directory.name) / "outputs",
                signal_id=1,
            )

        with contextlib.closing(self.connect()) as connection:
            execution = connection.execute(
                "SELECT status, execution_time_ms FROM tool_execution "
                "WHERE execution_id = ?", (execution_id,)
            ).fetchone()
            matches = connection.execute(
                "SELECT match_id FROM event_match "
                "WHERE evaluation_id = ?", (evaluation_id,)
            ).fetchall()
        self.assertEqual(execution, ("COMPLETED", 10))
        self.assertEqual(matches, [(match_id,)])

    def test_benchmark_skips_completed_execution_without_running(self) -> None:
        self.insert_example()

        def unexpected_runner(*args):
            self.fail("Un'esecuzione completata non deve essere rilanciata.")

        with patch.dict(TOOL_RUNNERS, {"NEUROKIT2": unexpected_runner}):
            with contextlib.redirect_stdout(io.StringIO()):
                failed_count = run_benchmark(
                    self.database_path, ("NEUROKIT2",),
                    Path(self.temporary_directory.name) / "outputs",
                )
        self.assertEqual(failed_count, 0)

    def prepare_failed_execution(self) -> int:
        execution_id, _, _ = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM execution_evaluation")
            connection.execute(
                "UPDATE tool_execution SET status = 'FAILED', "
                "error_message = 'Errore precedente' WHERE execution_id = ?",
                (execution_id,),
            )
        return execution_id

    def test_benchmark_retries_failed_execution_with_results_in_memory(self) -> None:
        execution_id = self.prepare_failed_execution()

        def runner(database_path, signal_id, output_directory, *args):
            output_directory.mkdir(parents=True)
            result_path = output_directory / "result.json"
            result_path.write_text("Questo file non deve essere riletto.", encoding="utf-8")
            return PipelineResult(result_path, [(1, 21, 21 / 32, 0.6)], "test", 12.5)

        with patch.dict(TOOL_RUNNERS, {"NEUROKIT2": runner}):
            with contextlib.redirect_stdout(io.StringIO()):
                failed_count = run_benchmark(
                    self.database_path, ("NEUROKIT2",),
                    Path(self.temporary_directory.name) / "outputs",
                )
        with contextlib.closing(self.connect()) as connection:
            execution = connection.execute(
                "SELECT status, execution_time_ms, error_message "
                "FROM tool_execution WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            peaks = connection.execute(
                "SELECT peak_sample FROM detected_scr_event WHERE execution_id = ?",
                (execution_id,),
            ).fetchall()
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(failed_count, 0)
        self.assertEqual(execution, ("COMPLETED", 12.5, None))
        self.assertEqual(peaks, [(21,)])

    def test_benchmark_records_runner_failure_without_old_events(self) -> None:
        execution_id = self.prepare_failed_execution()

        def failing_runner(*args):
            raise RuntimeError("Errore simulato")

        with patch.dict(TOOL_RUNNERS, {"NEUROKIT2": failing_runner}):
            with contextlib.redirect_stdout(io.StringIO()):
                failed_count = run_benchmark(
                    self.database_path, ("NEUROKIT2",),
                    Path(self.temporary_directory.name) / "outputs",
                )
        with contextlib.closing(self.connect()) as connection:
            execution = connection.execute(
                "SELECT status, execution_time_ms, error_message "
                "FROM tool_execution WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            count = connection.execute("SELECT COUNT(*) FROM detected_scr_event").fetchone()[0]
        self.assertEqual(failed_count, 1)
        self.assertEqual(execution, ("FAILED", None, "RuntimeError: Errore simulato"))
        self.assertEqual(count, 0)

    def test_failed_timing_refresh_preserves_completed_evaluation(self) -> None:
        execution_id, evaluation_id, match_id = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                "UPDATE tool_configuration SET tool_id = "
                "(SELECT tool_id FROM eda_tool WHERE tool_code = 'LEDALAB')",
            )

        def failing_runner(*args):
            raise RuntimeError("Errore simulato")

        with patch.dict(TOOL_RUNNERS, {"LEDALAB": failing_runner}):
            with contextlib.redirect_stdout(io.StringIO()):
                failed_count = run_benchmark(
                    self.database_path, ("LEDALAB",),
                    Path(self.temporary_directory.name) / "outputs",
                    refresh_ledalab_timing=True,
                )
        with contextlib.closing(self.connect()) as connection:
            execution = connection.execute(
                "SELECT status, execution_time_ms FROM tool_execution "
                "WHERE execution_id = ?", (execution_id,),
            ).fetchone()
            matches = connection.execute(
                "SELECT match_id FROM event_match WHERE evaluation_id = ?",
                (evaluation_id,),
            ).fetchall()
            count = connection.execute("SELECT COUNT(*) FROM detected_scr_event").fetchone()[0]
        self.assertEqual(failed_count, 1)
        self.assertEqual(execution, ("COMPLETED", 10))
        self.assertEqual(matches, [(match_id,)])
        self.assertEqual(count, 2)


if __name__ == "__main__":
    unittest.main()
