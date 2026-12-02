"""Crea la heatmap dinamica di F1 per configurazione e scenario EDA."""

from __future__ import annotations

import argparse
import csv
import math
import os
import statistics
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

MATPLOTLIB_CONFIG_DIRECTORY = Path(tempfile.gettempdir()) / "eda_benchmark_matplotlib"
MATPLOTLIB_CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(MATPLOTLIB_CONFIG_DIRECTORY))

import matplotlib  # noqa: E402
import numpy as np  # noqa: E402

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    DatabaseRow,
    load_performance_metrics,
    load_report_evaluation,
)
from eda_benchmark.data_management.benchmark.insert_matching_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
)


from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402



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


def tool_label(configuration) -> str:
    name = configuration["tool_name"]
    algorithm = configuration["algorithm"]
    return f"{name} {algorithm}" if algorithm in {"TTP", "CDA"} else name


def ordered_configurations(configurations):
    """Ordine delle figure della tesi, senza dipendere dagli ID del database."""
    order = {"NeuroKit2": 0, "Ledalab TTP": 1, "Ledalab CDA": 2}
    return sorted(configurations, key=lambda row: (
        order.get(tool_label(row), 3), row["tool_configuration_id"]))


def create_performance_heatmaps(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
) -> tuple[Path, Path]:
    """Salva la heatmap F1 e il relativo riepilogo statistico.

    Le heatmap riportano la media della metrica calcolata sui singoli segnali.
    Configurazioni e scenari sono letti dalle rispettive tabelle, quindi le
    nuove voci compaiono al successivo avvio dello script.
    """

    database_path = database_path.resolve()
    output_directory = output_directory.resolve()
    if output_directory == database_path:
        raise ValueError("La cartella di output non può coincidere con il database.")

    configurations, scenarios, metric_rows = load_performance_metrics(
        database_path, evaluation_name,
    )
    configurations = ordered_configurations(configurations)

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
    for row in metric_rows:
        key = (row["tool_configuration_id"], row["edart_configuration_id"])
        evaluation_counts[key] += 1
        raw_value = row["f1_score"]
        if raw_value is None:
            continue
        score = float(raw_value)
        if not math.isfinite(score) or not 0.0 <= score <= 1.0:
            raise ValueError(
                f"Valore F1 fuori dall'intervallo atteso [0, 1]: {raw_value}"
            )
        f1_scores[key].append(score)

    if not any(f1_scores.values()):
        raise ValueError(f"Nessun valore F1 valido trovato per: {evaluation_name}")

    output_directory.mkdir(parents=True, exist_ok=True)
    f1_image_path = output_directory / "f1_score_heatmap.png"
    f1_summary_path = output_directory / "f1_score_summary.csv"
    summaries = _summarize_scores(f1_scores, evaluation_counts)
    _write_summary_csv(
        f1_summary_path,
        configurations,
        scenarios,
        summaries,
        evaluation_name,
        "f1",
    )
    _write_metric_heatmap(
        f1_image_path,
        configurations,
        scenarios,
        summaries,
        evaluation_name,
        "F1",
    )
    return f1_image_path, f1_summary_path


def _write_summary_csv(
    output_path: Path,
    configurations: list[DatabaseRow],
    scenarios: list[DatabaseRow],
    summaries: dict[tuple[int, int], MetricSummary],
    evaluation_name: str,
    metric_key: str,
) -> None:
    columns = (
        "tool_configuration_id",
        "tool",
        "algorithm",
        "configurazione",
        "tool_version",
        "edart_configuration_id",
        "scenario_code",
        "scenario",
        "n_valutazioni",
        "n_valori_definiti",
        "media",
        "mediana",
        "deviazione_standard",
        "metrica",
        "evaluation_configuration",
    )
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for configuration in configurations:
            for scenario in scenarios:
                key = (configuration["tool_configuration_id"], scenario["edart_configuration_id"])
                summary = summaries.get(key, MetricSummary())
                writer.writerow(
                    {
                        "tool_configuration_id": configuration["tool_configuration_id"],
                        "tool": configuration["tool_name"],
                        "algorithm": configuration["algorithm"],
                        "configurazione": configuration["configuration_name"],
                        "tool_version": configuration["tool_version"],
                        "edart_configuration_id": scenario["edart_configuration_id"],
                        "scenario_code": scenario["scenario_code"],
                        "scenario": scenario["description"],
                        "n_valutazioni": summary.evaluations,
                        "n_valori_definiti": summary.defined,
                        "media": summary.mean if summary.mean is not None else "",
                        "mediana": summary.median if summary.median is not None else "",
                        "deviazione_standard": (
                            summary.standard_deviation
                            if summary.standard_deviation is not None else ""
                        ),
                        "metrica": metric_key,
                        "evaluation_configuration": evaluation_name,
                    }
                )


def _write_metric_heatmap(
    output_path: Path,
    configurations: list[DatabaseRow],
    scenarios: list[DatabaseRow],
    summaries: dict[tuple[int, int], MetricSummary],
    evaluation_name: str,
    metric_label: str,
    *,
    vmin: float = 0.0,
    vmax: float = 1.0,
    colour: str = "score",
    decimals: int = 3,
    show_all_n: bool = True,
    title: str = "Mean per-signal F1 score by scenario",
    subtitle: str = "Mean of defined per-signal scores",
) -> None:
    """Renderer comune alle sei heatmap definitive; valori e N dagli stessi gruppi."""
    matrix = np.full((len(configurations), len(scenarios)), np.nan)
    for i, config in enumerate(configurations):
        for j, scenario in enumerate(scenarios):
            summary = summaries.get((config["tool_configuration_id"], scenario["edart_configuration_id"]), MetricSummary())
            if summary.mean is not None:
                matrix[i, j] = summary.mean
    if colour == "positive":
        cmap = LinearSegmentedColormap.from_list("error_positive", plt.get_cmap("RdBu_r")(np.linspace(.5, 1, 256)))
    else:
        cmap = plt.get_cmap("RdBu_r" if colour == "signed" else "RdBu").copy()
    cmap = cmap.with_extremes(bad="#E2E5E9")
    fig, ax = plt.subplots(figsize=(max(9, len(scenarios) * 1.28), max(4.75, len(configurations) * .75 + 2.5)))
    try:
        fig.subplots_adjust(left=.16, right=.91, top=.78, bottom=.25)
        image = ax.imshow(np.ma.masked_invalid(matrix), cmap=cmap, vmin=vmin, vmax=vmax, aspect="auto", interpolation="nearest")
        scenario_labels = [f"S{row['edart_configuration_id']:02d}" for row in scenarios]
        ax.set_xticks(range(len(scenarios)), scenario_labels, fontsize=11)
        labels = [tool_label(row) for row in configurations]
        ax.set_yticks(range(len(configurations)), [label if labels.count(label) == 1 else f"{label} (cfg {row['tool_configuration_id']})" for row, label in zip(configurations, labels)], fontsize=11)
        ax.set_xlabel("Scenario", fontsize=12, labelpad=8)
        ax.tick_params(length=0, pad=8)
        ax.set_xticks(np.arange(-.5, len(scenarios), 1), minor=True)
        ax.set_yticks(np.arange(-.5, len(configurations), 1), minor=True)
        ax.grid(which="minor", color="white", linewidth=1.2)
        ax.tick_params(which="minor", bottom=False, left=False)
        for spine in ax.spines.values():
            spine.set_visible(False)
        for i, config in enumerate(configurations):
            for j, scenario in enumerate(scenarios):
                summary = summaries.get((config["tool_configuration_id"], scenario["edart_configuration_id"]), MetricSummary())
                if summary.mean is None:
                    label = "—" if not summary.evaluations else f"n.d.\n(0/{summary.evaluations})"
                    text_colour = "#555555"
                else:
                    value = summary.mean
                    label = f"{value:+.{decimals}f}" if colour == "signed" else f"{value:.{decimals}f}"
                    if show_all_n or summary.defined != summary.evaluations:
                        count = str(summary.defined) if summary.defined == summary.evaluations else f"{summary.defined}/{summary.evaluations}"
                        label += f"\n(n={count})"
                    r, g, b, _ = cmap(image.norm(value))
                    text_colour = "white" if .2126*r + .7152*g + .0722*b < .5 else "#17212B"
                ax.text(j, i, label, ha="center", va="center", color=text_colour, fontsize=10)
        bar = fig.colorbar(image, ax=ax, fraction=.028, pad=.025)
        bar.set_label(metric_label, fontsize=11, labelpad=10)
        bar.outline.set_visible(False)
        fig.suptitle(title, fontsize=16, fontweight="bold", y=.96)
        fig.text(.51, .84, subtitle, ha="center", fontsize=11, color="#46515B")
        fig.text(.16, .09, "n: defined values / evaluations; undefined values are excluded.", fontsize=9, color="#46515B")
        fig.text(.16, .035, f"Evaluation: {evaluation_name}", fontsize=9, color="#46515B")
        fig.savefig(output_path, dpi=300, facecolor="white")
    finally:
        plt.close(fig)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crea la heatmap dinamica di F1 per scenario e configurazione."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--output-directory", type=Path
    )
    parser.add_argument("--evaluation-name")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    output_directory = arguments.output_directory or dataset_output_directory(arguments.database, "results", "figures") / "f1_heatmap"
    evaluation_name = arguments.evaluation_name or load_report_evaluation(arguments.database)["name"]
    f1_heatmap_path, f1_summary_path = (
        create_performance_heatmaps(
            arguments.database,
            output_directory,
            evaluation_name,
        )
    )
    print(f"Heatmap F1 creata: {f1_heatmap_path}")
    print(f"Riepilogo F1 creato: {f1_summary_path}")
