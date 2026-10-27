"""Migration preserves scientific results, links and historical files."""

from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from eda_benchmark.data_management.migrate_database_to_english import migrate_database
from eda_benchmark.data_management.function_db.function_db import (
    load_evaluations, load_saved_matchings, open_database, pending_generation_ids,
)
from eda_benchmark.data_management.schema_translation import TABLE_NAMES

LEGACY_SCHEMA = (ROOT / "tests/fixtures/legacy_schema.sql").read_text(encoding="utf-8")


class EnglishSchemaMigrationTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.source = Path(self.directory.name) / "eda_dataset.sqlite3"
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(LEGACY_SCHEMA)
            db.executescript("""
                INSERT INTO configurazione_edart VALUES
                    (1, 'SCN_ITALIANO', 'Descrizione originale', 3, 10, NULL, NULL, 120, 32);
                INSERT INTO generazione VALUES
                    (11, 1, 1, 12345, '2026-10-26', NULL, 2, 0, 'COMPLETATA', NULL),
                    (12, 1, 2, 12346, '2026-10-26', NULL, NULL, NULL, 'IN_CORSO', NULL),
                    (13, 1, 3, 12347, '2026-10-26', NULL, NULL, NULL, 'FALLITA', 'Errore originale');
                INSERT INTO segnale_eda VALUES
                    (21, 11, 3840, 'NPZ_COMPRESSO', 'signals/segnale.npz', 'plots/segnale.png');
                INSERT INTO evento_scr_gt VALUES
                    (31, 21, 1, 100, 100, 150, 0.7),
                    (32, 21, 2, 500, 500, 550, 0.2);
                INSERT INTO tool_eda VALUES (41, 'TEST', 'Tool', 'Python', 'Descrizione tool');
                INSERT INTO configurazione_tool VALUES
                    (51, 41, 'Configurazione originale', '1.0', 'TTP', 32,
                     'peak', 'amp', '{"soglia":0.01}', '{}', '2026-10-26', 'Note originali');
                INSERT INTO esecuzione_tool VALUES
                    (61, 21, 51, 1, '2026-10-26', '2026-10-26', 1.25, 'COMPLETATA', 'outputs/risultato.json', NULL),
                    (62, 21, 51, 2, '2026-10-26', NULL, NULL, 'IN_CORSO', NULL, NULL),
                    (63, 21, 51, 3, '2026-10-26', '2026-10-26', NULL, 'FALLITA', NULL, 'Errore originale');
                INSERT INTO evento_scr_tool VALUES
                    (71, 61, 1, 152, 0.8, '{"originale":true}'),
                    (72, 61, 2, 900, 0.4, '{}');
                INSERT INTO configurazione_valutazione VALUES
                    (81, 'Test matching', 0.5, 'test', '2026-10-26', 'Note originali');
                INSERT INTO valutazione_esecuzione VALUES (91, 61, 81, '2026-10-26');
                INSERT INTO abbinamento_evento VALUES (101, 91, 31, 71);
            """)
        self.original_bytes = self.source.read_bytes()

    def test_preserves_every_cell_and_metric_and_loads_with_current_api(self):
        report = migrate_database(self.source)
        target = Path(report["destination"])
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertTrue(report["derived_results_equal"])
        self.assertTrue(report["all_cells_equal"])
        self.assertEqual(pending_generation_ids(target), [12])
        rows = load_evaluations(target)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["true_positives"], rows[0]["false_positives"], rows[0]["false_negatives"]), (1, 1, 1))
        self.assertEqual(rows[0]["peak_bias_s"], 2 / 32)
        self.assertEqual(rows[0]["f1_score"], 0.5)
        self.assertEqual(load_saved_matchings(target, "Test matching")[0].pairs, ((31, 71),))
        with open_database(target, read_only=True) as db:
            self.assertEqual({row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}, set(TABLE_NAMES.values()))
            self.assertEqual(db.execute("SELECT file_path, image_path FROM eda_signal").fetchone(),
                             ("signals/segnale.npz", "plots/segnale.png"))
            self.assertEqual(db.execute("SELECT status FROM tool_execution ORDER BY execution_id").fetchall(),
                             [("COMPLETED",), ("IN_PROGRESS",), ("FAILED",)])
            self.assertEqual(db.execute("SELECT parameters_json FROM tool_configuration").fetchone()[0], '{"soglia":0.01}')

    def test_keeps_constraints_triggers_and_one_to_one_matching(self):
        target = Path(migrate_database(self.source)["destination"])
        with open_database(target) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO event_match VALUES (102,91,31,72)")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO event_match VALUES (103,91,32,72)")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO detected_scr_event VALUES (73,61,3,4000,1,'{}')")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO execution_evaluation VALUES (92,62,81,'2026-10-26')")

    def test_refuses_existing_destination_and_source_destination(self):
        target = Path(migrate_database(self.source)["destination"])
        target_bytes = target.read_bytes()
        with self.assertRaises(FileExistsError):
            migrate_database(self.source)
        with self.assertRaises(FileExistsError):
            migrate_database(self.source, self.source)
        self.assertEqual(target.read_bytes(), target_bytes)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_rejects_other_directories_to_preserve_relative_paths(self):
        with self.assertRaisesRegex(ValueError, "beside"):
            migrate_database(self.source, self.source.parent / "other" / "db.sqlite3")

    def test_rejects_unknown_columns_without_publishing_partial_copy(self):
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("ALTER TABLE segnale_eda ADD COLUMN extra_metadata TEXT")
        source_bytes = self.source.read_bytes()
        with self.assertRaisesRegex(ValueError, "Unsupported columns"):
            migrate_database(self.source)
        self.assertEqual(self.source.read_bytes(), source_bytes)
        self.assertFalse(self.source.with_stem("eda_dataset_en").exists())
        self.assertFalse(list(self.source.parent.glob(".*.sqlite3")))

    def test_app_rejects_legacy_database_without_writing(self):
        for read_only in (True, False):
            with self.assertRaisesRegex(ValueError, "schema italiano"):
                with open_database(self.source, read_only=read_only):
                    pass
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_dataset_only_database_can_be_migrated(self):
        source = self.source.parent / "dataset_only.sqlite3"
        with closing(sqlite3.connect(source)) as db:
            db.executescript(LEGACY_SCHEMA.split("CREATE TABLE IF NOT EXISTS tool_eda")[0])
        report = migrate_database(source)
        self.assertEqual(len(report["table_rows"]), 4)
        self.assertEqual(report["view_rows"], {})


if __name__ == "__main__":
    unittest.main()
