"""Inserimento idempotente degli scenari EDArt conservativi."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Any

from init_database import DEFAULT_DATABASE_PATH, connect


COMMON = {
    "numero_segnali_previsti": 10,
    "durata_s": 120.0,
    "frequenza_campionamento_hz": 32.0,
}


def _scenario(**values: Any) -> dict[str, Any]:
    return COMMON | values


# Tutte le SCR sono generate dal processo esponenziale originale di EDArt.
SCENARIOS = [
    _scenario(codice_scenario="SCN_001_PULITO", descrizione="Segnale pulito",
              lambda_scr_s=10.0, snr_target_db=None, lambda_art_s=None),
    _scenario(codice_scenario="SCN_002_POCHI_SCR", descrizione="Poche SCR",
              lambda_scr_s=20.0, snr_target_db=None, lambda_art_s=None),
    _scenario(codice_scenario="SCN_003_MOLTI_SCR", descrizione="Molte SCR",
              lambda_scr_s=6.0, snr_target_db=None, lambda_art_s=None),
    _scenario(codice_scenario="SCN_004_RUMORE_BASSO", descrizione="Rumore basso",
              lambda_scr_s=10.0, snr_target_db=30.0, lambda_art_s=None),
    _scenario(codice_scenario="SCN_005_RUMORE_ALTO", descrizione="Rumore alto",
              lambda_scr_s=10.0, snr_target_db=10.0, lambda_art_s=None),
    _scenario(codice_scenario="SCN_006_BASSA_DENSITA_ARTEFATTI",
              descrizione="Bassa densita' di artefatti",
              lambda_scr_s=10.0, snr_target_db=None, lambda_art_s=120.0),
    _scenario(codice_scenario="SCN_007_ALTA_DENSITA_ARTEFATTI",
              descrizione="Alta densita' di artefatti", lambda_scr_s=10.0,
              snr_target_db=None, lambda_art_s=20.0),
    _scenario(codice_scenario="SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA",
              descrizione="Contaminazione lieve combinata", lambda_scr_s=10.0,
              snr_target_db=30.0, lambda_art_s=120.0),
    _scenario(codice_scenario="SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA",
              descrizione="Poche SCR, contaminazione alta", lambda_scr_s=20.0,
              snr_target_db=10.0, lambda_art_s=20.0),
    _scenario(codice_scenario="SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA",
              descrizione="Molte SCR, contaminazione alta",
              lambda_scr_s=6.0, snr_target_db=10.0, lambda_art_s=20.0),
]

COLUMNS = tuple(SCENARIOS[0])


def _equal(stored: Any, requested: Any) -> bool:
    if stored is None or requested is None:
        return stored is requested
    if isinstance(requested, float):
        return math.isclose(float(stored), requested, rel_tol=1e-12, abs_tol=1e-12)
    return stored == requested


def insert_configurations(database_path: Path) -> tuple[int, int]:
    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(
            f"Database non trovato: {database_path}. Eseguire prima init_database.py."
        )

    created = 0
    existing_count = 0
    with connect(database_path) as connection:
        for scenario in SCENARIOS:
            row = connection.execute(
                f"SELECT {', '.join(COLUMNS)} FROM configurazione_edart "
                "WHERE codice_scenario = ?", (scenario["codice_scenario"],),
            ).fetchone()
            requested = tuple(scenario[column] for column in COLUMNS)
            if row is not None:
                if not all(_equal(old, new) for old, new in zip(row, requested)):
                    raise ValueError(
                        f"Lo scenario {scenario['codice_scenario']} esiste con valori diversi."
                    )
                existing_count += 1
                continue
            placeholders = ", ".join("?" for _ in COLUMNS)
            connection.execute(
                f"INSERT INTO configurazione_edart ({', '.join(COLUMNS)}) "
                f"VALUES ({placeholders})", requested,
            )
            created += 1

        total, planned = connection.execute(
            "SELECT COUNT(*), SUM(numero_segnali_previsti) FROM configurazione_edart"
        ).fetchone()
        if total != 10 or planned != 100:
            raise RuntimeError(f"Attese 10 configurazioni/100 segnali; trovati {total}/{planned}.")
    return created, existing_count


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inserisce i dieci scenari EDA.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    new_count, old_count = insert_configurations(arguments.database)
    print(f"Configurazioni create: {new_count}; gia' presenti: {old_count}.")
