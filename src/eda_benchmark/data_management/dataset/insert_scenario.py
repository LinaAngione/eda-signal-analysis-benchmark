"""Inserimento idempotente degli scenari EDArt conservativi."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    save_scenarios,
)

# Impostazioni predefinite per tutti gli scenari.
# Per una quantita' diversa in un solo scenario, aggiungere
# planned_signal_count=20 alla sua chiamata _scenario(...).
COMMON = {
    "planned_signal_count": 20,
    "duration_s": 120.0,
    "sampling_rate_hz": 32.0,
}


def _scenario(**values: Any) -> dict[str, Any]:
    return COMMON | values


# Tutte le SCR sono generate dal processo esponenziale originale di EDArt.
SCENARIOS = [
    _scenario(
        scenario_code="SCN_001_PULITO",
        planned_signal_count=30,
        description="Segnale pulito",
        lambda_scr_s=10.0,
        target_snr_db=None,
        lambda_art_s=None,
    ),
    _scenario(
        scenario_code="SCN_002_POCHI_SCR",
        planned_signal_count=30,
        description="Poche SCR",
        lambda_scr_s=20.0,
        target_snr_db=None,
        lambda_art_s=None,
    ),
    _scenario(
        scenario_code="SCN_003_MOLTI_SCR",
        planned_signal_count=30,
        description="Molte SCR",
        lambda_scr_s=6.0,
        target_snr_db=None,
        lambda_art_s=None,
    ),
    _scenario(
        scenario_code="SCN_004_RUMORE_BASSO",
        description="Rumore basso",
        lambda_scr_s=10.0,
        target_snr_db=30.0,
        lambda_art_s=None,
    ),
    _scenario(
        scenario_code="SCN_005_RUMORE_ALTO",
        description="Rumore alto",
        lambda_scr_s=10.0,
        target_snr_db=10.0,
        lambda_art_s=None,
    ),
    _scenario(
        scenario_code="SCN_006_BASSA_DENSITA_ARTEFATTI",
        description="Bassa densita' di artefatti",
        lambda_scr_s=10.0,
        target_snr_db=None,
        lambda_art_s=120.0,
    ),
    _scenario(
        scenario_code="SCN_007_ALTA_DENSITA_ARTEFATTI",
        description="Alta densita' di artefatti",
        lambda_scr_s=10.0,
        target_snr_db=None,
        lambda_art_s=20.0,
    ),
    _scenario(
        scenario_code="SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA",
        description="Contaminazione lieve combinata",
        lambda_scr_s=10.0,
        target_snr_db=30.0,
        lambda_art_s=120.0,
    ),
    _scenario(
        scenario_code="SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA",
        description="Poche SCR, contaminazione alta",
        lambda_scr_s=20.0,
        target_snr_db=10.0,
        lambda_art_s=20.0,
    ),
    _scenario(
        scenario_code="SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA",
        description="Molte SCR, contaminazione alta",
        lambda_scr_s=6.0,
        target_snr_db=10.0,
        lambda_art_s=20.0,
    ),
]


def insert_scenario(database_path: Path) -> tuple[int, int]:
    return save_scenarios(database_path, SCENARIOS)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inserisce gli scenari EDA definiti in SCENARIOS."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    new_count, old_count = insert_scenario(arguments.database)
    print(f"Scenari creati: {new_count}; gia' presenti: {old_count}.")
