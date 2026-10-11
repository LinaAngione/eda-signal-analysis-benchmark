"""Verifica che le connessioni condivise proteggano il database in lettura."""

import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from eda_benchmark.database.common import connect  # noqa: E402


class DatabaseConnectionTest(unittest.TestCase):
    def test_read_only_connection_enables_foreign_keys_and_rejects_writes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dataset con spazi.sqlite3"
            with closing(connect(path)) as connection, connection:
                connection.execute("CREATE TABLE example (value INTEGER)")
            with closing(connect(path, read_only=True)) as connection:
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                with self.assertRaises(sqlite3.OperationalError):
                    connection.execute("INSERT INTO example VALUES (1)")
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM example").fetchone()[0], 0)

    def test_read_only_connection_does_not_create_missing_database(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.sqlite3"
            with self.assertRaises(sqlite3.OperationalError):
                connect(path, read_only=True)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
