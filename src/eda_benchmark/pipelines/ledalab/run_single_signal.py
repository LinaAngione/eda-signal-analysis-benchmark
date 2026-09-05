"""Esegue Ledalab TTP su un segnale sintetico letto dal database SQLite."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DATABASE_PATH = (
    PROJECT_ROOT / "data" / "generated" / "prototype" / "eda_dataset.sqlite3"
)
DEFAULT_LEDALAB_DIRECTORY = (
    PROJECT_ROOT / "external" / "ledalab-349" / "ledalab-349"
)
DEFAULT_OUTPUT_ROOT = (
    PROJECT_ROOT / "results" / "tool_outputs" / "ledalab" / "single_signal"
)
MATLAB_HELPER_PATH = Path(__file__).with_name("run_ledalab_ttp.m")


@dataclass(frozen=True)
class GroundTruthEvent:
    event_number: int
    peak_sample: int
    amplitude_us: float


@dataclass(frozen=True)
class SignalFromDatabase:
    signal_id: int
    scenario_code: str
    generation_index: int
    sampling_rate_hz: float
    number_samples: int
    npz_path: Path
    observed_eda: np.ndarray
    ground_truth: tuple[GroundTruthEvent, ...]


@dataclass(frozen=True)
class LedalabDetection:
    event_number: int
    peak_sample: int
    peak_time_s: float
    amplitude_us: float


def connect(database_path: Path) -> sqlite3.Connection:
    """Apre SQLite in sola lettura e abilita le chiavi esterne."""

    uri = f"{database_path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def load_signal_from_database(
    database_path: Path,
    signal_id: int,
) -> SignalFromDatabase:
    """Carica observed_eda e gli eventi ground truth del segnale richiesto."""

    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

    connection = connect(database_path)
    try:
        signal_row = connection.execute(
            """
            SELECT
                s.id_segnale,
                ce.codice_scenario,
                g.indice_generazione,
                ce.frequenza_campionamento_hz,
                s.numero_campioni,
                s.percorso_file
            FROM segnale_eda AS s
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            WHERE s.id_segnale = ? AND g.stato = 'COMPLETATA'
            """,
            (signal_id,),
        ).fetchone()
        if signal_row is None:
            raise ValueError(
                f"Segnale {signal_id} inesistente o generazione non completata."
            )

        ground_truth_rows = connection.execute(
            """
            SELECT numero_evento, peak_sample_gt, amplitude_gt_us
            FROM evento_scr_gt
            WHERE id_segnale = ?
            ORDER BY numero_evento
            """,
            (signal_id,),
        ).fetchall()
    finally:
        connection.close()

    (
        loaded_signal_id,
        scenario_code,
        generation_index,
        sampling_rate_hz,
        number_samples,
        relative_npz_path,
    ) = signal_row
    dataset_directory = database_path.parent.resolve()
    npz_path = (dataset_directory / relative_npz_path).resolve()
    if not npz_path.is_relative_to(dataset_directory):
        raise ValueError("Il percorso NPZ esce dalla cartella del dataset.")
    if not npz_path.is_file():
        raise FileNotFoundError(f"File NPZ non trovato: {npz_path}")

    with np.load(npz_path) as npz_data:
        if "observed_eda" not in npz_data:
            raise ValueError(f"observed_eda assente in {npz_path.name}.")
        observed_eda = np.asarray(npz_data["observed_eda"], dtype=float).copy()

    if observed_eda.shape != (number_samples,):
        raise ValueError(
            f"Forma observed_eda {observed_eda.shape}, attesa ({number_samples},)."
        )
    if not np.all(np.isfinite(observed_eda)):
        raise ValueError("observed_eda contiene valori non finiti.")
    if sampling_rate_hz <= 0:
        raise ValueError("Frequenza di campionamento non valida.")

    ground_truth = tuple(
        GroundTruthEvent(
            event_number=int(event_number),
            peak_sample=int(peak_sample),
            amplitude_us=float(amplitude_us),
        )
        for event_number, peak_sample, amplitude_us in ground_truth_rows
    )
    if [event.event_number for event in ground_truth] != list(
        range(1, len(ground_truth) + 1)
    ):
        raise ValueError("Numerazione degli eventi ground truth non consecutiva.")

    return SignalFromDatabase(
        signal_id=int(loaded_signal_id),
        scenario_code=str(scenario_code),
        generation_index=int(generation_index),
        sampling_rate_hz=float(sampling_rate_hz),
        number_samples=int(number_samples),
        npz_path=npz_path,
        observed_eda=observed_eda,
        ground_truth=ground_truth,
    )


def write_ledalab_input(signal: SignalFromDatabase, input_path: Path) -> None:
    """Scrive tempo e observed_eda nel formato testo a due colonne di Ledalab."""

    input_path.parent.mkdir(parents=True, exist_ok=True)
    time_s = np.arange(signal.number_samples, dtype=float) / signal.sampling_rate_hz
    np.savetxt(
        input_path,
        np.column_stack((time_s, signal.observed_eda)),
        delimiter="\t",
        fmt=("%.10f", "%.17g"),
    )


def _matlab_quote(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def _find_matlab(executable: str) -> str:
    resolved = shutil.which(executable)
    if resolved is None:
        candidate = Path(executable)
        if candidate.is_file():
            return str(candidate.resolve())
        raise FileNotFoundError(
            f"Eseguibile MATLAB non trovato: {executable}. "
            "Usare --matlab per indicarne il percorso."
        )
    return resolved


def run_ledalab(
    input_path: Path,
    raw_output_path: Path,
    ledalab_directory: Path,
    matlab_executable: str,
    amplitude_min_us: float,
) -> tuple[str, float, str]:
    """Avvia MATLAB in batch e restituisce versione, durata e log."""

    ledalab_directory = ledalab_directory.resolve()
    if not (ledalab_directory / "Ledalab.m").is_file():
        raise FileNotFoundError(
            f"Ledalab.m non trovato in {ledalab_directory}."
        )
    if not MATLAB_HELPER_PATH.is_file():
        raise FileNotFoundError(f"Helper MATLAB mancante: {MATLAB_HELPER_PATH}")
    if amplitude_min_us < 0 or not np.isfinite(amplitude_min_us):
        raise ValueError("La soglia di ampiezza deve essere finita e non negativa.")

    raw_output_path.parent.mkdir(parents=True, exist_ok=True)
    matlab_command = (
        f"addpath('{_matlab_quote(MATLAB_HELPER_PATH.parent)}'); "
        f"run_ledalab_ttp('{_matlab_quote(input_path)}', "
        f"'{_matlab_quote(raw_output_path)}', "
        f"'{_matlab_quote(ledalab_directory)}', "
        f"{amplitude_min_us:.17g});"
    )

    started = time.perf_counter()
    completed = subprocess.run(
        [_find_matlab(matlab_executable), "-batch", matlab_command],
        cwd=raw_output_path.parent,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    combined_log = "\n".join(
        part.strip() for part in (completed.stdout, completed.stderr) if part.strip()
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "Ledalab non ha completato l'analisi.\n"
            f"Codice di uscita: {completed.returncode}\n{combined_log}"
        )
    if not raw_output_path.is_file():
        raise RuntimeError(
            f"Ledalab non ha creato l'output atteso: {raw_output_path}\n"
            f"{combined_log}"
        )

    version_match = re.search(r"LEDALAB_VERSION=([^\r\n]+)", combined_log)
    if version_match is None:
        raise RuntimeError(f"Versione Ledalab non trovata nel log.\n{combined_log}")
    return version_match.group(1).strip(), elapsed_ms, combined_log


def read_ledalab_detections(
    raw_output_path: Path,
    number_samples: int,
    sampling_rate_hz: float,
) -> tuple[LedalabDetection, ...]:
    """Legge e valida il CSV creato dall'helper MATLAB."""

    detections: list[LedalabDetection] = []
    with raw_output_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        expected_fields = {"peak_sample", "peak_time_s", "amplitude_us"}
        if set(reader.fieldnames or ()) != expected_fields:
            raise ValueError(
                f"Intestazione Ledalab inattesa: {reader.fieldnames}."
            )
        for event_number, row in enumerate(reader, start=1):
            peak_sample = int(row["peak_sample"])
            peak_time_s = float(row["peak_time_s"])
            amplitude_us = float(row["amplitude_us"])
            if not 0 <= peak_sample < number_samples:
                raise ValueError(f"Picco Ledalab fuori dal segnale: {peak_sample}.")
            if not np.isfinite(peak_time_s):
                raise ValueError("Tempo del picco Ledalab non finito.")
            expected_time_s = peak_sample / sampling_rate_hz
            if abs(peak_time_s - expected_time_s) > 1e-8:
                raise ValueError(
                    "Tempo e campione del picco Ledalab non sono coerenti."
                )
            if not np.isfinite(amplitude_us) or amplitude_us <= 0:
                raise ValueError("Ampiezza Ledalab non valida.")
            detections.append(
                LedalabDetection(
                    event_number=event_number,
                    peak_sample=peak_sample,
                    peak_time_s=peak_time_s,
                    amplitude_us=amplitude_us,
                )
            )

    peak_samples = [detection.peak_sample for detection in detections]
    if peak_samples != sorted(set(peak_samples)):
        raise ValueError("I picchi Ledalab non sono ordinati o sono duplicati.")
    return tuple(detections)


def write_comparison_candidates(
    output_path: Path,
    signal: SignalFromDatabase,
    detections: tuple[LedalabDetection, ...],
) -> None:
    """Scrive GT e Ledalab nello stesso formato, senza eseguire il matching."""

    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=(
                "origine",
                "numero_evento",
                "peak_sample",
                "peak_time_s",
                "amplitude_us",
            ),
        )
        writer.writeheader()
        for event in signal.ground_truth:
            writer.writerow(
                {
                    "origine": "GROUND_TRUTH",
                    "numero_evento": event.event_number,
                    "peak_sample": event.peak_sample,
                    "peak_time_s": event.peak_sample / signal.sampling_rate_hz,
                    "amplitude_us": event.amplitude_us,
                }
            )
        for detection in detections:
            writer.writerow(
                {
                    "origine": "LEDALAB_TTP",
                    "numero_evento": detection.event_number,
                    "peak_sample": detection.peak_sample,
                    "peak_time_s": detection.peak_time_s,
                    "amplitude_us": detection.amplitude_us,
                }
            )


def write_result_json(
    output_path: Path,
    signal: SignalFromDatabase,
    detections: tuple[LedalabDetection, ...],
    ledalab_version: str,
    amplitude_min_us: float,
    execution_time_ms: float,
    input_path: Path,
    raw_output_path: Path,
    comparison_path: Path,
) -> None:
    """Salva un risultato auto-descrittivo utile per la configurazione futura."""

    payload = {
        "signal": {
            "id": signal.signal_id,
            "scenario_code": signal.scenario_code,
            "generation_index": signal.generation_index,
            "sampling_rate_hz": signal.sampling_rate_hz,
            "number_samples": signal.number_samples,
            "npz_path": str(signal.npz_path),
            "input_component": "observed_eda",
        },
        "tool": {
            "name": "Ledalab",
            "version": ledalab_version,
            "algorithm": "TTP",
            "amplitude_min_us": amplitude_min_us,
            "peak_indexing": "zero_based",
            "peak_field": "trough2peakAnalysis.peaktime_idx",
            "amplitude_field": "trough2peakAnalysis.amp",
            "amplitude_definition": (
                "Differenza trough-to-peak calcolata da Ledalab sul segnale "
                "EDA smussato internamente"
            ),
            "execution_time_ms": execution_time_ms,
        },
        "matching": {
            "performed": False,
            "reason": "La tolleranza temporale non e' ancora stata definita.",
        },
        "ground_truth": [
            {
                "event_number": event.event_number,
                "peak_sample": event.peak_sample,
                "peak_time_s": event.peak_sample / signal.sampling_rate_hz,
                "amplitude_us": event.amplitude_us,
            }
            for event in signal.ground_truth
        ],
        "detections": [
            {
                "event_number": detection.event_number,
                "peak_sample": detection.peak_sample,
                "peak_time_s": detection.peak_time_s,
                "amplitude_us": detection.amplitude_us,
            }
            for detection in detections
        ],
        "files": {
            "ledalab_input": str(input_path),
            "ledalab_raw_output": str(raw_output_path),
            "comparison_candidates": str(comparison_path),
        },
    }
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def run_single_signal(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    ledalab_directory: Path,
    matlab_executable: str,
    amplitude_min_us: float,
) -> Path:
    """Esegue l'intera prova e restituisce il percorso del JSON finale."""

    signal = load_signal_from_database(database_path, signal_id)
    output_directory = output_directory.resolve()
    output_directory.mkdir(parents=True, exist_ok=True)

    input_path = output_directory / "ledalab_input.txt"
    raw_output_path = output_directory / "ledalab_ttp.csv"
    comparison_path = output_directory / "comparison_candidates.csv"
    result_path = output_directory / "result.json"
    log_path = output_directory / "matlab_ledalab.log"

    write_ledalab_input(signal, input_path)
    version, elapsed_ms, execution_log = run_ledalab(
        input_path=input_path,
        raw_output_path=raw_output_path,
        ledalab_directory=ledalab_directory,
        matlab_executable=matlab_executable,
        amplitude_min_us=amplitude_min_us,
    )
    log_path.write_text(execution_log + "\n", encoding="utf-8")
    detections = read_ledalab_detections(
        raw_output_path,
        number_samples=signal.number_samples,
        sampling_rate_hz=signal.sampling_rate_hz,
    )
    write_comparison_candidates(comparison_path, signal, detections)
    write_result_json(
        result_path,
        signal,
        detections,
        ledalab_version=version,
        amplitude_min_us=amplitude_min_us,
        execution_time_ms=elapsed_ms,
        input_path=input_path,
        raw_output_path=raw_output_path,
        comparison_path=comparison_path,
    )

    print(
        f"Segnale {signal.signal_id} ({signal.scenario_code}): "
        f"GT={len(signal.ground_truth)}, Ledalab TTP={len(detections)}"
    )
    print("evento,peak_sample,peak_time_s,amplitude_us")
    for detection in detections:
        print(
            f"{detection.event_number},{detection.peak_sample},"
            f"{detection.peak_time_s:.6f},{detection.amplitude_us:.9f}"
        )
    print(f"Risultato completo: {result_path}")
    return result_path


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Esegue Ledalab TTP su un segnale del database e restituisce "
            "picchi e ampiezze confrontabili con la ground truth."
        )
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--signal-id", type=int, default=1)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=None,
        help="Default: results/tool_outputs/ledalab/single_signal/signal_NNNN",
    )
    parser.add_argument(
        "--ledalab-directory",
        type=Path,
        default=DEFAULT_LEDALAB_DIRECTORY,
    )
    parser.add_argument("--matlab", default="matlab")
    parser.add_argument(
        "--amplitude-min-us",
        type=float,
        default=0.01,
        help="Soglia TTP in microSiemens; 0.01 e' il preset Ledalab 3.49.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    selected_output_directory = arguments.output_directory or (
        DEFAULT_OUTPUT_ROOT / f"signal_{arguments.signal_id:04d}"
    )
    run_single_signal(
        database_path=arguments.database,
        signal_id=arguments.signal_id,
        output_directory=selected_output_directory,
        ledalab_directory=arguments.ledalab_directory,
        matlab_executable=arguments.matlab,
        amplitude_min_us=arguments.amplitude_min_us,
    )
