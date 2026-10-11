"""Percorsi e connessione SQLite condivisi dal progetto EDA."""

import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "generated" / "prototype" / "eda_dataset.sqlite3"
)


def connect(database_path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Apre SQLite con chiavi esterne attive, anche in sola lettura."""

    if read_only:
        connection = sqlite3.connect(
            database_path.resolve().as_uri() + "?mode=ro", uri=True,
        )
    else:
        connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection
