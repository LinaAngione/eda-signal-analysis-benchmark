"""Controlla le popolazioni dei grafici, senza modificare il database operativo."""

import csv
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from eda_benchmark.data_management.function_db.function_db import (
    load_dataset_characteristics,
    open_database,
)
from eda_benchmark.data_management.dataset.init_database import SCHEMA_SQL
from eda_benchmark.data_management.dataset.plot_dataset_distributions import (
    create_distributions,
    prepare_data,
    summarize,
)


class DatasetDistributionsTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Path(self.directory.name) / "dataset.sqlite3"
        with open_database(self.database, create=True) as connection:
            connection.executescript(SCHEMA_SQL)
            connection.execute(
                "INSERT INTO configurazione_edart VALUES (1, 'SCN_TEST', 'Scenario test', 4, 10, NULL, NULL, 120, 32)"
            )
            for signal_id, count, state in [(1, 0, "COMPLETATA"), (2, 1, "COMPLETATA"), (3, 2, "COMPLETATA"), (4, 1, "IN_CORSO")]:
                connection.execute(
                    "INSERT INTO generazione (id_generazione, id_config_edart, indice_generazione, seed, data_generazione, numero_scr_effettivo, stato) VALUES (?, 1, ?, ?, '2026-10-11', ?, ?)",
                    (signal_id, signal_id, signal_id, count, state),
                )
                connection.execute(
                    "INSERT INTO segnale_eda (id_segnale, id_generazione, numero_campioni, formato_dati, percorso_file) VALUES (?, ?, 3840, 'NPZ', ?)",
                    (signal_id, signal_id, f"signal_{signal_id}.npz"),
                )
            for signal_id, number, amplitude in [(2, 1, 0.2), (3, 1, 0.5), (3, 2, 0.7), (4, 1, 9.0)]:
                driver = number * 100
                connection.execute(
                    "INSERT INTO evento_scr_gt (id_segnale, numero_evento, driver_sample, onset_sample_gt, peak_sample_gt, amplitude_gt_us) VALUES (?, ?, ?, ?, ?, ?)",
                    (signal_id, number, driver, driver, driver + 32, amplitude),
                )

    def test_zero_event_signals_included_and_incomplete_generations_excluded(self):
        signals, events = prepare_data(*load_dataset_characteristics(self.database))
        self.assertEqual([s["numero_picchi_gt"] for s in signals], [0, 1, 2])
        self.assertIsNone(signals[0]["ampiezza_media_scr_us"])
        self.assertEqual(len(events), 3)
        self.assertAlmostEqual(events[0]["peak_time_gt_s"], 132 / 32)
        self.assertAlmostEqual(np.mean([e["amplitude_gt_us"] for e in events]), 1.4 / 3)
        self.assertAlmostEqual(np.mean([s["ampiezza_media_scr_us"] for s in signals[1:]]), 0.4)

    def test_corrupt_count_and_out_of_bounds_peak_rejected(self):
        with open_database(self.database) as connection:
            connection.execute("UPDATE generazione SET numero_scr_effettivo=99 WHERE id_generazione=2")
        with self.assertRaisesRegex(ValueError, "Conteggio SCR incoerente"):
            prepare_data(*load_dataset_characteristics(self.database))
        with open_database(self.database) as connection:
            connection.execute("UPDATE generazione SET numero_scr_effettivo=1 WHERE id_generazione=2")
            connection.execute("UPDATE evento_scr_gt SET peak_sample_gt=3840 WHERE id_segnale=2")
        with self.assertRaisesRegex(ValueError, "Picco fuori dal segnale"):
            prepare_data(*load_dataset_characteristics(self.database))

    def test_small_populations_have_defined_quantiles_and_undefined_sample_sd(self):
        self.assertEqual(summarize(np.array([]))["n"], 0)
        self.assertIsNone(summarize(np.array([0.3]))["ds_campionaria"])
        stats = summarize(np.array([0., 1., 2.]))
        self.assertEqual(stats["ds_campionaria"], 1.)
        self.assertEqual((stats["q1"], stats["mediana"], stats["q3"]), (0.5, 1., 1.5))

    def test_end_to_end_exports_correct_populations_without_database_changes(self):
        before = hashlib.sha256(self.database.read_bytes()).hexdigest()
        output = Path(self.directory.name) / "figures"
        report = create_distributions(self.database, output)
        self.assertEqual((report["signals"], report["events_scr_gt"]), (3, 3))
        with (output / "riepilogo_statistico.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(int(rows[0]["n"]), 3)
        self.assertEqual(float(rows[0]["media"]), 1.)
        self.assertEqual(int(rows[1]["n"]), 3)
        self.assertAlmostEqual(float(rows[1]["media"]), 1.4 / 3)
        self.assertEqual(len(list(output.glob("*.png"))), 3)
        self.assertEqual(len(list(output.glob("*.svg"))), 3)
        self.assertEqual(hashlib.sha256(self.database.read_bytes()).hexdigest(), before)
        with open_database(self.database, read_only=True) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
