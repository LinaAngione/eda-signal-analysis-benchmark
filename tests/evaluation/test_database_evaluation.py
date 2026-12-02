"""Test dell'applicazione del matching alle esecuzioni salvate in SQLite."""

from __future__ import annotations

import contextlib
import io
import os
import runpy
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from openpyxl import load_workbook


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIRECTORY = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.benchmark.init_tool_database import (  # noqa: E402
    initialize_tool_database,
)
from eda_benchmark.data_management.benchmark.insert_matching_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
    DEFAULT_PEAK_TOLERANCE_SECONDS,
)
from eda_benchmark.data_management.dataset.init_database import (  # noqa: E402
    initialize_database,
)
from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import (  # noqa: E402
    LIU_HARALICK_STRATEGY,
)
from eda_benchmark.evaluation.tool_evaluation.export_evaluations_excel import (  # noqa: E402
    export_evaluations_excel,
)
from eda_benchmark.evaluation.tool_evaluation.export_execution_times_excel import (  # noqa: E402
    export_execution_times_excel,
)
from eda_benchmark.evaluation.tool_evaluation.generate_excel_reports import (  # noqa: E402
    REPORT_FILES, generate_excel_reports, generate_peak_amplitude_report,
)
from eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation import (  # noqa: E402
    apply_evaluation_configuration,
    run_matching_evaluation,
)
from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import match_events_one_to_one  # noqa: E402
from eda_benchmark.evaluation.matching_evaluation.plot_matching import (  # noqa: E402
    create_matching_plots,
    load_saved_matchings,
    matching_plots_directory,
)
from eda_benchmark.evaluation.tool_evaluation import plot_bland_altman  # noqa: E402
from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    load_matched_event_pairs,
    load_evaluation_views,
    load_report_evaluation,
)


class DatabaseEvaluationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = (
            Path(self.temporary_directory.name) / "eda_dataset.sqlite3"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(self.database_path)
            initialize_tool_database(self.database_path)
        self._insert_completed_execution()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _insert_completed_execution(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO edart_configuration (
                    edart_configuration_id, scenario_code, description,
                    planned_signal_count, lambda_scr_s, duration_s,
                    sampling_rate_hz
                ) VALUES (1, 'TEST', 'Scenario di test', 1, 10, 120, 32)
                """
            )
            connection.execute(
                """
                INSERT INTO generation (
                    generation_id, edart_configuration_id, generation_index, seed,
                    generated_at,
                    actual_artifact_count, status
                ) VALUES (1, 1, 1, 1234, '2026-09-21T12:00:00', 0,
                          'COMPLETED')
                """
            )
            connection.execute(
                """
                INSERT INTO eda_signal (
                    signal_id, generation_id, sample_count,
                    file_path
                ) VALUES (1, 1, 100, 'signals/test.npz')
                """
            )
            connection.executemany(
                """
                INSERT INTO ground_truth_scr_event (
                    ground_truth_event_id, signal_id, event_number, driver_sample,
                    peak_sample_gt, amplitude_gt_us
                ) VALUES (?, 1, ?, ?, ?, ?)
                """,
                [
                    (1, 1, 10, 20, 0.5),
                    (2, 2, 30, 40, 0.4),
                ],
            )
            tool_id = connection.execute(
                "SELECT tool_id FROM eda_tool WHERE tool_code = 'NEUROKIT2'"
            ).fetchone()[0]
            tool_configuration_id = connection.execute(
                """
                INSERT INTO tool_configuration (
                    tool_id, configuration_name, tool_version, algorithm,
                    sampling_rate_hz, peak_field, amplitude_field
                ) VALUES (?, 'test', 'test', 'test', 32,
                          'SCR_Peaks', 'SCR_Amplitude')
                """,
                (tool_id,),
            ).lastrowid
            execution_id = connection.execute(
                """
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, started_at, finished_at,
                    execution_time_ms, status
                ) VALUES (1, ?, '2026-09-21T12:01:00',
                          '2026-09-21T12:01:01', 10, 'COMPLETED')
                """,
                (tool_configuration_id,),
            ).lastrowid
            connection.executemany(
                """
                INSERT INTO detected_scr_event (
                    execution_id, event_number,
                    peak_sample, amplitude_us
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (execution_id, 1, 21, 0.6),
                    (execution_id, 2, 56, 0.3),
                    (execution_id, 3, 90, 0.2),
                ],
            )

    def test_execution_times_export_without_matching_preserves_repetitions_and_nulls(self):
        result = self.database_path.parent / "result.json"
        result.write_text('{"tool":{"pipeline":{"timing_scope":"signal_processing_only"}}}',
                          encoding="utf-8")
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE tool_execution SET output_path = ?", (str(result),))
            connection.execute("""
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, repetition_number, started_at,
                    finished_at, execution_time_ms, status, output_path
                ) SELECT signal_id, tool_configuration_id, 2, started_at, finished_at,
                         0, status, output_path FROM tool_execution
                """)
            connection.execute("""
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, repetition_number, started_at,
                    finished_at, status, error_message
                ) SELECT signal_id, tool_configuration_id, 3, started_at, finished_at,
                         'FAILED', 'errore test' FROM tool_execution LIMIT 1
                """)
            connection.execute("""
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, repetition_number, started_at, status
                ) SELECT signal_id, tool_configuration_id, 4, started_at, 'IN_PROGRESS'
                  FROM tool_execution LIMIT 1
                """)
        before = self.database_path.read_bytes()
        with patch("eda_benchmark.evaluation.tool_evaluation.export_execution_times_excel.report_directory",
                   return_value=self.database_path.parent):
            output = export_execution_times_excel(self.database_path)
        self.assertEqual(output, self.database_path.parent / "execution_times" / "Tempi_esecuzione.xlsx")
        self.assertEqual(self.database_path.read_bytes(), before)
        workbook = load_workbook(output, data_only=True)
        try:
            detail = list(workbook["Esecuzioni"].values)
            self.assertEqual(detail[0], (
                "execution_id", "signal_id", "scenario_code", "tool_name",
                "algorithm", "sampling_rate_hz", "execution_time_ms",
                "started_at", "finished_at",
            ))
            rows = [dict(zip(detail[0], row)) for row in detail[1:]]
            self.assertEqual(len(rows), 4)
            self.assertEqual([r["execution_time_ms"] for r in rows], [10, 0, None, None])
            summary = list(workbook["Riepilogo"].values)
            groups = {row[5]: row for row in summary[1:]}
            self.assertEqual(groups["signal_processing_only"][6:12], (2, 2, 5, 5, 0, 10))
            self.assertAlmostEqual(groups["signal_processing_only"][12], 50 ** 0.5)
            self.assertEqual(groups["non_disponibile"][6:9], (2, 0, None))
        finally:
            workbook.close()
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaises(FileExistsError):
            export_execution_times_excel(self.database_path, output)
        export_execution_times_excel(self.database_path, output, overwrite=True)
        with self.assertRaises(ValueError):
            export_execution_times_excel(self.database_path, self.database_path, overwrite=True)

    def test_execution_times_empty_database_does_not_create_excel(self):
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM tool_execution")
        output = self.database_path.parent / "empty.xlsx"
        with self.assertRaisesRegex(ValueError, "Nessuna esecuzione"):
            export_execution_times_excel(self.database_path, output)
        self.assertFalse(output.exists())

    def test_peak_with_missing_amplitude_is_matched_by_position(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE detected_scr_event SET amplitude_us=NULL WHERE peak_sample=21")
        _, _, result = run_matching_evaluation(self.database_path)
        self.assertEqual((result.matches, result.false_positives, result.false_negatives), (2, 1, 0))
        pairs = load_matched_event_pairs(self.database_path)
        self.assertIsNone(pairs[0]["amplitude_error_us"])
        self.assertAlmostEqual(pairs[0]["peak_error_s"], 1 / 32)
        with contextlib.closing(self.connect()) as connection:
            metrics = connection.execute(
                "SELECT true_positives, matched_amplitude_count, amplitude_mae_us "
                "FROM evaluation_metrics_view"
            ).fetchone()
        self.assertEqual(metrics[:2], (2, 1))
        self.assertAlmostEqual(metrics[2], 0.1)

    def test_registers_and_applies_configuration_idempotently(self) -> None:
        config_id, created, summary = run_matching_evaluation(self.database_path)
        self.assertTrue(created)
        self.assertEqual(summary.evaluations, 1)
        self.assertEqual(summary.matches, 2)
        self.assertEqual(summary.false_positives, 1)
        self.assertEqual(summary.false_negatives, 0)

        second_id, second_created, second_summary = run_matching_evaluation(
            self.database_path
        )
        self.assertEqual(second_id, config_id)
        self.assertFalse(second_created)
        self.assertEqual(second_summary, summary)

        with contextlib.closing(self.connect()) as connection:
            configuration = connection.execute(
                """
                SELECT name, peak_tolerance_s, matching_strategy
                FROM evaluation_configuration
                """
            ).fetchone()
            counts = connection.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM evaluation_configuration),
                    (SELECT COUNT(*) FROM execution_evaluation),
                    (SELECT COUNT(*) FROM event_match)
                """
            ).fetchone()
            metrics = connection.execute(
                """
                SELECT true_positives, false_positives, false_negatives,
                       precision, recall, f1_score
                FROM evaluation_metrics_view
                """
            ).fetchone()

        self.assertEqual(configuration[0], DEFAULT_EVALUATION_NAME)
        self.assertEqual(configuration[1], DEFAULT_PEAK_TOLERANCE_SECONDS)
        self.assertEqual(configuration[2], LIU_HARALICK_STRATEGY)
        self.assertEqual(counts, (1, 1, 2))
        self.assertEqual(metrics[:3], (2, 1, 0))
        self.assertAlmostEqual(metrics[3], 2 / 3)
        self.assertEqual(metrics[4], 1.0)
        self.assertEqual(metrics[5], 0.8)

    def test_failure_on_second_evaluation_rolls_back_entire_batch(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            second_id = connection.execute(
                """
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, repetition_number,
                    started_at, finished_at, execution_time_ms, status
                ) SELECT signal_id, tool_configuration_id, 2,
                         started_at, finished_at, execution_time_ms, status
                  FROM tool_execution WHERE execution_id = 1
                """
            ).lastrowid
            connection.execute(
                """
                INSERT INTO detected_scr_event (
                    execution_id, event_number, peak_sample, amplitude_us
                ) SELECT ?, event_number, peak_sample, amplitude_us
                  FROM detected_scr_event WHERE execution_id = 1
                """,
                (second_id,),
            )
        run_matching_evaluation(self.database_path)
        with contextlib.closing(self.connect()) as connection, connection:
            evaluations_before = connection.execute(
                "SELECT * FROM execution_evaluation ORDER BY evaluation_id"
            ).fetchall()
            pairs_before = connection.execute(
                "SELECT * FROM event_match ORDER BY match_id"
            ).fetchall()

        calls = 0

        def fail_second(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ValueError("seconda valutazione interrotta")
            return match_events_one_to_one(*args)

        with patch(
            "eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation.match_events_one_to_one",
            side_effect=fail_second,
        ), self.assertRaisesRegex(ValueError, "seconda valutazione"):
            apply_evaluation_configuration(self.database_path)
        self.assertEqual(calls, 2)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute(
                "SELECT * FROM execution_evaluation ORDER BY evaluation_id"
            ).fetchall(), evaluations_before)
            self.assertEqual(connection.execute(
                "SELECT * FROM event_match ORDER BY match_id"
            ).fetchall(), pairs_before)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def _write_signal_npz_for_plot(self) -> None:
        signal_path = self.database_path.parent / "signals" / "test.npz"
        signal_path.parent.mkdir(exist_ok=True)
        samples = np.arange(100, dtype=float)
        phasic = (
            0.5 * np.exp(-((samples - 20) / 5) ** 2)
            + 0.4 * np.exp(-((samples - 40) / 5) ** 2)
        )
        np.savez_compressed(signal_path, observed_eda=1.0 + phasic, phasic_gt=phasic)

    def test_plots_stored_pairs_without_recomputing_or_changing_database(self) -> None:
        run_matching_evaluation(self.database_path)
        self._write_signal_npz_for_plot()
        with contextlib.closing(self.connect()) as connection, connection:
            # Conserva una sola coppia, anche se il matching ne troverebbe due.
            connection.execute("DELETE FROM event_match WHERE ground_truth_event_id = 1")
            stored_pairs = connection.execute(
                "SELECT ground_truth_event_id, detected_event_id FROM event_match"
            ).fetchall()
        original_bytes = self.database_path.read_bytes()

        matchings = load_saved_matchings(self.database_path)
        self.assertEqual(len(matchings), 1)
        self.assertEqual(matchings[0].pairs, tuple(stored_pairs))
        self.assertEqual(len(matchings[0].ground_truth), 2)
        self.assertEqual(len(matchings[0].detections), 3)
        output_directory = self.database_path.parent / "plots"
        paths = create_matching_plots(self.database_path, output_directory)

        self.assertEqual(len(paths), 1)
        self.assertEqual(paths[0].parent, output_directory / "signal_0001")
        with Image.open(paths[0]) as image:
            self.assertEqual(image.format, "PNG")
            self.assertGreaterEqual(image.width, 2000)
            image.verify()
        self.assertEqual(self.database_path.read_bytes(), original_bytes)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_plots_evaluation_without_matched_pairs(self) -> None:
        run_matching_evaluation(self.database_path)
        self._write_signal_npz_for_plot()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM event_match")
        matching = load_saved_matchings(self.database_path)[0]
        self.assertEqual(matching.pairs, ())
        paths = create_matching_plots(
            self.database_path, self.database_path.parent / "plots",
        )
        self.assertEqual(len(paths), 1)
        self.assertTrue(paths[0].is_file())

    def test_matching_plot_defaults_follow_dataset_and_saved_evaluation(self) -> None:
        run_matching_evaluation(self.database_path)
        self._write_signal_npz_for_plot()
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE evaluation_configuration SET name='PROVA_0_5S', peak_tolerance_s=0.5")
        original = self.database_path.read_bytes()
        root = self.database_path.parent / "workspace"
        with patch("eda_benchmark.utils.paths.PROJECT_ROOT", root):
            paths = create_matching_plots(self.database_path)
            expected = root / "outputs/matching" / self.database_path.parent.name
            self.assertEqual(paths[0].parent, expected / "signal_0001")
            sibling = self.database_path.with_stem("eda_dataset_en_position_matching")
            self.assertEqual(matching_plots_directory(sibling), expected.with_name(expected.name + "_position_matching"))
            renamed_database = root / "data/generated/230_segnali_seed_casuali/eda_dataset_230.sqlite3"
            with patch("eda_benchmark.utils.paths.DEFAULT_DATABASE_PATH", renamed_database):
                self.assertEqual(matching_plots_directory(renamed_database),
                                 root / "outputs/matching/230_segnali_seed_casuali_position_matching")
            self.assertEqual(matching_plots_directory(root / "data/generated/prova_0_7s/db.sqlite3"), root / "outputs/matching/prova_0_7s")
        self.assertEqual(self.database_path.read_bytes(), original)

    def test_matching_plot_filters_do_not_include_other_evaluations(self) -> None:
        run_matching_evaluation(self.database_path)
        matching = load_saved_matchings(self.database_path)[0]
        filtered = load_saved_matchings(
            self.database_path, signal_id=1,
            tool_configuration_id=matching.tool_configuration_id,
        )
        self.assertEqual(filtered, [matching])
        with self.assertRaisesRegex(ValueError, "Nessuna valutazione salvata"):
            load_saved_matchings(self.database_path, signal_id=999)
        with self.assertRaisesRegex(ValueError, "Nessuna valutazione salvata"):
            load_saved_matchings(self.database_path, tool_configuration_id=999)

    def test_evaluation_script_creates_plots_after_saving_matching(self) -> None:
        self._write_signal_npz_for_plot()
        output_directory = self.database_path.parent / "plots"
        script = (SRC_DIRECTORY / "eda_benchmark" / "evaluation"
                  / "matching_evaluation" / "run_matching_evaluation.py")
        with patch.object(sys, "argv", [
            str(script), "--database", str(self.database_path),
            "--plots-directory", str(output_directory),
        ]), contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(script), run_name="__main__")
        self.assertEqual(len(list((output_directory / "signal_0001").glob("*.png"))), 1)
        self.assertEqual(len(load_saved_matchings(self.database_path)[0].pairs), 2)

    def _insert_second_signal_for_bland_altman(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute(
                "INSERT INTO edart_configuration "
                "SELECT 2, 'TEST_2', 'Secondo scenario', 1, lambda_scr_s, "
                "lambda_art_s, target_snr_db, duration_s, sampling_rate_hz "
                "FROM edart_configuration WHERE edart_configuration_id = 1"
            )
            connection.execute(
                "INSERT INTO generation (generation_id, edart_configuration_id, "
                "generation_index, seed, generated_at, status) "
                "VALUES (2, 2, 1, 1235, '2026-09-21T12:00:00', 'COMPLETED')"
            )
            connection.execute(
                "INSERT INTO eda_signal (signal_id, generation_id, sample_count, "
                "file_path) VALUES (2, 2, 100, 'signals/test2.npz')"
            )
            connection.executemany(
                "INSERT INTO ground_truth_scr_event (ground_truth_event_id, signal_id, event_number, "
                "driver_sample, peak_sample_gt, amplitude_gt_us) "
                "VALUES (?, 2, ?, ?, ?, 0.5)",
                [(101, 1, 54, 64), (102, 2, 86, 96)],
            )
            execution_id = connection.execute(
                "INSERT INTO tool_execution (signal_id, tool_configuration_id, started_at, "
                "finished_at, execution_time_ms, status) "
                "SELECT 2, tool_configuration_id, started_at, finished_at, execution_time_ms, "
                "status FROM tool_execution WHERE signal_id = 1"
            ).lastrowid
            connection.execute(
                "INSERT INTO detected_scr_event (execution_id, event_number, "
                "peak_sample, amplitude_us) VALUES (?, 1, 67, 0.6)",
                (execution_id,),
            )

    def _add_second_match_in_second_scenario(self) -> None:
        self._insert_second_signal_for_bland_altman()
        with contextlib.closing(self.connect()) as connection, connection:
            execution_id = connection.execute("SELECT execution_id FROM tool_execution WHERE signal_id=2").fetchone()[0]
            connection.execute("INSERT INTO detected_scr_event (execution_id,event_number,peak_sample,amplitude_us) VALUES (?,2,96,0.8)", (execution_id,))

    def _add_second_signal_in_each_scenario(self) -> None:
        self._add_second_match_in_second_scenario()
        with contextlib.closing(self.connect()) as connection, connection:
            for source, target in [(1, 3), (2, 4)]:
                connection.execute(
                    "INSERT INTO generation (generation_id,edart_configuration_id,generation_index,seed,generated_at,status) "
                    "SELECT ?,edart_configuration_id,2,seed+10,generated_at,status FROM generation WHERE generation_id=?",
                    (target, source),
                )
                connection.execute(
                    "INSERT INTO eda_signal (signal_id,generation_id,sample_count,file_path) "
                    "SELECT ?,?,sample_count,? FROM eda_signal WHERE signal_id=?",
                    (target, target, f"signals/test{target}.npz", source),
                )
                connection.execute(
                    "INSERT INTO ground_truth_scr_event (signal_id,event_number,driver_sample,peak_sample_gt,amplitude_gt_us) "
                    "SELECT ?,event_number,driver_sample,peak_sample_gt,amplitude_gt_us FROM ground_truth_scr_event WHERE signal_id=?",
                    (target, source),
                )
                execution = connection.execute(
                    "INSERT INTO tool_execution (signal_id,tool_configuration_id,started_at,finished_at,execution_time_ms,status) "
                    "SELECT ?,tool_configuration_id,started_at,finished_at,execution_time_ms,status FROM tool_execution WHERE signal_id=?",
                    (target, source),
                ).lastrowid
                connection.execute(
                    "INSERT INTO detected_scr_event (execution_id,event_number,peak_sample,amplitude_us) "
                    "SELECT ?,event_number,peak_sample,amplitude_us FROM detected_scr_event "
                    "JOIN tool_execution USING (execution_id) WHERE signal_id=?",
                    (execution, source),
                )

            connection.execute("UPDATE tool_execution SET native_scr_count = CASE WHEN signal_id IN (1,3) THEN 4 ELSE 2 END")

    def test_count_bland_altman_uses_native_counts_per_scenario(self) -> None:
        self._add_second_signal_in_each_scenario()
        run_matching_evaluation(self.database_path)
        before = self.database_path.read_bytes()
        with patch.object(plot_bland_altman, "mean_diff_plot", wraps=plot_bland_altman.mean_diff_plot) as draw:
            paths = plot_bland_altman.create_bland_altman_plots(
                self.database_path, self.database_path.parent / "counts", by_scenario=True,
            )
        self.assertEqual(len(paths), 2)
        self.assertEqual([p.name.rsplit("_scenario_", 1)[1] for p in paths], ["1.png", "2.png"])
        # Four native peaks, three retained events and two matches.
        np.testing.assert_array_equal(draw.call_args_list[0].args[0], [4, 4])
        np.testing.assert_array_equal(draw.call_args_list[0].args[1], [2, 2])
        np.testing.assert_array_equal(draw.call_args_list[1].args[0], [2, 2])
        np.testing.assert_array_equal(draw.call_args_list[1].args[1], [2, 2])
        self.assertEqual(self.database_path.read_bytes(), before)
        self.assertIn("2 segnali", draw.call_args_list[0].kwargs["ax"].get_title())
        aggregate = plot_bland_altman.create_bland_altman_plots(self.database_path, self.database_path.parent / "counts")
        self.assertEqual(len(aggregate), 1)

    def test_count_bland_altman_requires_two_signals_per_scenario(self) -> None:
        self._insert_second_signal_for_bland_altman()
        run_matching_evaluation(self.database_path)
        with self.assertRaisesRegex(ValueError, "scenario 1.*meno di due segnali"):
            plot_bland_altman.create_bland_altman_plots(
                self.database_path, self.database_path.parent / "counts", by_scenario=True,
            )

    def test_time_bland_altman_keeps_each_match_and_separates_scenarios(self) -> None:
        self._add_second_match_in_second_scenario()
        run_matching_evaluation(self.database_path)
        before = self.database_path.read_bytes()
        with patch.object(plot_bland_altman, "mean_diff_plot", wraps=plot_bland_altman.mean_diff_plot) as draw:
            paths = plot_bland_altman.create_time_bland_altman_plots(self.database_path, self.database_path.parent / "plots")
        self.assertEqual(len(paths), 2)
        self.assertEqual([p.name.rsplit("_scenario_",1)[1] for p in paths], ["1.png","2.png"])
        np.testing.assert_allclose(draw.call_args_list[0].args[0], [21/32,56/32])
        np.testing.assert_allclose(draw.call_args_list[0].args[1], [20/32,40/32])
        np.testing.assert_allclose(draw.call_args_list[1].args[0], [67/32,96/32])
        np.testing.assert_allclose(draw.call_args_list[1].args[1], [64/32,96/32])
        axis = draw.call_args_list[0].kwargs["ax"]
        np.testing.assert_allclose(axis.collections[0].get_offsets()[:,1], [1/32,16/32])
        self.assertIn("2 match di 1 segnale", axis.get_title())
        self.assertEqual(self.database_path.read_bytes(), before)
        for p in paths:
            with Image.open(p) as image: image.verify()

    def test_time_bland_altman_preserves_opposite_signed_errors(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE detected_scr_event SET peak_sample=39 WHERE event_number=2")
        run_matching_evaluation(self.database_path)
        with patch.object(plot_bland_altman,"mean_diff_plot",wraps=plot_bland_altman.mean_diff_plot) as draw:
            plot_bland_altman.create_time_bland_altman_plots(self.database_path,self.database_path.parent/"plots")
        differences=draw.call_args.args[0]-draw.call_args.args[1]
        np.testing.assert_allclose(differences,[1/32,-1/32])
        self.assertEqual(len(differences),2)

    def test_time_bland_altman_uses_actual_sampling_rate(self) -> None:
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE edart_configuration SET sampling_rate_hz=64")
            connection.execute("UPDATE tool_configuration SET sampling_rate_hz=64")
        run_matching_evaluation(self.database_path)
        with patch.object(plot_bland_altman,"mean_diff_plot",wraps=plot_bland_altman.mean_diff_plot) as draw:
            plot_bland_altman.create_time_bland_altman_plots(self.database_path,self.database_path.parent/"plots")
        np.testing.assert_allclose(draw.call_args.args[0],[21/64,56/64])
        np.testing.assert_allclose(draw.call_args.args[1],[20/64,40/64])

    def test_bland_altman_requires_two_matches_per_scenario(self) -> None:
        self._insert_second_signal_for_bland_altman()
        run_matching_evaluation(self.database_path)
        for function in [plot_bland_altman.create_time_bland_altman_plots,plot_bland_altman.create_amplitude_bland_altman_plots]:
            with self.assertRaisesRegex(ValueError,"scenario 2.*meno di due match"):
                function(self.database_path,self.database_path.parent/"plots")

    def test_amplitude_bland_altman_keeps_native_values_of_same_matches(self) -> None:
        self._add_second_match_in_second_scenario()
        run_matching_evaluation(self.database_path)
        with patch.object(plot_bland_altman,"mean_diff_plot",wraps=plot_bland_altman.mean_diff_plot) as draw:
            paths=plot_bland_altman.create_amplitude_bland_altman_plots(self.database_path,self.database_path.parent/"plots")
        self.assertEqual(len(paths),2)
        np.testing.assert_allclose(draw.call_args_list[0].args[0],[0.6,0.3])
        np.testing.assert_allclose(draw.call_args_list[0].args[1],[0.5,0.4])
        np.testing.assert_allclose(draw.call_args_list[1].args[0],[0.6,0.8])
        np.testing.assert_allclose(draw.call_args_list[1].args[1],[0.5,0.5])
        self.assertNotEqual(draw.call_args_list[0].kwargs["scatter_kwds"]["color"],draw.call_args_list[1].kwargs["scatter_kwds"]["color"])

    def test_amplitude_bland_altman_filters_missing_amplitudes_only(self) -> None:
        run_matching_evaluation(self.database_path)
        rows = [dict(row) for row in load_matched_event_pairs(self.database_path)]
        rows[0]["amplitude_tool_us"] = None
        with patch.object(plot_bland_altman, "load_matched_event_pairs", return_value=rows):
            with self.assertRaisesRegex(ValueError,"meno di due match validi"):
                plot_bland_altman.create_amplitude_bland_altman_plots(self.database_path,self.database_path.parent/"plots")
            self.assertEqual(len(plot_bland_altman.create_time_bland_altman_plots(self.database_path,self.database_path.parent/"plots")),1)

    def test_matched_pairs_loader_returns_raw_values_and_filters_evaluation(self) -> None:
        self._add_second_match_in_second_scenario()
        run_matching_evaluation(self.database_path)
        rows=load_matched_event_pairs(self.database_path)
        self.assertEqual(len(rows),4)
        self.assertEqual([r["edart_configuration_id"] for r in rows],[1,1,2,2])
        self.assertEqual([r["peak_sample_tool"] for r in rows],[21,56,67,96])
        self.assertEqual(len({r["match_id"] for r in rows}),4)
        self.assertEqual(load_matched_event_pairs(self.database_path,"MISSING"),[])
        with self.assertRaisesRegex(ValueError,"Nessuna coppia SCR abbinata"):
            plot_bland_altman.create_time_bland_altman_plots(self.database_path,self.database_path.parent/"plots","MISSING")


    def test_amplitude_plot_omits_scenarios_without_matches(self) -> None:
        self._insert_second_signal_for_bland_altman()
        run_matching_evaluation(self.database_path)
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM event_match WHERE ground_truth_event_id=101")
        original = self.database_path.read_bytes()
        paths = plot_bland_altman.create_amplitude_bland_altman_plots(
            self.database_path, self.database_path.parent / "plots"
        )
        self.assertEqual(len(paths), 1)
        self.assertEqual(self.database_path.read_bytes(), original)

    def test_bland_altman_cli_selects_measures_per_scenario(self) -> None:
        self._add_second_signal_in_each_scenario()
        run_matching_evaluation(self.database_path)
        script=SRC_DIRECTORY/"eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py"
        for measure,counts,times,amps in [("counts",3,0,0),("times",0,2,0),("amplitudes",0,0,2),("all",3,2,2)]:
            with self.subTest(measure=measure):
                output=self.database_path.parent/measure
                argv=[str(script),"--database",str(self.database_path),"--measure",measure]
                if measure == "all":
                    output=self.database_path.parent/"workspace/results/figures"/self.database_path.parent.name/"bland_altman"
                else:
                    argv += ["--output-directory",str(output)]
                with patch("eda_benchmark.utils.paths.PROJECT_ROOT", self.database_path.parent/"workspace"), patch.object(sys,"argv",argv),contextlib.redirect_stdout(io.StringIO()):
                    runpy.run_path(str(script),run_name="__main__")
                self.assertEqual(len(list(output.glob("bland_altman_conteggio_*.png"))),counts)
                self.assertEqual(len(list(output.glob("bland_altman_tempi_*_scenario_*.png"))),times)
                self.assertEqual(len(list(output.glob("bland_altman_ampiezze_*_scenario_*.png"))),amps)
                self.assertEqual(len(list(output.glob("*.png"))),counts+times+amps)

    def test_heatmap_cli_uses_dataset_directory_and_saved_evaluation(self) -> None:
        self._add_second_signal_in_each_scenario()
        run_matching_evaluation(self.database_path)
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE evaluation_configuration SET name='PROVA_0_5S'")
        script=SRC_DIRECTORY/"eda_benchmark/evaluation/tool_evaluation/plot_f1_heatmap.py"
        root=self.database_path.parent/"workspace"
        original=self.database_path.read_bytes()
        with patch("eda_benchmark.utils.paths.PROJECT_ROOT", root), patch.object(sys,"argv",[str(script),"--database",str(self.database_path)]),contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(script),run_name="__main__")
        output=root/"results/figures"/self.database_path.parent.name/"f1_heatmap"
        self.assertEqual({p.name for p in output.iterdir()},
                         {"f1_score_heatmap.png", "f1_score_summary.csv"})
        self.assertEqual(self.database_path.read_bytes(),original)

    def test_exports_exactly_two_views_with_original_values_and_types(self) -> None:
        self._insert_second_signal_for_bland_altman()
        run_matching_evaluation(self.database_path)
        output_path = self.database_path.parent / "viste.xlsx"
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("DELETE FROM event_match WHERE evaluation_id=(SELECT MAX(evaluation_id) FROM execution_evaluation)")
        summary = export_evaluations_excel(self.database_path, output_path)
        workbook = load_workbook(output_path)
        try:
            views = load_evaluation_views(self.database_path)
            self.assertEqual(workbook.sheetnames, list(views))
            for name, (columns, rows) in views.items():
                exported = list(workbook[name].values)
                self.assertEqual(exported[0], tuple(
                    "Events used for matching" if column == "detected_event_count" else column
                    for column in columns
                ))
                self.assertEqual(len(exported) - 1, len(rows))
                for actual, expected in zip(exported[1:], rows):
                    for value, original in zip(actual, expected):
                        if isinstance(original, float):
                            self.assertAlmostEqual(value, original)
                        else:
                            self.assertEqual(value, original)
                self.assertIn("RMSE", workbook[name]["A1"].comment.text)
            self.assertEqual(summary, {name: len(rows) for name, (_, rows) in views.items()})
        finally:
            workbook.close()

    def test_reports_use_saved_evaluation_and_protect_existing_files(self) -> None:
        self._add_second_signal_in_each_scenario()
        run_matching_evaluation(self.database_path)
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("UPDATE evaluation_configuration SET name='PROVA_0_5S'")
        original = self.database_path.read_bytes()
        output = self.database_path.parent / "report"
        figures_root = self.database_path.parent / "workspace"
        with patch("eda_benchmark.utils.paths.PROJECT_ROOT", figures_root), contextlib.redirect_stdout(io.StringIO()):
            paths = generate_excel_reports(self.database_path, output)
        self.assertEqual([p.name for p in paths], list(REPORT_FILES))
        figures = figures_root / "results/figures" / self.database_path.parent.name
        self.assertEqual(len(list(figures.rglob("*.png"))), 17)
        self.assertFalse((output / "grafici").exists())
        self.assertEqual(self.database_path.read_bytes(), original)
        expected_images = {"Heatmap_EDA.xlsx": 6, "Tabelle_Bland_Altman.xlsx": 3,
                           "Bland_Altman_Tempi.xlsx": 2, "Bland_Altman_Ampiezze.xlsx": 2}
        for path in paths:
            workbook = load_workbook(path)
            try:
                if path.name == "Viste_database.xlsx":
                    self.assertEqual(len(workbook.worksheets), 2)
                else:
                    self.assertIn("Legenda formule", workbook.sheetnames)
                    self.assertIn("PROVA_0_5S", workbook["Legenda formule"]["B3"].value)
                self.assertEqual(sum(len(s._images) for s in workbook), expected_images.get(path.name, 0))
                if path.name == "Heatmap_EDA.xlsx":
                    self.assertEqual(workbook.sheetnames, ["F1", "Bias conteggi nativi", "MAE conteggi nativi",
                                                         "RMSE conteggi nativi", "MAE tempi", "MAE ampiezze", "Legenda formule"])
                    # Due errori di conteggio pari a 2: RMSE per scenario = 2.
                    self.assertEqual(workbook["RMSE conteggi nativi"]["G2"].value, 2.)
                    self.assertEqual(workbook["RMSE conteggi nativi"]["D2"].value, 2)
                if path.name == "Tabelle_Bland_Altman.xlsx":
                    for sheet in workbook:
                        if sheet.title.startswith("Tool "):
                            headers = tuple(cell.value for cell in sheet[1])
                            self.assertNotIn("Events used for matching", headers)
                            self.assertNotIn("detected_event_count", headers)
                            self.assertIn("native_scr_count", headers)
                            self.assertIn("ground_truth_event_count", headers)
                if path.name == "Riepilogo_confronto_tool.xlsx":
                    data = list(workbook["Riepilogo"].values)
                    # F1 medio = media dei quattro F1 per segnale, come nella heatmap.
                    self.assertAlmostEqual(data[1][6], 0.9)
                    self.assertEqual(data[1][5], 4)
            finally:
                workbook.close()
        before = {p: p.read_bytes() for p in paths}
        with self.assertRaises(FileExistsError):
            generate_excel_reports(self.database_path, output)
        self.assertEqual({p: p.read_bytes() for p in paths}, before)

    def test_report_selection_requires_name_when_multiple_evaluations_exist(self) -> None:
        run_matching_evaluation(self.database_path)
        with contextlib.closing(self.connect()) as connection, connection:
            connection.execute("""
                INSERT INTO evaluation_configuration (name, matching_strategy, peak_tolerance_s)
                SELECT 'ALTRA', matching_strategy, 0.5 FROM evaluation_configuration
                """)
            connection.execute("""
                INSERT INTO execution_evaluation (execution_id, evaluation_configuration_id)
                SELECT execution_id, 2 FROM execution_evaluation
                """)
        with self.assertRaisesRegex(ValueError, "--evaluation-name"):
            load_report_evaluation(self.database_path)
        self.assertEqual(load_report_evaluation(self.database_path, "ALTRA")["name"], "ALTRA")

    def test_peak_tables_align_signals_and_keep_undefined_metrics_blank(self) -> None:
        self._add_second_signal_in_each_scenario()
        run_matching_evaluation(self.database_path)
        original = self.database_path.read_bytes()
        output = self.database_path.parent / "tables"
        path = generate_peak_amplitude_report(self.database_path, output)
        with contextlib.closing(self.connect()) as connection:
            expected = connection.execute("SELECT * FROM evaluation_metrics_view ORDER BY signal_id").fetchall()
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
        workbook = load_workbook(path)
        try:
            self.assertEqual(workbook.sheetnames, ["Rilevamento picchi", "Errore picchi",
                                                   "Errore ampiezze", "Dati", "Legenda formule"])
            source = list(workbook["Dati"].values)
            fields = {name: i for i, name in enumerate(source[0])}
            self.assertEqual(len(source) - 1, len(expected))
            by_key = {r[0]: r for r in source[1:]}
            for name, metrics in (("Rilevamento picchi", ("f1_score", "precision", "recall")),
                                  ("Errore picchi", ("peak_mae_s", "peak_rmse_s", "peak_bias_s")),
                                  ("Errore ampiezze", ("amplitude_mae_us", "amplitude_rmse_us", "amplitude_bias_us"))):
                sheet = workbook[name]
                self.assertEqual(sheet.freeze_panes, "C7")
                self.assertEqual([sheet.cell(r, 2).value for r in range(7, 11)], [1, 2, 3, 4])
                self.assertEqual(sheet["B11"].value, "Media")
                self.assertEqual(sheet["C11"].value, '=IF(COUNT(C7:C10)=0,"",AVERAGE(C7:C10))')
                for i, metric in enumerate(metrics, 3):
                    letter = workbook["Dati"].cell(1, fields[metric] + 1).column_letter
                    for row in range(7, 11):
                        formula = sheet.cell(row, i).value
                        self.assertIn(f"'Dati'!${letter}$2:${letter}$5", formula)
                        self.assertIn(f'MATCH($B{row}&"_1",', formula)
                        self.assertTrue(formula.startswith("=IF(COUNT(INDEX("))
                        self.assertIn(')=0,"",INDEX(', formula)
            self.assertEqual(by_key["1_1"][fields["f1_score"]], 0.8)
        finally:
            workbook.close()
        self.assertEqual(self.database_path.read_bytes(), original)
        self.assertEqual(list(output.iterdir()), [path])
        with self.assertRaises(FileExistsError):
            generate_peak_amplitude_report(self.database_path, output)

    def test_export_rejects_database_as_output_without_changing_it(self) -> None:
        run_matching_evaluation(self.database_path)
        original_bytes = self.database_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "diverso dal database"):
            export_evaluations_excel(self.database_path, self.database_path)

        self.assertEqual(self.database_path.read_bytes(), original_bytes)
        with contextlib.closing(self.connect()) as connection:
            self.assertEqual(
                connection.execute("PRAGMA integrity_check").fetchone()[0], "ok"
            )

    def test_export_rejects_hard_link_to_database(self) -> None:
        run_matching_evaluation(self.database_path)
        alias_path = Path(self.temporary_directory.name) / "alias.xlsx"
        try:
            os.link(self.database_path, alias_path)
        except OSError as error:
            self.skipTest(f"Hard link non disponibile: {error}")
        original_bytes = self.database_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "diverso dal database"):
            export_evaluations_excel(self.database_path, alias_path)

        self.assertEqual(self.database_path.read_bytes(), original_bytes)


if __name__ == "__main__":
    unittest.main()
