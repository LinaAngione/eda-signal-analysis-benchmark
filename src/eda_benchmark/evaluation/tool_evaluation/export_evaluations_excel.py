"""Esporta le due viste SQLite in un Excel, senza ricalcolare le metriche."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH, load_evaluation_views,
)

from eda_benchmark.utils.paths import dataset_output_directory

EXCEL_COLUMN_LABELS = {"detected_event_count": "Events used for matching"}

FORMULA_LEGEND = (
    ("Coppie con ampiezza", "matched_amplitude_count conta le coppie abbinate con ampiezza disponibile. Tutte le coppie abbinate contribuiscono agli errori temporali."),
    ("Conteggio nativo", "native_scr_count: SCR_Peaks_N, TTP.nSCR o CDA.nSCR sull’intero segnale. Conteggio vs GT e Bland–Altman usano questo campo; NULL indica dato non acquisito."),
    ("Errori dei conteggi", "Per segnale d = native_scr_count - ground_truth_event_count. Bias = media(d); MAE = media(abs(d)); RMSE = sqrt(media(d²)), globalmente o per scenario. Unità: SCR/segnale. NULL esclusi, N disponibili esplicito."),
    ("Events used for matching", "detected_event_count conta gli eventi rilevati dal tool e ammessi al matching (TP + FP), prima dell'abbinamento con la ground truth. Puo' differire da native_scr_count. Precisione, recall e F1 derivano dalle associazioni di questi eventi."),
    ("Popolazione", "Metriche per valutazione di un segnale/tool; errori soltanto sulle coppie SCR abbinate. Valori esportati dalle viste SQL, senza ricalcolo in Python."),
    ("TP, FP, FN", "TP = coppie abbinate; FP = eventi tool - TP; FN = eventi GT - TP. Conteggi di eventi."),
    ("Precisione / PPV", "TP / detected_event_count. Non definita (cella vuota) se il tool non rileva eventi."),
    ("Recall / richiamo", "TP / ground_truth_event_count. Non definito se la GT non contiene eventi."),
    ("F1", "2 TP / (detected_event_count + ground_truth_event_count). Non definito se entrambi i counts sono zero."),
    ("Errore picco", "peak_sample_tool - peak_sample_gt (campioni); peak_error_s = differenza / sampling_rate_hz. Campioni con origine 0."),
    ("Errore ampiezza", "amplitude_tool_us - amplitude_gt_us (microSiemens, µS); errore assoluto = valore assoluto della differenza."),
    ("MAE", "Media dei valori assoluti degli errori sulle coppie abbinate; secondi per i picchi, µS per le ampiezze."),
    ("RMSE", "Radice della media dei quadrati degli errori sulle coppie abbinate; secondi o µS."),
    ("Bias", "Media degli errori con segno tool - GT sulle coppie abbinate; secondi o µS."),
    ("Celle vuote", "NULL SQL resta vuoto; zero resta zero. Errori non definiti senza coppie abbinate. Le medie SQL ignorano NULL."),
    ("Ampiezze native", "GT: ampiezza del simulatore; NeuroKit2: SCR_Amplitude; Ledalab TTP: trough2peak.amp; CDA: analysis.amp. Definizioni diverse: interpretare il confronto tenendo conto di questa differenza."),
    ("Media e mediana nei riepiloghi", "Calcolate sui valori definiti delle metriche per segnale; ogni valutazione pesa uguale. La media di F1/PPV/recall non e' una metrica ricavata dai conteggi complessivi."),
    ("DS nei riepiloghi / heatmap", "DS campionaria = sqrt(sum((x - media)^2) / (N - 1)), N valori definiti. Non definita per N < 2."),
    ("Bland-Altman", "Un punto = (tool + GT) / 2 sull'asse x, tool - GT sull'asse y. Bias = media differenze; DS con divisore N (ddof=0); limiti = bias ± 1,96 DS, come negli script dei grafici."),
    ("Popolazione Bland-Altman", "Conteggi: un punto per segnale, compresi eventi non abbinati, gruppi globali e per scenario. Tempi/ampiezze: un punto per coppia abbinata, gruppi per tool/scenario; ampiezze mancanti/non finite escluse. Piu' match dello stesso segnale possono essere correlati; limiti descrittivi. Servono almeno due punti per gruppo."),
)


def report_directory(database_path: Path) -> Path:
    return dataset_output_directory(database_path, "outputs", "reports") / "excel"


def add_table(workbook: Workbook, name: str, columns, rows):
    """Formato condiviso dai report; i valori SQLite mantengono il loro tipo."""
    sheet = workbook.create_sheet(name)
    sheet.append(tuple(EXCEL_COLUMN_LABELS.get(column, column) for column in columns))
    for row in rows:
        sheet.append(tuple(row))
    sheet.freeze_panes = "A2"
    sheet.sheet_view.showGridLines = False
    sheet.row_dimensions[1].height = 54
    for cell in sheet[1]:
        cell.font = Font(name="Calibri", color="FFFFFF", bold=True, size=11)
        cell.fill = PatternFill("solid", fgColor="214E67")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[cell.column_letter].width = min(30, max(16, len(str(cell.value)) + 2))
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
                dimension = sheet.column_dimensions[cell.column_letter]
                dimension.width = min(55, max(dimension.width, len(cell.value) + 2))
                cell.alignment = Alignment(wrap_text=True, vertical="center")
                if len(cell.value) > 55:
                    sheet.row_dimensions[cell.row].height = max(
                        sheet.row_dimensions[cell.row].height or 15,
                        15 * (len(cell.value) // 55 + 1),
                    )
            elif isinstance(cell.value, float):
                cell.number_format = "0.000000"
    if sheet.max_row > 1:
        table = Table(displayName=f"Dati_{len(workbook.worksheets)}", ref=sheet.dimensions)
        table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        sheet.add_table(table)
    return sheet


def check_output(database_path: Path, output_path: Path, overwrite: bool = False) -> None:
    if output_path.resolve() == database_path.resolve() or (
        output_path.exists() and output_path.samefile(database_path)
    ):
        raise ValueError("Il file Excel di output deve essere diverso dal database SQLite.")
    if output_path.suffix.lower() != ".xlsx":
        raise ValueError("Il file di output deve avere estensione .xlsx.")
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"File gia' presente: {output_path}. Usare --overwrite per sostituirlo.")


def save_workbook(workbook: Workbook, database_path: Path, output_path: Path, overwrite: bool = False) -> None:
    check_output(database_path, output_path, overwrite)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output_path.parent, suffix=".xlsx", delete=False) as handle:
        temporary_path = Path(handle.name)
    try:
        workbook.save(temporary_path)
        temporary_path.replace(output_path)
    except PermissionError as error:
        raise PermissionError(f"Impossibile scrivere {output_path}. Chiudere il file in Excel e riprovare.") from error
    finally:
        temporary_path.unlink(missing_ok=True)
        workbook.close()


def export_evaluations_excel(database_path: Path, output_path: Path, *, overwrite: bool = False) -> dict[str, int]:
    check_output(database_path, output_path, overwrite)
    views = load_evaluation_views(database_path)
    workbook = Workbook()
    workbook.remove(workbook.active)
    notes = "Fonte: " + str(database_path.resolve()) + "\n\n" + "\n".join(f"{field}: {text}" for field, text in FORMULA_LEGEND)
    for name, (columns, rows) in views.items():
        sheet = add_table(workbook, name, columns, rows)
        sheet["A1"].comment = Comment(notes, "EDA benchmark")
        sheet["A1"].comment.width = 600
        sheet["A1"].comment.height = 550
    save_workbook(workbook, database_path, output_path, overwrite)
    return {name: len(rows) for name, (_, rows) in views.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    output = args.output or report_directory(args.database) / "Viste_database.xlsx"
    counts = export_evaluations_excel(args.database, output, overwrite=args.overwrite)
    print(f"Excel creato: {output.resolve()}")
    print(", ".join(f"{name}: {count} righe" for name, count in counts.items()))
