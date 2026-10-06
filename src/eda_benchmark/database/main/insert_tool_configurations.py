"""Inserimento idempotente delle configurazioni Ledalab e NeuroKit2."""

from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
from contextlib import closing
from importlib.metadata import version
from pathlib import Path
from typing import Any

try:
    from .init_tool_database import DEFAULT_DATABASE_PATH, connect
except ImportError:  # Consente anche l'esecuzione diretta dello script.
    from init_tool_database import DEFAULT_DATABASE_PATH, connect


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


DATABASE_COLUMNS = (
    "nome_configurazione",
    "versione_tool",
    "algoritmo",
    "frequenza_campionamento_hz",
    "campo_picco",
    "campo_ampiezza",
    "parametri_json",
    "ambiente_json",
    "note",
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
    """Inserisce le configurazioni senza duplicarle o sovrascriverle."""

    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(
            f"Database non trovato: {database_path}. "
            "Eseguire prima init_tool_database.py."
        )

    created = 0
    existing = 0
    configurations = tool_configurations(matlab_executable)

    with closing(connect(database_path)) as connection, connection:
        tool_ids = {
            code: tool_id
            for tool_id, code in connection.execute(
                "SELECT id_tool, codice_tool FROM tool_eda"
            )
        }

        for configuration in configurations:
            tool_code = configuration["codice_tool"]
            if tool_code not in tool_ids:
                raise RuntimeError(f"Tool non registrato: {tool_code}.")

            tool_id = tool_ids[tool_code]
            requested = _database_values(configuration)
            stored = connection.execute(
                f"SELECT {', '.join(DATABASE_COLUMNS)} "
                "FROM configurazione_tool "
                "WHERE id_tool = ? AND nome_configurazione = ?",
                (tool_id, configuration["nome_configurazione"]),
            ).fetchone()

            if stored is not None:
                if stored != requested:
                    raise ValueError(
                        f"La configurazione {configuration['nome_configurazione']} "
                        "esiste con valori diversi."
                    )
                existing += 1
                continue

            columns = ("id_tool",) + DATABASE_COLUMNS
            placeholders = ", ".join("?" for _ in columns)
            connection.execute(
                f"INSERT INTO configurazione_tool ({', '.join(columns)}) "
                f"VALUES ({placeholders})",
                (tool_id,) + requested,
            )
            created += 1

    return created, existing


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Registra le configurazioni correnti di Ledalab e NeuroKit2."
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--matlab", default="matlab")
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    new_count, old_count = insert_tool_configurations(
        arguments.database,
        arguments.matlab,
    )
    print(f"Configurazioni create: {new_count}; gia' presenti: {old_count}.")
