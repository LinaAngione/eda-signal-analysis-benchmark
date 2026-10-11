"""Test degli output della prova Ledalab senza avviare MATLAB."""

import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.pipelines.common_tool.common_tool import load_signal, save_results  # noqa: E402
from eda_benchmark.pipelines.ledalab.run_single_signal import (  # noqa: E402
    read_detections,
    run_ledalab,
    run_ledalab_batch,
    run_single_signal,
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
            phasic_gt=np.array([0.0, 0.1, 0.4, 0.2], dtype=float),
        )

        with closing(sqlite3.connect(self.database_path)) as connection:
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
                INSERT INTO configurazione_edart VALUES (1, 'SCN_TEST', 2.0);
                INSERT INTO generazione VALUES (1, 1, 1, 'COMPLETATA');
                INSERT INTO segnale_eda
                    VALUES (1, 1, 4, 'signals/signal.npz');
                INSERT INTO evento_scr_gt VALUES (1, 1, 2, 0.4);
                """
            )
            connection.commit()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_loads_signal_and_writes_ledalab_input(self) -> None:
        (
            observed_eda,
            phasic_gt,
            sampling_rate_hz,
            scenario_code,
            generation_id,
            ground_truth,
        ) = load_signal(self.database_path, 1)
        input_path = self.dataset_directory / "ledalab_input.txt"
        write_ledalab_input(input_path, observed_eda, sampling_rate_hz)

        written = np.loadtxt(input_path)
        np.testing.assert_allclose(written[:, 0], [0.0, 0.5, 1.0, 1.5])
        np.testing.assert_allclose(written[:, 1], observed_eda)
        np.testing.assert_allclose(phasic_gt, [0.0, 0.1, 0.4, 0.2])
        self.assertEqual(scenario_code, "SCN_TEST")
        self.assertEqual(generation_id, 1)
        self.assertEqual(ground_truth, [(1, 2, 0.4)])

    def test_reads_detections_and_saves_results(self) -> None:
        events_path = self.dataset_directory / "ledalab_ttp.csv"
        events_path.write_text(
            "peak_sample,peak_time_s,amplitude_us\n2,1.0,0.3\n",
            encoding="utf-8",
        )
        detections = read_detections(events_path)
        result_path = save_results(
            output_directory=self.dataset_directory,
            signal_id=1,
            scenario_code="SCN_TEST",
            sampling_rate_hz=2.0,
            ground_truth=[(1, 2, 0.4)],
            detections=detections,
            detection_origin="LEDALAB_TTP",
            tool_name="Ledalab",
            tool_version="3.49",
            elapsed_ms=12.5,
            pipeline={"algorithm": "TTP", "amplitude_min_us": 0.01},
        )

        with (self.dataset_directory / "comparison_candidates.csv").open(
            "r", encoding="utf-8", newline=""
        ) as handle:
            comparison = list(csv.DictReader(handle))
        result = json.loads(result_path.read_text(encoding="utf-8"))

        self.assertEqual(
            [row["origine"] for row in comparison],
            ["GROUND_TRUTH", "LEDALAB_TTP"],
        )
        self.assertEqual(detections, [(1, 2, 1.0, 0.3)])
        self.assertEqual(result["tool"]["version"], "3.49")
        self.assertEqual(result["tool"]["execution_time_ms"], 12.5)

    def test_reads_processing_time_from_matlab_output(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        input_path = self.dataset_directory / "input.txt"
        input_path.touch()
        output_path = self.dataset_directory / "events.csv"
        output_path.write_text("peak_sample,peak_time_s,amplitude_us\n", encoding="utf-8")

        completed = type("Completed", (), {
            "returncode": 0,
            "stdout": "LEDALAB_VERSION=V3.4.9\nLEDALAB_PROCESSING_MS=12.5\n",
            "stderr": "",
        })()
        with patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.find_matlab",
            return_value="matlab",
        ), patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
            return_value=completed,
        ):
            version, processing_ms, log = run_ledalab(
                input_path, output_path, ledalab_directory, "matlab", 0.01
            )

        self.assertEqual(version, "V3.4.9")
        self.assertEqual(processing_ms, 12.5)
        self.assertIn("LEDALAB_PROCESSING_MS=12.5", log)

    def test_runs_cda_helper_with_requested_optimization(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        input_path = self.dataset_directory / "input.txt"
        input_path.touch()
        output_path = self.dataset_directory / "events.csv"
        output_path.write_text(
            "peak_sample,peak_time_s,amplitude_us\n",
            encoding="utf-8",
        )

        completed = type("Completed", (), {
            "returncode": 0,
            "stdout": "LEDALAB_VERSION=V3.4.9\nLEDALAB_PROCESSING_MS=250.0\n",
            "stderr": "",
        })()
        with patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.find_matlab",
            return_value="matlab",
        ), patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
            return_value=completed,
        ) as mocked_run:
            version, processing_ms, _ = run_ledalab(
                input_path,
                output_path,
                ledalab_directory,
                "matlab",
                0.01,
                algorithm="CDA",
                optimize_initial_values=2,
            )

        matlab_command = mocked_run.call_args.args[0][-1]
        self.assertIn("run_ledalab_cda", matlab_command)
        self.assertIn(", 2);", matlab_command)
        self.assertEqual(version, "V3.4.9")
        self.assertEqual(processing_ms, 250.0)

    def test_runs_cda_batch_with_requested_optimization(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab's tools"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        manifest_path = self.dataset_directory / "manifest.csv"
        summary_path = self.dataset_directory / "summary.csv"
        summary_path.write_text("signal_id,status\n1,COMPLETATA\n", encoding="utf-8")
        completed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="Analisi completata\n", stderr="Avviso\n",
        )
        with patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.find_matlab",
            return_value="matlab",
        ), patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
            return_value=completed,
        ) as mocked_run:
            log = run_ledalab_batch(
                manifest_path, summary_path, ledalab_directory, "matlab", 0.01,
                algorithm="CDA", optimize_initial_values=3,
            )

        command = mocked_run.call_args.args[0][-1]
        self.assertIn("run_ledalab_batch", command)
        self.assertIn("'CDA'", command)
        self.assertIn("ledalab''s tools", command)
        self.assertIn(", 3);", command)
        self.assertEqual(mocked_run.call_args.kwargs["cwd"], self.dataset_directory)
        self.assertEqual(log, "Analisi completata\nAvviso")

    def test_reports_cda_batch_process_and_missing_output_errors(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        summary_path = self.dataset_directory / "missing_summary.csv"
        for returncode, message in ((1, "Errore MATLAB"), (0, "missing_summary.csv")):
            with self.subTest(returncode=returncode):
                completed = subprocess.CompletedProcess(
                    args=[], returncode=returncode, stdout="", stderr="Errore MATLAB",
                )
                with patch(
                    "eda_benchmark.pipelines.ledalab.run_single_signal.find_matlab",
                    return_value="matlab",
                ), patch(
                    "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
                    return_value=completed,
                ):
                    with self.assertRaisesRegex(RuntimeError, message):
                        run_ledalab_batch(
                            self.dataset_directory / "manifest.csv", summary_path,
                            ledalab_directory, "matlab", 0.01, algorithm="CDA",
                        )

    def test_rejects_invalid_parameters_before_starting_matlab(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        for runner in (run_ledalab, run_ledalab_batch):
            for threshold, optimization in ((float("nan"), 2), (-0.01, 2), (0.01, True), (0.01, -1)):
                with self.subTest(runner=runner.__name__, threshold=threshold, optimization=optimization):
                    with patch(
                        "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
                    ) as mocked_run:
                        with self.assertRaises(ValueError):
                            runner(
                                self.dataset_directory / "input.csv",
                                self.dataset_directory / "output.csv",
                                ledalab_directory, "matlab", threshold,
                                algorithm="CDA",
                                optimize_initial_values=optimization,
                            )
                        mocked_run.assert_not_called()

    def test_ttp_ignores_cda_optimization_parameters(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        output_path = self.dataset_directory / "events.csv"
        output_path.write_text("peak_sample,peak_time_s,amplitude_us\n", encoding="utf-8")
        completed = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="LEDALAB_VERSION=V3.4.9\nLEDALAB_PROCESSING_MS=12.5\n", stderr="",
        )
        for runner in (run_ledalab, run_ledalab_batch):
            with self.subTest(runner=runner.__name__):
                with patch(
                    "eda_benchmark.pipelines.ledalab.run_single_signal.find_matlab",
                    return_value="matlab",
                ), patch(
                    "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
                    return_value=completed,
                ) as matlab:
                    runner(
                        self.dataset_directory / "input.csv", output_path,
                        ledalab_directory, "matlab", 0.01,
                        algorithm="TTP", optimize_initial_values="IGNORATO",
                    )
                self.assertNotIn("IGNORATO", matlab.call_args.args[0][-1])

    def test_single_signal_rejects_unsupported_algorithm_before_creating_outputs(self) -> None:
        output_directory = self.dataset_directory / "invalid-algorithm"
        with patch("eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run") as matlab:
            with self.assertRaisesRegex(ValueError, "Algoritmo Ledalab non supportato"):
                run_single_signal(
                    self.database_path, 1, output_directory, self.dataset_directory,
                    "matlab", 0.01, algorithm="ALTRO",
                )
            matlab.assert_not_called()
        self.assertFalse(output_directory.exists())

    def test_rejects_missing_processing_time_in_matlab_output(self) -> None:
        ledalab_directory = self.dataset_directory / "ledalab"
        ledalab_directory.mkdir()
        (ledalab_directory / "Ledalab.m").touch()
        output_path = self.dataset_directory / "events.csv"
        output_path.touch()
        completed = type("Completed", (), {
            "returncode": 0,
            "stdout": "LEDALAB_VERSION=V3.4.9\n",
            "stderr": "",
        })()
        with patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.find_matlab",
            return_value="matlab",
        ), patch(
            "eda_benchmark.pipelines.ledalab.run_single_signal.subprocess.run",
            return_value=completed,
        ):
            with self.assertRaisesRegex(RuntimeError, "Tempo di elaborazione"):
                run_ledalab(
                    self.dataset_directory / "input.txt",
                    output_path,
                    ledalab_directory,
                    "matlab",
                    0.01,
                )


if __name__ == "__main__":
    unittest.main()
