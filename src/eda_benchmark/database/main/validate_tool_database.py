"""Validazione di sola lettura dello schema e dei risultati dei tool EDA."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from contextlib import closing
from pathlib import Path

try:
    from .init_tool_database import DEFAULT_DATABASE_PATH, connect
except ImportError:  # Consente anche l'esecuzione diretta dello script.
    from init_tool_database import DEFAULT_DATABASE_PATH, connect


REQUIRED_TABLES = {
    "tool_eda",
    "configurazione_tool",
    "esecuzione_tool",
    "evento_scr_tool",
    "configurazione_valutazione",
    "valutazione_esecuzione",
    "abbinamento_evento",
}
REQUIRED_VIEWS = {"vista_confronto_eventi", "vista_metriche_valutazione"}
CURRENT_TOOL_CODES = {"LEDALAB", "NEUROKIT2"}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _almost_equal(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is right
    return abs(left - right) <= 1e-10


def validate_tool_database(database_path: Path) -> dict[str, int]:
    """Controlla struttura, relazioni e metriche derivate senza scrivere dati."""

    database_path = database_path.resolve()
    _require(database_path.is_file(), f"Database non trovato: {database_path}")

    with closing(connect(database_path)) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        views = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'view'"
            )
        }
        _require(REQUIRED_TABLES <= tables, "Schema dei tool incompleto.")
        _require(REQUIRED_VIEWS <= views, "Viste di valutazione mancanti.")
        _require(
            not connection.execute("PRAGMA foreign_key_check").fetchall(),
            "PRAGMA foreign_key_check ha rilevato violazioni.",
        )

        tool_codes = {
            row[0]
            for row in connection.execute("SELECT codice_tool FROM tool_eda")
        }
        _require(
            CURRENT_TOOL_CODES <= tool_codes,
            "Devono essere registrati Ledalab e NeuroKit2.",
        )

        event_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(evento_scr_tool)")
        }
        _require(
            {"peak_sample", "amplitude_us"} <= event_columns,
            "Picco o ampiezza mancanti da evento_scr_tool.",
        )
        _require(
            not any("onset" in column.lower() for column in event_columns),
            "L'onset non deve essere salvato negli output dei tool in questa fase.",
        )

        for config_id, parameters, environment in connection.execute(
            """
            SELECT id_config_tool, parametri_json, ambiente_json
            FROM configurazione_tool
            """
        ):
            for label, raw_json in (
                ("parametri_json", parameters),
                ("ambiente_json", environment),
            ):
                value = json.loads(raw_json)
                _require(
                    isinstance(value, dict),
                    f"Configurazione {config_id}: {label} non e' un oggetto JSON.",
                )

        event_numbers: dict[int, list[int]] = defaultdict(list)
        for execution_id, event_number, peak, samples in connection.execute(
            """
            SELECT et.id_esecuzione_tool, et.numero_evento, et.peak_sample,
                   s.numero_campioni
            FROM evento_scr_tool AS et
            JOIN esecuzione_tool AS e
                ON e.id_esecuzione_tool = et.id_esecuzione_tool
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            ORDER BY et.id_esecuzione_tool, et.numero_evento
            """
        ):
            _require(
                0 <= peak < samples,
                f"Esecuzione {execution_id}: picco {peak} fuori dal segnale.",
            )
            event_numbers[execution_id].append(event_number)

        for execution_id, numbers in event_numbers.items():
            _require(
                numbers == list(range(1, len(numbers) + 1)),
                f"Esecuzione {execution_id}: numeri evento non consecutivi.",
            )

        incoherent_matches = connection.execute(
            """
            SELECT a.id_abbinamento
            FROM abbinamento_evento AS a
            JOIN valutazione_esecuzione AS v
                ON v.id_valutazione = a.id_valutazione
            JOIN configurazione_valutazione AS cv
                ON cv.id_config_valutazione = v.id_config_valutazione
            JOIN esecuzione_tool AS e
                ON e.id_esecuzione_tool = v.id_esecuzione_tool
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            JOIN evento_scr_tool AS et
                ON et.id_evento_tool = a.id_evento_tool
            JOIN evento_scr_gt AS gt ON gt.id_evento_gt = a.id_evento_gt
            WHERE et.id_esecuzione_tool <> e.id_esecuzione_tool
               OR gt.id_segnale <> e.id_segnale
               OR ABS(et.peak_sample - gt.peak_sample_gt)
                    / ce.frequenza_campionamento_hz > cv.tolleranza_picco_s
            """
        ).fetchall()
        _require(not incoherent_matches, "Sono presenti abbinamenti incoerenti.")

        metric_rows = connection.execute(
            """
            SELECT id_valutazione, numero_eventi_gt, numero_eventi_tool,
                   veri_positivi, falsi_positivi, falsi_negativi,
                   precisione, richiamo, f1_score
            FROM vista_metriche_valutazione
            """
        ).fetchall()
        for row in metric_rows:
            (
                evaluation_id,
                gt_count,
                tool_count,
                true_positives,
                false_positives,
                false_negatives,
                precision,
                recall,
                f1_score,
            ) = row
            _require(true_positives <= min(gt_count, tool_count),
                     f"Valutazione {evaluation_id}: troppi veri positivi.")
            _require(false_positives == tool_count - true_positives,
                     f"Valutazione {evaluation_id}: falsi positivi errati.")
            _require(false_negatives == gt_count - true_positives,
                     f"Valutazione {evaluation_id}: falsi negativi errati.")

            expected_precision = (
                None if tool_count == 0 else true_positives / tool_count
            )
            expected_recall = None if gt_count == 0 else true_positives / gt_count
            expected_f1 = (
                None
                if tool_count + gt_count == 0
                else 2 * true_positives / (tool_count + gt_count)
            )
            _require(_almost_equal(precision, expected_precision),
                     f"Valutazione {evaluation_id}: precisione errata.")
            _require(_almost_equal(recall, expected_recall),
                     f"Valutazione {evaluation_id}: richiamo errato.")
            _require(_almost_equal(f1_score, expected_f1),
                     f"Valutazione {evaluation_id}: F1 errato.")

        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in REQUIRED_TABLES
        }

    return {
        "tool": counts["tool_eda"],
        "configurazioni_tool": counts["configurazione_tool"],
        "esecuzioni": counts["esecuzione_tool"],
        "eventi_tool": counts["evento_scr_tool"],
        "valutazioni": counts["valutazione_esecuzione"],
        "abbinamenti": counts["abbinamento_evento"],
    }


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Valida lo schema e i risultati di Ledalab e NeuroKit2."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    result = validate_tool_database(parse_arguments().database)
    print("Database tool valido:", ", ".join(
        f"{key}={value}" for key, value in result.items()
    ))
