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
                "INSERT INTO configurazione_edart (id_config_edart, codice_scenario, "
                "descrizione, numero_segnali_previsti, lambda_scr_s, durata_s, "
                "frequenza_campionamento_hz) VALUES (1, 'TEST', 'Test', 2, 10, 2, 32)"
            )
            for signal_id in (1, 2):
                connection.execute(
                    "INSERT INTO generazione (id_generazione, id_config_edart, "
                    "indice_generazione, seed, data_generazione, stato) "
                    "VALUES (?, 1, ?, ?, '2026-10-11', 'COMPLETATA')",
                    (signal_id, signal_id, signal_id),
                )
                connection.execute(
                    "INSERT INTO segnale_eda (id_segnale, id_generazione, "
                    "numero_campioni, formato_dati, percorso_file) "
                    "VALUES (?, ?, 64, 'NPZ', ?)",
                    (signal_id, signal_id, f"signals/{signal_id}.npz"),
                )
                connection.execute(
                    "INSERT INTO evento_scr_gt (id_segnale, numero_evento, "
                    "driver_sample, onset_sample_gt, peak_sample_gt, amplitude_gt_us) "
                    "VALUES (?, 1, 10, 10, 20, 0.5)", (signal_id,),
                )
                np.savez_compressed(
                    self.directory / "signals" / f"{signal_id}.npz",
                    observed_eda=np.ones(64), phasic_gt=np.zeros(64),
                )
            for algorithm in ("TTP", "CDA"):
                connection.execute(
                    "INSERT INTO configurazione_tool (id_tool, nome_configurazione, "
                    "versione_tool, algoritmo, frequenza_campionamento_hz, "
                    "campo_picco, campo_ampiezza, parametri_json) "
                    "VALUES ((SELECT id_tool FROM tool_eda WHERE codice_tool='LEDALAB'), "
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
                    writer.writerow([signal_id, "FALLITA", "", "", "Errore simulato"])
                    continue
                peak = 22 if signal_id in self.changed_signals else 20
                Path(row["outputfile"]).write_text(
                    f"peak_sample,peak_time_s,amplitude_us\n{peak},{peak / 32},0.5\n",
                    encoding="utf-8",
                )
                writer.writerow([signal_id, "COMPLETATA", "V3.4.9", 10 + signal_id, ""])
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
                "SELECT id_segnale, tempo_esecuzione_ms, stato FROM esecuzione_tool "
                "ORDER BY id_config_tool, id_segnale"
            ).fetchall(), [(1, 11, "COMPLETATA"), (2, 12, "COMPLETATA")] * 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM evento_scr_tool").fetchone()[0], 4)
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
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM evento_scr_tool").fetchone()[0], 2)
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
                "SELECT stato, COUNT(*) FROM esecuzione_tool GROUP BY stato ORDER BY stato"
            ).fetchall(), [("COMPLETATA", 2), ("FALLITA", 2)])

    def test_process_failure_marks_all_pending_executions_failed(self):
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=RuntimeError("MATLAB non disponibile"),
        ):
            self.assertEqual(self.run_benchmark("TTP"), 2)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT stato, tempo_esecuzione_ms FROM esecuzione_tool"
            ).fetchall(), [("FALLITA", None)] * 2)

    def test_refresh_preserves_matches_and_rejects_changed_events(self):
        with patch(
            "eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch",
            side_effect=self.fake_matlab,
        ):
            self.run_benchmark("TTP")
            with contextlib.redirect_stdout(io.StringIO()):
                run_matching_evaluation(self.database_path)
            with contextlib.closing(self.connect()) as connection, connection:
                matches_before = connection.execute("SELECT * FROM abbinamento_evento").fetchall()
                connection.execute("UPDATE esecuzione_tool SET tempo_esecuzione_ms = 100")
            self.changed_signals = {1}
            failed_count = self.run_benchmark("TTP", refresh=True)
        self.assertEqual(failed_count, 1)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT id_segnale, tempo_esecuzione_ms, stato FROM esecuzione_tool ORDER BY id_segnale"
            ).fetchall(), [(1, 100, "COMPLETATA"), (2, 12, "COMPLETATA")])
            self.assertEqual(connection.execute("SELECT * FROM abbinamento_evento").fetchall(), matches_before)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_sampling_rate_mismatch_prevents_any_batch_or_execution(self):
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE configurazione_tool SET frequenza_campionamento_hz = 64")
        with patch("eda_benchmark.pipelines.ledalab.database_batch.run_ledalab_batch") as matlab:
            with self.assertRaisesRegex(ValueError, "Frequenza di campionamento incoerente"):
                self.run_benchmark("TTP")
            matlab.assert_not_called()
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM esecuzione_tool").fetchone()[0], 0)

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
