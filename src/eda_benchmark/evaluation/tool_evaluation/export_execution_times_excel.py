"""Esporta tempi dei tool e riepilogo in execution_times/Tempi_esecuzione.xlsx."""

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
    "id_esecuzione_tool", "id_segnale", "codice_scenario", "nome_tool",
    "algoritmo", "frequenza_campionamento_hz", "tempo_esecuzione_ms",
    "data_inizio", "data_fine",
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
                   "execution_times" / "Tempi_esecuzione.xlsx").resolve()
    check_output(database_path, output_path, overwrite)
    rows = [dict(row) for row in load_execution_times(database_path)]
    if not rows:
        raise ValueError("Nessuna esecuzione dei tool presente nel database.")

    groups = defaultdict(list)
    for row in rows:
        row["timing_scope"] = _timing_scope(row["percorso_output"])
        groups[row["id_config_tool"], row["timing_scope"]].append(row)

    summaries = []
    for (configuration, scope), group in sorted(groups.items()):
        values = [row["tempo_esecuzione_ms"] for row in group
                  if row["stato"] == "COMPLETATA"
                  and row["tempo_esecuzione_ms"] is not None
                  and math.isfinite(row["tempo_esecuzione_ms"])]
        first = group[0]
        summaries.append((
            configuration, first["nome_tool"], first["nome_configurazione"],
            first["versione_tool"], first["algoritmo"], scope, len(group), len(values),
            statistics.mean(values) if values else None,
            statistics.median(values) if values else None,
            min(values) if values else None, max(values) if values else None,
            statistics.stdev(values) if len(values) > 1 else None,
        ))

    workbook = Workbook()
    workbook.remove(workbook.active)
    summary = add_table(workbook, "Riepilogo", (
        "id_config_tool", "nome_tool", "nome_configurazione", "versione_tool",
        "algoritmo", "timing_scope", "N esecuzioni", "N tempi validi completati",
        "Media (ms)", "Mediana (ms)", "Minimo (ms)", "Massimo (ms)",
        "DS campionaria (ms)",
    ), summaries)
    add_table(workbook, "Esecuzioni", EXECUTION_COLUMNS,
              (tuple(row[column] for column in EXECUTION_COLUMNS) for row in rows))
    summary["A1"].comment = Comment(
        f"Fonte: {database_path}\n"
        "Tempi originali da esecuzione_tool.tempo_esecuzione_ms, in millisecondi. "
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
    legend = add_table(workbook, "Legenda formule", ("Campo", "Formula e interpretazione"), (
        ("Fonte", str(database_path)),
        ("Popolazione", "Una riga per esecuzione. Gruppi per configurazione e timing_scope, su tutti gli scenari. Ogni ripetizione ha lo stesso peso."),
        ("Tempo t_i", "tempo_esecuzione_ms registrato nel database, in millisecondi (ms). Non viene ricalcolato dalla differenza delle date."),
        ("N esecuzioni", "Numero totale di esecuzioni nel gruppo, comprese fallite e in corso."),
        ("N tempi validi completati", "n = numero di esecuzioni COMPLETATA con tempo finito e non mancante. Gli zeri sono inclusi."),
        ("Media (ms)", "m = somma(t_i) / n. Non definita per n = 0."),
        ("Mediana (ms)", "Valore centrale dei tempi ordinati; per n pari, media dei due valori centrali. Non definita per n = 0."),
        ("Minimo e massimo (ms)", "Minimo e massimo dei tempi validi completati nel gruppo. Non definiti per n = 0."),
        ("DS campionaria (ms)", "sqrt(somma((t_i - m)^2) / (n - 1)). Divisore n - 1; non definita per n < 2."),
        ("Valori non definiti", "Celle vuote; non sostituiti con zero. Le statistiche sono calcolate in Python al momento dell'esportazione."),
        ("timing_scope", "Ambito dichiarato nel JSON collegato: signal_processing_only = sola elaborazione del segnale. Gli ambiti diversi sono riepilogati separatamente."),
        ("non_disponibile", "JSON assente, illeggibile o senza timing_scope. L'ambito non viene dedotto: questi tempi possono non essere confrontabili tra loro o con la sola elaborazione."),
    ))
    legend.column_dimensions["A"].width = 32
    legend.column_dimensions["B"].width = 110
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
