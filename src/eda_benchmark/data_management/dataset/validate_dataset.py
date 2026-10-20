"""Validazione di sola lettura del dataset EDA completo."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    load_dataset_validation_data,
)


EXPECTED_KEYS = {
    "observed_eda", "tonic_gt", "phasic_gt", "scr_driver",
    "noise", "artifact", "artifact_driver",
}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_dataset(database_path: Path) -> dict[str, int]:
    database_path = database_path.resolve()
    base_directory = database_path.parent.resolve()
    data = load_dataset_validation_data(database_path)
    configurations = data["configurations"]
    _require(bool(configurations), "Il database non contiene scenari.")
    expected_generations = sum(row[2] for row in configurations)
    config_by_id = {row[0]: row for row in configurations}

    generations = data["generations"]
    _require(len(generations) == expected_generations,
             f"Generazioni trovate: {len(generations)}; attese: {expected_generations}.")
    _require(all(row[3] == "COMPLETATA" for row in generations),
             "Esistono generazioni non completate.")
    _require(all(row[7] is not None for row in generations),
             "Esistono generazioni senza segnale.")
    _require(not data["foreign_key_violations"],
             "PRAGMA foreign_key_check ha rilevato violazioni.")

    indices: dict[int, list[int]] = defaultdict(list)
    events_by_signal: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for signal_id, driver, peak in data["events"]:
        events_by_signal[int(signal_id)].append((int(driver), int(peak)))

    for generation in generations:
        (generation_id, config_id, index, _, effective_snr, scr_count,
         artifact_count, signal_id, samples, relative_file,
         relative_image) = generation
        config = config_by_id[config_id]
        (_, code, _, fs, target_snr, lambda_art) = config
        indices[config_id].append(index)

        _require(samples == 3840, f"Generazione {generation_id}: campioni {samples}.")
        _require(scr_count >= 0, f"{code}: conteggio SCR negativo.")
        _require(artifact_count >= 0, f"{code}: conteggio artefatti negativo.")
        if target_snr is None or scr_count == 0:
            _require(effective_snr is None, f"{code}: SNR dovrebbe essere NULL.")
        else:
            _require(effective_snr is not None and abs(effective_snr - target_snr) <= 1.0,
                     f"{code}: SNR effettivo {effective_snr} lontano dal target.")

        file_path = (base_directory / relative_file).resolve()
        _require(file_path.is_relative_to(base_directory), "Percorso NPZ fuori dal dataset.")
        _require(file_path.is_file(), f"File mancante: {file_path}")
        with np.load(file_path) as data:
            _require(set(data.files) == EXPECTED_KEYS,
                     f"Chiavi NPZ errate in {file_path.name}.")
            arrays = {name: np.asarray(data[name]) for name in EXPECTED_KEYS}
        for name, array in arrays.items():
            _require(array.shape == (3840,) and np.all(np.isfinite(array)),
                     f"{file_path.name}/{name}: forma o valori non validi.")
        reconstructed = (arrays["tonic_gt"] + arrays["phasic_gt"]
                         + arrays["noise"] + arrays["artifact"])
        _require(np.allclose(arrays["observed_eda"], reconstructed),
                 f"{file_path.name}: observed_eda non coincide con le componenti.")
        _require(int(np.count_nonzero(arrays["scr_driver"])) == scr_count,
                 f"{file_path.name}: conteggio driver SCR errato.")
        _require(int(np.count_nonzero(arrays["artifact_driver"])) == artifact_count,
                 f"{file_path.name}: conteggio driver artefatti errato.")
        if scr_count == 0:
            # Senza impulsi SCR, EDArt produce fasica nulla e rumore nullo
            # (la sua ampiezza dipende dalla varianza fasica); SNR non definito.
            _require(np.count_nonzero(arrays["phasic_gt"]) == 0
                     and np.count_nonzero(arrays["noise"]) == 0,
                     f"{file_path.name}: fasica o rumore non nulli senza SCR.")
        if target_snr is None:
            _require(np.count_nonzero(arrays["noise"]) == 0,
                     f"{file_path.name}: rumore presente ma disabilitato.")
        if lambda_art is None:
            _require(np.count_nonzero(arrays["artifact"]) == 0,
                     f"{file_path.name}: artefatti presenti ma disabilitati.")

        _require(relative_image is not None,
                 f"Generazione {generation_id}: percorso immagine assente.")
        image_path = (base_directory / relative_image).resolve()
        _require(image_path.is_relative_to(base_directory),
                 "Percorso immagine fuori dal dataset.")
        _require(image_path.is_file(), f"Immagine mancante: {image_path}")
        with Image.open(image_path) as image:
            _require(image.format == "PNG", f"Formato immagine non PNG: {image_path}")
            _require(image.width >= 1200 and image.height >= 700,
                     f"Risoluzione insufficiente: {image_path}")
            image.verify()

        events = events_by_signal[signal_id]
        _require(len(events) == scr_count, f"{code}: righe evento incoerenti.")
        _require(
            all(0 <= driver < peak < samples for driver, peak in events),
            f"{code}: driver o picco ground truth fuori dai limiti del segnale.",
        )

    for config_id, config in config_by_id.items():
        expected = list(range(1, config[2] + 1))
        _require(sorted(indices[config_id]) == expected,
                 f"Indici di generazione non consecutivi per config {config_id}.")

    return {"configurazioni": len(configurations),
            "generazioni": len(generations), "segnali": len(generations)}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Valida il dataset EDA completo.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    result = validate_dataset(parse_arguments().database)
    print("Dataset valido:", ", ".join(f"{key}={value}" for key, value in result.items()))
