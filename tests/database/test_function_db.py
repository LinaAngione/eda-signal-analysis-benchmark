"""Verifica connessioni condivise e dataset con quantita' variabili."""

import contextlib
import io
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
    save_scenarios,
)
from eda_benchmark.data_management.dataset.init_database import initialize_database  # noqa: E402
from eda_benchmark.data_management.dataset.insert_scenario import SCENARIOS, insert_scenario  # noqa: E402
from eda_benchmark.data_management.dataset.generate_and_store_signal import generate_and_store_signal  # noqa: E402
from eda_benchmark.data_management.dataset.validate_dataset import validate_dataset  # noqa: E402


class DatabaseConnectionTest(unittest.TestCase):
    def test_archived_schemas_are_rejected_without_changes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            for table in ("configurazione_edart (id INTEGER)", "eda_signal (data_format TEXT)"):
                with self.subTest(table=table):
                    path = Path(directory) / (table.split()[0] + ".sqlite3")
                    with contextlib.closing(sqlite3.connect(path)) as connection, connection:
                        connection.execute("CREATE TABLE " + table)
                    original = path.read_bytes()
                    for read_only in (False, True):
                        with self.assertRaisesRegex(ValueError, "non supportato"):
                            with open_database(path, read_only=read_only):
                                pass
                    self.assertEqual(path.read_bytes(), original)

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
            event = (1, 10, 20, 0.5)
            with self.assertRaises(sqlite3.IntegrityError):
                save_generated_signal(
                    path, generation_id, 3840, "signals/signal.npz", "plots/signal.png",
                    [event, event], None, 0,
                )
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute("SELECT * FROM eda_signal").fetchall(), [])
                self.assertEqual(reader.execute("SELECT * FROM ground_truth_scr_event").fetchall(), [])
                self.assertEqual(reader.execute(
                    "SELECT status FROM generation WHERE generation_id = ?", (generation_id,),
                ).fetchone()[0], "IN_PROGRESS")
            signal_id = save_generated_signal(
                path, generation_id, 3840, "signals/signal.npz", "plots/signal.png",
                [event], None, 0,
            )
            with open_database(path, read_only=True) as reader:
                self.assertEqual(reader.execute(
                    "SELECT event_number, peak_sample_gt FROM ground_truth_scr_event WHERE signal_id = ?",
                    (signal_id,),
                ).fetchall(), [(1, 20)])
                self.assertEqual(reader.execute(
                    "SELECT g.status, (SELECT COUNT(*) FROM ground_truth_scr_event AS gt "
                    "JOIN eda_signal AS s USING(signal_id) WHERE s.generation_id=g.generation_id) "
                    "FROM generation AS g WHERE generation_id = ?",
                    (generation_id,),
                ).fetchone(), ("COMPLETED", 1))
                self.assertEqual(reader.execute("PRAGMA foreign_key_check").fetchall(), [])


class VariableDatasetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.database_path = Path(self.temporary_directory.name) / "dataset.sqlite3"
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(self.database_path)

    def test_plans_more_than_100_signals_and_variable_scenario_counts(self) -> None:
        for counts in ([20] * 10, [1, 2, 4]):
            with self.subTest(counts=counts):
                path = self.database_path.parent / f"dataset_{len(counts)}.sqlite3"
                with contextlib.redirect_stdout(io.StringIO()):
                    initialize_database(path)
                scenarios = [dict(scenario, planned_signal_count=count)
                             for scenario, count in zip(SCENARIOS, counts)]
                self.assertEqual(save_scenarios(path, scenarios), (len(counts), 0))
                self.assertEqual(save_scenarios(path, scenarios), (0, len(counts)))
                self.assertEqual(len(create_missing_generations(path)), sum(counts))
                self.assertEqual(create_missing_generations(path), [])
                with open_database(path, read_only=True) as connection:
                    self.assertEqual(connection.execute(
                        "SELECT COUNT(*) FROM generation GROUP BY edart_configuration_id "
                        "ORDER BY edart_configuration_id"
                    ).fetchall(), [(count,) for count in counts])
                    self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_empty_scenario_list_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "almeno uno scenario"):
            save_scenarios(self.database_path, [])

    def test_nonpositive_counts_are_rejected_atomically(self) -> None:
        for count in (0, -1):
            with self.subTest(count=count):
                with self.assertRaises(sqlite3.IntegrityError):
                    save_scenarios(self.database_path, [SCENARIOS[0],
                        dict(SCENARIOS[1], planned_signal_count=count)])
                with open_database(self.database_path, read_only=True) as connection:
                    self.assertEqual(connection.execute(
                        "SELECT COUNT(*) FROM edart_configuration"
                    ).fetchone()[0], 0)

    def test_existing_scenario_changes_leave_database_unchanged(self) -> None:
        save_scenarios(self.database_path, [SCENARIOS[0]])
        before = self.database_path.read_bytes()
        with self.assertRaisesRegex(ValueError, "nuovo database"):
            save_scenarios(self.database_path, [SCENARIOS[1],
                dict(SCENARIOS[0], planned_signal_count=20)])
        self.assertEqual(self.database_path.read_bytes(), before)

    def test_validator_rejects_database_without_scenarios(self) -> None:
        with self.assertRaisesRegex(ValueError, "non contiene scenari"):
            validate_dataset(self.database_path)

    def test_real_generation_and_validation_use_each_scenario_count(self) -> None:
        scenarios = [dict(SCENARIOS[0], planned_signal_count=1),
                     dict(SCENARIOS[1], planned_signal_count=2)]
        save_scenarios(self.database_path, scenarios)
        for generation_id in create_missing_generations(self.database_path):
            generate_and_store_signal(self.database_path, generation_id)
        before = self.database_path.read_bytes()
        self.assertEqual(validate_dataset(self.database_path),
                         {"configurazioni": 2, "generazioni": 3, "segnali": 3})
        self.assertEqual(self.database_path.read_bytes(), before)
        with open_database(self.database_path) as connection:
            connection.execute(
                "UPDATE edart_configuration SET planned_signal_count = 2 "
                "WHERE edart_configuration_id = 1"
            )
        with self.assertRaisesRegex(ValueError, "attese: 4"):
            validate_dataset(self.database_path)
        with open_database(self.database_path) as connection:
            connection.execute(
                "UPDATE edart_configuration SET planned_signal_count = 1 "
                "WHERE edart_configuration_id = 2"
            )
        with self.assertRaisesRegex(ValueError, "Indici di generazione"):
            validate_dataset(self.database_path)


if __name__ == "__main__":
    unittest.main()
