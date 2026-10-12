"""Inserimento idempotente delle configurazioni Ledalab e NeuroKit2."""

from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import sys
from importlib.metadata import version
from pathlib import Path
from typing import Any

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, parse_dataset_arguments, scoped_output,
)
from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    TOOL_CONFIGURATION_COLUMNS as DATABASE_COLUMNS,
    save_tool_configurations,
    load_scenario_sampling_rates,
)

SAMPLING_RATE_HZ = 32.0


def _common_environment() -> dict[str, str]:
    return {
        "operating_system": platform.system(),
        "operating_system_release": platform.release(),
        "operating_system_version": platform.version(),
        "architecture": platform.machine(),
        "processor": platform.processor(),
    }


def _matlab_release(executable: str) -> str | None:
    resolved = shutil.which(executable)
    if resolved is None:
        candidate = Path(executable)
        resolved = str(candidate.resolve()) if candidate.is_file() else None
    if resolved is None:
        return None

    for part in Path(resolved).parts:
        if re.fullmatch(r"R\d{4}[ab]", part, flags=re.IGNORECASE):
            return part.upper()
    return None


def tool_configurations(matlab_executable: str = "matlab") -> tuple[dict[str, Any], ...]:
    common_environment = _common_environment()
    neurokit_version = version("neurokit2")

    return (
        {
            "codice_tool": "NEUROKIT2",
            "nome_configurazione": "NK2_NEUROKIT_HIGHPASS_PEAKS_AMPREL_0_1",
            "versione_tool": neurokit_version,
            "algoritmo": "NEUROKIT_HIGHPASS_NEUROKIT_PEAKS",
            "frequenza_campionamento_hz": SAMPLING_RATE_HZ,
            "campo_picco": "SCR_Peaks",
            "campo_ampiezza": "SCR_Amplitude",
            "parametri_json": {
                "input_component": "observed_eda",
                "resampling": False,
                "cleaning": {
                    "method": "neurokit",
                    "filter_type": "butterworth_lowpass",
                    "cutoff_hz": 3.0,
                    "order": 4,
                },
                "phasic": {
                    "method": "highpass",
                    "filter_type": "butterworth",
                    "cutoff_hz": 0.05,
                    "order": 2,
                },
                "peaks": {
                    "method": "neurokit",
                    "amplitude_min_relative": 0.1,
                    "missing_amplitude_policy": "exclude_peak",
                },
                "source_indexing": "zero_based",
                "stored_indexing": "zero_based",
            },
            "ambiente_json": common_environment
            | {
                "execution_mode": "python_local",
                "python_implementation": platform.python_implementation(),
                "python_version": platform.python_version(),
                "packages": {
                    "neurokit2": neurokit_version,
                    "numpy": version("numpy"),
                    "scipy": version("scipy"),
                },
            },
            "note": (
                "Pipeline nativa predefinita di NeuroKit2 0.2.13 usata "
                "nella prima sperimentazione."
            ),
        },
        {
            "codice_tool": "LEDALAB",
            "nome_configurazione": "LEDALAB_TTP_AMPABS_0_01_US",
            "versione_tool": "V3.4.9",
            "algoritmo": "TTP",
            "frequenza_campionamento_hz": SAMPLING_RATE_HZ,
            "campo_picco": "trough2peakAnalysis.peaktime_idx",
            "campo_ampiezza": "trough2peakAnalysis.amp",
            "parametri_json": {
                "input_component": "observed_eda",
                "input_format": "text_time_conductance",
                "analysis_method": "none",
                "explicit_filter": None,
                "downsampling_factor": 1,
                "explicit_smoothing": None,
                "internal_ttp_smoothing": {
                    "method": "adaptive_gaussian",
                    "max_window_s": 1.0,
                    "error_criterion": 0.00001,
                },
                "amplitude_min_us": 0.01,
                "amplitude_threshold_stage": "post_detection",
                "source_indexing": "one_based",
                "stored_indexing": "zero_based",
            },
            "ambiente_json": common_environment
            | {
                "execution_mode": "matlab_batch",
                "matlab_release": _matlab_release(matlab_executable),
                "python_orchestrator_version": platform.python_version(),
                "adapter": "run_ledalab_ttp.m",
            },
            "note": (
                "TTP con impostazioni batch predefinite di Ledalab 3.49 e "
                "soglia di esportazione predefinita pari a 0.01 uS."
            ),
        },
        {
            "codice_tool": "LEDALAB",
            "nome_configurazione": "LEDALAB_CDA_AMPABS_0_01_US_OPT2",
            "versione_tool": "V3.4.9",
            "algoritmo": "CDA",
            "frequenza_campionamento_hz": SAMPLING_RATE_HZ,
            "campo_picco": "analysis.peakTime",
            "campo_ampiezza": "analysis.amp",
            "parametri_json": {
                "input_component": "observed_eda",
                "input_format": "text_time_conductance",
                "analysis_method": "CDA",
                "explicit_filter": None,
                "downsampling_factor": 1,
                "explicit_smoothing": None,
                "optimize_initial_values": 2,
                "default_tau_s": [1.0, 3.75],
                "driver_smoothing_window_s": 0.2,
                "tonic_grid_size_s": 10.0,
                "internal_preanalysis": {
                    "max_samples": 3000,
                    "minimum_sampling_rate_hz": 4.0,
                    "final_analysis_at_full_resolution": True,
                },
                "amplitude_min_us": 0.01,
                "amplitude_threshold_stage": "post_decomposition",
                "peak_semantics": "reconvolved_scr_peak",
                "excluded_peak_field": "analysis.impulsePeakTime",
                "duplicate_peak_policy": "keep_largest_amplitude_per_sample",
                "source_indexing": "time_in_seconds",
                "stored_indexing": "zero_based",
            },
            "ambiente_json": common_environment
            | {
                "execution_mode": "matlab_batch",
                "matlab_release": _matlab_release(matlab_executable),
                "python_orchestrator_version": platform.python_version(),
                "adapter": "run_ledalab_cda.m",
            },
            "note": (
                "CDA con ottimizzazione Ledalab predefinita su 2 valori "
                "iniziali. Il matching usa il picco della SCR ricostruita "
                "(analysis.peakTime), non il picco del driver. Soglia di "
                "ampiezza pari a 0.01 uS."
            ),
        },
    )


def _database_values(configuration: dict[str, Any]) -> tuple[Any, ...]:
    values = []
    for column in DATABASE_COLUMNS:
        value = configuration[column]
        if column.endswith("_json"):
            value = json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        values.append(value)
    return tuple(values)


def insert_tool_configurations(
    database_path: Path,
    matlab_executable: str = "matlab",
) -> tuple[int, int]:
    """Prepara i parametri dei tool e li registra senza sovrascriverli."""

    configurations = []
    rates = load_scenario_sampling_rates(database_path) or [SAMPLING_RATE_HZ]
    for rate in rates:
        for configuration in tool_configurations(matlab_executable):
            configuration["frequenza_campionamento_hz"] = rate
            if rate != SAMPLING_RATE_HZ:
                configuration["nome_configurazione"] += f"_FS_{rate:g}_HZ"
            configurations.append((configuration["codice_tool"], configuration["nome_configurazione"],
                                   _database_values(configuration)))
    return save_tool_configurations(database_path, configurations)


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Registra le configurazioni correnti di Ledalab e NeuroKit2."
    )
    add_dataset_arguments(parser)
    parser.add_argument("--matlab", default="matlab")
    return parse_dataset_arguments(parser)


if __name__ == "__main__":
    arguments = parse_arguments()
    new_count, old_count = insert_tool_configurations(
        arguments.database,
        arguments.matlab,
    )
    print(f"Configurazioni create: {new_count}; gia' presenti: {old_count}.")
