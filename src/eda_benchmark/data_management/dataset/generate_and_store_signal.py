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
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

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
    load_dataset_characteristics,
    mark_generation_failed,
    pending_generation_ids,
    read_generation_parameters,
    save_generated_signal,
)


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


def save_ground_truth_excel(database_path: Path) -> Path:
    """Esporta tutto il GT completato; sostituisce l'Excel solo dopo il salvataggio."""
    signals, events = load_dataset_characteristics(database_path)
    by_signal = {s["id_segnale"]: dict(s) for s in signals}
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Eventi SCR GT"
    columns = ("id_evento_gt id_segnale codice_scenario numero_evento driver_sample "
               "onset_sample_gt peak_sample_gt amplitude_gt_us frequenza_campionamento_hz").split()
    sheet.append(columns + ["driver_time_s", "onset_time_gt_s", "peak_time_gt_s"])
    for event in events:
        row = by_signal[event["id_segnale"]] | dict(event)
        fs = row["frequenza_campionamento_hz"]
        sheet.append([row[key] for key in columns] + [row[key] / fs for key in
                     ("driver_sample", "onset_sample_gt", "peak_sample_gt")])
    sheet = workbook.create_sheet("Segnali")
    columns = ("id_segnale id_generazione id_config_edart codice_scenario descrizione "
               "indice_generazione seed frequenza_campionamento_hz durata_s numero_campioni "
               "numero_scr_effettivo numero_picchi_gt numero_artefatti_effettivo lambda_scr_s "
               "lambda_art_s snr_target_db snr_effettivo_db stato").split()
    sheet.append(columns)
    for signal in signals:
        sheet.append([signal[key] for key in columns])
    sheet = workbook.create_sheet("Legenda formule")
    for row in [
        ("Campo", "Significato / formula / unità"),
        ("Fonte", f"{database_path.name}: evento_scr_gt, segnale_eda, generazione e configurazione_edart."),
        ("Popolazione", f"{len(events)} eventi SCR GT e {len(signals)} segnali con generazione COMPLETATA. Una riga per evento, nessuna aggregazione."),
        ("Identificativi", "id_evento_gt identifica la SCR; id_segnale il segnale; id_generazione la generazione; id_config_edart lo scenario."),
        ("codice_scenario / descrizione", "Codice e descrizione dello scenario EDArt."),
        ("numero_evento", "Numero progressivo della SCR nel segnale, a partire da 1."),
        ("driver_sample", "Campione dell'impulso SMNA che genera la SCR. Gli indici dei campioni partono da 0."),
        ("onset_sample_gt", "Inizio teorico della risposta; coincide con driver_sample per convenzione del modello EDArt."),
        ("peak_sample_gt", "Campione del massimo teorico della singola risposta. SCR vicine possono sovrapporsi nel segnale osservato."),
        ("amplitude_gt_us", "Ampiezza teorica della singola SCR in microsiemens (µS)."),
        ("Tempi in secondi", "driver_time_s = driver_sample / fs; onset_time_gt_s = onset_sample_gt / fs; peak_time_gt_s = peak_sample_gt / fs. fs è frequenza_campionamento_hz, in Hz."),
        ("Conversioni", "I tempi sono valori numerici calcolati all'esportazione, con frequenza positiva. Nessuna formula Excel o caso non definito."),
        ("numero_picchi_gt / numero_scr_effettivo", "Numero di eventi contato nella tabella GT / numero registrato nella generazione. I segnali senza SCR hanno conteggio 0."),
        ("seed / indice_generazione", "Seed per riprodurre il segnale / indice della generazione nello scenario."),
        ("durata_s / numero_campioni", "Durata del segnale in secondi / numero di campioni."),
        ("lambda_scr_s / lambda_art_s", "Intervallo medio fra impulsi SCR / artefatti, in secondi. lambda_art_s vuoto indica artefatti disabilitati."),
        ("numero_artefatti_effettivo", "Numero effettivo di artefatti nella generazione."),
        ("snr_target_db / snr_effettivo_db", "SNR impostato / misurato, in decibel. Cella vuota quando il rumore è assente."),
        ("Precisione", "I valori originali sono conservati; il formato visualizzato non arrotonda i dati memorizzati."),
    ]:
        sheet.append(row)
    for sheet in workbook:
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "C2" if sheet.title != "Legenda formule" else "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            header = column[0].value
            sheet.column_dimensions[get_column_letter(column[0].column)].width = min(
                max(len(str(cell.value)) if cell.value is not None else 0 for cell in column) + 3, 50)
            for cell in column:
                cell.font = Font(name="Arial", size=10)
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                if isinstance(cell.value, float):
                    cell.number_format = "0.00000000" if header == "amplitude_gt_us" else "0.00000"
            column[0].font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            column[0].fill = PatternFill("solid", fgColor="23436B")
        sheet.row_dimensions[1].height = 40
    legend = workbook["Legenda formule"]
    legend.column_dimensions["B"].width = 105
    for index in range(2, legend.max_row + 1):
        legend.row_dimensions[index].height = 35
    output = database_path.parent / "Ground_Truth_SCR.xlsx"
    if output.resolve() == database_path.resolve():
        raise ValueError("L'Excel di output non può coincidere con il database.")
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".xlsx", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        workbook.save(temporary)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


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
    output = save_ground_truth_excel(database_path)
    print(f"Ground truth esportata: {output}")


if __name__ == "__main__":
    main()
