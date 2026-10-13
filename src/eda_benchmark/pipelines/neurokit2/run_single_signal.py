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

from eda_benchmark.pipelines.common_tool.common_tool import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    PROJECT_ROOT,
    PipelineResult,
    load_signal,
    save_results,
)


from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402

DEFAULT_OUTPUT_ROOT = dataset_output_directory(DEFAULT_DATABASE_PATH, "outputs", "tool_outputs") / "neurokit2" / "single_signal"


def run_neurokit2(
    observed_eda: np.ndarray,
    sampling_rate_hz: float,
    amplitude_min_relative: float,
    cleaning_method: str = "neurokit",
    phasic_method: str = "highpass",
    phasic_cutoff_hz: float = 0.05,
    peaks_method: str = "neurokit",
) -> tuple[list[tuple[int, int, float, float]], str, float]:
    """Pulisce il segnale, estrae la parte fasica e trova i picchi SCR."""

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
    _, info = nk.eda_peaks(
        decomposed["EDA_Phasic"],
        sampling_rate=sampling_rate_hz,
        method=peaks_method,
        amplitude_min=amplitude_min_relative,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000

    # Una tupla contiene: numero evento, campione e tempo del picco, ampiezza.
    # NeuroKit2 mantiene in ``SCR_Peaks`` anche l'eventuale picco precedente
    # al primo onset; per quel picco ``SCR_Amplitude`` vale NaN. Non e' un
    # evento completo picco-onset e non puo' contribuire alle metriche di
    # ampiezza, quindi viene escluso in modo esplicito.
    detections = [
        (
            event_number,
            int(peak_sample),
            int(peak_sample) / sampling_rate_hz,
            float(amplitude_us),
        )
        for event_number, (peak_sample, amplitude_us) in enumerate(
            (
                (peak_sample, amplitude_us)
                for peak_sample, amplitude_us in zip(
                    info["SCR_Peaks"], info["SCR_Amplitude"], strict=True
                )
                if np.isfinite(amplitude_us) and amplitude_us > 0
            ),
            start=1,
        )
    ]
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
    detections, version, elapsed_ms = run_neurokit2(
        observed_eda,
        sampling_rate_hz,
        amplitude_min_relative,
        cleaning_method,
        phasic_method,
        phasic_cutoff_hz,
        peaks_method,
    )
    pipeline = {
        "cleaning_method": cleaning_method,
        "phasic_method": phasic_method,
        "phasic_cutoff_hz": phasic_cutoff_hz,
        "peaks_method": peaks_method,
        "amplitude_min_relative": amplitude_min_relative,
        "missing_amplitude_policy": "exclude_peak",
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
    )

    print(
        f"Segnale {signal_id} ({scenario_code}): "
        f"GT={len(ground_truth)}, NeuroKit2={len(detections)}"
    )
    print(f"Risultati salvati in: {output_directory}")
    return PipelineResult(result_path, detections, version, elapsed_ms)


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
