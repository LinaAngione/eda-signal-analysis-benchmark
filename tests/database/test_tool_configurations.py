"""Test delle configurazioni riproducibili di Ledalab e NeuroKit2."""

from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SRC_DIRECTORY = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.benchmark.init_tool_database import (  # noqa: E402
    initialize_tool_database,
)
from eda_benchmark.data_management.benchmark.insert_tool_configurations import (  # noqa: E402
    insert_tool_configurations,
)
from eda_benchmark.data_management.dataset.init_database import (  # noqa: E402
    initialize_database,
)


class ToolConfigurationsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = (
            Path(self.temporary_directory.name) / "eda_dataset.sqlite3"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            initialize_database(self.database_path)
            initialize_tool_database(self.database_path)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_inserts_three_idempotent_configurations(self) -> None:
        self.assertEqual(
            insert_tool_configurations(self.database_path),
            (3, 0),
        )
        self.assertEqual(
            insert_tool_configurations(self.database_path),
            (0, 3),
        )

        with contextlib.closing(sqlite3.connect(self.database_path)) as connection:
            rows = connection.execute(
                """
                SELECT t.codice_tool, c.nome_configurazione,
                       c.frequenza_campionamento_hz, c.campo_picco,
                       c.campo_ampiezza, c.parametri_json
                FROM configurazione_tool AS c
                JOIN tool_eda AS t ON t.id_tool = c.id_tool
                ORDER BY t.codice_tool, c.algoritmo
                """
            ).fetchall()

        self.assertEqual(
            [row[0] for row in rows],
            ["LEDALAB", "LEDALAB", "NEUROKIT2"],
        )
        self.assertTrue(all(row[2] == 32.0 for row in rows))

        cda_parameters = json.loads(rows[0][5])
        ttp_parameters = json.loads(rows[1][5])
        neurokit_parameters = json.loads(rows[2][5])
        self.assertEqual(rows[0][3], "analysis.peakTime")
        self.assertEqual(rows[0][4], "analysis.amp")
        self.assertEqual(cda_parameters["analysis_method"], "CDA")
        self.assertEqual(cda_parameters["optimize_initial_values"], 2)
        self.assertEqual(cda_parameters["excluded_peak_field"], "analysis.impulsePeakTime")
        self.assertEqual(
            cda_parameters["duplicate_peak_policy"],
            "keep_largest_amplitude_per_sample",
        )
        self.assertEqual(ttp_parameters["amplitude_min_us"], 0.01)
        self.assertEqual(
            neurokit_parameters["peaks"]["amplitude_min_relative"],
            0.1,
        )


if __name__ == "__main__":
    unittest.main()
