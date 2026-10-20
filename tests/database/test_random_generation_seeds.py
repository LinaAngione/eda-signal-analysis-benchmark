"""Seed nuovi per dataset nuovi e riproduzione dai seed salvati con EDArt reale."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from eda_benchmark.data_management.function_db.function_db import (
    create_missing_generations,
    open_database,
    save_scenarios,
)
from eda_benchmark.data_management.dataset.init_database import initialize_database
from eda_benchmark.data_management.dataset.insert_scenario import SCENARIOS
from eda_benchmark.data_management.dataset.generate_and_store_signal import generate_and_store_signal
from eda_benchmark.data_management.dataset.validate_dataset import validate_dataset

SEED_SOURCE = "eda_benchmark.data_management.function_db.function_db.secrets.randbits"


class RandomGenerationSeedsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def prepare(self, name: str, scenarios: list[dict]) -> Path:
        path = Path(self.directory.name) / name / "eda_dataset.sqlite3"
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(path)
        save_scenarios(path, scenarios)
        return path

    def test_collisions_are_redrawn_and_existing_seeds_survive_resume(self) -> None:
        path = self.prepare("resume", [dict(s, numero_segnali_previsti=1)
                                       for s in SCENARIOS[:2]])
        with patch(SEED_SOURCE, side_effect=[0, 0, 2**32 - 1]) as source:
            self.assertEqual(len(create_missing_generations(path)), 2)
            self.assertEqual(source.call_count, 3)
            source.assert_called_with(32)
        with open_database(path) as connection:
            self.assertEqual(connection.execute(
                "SELECT seed FROM generazione ORDER BY id_generazione"
            ).fetchall(), [(0,), (2**32 - 1,)])
            connection.execute("UPDATE generazione SET stato = 'COMPLETATA' WHERE id_generazione = 1")
            connection.execute("UPDATE generazione SET stato = 'FALLITA', messaggio_errore = 'test' WHERE id_generazione = 2")
        before = path.read_bytes()
        with patch(SEED_SOURCE) as source:
            self.assertEqual(create_missing_generations(path), [])
            source.assert_not_called()
        self.assertEqual(path.read_bytes(), before)
        with open_database(path) as connection:
            connection.execute("UPDATE configurazione_edart SET numero_segnali_previsti = 2 WHERE id_config_edart = 1")
        with patch(SEED_SOURCE, side_effect=[0, 2**32 - 1, 123]):
            self.assertEqual(len(create_missing_generations(path)), 1)
        with open_database(path, read_only=True) as connection:
            self.assertEqual(connection.execute(
                "SELECT seed, stato FROM generazione ORDER BY id_generazione"
            ).fetchall(), [(0, "COMPLETATA"), (2**32 - 1, "FALLITA"), (123, "IN_CORSO")])
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_seed_selection_failure_rolls_back_generation_plan(self) -> None:
        path = self.prepare("rollback", [dict(SCENARIOS[0], numero_segnali_previsti=2)])
        with patch(SEED_SOURCE, side_effect=[123, RuntimeError("entropy unavailable")]):
            with self.assertRaisesRegex(RuntimeError, "entropy unavailable"):
                create_missing_generations(path)
        with open_database(path, read_only=True) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM generazione").fetchone()[0], 0)

    def test_real_zero_scr_signal_is_valid_with_undefined_snr(self) -> None:
        # Realizzazione EDArt senza SCR: non va scartata o ricampionata.
        for target_snr in (None, 10.0):
            scenario = dict(SCENARIOS[8], numero_segnali_previsti=1, snr_target_db=target_snr)
            path = self.prepare(f"zero_{target_snr}", [scenario])
            with patch(SEED_SOURCE, return_value=3641496607):
                generation_id = create_missing_generations(path)[0]
            signal = generate_and_store_signal(path, generation_id)
            self.assertEqual(signal.scr_events, 0)
            self.assertIsNone(signal.effective_snr_db)
            self.assertEqual(validate_dataset(path)["segnali"], 1)
            with np.load(signal.file_path) as data:
                arrays = {key: data[key].copy() for key in data.files}
            arrays["phasic_gt"][5] = 1.0
            arrays["observed_eda"][5] += 1.0
            np.savez_compressed(signal.file_path, **arrays)
            with self.assertRaisesRegex(ValueError, "fasica o rumore non nulli senza SCR"):
                validate_dataset(path)

    def test_real_edart_different_seeds_change_signal_and_saved_seed_reproduces_it(self) -> None:
        scenario = dict(SCENARIOS[9], numero_segnali_previsti=1)
        arrays, events = [], []
        # La terza copia riproduce intenzionalmente il seed della prima.
        for name, seed in [("first", 123456789), ("second", 987654321), ("replay", 123456789)]:
            path = self.prepare(name, [scenario])
            with patch(SEED_SOURCE, return_value=seed):
                generation_id = create_missing_generations(path)[0]
            # La generazione legge il seed dal DB senza estrarne un altro.
            with patch(SEED_SOURCE, side_effect=AssertionError("seed already saved")):
                signal = generate_and_store_signal(path, generation_id)
            with np.load(signal.file_path) as data:
                arrays.append({key: data[key].copy() for key in data.files})
            with open_database(path, read_only=True) as connection:
                self.assertEqual(connection.execute("SELECT seed FROM generazione").fetchone()[0], seed)
                events.append(connection.execute(
                    "SELECT numero_evento, driver_sample, onset_sample_gt, peak_sample_gt, amplitude_gt_us "
                    "FROM evento_scr_gt ORDER BY numero_evento"
                ).fetchall())
            self.assertEqual(validate_dataset(path)["segnali"], 1)
        self.assertFalse(np.array_equal(arrays[0]["observed_eda"], arrays[1]["observed_eda"]))
        self.assertNotEqual(events[0], events[1])
        for key in arrays[0]:
            np.testing.assert_array_equal(arrays[0][key], arrays[2][key])
        self.assertEqual(events[0], events[2])


if __name__ == "__main__":
    unittest.main()
