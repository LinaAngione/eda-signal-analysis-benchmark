"""Test dello schema SQLite dedicato ai tool EDA."""

from __future__ import annotations

import contextlib
import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIRECTORY = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.database.main.init_tool_database import (  # noqa: E402
    initialize_tool_database,
)
from eda_benchmark.database.main.validate_tool_database import (  # noqa: E402
    validate_tool_database,
)
from eda_benchmark.database.prototype.init_database import (  # noqa: E402
    initialize_database,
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
                SELECT numero_eventi_gt, numero_eventi_tool, veri_positivi,
                       falsi_positivi, falsi_negativi, precisione, richiamo,
                       f1_score, bias_picco_s, mae_picco_s, rmse_picco_s,
                       mae_ampiezza_us
                FROM vista_metriche_valutazione
                """
            ).fetchone()

        self.assertEqual(event_comparison[0], 1)
        self.assertAlmostEqual(event_comparison[1], 1 / 32)
        self.assertAlmostEqual(event_comparison[2], 0.1)
        self.assertEqual(metrics[:5], (1, 2, 1, 1, 0))
        self.assertAlmostEqual(metrics[5], 0.5)
        self.assertAlmostEqual(metrics[6], 1.0)
        self.assertAlmostEqual(metrics[7], 2 / 3)
        self.assertAlmostEqual(metrics[8], 1 / 32)
        self.assertAlmostEqual(metrics[9], 1 / 32)
        self.assertAlmostEqual(metrics[10], 1 / 32)
        self.assertAlmostEqual(metrics[11], 0.1)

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


if __name__ == "__main__":
    unittest.main()
