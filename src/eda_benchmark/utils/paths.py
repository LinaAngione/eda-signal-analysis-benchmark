"""Cartelle degli output separate per database, condivise dagli script."""

from pathlib import Path

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    PROJECT_ROOT,
)


def dataset_output_directory(database_path: Path, *folders: str) -> Path:
    database_path = database_path.resolve()
    dataset = database_path.parent.name
    # Il database definitivo conserva le cartelle dei risultati gia' prodotti.
    if (database_path == DEFAULT_DATABASE_PATH.resolve()
            or database_path.stem.endswith("_position_matching")):
        dataset += "_position_matching"
    return PROJECT_ROOT.joinpath(*folders, dataset)
