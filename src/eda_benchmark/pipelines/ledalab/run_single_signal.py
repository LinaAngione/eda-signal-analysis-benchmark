"""Esegue Ledalab TTP o CDA su un segnale del database."""

import argparse
import csv
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import DEFAULT_DATABASE_PATH, PROJECT_ROOT
from eda_benchmark.pipelines.common_tool.common_tool import (  # noqa: E402
    PipelineResult,
    load_signal,
    save_results,
)


from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402

DEFAULT_LEDALAB_DIRECTORY = (
    PROJECT_ROOT / "external" / "ledalab-349" / "ledalab-349"
)
MATLAB_HELPER_PATHS = {
    "TTP": Path(__file__).with_name("run_ledalab_ttp.m"),
    "CDA": Path(__file__).with_name("run_ledalab_cda.m"),
}
MATLAB_BATCH_HELPER_PATH = Path(__file__).with_name("run_ledalab_batch.m")


def validate_ledalab_algorithm(
    algorithm: str,
    parameters: dict[str, object] | None = None,
) -> str:
    """Normalizza TTP/CDA e verifica l'eventuale metodo registrato nel database."""

    algorithm = algorithm.upper()
    if algorithm not in MATLAB_HELPER_PATHS:
        raise ValueError(f"Algoritmo Ledalab non supportato: {algorithm}.")
    if parameters is not None:
        expected_method = {"TTP": "none", "CDA": "CDA"}
        if parameters["analysis_method"] != expected_method[algorithm]:
            raise ValueError(f"Metodo di analisi incoerente per Ledalab {algorithm}.")
    return algorithm


def write_ledalab_input(
    output_path: Path,
    observed_eda: np.ndarray,
    sampling_rate_hz: float,
) -> None:
    """Scrive tempo e segnale nel formato testo richiesto da Ledalab."""

    time_s = np.arange(len(observed_eda), dtype=float) / sampling_rate_hz
    np.savetxt(
        output_path,
        np.column_stack((time_s, observed_eda)),
        delimiter="\t",
        fmt=("%.10f", "%.17g"),
    )


def matlab_quote(path: Path) -> str:
    """Prepara un percorso per una stringa MATLAB delimitata da apici."""

    return str(path.resolve()).replace("'", "''")


def find_matlab(executable: str) -> str:
    """Restituisce il percorso dell'eseguibile MATLAB."""

    resolved = shutil.which(executable)
    if resolved:
        return resolved

    candidate = Path(executable)
    if candidate.is_file():
        return str(candidate.resolve())

    raise FileNotFoundError(
        f"Eseguibile MATLAB non trovato: {executable}. "
        "Usare --matlab per indicarne il percorso."
    )


def _validate_ledalab_parameters(
    ledalab_directory: Path,
    helper_path: Path,
    amplitude_min_us: float,
    algorithm: str,
    optimize_initial_values: int,
) -> Path:
    """Controlla installazione, helper e parametri per entrambe le modalita'."""

    ledalab_directory = ledalab_directory.resolve()
    if not (ledalab_directory / "Ledalab.m").is_file():
        raise FileNotFoundError(f"Ledalab.m non trovato in {ledalab_directory}.")
    if not helper_path.is_file():
        raise FileNotFoundError(f"Helper MATLAB non trovato: {helper_path}")
    if amplitude_min_us < 0 or not np.isfinite(amplitude_min_us):
        raise ValueError("La soglia di ampiezza deve essere finita e non negativa.")
    if algorithm == "CDA" and (
        isinstance(optimize_initial_values, bool)
        or not isinstance(optimize_initial_values, int)
        or optimize_initial_values < 0
    ):
        raise ValueError(
            "Il numero di valori iniziali CDA deve essere un intero non negativo."
        )
    return ledalab_directory


def _run_matlab_helper(
    helper_path: Path,
    helper_arguments: str,
    output_path: Path,
    matlab_executable: str,
    analysis_name: str = "Ledalab",
) -> str:
    """Avvia l'helper MATLAB, raccoglie il log e verifica il file prodotto."""

    matlab_command = (
        f"addpath('{matlab_quote(helper_path.parent)}'); "
        f"{helper_path.stem}({helper_arguments});"
    )

    completed = subprocess.run(
        [find_matlab(matlab_executable), "-batch", matlab_command],
        cwd=output_path.parent,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    execution_log = "\n".join(
        part.strip() for part in (completed.stdout, completed.stderr) if part.strip()
    )

    if completed.returncode != 0:
        raise RuntimeError(f"{analysis_name} non ha completato l'analisi.\n{execution_log}")
    if not output_path.is_file():
        raise RuntimeError(f"{analysis_name} non ha creato {output_path}.")
    return execution_log


def run_ledalab(
    input_path: Path,
    output_path: Path,
    ledalab_directory: Path,
    matlab_executable: str,
    amplitude_min_us: float,
    algorithm: str = "TTP",
    optimize_initial_values: int = 2,
) -> tuple[str, float, str]:
    """Avvia Ledalab e legge dal log il tempo della sola elaborazione."""

    algorithm = validate_ledalab_algorithm(algorithm)
    helper_path = MATLAB_HELPER_PATHS[algorithm]
    ledalab_directory = _validate_ledalab_parameters(
        ledalab_directory, helper_path, amplitude_min_us, algorithm, optimize_initial_values,
    )
    helper_arguments = (
        f"'{matlab_quote(input_path)}', "
        f"'{matlab_quote(output_path)}', "
        f"'{matlab_quote(ledalab_directory)}', "
        f"{amplitude_min_us:.17g}"
    )
    if algorithm == "CDA":
        helper_arguments += f", {optimize_initial_values}"
    execution_log = _run_matlab_helper(
        helper_path, helper_arguments, output_path, matlab_executable,
    )

    version_match = re.search(r"LEDALAB_VERSION=([^\r\n]+)", execution_log)
    if version_match is None:
        raise RuntimeError("Versione Ledalab non trovata nel log.")

    processing_match = re.search(r"LEDALAB_PROCESSING_MS=([^\r\n]+)", execution_log)
    if processing_match is None:
        raise RuntimeError("Tempo di elaborazione Ledalab non trovato nel log.")
    try:
        processing_ms = float(processing_match.group(1).strip())
    except ValueError as error:
        raise RuntimeError("Tempo di elaborazione Ledalab non valido.") from error
    if not math.isfinite(processing_ms) or processing_ms < 0:
        raise RuntimeError("Tempo di elaborazione Ledalab non valido.")

    return version_match.group(1).strip(), processing_ms, execution_log


def run_ledalab_batch(
    manifest_path: Path,
    summary_path: Path,
    ledalab_directory: Path,
    matlab_executable: str,
    amplitude_min_us: float,
    algorithm: str = "TTP",
    optimize_initial_values: int = 2,
) -> str:
    """Esegue piu' analisi TTP o CDA in una singola sessione MATLAB."""

    algorithm = validate_ledalab_algorithm(algorithm)
    ledalab_directory = _validate_ledalab_parameters(
        ledalab_directory, MATLAB_BATCH_HELPER_PATH,
        amplitude_min_us, algorithm, optimize_initial_values,
    )

    helper_arguments = (
        f"'{matlab_quote(manifest_path)}', "
        f"'{matlab_quote(summary_path)}', "
        f"'{matlab_quote(ledalab_directory)}', "
        f"'{algorithm}', {amplitude_min_us:.17g}"
    )
    if algorithm == "CDA":
        helper_arguments += f", {optimize_initial_values}"
    return _run_matlab_helper(
        MATLAB_BATCH_HELPER_PATH, helper_arguments, summary_path,
        matlab_executable, analysis_name=f"Ledalab {algorithm} batch",
    )


def read_detections(
    output_path: Path,
) -> list[tuple[int, int, float, float]]:
    """Legge i picchi esportati dall'helper MATLAB."""

    with output_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        expected_fields = {"peak_sample", "peak_time_s", "amplitude_us"}
        if set(reader.fieldnames or ()) != expected_fields:
            raise ValueError(f"Intestazione Ledalab inattesa: {reader.fieldnames}.")
        return [
            (
                event_number,
                int(row["peak_sample"]),
                float(row["peak_time_s"]),
                float(row["amplitude_us"]),
            )
            for event_number, row in enumerate(reader, start=1)
        ]


def run_single_signal(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    ledalab_directory: Path,
    matlab_executable: str,
    amplitude_min_us: float,
    algorithm: str = "TTP",
    optimize_initial_values: int = 2,
) -> PipelineResult:
    """Esegue la prova e restituisce percorso, eventi, versione e tempo."""

    algorithm = validate_ledalab_algorithm(algorithm)
    output_directory.mkdir(parents=True, exist_ok=True)
    input_path = output_directory / "ledalab_input.txt"
    events_path = output_directory / f"ledalab_{algorithm.lower()}.csv"

    (
        observed_eda,
        _phasic_gt,
        sampling_rate_hz,
        scenario_code,
        _generation_id,
        ground_truth,
    ) = load_signal(database_path, signal_id)
    write_ledalab_input(input_path, observed_eda, sampling_rate_hz)
    version, elapsed_ms, execution_log = run_ledalab(
        input_path,
        events_path,
        ledalab_directory,
        matlab_executable,
        amplitude_min_us,
        algorithm,
        optimize_initial_values,
    )
    (output_directory / "matlab_ledalab.log").write_text(
        execution_log + "\n",
        encoding="utf-8",
    )
    detections = read_detections(events_path)
    native_match = re.search(r"^LEDALAB_NATIVE_SCR_COUNT=(\d+)\s*$", execution_log, re.MULTILINE)
    if native_match is None:
        raise ValueError("Conteggio nativo Ledalab assente dall'esportazione.")
    native_scr_count = int(native_match.group(1))
    result_path = save_results(
        native_scr_count=native_scr_count,
        output_directory=output_directory,
        signal_id=signal_id,
        scenario_code=scenario_code,
        sampling_rate_hz=sampling_rate_hz,
        ground_truth=ground_truth,
        detections=detections,
        detection_origin=f"LEDALAB_{algorithm}",
        tool_name="Ledalab",
        tool_version=version,
        elapsed_ms=elapsed_ms,
        pipeline={
            "algorithm": algorithm,
            "native_count_field": f"{algorithm}.nSCR",
            "native_count_window": "full_signal",
            "amplitude_min_us": amplitude_min_us,
            "timing_scope": "signal_processing_only",
        }
        | (
            {
                "optimize_initial_values": optimize_initial_values,
                "peak_field": "analysis.peakTime",
                "amplitude_field": "analysis.amp",
                "duplicate_peak_policy": "keep_largest_amplitude_per_sample",
            }
            if algorithm == "CDA"
            else {}
        ),
    )

    print(
        f"Segnale {signal_id} ({scenario_code}): "
        f"GT={len(ground_truth)}, Ledalab {algorithm}={len(detections)}"
    )
    print(f"Risultati salvati in: {output_directory}")
    return PipelineResult(result_path, detections, version, elapsed_ms, native_scr_count)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Esegue Ledalab TTP o CDA su un singolo segnale EDA."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--signal-id", type=int, default=1)
    parser.add_argument(
        "--ledalab-directory",
        type=Path,
        default=DEFAULT_LEDALAB_DIRECTORY,
    )
    parser.add_argument("--matlab", default="matlab")
    parser.add_argument("--amplitude-min-us", type=float, default=0.01)
    parser.add_argument("--algorithm", choices=("TTP", "CDA"), default="TTP")
    parser.add_argument("--optimize-initial-values", type=int, default=2)
    parser.add_argument("--output-directory", type=Path)
    arguments = parser.parse_args()

    output_directory = arguments.output_directory or (
        dataset_output_directory(arguments.database, "outputs", "tool_outputs")
        / "ledalab" / "single_signal" / f"signal_{arguments.signal_id:04d}"
    )
    run_single_signal(
        database_path=arguments.database,
        signal_id=arguments.signal_id,
        output_directory=output_directory,
        ledalab_directory=arguments.ledalab_directory,
        matlab_executable=arguments.matlab,
        amplitude_min_us=arguments.amplitude_min_us,
        algorithm=arguments.algorithm,
        optimize_initial_values=arguments.optimize_initial_values,
    )


if __name__ == "__main__":
    main()
