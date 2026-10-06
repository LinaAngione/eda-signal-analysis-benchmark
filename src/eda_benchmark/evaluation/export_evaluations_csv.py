"""Esporta in CSV le metriche di valutazione calcolate per ogni segnale."""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[2]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.database.main.init_tool_database import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUTPUT_PATH = (
    PROJECT_ROOT
    / "outputs"
    / "codex-export-valutazioni-20260921"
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

EXPORT_QUERY = """
SELECT
    m.id_valutazione,
    m.id_segnale,
    m.id_config_valutazione,
    t.nome AS nome_tool,
    ct.id_config_tool,
    ct.frequenza_campionamento_hz,
    e.tempo_esecuzione_ms,
    ce.codice_scenario,
    g.snr_effettivo_db,
    g.numero_scr_effettivo,
    g.numero_artefatti_effettivo,
    m.numero_eventi_gt,
    m.numero_eventi_tool,
    m.veri_positivi,
    m.falsi_positivi,
    m.falsi_negativi,
    m.precisione,
    m.richiamo AS recall,
    m.f1_score,
    m.mae_picco_s,
    m.rmse_picco_s,
    m.bias_picco_s,
    m.mae_ampiezza_us,
    m.rmse_ampiezza_us,
    m.bias_ampiezza_us
FROM vista_metriche_valutazione AS m
JOIN esecuzione_tool AS e
    ON e.id_esecuzione_tool = m.id_esecuzione_tool
JOIN configurazione_tool AS ct
    ON ct.id_config_tool = e.id_config_tool
JOIN tool_eda AS t
    ON t.id_tool = ct.id_tool
JOIN segnale_eda AS s
    ON s.id_segnale = m.id_segnale
JOIN generazione AS g
    ON g.id_generazione = s.id_generazione
JOIN configurazione_edart AS ce
    ON ce.id_config_edart = g.id_config_edart
ORDER BY t.nome, ce.codice_scenario, g.indice_generazione, m.id_valutazione
"""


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
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")
    if output_path == database_path or (
        output_path.exists() and output_path.samefile(database_path)
    ):
        raise ValueError(
            "Il file CSV di output deve essere diverso dal database SQLite: "
            f"{database_path}"
        )

    database_uri = f"file:{database_path.as_posix()}?mode=ro"
    with closing(sqlite3.connect(database_uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(EXPORT_QUERY).fetchall()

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
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    return parser.parse_args()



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
