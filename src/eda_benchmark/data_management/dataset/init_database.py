"""Inizializzazione del database EDA sintetico."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    open_database,
)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS edart_configuration (
    edart_configuration_id INTEGER PRIMARY KEY,
    scenario_code TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    planned_signal_count INTEGER NOT NULL CHECK (planned_signal_count > 0),
    lambda_scr_s REAL NOT NULL CHECK (lambda_scr_s > 0),
    lambda_art_s REAL CHECK (lambda_art_s IS NULL OR lambda_art_s > 0),
    target_snr_db REAL,
    duration_s REAL NOT NULL CHECK (duration_s > 0),
    sampling_rate_hz REAL NOT NULL
        CHECK (sampling_rate_hz > 0)
);

CREATE TABLE IF NOT EXISTS generation (
    generation_id INTEGER PRIMARY KEY,
    edart_configuration_id INTEGER NOT NULL,
    generation_index INTEGER NOT NULL CHECK (generation_index > 0),
    seed INTEGER NOT NULL,
    generated_at TEXT NOT NULL,
    effective_snr_db REAL,
    actual_scr_count INTEGER,
    actual_artifact_count INTEGER,
    status TEXT NOT NULL CHECK (status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')),
    error_message TEXT,
    FOREIGN KEY (edart_configuration_id)
        REFERENCES edart_configuration (edart_configuration_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (edart_configuration_id, generation_index),
    UNIQUE (seed),
    CHECK (status <> 'FAILED' OR error_message IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS eda_signal (
    signal_id INTEGER PRIMARY KEY,
    generation_id INTEGER NOT NULL UNIQUE,
    sample_count INTEGER NOT NULL CHECK (sample_count > 0),
    data_format TEXT NOT NULL CHECK (length(trim(data_format)) > 0),
    file_path TEXT NOT NULL UNIQUE CHECK (length(trim(file_path)) > 0),
    image_path TEXT
        CHECK (image_path IS NULL OR length(trim(image_path)) > 0),
    FOREIGN KEY (generation_id)
        REFERENCES generation (generation_id)
        ON UPDATE CASCADE ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ground_truth_scr_event (
    ground_truth_event_id INTEGER PRIMARY KEY,
    signal_id INTEGER NOT NULL,
    event_number INTEGER NOT NULL CHECK (event_number > 0),
    driver_sample INTEGER NOT NULL CHECK (driver_sample >= 0),
    onset_sample_gt INTEGER NOT NULL CHECK (onset_sample_gt = driver_sample),
    peak_sample_gt INTEGER NOT NULL CHECK (peak_sample_gt > onset_sample_gt),
    amplitude_gt_us REAL NOT NULL CHECK (amplitude_gt_us > 0),
    FOREIGN KEY (signal_id)
        REFERENCES eda_signal (signal_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    UNIQUE (signal_id, event_number),
    UNIQUE (signal_id, driver_sample)
);

CREATE INDEX IF NOT EXISTS idx_generation_configuration
    ON generation (edart_configuration_id);
CREATE INDEX IF NOT EXISTS idx_ground_truth_event_signal
    ON ground_truth_scr_event (signal_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_signal_image_path
    ON eda_signal (image_path)
    WHERE image_path IS NOT NULL;
"""


def initialize_database(database_path: Path) -> None:
    """Crea le tabelle del database."""

    database_path = database_path.resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with open_database(database_path, create=True) as connection:
        connection.executescript("BEGIN IMMEDIATE;\n" + SCHEMA_SQL)
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Violazioni delle chiavi esterne: {violations}")

    print(f"Database inizializzato: {database_path}")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inizializza il database EDA.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    initialize_database(arguments.database)
