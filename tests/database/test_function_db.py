"""Verifica che le connessioni condivise proteggano il database in lettura."""

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    create_missing_generations,
    open_database,
    save_generated_signal,
)
from eda_benchmark.data_management.dataset.init_database import initialize_database  # noqa: E402
from eda_benchmark.data_management.dataset.insert_scenario import insert_scenario  # noqa: E402


class DatabaseConnectionTest(unittest.TestCase):
    def test_read_only_connection_enables_foreign_keys_and_rejects_writes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dataset con spazi.sqlite3"
            with open_database(path, create=True) as connection:
                connection.execute("CREATE TABLE example (value INTEGER)")
            with open_database(path, read_only=True) as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                with self.assertRaises(sqlite3.OperationalError):
                    connection.execute("INSERT INTO example VALUES (1)")
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM example").fetchone()[0], 0)
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")

    def test_connections_do_not_create_missing_database_without_explicit_creation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.sqlite3"
            for read_only in (False, True):
                with self.subTest(read_only=read_only):
                    with self.assertRaises(FileNotFoundError):
                        with open_database(path, read_only=read_only):
                            pass
                    self.assertFalse(path.exists())

    def test_writes_commit_and_connection_closes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dataset.sqlite3"
            with open_database(path, create=True) as connection:
                connection.execute("CREATE TABLE example (value INTEGER)")
                connection.execute("INSERT INTO example VALUES (7)")
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute("SELECT value FROM example").fetchall(), [(7,)])

    def test_error_rolls_back_and_connection_closes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dataset.sqlite3"
            with open_database(path, create=True) as connection:
                connection.execute("CREATE TABLE example (value INTEGER)")
            with self.assertRaisesRegex(ValueError, "interrotto"):
                with open_database(path) as connection:
                    connection.execute("INSERT INTO example VALUES (7)")
                    raise ValueError("interrotto")
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute("SELECT * FROM example").fetchall(), [])

    def test_failed_commit_rolls_back_and_connection_closes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dataset.sqlite3"
            with open_database(path, create=True) as connection:
                connection.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
                connection.execute(
                    "CREATE TABLE child (parent_id INTEGER REFERENCES parent(id) "
                    "DEFERRABLE INITIALLY DEFERRED)"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                with open_database(path) as connection:
                    connection.execute("INSERT INTO child VALUES (7)")
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute("SELECT * FROM child").fetchall(), [])
                self.assertEqual(reader.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_generated_signal_and_events_are_saved_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dataset.sqlite3"
            initialize_database(path)
            insert_scenario(path)
            generation_id = create_missing_generations(path)[0]
            event = (1, 10, 10, 20, 0.5)
            with self.assertRaises(sqlite3.IntegrityError):
                save_generated_signal(
                    path, generation_id, 3840, "signals/signal.npz", "plots/signal.png",
                    [event, event], None, 0,
                )
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute("SELECT * FROM segnale_eda").fetchall(), [])
                self.assertEqual(reader.execute("SELECT * FROM evento_scr_gt").fetchall(), [])
                self.assertEqual(reader.execute(
                    "SELECT stato FROM generazione WHERE id_generazione = ?", (generation_id,),
                ).fetchone()[0], "IN_CORSO")
            signal_id = save_generated_signal(
                path, generation_id, 3840, "signals/signal.npz", "plots/signal.png",
                [event], None, 0,
            )
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute(
                    "SELECT numero_evento, peak_sample_gt FROM evento_scr_gt WHERE id_segnale = ?",
                    (signal_id,),
                ).fetchall(), [(1, 20)])
                self.assertEqual(reader.execute(
                    "SELECT stato, numero_scr_effettivo FROM generazione WHERE id_generazione = ?",
                    (generation_id,),
                ).fetchone(), ("COMPLETATA", 1))
                self.assertEqual(reader.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
