"""Inizializzazione del database EDA sintetico."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "generated" / "prototype" / "eda_dataset.sqlite3"
)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS configurazione_edart (
    id_config_edart INTEGER PRIMARY KEY,
    codice_scenario TEXT NOT NULL UNIQUE,
    descrizione TEXT NOT NULL,
    numero_segnali_previsti INTEGER NOT NULL CHECK (numero_segnali_previsti > 0),
    lambda_scr_s REAL NOT NULL CHECK (lambda_scr_s > 0),
    lambda_art_s REAL CHECK (lambda_art_s IS NULL OR lambda_art_s > 0),
    snr_target_db REAL,
    durata_s REAL NOT NULL CHECK (durata_s > 0),
    frequenza_campionamento_hz REAL NOT NULL
        CHECK (frequenza_campionamento_hz > 0)
);

CREATE TABLE IF NOT EXISTS generazione (
    id_generazione INTEGER PRIMARY KEY,
    id_config_edart INTEGER NOT NULL,
    indice_generazione INTEGER NOT NULL CHECK (indice_generazione > 0),
    seed INTEGER NOT NULL,
    data_generazione TEXT NOT NULL,
    snr_effettivo_db REAL,
    numero_scr_effettivo INTEGER,
    numero_artefatti_effettivo INTEGER,
    stato TEXT NOT NULL CHECK (stato IN ('IN_CORSO', 'COMPLETATA', 'FALLITA')),
    messaggio_errore TEXT,
    FOREIGN KEY (id_config_edart)
        REFERENCES configurazione_edart (id_config_edart)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (id_config_edart, indice_generazione),
    UNIQUE (seed),
    CHECK (stato <> 'FALLITA' OR messaggio_errore IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS segnale_eda (
    id_segnale INTEGER PRIMARY KEY,
    id_generazione INTEGER NOT NULL UNIQUE,
    numero_campioni INTEGER NOT NULL CHECK (numero_campioni > 0),
    formato_dati TEXT NOT NULL CHECK (length(trim(formato_dati)) > 0),
    percorso_file TEXT NOT NULL UNIQUE CHECK (length(trim(percorso_file)) > 0),
    percorso_immagine TEXT
        CHECK (percorso_immagine IS NULL OR length(trim(percorso_immagine)) > 0),
    checksum_sha256 TEXT NOT NULL
        CHECK (length(checksum_sha256) = 64
               AND checksum_sha256 NOT GLOB '*[^0-9A-Fa-f]*'),
    FOREIGN KEY (id_generazione)
        REFERENCES generazione (id_generazione)
        ON UPDATE CASCADE ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS evento_scr_gt (
    id_evento_gt INTEGER PRIMARY KEY,
    id_segnale INTEGER NOT NULL,
    numero_evento INTEGER NOT NULL CHECK (numero_evento > 0),
    driver_sample INTEGER NOT NULL CHECK (driver_sample >= 0),
    onset_sample_gt INTEGER NOT NULL CHECK (onset_sample_gt = driver_sample),
    peak_sample_gt INTEGER NOT NULL CHECK (peak_sample_gt > onset_sample_gt),
    amplitude_gt_us REAL NOT NULL CHECK (amplitude_gt_us > 0),
    FOREIGN KEY (id_segnale)
        REFERENCES segnale_eda (id_segnale)
        ON UPDATE CASCADE ON DELETE CASCADE,
    UNIQUE (id_segnale, numero_evento),
    UNIQUE (id_segnale, driver_sample)
);

CREATE INDEX IF NOT EXISTS idx_generazione_configurazione
    ON generazione (id_config_edart);
CREATE INDEX IF NOT EXISTS idx_evento_segnale
    ON evento_scr_gt (id_segnale);
CREATE UNIQUE INDEX IF NOT EXISTS idx_segnale_percorso_immagine
    ON segnale_eda (percorso_immagine)
    WHERE percorso_immagine IS NOT NULL;
"""


def connect(database_path: Path) -> sqlite3.Connection:
    """Apre SQLite abilitando sempre le chiavi esterne."""

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database_path: Path) -> None:
    """Crea le tabelle del database."""

    database_path = database_path.resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with connect(database_path) as connection:
        connection.executescript(SCHEMA_SQL)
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
