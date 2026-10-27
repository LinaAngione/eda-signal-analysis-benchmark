"""Test del benchmark Ledalab su piu' segnali con un database temporaneo."""

import contextlib
import argparse
import csv
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.data_management.dataset.init_database import initialize_database
from eda_benchmark.data_management.benchmark.init_tool_database import initialize_tool_database
from eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation import run_matching_evaluation
from eda_benchmark.pipelines.common_tool.run_tool_benchmark import run_benchmark
from eda_benchmark.pipelines.common_tool import run_tool_benchmark as benchmark_module
from eda_benchmark.pipelines.ledalab.database_batch import _read_batch_summary


class LedalabDatabaseBatchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary_directory.name)
        self.database_path = self.directory / "eda.sqlite3"
        self.output_root = self.directory / "outputs"
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(self.database_path)
            initialize_tool_database(self.database_path)
        (self.directory / "signals").mkdir()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                "INSERT INTO edart_configuration (edart_configuration_id, scenario_code, "
                "description, planned_signal_count, lambda_scr_s, duration_s, "
                "sampling_rate_hz) VALUES (1, 'TEST', 'Test', 2, 10, 2, 32)"
            )
            for signal_id in (1, 2):
                connection.execute(
                    "INSERT INTO generation (generation_id, edart_configuration_id, "
                    "generation_index, seed, generated_at, status) "
                    "VALUES (?, 1, ?, ?, '2026-10-11', 'COMPLETED')",
                    (signal_id, signal_id, signal_id),
                )
                connection.execute(
                    "INSERT INTO eda_signal (signal_id, generation_id, "
                    "sample_count, data_format, file_path) "
                    "VALUES (?, ?, 64, 'NPZ', ?)",
                    (signal_id, signal_id, f"signals/{signal_id}.npz"),
                )
                connection.execute(
                    "INSERT INTO ground_truth_scr_event (signal_id, event_number, "
                    "driver_sample, onset_sample_gt, peak_sample_gt, amplitude_gt_us) "
                    "VALUES (?, 1, 10, 10, 20, 0.5)", (signal_id,),
                )
                np.savez_compressed(
                    self.directory / "signals" / f"{signal_id}.npz",
                    observed_eda=np.ones(64), phasic_gt=np.zeros(64),
                )
            for algorithm in ("TTP", "CDA"):
                connection.execute(
                    "INSERT INTO tool_configuration (tool_id, configuration_name, "
                    "tool_version, algorithm, sampling_rate_hz, "
                    "peak_field, amplitude_field, parameters_json) "
                    "VALUES ((SELECT tool_id FROM eda_tool WHERE tool_code='LEDALAB'), "
                    "?, 'V3.4.9', ?, 32, 'peak', 'amp', ?)",
                    (algorithm, algorithm, json.dumps({
                        "analysis_method": "none" if algorithm == "TTP" else "CDA",
                        "amplitude_min_us": 0.01, "optimize_initial_values": 2,
                    })),
                )
        self.calls = []
        self.failed_signals = set()
        self.changed_signals = set()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def connect(self):
        connection = sqlite3.connect(self.database_path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def test_reads_historical_and_english_matlab_summary_statuses(self):
        summary = self.directory / "summary.csv"
        summary.write_text(
            "signal_id,status,ledalab_version,processing_ms,error_message\n"
            "1,COMPLETATA,V3.4.9,10,\n"
            "2,COMPLETED,V3.4.9,11,\n"
            "3,FALLITA,,,Errore precedente\n"
            "4,FAILED,,,Current error\n", encoding="utf-8",
        )
        rows = _read_batch_summary(summary)
        self.assertEqual([rows[i][0] for i in range(1, 5)],
                         ["COMPLETED", "COMPLETED", "FAILED", "FAILED"])
        self.assertEqual(summary.read_text(encoding="utf-8").count("COMPLETATA"), 1)

    def fake_matlab(self, manifest, summary, _, __, threshold, algorithm, optimization):
        with manifest.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.calls.append((algorithm, [int(row["signalid"]) for row in rows]))
        with summary.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow([
                "signal_id", "status", "ledalab_version", "processing_ms", "error_message",
            ])
            for row in rows:
                signal_id = int(row["signalid"])
                if signal_id in self.failed_signals:
                    writer.writerow([signal_id, "FAILED", "", "", "Errore simulato"])
                    continue
                peak = 22 if signal_id in self.changed_signals else 20
                Path(row["outputfile"]).write_text(
                    f"peak_sample,peak_time_s,amplitude_us\n{peak},{peak / 32},0.5\n",
                    encoding="utf-8",
                )
                writer.writerow([signal_id, "COMPLETED", "V3.4.9", 10 + signal_id, ""])
        return "Log del lotto"

    def run_benchmark(self, algorithm=None, refresh=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return run_benchmark(
                self.database_path, ("LEDALAB",), self.output_root,
                ledalab_algorithm=algorithm, refresh_ledalab_timing=refresh,
            )

    def test_runs_one_batch_per_algorithm_and_saves_each_signal(self):
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=self.fake_matlab,
        ):
            failed_count = self.run_benchmark()
        self.assertEqual(self.calls, [("TTP", [1, 2]), ("CDA", [1, 2])])
        self.assertEqual(failed_count, 0)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(connection.execute(
                "SELECT signal_id, execution_time_ms, status FROM tool_execution "
                "ORDER BY tool_configuration_id, signal_id"
            ).fetchall(), [(1, 11, "COMPLETED"), (2, 12, "COMPLETED")] * 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM detected_scr_event").fetchone()[0], 4)
        for algorithm in ("TTP", "CDA"):
            result = json.loads((
                self.output_root / "ledalab" / "database" / algorithm / "signal_0001" / "result.json"
            ).read_text(encoding="utf-8"))
            pipeline = result["tool"]["pipeline"]
            self.assertEqual(pipeline["algorithm"], algorithm)
            self.assertEqual(pipeline["timing_scope"], "signal_processing_only")
            self.assertEqual("optimize_initial_values" in pipeline, algorithm == "CDA")
            self.assertEqual(result["tool"]["execution_time_ms"], 11)

    def test_selects_ttp_and_skips_completed_signals_without_starting_matlab(self):
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=self.fake_matlab,
        ) as matlab:
            self.assertEqual(self.run_benchmark("TTP"), 0)
            matlab.reset_mock()
            self.assertEqual(self.run_benchmark("TTP"), 0)
            matlab.assert_not_called()
        self.assertEqual(self.calls, [("TTP", [1, 2])])

    def test_keeps_successful_results_and_retries_only_failed_signal(self):
        self.failed_signals = {1}
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=self.fake_matlab,
        ):
            failed_count = self.run_benchmark("CDA")
            self.assertEqual(failed_count, 1)
            self.failed_signals.clear()
            failed_count = self.run_benchmark("CDA")
            self.assertEqual(failed_count, 0)
        self.assertEqual(self.calls, [("CDA", [1, 2]), ("CDA", [1])])
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM detected_scr_event").fetchone()[0], 2)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_benchmark_counts_failures_across_ttp_and_cda(self):
        self.failed_signals = {1}
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=self.fake_matlab,
        ):
            self.assertEqual(self.run_benchmark(), 2)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT status, COUNT(*) FROM tool_execution GROUP BY status ORDER BY status"
            ).fetchall(), [("COMPLETED", 2), ("FAILED", 2)])

    def test_process_failure_marks_all_pending_executions_failed(self):
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=RuntimeError("MATLAB non disponibile"),
        ):
            self.assertEqual(self.run_benchmark("TTP"), 2)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT status, execution_time_ms FROM tool_execution"
            ).fetchall(), [("FAILED", None)] * 2)

    def test_refresh_preserves_matches_and_rejects_changed_events(self):
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=self.fake_matlab,
        ):
            self.run_benchmark("TTP")
            with contextlib.redirect_stdout(io.StringIO()):
                run_matching_evaluation(self.database_path)
            with contextlib.closing(self.connect()) as connection, connection:
                matches_before = connection.execute("SELECT * FROM event_match").fetchall()
                connection.execute("UPDATE tool_execution SET execution_time_ms = 100")
            self.changed_signals = {1}
            failed_count = self.run_benchmark("TTP", refresh=True)
        self.assertEqual(failed_count, 1)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT signal_id, execution_time_ms, status FROM tool_execution ORDER BY signal_id"
            ).fetchall(), [(1, 100, "COMPLETED"), (2, 12, "COMPLETED")])
            self.assertEqual(connection.execute("SELECT * FROM event_match").fetchall(), matches_before)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_sampling_rate_mismatch_prevents_any_batch_or_execution(self):
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE tool_configuration SET sampling_rate_hz = 64")
        with patch("eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch") as matlab:
            with self.assertRaisesRegex(ValueError, "Frequenza di campionamento incoerente"):
                self.run_benchmark("TTP")
            matlab.assert_not_called()
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM tool_execution").fetchone()[0], 0)

    def test_cli_reports_failure_count_and_exits_with_error_only_on_failures(self):
        arguments = argparse.Namespace(
            database=self.database_path, tool="ledalab", output_root=self.output_root,
            ledalab_directory=self.directory, matlab="matlab", signal_id=None,
            refresh_ledalab_timing=False, ledalab_algorithm="TTP",
        )
        for failed_count in (0, 2):
            with self.subTest(failed_count=failed_count):
                output = io.StringIO()
                with patch.object(benchmark_module, "parse_arguments", return_value=arguments), patch.object(
                    benchmark_module, "run_benchmark", return_value=failed_count,
                ), contextlib.redirect_stdout(output):
                    if failed_count:
                        with self.assertRaises(SystemExit) as caught:
                            benchmark_module.main()
                        self.assertEqual(caught.exception.code, 1)
                    else:
                        benchmark_module.main()
                self.assertEqual(output.getvalue(), f"Esecuzioni fallite: {failed_count}.\n")


if __name__ == "__main__":
    unittest.main()
