"""Disegna EDA e fasica con gli abbinamenti gia' salvati nel database."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import numpy as np


SRC_DIRECTORY = Path(__file__).resolve().parents[2]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.database.main.insert_evaluation_configuration import (  # noqa: E402
    DEFAULT_EVALUATION_NAME,
)
from eda_benchmark.pipelines.common import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    PROJECT_ROOT,
    load_signal,
)


DEFAULT_PLOTS_DIRECTORY = (
    PROJECT_ROOT / "results" / "evaluation" / "event_matching" / "plots"
)


@dataclass(frozen=True)
class PeakEvent:
    event_id: int
    event_number: int
    peak_sample: int


@dataclass(frozen=True)
class SavedMatching:
    evaluation_id: int
    signal_id: int
    tool_configuration_id: int
    tool_code: str
    tool_name: str
    algorithm: str
    repetition: int
    tolerance_seconds: float
    ground_truth: tuple[PeakEvent, ...]
    detections: tuple[PeakEvent, ...]
    pairs: tuple[tuple[int, int], ...]


def load_saved_matchings(
    database_path: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
    signal_id: int | None = None,
    tool_configuration_id: int | None = None,
) -> list[SavedMatching]:
    """Legge eventi e coppie per valutazione, senza ricalcolare il matching."""

    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

    database_uri = database_path.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(database_uri, uri=True)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        evaluations = connection.execute(
            """
            SELECT v.id_valutazione, e.id_segnale, e.id_config_tool,
                   t.codice_tool, t.nome, ct.algoritmo, e.numero_ripetizione,
                   cv.tolleranza_picco_s, e.id_esecuzione_tool
            FROM valutazione_esecuzione AS v
            JOIN esecuzione_tool AS e USING (id_esecuzione_tool)
            JOIN configurazione_tool AS ct USING (id_config_tool)
            JOIN tool_eda AS t USING (id_tool)
            JOIN configurazione_valutazione AS cv USING (id_config_valutazione)
            WHERE cv.nome = ? AND e.stato = 'COMPLETATA'
              AND (? IS NULL OR e.id_segnale = ?)
              AND (? IS NULL OR e.id_config_tool = ?)
            ORDER BY e.id_segnale, e.id_config_tool, e.numero_ripetizione
            """,
            (evaluation_name, signal_id, signal_id,
             tool_configuration_id, tool_configuration_id),
        ).fetchall()
        if not evaluations:
            raise ValueError(
                f"Nessuna valutazione salvata per {evaluation_name} "
                "con i filtri richiesti. Eseguire prima il matching."
            )

        matchings = []
        for row in evaluations:
            gt_rows = connection.execute(
                """
                SELECT id_evento_gt, numero_evento, peak_sample_gt
                FROM evento_scr_gt WHERE id_segnale = ?
                ORDER BY numero_evento
                """, (row[1],),
            ).fetchall()
            tool_rows = connection.execute(
                """
                SELECT id_evento_tool, numero_evento, peak_sample
                FROM evento_scr_tool WHERE id_esecuzione_tool = ?
                ORDER BY numero_evento
                """, (row[8],),
            ).fetchall()
            pairs = connection.execute(
                """
                SELECT id_evento_gt, id_evento_tool
                FROM abbinamento_evento WHERE id_valutazione = ?
                ORDER BY id_evento_gt, id_evento_tool
                """, (row[0],),
            ).fetchall()
            matchings.append(SavedMatching(
                evaluation_id=int(row[0]), signal_id=int(row[1]),
                tool_configuration_id=int(row[2]), tool_code=str(row[3]),
                tool_name=str(row[4]), algorithm=str(row[5]),
                repetition=int(row[6]), tolerance_seconds=float(row[7]),
                ground_truth=tuple(PeakEvent(*map(int, event)) for event in gt_rows),
                detections=tuple(PeakEvent(*map(int, event)) for event in tool_rows),
                pairs=tuple((int(gt), int(tool)) for gt, tool in pairs),
            ))
    return matchings


def _add_matching_markers(
    axis,
    values: np.ndarray,
    sampling_rate_hz: float,
    matching: SavedMatching,
    *,
    show_pair_labels: bool,
) -> None:
    gt_by_id = {event.event_id: event for event in matching.ground_truth}
    tool_by_id = {event.event_id: event for event in matching.detections}
    matched_gt = {gt for gt, _ in matching.pairs}
    matched_tool = {tool for _, tool in matching.pairs}

    groups = (
        ([event for event in matching.ground_truth if event.event_id in matched_gt],
         "o", "#1764B1", "Ground truth abbinata (TP)", True),
        ([event for event in matching.detections if event.event_id in matched_tool],
         "x", "#16804A", "Tool abbinato (TP)", False),
        ([event for event in matching.ground_truth if event.event_id not in matched_gt],
         "^", "#C47700", "Ground truth non rilevata (FN)", True),
        ([event for event in matching.detections if event.event_id not in matched_tool],
         "x", "#D23838", "Tool senza abbinamento (FP)", False),
    )
    for events, marker, color, label, hollow in groups:
        samples = np.asarray([event.peak_sample for event in events], dtype=int)
        options = {"edgecolors": color, "facecolors": "none"} if hollow else {"color": color}
        axis.scatter(
            samples / sampling_rate_hz, values[samples],
            marker=marker, s=65 if hollow else 45, linewidths=1.6,
            label=label, zorder=4, **options,
        )

    label_positions: list[tuple[float, float]] = []
    value_range = max(float(np.ptp(values)), 1e-6)
    duration = (len(values) - 1) / sampling_rate_hz
    label_spacing_x = duration / 30
    label_spacing_y = value_range * 0.10
    for index, (gt_id, tool_id) in enumerate(matching.pairs):
        gt = gt_by_id[gt_id]
        tool = tool_by_id[tool_id]
        times = np.asarray([gt.peak_sample, tool.peak_sample]) / sampling_rate_hz
        heights = values[[gt.peak_sample, tool.peak_sample]]
        axis.plot(
            times, heights, color="#16804A", linewidth=1.2, alpha=0.8,
            label="Collegamento della coppia" if index == 0 else None,
            zorder=3,
        )
        if show_pair_labels:
            center_time = float(np.mean(times))
            label_time = float(np.clip(
                center_time, label_spacing_x / 2, duration - label_spacing_x / 2,
            ))
            label_height = float(np.max(heights)) + value_range * 0.08
            # Distribuisce in altezza le etichette di eventi vicini.
            while any(
                abs(label_time - previous_time) < label_spacing_x
                and abs(label_height - previous_height) < label_spacing_y
                for previous_time, previous_height in label_positions
            ):
                label_height += label_spacing_y * 1.05
            label_positions.append((label_time, label_height))
            axis.annotate(
                f"{gt.event_number}↔{tool.event_number}",
                xy=(center_time, float(np.max(heights))),
                xytext=(label_time, label_height), textcoords="data",
                ha="center", va="bottom", fontsize=8, color="#245B3C",
                arrowprops={"arrowstyle": "-", "color": "#A2B6A8", "lw": 0.6},
            )
    if label_positions:
        axis.set_ylim(
            float(np.min(values)) - value_range * 0.10,
            max(float(np.max(values)), max(height for _, height in label_positions))
            + value_range * 0.12,
        )


def save_matching_plot(
    image_path: Path,
    matching: SavedMatching,
    observed_eda: np.ndarray,
    phasic_gt: np.ndarray,
    sampling_rate_hz: float,
    scenario_code: str,
    generation_id: int,
) -> None:
    """Salva una nuova figura; la funzione di disegno del generatore resta separata."""

    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    gt_ids = {event.event_id for event in matching.ground_truth}
    tool_ids = {event.event_id for event in matching.detections}
    if any(gt not in gt_ids or tool not in tool_ids for gt, tool in matching.pairs):
        raise ValueError(f"Abbinamenti incoerenti nella valutazione {matching.evaluation_id}.")
    if (len({gt for gt, _ in matching.pairs}) != len(matching.pairs)
            or len({tool for _, tool in matching.pairs}) != len(matching.pairs)):
        raise ValueError("Gli abbinamenti salvati non sono uno a uno.")
    for event in matching.ground_truth + matching.detections:
        if not 0 <= event.peak_sample < len(observed_eda):
            raise ValueError(f"Picco fuori dal segnale: evento {event.event_id}.")

    tool_label = matching.tool_name
    if matching.algorithm in {"TTP", "CDA"}:
        tool_label += f" {matching.algorithm}"
    tp = len(matching.pairs)
    fp = len(matching.detections) - tp
    fn = len(matching.ground_truth) - tp
    time_s = np.arange(len(observed_eda), dtype=float) / sampling_rate_hz

    figure, axes = plt.subplots(2, 1, figsize=(16, 9), sharex=True)
    try:
        figure.suptitle(
            f"Segnale {matching.signal_id:04d} · {scenario_code}\n"
            f"{tool_label} · coppie ground truth–tool",
            fontsize=15, fontweight="bold", y=0.98,
        )
        figure.text(
            0.5, 0.905,
            f"Generazione {generation_id} | Config. tool {matching.tool_configuration_id} | "
            f"Valutazione {matching.evaluation_id} | Ripetizione {matching.repetition} | "
            f"Tolleranza ±{matching.tolerance_seconds:g} s | TP {tp} · FP {fp} · FN {fn}",
            ha="center", fontsize=10,
        )
        for index, (values, title, color) in enumerate((
            (observed_eda, "Segnale EDA osservato (input del tool)", "#46586A"),
            (phasic_gt, "Componente fasica ground truth (riferimento EDArt)", "#8056A1"),
        )):
            axis = axes[index]
            axis.plot(time_s, values, color=color, linewidth=0.85, zorder=1)
            _add_matching_markers(
                axis, values, sampling_rate_hz, matching,
                show_pair_labels=index == 1,
            )
            axis.set_title(title, fontsize=11, loc="left")
            axis.set_ylabel("Conduttanza (µS)")
            axis.grid(True, color="#D9DDE2", linewidth=0.6, alpha=0.8)
            axis.margins(x=0, y=0.18)
        axes[1].set_xlabel("Tempo (s)")
        handles, labels = axes[0].get_legend_handles_labels()
        figure.legend(
            handles, labels, loc="lower center", bbox_to_anchor=(0.5, 0.065),
            ncol=3, frameon=False, fontsize=9,
        )
        figure.text(
            0.5, 0.027,
            "Etichette delle coppie: numero evento GT ↔ numero evento tool.\n"
            "Altezza dei marcatori = valore della curva al campione; il confronto mostrato è temporale.",
            ha="center", fontsize=9, color="#52606D",
        )
        figure.subplots_adjust(left=0.065, right=0.985, bottom=0.20, top=0.845, hspace=0.30)
        image_path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(image_path, format="png", dpi=160)
    finally:
        plt.close(figure)


def create_matching_plots(
    database_path: Path,
    output_directory: Path = DEFAULT_PLOTS_DIRECTORY,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
    signal_id: int | None = None,
    tool_configuration_id: int | None = None,
) -> list[Path]:
    """Crea un PNG per valutazione, in una sottocartella per ogni segnale."""

    database_path = database_path.resolve()
    output_directory = output_directory.resolve()
    matchings = load_saved_matchings(
        database_path, evaluation_name, signal_id, tool_configuration_id,
    )
    saved_paths = []
    previous_signal_id = None
    for matching in matchings:
        if matching.signal_id != previous_signal_id:
            (observed_eda, phasic_gt, sampling_rate_hz, scenario_code,
             generation_id, _) = load_signal(database_path, matching.signal_id)
            previous_signal_id = matching.signal_id
        tool_slug = matching.tool_code.lower()
        if matching.algorithm in {"TTP", "CDA"}:
            tool_slug += f"_{matching.algorithm.lower()}"
        image_path = output_directory / f"signal_{matching.signal_id:04d}" / (
            f"{tool_slug}_config_{matching.tool_configuration_id}_"
            f"valutazione_{matching.evaluation_id}.png"
        )
        save_matching_plot(
            image_path, matching, observed_eda, phasic_gt, sampling_rate_hz,
            scenario_code, generation_id,
        )
        saved_paths.append(image_path)
    return saved_paths


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Disegna EDA e fasica con le coppie gia' salvate nel database."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path, default=DEFAULT_PLOTS_DIRECTORY)
    parser.add_argument("--evaluation-name", default=DEFAULT_EVALUATION_NAME)
    parser.add_argument("--signal-id", type=int, help="Disegna soltanto questo segnale.")
    parser.add_argument("--tool-config-id", type=int, help="Disegna soltanto questa configurazione tool.")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    paths = create_matching_plots(
        arguments.database, arguments.output_directory, arguments.evaluation_name,
        arguments.signal_id, arguments.tool_config_id,
    )
    print(f"Creati {len(paths)} grafici in {arguments.output_directory.resolve()}.")
