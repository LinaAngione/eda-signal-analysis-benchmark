"""Test degli output della prova NeuroKit2."""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.pipelines.common_tool.common_tool import save_results  # noqa: E402
from eda_benchmark.pipelines.neurokit2.run_single_signal import (  # noqa: E402
    run_neurokit2,
)


class NeuroKit2SingleSignalTest(unittest.TestCase):
    def test_retains_position_without_a_finite_amplitude(self) -> None:
        peak_counts = {}
        fake_neurokit = SimpleNamespace(
            eda_clean=lambda signal, **kwargs: signal,
            eda_intervalrelated=lambda signal, **kwargs: {"SCR_Peaks_N": SimpleNamespace(iloc=[3])},
            eda_phasic=lambda signal, **kwargs: {"EDA_Phasic": signal},
            eda_peaks=lambda signal, **kwargs: (
                None,
                {
                    "SCR_Peaks": np.array([5, 10, 15]),
                    "SCR_Amplitude": np.array([np.nan, 0.2, 0.3]),
                },
            ),
        )

        with (
            patch.dict(sys.modules, {"neurokit2": fake_neurokit}),
            patch(
                "eda_benchmark.pipelines.neurokit2.run_single_signal."
                "importlib.metadata.version",
                return_value="0.2.13",
            ),
        ):
            detections, version, _ = run_neurokit2(
                np.linspace(0.0, 1.0, 32),
                sampling_rate_hz=32.0,
                amplitude_min_relative=0.1,
                peak_counts=peak_counts,
            )

        self.assertEqual(version, "0.2.13")
        self.assertEqual(peak_counts, {
            "native_scr_count": 3,
            "scr_peaks_count": 3,
            "detections_count": 3,
            "missing_amplitude_count": 1,
            "excluded_peak_count": 0,
        })
        self.assertEqual(
            detections,
            [(1, 5, 0.15625, None), (2, 10, 0.3125, 0.2), (3, 15, 0.46875, 0.3)],
        )

    def test_saves_events_comparison_and_result(self) -> None:
        ground_truth = [(1, 32, 0.3)]
        detections = [(1, 34, 1.0625, 0.25)]

        with tempfile.TemporaryDirectory() as temporary_directory:
            output_directory = Path(temporary_directory)
            result_path = save_results(
                output_directory=output_directory,
                signal_id=1,
                scenario_code="SCN_TEST",
            sampling_rate_hz=32.0,
            ground_truth=ground_truth,
            detections=detections,
            detection_origin="NEUROKIT2",
            tool_name="NeuroKit2",
            tool_version="0.2.13",
            elapsed_ms=12.5,
            pipeline={
                "cleaning_method": "neurokit",
                "phasic_method": "highpass",
                "peaks_method": "neurokit",
                "amplitude_min_relative": 0.1,
            },
            events_filename="neurokit2_events.csv",
            peak_counts={"scr_peaks_count": 2, "detections_count": 1, "excluded_peak_count": 1},
        )

            with (output_directory / "comparison_candidates.csv").open(
                "r", encoding="utf-8", newline=""
            ) as handle:
                comparison = list(csv.DictReader(handle))
            result = json.loads(result_path.read_text(encoding="utf-8"))

            self.assertTrue((output_directory / "neurokit2_events.csv").is_file())

        self.assertEqual(
            [row["origine"] for row in comparison],
            ["GROUND_TRUTH", "NEUROKIT2"],
        )
        self.assertEqual(result["tool"]["version"], "0.2.13")
        self.assertEqual(result["tool"]["execution_time_ms"], 12.5)
        self.assertEqual(result["peak_counts"], {
            "scr_peaks_count": 2, "detections_count": 1, "excluded_peak_count": 1,
        })


if __name__ == "__main__":
    unittest.main()
