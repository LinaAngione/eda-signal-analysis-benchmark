"""Violin definitivo a sei pannelli, con tempi in scala logaritmica."""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import matplotlib
import numpy as np
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.ticker import FuncFormatter, MaxNLocator

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH, load_evaluations, load_performance_metrics, load_report_evaluation,
)
from eda_benchmark.evaluation.tool_evaluation.plot_f1_heatmap import ordered_configurations, tool_label
from eda_benchmark.utils.paths import dataset_output_directory

METRICS = (
    ("precision", "Precision", "Score"),
    ("recall", "Recall", "Score"),
    ("f1_score", "F1 score", "Score"),
    ("peak_mae_s", "Peak-time MAE", "Seconds"),
    ("amplitude_mae_us", "Amplitude MAE", "µS"),
    ("execution_time_ms", "Processing time", "Milliseconds · logarithmic scale"),
)


def create_violin_plots(database: Path, output_directory: Path, evaluation_name=None):
    """Ogni osservazione è una valutazione per segnale, con NULL esclusi."""
    database = database.resolve()
    output_directory = output_directory.resolve()
    if output_directory == database:
        raise ValueError("La cartella di output non può coincidere con il database.")
    evaluation = load_report_evaluation(database, evaluation_name)
    configs, _, _ = load_performance_metrics(database, evaluation["name"])
    rows = [r for r in load_evaluations(database)
            if r["evaluation_configuration_id"] == evaluation["evaluation_configuration_id"]]
    if not rows:
        raise ValueError("Nessuna valutazione per il violin plot.")
    keys = [(r["tool_configuration_id"], r["signal_id"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Più valutazioni dello stesso segnale/tool.")
    configs = ordered_configurations([c for c in configs if any(r["tool_configuration_id"] == c["tool_configuration_id"] for r in rows)])
    labels = [tool_label(c) for c in configs]
    labels = [label if labels.count(label) == 1 else f"{label} (cfg {c['tool_configuration_id']})" for c, label in zip(configs, labels)]
    summary = []
    colors = ("#2878A5", "#E79535", "#449777")
    fig, axes = plt.subplots(2, 3, figsize=(15, 9))
    try:
        for ax, (column, title, unit) in zip(axes.flat, METRICS):
            for i, config in enumerate(configs, 1):
                group = [r for r in rows if r["tool_configuration_id"] == config["tool_configuration_id"]]
                values = np.array([r[column] for r in group if r[column] is not None], dtype=float)
                values = values[np.isfinite(values)]
                positive = values[values > 0] if column == "execution_time_ms" else values
                data = np.log10(positive) if column == "execution_time_ms" else positive
                colour = colors[(i - 1) % len(colors)]
                if len(data):
                    if len(data) > 1 and np.ptp(data) > 0:
                        violin = ax.violinplot([data], positions=[i], widths=.75, showextrema=False, points=200)
                        violin["bodies"][0].set_facecolor(colour)
                        violin["bodies"][0].set_edgecolor(colour)
                        violin["bodies"][0].set_alpha(.55)
                    q1, median, q3 = np.quantile(data, [.25, .5, .75])
                    ax.vlines(i, q1, q3, color="#263442", linewidth=5)
                    ax.scatter(i, median, color="white", edgecolor="#263442", s=24, zorder=3)
                zero_note = f"; zero={len(values)-len(positive)}" if len(values) != len(positive) else ""
                ax.text(i, 1.015, f"n={len(data)}/{len(group)}{zero_note}", transform=ax.get_xaxis_transform(), ha="center", fontsize=8)
                quantiles = np.quantile(values, [.25, .5, .75]) if len(values) else (None, None, None)
                summary.append((column, config["tool_configuration_id"], labels[i-1], len(group), len(values), len(data), *quantiles))
            ax.set_xticks(range(1, len(labels)+1), labels, fontsize=9)
            ax.set_xlim(.5, len(labels)+.5)
            ax.set_title(title, pad=27, fontweight="bold", fontsize=12)
            ax.set_ylabel(unit)
            if column == "execution_time_ms":
                ax.yaxis.set_major_locator(MaxNLocator(integer=True))
                ax.yaxis.set_major_formatter(FuncFormatter(lambda x, _: f"{10**x:g}"))
            elif column in {"precision", "recall", "f1_score"}:
                ax.set_ylim(-.04, 1.04)
            else:
                ax.set_ylim(bottom=0)
            ax.grid(axis="y", alpha=.18)
            ax.set_axisbelow(True)
            ax.spines[["top", "right"]].set_visible(False)
        fig.suptitle("EDA method comparison · per-signal distributions", fontsize=18, fontweight="bold", y=.98)
        fig.text(.5, .923, f"All scenarios · {len(set(r['signal_id'] for r in rows))} signals · {evaluation['name']}", ha="center", fontsize=11, color="#56616B")
        fig.text(.5, .03, "White point: median · Dark bar: interquartile range · n: plotted values / evaluations\n"
                 "Matched pairs for time/amplitude errors; native amplitudes. Time density estimated in log10 space; zero times excluded from that panel.", ha="center", fontsize=9)
        fig.subplots_adjust(top=.80, bottom=.14, hspace=.65, wspace=.3)
        output_directory.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_directory / "violin_metriche.png", dpi=300, facecolor="white")
        with (output_directory / "violin_summary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(("metric", "tool_configuration_id", "method", "evaluations", "defined", "plotted", "q1", "median", "q3"))
            writer.writerows(summary)
    finally:
        plt.close(fig)
    return output_directory


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--evaluation-name")
    args = parser.parse_args()
    output = args.output_directory or dataset_output_directory(args.database, "results", "figures") / "violin"
    print("Grafici salvati in:", create_violin_plots(args.database, output, args.evaluation_name))
