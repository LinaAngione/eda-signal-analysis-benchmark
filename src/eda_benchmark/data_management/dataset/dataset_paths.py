"""Selezione del dataset e destinazioni condivise da tutti gli script."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH, PROJECT_ROOT, load_dataset_signal_count,
)


@dataclass(frozen=True)
class DatasetPaths:
    project_root: Path
    number: int

    @property
    def name(self) -> str:
        return f"dataset{self.number}"

    @property
    def directory(self) -> Path:
        return self.project_root / "data" / "generated" / self.name

    @property
    def database(self) -> Path:
        return self.directory / "eda_dataset.sqlite3"

    @property
    def results(self) -> Path:
        return self.project_root / "results" / self.name

    @property
    def outputs(self) -> Path:
        return self.project_root / "outputs" / self.name


def paths_from_database(database: Path, project_root: Path | None = None) -> DatasetPaths | None:
    database = database.resolve()
    project_root = project_root or PROJECT_ROOT
    match = re.fullmatch(r"dataset([1-9][0-9]*)", database.parent.name)
    if match:
        paths = DatasetPaths(project_root.resolve(), int(match[1]))
        if database == paths.database.resolve():
            return paths
    return None


def scoped_output(database: Path, legacy_output: Path) -> Path:
    """Mantiene i vecchi percorsi per il prototipo e separa i dataset numerati."""
    paths = paths_from_database(database)
    if paths:
        for category, destination in (("results", paths.results), ("outputs", paths.outputs)):
            root = PROJECT_ROOT / category
            if legacy_output.is_relative_to(root):
                return destination / legacy_output.relative_to(root)
    return legacy_output


def positive_dataset(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Indicare un numero di dataset, ad esempio 2.") from error
    if number < 1:
        raise argparse.ArgumentTypeError("Il numero del dataset deve essere almeno 1.")
    return number


def add_dataset_arguments(parser: argparse.ArgumentParser) -> None:
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--dataset", type=positive_dataset, help="Dataset numerato da utilizzare, ad esempio 2.")
    selection.add_argument("--database", type=Path, help="Percorso SQLite esplicito; senza opzioni si usa il prototipo.")


def parse_dataset_arguments(
    parser: argparse.ArgumentParser,
    output_defaults: dict[str, Path] | None = None,
) -> argparse.Namespace:
    return resolve_dataset_arguments(parser, parser.parse_args(), output_defaults)


def resolve_dataset_arguments(
    parser: argparse.ArgumentParser,
    arguments: argparse.Namespace,
    output_defaults: dict[str, Path] | None = None,
) -> argparse.Namespace:
    if arguments.dataset is not None:
        paths = DatasetPaths(PROJECT_ROOT, arguments.dataset)
        if not paths.database.is_file():
            parser.error(f"{paths.name} non esiste: {paths.database}")
        arguments.database = paths.database
        count = load_dataset_signal_count(paths.database)
        print(f"Dataset selezionato: {paths.name} - {count} segnali.", flush=True)
    else:
        arguments.database = arguments.database or DEFAULT_DATABASE_PATH
    for attribute, legacy_output in (output_defaults or {}).items():
        if getattr(arguments, attribute, None) is None:
            setattr(arguments, attribute, scoped_output(arguments.database, legacy_output))
    return arguments
