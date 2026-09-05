"""Test senza MATLAB per l'adapter Ledalab su un singolo segnale."""

from __future__ import annotations

import csv
import contextlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIRECTORY = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.pipelines.ledalab.run_single_signal import (  # noqa: E402
    load_signal_from_database,
    read_ledalab_detections,
    write_comparison_candidates,
    write_ledalab_input,
)


class LedalabSingleSignalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.dataset_directory = Path(self.temporary_directory.name)
        self.database_path = self.dataset_directory / "eda.sqlite3"
        signal_directory = self.dataset_directory / "signals"
        signal_directory.mkdir()
        np.savez_compressed(
            signal_directory / "signal.npz",
            observed_eda=np.array([1.0, 1.1, 1.4, 1.2], dtype=float),
        )

        with contextlib.closing(sqlite3.connect(self.database_path)) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE configurazione_edart (
                    id_config_edart INTEGER PRIMARY KEY,
                    codice_scenario TEXT,
                    frequenza_campionamento_hz REAL
                );
                CREATE TABLE generazione (
                    id_generazione INTEGER PRIMARY KEY,
                    id_config_edart INTEGER,
                    indice_generazione INTEGER,
                    stato TEXT
                );
                CREATE TABLE segnale_eda (
                    id_segnale INTEGER PRIMARY KEY,
                    id_generazione INTEGER,
                    numero_campioni INTEGER,
                    percorso_file TEXT
                );
                CREATE TABLE evento_scr_gt (
                    id_segnale INTEGER,
                    numero_evento INTEGER,
                    peak_sample_gt INTEGER,
                    amplitude_gt_us REAL
                );
                INSERT INTO configurazione_edart
                    VALUES (1, 'SCN_TEST', 2.0);
                INSERT INTO generazione
                    VALUES (1, 1, 1, 'COMPLETATA');
                INSERT INTO segnale_eda
                    VALUES (1, 1, 4, 'signals/signal.npz');
                INSERT INTO evento_scr_gt VALUES (1, 1, 2, 0.4);
                """
            )

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_load_and_write_ledalab_input(self) -> None:
        signal = load_signal_from_database(self.database_path, 1)
        input_path = self.dataset_directory / "ledalab_input.txt"
        write_ledalab_input(signal, input_path)

        written = np.loadtxt(input_path)
        np.testing.assert_allclose(written[:, 0], [0.0, 0.5, 1.0, 1.5])
        np.testing.assert_allclose(written[:, 1], signal.observed_eda)
        self.assertEqual(signal.ground_truth[0].peak_sample, 2)

    def test_read_detections_and_write_comparison_candidates(self) -> None:
        raw_output = self.dataset_directory / "ledalab_ttp.csv"
        raw_output.write_text(
            "peak_sample,peak_time_s,amplitude_us\n2,1.0,0.3\n",
            encoding="utf-8",
        )
        detections = read_ledalab_detections(raw_output, 4, 2.0)
        signal = load_signal_from_database(self.database_path, 1)
        comparison = self.dataset_directory / "comparison.csv"
        write_comparison_candidates(comparison, signal, detections)

        with comparison.open("r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual([row["origine"] for row in rows], [
            "GROUND_TRUTH",
            "LEDALAB_TTP",
        ])
        self.assertEqual(rows[1]["peak_sample"], "2")
        self.assertEqual(detections[0].amplitude_us, 0.3)


if __name__ == "__main__":
    unittest.main()
