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
    "mae_picco_s", "rmse_picco_s", "bias_picco_s",
    "mae_ampiezza_us", "rmse_ampiezza_us", "bias_ampiezza_us",
)


class DatabaseMetricsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.addCleanup(self.connection.close)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA_SQL + TOOL_SCHEMA_SQL)
        self.connection.executescript("""
            INSERT INTO configurazione_edart (
                id_config_edart, codice_scenario, descrizione,
                numero_segnali_previsti, lambda_scr_s, durata_s,
                frequenza_campionamento_hz
            ) VALUES (1, 'TEST', 'Scenario di test', 1, 10, 120, 32);
            INSERT INTO generazione (
                id_generazione, id_config_edart, indice_generazione, seed,
                data_generazione, numero_scr_effettivo,
                numero_artefatti_effettivo, stato
            ) VALUES (1, 1, 1, 1234, '2026-10-11T12:00:00', 0, 0, 'COMPLETATA');
            INSERT INTO segnale_eda (
                id_segnale, id_generazione, numero_campioni, formato_dati, percorso_file
            ) VALUES (1, 1, 3840, 'NPZ', 'signals/test.npz');
            INSERT INTO tool_eda (id_tool, codice_tool, nome, linguaggio)
            VALUES (1, 'NEUROKIT2', 'NeuroKit2', 'Python');
            INSERT INTO configurazione_tool (
                id_config_tool, id_tool, nome_configurazione, versione_tool,
                algoritmo, frequenza_campionamento_hz, campo_picco, campo_ampiezza
            ) VALUES (1, 1, 'test', 'test', 'test', 32, 'SCR_Peaks', 'SCR_Amplitude');
            INSERT INTO esecuzione_tool (
                id_esecuzione_tool, id_segnale, id_config_tool,
                data_inizio, data_fine, tempo_esecuzione_ms, stato
            ) VALUES (1, 1, 1, '2026-10-11T12:01:00', '2026-10-11T12:01:01', 10, 'COMPLETATA');
            INSERT INTO configurazione_valutazione (
                id_config_valutazione, nome, tolleranza_picco_s, strategia_matching
            ) VALUES (1, 'test-500-ms', 0.5, 'LIU_HARALICK_2002_OPTIMAL_ONE_TO_ONE');
            INSERT INTO valutazione_esecuzione (
                id_valutazione, id_esecuzione_tool, id_config_valutazione
            ) VALUES (1, 1, 1);
        """)

    def insert_events(self, ground_truth, detections, pairs=()) -> None:
        self.connection.executemany(
            """INSERT INTO evento_scr_gt (
                id_evento_gt, id_segnale, numero_evento, driver_sample,
                onset_sample_gt, peak_sample_gt, amplitude_gt_us
            ) VALUES (?, 1, ?, ?, ?, ?, ?)""",
            [(number, number, peak - 1, peak - 1, peak, amplitude)
             for number, (peak, amplitude) in enumerate(ground_truth, start=1)],
        )
        self.connection.executemany(
            """INSERT INTO evento_scr_tool (
                id_evento_tool, id_esecuzione_tool, numero_evento, peak_sample, amplitude_us
            ) VALUES (?, 1, ?, ?, ?)""",
            [(number, number, peak, amplitude)
             for number, (peak, amplitude) in enumerate(detections, start=1)],
        )
        self.connection.executemany(
            """INSERT INTO abbinamento_evento (
                id_valutazione, id_evento_gt, id_evento_tool
            ) VALUES (1, ?, ?)""", pairs,
        )
        self.connection.execute(
            "UPDATE generazione SET numero_scr_effettivo = ? WHERE id_generazione = 1",
            (len(ground_truth),),
        )
        self.assertEqual(self.connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def metrics(self) -> sqlite3.Row:
        return self.connection.execute(
            "SELECT * FROM vista_metriche_valutazione WHERE id_valutazione = 1"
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
                "numero_eventi_gt", "numero_eventi_tool", "veri_positivi",
                "falsi_positivi", "falsi_negativi",
            )), (3, 4, 2, 2, 1),
        )
        self.assertAlmostEqual(metrics["precisione"], 0.5)
        self.assertAlmostEqual(metrics["richiamo"], 2 / 3)
        self.assertAlmostEqual(metrics["f1_score"], 4 / 7)
        self.assertAlmostEqual(metrics["bias_picco_s"], 1 / 32)
        self.assertAlmostEqual(metrics["mae_picco_s"], 2 / 32)
        self.assertAlmostEqual(metrics["rmse_picco_s"], math.sqrt(5) / 32)
        self.assertAlmostEqual(metrics["bias_ampiezza_us"], -0.1)
        self.assertAlmostEqual(metrics["mae_ampiezza_us"], 0.3)
        self.assertAlmostEqual(metrics["rmse_ampiezza_us"], math.sqrt(0.1))
        errors = self.connection.execute(
            """SELECT errore_picco_campioni, errore_picco_s, errore_ampiezza_us
               FROM vista_confronto_eventi ORDER BY numero_evento_gt"""
        ).fetchall()
        self.assertEqual(len(errors), 2)
        for row, samples, amplitude in zip(errors, (3, -1), (0.2, -0.4)):
            self.assertEqual(row[0], samples)
            self.assertAlmostEqual(row[1], samples / 32)
            self.assertAlmostEqual(row[2], amplitude)

    def test_errors_are_null_without_matches(self) -> None:
        self.insert_events([(100, 0.5)], [(200, 0.7)])
        metrics = self.metrics()
        for name in ("precisione", "richiamo", "f1_score"):
            self.assertEqual(metrics[name], 0.0)
        for name in ERROR_FIELDS:
            self.assertIsNone(metrics[name])

    def test_recall_is_null_without_ground_truth(self) -> None:
        self.insert_events([], [(100, 0.7)])
        metrics = self.metrics()
        self.assertEqual(metrics["precisione"], 0.0)
        self.assertIsNone(metrics["richiamo"])
        self.assertEqual(metrics["f1_score"], 0.0)

    def test_precision_is_null_without_detections(self) -> None:
        self.insert_events([(100, 0.5)], [])
        metrics = self.metrics()
        self.assertIsNone(metrics["precisione"])
        self.assertEqual(metrics["richiamo"], 0.0)
        self.assertEqual(metrics["f1_score"], 0.0)

    def test_all_scores_are_null_when_both_event_sets_are_empty(self) -> None:
        self.insert_events([], [])
        metrics = self.metrics()
        for name in ("precisione", "richiamo", "f1_score", *ERROR_FIELDS):
            self.assertIsNone(metrics[name])

    def test_perfect_match_has_unit_scores_and_zero_errors(self) -> None:
        self.insert_events([(100, 0.5)], [(100, 0.5)], [(1, 1)])
        metrics = self.metrics()
        for name in ("precisione", "richiamo", "f1_score"):
            self.assertEqual(metrics[name], 1.0)
        for name in ERROR_FIELDS:
            self.assertEqual(metrics[name], 0.0)

    def test_views_reflect_updates_and_negative_peak_time_bias(self) -> None:
        self.insert_events([(100, 0.5)], [(103, 0.7)], [(1, 1)])
        self.assertAlmostEqual(self.metrics()["bias_picco_s"], 3 / 32)
        self.connection.execute(
            "UPDATE evento_scr_tool SET peak_sample = 99, amplitude_us = 0.6"
        )
        metrics = self.metrics()
        self.assertAlmostEqual(metrics["bias_picco_s"], -1 / 32)
        self.assertAlmostEqual(metrics["mae_picco_s"], 1 / 32)
        self.assertAlmostEqual(metrics["rmse_picco_s"], 1 / 32)
        self.assertAlmostEqual(metrics["bias_ampiezza_us"], 0.1)


if __name__ == "__main__":
    unittest.main()
