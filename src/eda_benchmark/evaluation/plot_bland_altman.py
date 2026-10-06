"""Crea diagrammi di Bland-Altman per i conteggi SCR dei tool e della GT."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[2]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

MATPLOTLIB_CONFIG_DIRECTORY = Path(tempfile.gettempdir()) / "eda_benchmark_matplotlib"
MATPLOTLIB_CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(MATPLOTLIB_CONFIG_DIRECTORY))

import matplotlib  # noqa: E402
import numpy as np  # noqa: E402

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from statsmodels.graphics.agreement import mean_diff_plot  # noqa: E402

from eda_benchmark.database.main.init_tool_database import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
)
from eda_benchmark.database.main.insert_evaluation_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_DIRECTORY = PROJECT_ROOT / "results" / "figures" / "bland_altman"

COUNT_QUERY = """
SELECT
    m.id_config_tool,
    m.id_config_valutazione,
    m.id_segnale,
    t.nome AS nome_tool,
    ct.algoritmo,
    m.numero_eventi_gt,
    m.numero_eventi_tool
FROM vista_metriche_valutazione AS m
JOIN configurazione_tool AS ct ON ct.id_config_tool = m.id_config_tool
JOIN tool_eda AS t ON t.id_tool = ct.id_tool
JOIN configurazione_valutazione AS cv
    ON cv.id_config_valutazione = m.id_config_valutazione
WHERE cv.nome = ?
ORDER BY m.id_config_tool, m.id_segnale
"""


def create_bland_altman_plots(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
) -> list[Path]:
    """Salva un PNG per configurazione, confrontando i conteggi sullo stesso segnale."""

    database_path = database_path.resolve()
    output_directory = output_directory.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

    database_uri = f"file:{database_path.as_posix()}?mode=ro"
    with closing(sqlite3.connect(database_uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        rows = connection.execute(COUNT_QUERY, (evaluation_name,)).fetchall()

    if not rows:
        raise ValueError(f"Nessuna valutazione trovata per: {evaluation_name}")

    groups: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        groups[row["id_config_tool"]].append(row)

    output_directory.mkdir(parents=True, exist_ok=True)
    saved_paths = []
    for configuration_id, group in groups.items():
        signal_ids = [row["id_segnale"] for row in group]
        if len(signal_ids) != len(set(signal_ids)):
            raise ValueError(
                f"La configurazione {configuration_id} contiene più valutazioni "
                "per lo stesso segnale: i punti non sarebbero indipendenti."
            )
        if len(group) < 2:
            raise ValueError(
                f"La configurazione {configuration_id} ha meno di due segnali."
            )

        tool_counts = [row["numero_eventi_tool"] for row in group]
        gt_counts = [row["numero_eventi_gt"] for row in group]
        if any(value is None or value < 0 for value in tool_counts + gt_counts):
            raise ValueError(f"Conteggi SCR non validi per la configurazione {configuration_id}.")
        tool_counts = np.asarray(tool_counts, dtype=float)
        gt_counts = np.asarray(gt_counts, dtype=float)

        figure, axis = plt.subplots(figsize=(8, 5))
        try:
            mean_diff_plot(
                tool_counts,
                gt_counts,
                sd_limit=1.96,
                ax=axis,
                scatter_kwds={"alpha": 0.7, "s": 30},
            )
            tool_name = group[0]["nome_tool"]
            algorithm = group[0]["algoritmo"]
            if algorithm in {"TTP", "CDA"}:
                tool_name += f" {algorithm}"
            axis.set_title(
                f"Bland-Altman: {tool_name} (config. {configuration_id})\n"
                f"{len(group)} segnali"
            )
            axis.set_xlabel("Media degli eventi SCR per segnale (tool e GT)")
            axis.set_ylabel("Differenza eventi SCR per segnale (tool - GT)")
            figure.tight_layout()
            output_path = output_directory / (
                f"bland_altman_conteggio_scr_valutazione_"
                f"{group[0]['id_config_valutazione']}_tool_{configuration_id}.png"
            )
            figure.savefig(output_path, dpi=180)
            saved_paths.append(output_path)
        finally:
            plt.close(figure)

    return saved_paths


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crea diagrammi di Bland-Altman dei conteggi SCR per segnale."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path, default=DEFAULT_OUTPUT_DIRECTORY)
    parser.add_argument("--evaluation-name", default=DEFAULT_EVALUATION_NAME)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    paths = create_bland_altman_plots(
        arguments.database,
        arguments.output_directory,
        arguments.evaluation_name,
    )
    for path in paths:
        print(f"Creato: {path}")
