"""Verifica che le CLI separino gli output dei database scelti."""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from eda_benchmark.pipelines.common_tool import run_tool_benchmark
from eda_benchmark.pipelines.ledalab import run_single_signal as ledalab
from eda_benchmark.pipelines.neurokit2 import run_single_signal as neurokit2


class OutputDirectoriesTest(unittest.TestCase):
    def test_tool_commands_follow_database_and_preserve_explicit_output(self):
        for module, runner, flag, parameter, suffix in (
            (run_tool_benchmark, "run_benchmark", "--output-root", "output_root", Path()),
            (ledalab, "run_single_signal", "--output-directory", "output_directory", Path("ledalab/single_signal/signal_0001")),
            (neurokit2, "run_single_signal", "--output-directory", "output_directory", Path("neurokit2/single_signal/signal_0001")),
        ):
            for dataset, custom in (("prototype", False), ("prova_0_7s", False), ("prova_0_7s", True),
                                    ("eda_dataset_230", False), ("eda_dataset_230", True)):
                with self.subTest(module=module.__name__, dataset=dataset, custom=custom):
                    database = (run_tool_benchmark.DEFAULT_DATABASE_PATH if dataset == "eda_dataset_230"
                                else Path("data/generated") / dataset / "eda_dataset.sqlite3")
                    argv = ["script", "--database", str(database)]
                    if custom:
                        argv += [flag, "cartella_scelta"]
                    with patch.object(sys, "argv", argv), patch.object(module, runner, return_value=0) as run, contextlib.redirect_stdout(io.StringIO()):
                        module.main()
                    expected = Path("cartella_scelta") if custom else PROJECT_ROOT / "outputs/tool_outputs" / dataset / suffix
                    self.assertEqual(run.call_args.kwargs[parameter], expected)
                    self.assertEqual(run.call_args.kwargs["database_path"], database)


if __name__ == "__main__":
    unittest.main()
