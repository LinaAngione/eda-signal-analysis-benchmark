"""Esporta gli eventi SCR GT e i metadati del dataset in un unico Excel."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.dataset_paths import (
    add_dataset_arguments, parse_dataset_arguments,
)
from eda_benchmark.data_management.function_db.function_db import (
    PROJECT_ROOT, load_dataset_characteristics,
)

DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "outputs" / "Ground_Truth_SCR.xlsx"
EVENT_COLUMNS = (
    "id_evento_gt", "id_segnale", "codice_scenario", "numero_evento", "driver_sample",
    "onset_sample_gt", "peak_sample_gt", "amplitude_gt_us", "frequenza_campionamento_hz",
    "driver_time_s", "onset_time_gt_s", "peak_time_gt_s",
)
SIGNAL_COLUMNS = (
    "id_segnale", "id_generazione", "id_config_edart", "codice_scenario", "descrizione",
    "indice_generazione", "seed", "frequenza_campionamento_hz", "durata_s", "numero_campioni",
    "numero_scr_effettivo", "numero_picchi_gt", "numero_artefatti_effettivo", "lambda_scr_s",
    "lambda_art_s", "snr_target_db", "snr_effettivo_db", "stato",
)


def _table(sheet, columns, rows, name):
    sheet.append(list(columns))
    for row in rows:
        sheet.append([row.get(column) for column in columns])
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "C2"
    sheet.row_dimensions[1].height = 42
    for cell in sheet[1]:
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="23436B")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    column_cells = list(sheet.columns)
    for index, column in enumerate(columns, start=1):
        width = 49 if column == "codice_scenario" else 44 if column == "descrizione" else max(20, min(len(column) + 2, 30))
        sheet.column_dimensions[get_column_letter(index)].width = width
        for cell in column_cells[index - 1][1:]:
            cell.font = Font(name="Arial", size=10)
            cell.alignment = Alignment(vertical="center")
            if column.endswith("_sample") or "sample_gt" in column or column.startswith(("id_", "numero_", "indice_")) or column == "seed":
                cell.number_format = "0"
            elif column.endswith("_time_s") or "time_gt_s" in column:
                cell.number_format = "0.00000"
            elif column == "amplitude_gt_us":
                cell.number_format = "0.00000000"
    if rows:
        table = Table(displayName=name, ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        sheet.add_table(table)
    else:
        sheet.auto_filter.ref = sheet.dimensions


def export_ground_truth(database_path: Path, output_path: Path) -> Path:
    signal_rows, event_rows = load_dataset_characteristics(database_path)
    signals = [dict(row) for row in signal_rows]
    by_signal = {row["id_segnale"]: row for row in signals}
    events = []
    for source in event_rows:
        event = dict(source)
        signal = by_signal[event["id_segnale"]]
        fs = signal["frequenza_campionamento_hz"]
        event.update(codice_scenario=signal["codice_scenario"], frequenza_campionamento_hz=fs,
                     driver_time_s=event["driver_sample"] / fs,
                     onset_time_gt_s=event["onset_sample_gt"] / fs,
                     peak_time_gt_s=event["peak_sample_gt"] / fs)
        events.append(event)
    if (sum(row["numero_picchi_gt"] for row in signals) != len(events) or
            any(row["numero_scr_effettivo"] != row["numero_picchi_gt"] for row in signals)):
        raise ValueError("Conteggi degli eventi GT incoerenti.")
    workbook = Workbook()
    workbook.remove(workbook.active)
    _table(workbook.create_sheet("Eventi SCR GT"), EVENT_COLUMNS, events, "EventiGroundTruth")
    _table(workbook.create_sheet("Segnali"), SIGNAL_COLUMNS, signals, "MetadatiSegnali")
    definitions = [
        {"Campo": "Fonte", "Significato / formula / unità": "Database del dataset selezionato: evento_scr_gt, segnale_eda, generazione e configurazione_edart. Generazioni completate."},
        {"Campo": "Contenuto", "Significato / formula / unità": f"{len(events)} eventi SCR GT, {len(signals)} segnali. I segnali senza SCR sono inclusi nel foglio Segnali."},
        {"Campo": "Identificativi", "Significato / formula / unità": "id_evento_gt e id_segnale identificano evento e segnale nel dataset. numero_evento parte da 1."},
        {"Campo": "driver_sample", "Significato / formula / unità": "Campione dell'impulso SMNA che genera la SCR. Indice a partire da 0."},
        {"Campo": "onset_sample_gt", "Significato / formula / unità": "Inizio teorico della SCR, coincidente con il driver nella convenzione EDArt. Indice a partire da 0."},
        {"Campo": "peak_sample_gt", "Significato / formula / unità": "Campione del massimo teorico della singola SCR. Indice a partire da 0."},
        {"Campo": "amplitude_gt_us", "Significato / formula / unità": "Ampiezza teorica della singola SCR in microsiemens (µS). Conservati i valori originali."},
        {"Campo": "Tempi in secondi", "Significato / formula / unità": "driver_time_s = driver_sample / fs; onset_time_gt_s = onset_sample_gt / fs; peak_time_gt_s = peak_sample_gt / fs. fs è la frequenza del singolo segnale in Hz."},
        {"Campo": "Conversioni", "Significato / formula / unità": "I tempi sono valori numerici calcolati all'esportazione. Nessuna aggregazione. fs deve essere positiva."},
        {"Campo": "Conteggi", "Significato / formula / unità": "numero_scr_effettivo: SCR registrate nella generazione; numero_picchi_gt: righe GT del segnale, incluso 0; numero_artefatti_effettivo: artefatti generati."},
        {"Campo": "lambda_scr_s / lambda_art_s", "Significato / formula / unità": "Intervalli medi fra impulsi SCR / artefatti in secondi. lambda_art_s vuoto significa artefatti disabilitati."},
        {"Campo": "snr_target_db / snr_effettivo_db", "Significato / formula / unità": "SNR previsto / misurato in dB. Vuoto quando non definito, per esempio rumore assente. 0 dB è un valore valido."},
        {"Campo": "Seed e campioni", "Significato / formula / unità": "seed rende riproducibile la generazione; durata_s è in secondi; numero_campioni è la lunghezza del segnale."},
    ]
    guide = workbook.create_sheet("Legenda formule")
    _table(guide, ("Campo", "Significato / formula / unità"), definitions, "DefinizioniGT")
    guide.column_dimensions["A"].width = 36
    guide.column_dimensions["B"].width = 105
    guide.freeze_panes = None
    for row in guide.iter_rows(min_row=2):
        guide.row_dimensions[row[0].row].height = 45
        row[1].alignment = Alignment(vertical="center", wrap_text=True)
    output_path = output_path.resolve()
    if output_path == database_path.resolve():
        raise ValueError("L'Excel deve essere distinto dal database.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(".xlsx.tmp")
    try:
        workbook.save(temporary)
        temporary.replace(output_path)
    finally:
        workbook.close()
        temporary.unlink(missing_ok=True)
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_dataset_arguments(parser)
    parser.add_argument("--output", type=Path)
    args = parse_dataset_arguments(parser, {"output": DEFAULT_OUTPUT_PATH})
    print(f"Ground truth esportata: {export_ground_truth(args.database, args.output)}")
