"""Estensione non distruttiva del database con i risultati dei tool EDA."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "generated" / "prototype" / "eda_dataset.sqlite3"
)

REQUIRED_BASE_TABLES = {
    "configurazione_edart",
    "generazione",
    "segnale_eda",
    "evento_scr_gt",
}


TOOL_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tool_eda (
    id_tool INTEGER PRIMARY KEY,
    codice_tool TEXT NOT NULL UNIQUE
        CHECK (length(trim(codice_tool)) > 0),
    nome TEXT NOT NULL UNIQUE
        CHECK (length(trim(nome)) > 0),
    linguaggio TEXT NOT NULL
        CHECK (length(trim(linguaggio)) > 0),
    descrizione TEXT
);

CREATE TABLE IF NOT EXISTS configurazione_tool (
    id_config_tool INTEGER PRIMARY KEY,
    id_tool INTEGER NOT NULL,
    nome_configurazione TEXT NOT NULL
        CHECK (length(trim(nome_configurazione)) > 0),
    versione_tool TEXT NOT NULL
        CHECK (length(trim(versione_tool)) > 0),
    algoritmo TEXT NOT NULL
        CHECK (length(trim(algoritmo)) > 0),
    frequenza_campionamento_hz REAL NOT NULL
        CHECK (frequenza_campionamento_hz > 0),
    campo_picco TEXT NOT NULL
        CHECK (length(trim(campo_picco)) > 0),
    campo_ampiezza TEXT NOT NULL
        CHECK (length(trim(campo_ampiezza)) > 0),
    definizione_ampiezza TEXT NOT NULL
        CHECK (length(trim(definizione_ampiezza)) > 0),
    parametri_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(parametri_json) AND json_type(parametri_json) = 'object'),
    ambiente_json TEXT NOT NULL DEFAULT '{}'
        CHECK (json_valid(ambiente_json) AND json_type(ambiente_json) = 'object'),
    data_registrazione TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    note TEXT,
    FOREIGN KEY (id_tool)
        REFERENCES tool_eda (id_tool)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (id_tool, nome_configurazione, versione_tool, algoritmo)
);

CREATE TABLE IF NOT EXISTS esecuzione_tool (
    id_esecuzione_tool INTEGER PRIMARY KEY,
    id_segnale INTEGER NOT NULL,
    id_config_tool INTEGER NOT NULL,
    numero_ripetizione INTEGER NOT NULL DEFAULT 1
        CHECK (numero_ripetizione > 0),
    data_inizio TEXT NOT NULL,
    data_fine TEXT,
    tempo_esecuzione_ms REAL
        CHECK (tempo_esecuzione_ms IS NULL OR tempo_esecuzione_ms >= 0),
    stato TEXT NOT NULL
        CHECK (stato IN ('IN_CORSO', 'COMPLETATA', 'FALLITA')),
    percorso_output TEXT
        CHECK (percorso_output IS NULL OR length(trim(percorso_output)) > 0),
    messaggio_errore TEXT,
    FOREIGN KEY (id_segnale)
        REFERENCES segnale_eda (id_segnale)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (id_config_tool)
        REFERENCES configurazione_tool (id_config_tool)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (id_segnale, id_config_tool, numero_ripetizione),
    CHECK (
        (stato = 'IN_CORSO' AND data_fine IS NULL)
        OR (stato IN ('COMPLETATA', 'FALLITA') AND data_fine IS NOT NULL)
    ),
    CHECK (stato <> 'COMPLETATA' OR tempo_esecuzione_ms IS NOT NULL),
    CHECK (
        stato <> 'FALLITA'
        OR (messaggio_errore IS NOT NULL AND length(trim(messaggio_errore)) > 0)
    )
);

CREATE TABLE IF NOT EXISTS evento_scr_tool (
    id_evento_tool INTEGER PRIMARY KEY,
    id_esecuzione_tool INTEGER NOT NULL,
    numero_evento INTEGER NOT NULL CHECK (numero_evento > 0),
    peak_sample INTEGER NOT NULL CHECK (peak_sample >= 0),
    amplitude_us REAL NOT NULL CHECK (amplitude_us > 0),
    dati_originali_json TEXT NOT NULL DEFAULT '{}'
        CHECK (
            json_valid(dati_originali_json)
            AND json_type(dati_originali_json) = 'object'
        ),
    FOREIGN KEY (id_esecuzione_tool)
        REFERENCES esecuzione_tool (id_esecuzione_tool)
        ON UPDATE CASCADE ON DELETE CASCADE,
    UNIQUE (id_esecuzione_tool, numero_evento),
    UNIQUE (id_esecuzione_tool, peak_sample)
);

CREATE TABLE IF NOT EXISTS configurazione_valutazione (
    id_config_valutazione INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE CHECK (length(trim(nome)) > 0),
    tolleranza_picco_s REAL NOT NULL CHECK (tolleranza_picco_s >= 0),
    strategia_matching TEXT NOT NULL
        CHECK (length(trim(strategia_matching)) > 0),
    data_registrazione TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    note TEXT
);

CREATE TABLE IF NOT EXISTS valutazione_esecuzione (
    id_valutazione INTEGER PRIMARY KEY,
    id_esecuzione_tool INTEGER NOT NULL,
    id_config_valutazione INTEGER NOT NULL,
    data_valutazione TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (id_esecuzione_tool)
        REFERENCES esecuzione_tool (id_esecuzione_tool)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (id_config_valutazione)
        REFERENCES configurazione_valutazione (id_config_valutazione)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (id_esecuzione_tool, id_config_valutazione)
);

-- Ogni riga rappresenta un vero positivo. I falsi positivi e negativi sono
-- gli eventi non presenti in questa associazione e vengono calcolati dalla
-- vista vista_metriche_valutazione.
CREATE TABLE IF NOT EXISTS abbinamento_evento (
    id_abbinamento INTEGER PRIMARY KEY,
    id_valutazione INTEGER NOT NULL,
    id_evento_gt INTEGER NOT NULL,
    id_evento_tool INTEGER NOT NULL,
    FOREIGN KEY (id_valutazione)
        REFERENCES valutazione_esecuzione (id_valutazione)
        ON UPDATE CASCADE ON DELETE CASCADE,
    FOREIGN KEY (id_evento_gt)
        REFERENCES evento_scr_gt (id_evento_gt)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (id_evento_tool)
        REFERENCES evento_scr_tool (id_evento_tool)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE (id_valutazione, id_evento_gt),
    UNIQUE (id_valutazione, id_evento_tool)
);

CREATE INDEX IF NOT EXISTS idx_configurazione_tool_tool
    ON configurazione_tool (id_tool);
CREATE INDEX IF NOT EXISTS idx_esecuzione_tool_segnale
    ON esecuzione_tool (id_segnale);
CREATE INDEX IF NOT EXISTS idx_esecuzione_tool_configurazione
    ON esecuzione_tool (id_config_tool);
CREATE INDEX IF NOT EXISTS idx_evento_scr_tool_esecuzione
    ON evento_scr_tool (id_esecuzione_tool);
CREATE INDEX IF NOT EXISTS idx_valutazione_esecuzione_tool
    ON valutazione_esecuzione (id_esecuzione_tool);
CREATE INDEX IF NOT EXISTS idx_abbinamento_valutazione
    ON abbinamento_evento (id_valutazione);

CREATE TRIGGER IF NOT EXISTS trg_evento_scr_tool_peak_insert
BEFORE INSERT ON evento_scr_tool
BEGIN
    SELECT CASE
        WHEN (
            SELECT s.numero_campioni
            FROM esecuzione_tool AS e
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            WHERE e.id_esecuzione_tool = NEW.id_esecuzione_tool
        ) IS NULL
        THEN RAISE(ABORT, 'Esecuzione tool inesistente')
        WHEN NEW.peak_sample >= (
            SELECT s.numero_campioni
            FROM esecuzione_tool AS e
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            WHERE e.id_esecuzione_tool = NEW.id_esecuzione_tool
        )
        THEN RAISE(ABORT, 'Picco tool fuori dai limiti del segnale')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_evento_scr_tool_peak_update
BEFORE UPDATE OF id_esecuzione_tool, peak_sample ON evento_scr_tool
BEGIN
    SELECT CASE
        WHEN (
            SELECT s.numero_campioni
            FROM esecuzione_tool AS e
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            WHERE e.id_esecuzione_tool = NEW.id_esecuzione_tool
        ) IS NULL
        THEN RAISE(ABORT, 'Esecuzione tool inesistente')
        WHEN NEW.peak_sample >= (
            SELECT s.numero_campioni
            FROM esecuzione_tool AS e
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            WHERE e.id_esecuzione_tool = NEW.id_esecuzione_tool
        )
        THEN RAISE(ABORT, 'Picco tool fuori dai limiti del segnale')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_valutazione_esecuzione_insert
BEFORE INSERT ON valutazione_esecuzione
BEGIN
    SELECT CASE WHEN COALESCE((
        SELECT stato
        FROM esecuzione_tool
        WHERE id_esecuzione_tool = NEW.id_esecuzione_tool
    ), '') <> 'COMPLETATA'
    THEN RAISE(ABORT, 'Si possono valutare solo esecuzioni completate') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_valutazione_esecuzione_update
BEFORE UPDATE OF id_esecuzione_tool ON valutazione_esecuzione
BEGIN
    SELECT CASE WHEN COALESCE((
        SELECT stato
        FROM esecuzione_tool
        WHERE id_esecuzione_tool = NEW.id_esecuzione_tool
    ), '') <> 'COMPLETATA'
    THEN RAISE(ABORT, 'Si possono valutare solo esecuzioni completate') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_abbinamento_evento_insert
BEFORE INSERT ON abbinamento_evento
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM valutazione_esecuzione AS v
        JOIN esecuzione_tool AS e
            ON e.id_esecuzione_tool = v.id_esecuzione_tool
        JOIN evento_scr_tool AS et
            ON et.id_evento_tool = NEW.id_evento_tool
           AND et.id_esecuzione_tool = e.id_esecuzione_tool
        JOIN evento_scr_gt AS gt
            ON gt.id_evento_gt = NEW.id_evento_gt
           AND gt.id_segnale = e.id_segnale
        WHERE v.id_valutazione = NEW.id_valutazione
    ) THEN RAISE(ABORT, 'Abbinamento non coerente con segnale ed esecuzione') END;

    SELECT CASE WHEN EXISTS (
        SELECT 1
        FROM valutazione_esecuzione AS v
        JOIN configurazione_valutazione AS cv
            ON cv.id_config_valutazione = v.id_config_valutazione
        JOIN esecuzione_tool AS e
            ON e.id_esecuzione_tool = v.id_esecuzione_tool
        JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
        JOIN generazione AS g ON g.id_generazione = s.id_generazione
        JOIN configurazione_edart AS ce
            ON ce.id_config_edart = g.id_config_edart
        JOIN evento_scr_tool AS et
            ON et.id_evento_tool = NEW.id_evento_tool
        JOIN evento_scr_gt AS gt
            ON gt.id_evento_gt = NEW.id_evento_gt
        WHERE v.id_valutazione = NEW.id_valutazione
          AND ABS(et.peak_sample - gt.peak_sample_gt)
              / ce.frequenza_campionamento_hz > cv.tolleranza_picco_s
    ) THEN RAISE(ABORT, 'Differenza del picco oltre la tolleranza') END;
END;

CREATE TRIGGER IF NOT EXISTS trg_abbinamento_evento_update
BEFORE UPDATE OF id_valutazione, id_evento_gt, id_evento_tool
ON abbinamento_evento
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1
        FROM valutazione_esecuzione AS v
        JOIN esecuzione_tool AS e
            ON e.id_esecuzione_tool = v.id_esecuzione_tool
        JOIN evento_scr_tool AS et
            ON et.id_evento_tool = NEW.id_evento_tool
           AND et.id_esecuzione_tool = e.id_esecuzione_tool
        JOIN evento_scr_gt AS gt
            ON gt.id_evento_gt = NEW.id_evento_gt
           AND gt.id_segnale = e.id_segnale
        WHERE v.id_valutazione = NEW.id_valutazione
    ) THEN RAISE(ABORT, 'Abbinamento non coerente con segnale ed esecuzione') END;

    SELECT CASE WHEN EXISTS (
        SELECT 1
        FROM valutazione_esecuzione AS v
        JOIN configurazione_valutazione AS cv
            ON cv.id_config_valutazione = v.id_config_valutazione
        JOIN esecuzione_tool AS e
            ON e.id_esecuzione_tool = v.id_esecuzione_tool
        JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
        JOIN generazione AS g ON g.id_generazione = s.id_generazione
        JOIN configurazione_edart AS ce
            ON ce.id_config_edart = g.id_config_edart
        JOIN evento_scr_tool AS et
            ON et.id_evento_tool = NEW.id_evento_tool
        JOIN evento_scr_gt AS gt
            ON gt.id_evento_gt = NEW.id_evento_gt
        WHERE v.id_valutazione = NEW.id_valutazione
          AND ABS(et.peak_sample - gt.peak_sample_gt)
              / ce.frequenza_campionamento_hz > cv.tolleranza_picco_s
    ) THEN RAISE(ABORT, 'Differenza del picco oltre la tolleranza') END;
END;

CREATE VIEW IF NOT EXISTS vista_confronto_eventi AS
SELECT
    v.id_valutazione,
    t.codice_tool,
    ct.nome_configurazione,
    e.id_segnale,
    gt.numero_evento AS numero_evento_gt,
    et.numero_evento AS numero_evento_tool,
    gt.peak_sample_gt,
    et.peak_sample AS peak_sample_tool,
    et.peak_sample - gt.peak_sample_gt AS errore_picco_campioni,
    (et.peak_sample - gt.peak_sample_gt)
        / ce.frequenza_campionamento_hz AS errore_picco_s,
    gt.amplitude_gt_us,
    et.amplitude_us AS amplitude_tool_us,
    et.amplitude_us - gt.amplitude_gt_us AS errore_ampiezza_us,
    ABS(et.amplitude_us - gt.amplitude_gt_us) AS errore_assoluto_ampiezza_us
FROM abbinamento_evento AS a
JOIN valutazione_esecuzione AS v
    ON v.id_valutazione = a.id_valutazione
JOIN esecuzione_tool AS e
    ON e.id_esecuzione_tool = v.id_esecuzione_tool
JOIN configurazione_tool AS ct
    ON ct.id_config_tool = e.id_config_tool
JOIN tool_eda AS t ON t.id_tool = ct.id_tool
JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
JOIN generazione AS g ON g.id_generazione = s.id_generazione
JOIN configurazione_edart AS ce
    ON ce.id_config_edart = g.id_config_edart
JOIN evento_scr_gt AS gt ON gt.id_evento_gt = a.id_evento_gt
JOIN evento_scr_tool AS et ON et.id_evento_tool = a.id_evento_tool;

CREATE VIEW IF NOT EXISTS vista_metriche_valutazione AS
WITH conteggi AS (
    SELECT
        v.id_valutazione,
        v.id_esecuzione_tool,
        v.id_config_valutazione,
        e.id_segnale,
        (
            SELECT COUNT(*)
            FROM evento_scr_gt AS gt
            WHERE gt.id_segnale = e.id_segnale
        ) AS numero_eventi_gt,
        (
            SELECT COUNT(*)
            FROM evento_scr_tool AS et
            WHERE et.id_esecuzione_tool = e.id_esecuzione_tool
        ) AS numero_eventi_tool,
        (
            SELECT COUNT(*)
            FROM abbinamento_evento AS a
            WHERE a.id_valutazione = v.id_valutazione
        ) AS veri_positivi
    FROM valutazione_esecuzione AS v
    JOIN esecuzione_tool AS e
        ON e.id_esecuzione_tool = v.id_esecuzione_tool
),
errori AS (
    SELECT
        id_valutazione,
        AVG(ABS(errore_picco_s)) AS mae_picco_s,
        SQRT(AVG(errore_picco_s * errore_picco_s)) AS rmse_picco_s,
        AVG(errore_picco_s) AS bias_picco_s,
        AVG(errore_assoluto_ampiezza_us) AS mae_ampiezza_us,
        SQRT(AVG(errore_ampiezza_us * errore_ampiezza_us))
            AS rmse_ampiezza_us,
        AVG(errore_ampiezza_us) AS bias_ampiezza_us
    FROM vista_confronto_eventi
    GROUP BY id_valutazione
)
SELECT
    c.id_valutazione,
    c.id_esecuzione_tool,
    c.id_config_valutazione,
    c.id_segnale,
    c.numero_eventi_gt,
    c.numero_eventi_tool,
    c.veri_positivi,
    c.numero_eventi_tool - c.veri_positivi AS falsi_positivi,
    c.numero_eventi_gt - c.veri_positivi AS falsi_negativi,
    CASE WHEN c.numero_eventi_tool = 0 THEN NULL
         ELSE 1.0 * c.veri_positivi / c.numero_eventi_tool END AS precisione,
    CASE WHEN c.numero_eventi_gt = 0 THEN NULL
         ELSE 1.0 * c.veri_positivi / c.numero_eventi_gt END AS richiamo,
    CASE WHEN c.numero_eventi_tool + c.numero_eventi_gt = 0 THEN NULL
         ELSE 2.0 * c.veri_positivi
              / (c.numero_eventi_tool + c.numero_eventi_gt) END AS f1_score,
    er.mae_picco_s,
    er.rmse_picco_s,
    er.bias_picco_s,
    er.mae_ampiezza_us,
    er.rmse_ampiezza_us,
    er.bias_ampiezza_us
FROM conteggi AS c
LEFT JOIN errori AS er ON er.id_valutazione = c.id_valutazione;
"""


DEFAULT_TOOLS = (
    (
        "LEDALAB",
        "Ledalab",
        "MATLAB",
        "Analisi EDA con output evento-per-evento tramite approccio TTP.",
    ),
    (
        "NEUROKIT2",
        "NeuroKit2",
        "Python",
        "Pipeline EDA con picchi SCR e ampiezze evento-per-evento.",
    ),
)


def connect(database_path: Path) -> sqlite3.Connection:
    """Apre SQLite abilitando le chiavi esterne."""

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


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
    if not database_path.is_file():
        raise FileNotFoundError(
            f"Database dei segnali non trovato: {database_path}. "
            "Generare prima il dataset sintetico."
        )

    connection = connect(database_path)
    try:
        _require_base_schema(connection)
        connection.executescript("BEGIN IMMEDIATE;\n" + TOOL_SCHEMA_SQL)
        connection.executemany(
            """
            INSERT INTO tool_eda (codice_tool, nome, linguaggio, descrizione)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(codice_tool) DO NOTHING
            """,
            DEFAULT_TOOLS,
        )
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(f"Violazioni delle chiavi esterne: {violations}")
        connection.commit()
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()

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
