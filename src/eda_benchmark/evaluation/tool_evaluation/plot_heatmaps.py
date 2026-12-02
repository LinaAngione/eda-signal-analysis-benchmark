"""Sei heatmap della tesi, ricavate dalle viste del database selezionato."""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH, load_evaluations, load_event_counts,
    load_performance_metrics, load_report_evaluation,
)
from eda_benchmark.evaluation.tool_evaluation.plot_f1_heatmap import (
    MetricSummary, _summarize_scores, _write_metric_heatmap,
    create_performance_heatmaps, ordered_configurations,
)
from eda_benchmark.utils.paths import dataset_output_directory


def create_comparison_heatmaps(database_path: Path, output_directory: Path,
                              evaluation_name: str | None = None) -> dict[str, tuple[Path, Path]]:
    """Un PNG e un CSV per metrica. Le numerosità non sono inserite a mano.

    Conteggi: bias/MAE/RMSE delle differenze native per segnale.
    Tempi e ampiezze: media dei MAE per segnale, non media di tutti i match.
    """
    database_path = database_path.resolve()
    output_directory = output_directory.resolve()
    if output_directory == database_path:
        raise ValueError("La cartella di output non può coincidere con il database.")
    evaluation = load_report_evaluation(database_path, evaluation_name)
    name = evaluation["name"]
    configs, scenarios, _ = load_performance_metrics(database_path, name)
    configs = ordered_configurations(configs)
    rows = [r for r in load_evaluations(database_path)
            if r["evaluation_configuration_id"] == evaluation["evaluation_configuration_id"]]
    keys = [(r["signal_id"], r["tool_configuration_id"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Più valutazioni dello stesso segnale/tool: scegliere una sola ripetizione.")
    counts = load_event_counts(database_path, name)
    output_directory.mkdir(parents=True, exist_ok=True)
    results = {"F1": create_performance_heatmaps(database_path, output_directory, name)}
    specs = (
        ("Bias conteggi nativi", "native_count_bias", "Native SCR count bias by scenario", "Bias (SCR/signal)", "signed", 2),
        ("MAE conteggi nativi", "native_count_mae", "Native SCR count MAE by scenario", "MAE (SCR/signal)", "positive", 2),
        ("RMSE conteggi nativi", "native_count_rmse", "Native SCR count RMSE by scenario", "RMSE (SCR/signal)", "positive", 2),
        ("MAE tempi", "peak_mae_s", "SCR peak-time MAE by scenario", "MAE (s)", "positive", 3),
        ("MAE ampiezze", "amplitude_mae_us", "SCR amplitude MAE by scenario", "MAE (µS)", "positive", 3),
    )
    grouped = {}
    # Il massimo comune conserva il confronto cromatico fra MAE e RMSE dei conteggi.
    count_scale = 160.0
    for sheet, metric, title, unit, colour, decimals in specs:
        source = counts if metric.startswith("native_count") else rows
        values, totals = defaultdict(list), defaultdict(int)
        for row in source:
            scenario = (row["edart_configuration_id"] if metric.startswith("native_count")
                        else next(s["edart_configuration_id"] for s in scenarios if s["scenario_code"] == row["scenario_code"]))
            key = row["tool_configuration_id"], scenario
            totals[key] += 1
            value = row["native_minus_gt"] if metric.startswith("native_count") else row[metric]
            if value is None:
                continue
            if not math.isfinite(value):
                raise ValueError(f"Valore non finito per {metric}, gruppo {key}.")
            if metric == "native_count_mae":
                value = abs(value)
            elif metric == "native_count_rmse":
                value *= value
            values[key].append(float(value))
        summaries = _summarize_scores(values, totals)
        if metric == "native_count_rmse":
            summaries = {key: replace(s, mean=math.sqrt(s.mean) if s.mean is not None else None)
                         for key, s in summaries.items()}
        grouped[sheet] = metric, title, unit, colour, decimals, summaries
        if metric == "native_count_rmse":
            count_scale = max([count_scale] + [s.mean for s in summaries.values() if s.mean is not None])
    columns = ("tool_configuration_id", "edart_configuration_id", "scenario_code",
               "n_valutazioni", "n_valori_definiti", "metrica", "valore", "evaluation_configuration")
    for sheet, (metric, title, unit, colour, decimals, summaries) in grouped.items():
        defined = [s.mean for s in summaries.values() if s.mean is not None]
        maximum = max(defined, default=0)
        if colour == "signed":
            vmax = max(1, max((abs(v) for v in defined), default=0))
        elif metric.startswith("native_count"):
            vmax = count_scale
        else:
            vmax = max(.30 if metric == "peak_mae_s" else .40, maximum)
        png = output_directory / f"{metric}_heatmap.png"
        summary_path = output_directory / f"{metric}_summary.csv"
        with summary_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(columns)
            for config in configs:
                for scenario in scenarios:
                    key = config["tool_configuration_id"], scenario["edart_configuration_id"]
                    s = summaries.get(key, MetricSummary())
                    writer.writerow((*key, scenario["scenario_code"], s.evaluations, s.defined, metric,
                                     s.mean if s.mean is not None else "", name))
        subtitle = ("Errors of native SCR counts relative to ground truth" if metric.startswith("native_count")
                    else "Mean per-signal MAE for matched SCR pairs")
        _write_metric_heatmap(png, configs, scenarios, summaries, name, unit,
                              vmin=-vmax if colour == "signed" else 0, vmax=vmax,
                              colour=colour, decimals=decimals, show_all_n=False,
                              title=title, subtitle=subtitle)
        results[sheet] = png, summary_path
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--evaluation-name")
    args = parser.parse_args()
    output = args.output_directory or dataset_output_directory(args.database, "results", "figures") / "heatmaps"
    for label, (png, summary) in create_comparison_heatmaps(args.database, output, args.evaluation_name).items():
        print(f"{label}: {png}; {summary}")
