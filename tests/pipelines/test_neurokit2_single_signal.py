"""Test degli output della prova NeuroKit2."""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.pipelines.common import save_results  # noqa: E402


class NeuroKit2SingleSignalTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
