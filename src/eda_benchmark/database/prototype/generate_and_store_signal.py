"""Genera i segnali mancanti e li registra nel database."""

from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

MATPLOTLIB_CONFIG_DIRECTORY = Path(tempfile.gettempdir()) / "smallDB_matplotlib"
MATPLOTLIB_CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("MPLCONFIGDIR", str(MATPLOTLIB_CONFIG_DIRECTORY))

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt  # noqa: E402

from edart_extended import (
    EDArt,
    EDArtExtended,
    SCREventGroundTruth,
)
from init_database import DEFAULT_DATABASE_PATH, connect


@dataclass(frozen=True, slots=True)
class GenerationParameters:
    generation_id: int
    scenario_code: str
    seed: int
    duration_s: float
    fs: float
    lambda_scr_s: float
    lambda_art_s: float | None
    snr_target_db: float | None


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
    checksum_sha256: str


def create_missing_generations(database_path: Path) -> list[int]:
    """Crea righe IN_CORSO fino al numero previsto per ogni scenario."""

    created_ids: list[int] = []
    with connect(database_path) as connection:
        configurations = connection.execute(
            "SELECT id_config_edart, numero_segnali_previsti "
            "FROM configurazione_edart ORDER BY id_config_edart"
        ).fetchall()
        if not configurations:
            raise RuntimeError("Nessuna configurazione: eseguire insert_configurations.py.")

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for configuration_id, planned in configurations:
            existing_indices = {
                int(row[0]) for row in connection.execute(
                    "SELECT indice_generazione FROM generazione WHERE id_config_edart = ?",
                    (configuration_id,),
                )
            }
            for index in range(1, int(planned) + 1):
                if index in existing_indices:
                    continue
                seed = int(configuration_id) * 1_000_000 + index
                cursor = connection.execute(
                    """
                    INSERT INTO generazione (
                        id_config_edart, indice_generazione, seed, data_generazione, stato
                    ) VALUES (?, ?, ?, ?, 'IN_CORSO')
                    """,
                    (configuration_id, index, seed, now),
                )
                created_ids.append(int(cursor.lastrowid))
    return created_ids


def pending_generation_ids(database_path: Path) -> list[int]:
    with connect(database_path) as connection:
        return [
            int(row[0]) for row in connection.execute(
                """
                SELECT g.id_generazione
                FROM generazione AS g
                LEFT JOIN segnale_eda AS s ON s.id_generazione = g.id_generazione
                WHERE g.stato = 'IN_CORSO' AND s.id_segnale IS NULL
                ORDER BY g.id_generazione
                """
            )
        ]


def read_generation_parameters(database_path: Path, generation_id: int) -> GenerationParameters:
    with connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT g.id_generazione, c.codice_scenario, g.seed, g.stato,
                   c.durata_s, c.frequenza_campionamento_hz,
                   c.lambda_scr_s, c.lambda_art_s, c.snr_target_db
            FROM generazione AS g
            JOIN configurazione_edart AS c USING (id_config_edart)
            WHERE g.id_generazione = ?
            """,
            (generation_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Generazione {generation_id} non trovata.")
        if row[3] != "IN_CORSO":
            raise ValueError(f"Generazione {generation_id} in stato {row[3]!r}.")
        values = list(row)
        return GenerationParameters(
            generation_id=int(values[0]), scenario_code=str(values[1]), seed=int(values[2]),
            duration_s=float(values[4]), fs=float(values[5]),
            lambda_scr_s=float(values[6]),
            lambda_art_s=None if values[7] is None else float(values[7]),
            snr_target_db=None if values[8] is None else float(values[8]),
        )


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
        if event.peak_sample_gt <= event.driver_sample:
            raise ValueError("Picco SCR non successivo al driver.")
        if event.amplitude_gt_us <= 0 or not np.isfinite(event.amplitude_gt_us):
            raise ValueError("Ampiezza ground truth non valida.")
        previous = event.driver_sample


def calculate_effective_snr_db(phasic: np.ndarray, noise: np.ndarray) -> float | None:
    phasic_power = float(np.var(phasic, ddof=0))
    noise_power = float(np.var(noise, ddof=0))
    if phasic_power <= 0.0 or noise_power <= 0.0:
        return None
    return float(10.0 * np.log10(phasic_power / noise_power))


def sha256_file(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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


def mark_generation_failed(database_path: Path, generation_id: int, error: Exception) -> None:
    with connect(database_path) as connection:
        connection.execute(
            """
            UPDATE generazione
            SET stato = 'FALLITA', snr_effettivo_db = NULL,
                numero_scr_effettivo = NULL, numero_artefatti_effettivo = NULL,
                messaggio_errore = ?
            WHERE id_generazione = ? AND stato = 'IN_CORSO'
            """,
            (f"{type(error).__name__}: {error}", generation_id),
        )


def generate_and_store_signal(database_path: Path, generation_id: int) -> StoredSignal:
    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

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
        result = (observed, tonic, phasic, scr_driver, noise, artifact,
                  artifact_driver, events)
        observed, tonic, phasic, scr_driver, noise, artifact, artifact_driver, events = result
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
        if parameters.snr_target_db is None and effective_snr is not None:
            raise ValueError("SNR deve essere NULL quando il rumore e' assente.")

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
        checksum = sha256_file(final_path)
        relative_path = final_path.relative_to(database_path.parent).as_posix()
        relative_image_path = final_image_path.relative_to(database_path.parent).as_posix()

        with connect(database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO segnale_eda (
                    id_generazione, numero_campioni, formato_dati,
                    percorso_file, percorso_immagine, checksum_sha256
                ) VALUES (?, ?, 'NPZ_COMPRESSO', ?, ?, ?)
                """,
                (generation_id, expected_samples, relative_path,
                 relative_image_path, checksum),
            )
            signal_id = int(cursor.lastrowid)
            connection.executemany(
                """
                INSERT INTO evento_scr_gt (
                    id_segnale, numero_evento, driver_sample, onset_sample_gt,
                    peak_sample_gt, amplitude_gt_us
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [(signal_id, event.numero_evento, event.driver_sample,
                  event.onset_sample_gt, event.peak_sample_gt, event.amplitude_gt_us)
                 for event in events],
            )
            updated = connection.execute(
                """
                UPDATE generazione
                SET snr_effettivo_db = ?, numero_scr_effettivo = ?,
                    numero_artefatti_effettivo = ?, stato = 'COMPLETATA',
                    messaggio_errore = NULL
                WHERE id_generazione = ? AND stato = 'IN_CORSO'
                """,
                (effective_snr, len(events), artifact_count, generation_id),
            )
            if updated.rowcount != 1:
                raise RuntimeError(f"Impossibile completare la generazione {generation_id}.")

        return StoredSignal(signal_id, generation_id, parameters.scenario_code,
                            expected_samples, len(events), artifact_count,
                            effective_snr, final_path, final_image_path, checksum)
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
        except sqlite3.Error:
            pass
        raise


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera i segnali EDA mancanti.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--generation-id", type=int,
        help="Genera solo questo ID; se omesso crea ed esegue tutte le generazioni mancanti.",
    )
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    database_path = arguments.database.resolve()
    if arguments.generation_id is None:
        created = create_missing_generations(database_path)
        generation_ids = pending_generation_ids(database_path)
        print(f"Generazioni create: {len(created)}; da eseguire: {len(generation_ids)}.")
    else:
        generation_ids = [arguments.generation_id]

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
