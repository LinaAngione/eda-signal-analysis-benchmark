"""Cartelle degli output separate per database, condivise dagli script."""

from pathlib import Path

from eda_benchmark.data_management.function_db.function_db import PROJECT_ROOT


def dataset_output_directory(database_path: Path, *folders: str) -> Path:
    return PROJECT_ROOT.joinpath(*folders, database_path.resolve().parent.name)
