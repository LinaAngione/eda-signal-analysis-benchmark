"""Configurazioni e registrazione delle esecuzioni condivise dai runner EDA."""

from __future__ import annotations

import json
import math
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from eda_benchmark.database.common import PROJECT_ROOT, connect
from eda_benchmark.pipelines.common import Detection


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


@dataclass(frozen=True)
class ExecutionSummary:
    completed: int = 0
    skipped: int = 0
    failed: int = 0

    def add(self, outcome: str) -> "ExecutionSummary":
        return ExecutionSummary(
            completed=self.completed + (outcome == "completed"),
            skipped=self.skipped + (outcome == "skipped"),
            failed=self.failed + (outcome == "failed"),
        )


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def load_configurations(
    database_path: Path,
    requested_tool_codes: tuple[str, ...],
) -> list[ToolConfiguration]:
    placeholders = ", ".join("?" for _ in requested_tool_codes)
    with closing(connect(database_path)) as connection:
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
    with closing(connect(database_path)) as connection:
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
            rows = connection.execute(
                """
                SELECT s.id_segnale
                FROM segnale_eda AS s
                JOIN generazione AS g ON g.id_generazione = s.id_generazione
                WHERE g.stato = 'COMPLETATA'
                ORDER BY s.id_segnale
                """
            ).fetchall()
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
    with closing(connect(database_path)) as connection:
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
    with closing(connect(database_path)) as connection:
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

    with closing(connect(database_path)) as connection, connection:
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
    with closing(connect(database_path)) as connection, connection:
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

    with closing(connect(database_path)) as connection, connection:
        stored = connection.execute(
            """
            SELECT numero_evento, peak_sample, amplitude_us
            FROM evento_scr_tool
            WHERE id_esecuzione_tool = ?
            ORDER BY numero_evento
            """,
            (execution_id,),
        ).fetchall()
        measured = [(number, peak, amplitude) for number, peak, _, amplitude in detections]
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
            (started_at, utc_now(), elapsed_ms,
             stored_output_path(result_path), execution_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError("L'esecuzione completata non e' piu' disponibile.")


def fail_execution(
    database_path: Path,
    execution_id: int,
    error: Exception,
) -> None:
    message = f"{type(error).__name__}: {error}".strip()
    with closing(connect(database_path)) as connection, connection:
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
