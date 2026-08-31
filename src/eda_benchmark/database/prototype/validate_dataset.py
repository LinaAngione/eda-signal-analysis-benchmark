"""Validazione di sola lettura del dataset EDA completo."""

from __future__ import annotations

import argparse
import hashlib
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from init_database import DEFAULT_DATABASE_PATH, connect


EXPECTED_KEYS = {
    "observed_eda", "tonic_gt", "phasic_gt", "scr_driver",
    "noise", "artifact", "artifact_driver",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def validate_dataset(database_path: Path) -> dict[str, int]:
    database_path = database_path.resolve()
    base_directory = database_path.parent.resolve()
    with connect(database_path) as connection:
        configurations = connection.execute(
            """
            SELECT id_config_edart, codice_scenario, numero_segnali_previsti,
                   frequenza_campionamento_hz, snr_target_db, lambda_art_s
            FROM configurazione_edart ORDER BY id_config_edart
            """
        ).fetchall()
        _require(len(configurations) == 10, f"Configurazioni trovate: {len(configurations)}")
        _require(sum(row[2] for row in configurations) == 100, "Il totale previsto non e' 100.")
        config_by_id = {row[0]: row for row in configurations}

        generations = connection.execute(
            """
            SELECT g.id_generazione, g.id_config_edart, g.indice_generazione,
                   g.stato, g.snr_effettivo_db, g.numero_scr_effettivo,
                   g.numero_artefatti_effettivo, s.id_segnale,
                   s.numero_campioni, s.percorso_file, s.percorso_immagine,
                   s.checksum_sha256
            FROM generazione AS g
            LEFT JOIN segnale_eda AS s USING (id_generazione)
            ORDER BY g.id_generazione
            """
        ).fetchall()
        _require(len(generations) == 100, f"Generazioni trovate: {len(generations)}")
        _require(all(row[3] == "COMPLETATA" for row in generations),
                 "Esistono generazioni non completate.")
        _require(all(row[7] is not None for row in generations),
                 "Esistono generazioni senza segnale.")
        _require(not connection.execute("PRAGMA foreign_key_check").fetchall(),
                 "PRAGMA foreign_key_check ha rilevato violazioni.")

        indices: dict[int, list[int]] = defaultdict(list)
        events_by_signal: dict[int, list[int]] = defaultdict(list)
        for signal_id, driver in connection.execute(
            "SELECT id_segnale, driver_sample FROM evento_scr_gt "
            "ORDER BY id_segnale, numero_evento"
        ):
            events_by_signal[int(signal_id)].append(int(driver))

        for generation in generations:
            (generation_id, config_id, index, _, effective_snr, scr_count,
             artifact_count, signal_id, samples, relative_file,
             relative_image, checksum) = generation
            config = config_by_id[config_id]
            (_, code, _, fs, target_snr, lambda_art) = config
            indices[config_id].append(index)

            _require(samples == 3840, f"Generazione {generation_id}: campioni {samples}.")
            _require(scr_count >= 1, f"{code}: nessuna SCR generata.")
            _require(artifact_count >= 0, f"{code}: conteggio artefatti negativo.")
            if target_snr is None:
                _require(effective_snr is None, f"{code}: SNR dovrebbe essere NULL.")
            else:
                _require(effective_snr is not None and abs(effective_snr - target_snr) <= 1.0,
                         f"{code}: SNR effettivo {effective_snr} lontano dal target.")

            file_path = (base_directory / relative_file).resolve()
            _require(file_path.is_relative_to(base_directory), "Percorso NPZ fuori dal dataset.")
            _require(file_path.is_file(), f"File mancante: {file_path}")
            _require(_sha256(file_path) == checksum, f"Checksum errato: {file_path.name}")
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

            drivers = events_by_signal[signal_id]
            _require(len(drivers) == scr_count, f"{code}: righe evento incoerenti.")

        for config_id, found_indices in indices.items():
            expected = list(range(1, config_by_id[config_id][2] + 1))
            _require(found_indices == expected,
                     f"Indici di generazione non consecutivi per config {config_id}.")

    return {"configurazioni": 10, "generazioni": 100, "segnali": 100}


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Valida il dataset EDA completo.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    return parser.parse_args()


if __name__ == "__main__":
    result = validate_dataset(parse_arguments().database)
    print("Dataset valido:", ", ".join(f"{key}={value}" for key, value in result.items()))
