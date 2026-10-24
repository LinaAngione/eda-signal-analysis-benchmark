"""Accessi SQLite condivisi: letture, salvataggi, transazioni e chiusura.

Gli script usano le funzioni di questo modulo senza gestire connessioni o SQL.
``open_database`` serve anche agli script che definiscono lo schema: garantisce
commit/rollback e chiusura, inclusi gli errori durante il commit.
"""

from __future__ import annotations

import json
import math
import secrets
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "generated" / "prototype" / "eda_dataset.sqlite3"
)
GroundTruthEvent = tuple[int, int, float]
Detection = tuple[int, int, float, float]
DatabaseRow = sqlite3.Row
DEFAULT_EVALUATION_NAME = "LIU_HARALICK_TOL_0_5S"


@contextmanager
def open_database(
    database_path: Path,
    *,
    read_only: bool = False,
    create: bool = False,
) -> Iterator[sqlite3.Connection]:
    """Apre una connessione locale e la chiude sempre al termine dell'operazione.

    Le scritture sono confermate insieme; un errore annulla la transazione.
    Il database deve esistere, salvo ``create=True`` durante l'inizializzazione.
    In lettura tutte le query vedono lo stesso snapshot.
    Non conservare connessioni o cursori fuori dal blocco ``with``.
    """

    database_path = database_path.resolve()
    if (read_only or not create) and not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")
    if read_only:
        connection = sqlite3.connect(
            database_path.as_uri() + "?mode=ro",
            uri=True,
        )
    else:
        connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            if read_only:
                connection.execute("BEGIN")
            yield connection
    finally:
        connection.close()


# Configurazioni ed esecuzioni dei tool.
@dataclass(frozen=True)
class ToolConfiguration:
    id_config_tool: int
    tool_code: str
    tool_name: str
    configuration_name: str
    tool_version: str
    algorithm: str
    sampling_rate_hz: float
    parameters: dict[str, Any]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load_configurations(
    database_path: Path,
    requested_tool_codes: tuple[str, ...],
) -> list[ToolConfiguration]:
    placeholders = ", ".join("?" for _ in requested_tool_codes)
    with open_database(database_path, read_only=True) as connection:
        rows = connection.execute(
            f"""
            SELECT c.id_config_tool, t.codice_tool, t.nome,
                   c.nome_configurazione, c.versione_tool, c.algoritmo,
                   c.frequenza_campionamento_hz, c.parametri_json
            FROM configurazione_tool AS c
            JOIN tool_eda AS t ON t.id_tool = c.id_tool
            WHERE t.codice_tool IN ({placeholders})
            ORDER BY t.codice_tool, c.id_config_tool
            """,
            requested_tool_codes,
        ).fetchall()

    configurations = [
        ToolConfiguration(
            id_config_tool=int(row[0]),
            tool_code=str(row[1]),
            tool_name=str(row[2]),
            configuration_name=str(row[3]),
            tool_version=str(row[4]),
            algorithm=str(row[5]),
            sampling_rate_hz=float(row[6]),
            parameters=json.loads(row[7]),
        )
        for row in rows
    ]
    found_codes = {configuration.tool_code for configuration in configurations}
    missing = set(requested_tool_codes) - found_codes
    if missing:
        raise RuntimeError(
            "Configurazioni mancanti per i tool: " + ", ".join(sorted(missing))
        )
    return configurations


def load_signal_ids(database_path: Path, signal_id: int | None) -> list[int]:
    with open_database(database_path, read_only=True) as connection:
        if signal_id is not None:
            rows = connection.execute(
                """
                SELECT s.id_segnale
                FROM segnale_eda AS s
                JOIN generazione AS g ON g.id_generazione = s.id_generazione
                WHERE s.id_segnale = ? AND g.stato = 'COMPLETATA'
                """,
                (signal_id,),
            ).fetchall()
        else:
            rows = connection.execute("""
                SELECT s.id_segnale
                FROM segnale_eda AS s
                JOIN generazione AS g ON g.id_generazione = s.id_generazione
                WHERE g.stato = 'COMPLETATA'
                ORDER BY s.id_segnale
                """).fetchall()
    if not rows:
        target = f" {signal_id}" if signal_id is not None else ""
        raise RuntimeError(f"Nessun segnale completato trovato{target}.")
    return [int(row[0]) for row in rows]


def validate_sampling_rates(
    database_path: Path,
    configurations: list[ToolConfiguration],
    signal_ids: list[int],
) -> None:
    """Verifica che la frequenza dichiarata dal tool coincida con il segnale."""

    placeholders = ", ".join("?" for _ in signal_ids)
    with open_database(database_path, read_only=True) as connection:
        rows = connection.execute(
            f"""
            SELECT s.id_segnale, ce.frequenza_campionamento_hz
            FROM segnale_eda AS s
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            WHERE s.id_segnale IN ({placeholders})
            """,
            signal_ids,
        ).fetchall()
    rates_by_signal = {int(row[0]): float(row[1]) for row in rows}

    for configuration in configurations:
        for signal_id in signal_ids:
            actual_rate = rates_by_signal[signal_id]
            if not math.isclose(
                configuration.sampling_rate_hz,
                actual_rate,
                rel_tol=0.0,
                abs_tol=1e-9,
            ):
                raise ValueError(
                    "Frequenza di campionamento incoerente: "
                    f"{configuration.tool_code}/{configuration.configuration_name}, "
                    f"segnale {signal_id}: configurazione tool "
                    f"{configuration.sampling_rate_hz:g} Hz, "
                    f"scenario {actual_rate:g} Hz."
                )


def completed_execution_id(
    database_path: Path, signal_id: int, configuration_id: int
) -> int | None:
    with open_database(database_path, read_only=True) as connection:
        row = connection.execute(
            """
            SELECT id_esecuzione_tool FROM esecuzione_tool
            WHERE id_segnale = ? AND id_config_tool = ?
              AND numero_ripetizione = 1 AND stato = 'COMPLETATA'
            """,
            (signal_id, configuration_id),
        ).fetchone()
    return None if row is None else int(row[0])


def stored_output_path(result_path: Path) -> str:
    resolved = result_path.resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def begin_execution(
    database_path: Path,
    signal_id: int,
    configuration_id: int,
    output_path: Path,
) -> tuple[int, bool]:
    """Crea o riavvia l'esecuzione; restituisce ``False`` se gia' completa."""

    with open_database(database_path) as connection:
        existing = connection.execute(
            """
            SELECT id_esecuzione_tool, stato
            FROM esecuzione_tool
            WHERE id_segnale = ? AND id_config_tool = ?
              AND numero_ripetizione = 1
            """,
            (signal_id, configuration_id),
        ).fetchone()

        if existing is not None and existing[1] == "COMPLETATA":
            return int(existing[0]), False

        started_at = utc_now()
        stored_output = stored_output_path(output_path)
        if existing is None:
            execution_id = connection.execute(
                """
                INSERT INTO esecuzione_tool (
                    id_segnale, id_config_tool, numero_ripetizione,
                    data_inizio, stato, percorso_output
                ) VALUES (?, ?, 1, ?, 'IN_CORSO', ?)
                """,
                (signal_id, configuration_id, started_at, stored_output),
            ).lastrowid
            return int(execution_id), True

        execution_id = int(existing[0])
        connection.execute(
            "DELETE FROM evento_scr_tool WHERE id_esecuzione_tool = ?",
            (execution_id,),
        )
        connection.execute(
            """
            UPDATE esecuzione_tool
            SET data_inizio = ?, data_fine = NULL, tempo_esecuzione_ms = NULL,
                stato = 'IN_CORSO', percorso_output = ?, messaggio_errore = NULL
            WHERE id_esecuzione_tool = ?
            """,
            (started_at, stored_output, execution_id),
        )
        return execution_id, True


def validate_detections(detections: list[Detection]) -> None:
    event_numbers = [event[0] for event in detections]
    if event_numbers != list(range(1, len(detections) + 1)):
        raise ValueError("Numerazione degli eventi tool non consecutiva.")

    peak_samples = [event[1] for event in detections]
    if len(set(peak_samples)) != len(peak_samples):
        raise ValueError("Il tool ha restituito picchi duplicati.")

    for _, peak_sample, peak_time_s, amplitude_us in detections:
        if peak_sample < 0:
            raise ValueError("Il tool ha restituito un picco negativo.")
        if not math.isfinite(peak_time_s) or peak_time_s < 0:
            raise ValueError("Il tool ha restituito un tempo del picco non valido.")
        if not math.isfinite(amplitude_us) or amplitude_us <= 0:
            raise ValueError("Il tool ha restituito un'ampiezza non positiva.")


def complete_execution(
    database_path: Path,
    execution_id: int,
    elapsed_ms: float,
    result_path: Path,
    detections: list[Detection],
) -> None:
    validate_detections(detections)
    with open_database(database_path) as connection:
        connection.execute(
            "DELETE FROM evento_scr_tool WHERE id_esecuzione_tool = ?",
            (execution_id,),
        )
        connection.executemany(
            """
            INSERT INTO evento_scr_tool (
                id_esecuzione_tool, numero_evento, peak_sample,
                amplitude_us, dati_originali_json
            ) VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    execution_id,
                    number,
                    peak,
                    amplitude,
                    json.dumps(
                        {"peak_time_s": peak_time},
                        sort_keys=True,
                        separators=(",", ":"),
                    ),
                )
                for number, peak, peak_time, amplitude in detections
            ],
        )
        connection.execute(
            """
            UPDATE esecuzione_tool
            SET data_fine = ?, tempo_esecuzione_ms = ?, stato = 'COMPLETATA',
                percorso_output = ?, messaggio_errore = NULL
            WHERE id_esecuzione_tool = ?
            """,
            (
                utc_now(),
                elapsed_ms,
                stored_output_path(result_path),
                execution_id,
            ),
        )


def refresh_completed_timing(
    database_path: Path,
    execution_id: int,
    started_at: str,
    elapsed_ms: float,
    result_path: Path,
    detections: list[Detection],
) -> None:
    """Aggiorna solo il tempo se gli eventi della nuova analisi coincidono."""

    validate_detections(detections)
    if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
        raise ValueError("Tempo di elaborazione non valido.")

    with open_database(database_path) as connection:
        stored = connection.execute(
            """
            SELECT numero_evento, peak_sample, amplitude_us
            FROM evento_scr_tool
            WHERE id_esecuzione_tool = ?
            ORDER BY numero_evento
            """,
            (execution_id,),
        ).fetchall()
        measured = [
            (number, peak, amplitude) for number, peak, _, amplitude in detections
        ]
        if stored != measured:
            raise ValueError(
                "I picchi o le ampiezze Ledalab sono cambiati; "
                "il tempo esistente e la valutazione sono stati conservati."
            )

        updated = connection.execute(
            """
            UPDATE esecuzione_tool
            SET data_inizio = ?, data_fine = ?, tempo_esecuzione_ms = ?,
                percorso_output = ?
            WHERE id_esecuzione_tool = ? AND stato = 'COMPLETATA'
            """,
            (
                started_at,
                utc_now(),
                elapsed_ms,
                stored_output_path(result_path),
                execution_id,
            ),
        )
        if updated.rowcount != 1:
            raise RuntimeError("L'esecuzione completata non e' piu' disponibile.")


def fail_execution(
    database_path: Path,
    execution_id: int,
    error: Exception,
) -> None:
    message = f"{type(error).__name__}: {error}".strip()
    with open_database(database_path) as connection:
        connection.execute(
            "DELETE FROM evento_scr_tool WHERE id_esecuzione_tool = ?",
            (execution_id,),
        )
        connection.execute(
            """
            UPDATE esecuzione_tool
            SET data_fine = ?, tempo_esecuzione_ms = NULL, stato = 'FALLITA',
                messaggio_errore = ?
            WHERE id_esecuzione_tool = ?
            """,
            (utc_now(), message, execution_id),
        )


def load_signal_metadata(
    database_path: Path,
    signal_id: int,
) -> tuple[tuple | None, list[GroundTruthEvent]]:
    """Restituisce metadati ed eventi GT senza lasciare la connessione aperta."""

    with open_database(database_path, read_only=True) as connection:
        signal_row = connection.execute(
            """
            SELECT
                ce.codice_scenario,
                ce.frequenza_campionamento_hz,
                s.numero_campioni,
                s.percorso_file,
                g.id_generazione
            FROM segnale_eda AS s
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            WHERE s.id_segnale = ? AND g.stato = 'COMPLETATA'
            """,
            (signal_id,),
        ).fetchone()
        ground_truth_rows = connection.execute(
            """
            SELECT numero_evento, peak_sample_gt, amplitude_gt_us
            FROM evento_scr_gt
            WHERE id_segnale = ?
            ORDER BY numero_evento
            """,
            (signal_id,),
        ).fetchall()
    return signal_row, ground_truth_rows


# Generazioni e registrazione dei segnali sintetici.
@dataclass(frozen=True, slots=True)
class GenerationParameters:
    generation_id: int
    scenario_code: str
    seed: int
    duration_s: float
    fs: float
    lambda_scr_s: float
    lambda_art_s: float | None
    snr_target_db: float | None


def create_missing_generations(database_path: Path) -> list[int]:
    """Crea righe IN_CORSO con seed casuali, conservando quelli gia' assegnati."""

    created_ids: list[int] = []
    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        configurations = connection.execute(
            "SELECT id_config_edart, numero_segnali_previsti "
            "FROM configurazione_edart ORDER BY id_config_edart"
        ).fetchall()
        if not configurations:
            raise RuntimeError("Nessuna configurazione: eseguire insert_scenario.py.")

        used_seeds = {int(row[0]) for row in connection.execute("SELECT seed FROM generazione")}
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for configuration_id, planned in configurations:
            existing_indices = {
                int(row[0])
                for row in connection.execute(
                    "SELECT indice_generazione FROM generazione WHERE id_config_edart = ?",
                    (configuration_id,),
                )
            }
            for index in range(1, int(planned) + 1):
                if index in existing_indices:
                    continue
                # NumPy/EDArt accetta seed da 0 a 2**32 - 1. L'estrazione
                # non dipende dallo stato casuale usato per generare i segnali.
                seed = secrets.randbits(32)
                while seed in used_seeds:
                    seed = secrets.randbits(32)
                used_seeds.add(seed)
                cursor = connection.execute(
                    """
                    INSERT INTO generazione (
                        id_config_edart, indice_generazione, seed, data_generazione, stato
                    ) VALUES (?, ?, ?, ?, 'IN_CORSO')
                    """,
                    (configuration_id, index, seed, now),
                )
                created_ids.append(int(cursor.lastrowid))
    return created_ids


def pending_generation_ids(database_path: Path) -> list[int]:
    with open_database(database_path, read_only=True) as connection:
        return [int(row[0]) for row in connection.execute("""
                SELECT g.id_generazione
                FROM generazione AS g
                LEFT JOIN segnale_eda AS s ON s.id_generazione = g.id_generazione
                WHERE g.stato = 'IN_CORSO' AND s.id_segnale IS NULL
                ORDER BY g.id_generazione
                """)]


def read_generation_parameters(
    database_path: Path, generation_id: int
) -> GenerationParameters:
    with open_database(database_path, read_only=True) as connection:
        row = connection.execute(
            """
            SELECT g.id_generazione, c.codice_scenario, g.seed, g.stato,
                   c.durata_s, c.frequenza_campionamento_hz,
                   c.lambda_scr_s, c.lambda_art_s, c.snr_target_db
            FROM generazione AS g
            JOIN configurazione_edart AS c USING (id_config_edart)
            WHERE g.id_generazione = ?
            """,
            (generation_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Generazione {generation_id} non trovata.")
        if row[3] != "IN_CORSO":
            raise ValueError(f"Generazione {generation_id} in stato {row[3]!r}.")
        return GenerationParameters(
            generation_id=int(row[0]),
            scenario_code=str(row[1]),
            seed=int(row[2]),
            duration_s=float(row[4]),
            fs=float(row[5]),
            lambda_scr_s=float(row[6]),
            lambda_art_s=None if row[7] is None else float(row[7]),
            snr_target_db=None if row[8] is None else float(row[8]),
        )


def mark_generation_failed(
    database_path: Path, generation_id: int, error: Exception
) -> None:
    with open_database(database_path) as connection:
        connection.execute(
            """
            UPDATE generazione
            SET stato = 'FALLITA', snr_effettivo_db = NULL,
                numero_scr_effettivo = NULL, numero_artefatti_effettivo = NULL,
                messaggio_errore = ?
            WHERE id_generazione = ? AND stato = 'IN_CORSO'
            """,
            (f"{type(error).__name__}: {error}", generation_id),
        )


def save_generated_signal(
    database_path: Path,
    generation_id: int,
    expected_samples: int,
    npz_path: str,
    image_path: str,
    events: list[tuple[int, int, int, int, float]],
    effective_snr: float | None,
    artifact_count: int,
) -> int:
    """Salva metadati, eventi GT e stato della generazione in una transazione."""

    with open_database(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO segnale_eda (
                id_generazione, numero_campioni, formato_dati,
                percorso_file, percorso_immagine
            ) VALUES (?, ?, 'NPZ_COMPRESSO', ?, ?)
            """,
            (generation_id, expected_samples, npz_path, image_path),
        )
        signal_id = int(cursor.lastrowid)
        connection.executemany(
            """
            INSERT INTO evento_scr_gt (
                id_segnale, numero_evento, driver_sample, onset_sample_gt,
                peak_sample_gt, amplitude_gt_us
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [(signal_id, *event) for event in events],
        )
        updated = connection.execute(
            """
            UPDATE generazione
            SET snr_effettivo_db = ?, numero_scr_effettivo = ?,
                numero_artefatti_effettivo = ?, stato = 'COMPLETATA',
                messaggio_errore = NULL
            WHERE id_generazione = ? AND stato = 'IN_CORSO'
            """,
            (effective_snr, len(events), artifact_count, generation_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError(
                f"Impossibile completare la generazione {generation_id}."
            )

    return signal_id


# Inserimento idempotente delle configurazioni.
def _equal(stored: Any, requested: Any) -> bool:
    if stored is None or requested is None:
        return stored is requested
    if isinstance(requested, float):
        return math.isclose(float(stored), requested, rel_tol=1e-12, abs_tol=1e-12)
    return stored == requested


def save_scenarios(
    database_path: Path, scenarios: list[dict[str, Any]]
) -> tuple[int, int]:
    if not scenarios:
        raise ValueError("Definire almeno uno scenario in SCENARIOS.")
    database_path = database_path.resolve()

    columns = (
        "numero_segnali_previsti",
        "durata_s",
        "frequenza_campionamento_hz",
        "codice_scenario",
        "descrizione",
        "lambda_scr_s",
        "snr_target_db",
        "lambda_art_s",
    )
    created = 0
    existing_count = 0
    with open_database(database_path) as connection:
        for scenario in scenarios:
            row = connection.execute(
                f"SELECT {', '.join(columns)} FROM configurazione_edart "
                "WHERE codice_scenario = ?",
                (scenario["codice_scenario"],),
            ).fetchone()
            requested = tuple(scenario[column] for column in columns)
            if row is not None:
                if not all(_equal(old, new) for old, new in zip(row, requested)):
                    raise ValueError(
                        f"Lo scenario {scenario['codice_scenario']} esiste con valori diversi. "
                        "Per modificarlo, usare un nuovo database con --database."
                    )
                existing_count += 1
                continue
            placeholders = ", ".join("?" for _ in columns)
            connection.execute(
                f"INSERT INTO configurazione_edart ({', '.join(columns)}) "
                f"VALUES ({placeholders})",
                requested,
            )
            created += 1

    return created, existing_count


TOOL_CONFIGURATION_COLUMNS = (
    "nome_configurazione",
    "versione_tool",
    "algoritmo",
    "frequenza_campionamento_hz",
    "campo_picco",
    "campo_ampiezza",
    "parametri_json",
    "ambiente_json",
    "note",
)


def save_tool_configurations(
    database_path: Path,
    configurations: list[tuple[str, str, tuple[Any, ...]]],
) -> tuple[int, int]:
    """Inserisce le configurazioni senza duplicarle o sovrascriverle."""

    database_path = database_path.resolve()

    created = 0
    existing = 0

    with open_database(database_path) as connection:
        tool_ids = {
            code: tool_id
            for tool_id, code in connection.execute(
                "SELECT id_tool, codice_tool FROM tool_eda"
            )
        }

        for tool_code, configuration_name, requested in configurations:
            if tool_code not in tool_ids:
                raise RuntimeError(f"Tool non registrato: {tool_code}.")

            tool_id = tool_ids[tool_code]
            stored = connection.execute(
                f"SELECT {', '.join(TOOL_CONFIGURATION_COLUMNS)} "
                "FROM configurazione_tool "
                "WHERE id_tool = ? AND nome_configurazione = ?",
                (tool_id, configuration_name),
            ).fetchone()

            if stored is not None:
                if stored != requested:
                    raise ValueError(
                        f"La configurazione {configuration_name} "
                        "esiste con valori diversi."
                    )
                existing += 1
                continue

            columns = ("id_tool",) + TOOL_CONFIGURATION_COLUMNS
            placeholders = ", ".join("?" for _ in columns)
            connection.execute(
                f"INSERT INTO configurazione_tool ({', '.join(columns)}) "
                f"VALUES ({placeholders})",
                (tool_id,) + requested,
            )
            created += 1

    return created, existing


def save_evaluation_configuration(
    database_path: Path,
    name: str,
    tolerance: float,
    strategy: str,
    note: str,
) -> tuple[int, bool]:
    """Inserisce la configurazione Liu-Haralick; restituisce ID e stato creato."""

    database_path = database_path.resolve()

    with open_database(database_path) as connection:
        stored = connection.execute(
            """
            SELECT id_config_valutazione, tolleranza_picco_s,
                   strategia_matching, note
            FROM configurazione_valutazione
            WHERE nome = ?
            """,
            (name,),
        ).fetchone()

        if stored is not None:
            configuration_id, stored_tolerance, stored_strategy, stored_note = stored
            is_same = (
                math.isclose(
                    float(stored_tolerance),
                    tolerance,
                    rel_tol=0.0,
                    abs_tol=1e-12,
                )
                and stored_strategy == strategy
                and stored_note == note
            )
            if not is_same:
                raise ValueError(
                    f"La configurazione {name} esiste " "con valori diversi."
                )
            return int(configuration_id), False

        configuration_id = connection.execute(
            """
            INSERT INTO configurazione_valutazione (
                nome, tolleranza_picco_s, strategia_matching, note
            ) VALUES (?, ?, ?, ?)
            """,
            (
                name,
                tolerance,
                strategy,
                note,
            ),
        ).lastrowid

    return int(configuration_id), True


# Letture per esportazioni e grafici.
EVALUATION_VIEWS = ("vista_confronto_eventi", "vista_metriche_valutazione")


def load_execution_times(database_path: Path) -> list[DatabaseRow]:
    """Una riga per esecuzione, anche senza matching o non completata."""
    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute("""
            SELECT e.id_esecuzione_tool, e.id_segnale, ce.codice_scenario,
                   t.nome AS nome_tool, ct.id_config_tool,
                   ct.nome_configurazione, ct.versione_tool, ct.algoritmo,
                   ct.frequenza_campionamento_hz, e.numero_ripetizione,
                   e.tempo_esecuzione_ms, e.stato, e.data_inizio, e.data_fine,
                   e.percorso_output, e.messaggio_errore
            FROM esecuzione_tool AS e
            JOIN configurazione_tool AS ct USING (id_config_tool)
            JOIN tool_eda AS t USING (id_tool)
            JOIN segnale_eda AS s USING (id_segnale)
            JOIN generazione AS g USING (id_generazione)
            JOIN configurazione_edart AS ce USING (id_config_edart)
            ORDER BY ct.id_config_tool, e.id_segnale, e.numero_ripetizione
            """).fetchall()


def load_evaluation_views(database_path: Path) -> dict[str, tuple[tuple[str, ...], list[tuple]]]:
    """Esporta tutte le colonne delle due viste da uno stesso snapshot."""
    with open_database(database_path, read_only=True) as connection:
        result = {}
        for name in EVALUATION_VIEWS:
            cursor = connection.execute(f"SELECT * FROM {name} ORDER BY 1, 2, 3, 4, 5, 6")
            result[name] = (tuple(column[0] for column in cursor.description), cursor.fetchall())
    return result


def load_report_evaluation(database_path: Path, evaluation_name: str | None = None) -> DatabaseRow:
    """Seleziona una valutazione salvata; con piu' configurazioni il nome serve."""
    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("""
            SELECT DISTINCT c.id_config_valutazione, c.nome, c.tolleranza_picco_s
            FROM configurazione_valutazione AS c
            JOIN valutazione_esecuzione AS v USING (id_config_valutazione)
            WHERE (? IS NULL OR c.nome = ?)
            ORDER BY c.id_config_valutazione
            """, (evaluation_name, evaluation_name)).fetchall()
    if len(rows) != 1:
        raise ValueError(
            "Serve una sola valutazione salvata: indicare --evaluation-name. "
            "Configurazioni trovate: " + ", ".join(row["nome"] for row in rows)
        )
    return rows[0]


EXPORT_QUERY = """
SELECT
    m.id_valutazione,
    m.id_segnale,
    m.id_config_valutazione,
    t.nome AS nome_tool,
    ct.id_config_tool,
    ct.frequenza_campionamento_hz,
    e.tempo_esecuzione_ms,
    ce.codice_scenario,
    g.snr_effettivo_db,
    g.numero_scr_effettivo,
    g.numero_artefatti_effettivo,
    m.numero_eventi_gt,
    m.numero_eventi_tool,
    m.veri_positivi,
    m.falsi_positivi,
    m.falsi_negativi,
    m.precisione,
    m.richiamo AS recall,
    m.f1_score,
    m.mae_picco_s,
    m.rmse_picco_s,
    m.bias_picco_s,
    m.mae_ampiezza_us,
    m.rmse_ampiezza_us,
    m.bias_ampiezza_us
FROM vista_metriche_valutazione AS m
JOIN esecuzione_tool AS e
    ON e.id_esecuzione_tool = m.id_esecuzione_tool
JOIN configurazione_tool AS ct
    ON ct.id_config_tool = e.id_config_tool
JOIN tool_eda AS t
    ON t.id_tool = ct.id_tool
JOIN segnale_eda AS s
    ON s.id_segnale = m.id_segnale
JOIN generazione AS g
    ON g.id_generazione = s.id_generazione
JOIN configurazione_edart AS ce
    ON ce.id_config_edart = g.id_config_edart
ORDER BY t.nome, ce.codice_scenario, g.indice_generazione, m.id_valutazione
"""


def load_evaluations(database_path: Path) -> list[DatabaseRow]:
    """Legge le valutazioni richieste e chiude la connessione."""

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(EXPORT_QUERY).fetchall()
    return rows


COUNT_QUERY = """
SELECT
    m.id_config_tool,
    m.id_config_valutazione,
    m.id_segnale,
    g.id_config_edart,
    t.nome AS nome_tool,
    ct.algoritmo,
    m.numero_eventi_gt,
    m.numero_eventi_tool
FROM vista_metriche_valutazione AS m
JOIN segnale_eda AS s
    ON s.id_segnale = m.id_segnale
JOIN generazione AS g
    ON g.id_generazione = s.id_generazione
JOIN configurazione_tool AS ct ON ct.id_config_tool = m.id_config_tool
JOIN tool_eda AS t ON t.id_tool = ct.id_tool
JOIN configurazione_valutazione AS cv
    ON cv.id_config_valutazione = m.id_config_valutazione
WHERE cv.nome = ?
ORDER BY m.id_config_tool, m.id_segnale
"""


def load_event_counts(database_path: Path, evaluation_name: str) -> list[DatabaseRow]:
    """Legge le valutazioni richieste e chiude la connessione."""

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(COUNT_QUERY, (evaluation_name,)).fetchall()
    return rows


MATCHED_EVENT_PAIRS_QUERY = """
SELECT
    m.id_valutazione, v.id_config_valutazione, e.id_config_tool, e.id_segnale,
    g.id_config_edart, ce.codice_scenario, ce.descrizione AS descrizione_scenario,
    t.nome AS nome_tool, ct.algoritmo, e.numero_ripetizione,
    ce.frequenza_campionamento_hz, cv.tolleranza_picco_s,
    a.id_abbinamento, gt.id_evento_gt, et.id_evento_tool,
    m.numero_evento_gt, m.numero_evento_tool,
    m.peak_sample_gt, m.peak_sample_tool,
    m.amplitude_gt_us, m.amplitude_tool_us,
    m.errore_picco_s, m.errore_ampiezza_us
FROM vista_confronto_eventi AS m
JOIN valutazione_esecuzione AS v USING (id_valutazione)
JOIN esecuzione_tool AS e USING (id_esecuzione_tool)
JOIN configurazione_tool AS ct USING (id_config_tool)
JOIN tool_eda AS t USING (id_tool)
JOIN configurazione_valutazione AS cv USING (id_config_valutazione)
JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
JOIN generazione AS g USING (id_generazione)
JOIN configurazione_edart AS ce USING (id_config_edart)
JOIN evento_scr_gt AS gt
    ON gt.id_segnale = e.id_segnale AND gt.numero_evento = m.numero_evento_gt
JOIN evento_scr_tool AS et
    ON et.id_esecuzione_tool = e.id_esecuzione_tool
    AND et.numero_evento = m.numero_evento_tool
JOIN abbinamento_evento AS a
    ON a.id_valutazione = v.id_valutazione
    AND a.id_evento_gt = gt.id_evento_gt AND a.id_evento_tool = et.id_evento_tool
WHERE cv.nome = ? AND e.stato = 'COMPLETATA'
ORDER BY e.id_config_tool, g.id_config_edart, e.id_segnale,
         e.numero_ripetizione, m.numero_evento_gt
"""


def load_matched_event_pairs(
    database_path: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
) -> list[DatabaseRow]:
    """Legge una riga per match salvato, con picchi, ampiezze e scenario.

    I valori delle ampiezze restano nativi; i campi NULL restano None.
    Non media gli eventi e non modifica il matching o il database.
    """

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            MATCHED_EVENT_PAIRS_QUERY,
            (evaluation_name,),
        ).fetchall()


MEAN_MATCHED_AMPLITUDE_QUERY = """
SELECT
    v.id_valutazione,
    e.id_config_tool,
    v.id_config_valutazione,
    e.id_segnale,
    g.id_config_edart,
    t.nome AS nome_tool,
    ct.algoritmo,
    COUNT(a.id_abbinamento) AS numero_coppie_scr,
    AVG(gt.amplitude_gt_us) AS ampiezza_gt_media_us,
    AVG(et.amplitude_us) AS ampiezza_tool_media_us
FROM valutazione_esecuzione AS v
JOIN esecuzione_tool AS e USING (id_esecuzione_tool)
JOIN configurazione_tool AS ct USING (id_config_tool)
JOIN tool_eda AS t USING (id_tool)
JOIN configurazione_valutazione AS cv USING (id_config_valutazione)
JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
JOIN generazione AS g USING (id_generazione)
LEFT JOIN abbinamento_evento AS a USING (id_valutazione)
LEFT JOIN evento_scr_gt AS gt USING (id_evento_gt)
LEFT JOIN evento_scr_tool AS et USING (id_evento_tool)
WHERE cv.nome = ? AND e.stato = 'COMPLETATA'
GROUP BY v.id_valutazione
ORDER BY e.id_config_tool, e.id_segnale, e.numero_ripetizione
"""


def load_mean_matched_amplitudes(
    database_path: Path,
    evaluation_name: str,
) -> list[DatabaseRow]:
    """Legge le ampiezze medie delle stesse SCR abbinate, per segnale e tool.

    Le valutazioni senza match hanno numero_coppie_scr = 0 e medie NULL.
    """

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            MEAN_MATCHED_AMPLITUDE_QUERY,
            (evaluation_name,),
        ).fetchall()


CONFIGURATION_QUERY = """
SELECT
    ct.id_config_tool,
    t.nome AS nome_tool,
    ct.algoritmo,
    ct.nome_configurazione,
    ct.versione_tool
FROM configurazione_tool AS ct
JOIN tool_eda AS t ON t.id_tool = ct.id_tool
ORDER BY t.nome, ct.id_config_tool
"""


SCENARIO_QUERY = """
SELECT id_config_edart, codice_scenario, descrizione
FROM configurazione_edart
ORDER BY id_config_edart
"""


METRICS_QUERY = """
SELECT
    m.id_config_tool,
    ce.id_config_edart,
    m.f1_score,
    m.precisione AS ppv
FROM vista_metriche_valutazione AS m
JOIN segnale_eda AS s ON s.id_segnale = m.id_segnale
JOIN generazione AS g ON g.id_generazione = s.id_generazione
JOIN configurazione_edart AS ce ON ce.id_config_edart = g.id_config_edart
WHERE m.id_config_valutazione = ?
ORDER BY m.id_config_tool, ce.id_config_edart, m.id_valutazione
"""


def load_performance_metrics(
    database_path: Path,
    evaluation_name: str,
) -> tuple[list[DatabaseRow], list[DatabaseRow], list[DatabaseRow]]:
    """Legge configurazioni, scenari e metriche da un unico snapshot."""

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row

        evaluation = connection.execute(
            """
            SELECT id_config_valutazione
            FROM configurazione_valutazione
            WHERE nome = ?
            """,
            (evaluation_name,),
        ).fetchone()
        if evaluation is None:
            raise ValueError(
                f"Configurazione di valutazione non trovata: {evaluation_name}"
            )

        configurations = connection.execute(CONFIGURATION_QUERY).fetchall()
        scenarios = connection.execute(SCENARIO_QUERY).fetchall()
        metric_rows = connection.execute(
            METRICS_QUERY, (evaluation["id_config_valutazione"],)
        ).fetchall()
    return configurations, scenarios, metric_rows


@dataclass(frozen=True)
class PeakEvent:
    event_id: int
    event_number: int
    peak_sample: int


@dataclass(frozen=True)
class SavedMatching:
    evaluation_id: int
    signal_id: int
    tool_configuration_id: int
    tool_code: str
    tool_name: str
    algorithm: str
    repetition: int
    tolerance_seconds: float
    ground_truth: tuple[PeakEvent, ...]
    detections: tuple[PeakEvent, ...]
    pairs: tuple[tuple[int, int], ...]
    evaluation_configuration_id: int
    scenario_id: int
    sampling_rate_hz: float


def load_saved_matchings(
    database_path: Path,
    evaluation_name: str = DEFAULT_EVALUATION_NAME,
    signal_id: int | None = None,
    tool_configuration_id: int | None = None,
) -> list[SavedMatching]:
    """Legge eventi e coppie per valutazione, senza ricalcolare il matching."""

    database_path = database_path.resolve()

    with open_database(database_path, read_only=True) as connection:
        evaluations = connection.execute(
            """
            SELECT v.id_valutazione, e.id_segnale, e.id_config_tool,
                   t.codice_tool, t.nome, ct.algoritmo, e.numero_ripetizione,
                   cv.tolleranza_picco_s, e.id_esecuzione_tool,
                   cv.id_config_valutazione, g.id_config_edart,
                   ce.frequenza_campionamento_hz
            FROM valutazione_esecuzione AS v
            JOIN esecuzione_tool AS e USING (id_esecuzione_tool)
            JOIN configurazione_tool AS ct USING (id_config_tool)
            JOIN tool_eda AS t USING (id_tool)
            JOIN configurazione_valutazione AS cv USING (id_config_valutazione)
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce USING (id_config_edart)
            WHERE cv.nome = ? AND e.stato = 'COMPLETATA'
              AND (? IS NULL OR e.id_segnale = ?)
              AND (? IS NULL OR e.id_config_tool = ?)
            ORDER BY e.id_segnale, e.id_config_tool, e.numero_ripetizione
            """,
            (
                evaluation_name,
                signal_id,
                signal_id,
                tool_configuration_id,
                tool_configuration_id,
            ),
        ).fetchall()
        if not evaluations:
            raise ValueError(
                f"Nessuna valutazione salvata per {evaluation_name} "
                "con i filtri richiesti. Eseguire prima il matching."
            )

        matchings = []
        for row in evaluations:
            gt_rows = connection.execute(
                """
                SELECT id_evento_gt, numero_evento, peak_sample_gt
                FROM evento_scr_gt WHERE id_segnale = ?
                ORDER BY numero_evento
                """,
                (row[1],),
            ).fetchall()
            tool_rows = connection.execute(
                """
                SELECT id_evento_tool, numero_evento, peak_sample
                FROM evento_scr_tool WHERE id_esecuzione_tool = ?
                ORDER BY numero_evento
                """,
                (row[8],),
            ).fetchall()
            pairs = connection.execute(
                """
                SELECT id_evento_gt, id_evento_tool
                FROM abbinamento_evento WHERE id_valutazione = ?
                ORDER BY id_evento_gt, id_evento_tool
                """,
                (row[0],),
            ).fetchall()
            matchings.append(
                SavedMatching(
                    evaluation_id=int(row[0]),
                    signal_id=int(row[1]),
                    tool_configuration_id=int(row[2]),
                    tool_code=str(row[3]),
                    tool_name=str(row[4]),
                    algorithm=str(row[5]),
                    repetition=int(row[6]),
                    tolerance_seconds=float(row[7]),
                    ground_truth=tuple(
                        PeakEvent(*map(int, event)) for event in gt_rows
                    ),
                    detections=tuple(
                        PeakEvent(*map(int, event)) for event in tool_rows
                    ),
                    pairs=tuple((int(gt), int(tool)) for gt, tool in pairs),
                    evaluation_configuration_id=int(row[9]),
                    scenario_id=int(row[10]),
                    sampling_rate_hz=float(row[11]),
                )
            )
    return matchings


# Salvataggio atomico delle valutazioni e dei loro abbinamenti.
def recalculate_evaluations(
    database_path: Path,
    configuration_name: str,
    expected_strategy: str,
    evaluate_events: Callable[
        [list[tuple[int, int]], list[tuple[int, int]], float, float],
        list[tuple[int, int]],
    ],
) -> int:
    """Sostituisce atomicamente tutte le valutazioni delle esecuzioni completate.

    Il chiamante calcola le coppie dagli eventi; SQL e ciclo di vita della
    transazione restano qui. Un errore anche nell'ultima valutazione annulla
    tutte le scritture precedenti. Il calcolo non deve avviare altri accessi DB.
    """

    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        configuration = connection.execute(
            """
            SELECT id_config_valutazione, tolleranza_picco_s,
                   strategia_matching
            FROM configurazione_valutazione
            WHERE nome = ?
            """,
            (configuration_name,),
        ).fetchone()
        if configuration is None:
            raise RuntimeError(
                f"Configurazione di valutazione non trovata: {configuration_name}"
            )

        configuration_id = int(configuration[0])
        tolerance_seconds = float(configuration[1])
        strategy = str(configuration[2])
        if strategy != expected_strategy:
            raise ValueError(f"Strategia di matching non supportata: {strategy}")

        executions = connection.execute("""
            SELECT e.id_esecuzione_tool, e.id_segnale,
                   ce.frequenza_campionamento_hz
            FROM esecuzione_tool AS e
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            JOIN configurazione_tool AS ct
                ON ct.id_config_tool = e.id_config_tool
            JOIN tool_eda AS t ON t.id_tool = ct.id_tool
            WHERE e.stato = 'COMPLETATA'
            ORDER BY t.codice_tool, e.id_segnale, e.numero_ripetizione
            """).fetchall()
        if not executions:
            raise RuntimeError("Nessuna esecuzione tool completata da valutare.")

        for execution_id, signal_id, sampling_rate_hz in executions:
            ground_truth = connection.execute(
                """
                SELECT id_evento_gt, peak_sample_gt
                FROM evento_scr_gt
                WHERE id_segnale = ?
                ORDER BY numero_evento
                """,
                (signal_id,),
            ).fetchall()
            detections = connection.execute(
                """
                SELECT id_evento_tool, peak_sample
                FROM evento_scr_tool
                WHERE id_esecuzione_tool = ?
                ORDER BY numero_evento
                """,
                (execution_id,),
            ).fetchall()

            pairs = evaluate_events(
                ground_truth,
                detections,
                tolerance_seconds,
                float(sampling_rate_hz),
            )

            evaluation = connection.execute(
                """
                SELECT id_valutazione
                FROM valutazione_esecuzione
                WHERE id_esecuzione_tool = ? AND id_config_valutazione = ?
                """,
                (execution_id, configuration_id),
            ).fetchone()
            if evaluation is None:
                evaluation_id = connection.execute(
                    """
                    INSERT INTO valutazione_esecuzione (
                        id_esecuzione_tool, id_config_valutazione
                    ) VALUES (?, ?)
                    """,
                    (execution_id, configuration_id),
                ).lastrowid
            else:
                evaluation_id = int(evaluation[0])
                connection.execute(
                    "DELETE FROM abbinamento_evento WHERE id_valutazione = ?",
                    (evaluation_id,),
                )
                connection.execute(
                    """
                    UPDATE valutazione_esecuzione
                    SET data_valutazione = CURRENT_TIMESTAMP
                    WHERE id_valutazione = ?
                    """,
                    (evaluation_id,),
                )

            connection.executemany(
                """
                INSERT INTO abbinamento_evento (
                    id_valutazione, id_evento_gt, id_evento_tool
                ) VALUES (?, ?, ?)
                """,
                [(evaluation_id, gt_id, tool_id) for gt_id, tool_id in pairs],
            )
    return len(executions)


def load_dataset_characteristics(
    database_path: Path,
) -> tuple[list[DatabaseRow], list[DatabaseRow]]:
    """Legge segnali completati e SCR GT nello stesso snapshot, inclusi gli zeri."""

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Il database contiene violazioni delle chiavi esterne.")
        signals = connection.execute("""
            SELECT s.id_segnale, s.numero_campioni, g.id_generazione,
                   g.numero_scr_effettivo, c.id_config_edart, c.codice_scenario,
                   c.descrizione, c.durata_s, c.frequenza_campionamento_hz,
                   g.seed, g.indice_generazione, g.numero_artefatti_effettivo,
                   c.lambda_scr_s, c.lambda_art_s, c.snr_target_db,
                   g.snr_effettivo_db, g.stato,
                   COUNT(e.id_evento_gt) AS numero_picchi_gt
            FROM segnale_eda AS s
            JOIN generazione AS g USING (id_generazione)
            JOIN configurazione_edart AS c USING (id_config_edart)
            LEFT JOIN evento_scr_gt AS e USING (id_segnale)
            WHERE g.stato = 'COMPLETATA'
            GROUP BY s.id_segnale
            ORDER BY c.id_config_edart, s.id_segnale
            """).fetchall()
        events = connection.execute("""
            SELECT e.id_evento_gt, e.id_segnale, e.numero_evento,
                   e.peak_sample_gt, e.amplitude_gt_us,
                   e.driver_sample, e.onset_sample_gt
            FROM evento_scr_gt AS e
            JOIN segnale_eda AS s USING (id_segnale)
            JOIN generazione AS g USING (id_generazione)
            WHERE g.stato = 'COMPLETATA'
            ORDER BY e.id_segnale, e.numero_evento
            """).fetchall()
    return signals, events


# Snapshot per i validatori; i controlli numerici restano nei rispettivi script.
def load_dataset_validation_data(database_path: Path) -> dict[str, Any]:
    """Preleva lo snapshot del dataset; il validatore controlla poi NPZ e PNG."""

    with open_database(database_path, read_only=True) as connection:
        return {
            "configurations": connection.execute("""
                SELECT id_config_edart, codice_scenario, numero_segnali_previsti,
                       frequenza_campionamento_hz, snr_target_db, lambda_art_s
                FROM configurazione_edart ORDER BY id_config_edart
                """).fetchall(),
            "generations": connection.execute("""
                SELECT g.id_generazione, g.id_config_edart, g.indice_generazione,
                       g.stato, g.snr_effettivo_db, g.numero_scr_effettivo,
                       g.numero_artefatti_effettivo, s.id_segnale,
                       s.numero_campioni, s.percorso_file, s.percorso_immagine
                FROM generazione AS g
                LEFT JOIN segnale_eda AS s USING (id_generazione)
                ORDER BY g.id_generazione
                """).fetchall(),
            "foreign_key_violations": connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall(),
            "events": connection.execute(
                "SELECT id_segnale, driver_sample, peak_sample_gt FROM evento_scr_gt "
                "ORDER BY id_segnale, numero_evento"
            ).fetchall(),
        }


REQUIRED_TOOL_TABLES = {
    "tool_eda",
    "configurazione_tool",
    "esecuzione_tool",
    "evento_scr_tool",
    "configurazione_valutazione",
    "valutazione_esecuzione",
    "abbinamento_evento",
}


REQUIRED_TOOL_VIEWS = {"vista_confronto_eventi", "vista_metriche_valutazione"}


def load_tool_validation_data(database_path: Path) -> dict[str, Any]:
    """Legge schema, eventi e metriche per i controlli dei tool, senza scrivere."""

    with open_database(database_path, read_only=True) as connection:
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
        if not REQUIRED_TOOL_TABLES <= {row[0] for row in tables}:
            raise ValueError("Schema dei tool incompleto.")
        views = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'view'"
        ).fetchall()
        if not REQUIRED_TOOL_VIEWS <= {row[0] for row in views}:
            raise ValueError("Viste di valutazione mancanti.")
        foreign_key_violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
        tool_codes = connection.execute("SELECT codice_tool FROM tool_eda").fetchall()
        event_columns = connection.execute(
            "PRAGMA table_info(evento_scr_tool)"
        ).fetchall()
        configurations = connection.execute("""
            SELECT id_config_tool, parametri_json, ambiente_json
            FROM configurazione_tool
            """).fetchall()
        events = connection.execute("""
            SELECT et.id_esecuzione_tool, et.numero_evento, et.peak_sample,
                   s.numero_campioni
            FROM evento_scr_tool AS et
            JOIN esecuzione_tool AS e
                ON e.id_esecuzione_tool = et.id_esecuzione_tool
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            ORDER BY et.id_esecuzione_tool, et.numero_evento
            """).fetchall()
        incoherent_matches = connection.execute("""
            SELECT a.id_abbinamento
            FROM abbinamento_evento AS a
            JOIN valutazione_esecuzione AS v
                ON v.id_valutazione = a.id_valutazione
            JOIN configurazione_valutazione AS cv
                ON cv.id_config_valutazione = v.id_config_valutazione
            JOIN esecuzione_tool AS e
                ON e.id_esecuzione_tool = v.id_esecuzione_tool
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            JOIN evento_scr_tool AS et
                ON et.id_evento_tool = a.id_evento_tool
            JOIN evento_scr_gt AS gt ON gt.id_evento_gt = a.id_evento_gt
            WHERE et.id_esecuzione_tool <> e.id_esecuzione_tool
               OR gt.id_segnale <> e.id_segnale
               OR ABS(et.peak_sample - gt.peak_sample_gt)
                    / ce.frequenza_campionamento_hz > cv.tolleranza_picco_s
            """).fetchall()
        metrics = connection.execute("""
            SELECT id_valutazione, numero_eventi_gt, numero_eventi_tool,
                   veri_positivi, falsi_positivi, falsi_negativi,
                   precisione, richiamo, f1_score
            FROM vista_metriche_valutazione
            """).fetchall()
        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in REQUIRED_TOOL_TABLES
        }
    return {
        "foreign_key_violations": foreign_key_violations,
        "tool_codes": tool_codes,
        "event_columns": event_columns,
        "configurations": configurations,
        "events": events,
        "incoherent_matches": incoherent_matches,
        "metrics": metrics,
        "counts": counts,
    }
