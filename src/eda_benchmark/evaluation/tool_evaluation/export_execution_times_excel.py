"""Esporta tempi dei tool e riepilogo in Tempi_esecuzione.xlsx nella cartella dei report."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH, PROJECT_ROOT, load_execution_times,
)
from eda_benchmark.evaluation.tool_evaluation.export_evaluations_excel import (  # noqa: E402
    add_table, check_output, report_directory, save_workbook,
)

EXECUTION_COLUMNS = (
    "execution_id", "signal_id", "scenario_code", "tool_name",
    "algorithm", "sampling_rate_hz", "execution_time_ms",
    "started_at", "finished_at",
)


def _timing_scope(result_path: str | None) -> str:
    """Legge l'ambito dichiarato nel JSON senza dedurlo dal nome del tool."""
    if result_path:
        path = Path(result_path)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            scope = data["tool"]["pipeline"]["timing_scope"]
            if isinstance(scope, str) and scope.strip():
                return scope
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return "non_disponibile"


def export_execution_times_excel(
    database_path: Path, output_path: Path | None = None, *, overwrite: bool = False,
) -> Path:
    """Esporta i tempi gia' misurati, senza avviare tool o richiedere matching."""
    database_path = database_path.resolve()
    output_path = (output_path or report_directory(database_path) /
                   "Tempi_esecuzione.xlsx").resolve()
    check_output(database_path, output_path, overwrite)
    rows = [dict(row) for row in load_execution_times(database_path)]
    if not rows:
        raise ValueError("Nessuna esecuzione dei tool presente nel database.")

    groups = defaultdict(list)
    for row in rows:
        row["timing_scope"] = _timing_scope(row["output_path"])
        groups[row["tool_configuration_id"], row["timing_scope"]].append(row)

    summaries = []
    for (configuration, scope), group in sorted(groups.items()):
        values = [row["execution_time_ms"] for row in group
                  if row["status"] == "COMPLETED"
                  and row["execution_time_ms"] is not None
                  and math.isfinite(row["execution_time_ms"])]
        first = group[0]
        summaries.append((
            configuration, first["tool_name"], first["configuration_name"],
            first["tool_version"], first["algorithm"], scope, len(group), len(values),
            statistics.mean(values) if values else None,
            statistics.median(values) if values else None,
            min(values) if values else None, max(values) if values else None,
            statistics.stdev(values) if len(values) > 1 else None,
        ))

    workbook = Workbook()
    workbook.remove(workbook.active)
    summary = add_table(workbook, "Riepilogo", (
        "tool_configuration_id", "tool_name", "configuration_name", "tool_version",
        "algorithm", "timing_scope", "N esecuzioni", "N tempi validi completati",
        "Media (ms)", "Mediana (ms)", "Minimo (ms)", "Massimo (ms)",
        "DS campionaria (ms)",
    ), summaries)
    add_table(workbook, "Esecuzioni", EXECUTION_COLUMNS,
              (tuple(row[column] for column in EXECUTION_COLUMNS) for row in rows))
    summary["A1"].comment = Comment(
        f"Fonte: {database_path}\n"
        "Tempi originali da tool_execution.execution_time_ms, in millisecondi. "
        "Una riga di dettaglio per esecuzione, incluse ripetizioni, fallite e in corso. "
        "Statistiche solo su tempi finiti di esecuzioni completate; zero incluso. "
        "DS campionaria definita con almeno due tempi. "
        "Ogni ripetizione ha lo stesso peso. Gruppi distinti per configurazione e "
        "timing_scope del JSON collegato. signal_processing_only indica sola "
        "elaborazione del segnale. non_disponibile indica JSON assente, illeggibile "
        "o privo dell'ambito: questi tempi non sono necessariamente confrontabili "
        "tra loro o con quelli della sola elaborazione.",
        "EDA benchmark",
    )
    save_workbook(workbook, database_path, output_path, overwrite)
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    print("Excel creato:", export_execution_times_excel(
        args.database, args.output, overwrite=args.overwrite))
