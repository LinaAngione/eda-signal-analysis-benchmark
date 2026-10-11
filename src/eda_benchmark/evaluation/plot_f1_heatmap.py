"""Crea heatmap dinamiche di F1 e PPV per configurazione e scenario EDA."""

from __future__ import annotations

import argparse
import csv
import math
import os
import sqlite3
import statistics
import sys
import tempfile
import textwrap
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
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

from eda_benchmark.database.common import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    PROJECT_ROOT,
    connect,
)
from eda_benchmark.database.main.insert_evaluation_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
)


DEFAULT_OUTPUT_DIRECTORY = PROJECT_ROOT / "results" / "figures" / "f1_heatmap"

CONFIGURATION_QUERY = """
SELECT
    ct.id_config_tool,
    t.nome AS nome_tool,
    ct.algoritmo,
    ct.nome_configurazione,
    ct.versione_tool
FROM configurazione_tool AS ct
JOIN tool_eda AS t ON t.id_tool = ct.id_tool
ORDER BY t.nome, ct.id_config_tool
"""

SCENARIO_QUERY = """
SELECT id_config_edart, codice_scenario, descrizione
FROM configurazione_edart
ORDER BY id_config_edart
"""

METRICS_QUERY = """
SELECT
    m.id_config_tool,
    ce.id_config_edart,
    m.f1_score,
    m.precisione AS ppv
FROM vista_metriche_valutazione AS m
JOIN segnale_eda AS s ON s.id_segnale = m.id_segnale
JOIN generazione AS g ON g.id_generazione = s.id_generazione
JOIN configurazione_edart AS ce ON ce.id_config_edart = g.id_config_edart
WHERE m.id_config_valutazione = ?
ORDER BY m.id_config_tool, ce.id_config_edart, m.id_valutazione
"""


@dataclass(frozen=True)
class MetricSummary:
    evaluations: int = 0
    defined: int = 0
    mean: float | None = None
    median: float | None = None
    standard_deviation: float | None = None


def _summarize_scores(
    scores: dict[tuple[int, int], list[float]],
    evaluation_counts: dict[tuple[int, int], int],
) -> dict[tuple[int, int], MetricSummary]:
    """Calcola una volta i valori condivisi da CSV, matrice ed etichette."""

    summaries = {}
    for key, total in evaluation_counts.items():
        values = scores.get(key, [])
        summaries[key] = MetricSummary(
            evaluations=total,
            defined=len(values),
            mean=statistics.fmean(values) if values else None,
            median=statistics.median(values) if values else None,
            standard_deviation=statistics.stdev(values) if len(values) > 1 else None,
        )
    return summaries


def _wrap_label(value: str, width: int) -> str:
    return textwrap.fill(value, width=width, break_long_words=True)


def _configuration_detail(row: sqlite3.Row) -> str:
    configuration_tokens = str(row["nome_configurazione"]).split("_")
    algorithm_tokens = str(row["algoritmo"]).split("_")
    normalized_tokens = [token.upper() for token in configuration_tokens]
    normalized_algorithm = [token.upper() for token in algorithm_tokens]

    for start in range(len(configuration_tokens) - len(algorithm_tokens) + 1):
        if normalized_tokens[start : start + len(algorithm_tokens)] == normalized_algorithm:
            remaining_tokens = configuration_tokens[start + len(algorithm_tokens) :]
            if remaining_tokens:
                return "_".join(remaining_tokens)
            break
    return str(row["nome_configurazione"])


def create_performance_heatmaps(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
) -> tuple[Path, Path, Path, Path]:
    """Salva heatmap F1 e PPV e i rispettivi riepiloghi statistici.

    Le heatmap riportano la media della metrica calcolata sui singoli segnali.
    Configurazioni e scenari sono letti dalle rispettive tabelle, quindi le
    nuove voci compaiono al successivo avvio dello script.
    """

    database_path = database_path.resolve()
    output_directory = output_directory.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")
    if output_directory == database_path:
        raise ValueError("La cartella di output non può coincidere con il database.")

    with closing(connect(database_path, read_only=True)) as connection:
        connection.row_factory = sqlite3.Row

        evaluation = connection.execute(
            """
            SELECT id_config_valutazione
            FROM configurazione_valutazione
            WHERE nome = ?
            """,
            (evaluation_name,),
        ).fetchone()
        if evaluation is None:
            raise ValueError(
                f"Configurazione di valutazione non trovata: {evaluation_name}"
            )

        configurations = connection.execute(CONFIGURATION_QUERY).fetchall()
        scenarios = connection.execute(SCENARIO_QUERY).fetchall()
        metric_rows = connection.execute(
            METRICS_QUERY, (evaluation["id_config_valutazione"],)
        ).fetchall()

    if not configurations:
        raise ValueError("Il database non contiene configurazioni di tool.")
    if not scenarios:
        raise ValueError("Il database non contiene scenari.")
    if not metric_rows:
        raise ValueError(
            f"Nessuna valutazione F1 trovata per: {evaluation_name}"
        )

    evaluation_counts: dict[tuple[int, int], int] = defaultdict(int)
    f1_scores: dict[tuple[int, int], list[float]] = defaultdict(list)
    ppv_scores: dict[tuple[int, int], list[float]] = defaultdict(list)
    for row in metric_rows:
        key = (row["id_config_tool"], row["id_config_edart"])
        evaluation_counts[key] += 1
        for column, metric_name, destination in (
            ("f1_score", "F1", f1_scores),
            ("ppv", "PPV", ppv_scores),
        ):
            raw_value = row[column]
            if raw_value is None:
                continue
            score = float(raw_value)
            if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                raise ValueError(
                    f"Valore {metric_name} fuori dall'intervallo atteso [0, 1]: "
                    f"{raw_value}"
                )
            destination[key].append(score)

    if not any(f1_scores.values()):
        raise ValueError(f"Nessun valore F1 valido trovato per: {evaluation_name}")
    if not any(ppv_scores.values()):
        raise ValueError(f"Nessun valore PPV definito trovato per: {evaluation_name}")

    output_directory.mkdir(parents=True, exist_ok=True)
    f1_image_path = output_directory / "f1_score_heatmap.png"
    ppv_image_path = output_directory / "ppv_heatmap.png"
    f1_summary_path = output_directory / "f1_score_summary.csv"
    ppv_summary_path = output_directory / "ppv_summary.csv"

    for metric_key, metric_label, values, image_path, summary_path in (
        (
            "f1",
            "F1",
            f1_scores,
            f1_image_path,
            f1_summary_path,
        ),
        (
            "ppv",
            "Valore predittivo positivo (PPV)",
            ppv_scores,
            ppv_image_path,
            ppv_summary_path,
        ),
    ):
        summaries = _summarize_scores(values, evaluation_counts)
        _write_summary_csv(
            summary_path,
            configurations,
            scenarios,
            summaries,
            evaluation_name,
            metric_key,
        )
        _write_metric_heatmap(
            image_path,
            configurations,
            scenarios,
            summaries,
            evaluation_name,
            metric_label,
        )

    return (
        f1_image_path,
        ppv_image_path,
        f1_summary_path,
        ppv_summary_path,
    )


def _write_summary_csv(
    output_path: Path,
    configurations: list[sqlite3.Row],
    scenarios: list[sqlite3.Row],
    summaries: dict[tuple[int, int], MetricSummary],
    evaluation_name: str,
    metric_key: str,
) -> None:
    columns = (
        "id_config_tool",
        "tool",
        "algoritmo",
        "configurazione",
        "versione_tool",
        "id_config_edart",
        "codice_scenario",
        "scenario",
        "n_valutazioni",
        "n_valori_definiti",
        "media",
        "mediana",
        "deviazione_standard",
        "metrica",
        "configurazione_valutazione",
    )
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for configuration in configurations:
            for scenario in scenarios:
                key = (configuration["id_config_tool"], scenario["id_config_edart"])
                summary = summaries.get(key, MetricSummary())
                writer.writerow(
                    {
                        "id_config_tool": configuration["id_config_tool"],
                        "tool": configuration["nome_tool"],
                        "algoritmo": configuration["algoritmo"],
                        "configurazione": configuration["nome_configurazione"],
                        "versione_tool": configuration["versione_tool"],
                        "id_config_edart": scenario["id_config_edart"],
                        "codice_scenario": scenario["codice_scenario"],
                        "scenario": scenario["descrizione"],
                        "n_valutazioni": summary.evaluations,
                        "n_valori_definiti": summary.defined,
                        "media": summary.mean if summary.mean is not None else "",
                        "mediana": summary.median if summary.median is not None else "",
                        "deviazione_standard": (
                            summary.standard_deviation
                            if summary.standard_deviation is not None else ""
                        ),
                        "metrica": metric_key,
                        "configurazione_valutazione": evaluation_name,
                    }
                )


def _write_metric_heatmap(
    output_path: Path,
    configurations: list[sqlite3.Row],
    scenarios: list[sqlite3.Row],
    summaries: dict[tuple[int, int], MetricSummary],
    evaluation_name: str,
    metric_label: str,
) -> None:
    matrix = np.full((len(configurations), len(scenarios)), np.nan, dtype=float)
    for row_index, configuration in enumerate(configurations):
        for column_index, scenario in enumerate(scenarios):
            key = (configuration["id_config_tool"], scenario["id_config_edart"])
            summary = summaries.get(key, MetricSummary())
            if summary.mean is not None:
                matrix[row_index, column_index] = summary.mean

    color_map = plt.get_cmap("RdBu").copy()
    color_map.set_bad("#E2E5E9")
    figure_width = max(13.0, 1.35 * len(scenarios))
    figure_height = max(4.8, 0.85 * len(configurations) + 2.5)
    figure, axis = plt.subplots(figsize=(figure_width, figure_height))
    try:
        image = axis.imshow(
            np.ma.masked_invalid(matrix),
            cmap=color_map,
            vmin=0.0,
            vmax=1.0,
            aspect="auto",
            interpolation="none",
        )

        scenario_labels = [
            _wrap_label(str(row["descrizione"]), 17)
            for row in scenarios
        ]
        configuration_labels = []
        for row in configurations:
            first_line = (
                f"{row['nome_tool']} — {str(row['algoritmo']).replace('_', ' ')} "
                f"({row['versione_tool']}; cfg {row['id_config_tool']})"
            )
            detail = _configuration_detail(row)
            configuration_labels.append(
                f"{_wrap_label(first_line, 40)}\n{_wrap_label(detail, 40)}"
            )

        axis.set_xticks(range(len(scenarios)))
        axis.set_xticklabels(
            scenario_labels,
            rotation=35,
            ha="right",
            rotation_mode="anchor",
            fontsize=8,
        )
        axis.set_yticks(range(len(configurations)))
        axis.set_yticklabels(configuration_labels, fontsize=8)
        axis.set_xlabel("Scenario del dataset")
        axis.set_title(
            f"{metric_label} medio per scenario e configurazione del tool\n"
            f"Media dei valori per segnale · valutazione: {evaluation_name}"
        )

        axis.set_xticks(np.arange(-0.5, len(scenarios), 1), minor=True)
        axis.set_yticks(np.arange(-0.5, len(configurations), 1), minor=True)
        axis.grid(which="minor", color="white", linewidth=2)
        axis.tick_params(which="minor", bottom=False, left=False)

        for row_index, configuration in enumerate(configurations):
            for column_index, scenario in enumerate(scenarios):
                key = (configuration["id_config_tool"], scenario["id_config_edart"])
                summary = summaries.get(key, MetricSummary())
                total_count = summary.evaluations
                if summary.mean is None:
                    annotation = "—" if total_count == 0 else f"n.d.\n(0/{total_count})"
                    axis.text(
                        column_index,
                        row_index,
                        annotation,
                        ha="center",
                        va="center",
                        color="#555555",
                        fontsize=10,
                    )
                    continue

                mean_score = summary.mean
                red, green, blue, _ = color_map(mean_score)
                luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
                text_color = "#111111" if luminance > 0.56 else "white"
                axis.text(
                    column_index,
                    row_index,
                    (
                        f"{mean_score:.3f}\n(n={summary.defined})"
                        if summary.defined == total_count
                        else f"{mean_score:.3f}\n(n={summary.defined}/{total_count})"
                    ),
                    ha="center",
                    va="center",
                    color=text_color,
                    fontsize=8,
                )

        color_bar = figure.colorbar(image, ax=axis, fraction=0.025, pad=0.02)
        color_bar.set_label(metric_label, rotation=270, labelpad=16)
        color_bar.set_ticks(np.linspace(0.0, 1.0, 6))
        figure.tight_layout()
        figure.savefig(output_path, dpi=300, bbox_inches="tight")
    finally:
        plt.close(figure)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crea heatmap dinamiche di F1 e PPV per scenario e configurazione."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--output-directory", type=Path, default=DEFAULT_OUTPUT_DIRECTORY
    )
    parser.add_argument("--evaluation-name", default=DEFAULT_EVALUATION_NAME)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    f1_heatmap_path, ppv_heatmap_path, f1_summary_path, ppv_summary_path = (
        create_performance_heatmaps(
            arguments.database,
            arguments.output_directory,
            arguments.evaluation_name,
        )
    )
    print(f"Heatmap F1 creata: {f1_heatmap_path}")
    print(f"Heatmap PPV creata: {ppv_heatmap_path}")
    print(f"Riepilogo F1 creato: {f1_summary_path}")
    print(f"Riepilogo PPV creato: {ppv_summary_path}")
