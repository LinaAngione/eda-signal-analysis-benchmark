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
                INSERT INTO configurazione_edart (
                    id_config_edart, codice_scenario, descrizione,
                    numero_segnali_previsti, lambda_scr_s, durata_s,
                    frequenza_campionamento_hz
                ) VALUES (1, 'TEST', 'Scenario di test', 1, 10, 120, 32)
                """
            )
            connection.execute(
                """
                INSERT INTO generazione (
                    id_generazione, id_config_edart, indice_generazione, seed,
                    data_generazione, numero_scr_effettivo,
                    numero_artefatti_effettivo, stato
                ) VALUES (1, 1, 1, 1234, '2026-09-04T12:00:00', 1, 0,
                          'COMPLETATA')
                """
            )
            connection.execute(
                """
                INSERT INTO segnale_eda (
                    id_segnale, id_generazione, numero_campioni,
                    formato_dati, percorso_file
                ) VALUES (1, 1, 100, 'NPZ', 'signals/test.npz')
                """
            )
            connection.execute(
                """
                INSERT INTO evento_scr_gt (
                    id_evento_gt, id_segnale, numero_evento, driver_sample,
                    onset_sample_gt, peak_sample_gt, amplitude_gt_us
                ) VALUES (1, 1, 1, 10, 10, 20, 0.5)
                """
            )
            tool_id = connection.execute(
                "SELECT id_tool FROM tool_eda WHERE codice_tool = 'NEUROKIT2'"
            ).fetchone()[0]
            config_id = connection.execute(
                """
                INSERT INTO configurazione_tool (
                    id_tool, nome_configurazione, versione_tool, algoritmo,
                    frequenza_campionamento_hz, campo_picco, campo_ampiezza,
                    parametri_json, ambiente_json
                ) VALUES (?, 'default-test', 'test', 'neurokit', 32,
                          'SCR_Peaks', 'SCR_Amplitude',
                          '{"amplitude_min": 0.1}', '{"python": "test"}')
                """,
                (tool_id,),
            ).lastrowid
            execution_id = connection.execute(
                """
                INSERT INTO esecuzione_tool (
                    id_segnale, id_config_tool, data_inizio, data_fine,
                    tempo_esecuzione_ms, stato
                ) VALUES (1, ?, '2026-09-04T12:01:00',
                          '2026-09-04T12:01:01', 10, 'COMPLETATA')
                """,
                (config_id,),
            ).lastrowid
            matched_event_id = connection.execute(
                """
                INSERT INTO evento_scr_tool (
                    id_esecuzione_tool, numero_evento, peak_sample, amplitude_us
                ) VALUES (?, 1, 21, 0.6)
                """,
                (execution_id,),
            ).lastrowid
            connection.execute(
                """
                INSERT INTO evento_scr_tool (
                    id_esecuzione_tool, numero_evento, peak_sample, amplitude_us
                ) VALUES (?, 2, 50, 0.3)
                """,
                (execution_id,),
            )
            evaluation_config_id = connection.execute(
                """
                INSERT INTO configurazione_valutazione (
                    nome, tolleranza_picco_s, strategia_matching
                ) VALUES ('test-500-ms', 0.5, 'MINIMA_DISTANZA_UNO_A_UNO')
                """
            ).lastrowid
            evaluation_id = connection.execute(
                """
                INSERT INTO valutazione_esecuzione (
                    id_esecuzione_tool, id_config_valutazione
                ) VALUES (?, ?)
                """,
                (execution_id, evaluation_config_id),
            ).lastrowid
            connection.execute(
                """
                INSERT INTO abbinamento_evento (
                    id_valutazione, id_evento_gt, id_evento_tool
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
                "SELECT codice_tool FROM tool_eda ORDER BY codice_tool"
            ).fetchall()
            base_tables = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name IN (
                    'configurazione_edart', 'generazione',
                    'segnale_eda', 'evento_scr_gt'
                )
                """
            ).fetchall()
        self.assertEqual(tools, [("LEDALAB",), ("NEUROKIT2",)])
        self.assertEqual(len(base_tables), 4)

    def test_tool_events_contain_peak_and_amplitude_but_not_onset(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(evento_scr_tool)")
            }
        self.assertIn("peak_sample", columns)
        self.assertIn("amplitude_us", columns)
        self.assertFalse(any("onset" in column.lower() for column in columns))

    def test_tool_configuration_does_not_duplicate_amplitude_definition(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(configurazione_tool)"
                )
            }
        self.assertIn("campo_ampiezza", columns)
        self.assertNotIn("definizione_ampiezza", columns)

    def test_views_derive_detection_and_error_metrics(self) -> None:
        self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            event_comparison = connection.execute(
                """
                SELECT errore_picco_campioni, errore_picco_s,
                       errore_ampiezza_us
                FROM vista_confronto_eventi
                """
            ).fetchone()
            metrics = connection.execute(
                """
                SELECT id_config_tool,
                       numero_eventi_gt, numero_eventi_tool, veri_positivi,
                       falsi_positivi, falsi_negativi, precisione, richiamo,
                       f1_score, bias_picco_s, mae_picco_s, rmse_picco_s,
                       mae_ampiezza_us
                FROM vista_metriche_valutazione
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
                    INSERT INTO evento_scr_tool (
                        id_esecuzione_tool, numero_evento,
                        peak_sample, amplitude_us
                    ) VALUES (?, 3, 100, 0.2)
                    """,
                    (execution_id,),
                )

            distant_event_id = connection.execute(
                """
                SELECT id_evento_tool
                FROM evento_scr_tool
                WHERE id_esecuzione_tool = ? AND peak_sample = 50
                """,
                (execution_id,),
            ).fetchone()[0]
            connection.execute("DELETE FROM abbinamento_evento")
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """
                    INSERT INTO abbinamento_evento (
                        id_valutazione, id_evento_gt, id_evento_tool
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
                "SELECT tempo_esecuzione_ms FROM esecuzione_tool "
                "WHERE id_esecuzione_tool = ?", (execution_id,)
            ).fetchone()[0]
            events = connection.execute(
                "SELECT COUNT(*) FROM evento_scr_tool "
                "WHERE id_esecuzione_tool = ?", (execution_id,)
            ).fetchone()[0]
            matches = connection.execute(
                "SELECT id_abbinamento FROM abbinamento_evento "
                "WHERE id_valutazione = ?", (evaluation_id,)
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
                "SELECT tempo_esecuzione_ms FROM esecuzione_tool "
                "WHERE id_esecuzione_tool = ?", (execution_id,)
            ).fetchone()[0]
        self.assertEqual(time_ms, 10)

    def test_benchmark_refreshes_completed_ledalab_execution(self) -> None:
        execution_id, evaluation_id, match_id = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            ledalab_id = connection.execute(
                "SELECT id_tool FROM tool_eda WHERE codice_tool = 'LEDALAB'"
            ).fetchone()[0]
            connection.execute(
                "UPDATE configurazione_tool SET id_tool = ? WHERE id_config_tool = "
                "(SELECT id_config_tool FROM esecuzione_tool "
                "WHERE id_esecuzione_tool = ?)",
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
                "SELECT tempo_esecuzione_ms, percorso_output FROM "
                "esecuzione_tool WHERE id_esecuzione_tool = ?",
                (execution_id,),
            ).fetchone()
            matches = connection.execute(
                "SELECT id_abbinamento FROM abbinamento_evento "
                "WHERE id_valutazione = ?", (evaluation_id,)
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
                UPDATE configurazione_tool
                SET frequenza_campionamento_hz = 64
                WHERE id_config_tool = (
                    SELECT id_config_tool FROM esecuzione_tool
                    WHERE id_esecuzione_tool = ?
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
                "SELECT stato, tempo_esecuzione_ms FROM esecuzione_tool "
                "WHERE id_esecuzione_tool = ?", (execution_id,)
            ).fetchone()
            matches = connection.execute(
                "SELECT id_abbinamento FROM abbinamento_evento "
                "WHERE id_valutazione = ?", (evaluation_id,)
            ).fetchall()
        self.assertEqual(execution, ("COMPLETATA", 10))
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
            connection.execute("DELETE FROM valutazione_esecuzione")
            connection.execute(
                "UPDATE esecuzione_tool SET stato = 'FALLITA', "
                "messaggio_errore = 'Errore precedente' WHERE id_esecuzione_tool = ?",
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
                "SELECT stato, tempo_esecuzione_ms, messaggio_errore "
                "FROM esecuzione_tool WHERE id_esecuzione_tool = ?", (execution_id,),
            ).fetchone()
            peaks = connection.execute(
                "SELECT peak_sample FROM evento_scr_tool WHERE id_esecuzione_tool = ?",
                (execution_id,),
            ).fetchall()
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(failed_count, 0)
        self.assertEqual(execution, ("COMPLETATA", 12.5, None))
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
                "SELECT stato, tempo_esecuzione_ms, messaggio_errore "
                "FROM esecuzione_tool WHERE id_esecuzione_tool = ?", (execution_id,),
            ).fetchone()
            count = connection.execute("SELECT COUNT(*) FROM evento_scr_tool").fetchone()[0]
        self.assertEqual(failed_count, 1)
        self.assertEqual(execution, ("FALLITA", None, "RuntimeError: Errore simulato"))
        self.assertEqual(count, 0)

    def test_failed_timing_refresh_preserves_completed_evaluation(self) -> None:
        execution_id, evaluation_id, match_id = self.insert_example()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                "UPDATE configurazione_tool SET id_tool = "
                "(SELECT id_tool FROM tool_eda WHERE codice_tool = 'LEDALAB')",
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
                "SELECT stato, tempo_esecuzione_ms FROM esecuzione_tool "
                "WHERE id_esecuzione_tool = ?", (execution_id,),
            ).fetchone()
            matches = connection.execute(
                "SELECT id_abbinamento FROM abbinamento_evento WHERE id_valutazione = ?",
                (evaluation_id,),
            ).fetchall()
            count = connection.execute("SELECT COUNT(*) FROM evento_scr_tool").fetchone()[0]
        self.assertEqual(failed_count, 1)
        self.assertEqual(execution, ("COMPLETATA", 10))
        self.assertEqual(matches, [(match_id,)])
        self.assertEqual(count, 2)


if __name__ == "__main__":
    unittest.main()
