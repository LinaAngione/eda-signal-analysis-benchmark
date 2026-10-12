"""Registrazione idempotente della configurazione di matching corrente."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, parse_dataset_arguments, scoped_output,
)
from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    DEFAULT_EVALUATION_NAME,
    save_evaluation_configuration,
)
from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import (  # noqa: E402
    LIU_HARALICK_STRATEGY,
)


DEFAULT_PEAK_TOLERANCE_SECONDS = 0.5
DEFAULT_EVALUATION_NOTE = (
    "Tolleranza inclusiva. Il matching massimizza prima il numero di coppie "
    "valide e, a parita', minimizza l'errore temporale assoluto totale."
)


def insert_matching_configuration(database_path: Path) -> tuple[int, bool]:
    """Registra la configurazione Liu-Haralick nel modulo DB condiviso."""

    return save_evaluation_configuration(
        database_path, DEFAULT_EVALUATION_NAME, DEFAULT_PEAK_TOLERANCE_SECONDS,
        LIU_HARALICK_STRATEGY, DEFAULT_EVALUATION_NOTE,
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Registra la configurazione di matching Liu-Haralick."
    )
    add_dataset_arguments(parser)
    return parse_dataset_arguments(parser)


if __name__ == "__main__":
    arguments = parse_arguments()
    config_id, created = insert_matching_configuration(arguments.database)
    outcome = "creata" if created else "gia' presente"
    print(f"Configurazione matching {config_id}: {outcome}.")
