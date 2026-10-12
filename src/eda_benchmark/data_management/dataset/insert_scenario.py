"""Inserimento idempotente degli scenari EDArt conservativi."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import DEFAULT_DATABASE_PATH, save_scenarios
from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, resolve_dataset_arguments, paths_from_database,
)
from eda_benchmark.data_management.dataset.scenario_workbook import DEFAULT_SCENARIOS_PATH, read_scenarios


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

def insert_scenario(database_path: Path) -> tuple[int, int]:
    return save_scenarios(database_path, SCENARIOS)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepara una nuova versione dagli scenari Excel.")
    add_dataset_arguments(parser)
    parser.add_argument("--scenarios", type=Path, help="Excel da leggere, predefinito config/Scenari.xlsx.")
    arguments = parser.parse_args()
    if arguments.dataset is not None or arguments.database is not None:
        return resolve_dataset_arguments(parser, arguments)
    return arguments


if __name__ == "__main__":
    arguments = parse_arguments()
    if arguments.database is None:
        from eda_benchmark.data_management.dataset.dataset_versions import prepare_dataset
        paths, created = prepare_dataset(arguments.scenarios or DEFAULT_SCENARIOS_PATH)
        print(f"{paths.name}: {'preparato' if created else 'gia presente'}, database {paths.database}.")
        print("Avviare generate_and_store_signal.py per generare i segnali e il riepilogo GT.")
    else:
        paths = paths_from_database(arguments.database)
        if paths and arguments.scenarios:
            raise ValueError("Le impostazioni di un dataset numerato sono immutabili. Creare una nuova versione senza --dataset.")
        source = paths.directory / "scenari.xlsx" if paths else (arguments.scenarios or DEFAULT_SCENARIOS_PATH)
        new_count, old_count = save_scenarios(arguments.database, read_scenarios(source))
        print(f"Scenari creati: {new_count}; gia' presenti: {old_count}.")
