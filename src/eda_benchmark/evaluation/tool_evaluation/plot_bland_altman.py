"""Crea Bland-Altman per conteggi e per match di tempi/ampiezze per scenario."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from collections import defaultdict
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
from matplotlib.lines import Line2D  # noqa: E402
from statsmodels.graphics.agreement import mean_diff_plot  # noqa: E402

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    load_event_counts,
    load_matched_event_pairs,
    DatabaseRow,
    load_report_evaluation,
)
from eda_benchmark.data_management.benchmark.insert_matching_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
)

from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402



def create_bland_altman_plots(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
    *,
    by_scenario: bool = False,
) -> list[Path]:
    """Confronta i conteggi per segnale, aggregati o separati per scenario.

    Con by_scenario=True bias e limiti sono ricalcolati per ciascun gruppo
    tool/scenario. Tutti gli eventi contribuiscono, anche quelli non abbinati.
    """

    database_path = database_path.resolve()
    output_directory = output_directory.resolve()

    rows = load_event_counts(database_path, evaluation_name)

    if not rows:
        raise ValueError(f"Nessuna valutazione trovata per: {evaluation_name}")

    groups: dict[tuple[int, int | None], list[DatabaseRow]] = defaultdict(list)
    seen_signals = set()
    for row in rows:
        key = (row["tool_configuration_id"], row["signal_id"])
        if key in seen_signals:
            raise ValueError(
                f"La configurazione {key[0]} contiene più valutazioni "
                "per lo stesso segnale: i punti non sarebbero indipendenti."
            )
        seen_signals.add(key)
        scenario_id = row["edart_configuration_id"] if by_scenario else None
        groups[row["tool_configuration_id"], scenario_id].append(row)

    # La stessa mappa mantiene i colori degli scenari coerenti fra tutti i tool.
    unique_scenarios = sorted({row["edart_configuration_id"] for row in rows})
    palette = plt.get_cmap("tab10", len(unique_scenarios))
    scenario_colors = {
        scenario_id: palette(index)
        for index, scenario_id in enumerate(unique_scenarios)
    }

    prepared = []
    bounds: dict[int, list[tuple[float, float, float, float]]] = defaultdict(list)
    for (configuration_id, scenario_id), group in sorted(groups.items()):
        if len(group) < 2:
            scenario_label = f", scenario {scenario_id}," if by_scenario else ""
            raise ValueError(
                f"La configurazione {configuration_id}{scenario_label} ha meno di due segnali."
            )

        tool_counts = [row["native_scr_count"] for row in group]
        if any(count is None for count in tool_counts):
            raise ValueError(f"Conteggio nativo mancante per la configurazione {configuration_id}. "
                             "Acquisire i conteggi prima di generare il Bland–Altman.")
        gt_counts = [row["ground_truth_event_count"] for row in group]
        tool_counts = np.asarray(tool_counts, dtype=float)
        gt_counts = np.asarray(gt_counts, dtype=float)
        differences = tool_counts - gt_counts
        means = (tool_counts + gt_counts) / 2
        bias = float(differences.mean())
        sd = float(differences.std(ddof=0))
        if by_scenario:
            bounds[scenario_id].append((
                float(means.min()), float(means.max()),
                min(0.0, float(differences.min()), bias - 1.96 * sd),
                max(0.0, float(differences.max()), bias + 1.96 * sd),
            ))
        prepared.append((configuration_id, scenario_id, group, tool_counts, gt_counts, bias, sd))

    output_directory.mkdir(parents=True, exist_ok=True)
    saved_paths = []
    for configuration_id, scenario_id, group, tool_counts, gt_counts, bias, sd in prepared:
        scenario_ids = [row["edart_configuration_id"] for row in group]
        point_colors = [scenario_colors[scenario_id] for scenario_id in scenario_ids]

        figure, axis = plt.subplots(figsize=(10, 5))
        try:
            mean_diff_plot(
                tool_counts,
                gt_counts,
                sd_limit=1.96,
                ax=axis,
                scatter_kwds={"alpha": 0.7, "s": 30, "color": point_colors},
            )
            if by_scenario:
                axis.axhline(0, color="black", linewidth=0.9)
                # Scale comuni ai tool dello stesso scenario, includendo tutti i punti.
                limits = bounds[scenario_id]
                x_min, x_max = min(b[0] for b in limits), max(b[1] for b in limits)
                y_min, y_max = min(b[2] for b in limits), max(b[3] for b in limits)
                x_padding = (x_max - x_min) * 0.04 or 0.5
                y_padding = (y_max - y_min) * 0.06 or 0.5
                axis.set_xlim(max(0, x_min - x_padding), x_max + x_padding)
                axis.set_ylim(y_min - y_padding, y_max + y_padding)
                for annotation in list(axis.texts):
                    annotation.remove()
                for label, value in (
                    ("Bias", bias),
                    ("Limite inferiore", bias - 1.96 * sd),
                    ("Limite superiore", bias + 1.96 * sd),
                ):
                    axis.text(
                        0.99, value, f"{label}: {value:.2f}",
                        transform=axis.get_yaxis_transform(), ha="right", va="bottom",
                        fontsize=9, bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none"},
                    )
            legend_handles = [
                Line2D(
                    [],
                    [],
                    marker="o",
                    linestyle="None",
                    color=scenario_colors[scenario_id],
                    alpha=0.7,
                    markersize=np.sqrt(30),
                    label=f"Scenario {scenario_id}",
                )
                for scenario_id in sorted(set(scenario_ids))
            ]
            axis.legend(
                handles=legend_handles,
                title="Scenari",
                loc="upper left",
                bbox_to_anchor=(1.02, 1),
            )
            tool_name = group[0]["tool_name"]
            algorithm = group[0]["algorithm"]
            if algorithm in {"TTP", "CDA"}:
                tool_name += f" {algorithm}"
            axis.set_title(
                f"Bland-Altman: {tool_name} (config. {configuration_id})\n"
                + (f"Scenario {scenario_id} — " if by_scenario else "")
                + f"{len(group)} segnali"
            )
            axis.set_xlabel("Media dei conteggi SCR (nativo e GT)")
            axis.set_ylabel("Conteggio nativo − GT (SCR)")
            if by_scenario:
                figure.text(0.5, 0.015,
                            "Un punto per segnale. Bias e limiti calcolati solo su questo scenario; DS con divisore N.",
                            ha="center", fontsize=8)
            figure.tight_layout(rect=(0, 0.04 if by_scenario else 0, 1, 1))
            suffix = f"_scenario_{scenario_id}" if by_scenario else ""
            output_path = output_directory / (
                f"bland_altman_conteggio_scr_nativo_valutazione_"
                f"{group[0]['evaluation_configuration_id']}_tool_{configuration_id}{suffix}.png"
            )
            figure.savefig(output_path, dpi=180)
            saved_paths.append(output_path)
        finally:
            plt.close(figure)

    return saved_paths


def _create_matched_bland_altman_plots(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str,
    measure: str,
    *, skip_insufficient: bool = False,
) -> list[Path]:
    """Un punto per match, separando configurazione tool e scenario.

    I limiti sono descrittivi: piu' match dello stesso segnale possono essere
    correlati. Per ogni scenario i tool condividono le scale degli assi.
    """

    rows = load_matched_event_pairs(database_path.resolve(), evaluation_name)
    if not rows and skip_insufficient:
        return []
    if not rows:
        raise ValueError(f"Nessuna coppia SCR abbinata trovata per: {evaluation_name}")

    # Evita di contare piu' valutazioni dello stesso segnale/configurazione.
    evaluations: dict[tuple[int, int], set[int]] = defaultdict(set)
    groups: dict[tuple[int, int], list[DatabaseRow]] = defaultdict(list)
    for row in rows:
        evaluations[row["tool_configuration_id"], row["signal_id"]].add(row["evaluation_id"])
        groups[row["tool_configuration_id"], row["edart_configuration_id"]].append(row)
    for (configuration_id, signal_id), ids in evaluations.items():
        if len(ids) > 1:
            raise ValueError(
                f"La configurazione {configuration_id} contiene piu' valutazioni "
                f"per il segnale {signal_id}: selezionare una sola ripetizione."
            )

    scenario_ids = sorted({row["edart_configuration_id"] for row in rows})
    palette = plt.get_cmap("tab10", len(scenario_ids))
    colors = {scenario_id: palette(i) for i, scenario_id in enumerate(scenario_ids)}
    prepared = []
    bounds: dict[int, list[tuple[float, float, float, float]]] = defaultdict(list)
    for (configuration_id, scenario_id), group in sorted(groups.items()):
        if measure == "times":
            valid = group
            gt = np.asarray([r["peak_sample_gt"] / r["sampling_rate_hz"] for r in valid])
            tool = np.asarray([r["peak_sample_tool"] / r["sampling_rate_hz"] for r in valid])
        else:
            valid = [r for r in group if r["amplitude_gt_us"] is not None
                     and r["amplitude_tool_us"] is not None
                     and np.isfinite(r["amplitude_gt_us"])
                     and np.isfinite(r["amplitude_tool_us"])]
            gt = np.asarray([r["amplitude_gt_us"] for r in valid])
            tool = np.asarray([r["amplitude_tool_us"] for r in valid])
        if len(valid) < 2 and skip_insufficient:
            print(f"Grafico {measure} omesso per tool {configuration_id}, scenario {scenario_id}: {len(valid)} coppie.")
            continue
        if len(valid) < 2:
            raise ValueError(
                f"La configurazione {configuration_id}, scenario {scenario_id}, "
                f"ha meno di due match validi per {measure}."
            )
        means = (tool + gt) / 2
        differences = tool - gt
        bias = float(differences.mean())
        sd = float(differences.std(ddof=0))
        bounds[scenario_id].append((float(means.min()), float(means.max()),
                                   min(0.0, float(differences.min()), bias - 1.96 * sd),
                                   max(0.0, float(differences.max()), bias + 1.96 * sd)))
        prepared.append((configuration_id, scenario_id, group, valid, tool, gt, bias, sd))

    output_directory = output_directory.resolve()
    output_directory.mkdir(parents=True, exist_ok=True)
    saved_paths = []
    unit = "s" if measure == "times" else "µS"
    quantity = "tempi dei picchi" if measure == "times" else "ampiezze SCR"
    prefix = "tempi" if measure == "times" else "ampiezze"
    for configuration_id, scenario_id, group, valid, tool, gt, bias, sd in prepared:
        first = group[0]
        tool_name = first["tool_name"]
        if first["algorithm"] in {"TTP", "CDA"}:
            tool_name += f" {first['algorithm']}"
        signal_count = len({r["signal_id"] for r in valid})
        signal_label = "segnale" if signal_count == 1 else "segnali"
        figure, axis = plt.subplots(figsize=(10, 5.5))
        try:
            mean_diff_plot(tool, gt, sd_limit=1.96, ax=axis,
                           scatter_kwds={"alpha": 0.7, "s": 25, "color": colors[scenario_id]})
            axis.axhline(0, color="black", linewidth=0.9)
            scenario_bounds = bounds[scenario_id]
            x_min = min(b[0] for b in scenario_bounds)
            x_max = max(b[1] for b in scenario_bounds)
            y_min = min(b[2] for b in scenario_bounds)
            y_max = max(b[3] for b in scenario_bounds)
            x_padding = (x_max - x_min) * 0.04 or 0.05
            y_padding = (y_max - y_min) * 0.06 or 0.05
            axis.set_xlim(max(0, x_min - x_padding), x_max + x_padding)
            axis.set_ylim(y_min - y_padding, y_max + y_padding)
            # Le etichette seguono le linee anche con scale comuni fra tool.
            for annotation in list(axis.texts):
                annotation.remove()
            for label, value in (
                ("Bias", bias),
                ("Limite inferiore", bias - 1.96 * sd),
                ("Limite superiore", bias + 1.96 * sd),
            ):
                axis.text(
                    0.99, value, f"{label}: {value:.3f}",
                    transform=axis.get_yaxis_transform(), ha="right", va="bottom",
                    fontsize=9, bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none"},
                )
            axis.set_title(
                f"Bland-Altman: {tool_name} (config. {configuration_id}), scenario {scenario_id}\n"
                f"{len(valid)} match di {signal_count} {signal_label} — {quantity}"
            )
            axis.set_xlabel(f"Media della coppia tool e GT ({unit})")
            axis.set_ylabel(f"Differenza della coppia: tool - GT ({unit})")
            axis.legend(handles=[
                Line2D([], [], color="black", linewidth=0.9, label="Differenza zero"),
                Line2D([], [], color="gray", linestyle="--", label="Bias"),
                Line2D([], [], color="gray", linestyle=":", label="Bias ± 1,96 DS"),
            ], loc="lower center", bbox_to_anchor=(0.5, -0.32), ncol=3, frameon=False)
            excluded = len(group) - len(valid)
            notes = "Un punto per match. Limiti descrittivi; match dello stesso segnale possono essere correlati."
            if excluded:
                notes += f" Esclusi {excluded} match senza ampiezze finite."
            figure.text(0.5, 0.015, notes, ha="center", fontsize=8)
            figure.tight_layout(rect=(0, 0.04, 1, 1))
            output_path = output_directory / (
                f"bland_altman_{prefix}_scr_valutazione_{first['evaluation_configuration_id']}_"
                f"tool_{configuration_id}_scenario_{scenario_id}.png"
            )
            figure.savefig(output_path, dpi=180)
            saved_paths.append(output_path)
        finally:
            plt.close(figure)
    return saved_paths


def create_time_bland_altman_plots(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
) -> list[Path]:
    """Confronta i tempi di ogni match: un PNG per tool e scenario."""
    return _create_matched_bland_altman_plots(
        database_path, output_directory, evaluation_name, "times",
    )


def create_amplitude_bland_altman_plots(
    database_path: Path,
    output_directory: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
    *, skip_insufficient: bool = False,
) -> list[Path]:
    """Confronta le ampiezze native di ogni match, per tool e scenario."""
    return _create_matched_bland_altman_plots(
        database_path, output_directory, evaluation_name, "amplitudes", skip_insufficient=skip_insufficient,
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crea Bland-Altman dei conteggi e dei singoli match per scenario."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--output-directory", type=Path
    )
    parser.add_argument("--evaluation-name")
    parser.add_argument(
        "--measure",
        choices=("counts", "times", "amplitudes", "both", "all"),
        default="all",
        help="counts: conteggi complessivi e per scenario; times: tempi per scenario; amplitudes: ampiezze per scenario; "
        "both: counts e tempi; all: tutti (default).",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    output_directory = arguments.output_directory or dataset_output_directory(arguments.database, "results", "figures") / "bland_altman"
    evaluation_name = arguments.evaluation_name or load_report_evaluation(arguments.database)["name"]
    paths = []
    if arguments.measure in {"counts", "both", "all"}:
        for by_scenario in (False, True):
            paths.extend(
                create_bland_altman_plots(
                    arguments.database,
                    output_directory,
                    evaluation_name,
                    by_scenario=by_scenario,
                )
            )
    if arguments.measure in {"times", "both", "all"}:
        paths.extend(
            create_time_bland_altman_plots(
                arguments.database,
                output_directory,
                evaluation_name,
            )
        )
    if arguments.measure in {"amplitudes", "all"}:
        paths.extend(
            create_amplitude_bland_altman_plots(
                arguments.database,
                output_directory,
                evaluation_name,
            )
        )
    for path in paths:
        print(f"Creato: {path}")
