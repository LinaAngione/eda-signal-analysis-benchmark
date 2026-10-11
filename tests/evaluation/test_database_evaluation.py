"""Test dell'applicazione del matching alle esecuzioni salvate in SQLite."""

from __future__ import annotations

import csv
import contextlib
import io
import os
import runpy
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIRECTORY = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.benchmark.init_tool_database import (  # noqa: E402
    initialize_tool_database,
)
from eda_benchmark.data_management.benchmark.insert_matching_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
)
from eda_benchmark.data_management.dataset.init_database import (  # noqa: E402
    initialize_database,
)
from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import (  # noqa: E402
    LIU_HARALICK_STRATEGY,
)
from eda_benchmark.evaluation.tool_evaluation.export_evaluations_csv import (  # noqa: E402
    EXPORT_COLUMNS,
    export_evaluations_csv,
)
from eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation import (  # noqa: E402
    apply_evaluation_configuration,
    run_matching_evaluation,
)
from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import match_events_one_to_one  # noqa: E402
from eda_benchmark.evaluation.matching_evaluation.plot_matching import (  # noqa: E402
    create_matching_plots,
    load_saved_matchings,
)


class DatabaseEvaluationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = (
            Path(self.temporary_directory.name) / "eda_dataset.sqlite3"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(self.database_path)
            initialize_tool_database(self.database_path)
        self._insert_completed_execution()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _insert_completed_execution(self) -> None:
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
                ) VALUES (1, 1, 1, 1234, '2026-09-21T12:00:00', 2, 0,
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
            connection.executemany(
                """
                INSERT INTO evento_scr_gt (
                    id_evento_gt, id_segnale, numero_evento, driver_sample,
                    onset_sample_gt, peak_sample_gt, amplitude_gt_us
                ) VALUES (?, 1, ?, ?, ?, ?, ?)
                """,
                [
                    (1, 1, 10, 10, 20, 0.5),
                    (2, 2, 30, 30, 40, 0.4),
                ],
            )
            tool_id = connection.execute(
                "SELECT id_tool FROM tool_eda WHERE codice_tool = 'NEUROKIT2'"
            ).fetchone()[0]
            tool_configuration_id = connection.execute(
                """
                INSERT INTO configurazione_tool (
                    id_tool, nome_configurazione, versione_tool, algoritmo,
                    frequenza_campionamento_hz, campo_picco, campo_ampiezza
                ) VALUES (?, 'test', 'test', 'test', 32,
                          'SCR_Peaks', 'SCR_Amplitude')
                """,
                (tool_id,),
            ).lastrowid
            execution_id = connection.execute(
                """
                INSERT INTO esecuzione_tool (
                    id_segnale, id_config_tool, data_inizio, data_fine,
                    tempo_esecuzione_ms, stato
                ) VALUES (1, ?, '2026-09-21T12:01:00',
                          '2026-09-21T12:01:01', 10, 'COMPLETATA')
                """,
                (tool_configuration_id,),
            ).lastrowid
            connection.executemany(
                """
                INSERT INTO evento_scr_tool (
                    id_esecuzione_tool, numero_evento,
                    peak_sample, amplitude_us
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (execution_id, 1, 21, 0.6),
                    (execution_id, 2, 56, 0.3),
                    (execution_id, 3, 90, 0.2),
                ],
            )

    def test_registers_and_applies_configuration_idempotently(self) -> None:
        config_id, created, summary = run_matching_evaluation(self.database_path)
        self.assertTrue(created)
        self.assertEqual(summary.evaluations, 1)
        self.assertEqual(summary.matches, 2)
        self.assertEqual(summary.false_positives, 1)
        self.assertEqual(summary.false_negatives, 0)

        second_id, second_created, second_summary = run_matching_evaluation(
            self.database_path
        )
        self.assertEqual(second_id, config_id)
        self.assertFalse(second_created)
        self.assertEqual(second_summary, summary)

        with contextlib.closing(self.connect()) as connection:
            configuration = connection.execute(
                """
                SELECT nome, tolleranza_picco_s, strategia_matching
                FROM configurazione_valutazione
                """
            ).fetchone()
            counts = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM configurazione_valutazione),
                    (SELECT COUNT(*) FROM valutazione_esecuzione),
                    (SELECT COUNT(*) FROM abbinamento_evento)
                """
            ).fetchone()
            metrics = connection.execute(
                """
                SELECT veri_positivi, falsi_positivi, falsi_negativi,
                       precisione, richiamo, f1_score
                FROM vista_metriche_valutazione
                """
            ).fetchone()

        self.assertEqual(configuration[0], DEFAULT_EVALUATION_NAME)
        self.assertEqual(configuration[1], 0.5)
        self.assertEqual(configuration[2], LIU_HARALICK_STRATEGY)
        self.assertEqual(counts, (1, 1, 2))
        self.assertEqual(metrics[:3], (2, 1, 0))
        self.assertAlmostEqual(metrics[3], 2 / 3)
        self.assertEqual(metrics[4], 1.0)
        self.assertEqual(metrics[5], 0.8)

    def test_failure_on_second_evaluation_rolls_back_entire_batch(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            second_id = connection.execute(
                """
                INSERT INTO esecuzione_tool (
                    id_segnale, id_config_tool, numero_ripetizione,
                    data_inizio, data_fine, tempo_esecuzione_ms, stato
                ) SELECT id_segnale, id_config_tool, 2,
                         data_inizio, data_fine, tempo_esecuzione_ms, stato
                  FROM esecuzione_tool WHERE id_esecuzione_tool = 1
                """
            ).lastrowid
            connection.execute(
                """
                INSERT INTO evento_scr_tool (
                    id_esecuzione_tool, numero_evento, peak_sample, amplitude_us
                ) SELECT ?, numero_evento, peak_sample, amplitude_us
                  FROM evento_scr_tool WHERE id_esecuzione_tool = 1
                """,
                (second_id,),
            )
        run_matching_evaluation(self.database_path)
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                "UPDATE valutazione_esecuzione SET data_valutazione = '2000-01-01'"
            )
            evaluations_before = connection.execute(
                "SELECT * FROM valutazione_esecuzione ORDER BY id_valutazione"
            ).fetchall()
            pairs_before = connection.execute(
                "SELECT * FROM abbinamento_evento ORDER BY id_abbinamento"
            ).fetchall()

        calls = 0

        def fail_second(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ValueError("seconda valutazione interrotta")
            return match_events_one_to_one(*args)

        with patch(
            "eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation.match_events_one_to_one",
            side_effect=fail_second,
        ), self.assertRaisesRegex(ValueError, "seconda valutazione"):
            apply_evaluation_configuration(self.database_path)
        self.assertEqual(calls, 2)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT * FROM valutazione_esecuzione ORDER BY id_valutazione"
            ).fetchall(), evaluations_before)
            self.assertEqual(connection.execute(
                "SELECT * FROM abbinamento_evento ORDER BY id_abbinamento"
            ).fetchall(), pairs_before)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def _write_signal_npz_for_plot(self) -> None:
        signal_path = self.database_path.parent / "signals" / "test.npz"
        signal_path.parent.mkdir(exist_ok=True)
        samples = np.arange(100, dtype=float)
        phasic = (
            0.5 * np.exp(-((samples - 20) / 5) ** 2)
            + 0.4 * np.exp(-((samples - 40) / 5) ** 2)
        )
        np.savez_compressed(signal_path, observed_eda=1.0 + phasic, phasic_gt=phasic)

    def test_plots_stored_pairs_without_recomputing_or_changing_database(self) -> None:
        run_matching_evaluation(self.database_path)
        self._write_signal_npz_for_plot()
        with contextlib.closing(self.connect()) as connection, connection:
            # Conserva una sola coppia, anche se il matching ne troverebbe due.
            connection.execute("DELETE FROM abbinamento_evento WHERE id_evento_gt = 1")
            stored_pairs = connection.execute(
                "SELECT id_evento_gt, id_evento_tool FROM abbinamento_evento"
            ).fetchall()
        original_bytes = self.database_path.read_bytes()

        matchings = load_saved_matchings(self.database_path)
        self.assertEqual(len(matchings), 1)
        self.assertEqual(matchings[0].pairs, tuple(stored_pairs))
        self.assertEqual(len(matchings[0].ground_truth), 2)
        self.assertEqual(len(matchings[0].detections), 3)
        output_directory = self.database_path.parent / "plots"
        paths = create_matching_plots(self.database_path, output_directory)

        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0].parent, output_directory / "signal_0001")
        with Image.open(paths[0]) as image:
            self.assertEqual(image.format, "PNG")
            self.assertGreaterEqual(image.width, 2000)
            image.verify()
        self.assertEqual(self.database_path.read_bytes(), original_bytes)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_plots_evaluation_without_matched_pairs(self) -> None:
        run_matching_evaluation(self.database_path)
        self._write_signal_npz_for_plot()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM abbinamento_evento")
        matching = load_saved_matchings(self.database_path)[0]
        self.assertEqual(matching.pairs, ())
        paths = create_matching_plots(
            self.database_path, self.database_path.parent / "plots",
        )
        self.assertEqual(len(paths), 1)
        self.assertTrue(paths[0].is_file())

    def test_matching_plot_filters_do_not_include_other_evaluations(self) -> None:
        run_matching_evaluation(self.database_path)
        matching = load_saved_matchings(self.database_path)[0]
        filtered = load_saved_matchings(
            self.database_path, signal_id=1,
            tool_configuration_id=matching.tool_configuration_id,
        )
        self.assertEqual(filtered, [matching])
        with self.assertRaisesRegex(ValueError, "Nessuna valutazione salvata"):
            load_saved_matchings(self.database_path, signal_id=999)
        with self.assertRaisesRegex(ValueError, "Nessuna valutazione salvata"):
            load_saved_matchings(self.database_path, tool_configuration_id=999)

    def test_evaluation_script_creates_plots_after_saving_matching(self) -> None:
        self._write_signal_npz_for_plot()
        output_directory = self.database_path.parent / "plots"
        script = (SRC_DIRECTORY / "eda_benchmark" / "evaluation"
                  / "matching_evaluation" / "run_matching_evaluation.py")
        with patch.object(sys, "argv", [
            str(script), "--database", str(self.database_path),
            "--plots-directory", str(output_directory),
        ]), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(len(list((output_directory / "signal_0001").glob("*.png"))), 1)
        self.assertEqual(len(load_saved_matchings(self.database_path)[0].pairs), 2)

    def test_exports_current_csv_columns_with_signal_id_second(self) -> None:
        run_matching_evaluation(self.database_path)
        output_path = Path(self.temporary_directory.name) / "valutazioni.csv"

        summary = export_evaluations_csv(self.database_path, output_path)

        with output_path.open(encoding="utf-8-sig", newline="") as handle:
            exported_rows = list(csv.reader(handle))

        self.assertEqual(tuple(exported_rows[0]), EXPORT_COLUMNS)
        self.assertEqual(EXPORT_COLUMNS[1], "id_segnale")
        self.assertEqual(exported_rows[1][1], "1")
        self.assertEqual(summary.rows, 1)
        self.assertEqual(summary.columns, 25)
        self.assertEqual(summary.tool_counts, (("NeuroKit2", 1),))

    def test_export_rejects_database_as_output_without_changing_it(self) -> None:
        run_matching_evaluation(self.database_path)
        original_bytes = self.database_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "diverso dal database"):
            export_evaluations_csv(self.database_path, self.database_path)

        self.assertEqual(self.database_path.read_bytes(), original_bytes)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(
                connection.execute("PRAGMA integrity_check").fetchone()[0], "ok"
            )

    def test_export_rejects_hard_link_to_database(self) -> None:
        run_matching_evaluation(self.database_path)
        alias_path = Path(self.temporary_directory.name) / "alias.csv"
        try:
            os.link(self.database_path, alias_path)
        except OSError as error:
            self.skipTest(f"Hard link non disponibile: {error}")
        original_bytes = self.database_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "diverso dal database"):
            export_evaluations_csv(self.database_path, alias_path)

        self.assertEqual(self.database_path.read_bytes(), original_bytes)


if __name__ == "__main__":
    unittest.main()
