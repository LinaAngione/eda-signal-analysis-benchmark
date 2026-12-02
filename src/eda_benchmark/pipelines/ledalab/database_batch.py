"""Esecuzione TTP/CDA in una sessione MATLAB per configurazione del benchmark."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from eda_benchmark.data_management.function_db.function_db import (
    GroundTruthEvent,
    ToolConfiguration,
    begin_execution,
    complete_execution,
    completed_execution_id,
    fail_execution,
    refresh_completed_timing,
    utc_now,
)
from eda_benchmark.pipelines.common_tool.common_tool import load_signal, save_results, write_csv
from eda_benchmark.pipelines.ledalab.run_single_signal import (
    read_detections,
    run_ledalab_batch,
    validate_ledalab_algorithm,
    write_ledalab_input,
)


@dataclass(frozen=True)
class PreparedExecution:
    signal_id: int
    execution_id: int
    output_directory: Path
    raw_events_path: Path
    scenario_code: str
    sampling_rate_hz: float
    ground_truth: list[GroundTruthEvent]
    refresh_timing: bool
    started_at: str


def _read_batch_summary(summary_path: Path) -> dict[int, tuple[str, str, float, str, int | None]]:
    with summary_path.open("r", encoding="utf-8-sig", newline="") as handle:
        result = {}
        for row in csv.DictReader(handle):
            signal_id = int(row["signal_id"])
            if signal_id in result:
                raise ValueError(f"Segnale {signal_id} duplicato nel riepilogo MATLAB.")
            result[signal_id] = (
                row["status"],
                row["ledalab_version"],
                float(row["processing_ms"] or "nan"),
                row["error_message"],
                int(row["native_scr_count"]) if (row.get("native_scr_count") or "").isdigit() else None,
            )
    return result


def run_database_batch(
    database_path: Path,
    configuration: ToolConfiguration,
    signal_ids: list[int],
    output_root: Path,
    ledalab_directory: Path,
    matlab_executable: str,
    refresh_timing: bool = False,
) -> int:
    """Elabora i segnali selezionati e restituisce il numero di fallimenti."""

    parameters = configuration.parameters
    algorithm = validate_ledalab_algorithm(configuration.algorithm, parameters)
    amplitude_min_us = float(parameters["amplitude_min_us"])
    optimize_initial_values = (
        int(parameters.get("optimize_initial_values", 2)) if algorithm == "CDA" else 2
    )
    configuration_directory = (
        output_root / "ledalab" / "database" / configuration.configuration_name
    )
    batch_directory = configuration_directory / "_batch_runs" / uuid4().hex
    manifest_path = batch_directory / "manifest.csv"
    summary_path = batch_directory / "summary.csv"
    log_path = batch_directory / "matlab_ledalab.log"
    prepared: list[PreparedExecution] = []
    manifest_rows: list[tuple[int, str, str]] = []
    failed_count = 0

    for signal_id in signal_ids:
        output_directory = configuration_directory / f"signal_{signal_id:04d}"
        completed_id = (
            completed_execution_id(database_path, signal_id, configuration.tool_configuration_id)
            if refresh_timing else None
        )
        started_at = utc_now()
        if completed_id is not None:
            execution_id = completed_id
            output_directory = output_directory / "timing_refresh" / uuid4().hex
        else:
            execution_id, should_run = begin_execution(
                database_path, signal_id, configuration.tool_configuration_id,
                output_directory / "result.json",
            )
            if not should_run:
                print(f"LEDALAB {algorithm} segnale {signal_id}: gia' completato.", flush=True)
                continue
        try:
            observed_eda, _, sampling_rate_hz, scenario_code, _, ground_truth = (
                load_signal(database_path, signal_id)
            )
            output_directory.mkdir(parents=True, exist_ok=True)
            input_path = output_directory / "ledalab_input.txt"
            raw_events_path = output_directory / f"ledalab_{algorithm.lower()}.csv"
            write_ledalab_input(input_path, observed_eda, sampling_rate_hz)
            prepared.append(PreparedExecution(
                signal_id, execution_id, output_directory, raw_events_path,
                scenario_code, sampling_rate_hz, ground_truth,
                completed_id is not None, started_at,
            ))
            manifest_rows.append((
                signal_id, str(input_path.resolve()), str(raw_events_path.resolve()),
            ))
        except Exception as error:
            if completed_id is None:
                fail_execution(database_path, execution_id, error)
            failed_count += 1
            print(f"LEDALAB {algorithm} segnale {signal_id}: {error}", flush=True)

    if not prepared:
        return failed_count

    print(
        f"LEDALAB {algorithm}: {len(prepared)} segnali in una sola sessione MATLAB.",
        flush=True,
    )
    try:
        batch_directory.mkdir(parents=True, exist_ok=True)
        write_csv(manifest_path, ["signalid", "inputfile", "outputfile"], manifest_rows)
        execution_log = run_ledalab_batch(
            manifest_path, summary_path, ledalab_directory, matlab_executable,
            amplitude_min_us, algorithm, optimize_initial_values,
        )
        log_path.write_text(execution_log + "\n", encoding="utf-8")
        outcomes = _read_batch_summary(summary_path)
    except Exception as error:
        for item in prepared:
            if not item.refresh_timing:
                fail_execution(database_path, item.execution_id, error)
            failed_count += 1
        print(f"LEDALAB {algorithm}: esecuzione del lotto fallita - {error}", flush=True)
        return failed_count

    for position, item in enumerate(prepared, start=1):
        try:
            if item.signal_id not in outcomes:
                raise RuntimeError("Risultato assente dal riepilogo MATLAB.")
            status, version, elapsed_ms, error_message, native_scr_count = outcomes[item.signal_id]
            if status != "COMPLETED":
                raise RuntimeError(error_message or "Analisi Ledalab fallita senza dettagli.")
            if version != configuration.tool_version:
                raise RuntimeError(
                    f"Versione attesa {configuration.tool_version}, trovata {version}."
                )
            if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
                raise RuntimeError("Tempo di elaborazione Ledalab non valido.")
            if native_scr_count is None:
                raise ValueError("Conteggio nativo Ledalab assente nel riepilogo.")
            detections = read_detections(item.raw_events_path)
            pipeline = {
                "algorithm": algorithm,
                "native_count_field": f"{algorithm}.nSCR",
                "native_count_window": "full_signal",
                "amplitude_min_us": amplitude_min_us,
                "timing_scope": "signal_processing_only",
                "batch_log": str(log_path.resolve()),
            }
            if algorithm == "CDA":
                pipeline.update({
                    "optimize_initial_values": optimize_initial_values,
                    "peak_field": "analysis.peakTime",
                    "amplitude_field": "analysis.amp",
                    "duplicate_peak_policy": "keep_largest_amplitude_per_sample",
                })
            result_path = save_results(
                output_directory=item.output_directory,
                signal_id=item.signal_id,
                scenario_code=item.scenario_code,
                sampling_rate_hz=item.sampling_rate_hz,
                ground_truth=item.ground_truth,
                detections=detections,
                detection_origin=f"LEDALAB_{algorithm}",
                tool_name="Ledalab",
                tool_version=version,
                elapsed_ms=elapsed_ms,
                pipeline=pipeline,
                native_scr_count=native_scr_count,
            )
            if item.refresh_timing:
                refresh_completed_timing(
                    database_path, item.execution_id, item.started_at,
                    elapsed_ms, result_path, detections, native_scr_count,
                )
            else:
                complete_execution(
                    database_path, item.execution_id, elapsed_ms, result_path, detections, native_scr_count,
                )
        except Exception as error:
            if not item.refresh_timing:
                fail_execution(database_path, item.execution_id, error)
            failed_count += 1
            print(
                f"[{position}/{len(prepared)}] LEDALAB {algorithm} segnale "
                f"{item.signal_id}: {error}", flush=True,
            )
            continue
        print(
            f"[{position}/{len(prepared)}] LEDALAB {algorithm} segnale "
            f"{item.signal_id}: {len(detections)} eventi, {elapsed_ms:.1f} ms.",
            flush=True,
        )
    return failed_count
