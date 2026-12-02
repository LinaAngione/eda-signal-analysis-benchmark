"""Estensione non distruttiva del database con i risultati dei tool EDA."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    open_database,
)

REQUIRED_BASE_TABLES = {
    "edart_configuration",
    "generation",
    "eda_signal",
    "ground_truth_scr_event",
}


TOOL_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS eda_tool (
    tool_id INTEGER PRIMARY KEY,
    tool_code TEXT NOT NULL UNIQUE
        CHECK (length(trim(tool_code)) > 0),
    name TEXT NOT NULL UNIQUE
        CHECK (length(trim(name)) > 0)
);

CREATE TABLE IF NOT EXISTS tool_configuration (
    tool_configuration_id INTEGER PRIMARY KEY,
    tool_id INTEGER NOT NULL,
    configuration_name TEXT NOT NULL
        CHECK (length(trim(configuration_name)) > 0),
    tool_version TEXT NOT NULL
        CHECK (length(trim(tool_version)) > 0),
    algorithm TEXT NOT NULL
        CHECK (length(trim(algorithm)) > 0),
    sampling_rate_hz REAL NOT NULL
        CHECK (sampling_rate_hz > 0),
    peak_field TEXT NOT NULL
        CHECK (length(trim(peak_field)) > 0),
    amplitude_field TEXT NOT NULL
        CHECK (length(trim(amplitude_field)) > 0),
    parameters_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(parameters_json) AND json_type(parameters_json) = 'object'),
    environment_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(environment_json) AND json_type(environment_json) = 'object'),
    notes TEXT,
    FOREIGN KEY (tool_id)
        REFERENCES eda_tool (tool_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (tool_id, configuration_name, tool_version, algorithm)
);

CREATE TABLE IF NOT EXISTS tool_execution (
    execution_id INTEGER PRIMARY KEY,
    signal_id INTEGER NOT NULL,
    tool_configuration_id INTEGER NOT NULL,
    repetition_number INTEGER NOT NULL DEFAULT 1
        CHECK (repetition_number > 0),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    execution_time_ms REAL
        CHECK (execution_time_ms IS NULL OR execution_time_ms >= 0),
    status TEXT NOT NULL
        CHECK (status IN ('IN_PROGRESS', 'COMPLETED', 'FAILED')),
    output_path TEXT
        CHECK (output_path IS NULL OR length(trim(output_path)) > 0),
    error_message TEXT,
    native_scr_count INTEGER CHECK (native_scr_count IS NULL OR
        (typeof(native_scr_count) = 'integer' AND native_scr_count >= 0)),
    FOREIGN KEY (signal_id)
        REFERENCES eda_signal (signal_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (tool_configuration_id)
        REFERENCES tool_configuration (tool_configuration_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (signal_id, tool_configuration_id, repetition_number),
    CHECK (
        (status = 'IN_PROGRESS' AND finished_at IS NULL)
        OR (status IN ('COMPLETED', 'FAILED') AND finished_at IS NOT NULL)
    ),
    CHECK (status <> 'COMPLETED' OR execution_time_ms IS NOT NULL),
    CHECK (
        status <> 'FAILED'
        OR (error_message IS NOT NULL AND length(trim(error_message)) > 0)
    )
);

CREATE TABLE IF NOT EXISTS detected_scr_event (
    detected_event_id INTEGER PRIMARY KEY,
    execution_id INTEGER NOT NULL,
    event_number INTEGER NOT NULL CHECK (event_number > 0),
    peak_sample INTEGER NOT NULL CHECK (peak_sample >= 0),
    amplitude_us REAL CHECK (amplitude_us IS NULL OR (typeof(amplitude_us) IN ('integer', 'real') AND amplitude_us > 0)),
    FOREIGN KEY (execution_id)
        REFERENCES tool_execution (execution_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    UNIQUE (execution_id, event_number),
    UNIQUE (execution_id, peak_sample)
);

CREATE TABLE IF NOT EXISTS evaluation_configuration (
    evaluation_configuration_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
    peak_tolerance_s REAL NOT NULL CHECK (peak_tolerance_s >= 0),
    matching_strategy TEXT NOT NULL
        CHECK (length(trim(matching_strategy)) > 0),
    notes TEXT
);

CREATE TABLE IF NOT EXISTS execution_evaluation (
    evaluation_id INTEGER PRIMARY KEY,
    execution_id INTEGER NOT NULL,
    evaluation_configuration_id INTEGER NOT NULL,
    FOREIGN KEY (execution_id)
        REFERENCES tool_execution (execution_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (evaluation_configuration_id)
        REFERENCES evaluation_configuration (evaluation_configuration_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (execution_id, evaluation_configuration_id)
);

-- Ogni riga rappresenta un vero positivo. I falsi positivi e negativi sono
-- gli eventi non presenti in questa associazione e vengono calcolati dalla
-- vista evaluation_metrics_view.
CREATE TABLE IF NOT EXISTS event_match (
    match_id INTEGER PRIMARY KEY,
    evaluation_id INTEGER NOT NULL,
    ground_truth_event_id INTEGER NOT NULL,
    detected_event_id INTEGER NOT NULL,
    FOREIGN KEY (evaluation_id)
        REFERENCES execution_evaluation (evaluation_id)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (ground_truth_event_id)
        REFERENCES ground_truth_scr_event (ground_truth_event_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (detected_event_id)
        REFERENCES detected_scr_event (detected_event_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (evaluation_id, ground_truth_event_id),
    UNIQUE (evaluation_id, detected_event_id)
);

CREATE INDEX IF NOT EXISTS idx_tool_configuration_tool
    ON tool_configuration (tool_id);
CREATE INDEX IF NOT EXISTS idx_tool_execution_signal
    ON tool_execution (signal_id);
CREATE INDEX IF NOT EXISTS idx_tool_execution_configuration
    ON tool_execution (tool_configuration_id);
CREATE INDEX IF NOT EXISTS idx_detected_event_execution
    ON detected_scr_event (execution_id);
CREATE INDEX IF NOT EXISTS idx_evaluation_execution
    ON execution_evaluation (execution_id);
CREATE INDEX IF NOT EXISTS idx_event_match_evaluation
    ON event_match (evaluation_id);

CREATE TRIGGER IF NOT EXISTS trg_detected_event_peak_insert
BEFORE INSERT ON detected_scr_event
BEGIN
    SELECT CASE
        WHEN (
            SELECT s.sample_count
            FROM tool_execution AS e
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            WHERE e.execution_id = NEW.execution_id
        ) IS NULL
        THEN RAISE(ABORT, 'Esecuzione tool inesistente')
        WHEN NEW.peak_sample >= (
            SELECT s.sample_count
            FROM tool_execution AS e
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            WHERE e.execution_id = NEW.execution_id
        )
        THEN RAISE(ABORT, 'Picco tool fuori dai limiti del segnale')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_detected_event_peak_update
BEFORE UPDATE OF execution_id, peak_sample ON detected_scr_event
BEGIN
    SELECT CASE
        WHEN (
            SELECT s.sample_count
            FROM tool_execution AS e
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            WHERE e.execution_id = NEW.execution_id
        ) IS NULL
        THEN RAISE(ABORT, 'Esecuzione tool inesistente')
        WHEN NEW.peak_sample >= (
            SELECT s.sample_count
            FROM tool_execution AS e
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            WHERE e.execution_id = NEW.execution_id
        )
        THEN RAISE(ABORT, 'Picco tool fuori dai limiti del segnale')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_execution_evaluation_insert
BEFORE INSERT ON execution_evaluation
BEGIN
    SELECT CASE WHEN COALESCE((
        SELECT status
        FROM tool_execution
        WHERE execution_id = NEW.execution_id
    ), '') <> 'COMPLETED'
    THEN RAISE(ABORT, 'Si possono valutare solo esecuzioni completate') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_execution_evaluation_update
BEFORE UPDATE OF execution_id ON execution_evaluation
BEGIN
    SELECT CASE WHEN COALESCE((
        SELECT status
        FROM tool_execution
        WHERE execution_id = NEW.execution_id
    ), '') <> 'COMPLETED'
    THEN RAISE(ABORT, 'Si possono valutare solo esecuzioni completate') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_event_match_insert
BEFORE INSERT ON event_match
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM execution_evaluation AS v
        JOIN tool_execution AS e
            ON e.execution_id = v.execution_id
        JOIN detected_scr_event AS et
            ON et.detected_event_id = NEW.detected_event_id
           AND et.execution_id = e.execution_id
        JOIN ground_truth_scr_event AS gt
            ON gt.ground_truth_event_id = NEW.ground_truth_event_id
           AND gt.signal_id = e.signal_id
        WHERE v.evaluation_id = NEW.evaluation_id
    ) THEN RAISE(ABORT, 'Abbinamento non coerente con segnale ed esecuzione') END;

    SELECT CASE WHEN EXISTS (
        SELECT 1
        FROM execution_evaluation AS v
        JOIN evaluation_configuration AS cv
            ON cv.evaluation_configuration_id = v.evaluation_configuration_id
        JOIN tool_execution AS e
            ON e.execution_id = v.execution_id
        JOIN eda_signal AS s ON s.signal_id = e.signal_id
        JOIN generation AS g ON g.generation_id = s.generation_id
        JOIN edart_configuration AS ce
            ON ce.edart_configuration_id = g.edart_configuration_id
        JOIN detected_scr_event AS et
            ON et.detected_event_id = NEW.detected_event_id
        JOIN ground_truth_scr_event AS gt
            ON gt.ground_truth_event_id = NEW.ground_truth_event_id
        WHERE v.evaluation_id = NEW.evaluation_id
          AND ABS(et.peak_sample - gt.peak_sample_gt)
              / ce.sampling_rate_hz > cv.peak_tolerance_s
    ) THEN RAISE(ABORT, 'Differenza del picco oltre la tolleranza') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_event_match_update
BEFORE UPDATE OF evaluation_id, ground_truth_event_id, detected_event_id
ON event_match
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM execution_evaluation AS v
        JOIN tool_execution AS e
            ON e.execution_id = v.execution_id
        JOIN detected_scr_event AS et
            ON et.detected_event_id = NEW.detected_event_id
           AND et.execution_id = e.execution_id
        JOIN ground_truth_scr_event AS gt
            ON gt.ground_truth_event_id = NEW.ground_truth_event_id
           AND gt.signal_id = e.signal_id
        WHERE v.evaluation_id = NEW.evaluation_id
    ) THEN RAISE(ABORT, 'Abbinamento non coerente con segnale ed esecuzione') END;

    SELECT CASE WHEN EXISTS (
        SELECT 1
        FROM execution_evaluation AS v
        JOIN evaluation_configuration AS cv
            ON cv.evaluation_configuration_id = v.evaluation_configuration_id
        JOIN tool_execution AS e
            ON e.execution_id = v.execution_id
        JOIN eda_signal AS s ON s.signal_id = e.signal_id
        JOIN generation AS g ON g.generation_id = s.generation_id
        JOIN edart_configuration AS ce
            ON ce.edart_configuration_id = g.edart_configuration_id
        JOIN detected_scr_event AS et
            ON et.detected_event_id = NEW.detected_event_id
        JOIN ground_truth_scr_event AS gt
            ON gt.ground_truth_event_id = NEW.ground_truth_event_id
        WHERE v.evaluation_id = NEW.evaluation_id
          AND ABS(et.peak_sample - gt.peak_sample_gt)
              / ce.sampling_rate_hz > cv.peak_tolerance_s
    ) THEN RAISE(ABORT, 'Differenza del picco oltre la tolleranza') END;
END;

CREATE VIEW IF NOT EXISTS event_comparison_view AS
SELECT
    v.evaluation_id,
    t.tool_code,
    ct.configuration_name,
    e.signal_id,
    gt.event_number AS ground_truth_event_number,
    et.event_number AS detected_event_number,
    gt.peak_sample_gt,
    et.peak_sample AS peak_sample_tool,
    et.peak_sample - gt.peak_sample_gt AS peak_error_samples,
    (et.peak_sample - gt.peak_sample_gt)
        / ce.sampling_rate_hz AS peak_error_s,
    gt.amplitude_gt_us,
    et.amplitude_us AS amplitude_tool_us,
    et.amplitude_us - gt.amplitude_gt_us AS amplitude_error_us,
    ABS(et.amplitude_us - gt.amplitude_gt_us) AS absolute_amplitude_error_us
FROM event_match AS a
JOIN execution_evaluation AS v
    ON v.evaluation_id = a.evaluation_id
JOIN tool_execution AS e
    ON e.execution_id = v.execution_id
JOIN tool_configuration AS ct
    ON ct.tool_configuration_id = e.tool_configuration_id
JOIN eda_tool AS t ON t.tool_id = ct.tool_id
JOIN eda_signal AS s ON s.signal_id = e.signal_id
JOIN generation AS g ON g.generation_id = s.generation_id
JOIN edart_configuration AS ce
    ON ce.edart_configuration_id = g.edart_configuration_id
JOIN ground_truth_scr_event AS gt ON gt.ground_truth_event_id = a.ground_truth_event_id
JOIN detected_scr_event AS et ON et.detected_event_id = a.detected_event_id;

DROP VIEW IF EXISTS evaluation_metrics_view;

CREATE VIEW evaluation_metrics_view AS
WITH counts AS (
    SELECT
        v.evaluation_id,
        v.execution_id,
        e.tool_configuration_id,
        v.evaluation_configuration_id,
        e.signal_id,
        e.native_scr_count,
        (
            SELECT COUNT(*)
            FROM ground_truth_scr_event AS gt
            WHERE gt.signal_id = e.signal_id
        ) AS ground_truth_event_count,
        (
            SELECT COUNT(*)
            FROM detected_scr_event AS et
            WHERE et.execution_id = e.execution_id
        ) AS detected_event_count,
        (
            SELECT COUNT(*)
            FROM event_match AS a
            WHERE a.evaluation_id = v.evaluation_id
        ) AS true_positives
    FROM execution_evaluation AS v
    JOIN tool_execution AS e
        ON e.execution_id = v.execution_id
),
errors AS (
    SELECT
        evaluation_id,
        COUNT(amplitude_error_us) AS matched_amplitude_count,
        AVG(ABS(peak_error_s)) AS peak_mae_s,
        SQRT(AVG(peak_error_s * peak_error_s)) AS peak_rmse_s,
        AVG(peak_error_s) AS peak_bias_s,
        AVG(absolute_amplitude_error_us) AS amplitude_mae_us,
        SQRT(AVG(amplitude_error_us * amplitude_error_us))
            AS amplitude_rmse_us,
        AVG(amplitude_error_us) AS amplitude_bias_us
    FROM event_comparison_view
    GROUP BY evaluation_id
)
SELECT
    c.evaluation_id,
    c.execution_id,
    c.tool_configuration_id,
    c.evaluation_configuration_id,
    c.signal_id,
    c.ground_truth_event_count,
    c.detected_event_count,
    c.true_positives,
    c.detected_event_count - c.true_positives AS false_positives,
    c.ground_truth_event_count - c.true_positives AS false_negatives,
    CASE WHEN c.detected_event_count = 0 THEN NULL
         ELSE 1.0 * c.true_positives / c.detected_event_count END AS precision,
    CASE WHEN c.ground_truth_event_count = 0 THEN NULL
         ELSE 1.0 * c.true_positives / c.ground_truth_event_count END AS recall,
    CASE WHEN c.detected_event_count + c.ground_truth_event_count = 0 THEN NULL
         ELSE 2.0 * c.true_positives
              / (c.detected_event_count + c.ground_truth_event_count) END AS f1_score,
    er.peak_mae_s,
    er.peak_rmse_s,
    er.peak_bias_s,
    er.amplitude_mae_us,
    er.amplitude_rmse_us,
    er.amplitude_bias_us,
    c.native_scr_count,
    COALESCE(er.matched_amplitude_count, 0) AS matched_amplitude_count
FROM counts AS c
LEFT JOIN errors AS er ON er.evaluation_id = c.evaluation_id;
"""


DEFAULT_TOOLS = (
    (
        "LEDALAB",
        "Ledalab",
    ),
    (
        "NEUROKIT2",
        "NeuroKit2",
    ),
)


def _require_base_schema(connection: sqlite3.Connection) -> None:
    found_tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )
    }
    missing_tables = REQUIRED_BASE_TABLES - found_tables
    if missing_tables:
        missing = ", ".join(sorted(missing_tables))
        raise RuntimeError(
            "Il database dei segnali non e' inizializzato; "
            f"tabelle mancanti: {missing}."
        )


def initialize_tool_database(database_path: Path) -> None:
    """Aggiunge lo schema dei tool senza modificare i dati sintetici esistenti."""

    database_path = database_path.resolve()

    with open_database(database_path) as connection:
        _require_base_schema(connection)
        event_columns = connection.execute("PRAGMA table_info(detected_scr_event)").fetchall()
        if any(row[1] == "amplitude_us" and row[3] for row in event_columns):
            raise ValueError("Schema storico non supportato: l'ampiezza rilevata deve ammettere NULL.")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(tool_execution)")}
        if columns and "native_scr_count" not in columns:
            raise ValueError("Schema storico non supportato: native_scr_count mancante.")
        connection.executescript("BEGIN IMMEDIATE;\n" + TOOL_SCHEMA_SQL)
        connection.executemany(
            """
            INSERT INTO eda_tool (tool_code, name)
            VALUES (?, ?)
            ON CONFLICT(tool_code) DO NOTHING
            """,
            DEFAULT_TOOLS,
        )
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Violazioni delle chiavi esterne: {violations}")

    print(f"Schema dei tool inizializzato: {database_path}")


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Aggiunge al database EDA le tabelle per Ledalab, NeuroKit2 "
            "e la valutazione di picchi e ampiezze."
        )
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    initialize_tool_database(parse_arguments().database)
