"""Genera i segnali mancanti e li registra nel database."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MATPLOTLIB_CONFIG_DIRECTORY = Path(tempfile.gettempdir()) / "smallDB_matplotlib"
MATPLOTLIB_CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(MATPLOTLIB_CONFIG_DIRECTORY))

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.edart_extended import (
    EDArt,
    EDArtExtended,
    SCREventGroundTruth,
)
from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    create_missing_generations,
    mark_generation_failed,
    pending_generation_ids,
    read_generation_parameters,
    save_generated_signal,
    retry_failed_generations,
)
from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, resolve_dataset_arguments, paths_from_database,
)
from eda_benchmark.data_management.dataset.dataset_versions import (
    prepare_dataset, read_manifest, update_manifest,
)
from eda_benchmark.data_management.dataset.scenario_workbook import DEFAULT_SCENARIOS_PATH
from eda_benchmark.data_management.dataset.export_ground_truth import export_ground_truth, DEFAULT_OUTPUT_PATH
from eda_benchmark.data_management.dataset.validate_dataset import validate_dataset


@dataclass(frozen=True, slots=True)
class StoredSignal:
    signal_id: int
    generation_id: int
    scenario_code: str
    samples: int
    scr_events: int
    artifacts: int
    effective_snr_db: float | None
    file_path: Path
    image_path: Path


def validate_components(components: dict[str, np.ndarray], expected_samples: int) -> None:
    for name, values in components.items():
        array = np.asarray(values)
        if array.ndim != 1 or len(array) != expected_samples:
            raise ValueError(
                f"{name}: forma {array.shape}; atteso vettore di {expected_samples} campioni."
            )
        if not np.all(np.isfinite(array)):
            raise ValueError(f"{name} contiene NaN o infinito.")


def validate_events(
    events: list[SCREventGroundTruth],
    scr_driver: np.ndarray,
    expected_samples: int,
) -> None:
    if len(events) != int(np.count_nonzero(scr_driver)):
        raise ValueError("Eventi ground truth e impulsi SCR non coincidono.")
    previous = -1
    for expected_number, event in enumerate(events, start=1):
        if event.numero_evento != expected_number or event.driver_sample <= previous:
            raise ValueError("Eventi SCR non ordinati o non numerati consecutivamente.")
        if event.onset_sample_gt != event.driver_sample:
            raise ValueError("onset_sample_gt deve coincidere con driver_sample.")
        if not 0 <= event.driver_sample < expected_samples:
            raise ValueError("Evento SCR fuori dai limiti del segnale.")
        if not event.driver_sample < event.peak_sample_gt < expected_samples:
            raise ValueError("Picco SCR non successivo al driver o fuori dal segnale.")
        if event.amplitude_gt_us <= 0 or not np.isfinite(event.amplitude_gt_us):
            raise ValueError("Ampiezza ground truth non valida.")
        previous = event.driver_sample


def calculate_effective_snr_db(phasic: np.ndarray, noise: np.ndarray) -> float | None:
    phasic_power = float(np.var(phasic, ddof=0))
    noise_power = float(np.var(noise, ddof=0))
    if phasic_power <= 0.0 or noise_power <= 0.0:
        return None
    return float(10.0 * np.log10(phasic_power / noise_power))


def save_signal_plot(
    image_path: Path,
    *,
    observed_eda: np.ndarray,
    phasic_gt: np.ndarray,
    sampling_frequency_hz: float,
    scenario_code: str,
    generation_id: int,
) -> None:
    """Salva un PNG con segnale osservato e componente fasica ground truth."""

    time_s = np.arange(len(observed_eda), dtype=float) / sampling_frequency_hz
    figure, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    figure.suptitle(f"{scenario_code} - generazione {generation_id}")

    axes[0].plot(time_s, observed_eda, color="#185FA5", linewidth=0.9)
    axes[0].set_title("Segnale EDA osservato")
    axes[0].set_ylabel("Conduttanza (µS)")

    axes[1].plot(time_s, phasic_gt, color="#D1495B", linewidth=0.9)
    axes[1].set_title("Componente fasica ground truth")
    axes[1].set_xlabel("Tempo (s)")
    axes[1].set_ylabel("Ampiezza (µS)")

    for axis in axes:
        axis.grid(True, color="#D9D9D9", linewidth=0.6, alpha=0.8)
        axis.margins(x=0)

    figure.tight_layout(rect=(0.0, 0.0, 1.0, 0.95))
    try:
        figure.savefig(image_path, format="png", dpi=150, bbox_inches="tight")
    finally:
        plt.close(figure)


def generate_and_store_signal(database_path: Path, generation_id: int) -> StoredSignal:
    database_path = database_path.resolve()

    temporary_path: Path | None = None
    final_path: Path | None = None
    temporary_image_path: Path | None = None
    final_image_path: Path | None = None
    file_moved = False
    image_moved = False
    try:
        parameters = read_generation_parameters(database_path, generation_id)
        np.random.seed(parameters.seed)
        # EDArt non offre una singola chiamata per tutte le combinazioni
        # rumore/artefatti. I componenti sono comunque prodotti esclusivamente
        # con le sue funzioni originali; l'estensione aggiunge solo gli eventi GT.
        snr_for_generation = (
            100.0 if parameters.snr_target_db is None else parameters.snr_target_db
        )
        phasic, noise, scr_driver, events = (
            EDArtExtended.gen_phasic_with_ground_truth(
                parameters.duration_s, parameters.lambda_scr_s,
                snr_for_generation, parameters.fs,
            )
        )
        if parameters.snr_target_db is None:
            noise = np.zeros_like(phasic)
        tonic = np.asarray(
            EDArt.gen_tonic(parameters.duration_s, parameters.fs), dtype=float
        )
        if parameters.lambda_art_s is None:
            artifact = np.zeros_like(phasic)
            artifact_driver = np.zeros_like(phasic)
        else:
            artifact_matrix, artifact_driver, _ = EDArt.gen_prob_states(
                parameters.lambda_art_s, parameters.duration_s, parameters.fs
            )
            artifact = np.sum(np.asarray(artifact_matrix, dtype=float), axis=1)
            artifact_driver = np.asarray(artifact_driver, dtype=float)
        observed = tonic + phasic + noise + artifact
        components = {
            "observed_eda": np.asarray(observed), "tonic_gt": np.asarray(tonic),
            "phasic_gt": np.asarray(phasic), "scr_driver": np.asarray(scr_driver),
            "noise": np.asarray(noise), "artifact": np.asarray(artifact),
            "artifact_driver": np.asarray(artifact_driver),
        }
        expected_samples = int(parameters.duration_s * parameters.fs)
        validate_components(components, expected_samples)
        validate_events(events, components["scr_driver"], expected_samples)
        artifact_count = int(np.count_nonzero(components["artifact_driver"]))
        effective_snr = calculate_effective_snr_db(
            components["phasic_gt"], components["noise"]
        )

        signals_directory = database_path.parent / "signals"
        images_directory = database_path.parent / "plots"
        signals_directory.mkdir(parents=True, exist_ok=True)
        images_directory.mkdir(parents=True, exist_ok=True)
        file_name = f"signal_generation_{generation_id:06d}.npz"
        image_name = f"signal_generation_{generation_id:06d}.png"
        final_path = signals_directory / file_name
        temporary_path = signals_directory / f".{file_name}.tmp"
        final_image_path = images_directory / image_name
        temporary_image_path = images_directory / f".{image_name}.tmp"
        if any(path.exists() for path in (
            final_path, temporary_path, final_image_path, temporary_image_path
        )):
            raise FileExistsError(
                f"File segnale o immagine gia' presente per generazione {generation_id}."
            )
        with temporary_path.open("xb") as stream:
            np.savez_compressed(stream, **components)
        save_signal_plot(
            temporary_image_path,
            observed_eda=components["observed_eda"],
            phasic_gt=components["phasic_gt"],
            sampling_frequency_hz=parameters.fs,
            scenario_code=parameters.scenario_code,
            generation_id=generation_id,
        )
        temporary_path.replace(final_path)
        file_moved = True
        temporary_image_path.replace(final_image_path)
        image_moved = True
        relative_path = final_path.relative_to(database_path.parent).as_posix()
        relative_image_path = final_image_path.relative_to(database_path.parent).as_posix()

        signal_id = save_generated_signal(
            database_path, generation_id, expected_samples,
            relative_path, relative_image_path,
            [(event.numero_evento, event.driver_sample, event.onset_sample_gt,
              event.peak_sample_gt, event.amplitude_gt_us) for event in events],
            effective_snr, artifact_count,
        )

        return StoredSignal(signal_id, generation_id, parameters.scenario_code,
                            expected_samples, len(events), artifact_count,
                            effective_snr, final_path, final_image_path)
    except Exception as error:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
        if file_moved and final_path is not None and final_path.exists():
            final_path.unlink()
        if temporary_image_path is not None and temporary_image_path.exists():
            temporary_image_path.unlink()
        if image_moved and final_image_path is not None and final_image_path.exists():
            final_image_path.unlink()
        try:
            mark_generation_failed(database_path, generation_id, error)
        except (sqlite3.Error, FileNotFoundError):
            pass
        raise


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera i segnali EDA mancanti.")
    add_dataset_arguments(parser)
    parser.add_argument("--scenarios", type=Path, help="Excel degli scenari; predefinito: config/Scenari.xlsx.")
    parser.add_argument(
        "--generation-id", type=int,
        help="Genera solo questo ID; se omesso crea ed esegue tutte le generazioni mancanti.",
    )
    arguments = parser.parse_args()
    if arguments.dataset is not None or arguments.database is not None:
        if arguments.scenarios is not None:
            parser.error("--scenarios crea una nuova versione; per --dataset si usano le impostazioni salvate.")
        return resolve_dataset_arguments(parser, arguments)
    if arguments.generation_id is not None:
        parser.error("Per --generation-id indicare --dataset o --database.")
    return arguments


def main() -> None:
    arguments = parse_arguments()
    if arguments.database is None:
        paths, created = prepare_dataset(arguments.scenarios or DEFAULT_SCENARIOS_PATH)
        database_path = paths.database
        print(f"Dataset {'creato' if created else 'selezionato'}: {paths.name}.", flush=True)
    else:
        database_path = arguments.database.resolve()
        paths = paths_from_database(database_path)
    output_path = paths.outputs / "Ground_Truth_SCR.xlsx" if paths else DEFAULT_OUTPUT_PATH
    if paths and read_manifest(paths)["status"] == "COMPLETATO" and arguments.generation_id is None:
        if not output_path.is_file():
            export_ground_truth(database_path, output_path)
        print(f"{paths.name} gia' completo. Nessuna nuova generazione. GT: {output_path}")
        return
    if arguments.generation_id is not None:
        # Una richiesta su un ID già completato non deve cambiare lo stato del dataset.
        read_generation_parameters(database_path, arguments.generation_id)
    lock_path = paths.directory / ".generation.lock" if paths else None
    if lock_path:
        try:
            with lock_path.open("x", encoding="utf-8") as stream:
                stream.write(str(os.getpid()))
        except FileExistsError as error:
            raise RuntimeError(f"{paths.name}: generazione gia' in corso (.generation.lock presente).") from error
    try:
        if paths:
            update_manifest(paths, status="GENERAZIONE_IN_CORSO")
            retry_failed_generations(database_path)
        generate_pending_signals(database_path, arguments.generation_id)
        if arguments.generation_id is None:
            validate_dataset(database_path)
        export_ground_truth(database_path, output_path)
        if paths and arguments.generation_id is None:
            # Ogni nuovo dataset dispone anche delle configurazioni per i tool.
            from eda_benchmark.data_management.benchmark.init_tool_database import initialize_tool_database
            from eda_benchmark.data_management.benchmark.insert_tool_configurations import insert_tool_configurations
            from eda_benchmark.data_management.benchmark.insert_matching_configuration import insert_matching_configuration
            initialize_tool_database(database_path)
            insert_tool_configurations(database_path)
            insert_matching_configuration(database_path)
            update_manifest(paths, status="COMPLETATO", error=None)
        elif paths:
            update_manifest(paths, status="PARZIALE", error=None)
        print(f"Ground truth esportata: {output_path}", flush=True)
    except Exception as error:
        if paths:
            update_manifest(paths, status="FALLITO", error=str(error))
        raise
    finally:
        if lock_path:
            lock_path.unlink(missing_ok=True)


def generate_pending_signals(database_path: Path, generation_id: int | None = None) -> None:
    if generation_id is None:
        created = create_missing_generations(database_path)
        generation_ids = pending_generation_ids(database_path)
        print(f"Generazioni create: {len(created)}; da eseguire: {len(generation_ids)}.")
    else:
        generation_ids = [generation_id]

    completed = 0
    for generation_id in generation_ids:
        stored = generate_and_store_signal(database_path, generation_id)
        completed += 1
        print(
            f"[{completed}/{len(generation_ids)}] {stored.scenario_code}: "
            f"{stored.scr_events} SCR, {stored.artifacts} artefatti."
        )
    print(f"Generazioni completate in questa esecuzione: {completed}.")


if __name__ == "__main__":
    main()
