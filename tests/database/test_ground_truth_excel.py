"""Verifica l'Excel GT e il suo aggiornamento automatico su database temporanei."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from eda_benchmark.data_management.dataset import generate_and_store_signal as generator
from eda_benchmark.data_management.dataset.init_database import SCHEMA_SQL
from eda_benchmark.data_management.function_db.function_db import open_database


class GroundTruthExcelTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "dataset.sqlite3"
        with open_database(self.database, create=True) as connection:
            connection.executescript(SCHEMA_SQL)
            connection.execute(
                "INSERT INTO configurazione_edart VALUES (1, 'SCN_TEST', 'Scenario test', 3, 10, NULL, NULL, 120, 32)"
            )
            for signal_id, count, state in [(1, 0, "COMPLETATA"), (2, 2, "COMPLETATA"), (3, 1, "IN_CORSO")]:
                connection.execute(
                    "INSERT INTO generazione (id_generazione, id_config_edart, indice_generazione, seed, data_generazione, numero_scr_effettivo, numero_artefatti_effettivo, stato) VALUES (?, 1, ?, ?, '2026-10-12', ?, 0, ?)",
                    (signal_id, signal_id, signal_id, count, state),
                )
                connection.execute(
                    "INSERT INTO segnale_eda (id_segnale, id_generazione, numero_campioni, formato_dati, percorso_file) VALUES (?, ?, 3840, 'NPZ', ?)",
                    (signal_id, signal_id, f"signal_{signal_id}.npz"),
                )
            for signal_id, number, amplitude in [(2, 1, 0.24822828771891925), (2, 2, 0.5), (3, 1, 9.0)]:
                driver = number * 100
                connection.execute(
                    "INSERT INTO evento_scr_gt (id_segnale, numero_evento, driver_sample, onset_sample_gt, peak_sample_gt, amplitude_gt_us) VALUES (?, ?, ?, ?, ?, ?)",
                    (signal_id, number, driver, driver, driver + 32, amplitude),
                )

    def read_excel(self, path):
        workbook = load_workbook(path)
        self.addCleanup(workbook.close)
        return workbook

    def test_exports_exact_events_and_times_keeps_zero_signals_and_nulls(self):
        before = self.database.read_bytes()
        workbook = self.read_excel(generator.save_ground_truth_excel(self.database))
        self.assertEqual(workbook.sheetnames, ["Eventi SCR GT", "Segnali", "Legenda formule"])
        events, signals = workbook.worksheets[:2]
        self.assertEqual((events.max_row, signals.max_row), (3, 3))
        self.assertEqual([cell.value for cell in events[2]][:7], [1, 2, "SCN_TEST", 1, 100, 100, 132])
        self.assertAlmostEqual(events["H2"].value, 0.24822828771891925, places=15)
        self.assertEqual([cell.value for cell in events[2]][8:], [32, 3.125, 3.125, 4.125])
        self.assertEqual((signals["K2"].value, signals["L2"].value), (0, 0))
        self.assertIsNone(signals["O2"].value)
        self.assertIsNone(signals["P2"].value)
        self.assertIsNone(signals["Q2"].value)
        self.assertEqual(events.freeze_panes, "C2")
        self.assertEqual(events.auto_filter.ref, "A1:L3")
        self.assertEqual(self.database.read_bytes(), before)

    def test_cli_refreshes_existing_dataset_when_no_generation_is_pending(self):
        with open_database(self.database) as connection:
            connection.execute("UPDATE generazione SET stato='COMPLETATA' WHERE id_generazione=3")
        before = self.database.read_bytes()
        with patch.object(sys, "argv", ["generate", "--database", str(self.database)]), contextlib.redirect_stdout(io.StringIO()):
            generator.main()
        workbook = self.read_excel(self.database.parent / "Ground_Truth_SCR.xlsx")
        self.assertEqual(workbook["Eventi SCR GT"].max_row, 4)
        self.assertEqual(workbook["Segnali"].max_row, 4)
        self.assertEqual(self.database.read_bytes(), before)

    def test_empty_dataset_still_has_headers_and_failed_save_preserves_previous_excel(self):
        with open_database(self.database) as connection:
            connection.execute("DELETE FROM generazione")
        before = self.database.read_bytes()
        output = generator.save_ground_truth_excel(self.database)
        workbook = self.read_excel(output)
        self.assertEqual(workbook["Eventi SCR GT"].max_row, 1)
        self.assertEqual(workbook["Segnali"].max_row, 1)
        workbook.close()
        previous = output.read_bytes()
        with patch.object(generator.Workbook, "save", side_effect=OSError("salvataggio interrotto")):
            with self.assertRaises(OSError):
                generator.save_ground_truth_excel(self.database)
        self.assertEqual(output.read_bytes(), previous)
        self.assertEqual(list(output.parent.glob("*.xlsx")), [output])
        self.assertEqual(self.database.read_bytes(), before)

    def test_cli_generates_real_signal_plot_and_summary_with_generation_id(self):
        with open_database(self.database) as connection:
            connection.execute("DELETE FROM segnale_eda WHERE id_generazione=3")
        with patch.object(sys, "argv", ["generate", "--database", str(self.database), "--generation-id", "3"]), contextlib.redirect_stdout(io.StringIO()):
            generator.main()
        workbook = self.read_excel(self.database.parent / "Ground_Truth_SCR.xlsx")
        with open_database(self.database, read_only=True) as connection:
            count = connection.execute("SELECT COUNT(*) FROM evento_scr_gt").fetchone()[0]
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(workbook["Eventi SCR GT"].max_row, count + 1)
        self.assertEqual(workbook["Segnali"].max_row, 4)
        self.assertTrue((self.database.parent / "signals/signal_generation_000003.npz").is_file())
        self.assertTrue((self.database.parent / "plots/signal_generation_000003.png").is_file())


if __name__ == "__main__":
    unittest.main()
