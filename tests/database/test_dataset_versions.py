"""Versioni indipendenti, lettura Excel e generazione reale con EDArt."""

import argparse
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from eda_benchmark.data_management.dataset import dataset_paths
from eda_benchmark.data_management.dataset.dataset_paths import DatasetPaths, add_dataset_arguments, parse_dataset_arguments
from eda_benchmark.data_management.dataset.dataset_versions import prepare_dataset, read_manifest
from eda_benchmark.data_management.dataset.scenario_workbook import SCENARIO_COLUMNS, read_scenarios, scenarios_fingerprint
from eda_benchmark.data_management.dataset.generate_and_store_signal import generate_pending_signals
from eda_benchmark.data_management.dataset.validate_dataset import validate_dataset
from eda_benchmark.data_management.dataset.export_ground_truth import export_ground_truth
from eda_benchmark.data_management.benchmark.init_tool_database import initialize_tool_database
from eda_benchmark.data_management.benchmark.insert_tool_configurations import insert_tool_configurations
from eda_benchmark.data_management.function_db.function_db import load_configurations, open_database, plan_tool_signals
from eda_benchmark.pipelines.common_tool.run_tool_benchmark import run_benchmark
from eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation import run_matching_evaluation
from eda_benchmark.evaluation.tool_evaluation.export_evaluations_csv import export_evaluations_csv


def scenario(code="TEST_A", signals=1, rate=32.0):
    return dict(zip(SCENARIO_COLUMNS, (code, "Scenario di prova", signals, 40.0, rate, 6.0, None, None)))


def write_scenarios(path, scenarios):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Scenari"
    sheet.append(SCENARIO_COLUMNS)
    for row in scenarios:
        sheet.append([row[name] for name in SCENARIO_COLUMNS])
    workbook.save(path)
    workbook.close()


class DatasetVersionsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.excel = self.root / "Scenari.xlsx"
        self.rows = [scenario(), scenario("TEST_B", rate=16.0)]
        write_scenarios(self.excel, self.rows)

    def prepare(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return prepare_dataset(self.excel, self.root)

    def test_new_values_create_next_version_without_touching_previous(self):
        first, created = self.prepare()
        self.assertTrue(created)
        self.assertEqual(first.name, "dataset1")
        original = hashlib.sha256(first.database.read_bytes()).hexdigest()
        original_copy = (first.directory / "scenari.xlsx").read_bytes()
        self.rows[0]["numero_segnali_previsti"] = 3
        write_scenarios(self.excel, self.rows)
        second, created = self.prepare()
        self.assertTrue(created)
        self.assertEqual(second.name, "dataset2")
        self.assertEqual(read_manifest(second)["planned_signals"], 4)
        self.assertEqual(hashlib.sha256(first.database.read_bytes()).hexdigest(), original)
        self.assertEqual((first.directory / "scenari.xlsx").read_bytes(), original_copy)
        with open_database(second.database, read_only=True) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM segnale_eda").fetchone()[0], 0)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_format_and_row_order_do_not_create_a_version(self):
        first, _ = self.prepare()
        write_scenarios(self.excel, list(reversed(self.rows)))
        workbook = load_workbook(self.excel)
        workbook["Scenari"]["A2"].fill = PatternFill("solid", fgColor="FFFF00")
        workbook.save(self.excel)
        workbook.close()
        selected, created = self.prepare()
        self.assertFalse(created)
        self.assertEqual(selected, first)

    def test_reverting_to_old_values_creates_new_version_after_changed_latest(self):
        first, _ = self.prepare()
        changed = [scenario(signals=2)]
        write_scenarios(self.excel, changed)
        self.prepare()
        write_scenarios(self.excel, self.rows)
        third, created = self.prepare()
        self.assertTrue(created)
        self.assertEqual(third.number, 3)
        self.assertEqual(read_manifest(first)["scenarios_fingerprint"], read_manifest(third)["scenarios_fingerprint"])

    def test_removed_scenario_is_absent_only_in_new_dataset(self):
        first, _ = self.prepare()
        write_scenarios(self.excel, self.rows[:1])
        second, _ = self.prepare()
        for paths, expected in ((first, 2), (second, 1)):
            with open_database(paths.database, read_only=True) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM configurazione_edart").fetchone()[0], expected)

    def test_invalid_values_rejected_before_creating_directories(self):
        for key, value in [("numero_segnali_previsti", 0), ("numero_segnali_previsti", 1.5),
                           ("durata_s", -1), ("frequenza_campionamento_hz", False),
                           ("lambda_scr_s", "=2+2"), ("lambda_art_s", 0), ("snr_target_db", "NULL")]:
            with self.subTest(key=key, value=value):
                row = scenario()
                row[key] = value
                write_scenarios(self.excel, [row])
                with self.assertRaises(ValueError):
                    self.prepare()
                self.assertFalse((self.root / "data").exists())

    def test_empty_and_duplicate_scenarios_rejected(self):
        for rows in ([], [scenario(), scenario()]):
            write_scenarios(self.excel, rows)
            with self.assertRaises(ValueError):
                read_scenarios(self.excel)

    def test_zero_db_is_distinct_from_disabled_noise(self):
        without_noise = read_scenarios(self.excel)
        self.rows[0]["snr_target_db"] = 0
        write_scenarios(self.excel, self.rows)
        with_noise = read_scenarios(self.excel)
        self.assertNotEqual(scenarios_fingerprint(without_noise), scenarios_fingerprint(with_noise))
        self.assertEqual(with_noise[0]["snr_target_db"], 0.0)

    def test_existing_output_directories_are_never_reused(self):
        (self.root / "results/dataset1").mkdir(parents=True)
        sentinel = self.root / "results/dataset1/existing.txt"
        sentinel.write_text("conservare")
        paths, _ = self.prepare()
        self.assertEqual(paths.number, 2)
        self.assertEqual(sentinel.read_text(), "conservare")

    def test_modified_saved_snapshot_blocks_reuse(self):
        paths, _ = self.prepare()
        write_scenarios(paths.directory / "scenari.xlsx", [scenario(signals=2)])
        with self.assertRaisesRegex(ValueError, "copia degli scenari"):
            self.prepare()

    def test_cli_selects_database_and_scoped_destinations(self):
        paths, _ = self.prepare()
        parser = argparse.ArgumentParser()
        add_dataset_arguments(parser)
        parser.add_argument("--output", type=Path)
        with patch.object(dataset_paths, "PROJECT_ROOT", self.root), patch.object(sys, "argv", ["script", "--dataset", "1"]), contextlib.redirect_stdout(io.StringIO()):
            args = parse_dataset_arguments(parser, {"output": self.root / "outputs/valutazioni.csv"})
        self.assertEqual(args.database, paths.database)
        self.assertEqual(args.output, paths.outputs / "valutazioni.csv")
        with patch.object(dataset_paths, "PROJECT_ROOT", self.root):
            self.assertEqual(dataset_paths.scoped_output(paths.database, self.root / "results/figures/f1"), paths.results / "figures/f1")

    def test_cli_missing_invalid_or_conflicting_dataset_rejected(self):
        for options in (["--dataset", "99"], ["--dataset", "0"], ["--dataset", "1", "--database", "other.sqlite3"]):
            parser = argparse.ArgumentParser()
            add_dataset_arguments(parser)
            with self.subTest(options=options), patch.object(dataset_paths, "PROJECT_ROOT", self.root), patch.object(sys, "argv", ["script", *options]), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parse_dataset_arguments(parser)
            self.assertFalse((self.root / "data").exists())

    def test_real_edart_mixed_rates_export_and_neurokit_matching(self):
        paths, _ = self.prepare()
        with contextlib.redirect_stdout(io.StringIO()):
            generate_pending_signals(paths.database)
            initialize_tool_database(paths.database)
            insert_tool_configurations(paths.database)
        self.assertEqual(validate_dataset(paths.database), {"configurazioni": 2, "generazioni": 2, "segnali": 2})
        output = export_ground_truth(paths.database, paths.outputs / "Ground_Truth_SCR.xlsx")
        workbook = load_workbook(output, data_only=True)
        events = list(workbook["Eventi SCR GT"].iter_rows(min_row=2, values_only=True))
        self.assertEqual(workbook["Segnali"].max_row, 3)
        for row in events:
            self.assertEqual(row[10], row[5] / row[8])
            self.assertEqual(row[11], row[6] / row[8])
        workbook.close()
        configurations = load_configurations(paths.database, ("NEUROKIT2",))
        plan = plan_tool_signals(paths.database, configurations, [1, 2])
        self.assertEqual(sorted(len(selected) for _, selected in plan), [1, 1])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_benchmark(paths.database, ("NEUROKIT2",), paths.results / "tool_outputs"), 0)
            result = run_matching_evaluation(paths.database)[2]
        self.assertEqual(result.evaluations, 2)
        summary = export_evaluations_csv(paths.database, paths.outputs / "valutazioni.csv")
        self.assertEqual(summary.rows, 2)
        with open_database(paths.database, read_only=True) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
            stored = connection.execute("SELECT percorso_output FROM esecuzione_tool").fetchall()
            self.assertTrue(all("dataset1" in row[0] for row in stored))

    def test_zero_event_signal_is_present_in_gt_export(self):
        from eda_benchmark.data_management.function_db.function_db import create_missing_generations, save_generated_signal
        write_scenarios(self.excel, [scenario()])
        paths, _ = self.prepare()
        generation = create_missing_generations(paths.database)[0]
        save_generated_signal(paths.database, generation, 1280, "signals/zero.npz", "plots/zero.png", [], None, 0)
        output = export_ground_truth(paths.database, paths.outputs / "Ground_Truth_SCR.xlsx")
        workbook = load_workbook(output, data_only=True)
        self.assertEqual(workbook["Eventi SCR GT"].max_row, 1)
        self.assertEqual(workbook["Segnali"]["L2"].value, 0)
        workbook.close()

    def test_corrupt_gt_count_is_not_exported_as_valid(self):
        from eda_benchmark.data_management.function_db.function_db import create_missing_generations, save_generated_signal
        write_scenarios(self.excel, [scenario()])
        paths, _ = self.prepare()
        generation = create_missing_generations(paths.database)[0]
        save_generated_signal(paths.database, generation, 1280, "signals/zero.npz", "plots/zero.png", [], None, 0)
        with open_database(paths.database) as connection:
            connection.execute("UPDATE generazione SET numero_scr_effettivo=1")
        output = paths.outputs / "Ground_Truth_SCR.xlsx"
        with self.assertRaisesRegex(ValueError, "Conteggi"):
            export_ground_truth(paths.database, output)
        self.assertFalse(output.exists())

    def test_completed_generation_request_does_not_change_dataset_state(self):
        import importlib
        from eda_benchmark.data_management.function_db.function_db import create_missing_generations, save_generated_signal
        module = importlib.import_module("eda_benchmark.data_management.dataset.generate_and_store_signal")
        write_scenarios(self.excel, [scenario()])
        paths, _ = self.prepare()
        generation = create_missing_generations(paths.database)[0]
        save_generated_signal(paths.database, generation, 1280, "signals/zero.npz", "plots/zero.png", [], None, 0)
        manifest = (paths.directory / "dataset.json").read_bytes()
        database = hashlib.sha256(paths.database.read_bytes()).hexdigest()
        arguments = argparse.Namespace(database=paths.database, generation_id=generation)
        with patch.object(module, "parse_arguments", return_value=arguments), patch.object(module, "paths_from_database", return_value=paths):
            with self.assertRaisesRegex(ValueError, "COMPLETATA"):
                module.main()
        self.assertEqual((paths.directory / "dataset.json").read_bytes(), manifest)
        self.assertEqual(hashlib.sha256(paths.database.read_bytes()).hexdigest(), database)


if __name__ == "__main__":
    unittest.main()
