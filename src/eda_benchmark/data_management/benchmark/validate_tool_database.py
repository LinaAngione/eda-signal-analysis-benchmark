"""Validazione di sola lettura dello schema e dei risultati dei tool EDA."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, parse_dataset_arguments, scoped_output,
)
from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    load_tool_validation_data,
)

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

    data = load_tool_validation_data(database_path)
    _require(
        not data["foreign_key_violations"],
        "PRAGMA foreign_key_check ha rilevato violazioni.",
    )

    tool_codes = {
        row[0]
        for row in data["tool_codes"]
    }
    _require(
        CURRENT_TOOL_CODES <= tool_codes,
        "Devono essere registrati Ledalab e NeuroKit2.",
    )

    event_columns = {
        row[1] for row in data["event_columns"]
    }
    _require(
        {"peak_sample", "amplitude_us"} <= event_columns,
        "Picco o ampiezza mancanti da evento_scr_tool.",
    )
    _require(
        not any("onset" in column.lower() for column in event_columns),
        "L'onset non deve essere salvato negli output dei tool in questa fase.",
    )

    for config_id, parameters, environment in data["configurations"]:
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
    for execution_id, event_number, peak, samples in data["events"]:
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

    incoherent_matches = data["incoherent_matches"]
    _require(not incoherent_matches, "Sono presenti abbinamenti incoerenti.")

    metric_rows = data["metrics"]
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

    counts = data["counts"]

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
    add_dataset_arguments(parser)
    return parse_dataset_arguments(parser)


if __name__ == "__main__":
    result = validate_tool_database(parse_arguments().database)
    print("Database tool valido:", ", ".join(
        f"{key}={value}" for key, value in result.items()
    ))
