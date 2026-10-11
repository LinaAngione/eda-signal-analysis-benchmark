"""Esegue Ledalab CDA sui segnali del database in una sola sessione MATLAB."""

from __future__ import annotations

import argparse
import csv
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.pipelines.common import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    PROJECT_ROOT,
    load_signal,
    save_results,
    write_csv,
)
from eda_benchmark.pipelines.ledalab.run_single_signal import (  # noqa: E402
    DEFAULT_LEDALAB_DIRECTORY,
    read_detections,
    run_ledalab_cda_batch,
    write_ledalab_input,
)
from eda_benchmark.pipelines.executions import (  # noqa: E402
    ExecutionSummary,
    ToolConfiguration,
    begin_execution,
    complete_execution,
    fail_execution,
    load_configurations,
    load_signal_ids,
    validate_sampling_rates,
)


DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "results" / "tool_outputs"


@dataclass(frozen=True)
class PreparedExecution:
    signal_id: int
    execution_id: int
    output_directory: Path
    raw_events_path: Path
    scenario_code: str
    sampling_rate_hz: float
    ground_truth: list[tuple[int, int, float]]


def _load_cda_configuration(database_path: Path) -> ToolConfiguration:
    configurations = load_configurations(database_path, ("LEDALAB",))
    matches = [item for item in configurations if item.algorithm.upper() == "CDA"]
    if len(matches) != 1:
        raise RuntimeError(
            "E' richiesta esattamente una configurazione Ledalab CDA; "
            f"trovate: {len(matches)}."
        )
    return matches[0]


def _read_batch_summary(summary_path: Path) -> dict[int, tuple[str, str, float, str]]:
    with summary_path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    result: dict[int, tuple[str, str, float, str]] = {}
    for row in rows:
        signal_id = int(row["signal_id"])
        elapsed_ms = float(row["processing_ms"] or "nan")
        result[signal_id] = (
            row["status"],
            row["ledalab_version"],
            elapsed_ms,
            row["error_message"],
        )
    return result


def run_cda_database(
    database_path: Path,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    ledalab_directory: Path = DEFAULT_LEDALAB_DIRECTORY,
    matlab_executable: str = "matlab",
) -> ExecutionSummary:
    """Elabora in batch tutte le esecuzioni CDA non ancora completate."""

    database_path = database_path.resolve()
    configuration = _load_cda_configuration(database_path)
    signal_ids = load_signal_ids(database_path, None)
    validate_sampling_rates(database_path, [configuration], signal_ids)
    parameters = configuration.parameters
    amplitude_min_us = float(parameters["amplitude_min_us"])
    optimize_initial_values = int(parameters["optimize_initial_values"])

    batch_directory = (
        output_root
        / "ledalab"
        / "database"
        / configuration.configuration_name
        / "_batch_runs"
        / uuid4().hex
    )
    batch_directory.mkdir(parents=True, exist_ok=True)
    manifest_path = batch_directory / "manifest.csv"
    summary_path = batch_directory / "summary.csv"
    log_path = batch_directory / "matlab_ledalab.log"

    prepared: list[PreparedExecution] = []
    summary = ExecutionSummary()
    manifest_rows: list[tuple[int, str, str]] = []
    for signal_id in signal_ids:
        output_directory = (
            output_root
            / "ledalab"
            / "database"
            / configuration.configuration_name
            / f"signal_{signal_id:04d}"
        )
        execution_id, should_run = begin_execution(
            database_path,
            signal_id,
            configuration.id_config_tool,
            output_directory / "result.json",
        )
        if not should_run:
            summary = summary.add("skipped")
            continue
        try:
            (
                observed_eda,
                _phasic_gt,
                sampling_rate_hz,
                scenario_code,
                _generation_id,
                ground_truth,
            ) = load_signal(database_path, signal_id)
            output_directory.mkdir(parents=True, exist_ok=True)
            input_path = output_directory / "ledalab_input.txt"
            raw_events_path = output_directory / "ledalab_cda.csv"
            write_ledalab_input(input_path, observed_eda, sampling_rate_hz)
            prepared.append(
                PreparedExecution(
                    signal_id=signal_id,
                    execution_id=execution_id,
                    output_directory=output_directory,
                    raw_events_path=raw_events_path,
                    scenario_code=scenario_code,
                    sampling_rate_hz=sampling_rate_hz,
                    ground_truth=ground_truth,
                )
            )
            manifest_rows.append(
                (signal_id, str(input_path.resolve()), str(raw_events_path.resolve()))
            )
        except Exception as error:
            fail_execution(database_path, execution_id, error)
            summary = summary.add("failed")

    if not prepared:
        return summary

    write_csv(
        manifest_path,
        ["signalid", "inputfile", "outputfile"],
        manifest_rows,
    )
    try:
        execution_log = run_ledalab_cda_batch(
            manifest_path,
            summary_path,
            ledalab_directory,
            matlab_executable,
            amplitude_min_us,
            optimize_initial_values,
        )
        log_path.write_text(execution_log + "\n", encoding="utf-8")
        outcomes = _read_batch_summary(summary_path)
    except Exception as error:
        for item in prepared:
            fail_execution(database_path, item.execution_id, error)
            summary = summary.add("failed")
        raise

    for position, item in enumerate(prepared, start=1):
        try:
            if item.signal_id not in outcomes:
                raise RuntimeError("Risultato CDA assente dal riepilogo MATLAB.")
            status, version_found, elapsed_ms, error_message = outcomes[item.signal_id]
            if status != "COMPLETATA":
                raise RuntimeError(error_message or "Analisi CDA fallita senza dettagli.")
            if version_found != configuration.tool_version:
                raise RuntimeError(
                    f"Versione attesa {configuration.tool_version}, "
                    f"trovata {version_found}."
                )
            if not math.isfinite(elapsed_ms) or elapsed_ms < 0:
                raise RuntimeError("Tempo di elaborazione CDA non valido.")
            detections = read_detections(item.raw_events_path)
            result_path = save_results(
                output_directory=item.output_directory,
                signal_id=item.signal_id,
                scenario_code=item.scenario_code,
                sampling_rate_hz=item.sampling_rate_hz,
                ground_truth=item.ground_truth,
                detections=detections,
                detection_origin="LEDALAB_CDA",
                tool_name="Ledalab",
                tool_version=version_found,
                elapsed_ms=elapsed_ms,
                pipeline={
                    "algorithm": "CDA",
                    "amplitude_min_us": amplitude_min_us,
                    "timing_scope": "signal_processing_only",
                    "optimize_initial_values": optimize_initial_values,
                    "peak_field": "analysis.peakTime",
                    "amplitude_field": "analysis.amp",
                    "duplicate_peak_policy": "keep_largest_amplitude_per_sample",
                    "batch_log": str(log_path.resolve()),
                },
            )
            complete_execution(
                database_path,
                item.execution_id,
                elapsed_ms,
                result_path,
                detections,
            )
        except Exception as error:
            fail_execution(database_path, item.execution_id, error)
            summary = summary.add("failed")
            print(
                f"[{position}/{len(prepared)}] LEDALAB CDA segnale "
                f"{item.signal_id}: FALLITA - {error}",
                flush=True,
            )
            continue
        summary = summary.add("completed")
        print(
            f"[{position}/{len(prepared)}] LEDALAB CDA segnale {item.signal_id}: "
            f"{len(detections)} eventi, {elapsed_ms:.1f} ms.",
            flush=True,
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Esegue Ledalab CDA sui segnali non ancora completati."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--ledalab-directory",
        type=Path,
        default=DEFAULT_LEDALAB_DIRECTORY,
    )
    parser.add_argument("--matlab", default="matlab")
    arguments = parser.parse_args()
    summary = run_cda_database(
        database_path=arguments.database,
        output_root=arguments.output_root,
        ledalab_directory=arguments.ledalab_directory,
        matlab_executable=arguments.matlab,
    )
    print(
        "Riepilogo CDA: "
        f"completate={summary.completed}, saltate={summary.skipped}, "
        f"fallite={summary.failed}.",
        flush=True,
    )
    if summary.failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
