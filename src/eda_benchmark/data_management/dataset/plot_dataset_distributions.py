"""Distribuzioni descrittive di picchi e ampiezze SCR della ground truth."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
import textwrap
from collections import defaultdict
from pathlib import Path

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "eda_benchmark_matplotlib"),
)
import matplotlib  # noqa: E402
import numpy as np  # noqa: E402

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, MaxNLocator  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    load_dataset_characteristics,
)

from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402

COUNT_COLOR = "#137F81"
AMPLITUDE_COLOR = "#3B66A1"


def create_thesis_panels(groups, counts, amplitudes, count_edges, amplitude_edges, output):
    """Pannelli singoli della tesi; osservazioni oltre i baffi sempre visibili."""
    color, line = "#a8cbdc", "#264b60"
    for feature, column, population, edges, title, ylabel, histogram_name, box_name in (
        ("counts", 1, counts, count_edges, "Ground-truth SCR count per signal", "Ground-truth SCRs per signal", "histogram_counts", "boxplot_counts"),
        ("amplitudes", 2, amplitudes, amplitude_edges, "Ground-truth SCR amplitude", "SCR amplitude (µS)", "histogram_amplitudes", "boxplot_amplitudes"),
    ):
        fig, ax = plt.subplots(figsize=(8.5, 4.8))
        try:
            values = [group[column] for group in groups]
            ax.boxplot(values, widths=.55, showfliers=True, showmeans=True, patch_artist=True,
                       boxprops=dict(facecolor=color, edgecolor=line, linewidth=1.2),
                       medianprops=dict(color=line, linewidth=1.8),
                       whiskerprops=dict(color=line, linewidth=1.1), capprops=dict(color=line, linewidth=1.1),
                       meanprops=dict(marker="D", markerfacecolor="white", markeredgecolor=line, markersize=5),
                       flierprops=dict(marker="o", markerfacecolor="#5f8fa8", markeredgecolor=line, markersize=3.1, alpha=.67))
            labels = [f"S{g[0]['edart_configuration_id']:02d}\nn = {len(g[column]):,}" for g in groups]
            ax.set_xticks(range(1, len(groups)+1), labels, fontsize=8)
            ax.set_xlabel("Scenario", fontsize=10, labelpad=9)
            ax.set_title(title + " by scenario", fontsize=12.5, pad=15, fontweight="bold")
            ax.set_ylabel(ylabel)
            maximum = float(max(population)) if len(population) else 0
            ax.set_ylim(-.6 if feature == "counts" else 0, max(30 if feature == "counts" else 2, maximum*1.06))
            ax.set_axisbelow(True)
            ax.grid(axis="y", color="#dde3e7", linewidth=.7, linestyle="--")
            ax.spines[["top", "right"]].set_visible(False)
            fig.legend(handles=[Patch(facecolor=color, edgecolor=line, label="Box: 25th–75th percentiles"),
                       Line2D([], [], color=line, lw=1.8, label="Median"),
                       Line2D([], [], marker="D", color="none", markerfacecolor="white", markeredgecolor=line, label="Mean"),
                       Line2D([], [], marker="o", color="none", markerfacecolor="#5f8fa8", markeredgecolor=line, markersize=3.1, label="Observations beyond whiskers")],
                       loc="lower center", bbox_to_anchor=(.52, .04), ncol=2, fontsize=8, frameon=False)
            fig.text(.12, .015, "Whiskers: most extreme observations within 1.5 IQR of the quartiles.", fontsize=7.8)
            fig.subplots_adjust(left=.10, right=.985, top=.87, bottom=.27)
            save_figure(fig, output, box_name)
        finally:
            plt.close(fig)
        fig, ax = plt.subplots(figsize=(8.5, 4.8))
        try:
            histogram(ax, population, edges, COUNT_COLOR if feature == "counts" else AMPLITUDE_COLOR)
            ax.set_title(title + " distribution", fontsize=13, pad=15)
            ax.set_xlabel(ylabel)
            ax.set_ylabel("Signals" if feature == "counts" else "SCR events")
            ax.text(.97, .95, f"n = {len(population):,}", transform=ax.transAxes, ha="right", va="top")
            style_axis(ax, integer_x=feature == "counts")
            ax.set_xlim(-.5 if feature == "counts" else 0, edges[-1])
            fig.tight_layout()
            save_figure(fig, output, histogram_name)
        finally:
            plt.close(fig)


def summarize(values: np.ndarray) -> dict:
    """Quantili lineari; DS campionaria con divisore N-1, vuota per N<2."""
    if not len(values):
        return dict.fromkeys(
            ["n", "media", "mediana", "ds_campionaria", "min", "p05", "q1", "q3", "p95", "max"],
            None,
        ) | {"n": 0}
    p05, q1, median, q3, p95 = np.percentile(values, [5, 25, 50, 75, 95], method="linear")
    return {
        "n": len(values), "media": float(np.mean(values)), "mediana": float(median),
        "ds_campionaria": float(np.std(values, ddof=1)) if len(values) > 1 else None,
        "min": float(np.min(values)), "p05": float(p05), "q1": float(q1),
        "q3": float(q3), "p95": float(p95), "max": float(np.max(values)),
    }


def prepare_data(signal_rows: list, event_rows: list) -> tuple[list[dict], list[dict]]:
    if not signal_rows:
        raise ValueError("Nessun segnale completato nel database.")
    signals = [dict(row) for row in signal_rows]
    events = [dict(row) for row in event_rows]
    by_signal = {row["signal_id"]: row for row in signals}
    grouped: dict[int, list[dict]] = defaultdict(list)
    for signal in signals:
        fs, duration = signal["sampling_rate_hz"], signal["duration_s"]
        if not np.isfinite(fs) or not np.isfinite(duration) or min(fs, duration) <= 0:
            raise ValueError("Durata o frequenza non valida.")
        if signal["sample_count"] != round(fs * duration):
            raise ValueError(f"Campioni incoerenti: segnale {signal['signal_id']}.")
    for event in events:
        signal = by_signal[event["signal_id"]]
        amplitude = event["amplitude_gt_us"]
        if not np.isfinite(amplitude) or amplitude <= 0:
            raise ValueError(f"Ampiezza GT non valida: evento {event['ground_truth_event_id']}.")
        if not 0 <= event["peak_sample_gt"] < signal["sample_count"]:
            raise ValueError(f"Picco fuori dal segnale: evento {event['ground_truth_event_id']}.")
        grouped[event["signal_id"]].append(event)
        event["scenario_code"] = signal["scenario_code"]
        event["peak_time_gt_s"] = event["peak_sample_gt"] / signal["sampling_rate_hz"]
    for signal in signals:
        duration = signal["duration_s"]
        signal_events = grouped[signal["signal_id"]]
        if [e["event_number"] for e in signal_events] != list(range(1, len(signal_events) + 1)):
            raise ValueError("Numerazione degli eventi non consecutiva.")
        if signal["ground_truth_peak_count"] != len(signal_events):
            raise ValueError(f"Conteggio SCR incoerente: segnale {signal['signal_id']}.")
        amplitudes = np.array([e["amplitude_gt_us"] for e in signal_events])
        signal["picchi_al_minuto"] = len(signal_events) * 60 / duration
        signal["ampiezza_media_scr_us"] = float(np.mean(amplitudes)) if len(amplitudes) else None
        signal["ampiezza_mediana_scr_us"] = float(np.median(amplitudes)) if len(amplitudes) else None
    return signals, events


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def italian(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def style_axis(axis, *, integer_x: bool = False) -> None:
    axis.spines[["top", "right"]].set_visible(False)
    axis.spines[["left", "bottom"]].set_color("#B7BEC6")
    axis.grid(axis="y", color="#E1E5EA", linewidth=0.6)
    axis.set_axisbelow(True)
    axis.yaxis.set_major_formatter(FuncFormatter(lambda x, _: italian(x, 0)))
    if integer_x:
        axis.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=8))
    else:
        axis.xaxis.set_major_formatter(FuncFormatter(lambda x, _: italian(x, 2)))


def save_figure(fig, output: Path, name: str) -> None:
    fig.savefig(output / f"{name}.png", dpi=220, facecolor="white")
    fig.savefig(output / f"{name}.svg", facecolor="white")
    plt.close(fig)


def histogram(axis, values, edges, color, *, percent: bool = False) -> None:
    if len(values):
        weights = np.full(len(values), 100 / len(values)) if percent else None
        axis.hist(values, bins=edges, weights=weights, color=color, rwidth=0.91)
    else:
        axis.text(0.5, 0.5, "Nessuna SCR", transform=axis.transAxes, ha="center")


def create_distributions(database_path: Path, output_directory: Path) -> dict:
    database_path, output = database_path.resolve(), output_directory.resolve()
    if output.is_file() or output == database_path:
        raise ValueError("L'output deve essere una cartella, distinta dal database.")
    signals, events = prepare_data(*load_dataset_characteristics(database_path))
    if len({s["duration_s"] for s in signals}) != 1:
        raise ValueError("Per confrontare il numero di picchi servono segnali di uguale durata.")
    output.mkdir(parents=True, exist_ok=True)
    counts = np.array([s["ground_truth_peak_count"] for s in signals])
    amplitudes = np.array([e["amplitude_gt_us"] for e in events])
    count_edges = np.arange(-0.5, int(counts.max()) + 1.5, 1)
    amplitude_edges = np.histogram_bin_edges(amplitudes, bins="fd") if len(amplitudes) else np.array([0., 1.])
    scenarios = {}
    for signal in signals:
        scenarios.setdefault(signal["scenario_code"], signal)
    groups = []
    for code, meta in scenarios.items():
        scenario_signals = [s for s in signals if s["scenario_code"] == code]
        scenario_events = [e for e in events if e["scenario_code"] == code]
        groups.append((
            meta, np.array([s["ground_truth_peak_count"] for s in scenario_signals]),
            np.array([e["amplitude_gt_us"] for e in scenario_events]),
        ))
    summaries = []
    for code, count_values, amp_values in [("TUTTI", counts, amplitudes)] + [
        (m["scenario_code"], c, a) for m, c, a in groups
    ]:
        for feature, population, unit, values in (
            ("ground_truth_peak_count", "segnali", "picchi/segnale", count_values),
            ("amplitude_gt_us", "eventi SCR", "uS", amp_values),
        ):
            summaries.append({
                "scenario_code": code, "caratteristica": feature,
                "popolazione": population, "unita": unit, **summarize(values),
            })
    write_csv(output / "riepilogo_statistico.csv", summaries, list(summaries[0]))
    write_csv(output / "caratteristiche_per_segnale.csv", signals, [
        "signal_id", "generation_id", "scenario_code", "description", "duration_s",
        "sampling_rate_hz", "sample_count", "ground_truth_peak_count", "picchi_al_minuto",
        "ampiezza_media_scr_us", "ampiezza_mediana_scr_us",
    ])
    write_csv(output / "ampiezze_eventi_gt.csv", events, [
        "ground_truth_event_id", "signal_id", "scenario_code", "event_number",
        "peak_sample_gt", "peak_time_gt_s", "amplitude_gt_us",
    ])
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 12,
        "axes.labelsize": 11, "svg.fonttype": "none",
    })
    # Ogni segnale pesa una volta nel primo pannello; ogni SCR nel secondo.
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 5.2))
    for axis, values, edges, color, title, xlabel in (
        (axes[0], counts, count_edges, COUNT_COLOR, "Numero di picchi per segnale", "Picchi SCR teorici / segnale"),
        (axes[1], amplitudes, amplitude_edges, AMPLITUDE_COLOR, "Ampiezza delle singole SCR", "Ampiezza teorica SCR (µS)"),
    ):
        histogram(axis, values, edges, color)
        style_axis(axis, integer_x=axis is axes[0])
        axis.set_title(title, loc="left", pad=12)
        axis.set_xlabel(xlabel)
        axis.set_ylabel("Numero di segnali" if axis is axes[0] else "Numero di SCR")
        axis.yaxis.set_major_locator(MaxNLocator(integer=True, nbins=6))
        stats = summarize(values)
        if stats["n"]:
            axis.axvline(stats["mediana"], color="#34404B", ls="--", lw=1.3)
            digits = 1 if axis is axes[0] else 3
            axis.text(0.97, 0.97, f"n = {stats['n']}\nMedia = {italian(stats['media'], digits)}\nMediana = {italian(stats['mediana'], digits)}",
                      transform=axis.transAxes, va="top", ha="right", linespacing=1.5)
    axes[0].set_xlim(-0.5, count_edges[-1])
    axes[1].set_xlim(0, amplitude_edges[-1])
    duration = italian(signals[0]["duration_s"], 0)
    fig.suptitle(f"Distribuzione della ground truth · {len(signals)} segnali da {duration} s", x=0.075, ha="left", fontsize=16)
    fig.text(0.075, 0.025, "Linea tratteggiata: mediana. Conteggi: una osservazione per segnale. Ampiezze: una osservazione per SCR.", fontsize=9, color="#52606C")
    fig.subplots_adjust(left=0.075, right=0.98, top=0.83, bottom=0.17, wspace=0.26)
    save_figure(fig, output, "01_distribuzioni_complessive")
    # Boxplot + tutti i valori: nessuna rimozione degli eventi estremi.
    fig, axes = plt.subplots(1, 2, figsize=(14.5, max(6., 0.58 * len(groups) + 2.0)), sharey=True)
    positions = np.arange(1, len(groups) + 1)
    labels = [f"{index:02d} · " + textwrap.fill(m["description"].replace("densita'", "densità"), width=31)
              for index, (m, _, _) in enumerate(groups, 1)]
    rng = np.random.default_rng(0)
    for axis, feature_index, color, title, xlabel in (
        (axes[0], 1, COUNT_COLOR, "Picchi per segnale", "Picchi SCR teorici / segnale"),
        (axes[1], 2, AMPLITUDE_COLOR, "Ampiezza per evento SCR", "Ampiezza teorica SCR (µS)"),
    ):
        for pos, group in zip(positions, groups):
            values = group[feature_index]
            if len(values):
                axis.boxplot([values], positions=[pos], orientation="horizontal", widths=0.5,
                             showfliers=False, manage_ticks=False, patch_artist=True,
                             boxprops={"facecolor": color, "alpha": 0.2, "edgecolor": color},
                             medianprops={"color": "#202C38", "linewidth": 1.5},
                             whiskerprops={"color": color}, capprops={"color": color})
                jitter = np.linspace(-0.19, 0.19, len(values)) if feature_index == 1 else rng.uniform(-0.18, 0.18, len(values))
                axis.scatter(values, pos + jitter, color=color, s=23 if feature_index == 1 else 9,
                             alpha=0.8 if feature_index == 1 else 0.32, edgecolors="none", zorder=3)
            axis.text(1.015, pos, f"n={len(values)}", transform=axis.get_yaxis_transform(), va="center", fontsize=9, color="#52606C")
        axis.set_title(title, loc="left", pad=13)
        axis.set_xlabel(xlabel)
        style_axis(axis, integer_x=feature_index == 1)
        axis.grid(axis="y", visible=False)
        axis.grid(axis="x", color="#E1E5EA", linewidth=0.6)
    axes[0].set_yticks(positions, labels)
    axes[0].set_ylim(len(groups) + 0.7, 0.3)
    axes[0].set_xlim(-0.5, counts.max() + 1)
    axes[1].set_xlim(0, max(1., amplitudes.max() * 1.06) if len(amplitudes) else 1.)
    fig.suptitle("Caratteristiche della ground truth per scenario", x=0.04, ha="left", fontsize=16)
    fig.text(0.04, 0.025, "Punti: tutti i dati. Box: 25°–75° percentile; linea: mediana. Baffi: valori entro 1,5 × IQR.\nn indica i segnali a sinistra e le SCR a destra. Le ampiezze sono raggruppate per evento.", fontsize=9, color="#52606C")
    fig.subplots_adjust(left=0.27, right=0.94, top=0.86, bottom=0.14, wspace=0.30)
    save_figure(fig, output, "02_confronto_scenari")
    # Stesse classi e scale in ogni scenario, percentuali con denominatori espliciti.
    fig, axes = plt.subplots(len(groups), 2, figsize=(12.8, max(4., 1.85 * len(groups) + 1.7)), squeeze=False, sharex="col", sharey="col")
    max_count_pct = max(np.histogram(c, count_edges)[0].max() * 100 / len(c) for _, c, _ in groups)
    max_amp_pct = max((np.histogram(a, amplitude_edges)[0].max() * 100 / len(a) if len(a) else 0) for _, _, a in groups)
    for index, (meta, count_values, amp_values) in enumerate(groups):
        for col, values, edges, color in (
            (0, count_values, count_edges, COUNT_COLOR), (1, amp_values, amplitude_edges, AMPLITUDE_COLOR),
        ):
            axis = axes[index, col]
            histogram(axis, values, edges, color, percent=True)
            style_axis(axis, integer_x=col == 0)
            axis.set_ylim(0, max(10., (max_count_pct if col == 0 else max_amp_pct) * 1.17))
            axis.set_ylabel("Segnali (%)" if col == 0 else "SCR (%)", fontsize=9)
            axis.text(0.97, 0.93, f"n={len(values)}", transform=axis.transAxes, va="top", ha="right", fontsize=9)
        axes[index, 0].set_title(f"{index + 1:02d} · {meta['description'].replace(chr(39), '’')}", loc="left", fontsize=10, pad=7)
    axes[-1, 0].set_xlim(-0.5, count_edges[-1])
    axes[-1, 1].set_xlim(0, amplitude_edges[-1])
    axes[-1, 0].set_xlabel("Picchi SCR teorici / segnale")
    axes[-1, 1].set_xlabel("Ampiezza teorica SCR (µS)")
    fig.suptitle("Distribuzioni per scenario · classi e scale comuni", x=0.075, ha="left", fontsize=16)
    fig.text(0.075, 0.022, "Ogni pannello con dati somma al 100%. Sinistra: percentuale dei segnali; destra: percentuale delle SCR dello scenario.\nConteggi: classi di un picco. Ampiezze: classi comuni definite sul dataset completo con la regola di Freedman–Diaconis.", fontsize=9, color="#52606C")
    fig.subplots_adjust(left=0.075, right=0.98, top=0.945 if len(groups) >= 5 else 0.84,
                        bottom=0.065 if len(groups) >= 5 else 0.18, hspace=0.6, wspace=0.26)
    save_figure(fig, output, "03_istogrammi_per_scenario")
    create_thesis_panels(groups, counts, amplitudes, count_edges, amplitude_edges, output)
    report = {
        "database": str(database_path), "signals": len(signals), "events_scr_gt": len(events),
        "scenarios": len(groups), "counts": summarize(counts), "amplitudes_us": summarize(amplitudes),
        "count_bin_edges": count_edges.tolist(), "amplitude_bin_edges_us": amplitude_edges.tolist(),
        "population_counts": "one observation per completed signal, including zero-event signals",
        "population_amplitudes": "one observation per SCR GT; signals with more SCR contribute more observations",
        "checks": "event numbering, peaks within signals, finite positive amplitudes, counts vs generation, foreign keys",
    }
    (output / "verifica.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    methodology = """# Distribuzioni della ground truth EDA

I grafici descrivono il dataset sintetico generato, con una vista complessiva e
una per scenario. Non usano i picchi rilevati dai tool.

- `01_distribuzioni_complessive`: istogrammi dei picchi per segnale e delle ampiezze SCR.
- `02_confronto_scenari`: boxplot con tutti i singoli valori sovrapposti.
- `03_istogrammi_per_scenario`: istogrammi con classi e scale uguali fra scenari.

Ogni figura è disponibile in PNG a 220 dpi e SVG vettoriale.
`caratteristiche_per_segnale.csv` contiene un record per segnale;
`ampiezze_eventi_gt.csv` contiene un record per evento;
`riepilogo_statistico.csv` contiene le statistiche globali e per scenario.
`verifica.json` conserva i conteggi, le classi degli istogrammi e il database di origine.

## Definizioni e formule

- Picchi: numero di righe in `ground_truth_scr_event` per segnale completato, anche zero.
  Sono picchi teorici delle singole SCR: le sovrapposizioni possono produrre meno
  massimi osservabili nella curva fasica. Il conteggio viene ricavato dagli
  eventi ground truth, senza un secondo conteggio salvato nella generazione.
- Ampiezza: `amplitude_gt_us`, in µS, teorica della singola SCR isolata.
  Non coincide necessariamente con l'altezza della curva osservata o della
  componente fasica sommata in corrispondenza del picco.
- Tempo del picco: `peak_sample_gt / sampling_rate_hz`, in secondi.
- Picchi/minuto: `ground_truth_peak_count * 60 / duration_s`.
- Media: `sum(x_i)/N`; DS campionaria: `sqrt(sum((x_i-media)^2)/(N-1))`,
  non definita per N<2 (campo vuoto nei CSV).
- Mediana, quartili, p05 e p95: percentili 50, 25, 75, 5 e 95 con interpolazione
  lineare (`numpy.percentile(method="linear")`); min e max sono i valori estremi.
- Boxplot: box fra q1 e q3; baffi fino ai dati più estremi entro
  `[q1-1.5*IQR, q3+1.5*IQR]`, con `IQR=q3-q1`. Tutti i valori, anche oltre
  i baffi, compaiono come punti. Lo spostamento verticale dei punti migliora
  la leggibilità e non modifica i valori sull'asse orizzontale.
- Istogrammi globali: frequenze assolute. Per scenario: `100*nella_classe/N`,
  con N pari ai segnali oppure alle SCR dello scenario. La somma delle classi
  vale 100%. Ampiezze: bordi comuni calcolati con Freedman–Diaconis sul totale
  degli eventi; larghezza di riferimento `2*IQR/N^(1/3)` (NumPy adatta il numero
  intero di classi all'intervallo dei dati). Nessun valore estremo viene escluso.
- Le ampiezze globali aggregano gli eventi: i segnali con più SCR pesano di più.
  Le medie e mediane delle ampiezze **per segnale** sono conservate separatamente
  nel relativo CSV; non sono usate come osservazioni negli istogrammi SCR.
- Un segnale senza SCR contribuisce con zero al conteggio, ma ha media e mediana
  dell'ampiezza non definite. Un gruppo senza eventi ha statistiche d'ampiezza
  vuote e N=0.

Le statistiche sono descrittive del dataset presente. Piccole differenze fra
scenari non dimostrano da sole differenze fra distribuzioni generatrici:
nel generatore attuale le ampiezze seguono la stessa regola
`10**Normal(-0.496, 0.200)` in tutti gli scenari.

Il database è aperto in sola lettura; segnali, tool e matching restano intatti.
Per aggiornare i grafici, dalla radice del progetto:

```powershell
python src/eda_benchmark/data_management/dataset/plot_dataset_distributions.py
```

Opzioni: `--database` e `--output-directory`.
"""
    (output / "README.md").write_text(methodology, encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path)
    args = parser.parse_args()
    output_directory = args.output_directory or dataset_output_directory(args.database, "results", "figures") / "distribuzioni_ground_truth"
    result = create_distributions(args.database, output_directory)
    print(f"Grafici salvati in: {output_directory.resolve()}")
    print(f"Segnali: {result['signals']}; scenari: {result['scenarios']}; SCR GT: {result['events_scr_gt']}")
