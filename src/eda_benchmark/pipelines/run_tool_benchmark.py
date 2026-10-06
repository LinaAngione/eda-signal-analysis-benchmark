"""Esegue le configurazioni dei tool su tutti i segnali e salva i risultati."""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4


SRC_DIRECTORY = Path(__file__).resolve().parents[2]
PIPELINES_DIRECTORY = Path(__file__).resolve().parent

# Quando questo file viene avviato direttamente, Python aggiunge la cartella
# ``pipelines`` a sys.path. La sottocartella locale ``neurokit2`` finirebbe
# quindi per nascondere il pacchetto NeuroKit2 installato nell'ambiente.
sys.path = [
    entry
    for entry in sys.path
    if Path(entry or ".").resolve() != PIPELINES_DIRECTORY
]
if str(SRC_DIRECTORY) in sys.path:
    sys.path.remove(str(SRC_DIRECTORY))
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.database.main.init_tool_database import connect  # noqa: E402
from eda_benchmark.pipelines.common import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    Detection,
    PROJECT_ROOT,
)
from eda_benchmark.pipelines.ledalab.run_single_signal import (  # noqa: E402
    DEFAULT_LEDALAB_DIRECTORY,
    run_single_signal as run_ledalab_single_signal,
)
from eda_benchmark.pipelines.neurokit2.run_single_signal import (  # noqa: E402
    run_single_signal as run_neurokit2_single_signal,
)


DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "results" / "tool_outputs"
SUPPORTED_TOOL_CODES = ("LEDALAB", "NEUROKIT2")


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


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _load_configurations(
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


def _load_signal_ids(database_path: Path, signal_id: int | None) -> list[int]:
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


def _validate_sampling_rates(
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


def _completed_execution_id(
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


def _stored_output_path(result_path: Path) -> str:
    resolved = result_path.resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def _begin_execution(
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

        started_at = _utc_now()
        stored_output = _stored_output_path(output_path)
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


def _validate_detections(detections: list[Detection]) -> None:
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


def _complete_execution(
    database_path: Path,
    execution_id: int,
    elapsed_ms: float,
    result_path: Path,
    detections: list[Detection],
) -> None:
    _validate_detections(detections)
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
                _utc_now(),
                elapsed_ms,
                _stored_output_path(result_path),
                execution_id,
            ),
        )


def _refresh_completed_timing(
    database_path: Path,
    execution_id: int,
    started_at: str,
    elapsed_ms: float,
    result_path: Path,
    detections: list[Detection],
) -> None:
    """Aggiorna solo il tempo se gli eventi della nuova analisi coincidono."""

    _validate_detections(detections)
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
            (started_at, _utc_now(), elapsed_ms,
             _stored_output_path(result_path), execution_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError("L'esecuzione completata non e' piu' disponibile.")


def _fail_execution(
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
            (_utc_now(), message, execution_id),
        )


def _read_result(result_path: Path) -> tuple[list[Detection], str, float]:
    result = json.loads(result_path.read_text(encoding="utf-8"))
    detections = [
        (
            int(event["event_number"]),
            int(event["peak_sample"]),
            float(event["peak_time_s"]),
            float(event["amplitude_us"]),
        )
        for event in result["detections"]
    ]
    return (
        detections,
        str(result["tool"]["version"]),
        float(result["tool"]["execution_time_ms"]),
    )


def _run_neurokit2(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    configuration: ToolConfiguration,
    _: Path,
    __: str,
) -> tuple[Path, list[Detection], str, float]:
    parameters = configuration.parameters
    cleaning = parameters["cleaning"]
    phasic = parameters["phasic"]
    peaks = parameters["peaks"]
    result_path = run_neurokit2_single_signal(
        database_path=database_path,
        signal_id=signal_id,
        output_directory=output_directory,
        amplitude_min_relative=float(peaks["amplitude_min_relative"]),
        cleaning_method=str(cleaning["method"]),
        phasic_method=str(phasic["method"]),
        phasic_cutoff_hz=float(phasic["cutoff_hz"]),
        peaks_method=str(peaks["method"]),
    )
    detections, version_found, elapsed_ms = _read_result(result_path)
    return result_path, detections, version_found, elapsed_ms


def _run_ledalab(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    configuration: ToolConfiguration,
    ledalab_directory: Path,
    matlab_executable: str,
) -> tuple[Path, list[Detection], str, float]:
    parameters = configuration.parameters
    algorithm = configuration.algorithm.upper()
    expected_analysis_method = {"TTP": "none", "CDA": "CDA"}
    if algorithm not in expected_analysis_method:
        raise ValueError(f"Algoritmo Ledalab non supportato: {algorithm}.")
    if parameters["analysis_method"] != expected_analysis_method[algorithm]:
        raise ValueError(
            f"Metodo di analisi incoerente per Ledalab {algorithm}: "
            f"{parameters['analysis_method']}."
        )
    result_path = run_ledalab_single_signal(
        database_path=database_path,
        signal_id=signal_id,
        output_directory=output_directory,
        ledalab_directory=ledalab_directory,
        matlab_executable=matlab_executable,
        amplitude_min_us=float(parameters["amplitude_min_us"]),
        algorithm=algorithm,
        optimize_initial_values=int(parameters.get("optimize_initial_values", 2)),
    )
    detections, version_found, elapsed_ms = _read_result(result_path)
    return result_path, detections, version_found, elapsed_ms


TOOL_RUNNERS: dict[
    str,
    Callable[
        [Path, int, Path, ToolConfiguration, Path, str],
        tuple[Path, list[Detection], str, float],
    ],
] = {
    "LEDALAB": _run_ledalab,
    "NEUROKIT2": _run_neurokit2,
}


def run_benchmark(
    database_path: Path,
    tool_codes: tuple[str, ...],
    output_root: Path,
    ledalab_directory: Path = DEFAULT_LEDALAB_DIRECTORY,
    matlab_executable: str = "matlab",
    signal_id: int | None = None,
    refresh_ledalab_timing: bool = False,
) -> ExecutionSummary:
    """Esegue tutte le configurazioni richieste sui segnali completati."""

    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

    configurations = _load_configurations(database_path, tool_codes)
    signal_ids = _load_signal_ids(database_path, signal_id)
    _validate_sampling_rates(database_path, configurations, signal_ids)
    total = len(configurations) * len(signal_ids)
    progress = 0
    summary = ExecutionSummary()

    for configuration in configurations:
        if configuration.tool_code not in TOOL_RUNNERS:
            raise RuntimeError(f"Tool non supportato: {configuration.tool_code}")
        runner = TOOL_RUNNERS[configuration.tool_code]

        for current_signal_id in signal_ids:
            progress += 1
            base_output_directory = (
                output_root
                / configuration.tool_code.lower()
                / "database"
                / configuration.configuration_name
                / f"signal_{current_signal_id:04d}"
            )
            completed_id = (
                _completed_execution_id(
                    database_path, current_signal_id, configuration.id_config_tool
                )
                if refresh_ledalab_timing and configuration.tool_code == "LEDALAB"
                else None
            )
            if completed_id is not None:
                output_directory = (
                    base_output_directory / "timing_refresh" / uuid4().hex
                )
                started_at = _utc_now()
                try:
                    result_path, detections, version_found, elapsed_ms = runner(
                        database_path,
                        current_signal_id,
                        output_directory,
                        configuration,
                        ledalab_directory,
                        matlab_executable,
                    )
                    if version_found != configuration.tool_version:
                        raise RuntimeError(
                            f"Versione attesa {configuration.tool_version}, "
                            f"trovata {version_found}."
                        )
                    _refresh_completed_timing(
                        database_path, completed_id, started_at,
                        elapsed_ms, result_path, detections,
                    )
                except Exception as error:
                    summary = summary.add("failed")
                    print(
                        f"[{progress}/{total}] LEDALAB segnale "
                        f"{current_signal_id}: tempo non aggiornato - {error}",
                        flush=True,
                    )
                    continue
                summary = summary.add("completed")
                print(
                    f"[{progress}/{total}] LEDALAB segnale "
                    f"{current_signal_id}: tempo aggiornato a {elapsed_ms:.1f} ms.",
                    flush=True,
                )
                continue

            output_directory = base_output_directory
            execution_id, should_run = _begin_execution(
                database_path,
                current_signal_id,
                configuration.id_config_tool,
                output_directory / "result.json",
            )
            if not should_run:
                summary = summary.add("skipped")
                print(
                    f"[{progress}/{total}] {configuration.tool_code} "
                    f"segnale {current_signal_id}: gia' completato.",
                    flush=True,
                )
                continue

            try:
                result_path, detections, version_found, elapsed_ms = runner(
                    database_path,
                    current_signal_id,
                    output_directory,
                    configuration,
                    ledalab_directory,
                    matlab_executable,
                )
                if version_found != configuration.tool_version:
                    raise RuntimeError(
                        f"Versione attesa {configuration.tool_version}, "
                        f"trovata {version_found}."
                    )
                _complete_execution(
                    database_path,
                    execution_id,
                    elapsed_ms,
                    result_path,
                    detections,
                )
            except Exception as error:
                _fail_execution(database_path, execution_id, error)
                summary = summary.add("failed")
                print(
                    f"[{progress}/{total}] {configuration.tool_code} "
                    f"segnale {current_signal_id}: FALLITA - {error}",
                    flush=True,
                )
                continue

            summary = summary.add("completed")
            print(
                f"[{progress}/{total}] {configuration.tool_code} "
                f"segnale {current_signal_id}: {len(detections)} eventi, "
                f"{elapsed_ms:.1f} ms.",
                flush=True,
            )

    return summary


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Esegue Ledalab e NeuroKit2 sui segnali completati e registra "
            "esecuzioni ed eventi nel database."
        )
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--tool",
        choices=("all", "ledalab", "neurokit2"),
        default="all",
    )
    parser.add_argument("--signal-id", type=int)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--ledalab-directory",
        type=Path,
        default=DEFAULT_LEDALAB_DIRECTORY,
    )
    parser.add_argument("--matlab", default="matlab")
    parser.add_argument(
        "--refresh-ledalab-timing",
        action="store_true",
        help=(
            "Ricalcola il tempo delle esecuzioni Ledalab completate; "
            "aggiorna il database solo se gli eventi coincidono."
        ),
    )
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    tool_codes = (
        SUPPORTED_TOOL_CODES
        if arguments.tool == "all"
        else (arguments.tool.upper(),)
    )
    summary = run_benchmark(
        database_path=arguments.database,
        tool_codes=tool_codes,
        output_root=arguments.output_root,
        ledalab_directory=arguments.ledalab_directory,
        matlab_executable=arguments.matlab,
        signal_id=arguments.signal_id,
        refresh_ledalab_timing=arguments.refresh_ledalab_timing,
    )
    print(
        "Riepilogo: "
        f"completate={summary.completed}, "
        f"saltate={summary.skipped}, fallite={summary.failed}.",
        flush=True,
    )
    if summary.failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
