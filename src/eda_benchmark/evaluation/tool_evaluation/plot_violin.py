"""Violin per segnale: F1, precisione, recall e MAE delle ampiezze native."""

import argparse
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import matplotlib
import numpy as np

matplotlib.use("Agg")
from matplotlib import pyplot as plt

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH, load_evaluations, load_performance_metrics,
    load_report_evaluation,
)
from eda_benchmark.utils.paths import dataset_output_directory

METRICS = (
    ("f1_score", "F1 score"),
    ("precision", "Precisione"),
    ("recall", "Recall"),
    ("amplitude_mae_us", "MAE di ampiezza (µS)"),
)


def create_violin_plots(database, output_directory, evaluation_name=None):
    """Legge le metriche SQL; esclude NULL senza sostituirli con zero."""
    evaluation = load_report_evaluation(database, evaluation_name)
    configurations, _, _ = load_performance_metrics(database, evaluation["name"])
    rows = [r for r in load_evaluations(database)
            if r["evaluation_configuration_id"] == evaluation["evaluation_configuration_id"]]
    keys = [(r["tool_configuration_id"], r["signal_id"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Sono presenti più valutazioni dello stesso segnale/tool.")
    configurations = [c for c in configurations
                      if any(r["tool_configuration_id"] == c["tool_configuration_id"] for r in rows)]
    configurations.sort(key=lambda c: c["tool_configuration_id"])
    labels = [f'{c["tool_name"]}\n{textwrap.fill(c["algorithm"], 22)}\nconfig. {c["tool_configuration_id"]}'
              for c in configurations]
    colors = plt.get_cmap("tab10")
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    for ax, (column, title) in zip(axes.flat, METRICS):
        for i, config in enumerate(configurations, 1):
            group = [r for r in rows if r["tool_configuration_id"] == config["tool_configuration_id"]]
            values = np.array([r[column] for r in group if r[column] is not None])
            values = values[np.isfinite(values)]
            color = colors((i - 1) % 10)
            if len(values):
                # Una distribuzione costante o con un solo valore non ha densità stimabile.
                if len(values) > 1 and np.ptp(values) > 0:
                    violin = ax.violinplot([values], positions=[i], showextrema=False)
                    violin["bodies"][0].set_facecolor(color)
                    violin["bodies"][0].set_alpha(0.6)
                q1, median, q3 = np.quantile(values, [0.25, 0.5, 0.75])
                ax.vlines(i, q1, q3, color=color, linewidth=5)
                ax.scatter(i, median, color="white", edgecolor=color, zorder=3)
            ax.text(i, 1.02, f"n={len(values)}/{len(group)}",
                    transform=ax.get_xaxis_transform(), ha="center", fontsize=9)
        ax.set_xticks(range(1, len(labels) + 1), labels, fontsize=8)
        ax.set_xlim(0.5, len(labels) + 0.5)
        ax.set_title(title, pad=25)
        ax.set_ylabel("µS" if column == "amplitude_mae_us" else "Punteggio")
        if column == "amplitude_mae_us":
            ax.set_ylim(bottom=0)
        else:
            ax.set_ylim(-0.03, 1.03)
        ax.grid(axis="y", alpha=0.2)
    fig.suptitle(f"Metriche per segnale · {database.resolve().parent.name}\n{evaluation['name']}")
    fig.text(0.5, 0.02, "Punto: mediana · Barra: quartili · n: valori definiti / valutazioni\n"
             "Tutti gli scenari aggregati; MAE sulle coppie abbinate, con ampiezze native dei tool.",
             ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.07, 1, 0.94))
    output_directory.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_directory / "violin_metriche.png", dpi=300)
    plt.close(fig)
    return output_directory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--evaluation-name")
    args = parser.parse_args()
    output = args.output_directory or dataset_output_directory(
        args.database, "results", "figures") / "violin"
    print("Grafici salvati in:", create_violin_plots(
        args.database, output, args.evaluation_name))
