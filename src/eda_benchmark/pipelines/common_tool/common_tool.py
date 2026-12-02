"""Funzioni condivise da tutte le pipeline di analisi EDA."""

import csv
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np

from eda_benchmark.data_management.function_db.function_db import (
    Detection,
    GroundTruthEvent,
    load_signal_metadata,
)

class PipelineResult(NamedTuple):
    """Output salvato e risultati in memoria di una singola analisi."""

    result_path: Path
    detections: list[Detection]
    tool_version: str
    elapsed_ms: float
    native_scr_count: int | None = None


def load_signal(
    database_path: Path,
    signal_id: int,
) -> tuple[np.ndarray, np.ndarray, float, str, int, list[GroundTruthEvent]]:
    """Legge segnale, fasica GT, frequenza, scenario, generation ed eventi GT."""

    database_path = database_path.resolve()

    signal_row, ground_truth_rows = load_signal_metadata(database_path, signal_id)

    if signal_row is None:
        raise ValueError(f"Segnale {signal_id} non trovato.")

    (
        scenario_code,
        sampling_rate_hz,
        number_samples,
        relative_npz_path,
        generation_id,
    ) = signal_row
    dataset_directory = database_path.parent
    npz_path = (dataset_directory / relative_npz_path).resolve()
    if not npz_path.is_relative_to(dataset_directory):
        raise ValueError("Il percorso NPZ esce dalla cartella del dataset.")
    if not npz_path.is_file():
        raise FileNotFoundError(f"File NPZ non trovato: {npz_path}")

    with np.load(npz_path) as npz_data:
        if "observed_eda" not in npz_data:
            raise ValueError(f"observed_eda assente in {npz_path.name}.")
        if "phasic_gt" not in npz_data:
            raise ValueError(f"phasic_gt assente in {npz_path.name}.")
        observed_eda = np.asarray(npz_data["observed_eda"], dtype=float).copy()
        phasic_gt = np.asarray(npz_data["phasic_gt"], dtype=float).copy()

    if observed_eda.shape != (number_samples,) or not np.all(np.isfinite(observed_eda)):
        raise ValueError("Il vettore observed_eda non e' valido.")
    if phasic_gt.shape != (number_samples,) or not np.all(np.isfinite(phasic_gt)):
        raise ValueError("Il vettore phasic_gt non e' valido.")
    if sampling_rate_hz <= 0:
        raise ValueError("Frequenza di campionamento non valida.")

    ground_truth = [
        (int(number), int(peak), float(amplitude))
        for number, peak, amplitude in ground_truth_rows
    ]
    event_numbers = [number for number, _, _ in ground_truth]
    if event_numbers != list(range(1, len(ground_truth) + 1)):
        raise ValueError("Numerazione degli eventi ground truth non consecutiva.")

    return (
        observed_eda,
        phasic_gt,
        float(sampling_rate_hz),
        str(scenario_code),
        int(generation_id),
        ground_truth,
    )


def write_csv(output_path: Path, header: list[str], rows: list[tuple]) -> None:
    """Scrive righe tabellari in un file CSV."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def save_results(
    output_directory: Path,
    signal_id: int,
    scenario_code: str,
    sampling_rate_hz: float,
    ground_truth: list[GroundTruthEvent],
    detections: list[Detection],
    detection_origin: str,
    tool_name: str,
    tool_version: str,
    elapsed_ms: float,
    pipeline: dict[str, object],
    events_filename: str | None = None,
    peak_counts: dict[str, int] | None = None,
    native_scr_count: int | None = None,
) -> Path:
    """Salva gli output comuni di una pipeline in CSV e JSON."""

    output_directory.mkdir(parents=True, exist_ok=True)

    if events_filename is not None:
        write_csv(
            output_directory / events_filename,
            ["event_number", "peak_sample", "peak_time_s", "amplitude_us"],
            detections,
        )

    ground_truth_rows = [
        ("GROUND_TRUTH", number, peak, peak / sampling_rate_hz, amplitude)
        for number, peak, amplitude in ground_truth
    ]
    detection_rows = [(detection_origin, *detection) for detection in detections]
    write_csv(
        output_directory / "comparison_candidates.csv",
        [
            "origine",
            "event_number",
            "peak_sample",
            "peak_time_s",
            "amplitude_us",
        ],
        ground_truth_rows + detection_rows,
    )

    result = {
        "signal": {
            "id": signal_id,
            "scenario_code": scenario_code,
            "sampling_rate_hz": sampling_rate_hz,
        },
        "tool": {
            "name": tool_name,
            "version": tool_version,
            "execution_time_ms": elapsed_ms,
            "pipeline": pipeline,
        },
        "matching": {
            "performed": False,
            "reason": (
                "Il matching non viene eseguito in questo file; per le "
                "esecuzioni del benchmark viene calcolato separatamente "
                "nel database."
            ),
        },
        "ground_truth": [
            {
                "event_number": number,
                "peak_sample": peak,
                "peak_time_s": peak / sampling_rate_hz,
                "amplitude_us": amplitude,
            }
            for number, peak, amplitude in ground_truth
        ],
        "detections": [
            {
                "event_number": number,
                "peak_sample": peak,
                "peak_time_s": time_s,
                "amplitude_us": amplitude,
            }
            for number, peak, time_s, amplitude in detections
        ],
    }
    if native_scr_count is not None:
        result["native_scr_count"] = native_scr_count
    if peak_counts is not None:
        result["peak_counts"] = dict(peak_counts)
    result_path = output_directory / "result.json"
    result_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    return result_path
