"""Esegue una prova semplice di NeuroKit2 su un segnale del database."""

import argparse
import importlib.metadata
import os
import sys
import time
from pathlib import Path

import numpy as np


SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import DEFAULT_DATABASE_PATH, Detection
from eda_benchmark.pipelines.common_tool.common_tool import (  # noqa: E402
    PipelineResult,
    load_signal,
    save_results,
)


from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402



def run_neurokit2(
    observed_eda: np.ndarray,
    sampling_rate_hz: float,
    amplitude_min_relative: float,
    cleaning_method: str = "neurokit",
    phasic_method: str = "highpass",
    phasic_cutoff_hz: float = 0.05,
    peaks_method: str = "neurokit",
    *,
    peak_counts: dict[str, int] | None = None,
) -> tuple[list[Detection], str, float]:
    """Trova le SCR; se richiesto, restituisce anche i conteggi nel dizionario."""

    import neurokit2 as nk

    started = time.perf_counter()
    cleaned = nk.eda_clean(
        observed_eda,
        sampling_rate=sampling_rate_hz,
        method=cleaning_method,
    )
    decomposed = nk.eda_phasic(
        cleaned,
        sampling_rate=sampling_rate_hz,
        method=phasic_method,
        cutoff=phasic_cutoff_hz,
    )
    peak_signals, info = nk.eda_peaks(
        decomposed["EDA_Phasic"],
        sampling_rate=sampling_rate_hz,
        method=peaks_method,
        amplitude_min=amplitude_min_relative,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000

    detections: list[Detection] = []
    for peak, amplitude in zip(info["SCR_Peaks"], info["SCR_Amplitude"], strict=True):
        if not np.isfinite(peak) or not float(peak).is_integer() or not 0 <= peak < len(observed_eda):
            continue
        sample = int(peak)
        value = float(amplitude) if np.isfinite(amplitude) and amplitude > 0 else None
        detections.append((len(detections) + 1, sample, sample / sampling_rate_hz, value))
    if peak_counts is not None:
        native_summary = nk.eda_intervalrelated(peak_signals, sampling_rate=sampling_rate_hz)
        peak_counts.update(
            native_scr_count=int(native_summary["SCR_Peaks_N"].iloc[0]),
            scr_peaks_count=len(info["SCR_Peaks"]),
            detections_count=len(detections),
            missing_amplitude_count=sum(event[3] is None for event in detections),
            excluded_peak_count=len(info["SCR_Peaks"]) - len(detections),
        )
    return detections, importlib.metadata.version("neurokit2"), elapsed_ms


def run_single_signal(
    database_path: Path,
    signal_id: int,
    output_directory: Path,
    amplitude_min_relative: float,
    cleaning_method: str = "neurokit",
    phasic_method: str = "highpass",
    phasic_cutoff_hz: float = 0.05,
    peaks_method: str = "neurokit",
) -> PipelineResult:
    """Esegue la prova e restituisce percorso, eventi, versione e tempo."""

    matplotlib_cache = output_directory / ".matplotlib"
    matplotlib_cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("MPLCONFIGDIR", str(matplotlib_cache))

    (
        observed_eda,
        _phasic_gt,
        sampling_rate_hz,
        scenario_code,
        _generation_id,
        ground_truth,
    ) = load_signal(database_path, signal_id)
    peak_counts: dict[str, int] = {}
    detections, version, elapsed_ms = run_neurokit2(
        observed_eda,
        sampling_rate_hz,
        amplitude_min_relative,
        cleaning_method,
        phasic_method,
        phasic_cutoff_hz,
        peaks_method,
        peak_counts=peak_counts,
    )
    pipeline = {
        "cleaning_method": cleaning_method,
        "phasic_method": phasic_method,
        "phasic_cutoff_hz": phasic_cutoff_hz,
        "peaks_method": peaks_method,
        "amplitude_min_relative": amplitude_min_relative,
        "missing_amplitude_policy": "retain_peak_for_matching",
        "native_count_field": "SCR_Peaks_N",
        "native_count_window": "full_signal",
        "timing_scope": "signal_processing_only",
    }
    # Questi valori descrivono i default della versione usata nel benchmark;
    # l'adapter non li passa come argomenti a NeuroKit2.
    if version == "0.2.13" and cleaning_method == "neurokit":
        pipeline["cleaning_filter_defaults"] = {
            "cutoff_hz": 3.0,
            "order": 4,
            "source": "neurokit2_default",
        }
    if version == "0.2.13" and phasic_method == "highpass":
        pipeline["phasic_filter_defaults"] = {
            "order": 2,
            "source": "neurokit2_default",
        }
    result_path = save_results(
        output_directory=output_directory,
        signal_id=signal_id,
        scenario_code=scenario_code,
        sampling_rate_hz=sampling_rate_hz,
        ground_truth=ground_truth,
        detections=detections,
        detection_origin="NEUROKIT2",
        tool_name="NeuroKit2",
        tool_version=version,
        elapsed_ms=elapsed_ms,
        pipeline=pipeline,
        events_filename="neurokit2_events.csv",
        native_scr_count=peak_counts["native_scr_count"],
        peak_counts=peak_counts,
    )

    print(
        f"Segnale {signal_id} ({scenario_code}): "
        f"GT={len(ground_truth)}, NeuroKit2={len(detections)}"
    )
    print(f"Risultati salvati in: {output_directory}")
    return PipelineResult(result_path, detections, version, elapsed_ms, peak_counts["native_scr_count"])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Esegue NeuroKit2 su un singolo segnale EDA."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--signal-id", type=int, default=1)
    parser.add_argument("--amplitude-min-relative", type=float, default=0.1)
    parser.add_argument("--output-directory", type=Path)
    arguments = parser.parse_args()

    output_directory = arguments.output_directory or (
        dataset_output_directory(arguments.database, "outputs", "tool_outputs")
        / "neurokit2" / "single_signal" / f"signal_{arguments.signal_id:04d}"
    )
    run_single_signal(
        database_path=arguments.database,
        signal_id=arguments.signal_id,
        output_directory=output_directory,
        amplitude_min_relative=arguments.amplitude_min_relative,
    )


if __name__ == "__main__":
    main()
