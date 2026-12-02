"""Esegue le configurazioni dei tool su tutti i segnali e salva i risultati."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable
from uuid import uuid4


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
PIPELINES_DIRECTORY = Path(__file__).resolve().parents[1]

# Se la cartella ``pipelines`` e' presente in sys.path, la sottocartella locale
# ``neurokit2`` nasconde il pacchetto NeuroKit2 installato nell'ambiente.
sys.path = [
    entry
    for entry in sys.path
    if Path(entry or ".").resolve() != PIPELINES_DIRECTORY
]
if str(SRC_DIRECTORY) in sys.path:
    sys.path.remove(str(SRC_DIRECTORY))
sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.pipelines.common_tool.common_tool import (  # noqa: E402
    PipelineResult,
)
from eda_benchmark.pipelines.ledalab.database_batch import run_database_batch  # noqa: E402
from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    ToolConfiguration,
    begin_execution,
    complete_execution,
    completed_execution_id,
    fail_execution,
    load_configurations,
    load_signal_ids,
    refresh_completed_timing,
    utc_now,
    validate_sampling_rates,
)
from eda_benchmark.pipelines.ledalab.run_single_signal import (  # noqa: E402
    DEFAULT_LEDALAB_DIRECTORY,
    run_single_signal as run_ledalab_single_signal,
    validate_ledalab_algorithm,
)
from eda_benchmark.pipelines.neurokit2.run_single_signal import (  # noqa: E402
    run_single_signal as run_neurokit2_single_signal,
)


from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402

SUPPORTED_TOOL_CODES = ("LEDALAB", "NEUROKIT2")


def _run_neurokit2(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    configuration: ToolConfiguration,
    _: Path,
    __: str,
) -> PipelineResult:
    parameters = configuration.parameters
    cleaning = parameters["cleaning"]
    phasic = parameters["phasic"]
    peaks = parameters["peaks"]
    if peaks.get("missing_amplitude_policy") == "exclude_peak":
        raise ValueError("Configurazione storica non supportata: i picchi senza ampiezza devono entrare nel matching.")
    return run_neurokit2_single_signal(
        database_path=database_path,
        signal_id=signal_id,
        output_directory=output_directory,
        amplitude_min_relative=float(peaks["amplitude_min_relative"]),
        cleaning_method=str(cleaning["method"]),
        phasic_method=str(phasic["method"]),
        phasic_cutoff_hz=float(phasic["cutoff_hz"]),
        peaks_method=str(peaks["method"]),
    )


def _run_ledalab(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    configuration: ToolConfiguration,
    ledalab_directory: Path,
    matlab_executable: str,
) -> PipelineResult:
    parameters = configuration.parameters
    algorithm = validate_ledalab_algorithm(configuration.algorithm, parameters)
    return run_ledalab_single_signal(
        database_path=database_path,
        signal_id=signal_id,
        output_directory=output_directory,
        ledalab_directory=ledalab_directory,
        matlab_executable=matlab_executable,
        amplitude_min_us=float(parameters["amplitude_min_us"]),
        algorithm=algorithm,
        optimize_initial_values=(
            int(parameters.get("optimize_initial_values", 2)) if algorithm == "CDA" else 2
        ),
    )


TOOL_RUNNERS: dict[
    str,
    Callable[
        [Path, int, Path, ToolConfiguration, Path, str],
        PipelineResult,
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
    ledalab_algorithm: str | None = None,
) -> int:
    """Esegue i tool e restituisce il numero di esecuzioni fallite."""

    database_path = database_path.resolve()

    configurations = load_configurations(database_path, tool_codes)
    if ledalab_algorithm is not None:
        if "LEDALAB" not in tool_codes:
            raise ValueError("Includere il tool LEDALAB per selezionare TTP o CDA.")
        ledalab_algorithm = validate_ledalab_algorithm(ledalab_algorithm)
        configurations = [
            item for item in configurations
            if item.tool_code != "LEDALAB" or item.algorithm.upper() == ledalab_algorithm
        ]
        if not any(item.tool_code == "LEDALAB" for item in configurations):
            raise RuntimeError(f"Configurazione Ledalab {ledalab_algorithm} non trovata.")
    signal_ids = load_signal_ids(database_path, signal_id)
    validate_sampling_rates(database_path, configurations, signal_ids)
    total = len(configurations) * len(signal_ids)
    progress = 0
    failed_count = 0

    for configuration in configurations:
        if configuration.tool_code not in TOOL_RUNNERS:
            raise RuntimeError(f"Tool non supportato: {configuration.tool_code}")
        if configuration.tool_code == "LEDALAB" and len(signal_ids) > 1:
            failed_count += run_database_batch(
                database_path, configuration, signal_ids, output_root,
                ledalab_directory, matlab_executable, refresh_ledalab_timing,
            )
            progress += len(signal_ids)
            continue
        runner = TOOL_RUNNERS[configuration.tool_code]

        for current_signal_id in signal_ids:
            progress += 1
            output_directory = (
                output_root / configuration.tool_code.lower() / "database"
                / configuration.configuration_name / f"signal_{current_signal_id:04d}"
            )
            completed_id = (
                completed_execution_id(
                    database_path, current_signal_id, configuration.tool_configuration_id,
                )
                if refresh_ledalab_timing and configuration.tool_code == "LEDALAB"
                else None
            )
            if completed_id is not None:
                output_directory = output_directory / "timing_refresh" / uuid4().hex
                execution_id = completed_id
                started_at = utc_now()
            else:
                execution_id, should_run = begin_execution(
                    database_path, current_signal_id, configuration.tool_configuration_id,
                    output_directory / "result.json",
                )
                if not should_run:
                    print(
                        f"[{progress}/{total}] {configuration.tool_code} "
                        f"segnale {current_signal_id}: gia' completato.", flush=True,
                    )
                    continue

            try:
                result = runner(
                    database_path, current_signal_id, output_directory,
                    configuration, ledalab_directory, matlab_executable,
                )
                result_path, detections = result.result_path, result.detections
                version_found, elapsed_ms = result.tool_version, result.elapsed_ms
                if version_found != configuration.tool_version:
                    raise RuntimeError(
                        f"Versione attesa {configuration.tool_version}, "
                        f"trovata {version_found}."
                    )
                if completed_id is not None:
                    refresh_completed_timing(
                        database_path, execution_id, started_at,
                        elapsed_ms, result_path, detections, result.native_scr_count,
                    )
                else:
                    complete_execution(
                        database_path, execution_id, elapsed_ms, result_path, detections, result.native_scr_count,
                    )
            except Exception as error:
                if completed_id is None:
                    fail_execution(database_path, execution_id, error)
                failed_count += 1
                outcome = "tempo non aggiornato" if completed_id is not None else "FAILED"
                print(
                    f"[{progress}/{total}] {configuration.tool_code} "
                    f"segnale {current_signal_id}: {outcome} - {error}", flush=True,
                )
                continue

            outcome = (
                f"tempo aggiornato a {elapsed_ms:.1f} ms."
                if completed_id is not None
                else f"{len(detections)} eventi, {elapsed_ms:.1f} ms."
            )
            print(
                f"[{progress}/{total}] {configuration.tool_code} "
                f"segnale {current_signal_id}: {outcome}", flush=True,
            )

    return failed_count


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
    parser.add_argument(
        "--ledalab-algorithm", choices=("TTP", "CDA"),
        help="Limita Ledalab a TTP o CDA; senza opzione esegue entrambe.",
    )
    parser.add_argument("--output-root", type=Path)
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
    failed_count = run_benchmark(
        database_path=arguments.database,
        tool_codes=tool_codes,
        output_root=arguments.output_root or dataset_output_directory(arguments.database, "outputs", "tool_outputs"),
        ledalab_directory=arguments.ledalab_directory,
        matlab_executable=arguments.matlab,
        signal_id=arguments.signal_id,
        refresh_ledalab_timing=arguments.refresh_ledalab_timing,
        ledalab_algorithm=arguments.ledalab_algorithm,
    )
    print(f"Esecuzioni fallite: {failed_count}.", flush=True)
    if failed_count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
