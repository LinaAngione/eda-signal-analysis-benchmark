"""Registrazione idempotente della configurazione di valutazione corrente."""

from __future__ import annotations

import argparse
import math
import sys
from contextlib import closing
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.database.main.init_tool_database import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    connect,
)
from eda_benchmark.evaluation.event_matching import (  # noqa: E402
    LIU_HARALICK_STRATEGY,
)


DEFAULT_EVALUATION_NAME = "LIU_HARALICK_2002_TOL_0_5S"
DEFAULT_PEAK_TOLERANCE_SECONDS = 0.5
DEFAULT_EVALUATION_NOTE = (
    "Tolleranza inclusiva. Il matching massimizza prima il numero di coppie "
    "valide e, a parita', minimizza l'errore temporale assoluto totale."
)


def insert_evaluation_configuration(database_path: Path) -> tuple[int, bool]:
    """Inserisce la configurazione Liu-Haralick; restituisce ID e stato creato."""

    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

    with closing(connect(database_path)) as connection, connection:
        stored = connection.execute(
            """
            SELECT id_config_valutazione, tolleranza_picco_s,
                   strategia_matching, note
            FROM configurazione_valutazione
            WHERE nome = ?
            """,
            (DEFAULT_EVALUATION_NAME,),
        ).fetchone()

        if stored is not None:
            configuration_id, tolerance_seconds, strategy, note = stored
            is_same = (
                math.isclose(
                    float(tolerance_seconds),
                    DEFAULT_PEAK_TOLERANCE_SECONDS,
                    rel_tol=0.0,
                    abs_tol=1e-12,
                )
                and strategy == LIU_HARALICK_STRATEGY
                and note == DEFAULT_EVALUATION_NOTE
            )
            if not is_same:
                raise ValueError(
                    f"La configurazione {DEFAULT_EVALUATION_NAME} esiste "
                    "con valori diversi."
                )
            return int(configuration_id), False

        configuration_id = connection.execute(
            """
            INSERT INTO configurazione_valutazione (
                nome, tolleranza_picco_s, strategia_matching, note
            ) VALUES (?, ?, ?, ?)
            """,
            (
                DEFAULT_EVALUATION_NAME,
                DEFAULT_PEAK_TOLERANCE_SECONDS,
                LIU_HARALICK_STRATEGY,
                DEFAULT_EVALUATION_NOTE,
            ),
        ).lastrowid

    return int(configuration_id), True


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Registra la configurazione di valutazione Liu-Haralick."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    config_id, created = insert_evaluation_configuration(arguments.database)
    outcome = "creata" if created else "gia' presente"
    print(f"Configurazione valutazione {config_id}: {outcome}.")
