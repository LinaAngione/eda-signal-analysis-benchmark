"""Bland–Altman definitivi: un pannello per metodo, colori per scenario."""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import matplotlib
import numpy as np
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH, load_event_counts, load_matched_event_pairs,
    load_performance_metrics, load_report_evaluation,
)
from eda_benchmark.evaluation.tool_evaluation.plot_f1_heatmap import ordered_configurations, tool_label
from eda_benchmark.utils.paths import dataset_output_directory


def _bounds(datasets):
    x_max = max(float(x.max()) for _, x, _, _ in datasets)
    y_min = min(min(float(y.min()), loa[0], 0) for _, _, y, loa in datasets)
    y_max = max(max(float(y.max()), loa[2], 0) for _, _, y, loa in datasets)
    padding = (y_max - y_min) * .075 or .1
    return (-.02 * x_max, 1.04 * x_max or 1), (y_min-padding, y_max+padding)


def create_bland_altman_summary(database_path: Path, output_directory: Path,
                              evaluation_name: str | None = None) -> list[Path]:
    """Conteggi per segnale; tempi/ampiezze per coppia. DS con divisore N."""
    database_path = database_path.resolve()
    output_directory = output_directory.resolve()
    if output_directory == database_path:
        raise ValueError("La cartella di output non può coincidere con il database.")
    evaluation = load_report_evaluation(database_path, evaluation_name)
    name = evaluation["name"]
    configs, _, _ = load_performance_metrics(database_path, name)
    groups, seen = defaultdict(list), set()
    for row in load_event_counts(database_path, name):
        key = row["tool_configuration_id"], row["signal_id"]
        if key in seen:
            raise ValueError("Più esecuzioni per la stessa coppia segnale/tool.")
        seen.add(key)
        if row["native_scr_count"] is not None:
            groups["counts", key[0]].append((row["edart_configuration_id"], row["native_scr_count"], row["ground_truth_event_count"]))
    for row in load_matched_event_pairs(database_path, name):
        method, scenario = row["tool_configuration_id"], row["edart_configuration_id"]
        fs = row["sampling_rate_hz"]
        groups["times", method].append((scenario, row["peak_sample_tool"]/fs, row["peak_sample_gt"]/fs))
        if row["amplitude_tool_us"] is not None and math.isfinite(row["amplitude_tool_us"]):
            groups["amplitudes", method].append((scenario, row["amplitude_tool_us"], row["amplitude_gt_us"]))
    configs = ordered_configurations([c for c in configs if any(k[1] == c["tool_configuration_id"] for k in groups)])
    if not configs:
        raise ValueError("Nessun dato per i Bland–Altman complessivi.")
    scenario_ids = sorted({p[0] for points in groups.values() for p in points})
    palette = plt.get_cmap("tab10", max(len(scenario_ids), 1))
    colors = {s: palette(i) for i, s in enumerate(scenario_ids)}
    specs = {
        "counts": ("native SCR counts", "Mean of native and ground-truth counts (SCR)", "Native count − ground truth (SCR)", "One point per signal. Axis limits vary by method."),
        "times": ("SCR peak times", "Mean of method and ground-truth peak times (s)", "Method − ground truth (s)", f"One point per matched SCR pair. Matching tolerance ±{evaluation['peak_tolerance_s']:g} s."),
        "amplitudes": ("SCR amplitudes", "Mean of method and ground-truth amplitudes (µS)", "Method − ground truth (µS)", "One point per matched SCR pair with valid native amplitudes."),
    }
    output_directory.mkdir(parents=True, exist_ok=True)
    paths, summaries = [], []
    for kind, (title, xlabel, ylabel, note) in specs.items():
        prepared = {}
        for config in configs:
            method = config["tool_configuration_id"]
            points = groups[kind, method]
            if not points:
                continue
            scenarios, tool, gt = np.asarray(points, dtype=float).T
            x, y = (tool+gt)/2, tool-gt
            bias, width = float(y.mean()), 1.96*float(y.std(ddof=0))
            prepared[method] = scenarios, x, y, (bias-width, bias, bias+width)
            summaries.append((kind, method, tool_label(config), len(y), bias,
                              float(y.std(ddof=0)), bias-width, bias+width, name))
        if not prepared:
            continue
        fig, axes = plt.subplots(len(configs), 1, figsize=(10, max(5, len(configs)*3.8)), squeeze=False)
        try:
            fig.subplots_adjust(left=.12, right=.79, top=.91, bottom=.17, hspace=.52)
            fig.suptitle(f"Bland–Altman comparison of {title}", fontsize=16, fontweight="bold", y=.977)
            for index, (config, ax) in enumerate(zip(configs, axes.flat)):
                method = config["tool_configuration_id"]
                if method not in prepared:
                    ax.text(.5, .5, "No defined observations", transform=ax.transAxes, ha="center")
                    continue
                scenarios, x, y, (lower, bias, upper) = prepared[method]
                limits = _bounds([prepared[method]] if kind == "counts" else prepared.values())
                ax.set_xlim(*limits[0])
                ax.set_ylim(*limits[1])
                for scenario, color in colors.items():
                    selected = scenarios == scenario
                    ax.scatter(x[selected], y[selected], s=22 if kind == "counts" else 9,
                               color=color, alpha=.68 if kind == "counts" else .55, linewidths=0, zorder=3)
                for value, style in ((lower, ":"), (bias, "--"), (upper, ":")):
                    ax.axhline(value, color="#444444", lw=.95, ls=style, zorder=2)
                sample = "signals" if kind == "counts" else "matched pairs"
                ax.set_title(f"{chr(65+index)}   {tool_label(config)} · {len(y):,} {sample}", loc="left", fontsize=11, fontweight="bold", pad=8)
                ax.set_xlabel(xlabel, fontsize=9.5)
                ax.set_ylabel(ylabel, fontsize=9.5)
                ax.tick_params(labelsize=9)
                ax.set_axisbelow(True)
                ax.grid(color="#e8e8e8", linewidth=.6)
                decimals = 2 if kind == "counts" else 3
                for i, (caption, value) in enumerate((("Upper limit", upper), ("Bias", bias), ("Lower limit", lower))):
                    ax.text(1.045, .75-i*.21, caption, fontsize=9, transform=ax.transAxes)
                    ax.text(1.28, .75-i*.21, f"{value:.{decimals}f}".replace("-", "−"), fontsize=9.5, fontweight="bold", ha="right", transform=ax.transAxes)
            handles = [Line2D([], [], marker="o", color=colors[s], linestyle="none", markersize=6, label=f"S{s:02d}") for s in scenario_ids]
            fig.legend(handles=handles, loc="lower center", ncol=min(5, len(handles)), bbox_to_anchor=(.5, .079), frameon=False, fontsize=9)
            fig.legend(handles=[Line2D([], [], color="#444444", linestyle="--", label="Bias"),
                                Line2D([], [], color="#444444", linestyle=":", label="Descriptive limits: bias ± 1.96 SD (divisor N)")],
                       loc="lower center", bbox_to_anchor=(.5, .045), frameon=False, ncol=2, fontsize=9)
            fig.text(.5, .031, note, ha="center", fontsize=8.5)
            path = output_directory / f"bland_altman_{kind}.png"
            fig.savefig(path, dpi=300, facecolor="white")
            paths.append(path)
        finally:
            plt.close(fig)
    with (output_directory / "bland_altman_summary.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("quantity", "tool_configuration_id", "method", "n", "bias", "sd_population", "lower_limit", "upper_limit", "evaluation"))
        writer.writerows(summaries)
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--evaluation-name")
    args = parser.parse_args()
    output = args.output_directory or dataset_output_directory(args.database, "results", "figures") / "bland_altman_summary"
    for path in create_bland_altman_summary(args.database, output, args.evaluation_name):
        print(path)
