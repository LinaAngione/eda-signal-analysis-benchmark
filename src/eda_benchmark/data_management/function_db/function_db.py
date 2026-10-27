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
    PROJECT_ROOT / "data" / "generated" / "prototype" / "eda_dataset_en.sqlite3"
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
        if connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' "
            "AND name = 'configurazione_edart'"
        ).fetchone():
            raise ValueError(
                "Database con schema italiano: usare la copia inglese "
                f"{database_path.with_stem(database_path.stem + '_en').name}, "
                "oppure crearla con data_management/migrate_database_to_english.py "
                "--database <percorso_originale>. Il database originale non e' stato modificato."
            )
        with connection:
            if read_only:
                connection.execute("BEGIN")
            yield connection
    finally:
        connection.close()


# Configurazioni ed esecuzioni dei tool.
@dataclass(frozen=True)
class ToolConfiguration:
    tool_configuration_id: int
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
            SELECT c.tool_configuration_id, t.tool_code, t.name,
                   c.configuration_name, c.tool_version, c.algorithm,
                   c.sampling_rate_hz, c.parameters_json
            FROM tool_configuration AS c
            JOIN eda_tool AS t ON t.tool_id = c.tool_id
            WHERE t.tool_code IN ({placeholders})
            ORDER BY t.tool_code, c.tool_configuration_id
            """,
            requested_tool_codes,
        ).fetchall()

    configurations = [
        ToolConfiguration(
            tool_configuration_id=int(row[0]),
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
                SELECT s.signal_id
                FROM eda_signal AS s
                JOIN generation AS g ON g.generation_id = s.generation_id
                WHERE s.signal_id = ? AND g.status = 'COMPLETED'
                """,
                (signal_id,),
            ).fetchall()
        else:
            rows = connection.execute("""
                SELECT s.signal_id
                FROM eda_signal AS s
                JOIN generation AS g ON g.generation_id = s.generation_id
                WHERE g.status = 'COMPLETED'
                ORDER BY s.signal_id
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
            SELECT s.signal_id, ce.sampling_rate_hz
            FROM eda_signal AS s
            JOIN generation AS g ON g.generation_id = s.generation_id
            JOIN edart_configuration AS ce
                ON ce.edart_configuration_id = g.edart_configuration_id
            WHERE s.signal_id IN ({placeholders})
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
            SELECT execution_id FROM tool_execution
            WHERE signal_id = ? AND tool_configuration_id = ?
              AND repetition_number = 1 AND status = 'COMPLETED'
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
            SELECT execution_id, status
            FROM tool_execution
            WHERE signal_id = ? AND tool_configuration_id = ?
              AND repetition_number = 1
            """,
            (signal_id, configuration_id),
        ).fetchone()

        if existing is not None and existing[1] == "COMPLETED":
            return int(existing[0]), False

        started_at = utc_now()
        stored_output = stored_output_path(output_path)
        if existing is None:
            execution_id = connection.execute(
                """
                INSERT INTO tool_execution (
                    signal_id, tool_configuration_id, repetition_number,
                    started_at, status, output_path
                ) VALUES (?, ?, 1, ?, 'IN_PROGRESS', ?)
                """,
                (signal_id, configuration_id, started_at, stored_output),
            ).lastrowid
            return int(execution_id), True

        execution_id = int(existing[0])
        connection.execute(
            "DELETE FROM detected_scr_event WHERE execution_id = ?",
            (execution_id,),
        )
        connection.execute(
            """
            UPDATE tool_execution
            SET started_at = ?, finished_at = NULL, execution_time_ms = NULL,
                status = 'IN_PROGRESS', output_path = ?, error_message = NULL
            WHERE execution_id = ?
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
            "DELETE FROM detected_scr_event WHERE execution_id = ?",
            (execution_id,),
        )
        connection.executemany(
            """
            INSERT INTO detected_scr_event (
                execution_id, event_number, peak_sample,
                amplitude_us, original_data_json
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
            UPDATE tool_execution
            SET finished_at = ?, execution_time_ms = ?, status = 'COMPLETED',
                output_path = ?, error_message = NULL
            WHERE execution_id = ?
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
            SELECT event_number, peak_sample, amplitude_us
            FROM detected_scr_event
            WHERE execution_id = ?
            ORDER BY event_number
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
            UPDATE tool_execution
            SET started_at = ?, finished_at = ?, execution_time_ms = ?,
                output_path = ?
            WHERE execution_id = ? AND status = 'COMPLETED'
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
            "DELETE FROM detected_scr_event WHERE execution_id = ?",
            (execution_id,),
        )
        connection.execute(
            """
            UPDATE tool_execution
            SET finished_at = ?, execution_time_ms = NULL, status = 'FAILED',
                error_message = ?
            WHERE execution_id = ?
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
                ce.scenario_code,
                ce.sampling_rate_hz,
                s.sample_count,
                s.file_path,
                g.generation_id
            FROM eda_signal AS s
            JOIN generation AS g ON g.generation_id = s.generation_id
            JOIN edart_configuration AS ce
                ON ce.edart_configuration_id = g.edart_configuration_id
            WHERE s.signal_id = ? AND g.status = 'COMPLETED'
            """,
            (signal_id,),
        ).fetchone()
        ground_truth_rows = connection.execute(
            """
            SELECT event_number, peak_sample_gt, amplitude_gt_us
            FROM ground_truth_scr_event
            WHERE signal_id = ?
            ORDER BY event_number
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
    target_snr_db: float | None


def create_missing_generations(database_path: Path) -> list[int]:
    """Crea righe IN_PROGRESS con seed casuali, conservando quelli gia' assegnati."""

    created_ids: list[int] = []
    with open_database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        configurations = connection.execute(
            "SELECT edart_configuration_id, planned_signal_count "
            "FROM edart_configuration ORDER BY edart_configuration_id"
        ).fetchall()
        if not configurations:
            raise RuntimeError("Nessuna configurazione: eseguire insert_scenario.py.")

        used_seeds = {int(row[0]) for row in connection.execute("SELECT seed FROM generation")}
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for configuration_id, planned in configurations:
            existing_indices = {
                int(row[0])
                for row in connection.execute(
                    "SELECT generation_index FROM generation WHERE edart_configuration_id = ?",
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
                    INSERT INTO generation (
                        edart_configuration_id, generation_index, seed, generated_at, status
                    ) VALUES (?, ?, ?, ?, 'IN_PROGRESS')
                    """,
                    (configuration_id, index, seed, now),
                )
                created_ids.append(int(cursor.lastrowid))
    return created_ids


def pending_generation_ids(database_path: Path) -> list[int]:
    with open_database(database_path, read_only=True) as connection:
        return [int(row[0]) for row in connection.execute("""
                SELECT g.generation_id
                FROM generation AS g
                LEFT JOIN eda_signal AS s ON s.generation_id = g.generation_id
                WHERE g.status = 'IN_PROGRESS' AND s.signal_id IS NULL
                ORDER BY g.generation_id
                """)]


def read_generation_parameters(
    database_path: Path, generation_id: int
) -> GenerationParameters:
    with open_database(database_path, read_only=True) as connection:
        row = connection.execute(
            """
            SELECT g.generation_id, c.scenario_code, g.seed, g.status,
                   c.duration_s, c.sampling_rate_hz,
                   c.lambda_scr_s, c.lambda_art_s, c.target_snr_db
            FROM generation AS g
            JOIN edart_configuration AS c USING (edart_configuration_id)
            WHERE g.generation_id = ?
            """,
            (generation_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Generazione {generation_id} non trovata.")
        if row[3] != "IN_PROGRESS":
            raise ValueError(f"Generazione {generation_id} in status {row[3]!r}.")
        return GenerationParameters(
            generation_id=int(row[0]),
            scenario_code=str(row[1]),
            seed=int(row[2]),
            duration_s=float(row[4]),
            fs=float(row[5]),
            lambda_scr_s=float(row[6]),
            lambda_art_s=None if row[7] is None else float(row[7]),
            target_snr_db=None if row[8] is None else float(row[8]),
        )


def mark_generation_failed(
    database_path: Path, generation_id: int, error: Exception
) -> None:
    with open_database(database_path) as connection:
        connection.execute(
            """
            UPDATE generation
            SET status = 'FAILED', effective_snr_db = NULL,
                actual_scr_count = NULL, actual_artifact_count = NULL,
                error_message = ?
            WHERE generation_id = ? AND status = 'IN_PROGRESS'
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
            INSERT INTO eda_signal (
                generation_id, sample_count, data_format,
                file_path, image_path
            ) VALUES (?, ?, 'NPZ_COMPRESSED', ?, ?)
            """,
            (generation_id, expected_samples, npz_path, image_path),
        )
        signal_id = int(cursor.lastrowid)
        connection.executemany(
            """
            INSERT INTO ground_truth_scr_event (
                signal_id, event_number, driver_sample, onset_sample_gt,
                peak_sample_gt, amplitude_gt_us
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            [(signal_id, *event) for event in events],
        )
        updated = connection.execute(
            """
            UPDATE generation
            SET effective_snr_db = ?, actual_scr_count = ?,
                actual_artifact_count = ?, status = 'COMPLETED',
                error_message = NULL
            WHERE generation_id = ? AND status = 'IN_PROGRESS'
            """,
            (effective_snr, len(events), artifact_count, generation_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError(
                f"Impossibile completare la generation {generation_id}."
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
        "planned_signal_count",
        "duration_s",
        "sampling_rate_hz",
        "scenario_code",
        "description",
        "lambda_scr_s",
        "target_snr_db",
        "lambda_art_s",
    )
    created = 0
    existing_count = 0
    with open_database(database_path) as connection:
        for scenario in scenarios:
            row = connection.execute(
                f"SELECT {', '.join(columns)} FROM edart_configuration "
                "WHERE scenario_code = ?",
                (scenario["scenario_code"],),
            ).fetchone()
            requested = tuple(scenario[column] for column in columns)
            if row is not None:
                if not all(_equal(old, new) for old, new in zip(row, requested)):
                    raise ValueError(
                        f"Lo scenario {scenario['scenario_code']} esiste con valori diversi. "
                        "Per modificarlo, usare un nuovo database con --database."
                    )
                existing_count += 1
                continue
            placeholders = ", ".join("?" for _ in columns)
            connection.execute(
                f"INSERT INTO edart_configuration ({', '.join(columns)}) "
                f"VALUES ({placeholders})",
                requested,
            )
            created += 1

    return created, existing_count


TOOL_CONFIGURATION_COLUMNS = (
    "configuration_name",
    "tool_version",
    "algorithm",
    "sampling_rate_hz",
    "peak_field",
    "amplitude_field",
    "parameters_json",
    "environment_json",
    "notes",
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
                "SELECT tool_id, tool_code FROM eda_tool"
            )
        }

        for tool_code, configuration_name, requested in configurations:
            if tool_code not in tool_ids:
                raise RuntimeError(f"Tool non registrato: {tool_code}.")

            tool_id = tool_ids[tool_code]
            stored = connection.execute(
                f"SELECT {', '.join(TOOL_CONFIGURATION_COLUMNS)} "
                "FROM tool_configuration "
                "WHERE tool_id = ? AND configuration_name = ?",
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

            columns = ("tool_id",) + TOOL_CONFIGURATION_COLUMNS
            placeholders = ", ".join("?" for _ in columns)
            connection.execute(
                f"INSERT INTO tool_configuration ({', '.join(columns)}) "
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
    notes: str,
) -> tuple[int, bool]:
    """Inserisce la configurazione Liu-Haralick; restituisce ID e status creato."""

    database_path = database_path.resolve()

    with open_database(database_path) as connection:
        stored = connection.execute(
            """
            SELECT evaluation_configuration_id, peak_tolerance_s,
                   matching_strategy, notes
            FROM evaluation_configuration
            WHERE name = ?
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
                and stored_note == notes
            )
            if not is_same:
                raise ValueError(
                    f"La configurazione {name} esiste " "con valori diversi."
                )
            return int(configuration_id), False

        configuration_id = connection.execute(
            """
            INSERT INTO evaluation_configuration (
                name, peak_tolerance_s, matching_strategy, notes
            ) VALUES (?, ?, ?, ?)
            """,
            (
                name,
                tolerance,
                strategy,
                notes,
            ),
        ).lastrowid

    return int(configuration_id), True


# Letture per esportazioni e grafici.
EVALUATION_VIEWS = ("event_comparison_view", "evaluation_metrics_view")


def load_execution_times(database_path: Path) -> list[DatabaseRow]:
    """Una riga per esecuzione, anche senza matching o non completata."""
    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute("""
            SELECT e.execution_id, e.signal_id, ce.scenario_code,
                   t.name AS tool_name, ct.tool_configuration_id,
                   ct.configuration_name, ct.tool_version, ct.algorithm,
                   ct.sampling_rate_hz, e.repetition_number,
                   e.execution_time_ms, e.status, e.started_at, e.finished_at,
                   e.output_path, e.error_message
            FROM tool_execution AS e
            JOIN tool_configuration AS ct USING (tool_configuration_id)
            JOIN eda_tool AS t USING (tool_id)
            JOIN eda_signal AS s USING (signal_id)
            JOIN generation AS g USING (generation_id)
            JOIN edart_configuration AS ce USING (edart_configuration_id)
            ORDER BY ct.tool_configuration_id, e.signal_id, e.repetition_number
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
            SELECT DISTINCT c.evaluation_configuration_id, c.name, c.peak_tolerance_s
            FROM evaluation_configuration AS c
            JOIN execution_evaluation AS v USING (evaluation_configuration_id)
            WHERE (? IS NULL OR c.name = ?)
            ORDER BY c.evaluation_configuration_id
            """, (evaluation_name, evaluation_name)).fetchall()
    if len(rows) != 1:
        raise ValueError(
            "Serve una sola valutazione salvata: indicare --evaluation-name. "
            "Configurazioni trovate: " + ", ".join(row["name"] for row in rows)
        )
    return rows[0]


EXPORT_QUERY = """
SELECT
    m.evaluation_id,
    m.signal_id,
    m.evaluation_configuration_id,
    t.name AS tool_name,
    ct.tool_configuration_id,
    ct.sampling_rate_hz,
    e.execution_time_ms,
    ce.scenario_code,
    g.effective_snr_db,
    g.actual_scr_count,
    g.actual_artifact_count,
    m.ground_truth_event_count,
    m.detected_event_count,
    m.true_positives,
    m.false_positives,
    m.false_negatives,
    m.precision,
    m.recall AS recall,
    m.f1_score,
    m.peak_mae_s,
    m.peak_rmse_s,
    m.peak_bias_s,
    m.amplitude_mae_us,
    m.amplitude_rmse_us,
    m.amplitude_bias_us
FROM evaluation_metrics_view AS m
JOIN tool_execution AS e
    ON e.execution_id = m.execution_id
JOIN tool_configuration AS ct
    ON ct.tool_configuration_id = e.tool_configuration_id
JOIN eda_tool AS t
    ON t.tool_id = ct.tool_id
JOIN eda_signal AS s
    ON s.signal_id = m.signal_id
JOIN generation AS g
    ON g.generation_id = s.generation_id
JOIN edart_configuration AS ce
    ON ce.edart_configuration_id = g.edart_configuration_id
ORDER BY t.name, ce.scenario_code, g.generation_index, m.evaluation_id
"""


def load_evaluations(database_path: Path) -> list[DatabaseRow]:
    """Legge le valutazioni richieste e chiude la connessione."""

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(EXPORT_QUERY).fetchall()
    return rows


COUNT_QUERY = """
SELECT
    m.tool_configuration_id,
    m.evaluation_configuration_id,
    m.signal_id,
    g.edart_configuration_id,
    t.name AS tool_name,
    ct.algorithm,
    m.ground_truth_event_count,
    m.detected_event_count
FROM evaluation_metrics_view AS m
JOIN eda_signal AS s
    ON s.signal_id = m.signal_id
JOIN generation AS g
    ON g.generation_id = s.generation_id
JOIN tool_configuration AS ct ON ct.tool_configuration_id = m.tool_configuration_id
JOIN eda_tool AS t ON t.tool_id = ct.tool_id
JOIN evaluation_configuration AS cv
    ON cv.evaluation_configuration_id = m.evaluation_configuration_id
WHERE cv.name = ?
ORDER BY m.tool_configuration_id, m.signal_id
"""


def load_event_counts(database_path: Path, evaluation_name: str) -> list[DatabaseRow]:
    """Legge le valutazioni richieste e chiude la connessione."""

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(COUNT_QUERY, (evaluation_name,)).fetchall()
    return rows


MATCHED_EVENT_PAIRS_QUERY = """
SELECT
    m.evaluation_id, v.evaluation_configuration_id, e.tool_configuration_id, e.signal_id,
    g.edart_configuration_id, ce.scenario_code, ce.description AS scenario_description,
    t.name AS tool_name, ct.algorithm, e.repetition_number,
    ce.sampling_rate_hz, cv.peak_tolerance_s,
    a.match_id, gt.ground_truth_event_id, et.detected_event_id,
    m.ground_truth_event_number, m.detected_event_number,
    m.peak_sample_gt, m.peak_sample_tool,
    m.amplitude_gt_us, m.amplitude_tool_us,
    m.peak_error_s, m.amplitude_error_us
FROM event_comparison_view AS m
JOIN execution_evaluation AS v USING (evaluation_id)
JOIN tool_execution AS e USING (execution_id)
JOIN tool_configuration AS ct USING (tool_configuration_id)
JOIN eda_tool AS t USING (tool_id)
JOIN evaluation_configuration AS cv USING (evaluation_configuration_id)
JOIN eda_signal AS s ON s.signal_id = e.signal_id
JOIN generation AS g USING (generation_id)
JOIN edart_configuration AS ce USING (edart_configuration_id)
JOIN ground_truth_scr_event AS gt
    ON gt.signal_id = e.signal_id AND gt.event_number = m.ground_truth_event_number
JOIN detected_scr_event AS et
    ON et.execution_id = e.execution_id
    AND et.event_number = m.detected_event_number
JOIN event_match AS a
    ON a.evaluation_id = v.evaluation_id
    AND a.ground_truth_event_id = gt.ground_truth_event_id AND a.detected_event_id = et.detected_event_id
WHERE cv.name = ? AND e.status = 'COMPLETED'
ORDER BY e.tool_configuration_id, g.edart_configuration_id, e.signal_id,
         e.repetition_number, m.ground_truth_event_number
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
    v.evaluation_id,
    e.tool_configuration_id,
    v.evaluation_configuration_id,
    e.signal_id,
    g.edart_configuration_id,
    t.name AS tool_name,
    ct.algorithm,
    COUNT(a.match_id) AS matched_scr_count,
    AVG(gt.amplitude_gt_us) AS mean_gt_amplitude_us,
    AVG(et.amplitude_us) AS mean_tool_amplitude_us
FROM execution_evaluation AS v
JOIN tool_execution AS e USING (execution_id)
JOIN tool_configuration AS ct USING (tool_configuration_id)
JOIN eda_tool AS t USING (tool_id)
JOIN evaluation_configuration AS cv USING (evaluation_configuration_id)
JOIN eda_signal AS s ON s.signal_id = e.signal_id
JOIN generation AS g USING (generation_id)
LEFT JOIN event_match AS a USING (evaluation_id)
LEFT JOIN ground_truth_scr_event AS gt USING (ground_truth_event_id)
LEFT JOIN detected_scr_event AS et USING (detected_event_id)
WHERE cv.name = ? AND e.status = 'COMPLETED'
GROUP BY v.evaluation_id
ORDER BY e.tool_configuration_id, e.signal_id, e.repetition_number
"""


def load_mean_matched_amplitudes(
    database_path: Path,
    evaluation_name: str,
) -> list[DatabaseRow]:
    """Legge le ampiezze medie delle stesse SCR abbinate, per segnale e tool.

    Le valutazioni senza match hanno matched_scr_count = 0 e medie NULL.
    """

    with open_database(database_path, read_only=True) as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute(
            MEAN_MATCHED_AMPLITUDE_QUERY,
            (evaluation_name,),
        ).fetchall()


CONFIGURATION_QUERY = """
SELECT
    ct.tool_configuration_id,
    t.name AS tool_name,
    ct.algorithm,
    ct.configuration_name,
    ct.tool_version
FROM tool_configuration AS ct
JOIN eda_tool AS t ON t.tool_id = ct.tool_id
ORDER BY t.name, ct.tool_configuration_id
"""


SCENARIO_QUERY = """
SELECT edart_configuration_id, scenario_code, description
FROM edart_configuration
ORDER BY edart_configuration_id
"""


METRICS_QUERY = """
SELECT
    m.tool_configuration_id,
    ce.edart_configuration_id,
    m.f1_score,
    m.precision AS ppv
FROM evaluation_metrics_view AS m
JOIN eda_signal AS s ON s.signal_id = m.signal_id
JOIN generation AS g ON g.generation_id = s.generation_id
JOIN edart_configuration AS ce ON ce.edart_configuration_id = g.edart_configuration_id
WHERE m.evaluation_configuration_id = ?
ORDER BY m.tool_configuration_id, ce.edart_configuration_id, m.evaluation_id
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
            SELECT evaluation_configuration_id
            FROM evaluation_configuration
            WHERE name = ?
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
            METRICS_QUERY, (evaluation["evaluation_configuration_id"],)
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
            SELECT v.evaluation_id, e.signal_id, e.tool_configuration_id,
                   t.tool_code, t.name, ct.algorithm, e.repetition_number,
                   cv.peak_tolerance_s, e.execution_id,
                   cv.evaluation_configuration_id, g.edart_configuration_id,
                   ce.sampling_rate_hz
            FROM execution_evaluation AS v
            JOIN tool_execution AS e USING (execution_id)
            JOIN tool_configuration AS ct USING (tool_configuration_id)
            JOIN eda_tool AS t USING (tool_id)
            JOIN evaluation_configuration AS cv USING (evaluation_configuration_id)
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            JOIN generation AS g ON g.generation_id = s.generation_id
            JOIN edart_configuration AS ce USING (edart_configuration_id)
            WHERE cv.name = ? AND e.status = 'COMPLETED'
              AND (? IS NULL OR e.signal_id = ?)
              AND (? IS NULL OR e.tool_configuration_id = ?)
            ORDER BY e.signal_id, e.tool_configuration_id, e.repetition_number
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
                SELECT ground_truth_event_id, event_number, peak_sample_gt
                FROM ground_truth_scr_event WHERE signal_id = ?
                ORDER BY event_number
                """,
                (row[1],),
            ).fetchall()
            tool_rows = connection.execute(
                """
                SELECT detected_event_id, event_number, peak_sample
                FROM detected_scr_event WHERE execution_id = ?
                ORDER BY event_number
                """,
                (row[8],),
            ).fetchall()
            pairs = connection.execute(
                """
                SELECT ground_truth_event_id, detected_event_id
                FROM event_match WHERE evaluation_id = ?
                ORDER BY ground_truth_event_id, detected_event_id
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
            SELECT evaluation_configuration_id, peak_tolerance_s,
                   matching_strategy
            FROM evaluation_configuration
            WHERE name = ?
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
            SELECT e.execution_id, e.signal_id,
                   ce.sampling_rate_hz
            FROM tool_execution AS e
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            JOIN generation AS g ON g.generation_id = s.generation_id
            JOIN edart_configuration AS ce
                ON ce.edart_configuration_id = g.edart_configuration_id
            JOIN tool_configuration AS ct
                ON ct.tool_configuration_id = e.tool_configuration_id
            JOIN eda_tool AS t ON t.tool_id = ct.tool_id
            WHERE e.status = 'COMPLETED'
            ORDER BY t.tool_code, e.signal_id, e.repetition_number
            """).fetchall()
        if not executions:
            raise RuntimeError("Nessuna esecuzione tool completata da valutare.")

        for execution_id, signal_id, sampling_rate_hz in executions:
            ground_truth = connection.execute(
                """
                SELECT ground_truth_event_id, peak_sample_gt
                FROM ground_truth_scr_event
                WHERE signal_id = ?
                ORDER BY event_number
                """,
                (signal_id,),
            ).fetchall()
            detections = connection.execute(
                """
                SELECT detected_event_id, peak_sample
                FROM detected_scr_event
                WHERE execution_id = ?
                ORDER BY event_number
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
                SELECT evaluation_id
                FROM execution_evaluation
                WHERE execution_id = ? AND evaluation_configuration_id = ?
                """,
                (execution_id, configuration_id),
            ).fetchone()
            if evaluation is None:
                evaluation_id = connection.execute(
                    """
                    INSERT INTO execution_evaluation (
                        execution_id, evaluation_configuration_id
                    ) VALUES (?, ?)
                    """,
                    (execution_id, configuration_id),
                ).lastrowid
            else:
                evaluation_id = int(evaluation[0])
                connection.execute(
                    "DELETE FROM event_match WHERE evaluation_id = ?",
                    (evaluation_id,),
                )
                connection.execute(
                    """
                    UPDATE execution_evaluation
                    SET evaluated_at = CURRENT_TIMESTAMP
                    WHERE evaluation_id = ?
                    """,
                    (evaluation_id,),
                )

            connection.executemany(
                """
                INSERT INTO event_match (
                    evaluation_id, ground_truth_event_id, detected_event_id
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
            SELECT s.signal_id, s.sample_count, g.generation_id,
                   g.actual_scr_count, c.edart_configuration_id, c.scenario_code,
                   c.description, c.duration_s, c.sampling_rate_hz,
                   g.seed, g.generation_index, g.actual_artifact_count,
                   c.lambda_scr_s, c.lambda_art_s, c.target_snr_db,
                   g.effective_snr_db, g.status,
                   COUNT(e.ground_truth_event_id) AS ground_truth_peak_count
            FROM eda_signal AS s
            JOIN generation AS g USING (generation_id)
            JOIN edart_configuration AS c USING (edart_configuration_id)
            LEFT JOIN ground_truth_scr_event AS e USING (signal_id)
            WHERE g.status = 'COMPLETED'
            GROUP BY s.signal_id
            ORDER BY c.edart_configuration_id, s.signal_id
            """).fetchall()
        events = connection.execute("""
            SELECT e.ground_truth_event_id, e.signal_id, e.event_number,
                   e.peak_sample_gt, e.amplitude_gt_us,
                   e.driver_sample, e.onset_sample_gt
            FROM ground_truth_scr_event AS e
            JOIN eda_signal AS s USING (signal_id)
            JOIN generation AS g USING (generation_id)
            WHERE g.status = 'COMPLETED'
            ORDER BY e.signal_id, e.event_number
            """).fetchall()
    return signals, events


# Snapshot per i validatori; i controlli numerici restano nei rispettivi script.
def load_dataset_validation_data(database_path: Path) -> dict[str, Any]:
    """Preleva lo snapshot del dataset; il validatore controlla poi NPZ e PNG."""

    with open_database(database_path, read_only=True) as connection:
        return {
            "configurations": connection.execute("""
                SELECT edart_configuration_id, scenario_code, planned_signal_count,
                       sampling_rate_hz, target_snr_db, lambda_art_s
                FROM edart_configuration ORDER BY edart_configuration_id
                """).fetchall(),
            "generations": connection.execute("""
                SELECT g.generation_id, g.edart_configuration_id, g.generation_index,
                       g.status, g.effective_snr_db, g.actual_scr_count,
                       g.actual_artifact_count, s.signal_id,
                       s.sample_count, s.file_path, s.image_path
                FROM generation AS g
                LEFT JOIN eda_signal AS s USING (generation_id)
                ORDER BY g.generation_id
                """).fetchall(),
            "foreign_key_violations": connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall(),
            "events": connection.execute(
                "SELECT signal_id, driver_sample, peak_sample_gt FROM ground_truth_scr_event "
                "ORDER BY signal_id, event_number"
            ).fetchall(),
        }


REQUIRED_TOOL_TABLES = {
    "eda_tool",
    "tool_configuration",
    "tool_execution",
    "detected_scr_event",
    "evaluation_configuration",
    "execution_evaluation",
    "event_match",
}


REQUIRED_TOOL_VIEWS = {"event_comparison_view", "evaluation_metrics_view"}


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
        tool_codes = connection.execute("SELECT tool_code FROM eda_tool").fetchall()
        event_columns = connection.execute(
            "PRAGMA table_info(detected_scr_event)"
        ).fetchall()
        configurations = connection.execute("""
            SELECT tool_configuration_id, parameters_json, environment_json
            FROM tool_configuration
            """).fetchall()
        events = connection.execute("""
            SELECT et.execution_id, et.event_number, et.peak_sample,
                   s.sample_count
            FROM detected_scr_event AS et
            JOIN tool_execution AS e
                ON e.execution_id = et.execution_id
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            ORDER BY et.execution_id, et.event_number
            """).fetchall()
        incoherent_matches = connection.execute("""
            SELECT a.match_id
            FROM event_match AS a
            JOIN execution_evaluation AS v
                ON v.evaluation_id = a.evaluation_id
            JOIN evaluation_configuration AS cv
                ON cv.evaluation_configuration_id = v.evaluation_configuration_id
            JOIN tool_execution AS e
                ON e.execution_id = v.execution_id
            JOIN eda_signal AS s ON s.signal_id = e.signal_id
            JOIN generation AS g ON g.generation_id = s.generation_id
            JOIN edart_configuration AS ce
                ON ce.edart_configuration_id = g.edart_configuration_id
            JOIN detected_scr_event AS et
                ON et.detected_event_id = a.detected_event_id
            JOIN ground_truth_scr_event AS gt ON gt.ground_truth_event_id = a.ground_truth_event_id
            WHERE et.execution_id <> e.execution_id
               OR gt.signal_id <> e.signal_id
               OR ABS(et.peak_sample - gt.peak_sample_gt)
                    / ce.sampling_rate_hz > cv.peak_tolerance_s
            """).fetchall()
        metrics = connection.execute("""
            SELECT evaluation_id, ground_truth_event_count, detected_event_count,
                   true_positives, false_positives, false_negatives,
                   precision, recall, f1_score
            FROM evaluation_metrics_view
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
