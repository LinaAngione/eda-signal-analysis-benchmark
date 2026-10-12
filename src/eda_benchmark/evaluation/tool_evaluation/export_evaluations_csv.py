"""Esporta in CSV le metriche di valutazione calcolate per ogni segnale."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, parse_dataset_arguments, scoped_output,
)
from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    PROJECT_ROOT,
    load_evaluations,
)


DEFAULT_OUTPUT_PATH = (
    PROJECT_ROOT
    / "outputs"
    / "export-valutazioni"
    / "valutazioni.csv"
)

EXPORT_COLUMNS = (
    "id_valutazione",
    "id_segnale",
    "id_config_valutazione",
    "nome_tool",
    "id_config_tool",
    "frequenza_campionamento_hz",
    "tempo_esecuzione_ms",
    "codice_scenario",
    "snr_effettivo_db",
    "numero_scr_effettivo",
    "numero_artefatti_effettivo",
    "numero_eventi_gt",
    "numero_eventi_tool",
    "veri_positivi",
    "falsi_positivi",
    "falsi_negativi",
    "precisione",
    "recall",
    "f1_score",
    "mae_picco_s",
    "rmse_picco_s",
    "bias_picco_s",
    "mae_ampiezza_us",
    "rmse_ampiezza_us",
    "bias_ampiezza_us",
)


@dataclass(frozen=True)
class CsvExportSummary:
    rows: int
    columns: int
    tool_counts: tuple[tuple[str, int], ...]


def export_evaluations_csv(
    database_path: Path,
    output_path: Path,
) -> CsvExportSummary:
    """Esporta le valutazioni per segnale in un CSV UTF-8 compatibile con Excel."""

    database_path = database_path.resolve()
    output_path = output_path.resolve()
    if output_path == database_path or (
        output_path.exists() and output_path.samefile(database_path)
    ):
        raise ValueError(
            "Il file CSV di output deve essere diverso dal database SQLite: "
            f"{database_path}"
        )

    rows = load_evaluations(database_path)

    if not rows:
        raise RuntimeError("Nessuna valutazione disponibile per l'esportazione.")

    columns = tuple(rows[0].keys())
    if columns != EXPORT_COLUMNS:
        raise RuntimeError(
            "Le colonne restituite dal database non coincidono con il formato "
            "CSV previsto."
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(EXPORT_COLUMNS)
            writer.writerows(tuple(row) for row in rows)
    except PermissionError as error:
        raise PermissionError(
            f"Impossibile scrivere {output_path}. Chiudere il file in Excel "
            "e riprovare."
        ) from error

    tool_counts = Counter(str(row["nome_tool"]) for row in rows)
    return CsvExportSummary(
        rows=len(rows),
        columns=len(EXPORT_COLUMNS),
        tool_counts=tuple(sorted(tool_counts.items())),
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Esporta in CSV le metriche di valutazione per segnale."
    )
    add_dataset_arguments(parser)
    parser.add_argument("--output", type=Path)
    return parse_dataset_arguments(parser, {"output": DEFAULT_OUTPUT_PATH})


if __name__ == "__main__":
    arguments = parse_arguments()
    summary = export_evaluations_csv(arguments.database, arguments.output)
    counts = ", ".join(
        f"{tool}={count}" for tool, count in summary.tool_counts
    )
    print(
        "Esportazione completata: "
        f"righe={summary.rows}, colonne={summary.columns}, {counts}."
    )
    print(f"File: {arguments.output.resolve()}")
