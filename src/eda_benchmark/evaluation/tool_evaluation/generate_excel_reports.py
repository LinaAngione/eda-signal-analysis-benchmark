"""Genera i report Excel dal database scelto, riusando metriche e grafici."""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (  # noqa: E402
    DEFAULT_DATABASE_PATH, load_evaluations, load_event_counts,
    load_matched_event_pairs, load_performance_metrics, load_report_evaluation,
)
from eda_benchmark.evaluation.tool_evaluation.export_evaluations_excel import (  # noqa: E402
    FORMULA_LEGEND, add_table, check_output, export_evaluations_excel,
    report_directory, save_workbook,
)
from eda_benchmark.evaluation.tool_evaluation.plot_f1_heatmap import (  # noqa: E402
    _summarize_scores,
)
from eda_benchmark.evaluation.tool_evaluation.plot_bland_altman import (  # noqa: E402
    create_bland_altman_plots, create_time_bland_altman_plots,
    create_amplitude_bland_altman_plots,
)
from eda_benchmark.evaluation.tool_evaluation.plot_heatmaps import create_comparison_heatmaps
from eda_benchmark.evaluation.tool_evaluation.plot_violin import create_violin_plots
from eda_benchmark.evaluation.tool_evaluation.plot_bland_altman_summary import create_bland_altman_summary
from eda_benchmark.utils.paths import dataset_output_directory  # noqa: E402

REPORT_FILES = (
    "Heatmap_EDA.xlsx", "Tabelle_Bland_Altman.xlsx",
    "Bland_Altman_Tempi.xlsx", "Bland_Altman_Ampiezze.xlsx",
    "Tabelle_picchi_ampiezze.xlsx", "Riepilogo_confronto_tool.xlsx",
    "Viste_database.xlsx",
)
METRICS = (
    "f1_score", "precision", "recall", "peak_mae_s", "peak_rmse_s",
    "peak_bias_s", "amplitude_mae_us", "amplitude_rmse_us", "amplitude_bias_us",
)


def _add_images(sheet, paths: list[Path]) -> None:
    column = get_column_letter(sheet.max_column + 2)
    row = 2
    for path in paths:
        image = Image(str(path))
        ratio = min(1, 1000 / image.width)
        image.width *= ratio
        image.height *= ratio
        sheet.add_image(image, f"{column}{row}")
        row += int(image.height / 20) + 3


def _summary_table(rows, labels, by_scenario: bool = False):
    """Riusa le stesse statistiche delle heatmap sui valori delle viste SQL."""
    groups = defaultdict(list)
    for row in rows:
        key = (row["tool_configuration_id"], row["scenario_code"] if by_scenario else "Tutti")
        groups[key].append(row)
    result = []
    for (configuration, scenario), group in sorted(groups.items()):
        scores = {(0, i): [r[metric] for r in group if r[metric] is not None]
                  for i, metric in enumerate(METRICS)}
        summaries = _summarize_scores(scores, {key: len(group) for key in scores})
        for i, metric in enumerate(METRICS):
            summary = summaries[0, i]
            result.append((configuration, labels[configuration], scenario, metric,
                           summary.evaluations, summary.defined, summary.mean,
                           summary.median, summary.standard_deviation))
    return (("tool_configuration_id", "Tool", "Scenario", "Metrica", "N valutazioni",
             "N definiti", "Media", "Mediana", "DS campionaria"), result)


def _native_count_summary(rows, labels):
    groups = defaultdict(list)
    for row in rows:
        tool = labels[row["tool_configuration_id"]]
        groups[tool, "Tutti"].append(row)
        groups[tool, row["scenario_code"]].append(row)
    summary = []
    for (tool, scenario), group in sorted(groups.items()):
        measured = [r for r in group if r["native_scr_count"] is not None]
        n = len(measured)
        differences = [r["native_minus_gt"] for r in measured]
        summary.append((tool, scenario, len(group), n,
                        sum(r["ground_truth_event_count"] for r in measured) if n else None,
                        sum(r["native_scr_count"] for r in measured) if n else None,
                        sum(differences) / n if n else None,
                        sum(abs(d) for d in differences) / n if n else None,
                        math.sqrt(sum(d*d for d in differences) / n) if n else None))
    return ("Metodo", "Scenario", "N segnali", "N disponibili", "GT (disponibili)",
            "Conteggio nativo", "Bias (SCR/segnale)", "MAE (SCR/segnale)", "RMSE (SCR/segnale)"), summary


def _read_heatmap_summary(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = tuple(reader.fieldnames)
        rows = []
        for raw in reader:
            rows.append(tuple(
                None if value == "" else int(value) if (key.startswith(("id_", "n_")) or key in {"tool_configuration_id", "edart_configuration_id"})
                else float(value) if key in {"media", "mediana", "deviazione_standard", "valore"}
                else value for key, value in raw.items()
            ))
    return columns, rows


def _add_legend(workbook, database_path, evaluation, labels):
    legend = add_table(workbook, "Legenda formule", ("Campo", "Formula e interpretazione"), (
        ("Fonte", str(database_path)),
        ("Valutazione", f"{evaluation['name']}; finestra {evaluation['peak_tolerance_s']:g} s"),
        *((f"Tool {identifier}", label) for identifier, label in labels.items()),
        *FORMULA_LEGEND,
    ))
    legend.column_dimensions["A"].width = 30
    legend.column_dimensions["B"].width = 110
    for row in legend.iter_rows(min_row=2):
        legend.row_dimensions[row[0].row].height = 60
        row[1].alignment = Alignment(wrap_text=True, vertical="center")


def generate_peak_amplitude_report(database_path: Path, output_directory: Path | None = None,
                                   evaluation_name: str | None = None, *, overwrite: bool = False) -> Path:
    """Una riga per segnale, colonne per metrica/tool e media dei valori definiti."""
    database_path = database_path.resolve()
    path = (output_directory or report_directory(database_path)) / "Tabelle_picchi_ampiezze.xlsx"
    check_output(database_path, path, overwrite)
    evaluation = load_report_evaluation(database_path, evaluation_name)
    rows = [dict(r) for r in load_evaluations(database_path)
            if r["evaluation_configuration_id"] == evaluation["evaluation_configuration_id"]]
    if not rows:
        raise ValueError("Nessuna valutazione disponibile per il report picchi e ampiezze.")
    configurations, _, _ = load_performance_metrics(database_path, evaluation["name"])
    labels = {r["tool_configuration_id"]: r["tool_name"] +
              (f" {r['algorithm']}" if r["algorithm"] in {"TTP", "CDA"} else "")
              for r in configurations}
    # Ordine delle colonne: TTP, CDA, NeuroKit2; a parita' di metodo, ID configurazione.
    order = {"Ledalab TTP": 0, "Ledalab CDA": 1, "NeuroKit2": 2}
    tools = sorted({r["tool_configuration_id"] for r in rows}, key=lambda c: (order.get(labels[c], 3), c))
    headers = {c: labels[c] if list(labels.values()).count(labels[c]) == 1
               else f"{labels[c]} (config. {c})" for c in tools}
    signals = sorted({r["signal_id"] for r in rows})
    keys = {(r["signal_id"], r["tool_configuration_id"]) for r in rows}
    if len(keys) != len(rows):
        raise ValueError("Piu' valutazioni per la stessa coppia segnale/configurazione.")
    workbook = Workbook()
    workbook.remove(workbook.active)
    specifications = (
        ("Rilevamento picchi", "Picchi SCR — rilevamento", METRICS[:3],
         ("F1 score", "Precisione (PPV)", "Recall"),
         f"{len(signals)} segnali. Matching uno a uno con tolleranza di {evaluation['peak_tolerance_s']:g} s. Valori da 0 a 1."),
        ("Errore picchi", "Picchi SCR — errore temporale", METRICS[3:6],
         ("MAE (s)", "RMSE (s)", "Bias (s)"),
         "Errori in secondi sulle coppie abbinate. Bias = tempo tool − tempo GT."),
        ("Errore ampiezze", "Ampiezze SCR — errore", METRICS[6:],
         ("MAE (µS)", "RMSE (µS)", "Bias (µS)"),
         "Ampiezze native rispetto alla SCR teorica EDArt. Errori in µS sulle coppie abbinate. Bias = tool − GT."),
    )
    columns = ("Chiave", *rows[0].keys())
    source_columns = {field: get_column_letter(i) for i, field in enumerate(columns, 1)}
    source_end = len(rows) + 1
    # I dati originali, inclusi TP/FP/FN e scenario, rimangono consultabili.
    for name, title, metrics, metric_labels, notes in specifications:
        sheet = workbook.create_sheet(name)
        last_column = 2 + len(metrics) * len(tools)
        last_letter = get_column_letter(last_column)
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "C7"
        sheet.column_dimensions["A"].width = 3
        sheet.column_dimensions["B"].width = 14
        sheet["B2"] = title
        sheet["B2"].font = Font(name="Calibri", size=16, bold=True, color="243D53")
        sheet.merge_cells(start_row=3, start_column=2, end_row=3, end_column=last_column)
        sheet["B3"] = notes
        sheet["B3"].font = Font(name="Calibri", size=11, italic=True, color="526477")
        sheet["B3"].alignment = Alignment(wrap_text=True, vertical="center")
        sheet.row_dimensions[3].height = 32
        sheet.merge_cells("B5:B6")
        sheet["B5"] = "Segnale"
        for i, (metric, label) in enumerate(zip(metrics, metric_labels)):
            start = 3 + i * len(tools)
            sheet.merge_cells(start_row=5, start_column=start, end_row=5, end_column=start + len(tools) - 1)
            sheet.cell(5, start, label)
            for j, tool in enumerate(tools):
                column = start + j
                letter = get_column_letter(column)
                sheet.cell(6, column, headers[tool])
                sheet.column_dimensions[letter].width = max(20, len(headers[tool]) + 2)
                value_range = f"'Dati'!${source_columns[metric]}$2:${source_columns[metric]}${source_end}"
                for row_number, signal in enumerate(signals, 7):
                    if (signal, tool) not in keys:
                        continue
                    lookup = f'INDEX({value_range},MATCH($B{row_number}&"_{tool}",\'Dati\'!$A$2:$A${source_end},0))'
                    # INDEX da solo converte un NULL in zero: il controllo lo conserva vuoto.
                    sheet.cell(row_number, column, f'=IF(COUNT({lookup})=0,"",{lookup})')
                end = len(signals) + 6
                metric_range = f"{letter}7:{letter}{end}"
                sheet.cell(end + 1, column, f'=IF(COUNT({metric_range})=0,"",AVERAGE({metric_range}))')
        for row_number, signal in enumerate(signals, 7):
            sheet.cell(row_number, 2, signal)
        mean_row = len(signals) + 7
        sheet.cell(mean_row, 2, "Media")
        for row_number in (5, 6):
            sheet.row_dimensions[row_number].height = 28
            for row in sheet.iter_rows(min_row=row_number, max_row=row_number, min_col=2, max_col=last_column):
                for cell in row:
                    cell.fill = PatternFill("solid", fgColor="243D53" if row_number == 5 else "EAF1F7")
                    cell.font = Font(name="Calibri", size=11, bold=row_number == 5,
                                     color="FFFFFF" if row_number == 5 else "243D53")
                    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for row in sheet.iter_rows(min_row=7, max_row=mean_row, min_col=2, max_col=last_column):
            for cell in row:
                cell.font = Font(name="Calibri", size=11, bold=cell.row == mean_row, color="243D53")
                cell.alignment = Alignment(horizontal="center" if cell.column == 2 else "right", vertical="center")
                if cell.column > 2:
                    cell.number_format = "0.000"
                if cell.row == mean_row or cell.row % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor="EAF1F7" if cell.row == mean_row else "F4F7FA")
            sheet.row_dimensions[row[0].row].height = 23
        sheet.print_options.horizontalCentered = True
        sheet.print_title_rows = "5:6"
        sheet.print_area = f"B2:{last_letter}{mean_row}"
    add_table(workbook, "Dati", columns, (
        (f"{r['signal_id']}_{r['tool_configuration_id']}", *r.values()) for r in rows
    ))
    _add_legend(workbook, database_path, evaluation, {c: f"{labels[c]} (config. {c})" for c in tools})
    save_workbook(workbook, database_path, path, overwrite)
    print(f"Creato: {path}", flush=True)
    return path


def generate_excel_reports(database_path: Path, output_directory: Path | None = None,
                           evaluation_name: str | None = None, *, overwrite: bool = False,
                           figures_directory: Path | None = None) -> list[Path]:
    database_path = database_path.resolve()
    output_directory = (output_directory or report_directory(database_path)).resolve()
    evaluation = load_report_evaluation(database_path, evaluation_name)
    name = evaluation["name"]
    paths = [output_directory / filename for filename in REPORT_FILES]
    for path in paths:
        check_output(database_path, path, overwrite)
    rows = [r for r in load_evaluations(database_path)
            if r["evaluation_configuration_id"] == evaluation["evaluation_configuration_id"]]
    configurations, _, _ = load_performance_metrics(database_path, name)
    labels = {r["tool_configuration_id"]: r["tool_name"] +
              (f" {r['algorithm']}" if r["algorithm"] in {"TTP", "CDA"} else "") +
              f" (config. {r['tool_configuration_id']})" for r in configurations}
    counts = load_event_counts(database_path, name)
    pairs = load_matched_event_pairs(database_path, name)

    def write(filename, tables, pictures=None):
        workbook = Workbook()
        workbook.remove(workbook.active)
        for title, columns, data in tables:
            sheet = add_table(workbook, title, columns, data)
            _add_images(sheet, (pictures or {}).get(title, []))
        _add_legend(workbook, database_path, evaluation, labels)
        path = output_directory / filename
        save_workbook(workbook, database_path, path, overwrite)
        print(f"Creato: {path}", flush=True)

    print(f"Report: {name} (finestra {evaluation['peak_tolerance_s']:g} s)", flush=True)
    figures = figures_directory or dataset_output_directory(database_path, "results", "figures")
    heatmap_tables, heatmap_images = [], {}
    for sheet, (png, summary) in create_comparison_heatmaps(database_path, figures / "heatmaps", name).items():
        heatmap_tables.append((sheet, *_read_heatmap_summary(summary)))
        heatmap_images[sheet] = [png]
    native_summary = _native_count_summary(counts, labels)
    write("Heatmap_EDA.xlsx", heatmap_tables, heatmap_images)

    # I moduli Bland-Altman generano i grafici da inserire nei report Excel.
    count_pngs = []
    missing_counts = sum(row["native_scr_count"] is None for row in counts)
    if missing_counts:
        print(f"Bland–Altman conteggi omesso: conteggi nativi mancanti per {missing_counts}/{len(counts)} valutazioni.")
    else:
        count_pngs = create_bland_altman_plots(database_path, figures / "bland_altman", name)
        count_pngs += create_bland_altman_plots(database_path, figures / "bland_altman", name, by_scenario=True)
    time_pngs = create_time_bland_altman_plots(database_path, figures / "bland_altman", name)
    amplitude_pngs = create_amplitude_bland_altman_plots(database_path, figures / "bland_altman", name, skip_insufficient=True)
    common = ("evaluation_id", "signal_id", "edart_configuration_id", "scenario_code",
              "ground_truth_event_number", "detected_event_number")
    for filename, source, columns, pngs in (
        ("Tabelle_Bland_Altman.xlsx", counts,
         tuple(column for column in counts[0].keys() if column != "detected_event_count"), count_pngs),
        ("Bland_Altman_Tempi.xlsx", pairs, common + ("sampling_rate_hz",
            "peak_sample_gt", "peak_sample_tool", "tempo_gt_s", "tempo_tool_s", "peak_error_s"), time_pngs),
        ("Bland_Altman_Ampiezze.xlsx", pairs, common + ("amplitude_gt_us",
            "amplitude_tool_us", "amplitude_error_us"), amplitude_pngs),
    ):
        tables, pictures = [], {}
        for configuration in sorted({r["tool_configuration_id"] for r in source}):
            title = f"Tool {configuration}"
            data = []
            for r in source:
                if r["tool_configuration_id"] != configuration:
                    continue
                if filename == "Bland_Altman_Ampiezze.xlsx" and r["amplitude_error_us"] is None:
                    continue
                values = dict(r)
                if filename == "Bland_Altman_Tempi.xlsx":
                    values.update(tempo_gt_s=r["peak_sample_gt"] / r["sampling_rate_hz"],
                                  tempo_tool_s=r["peak_sample_tool"] / r["sampling_rate_hz"])
                data.append(tuple(values[c] for c in columns))
            tables.append((title, columns, data))
            pictures[title] = [p for p in pngs if f"_tool_{configuration}.png" in p.name
                               or f"_tool_{configuration}_scenario_" in p.name]
        write(filename, tables, pictures)

    generate_peak_amplitude_report(database_path, output_directory, name, overwrite=overwrite)
    write("Riepilogo_confronto_tool.xlsx", [
        ("Riepilogo", *_summary_table(rows, labels)),
        ("Conteggi nativi", *native_summary),
        ("Scenari", *_summary_table(rows, labels, by_scenario=True)),
    ])
    create_violin_plots(database_path, figures / "violin", name)
    create_bland_altman_summary(database_path, figures / "bland_altman_summary", name)
    export_evaluations_excel(database_path, paths[-1], overwrite=overwrite)
    print(f"Creato: {paths[-1]}", flush=True)
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument("--output-directory", type=Path)
    parser.add_argument("--figures-directory", type=Path, help="Cartella separata per le figure del report.")
    parser.add_argument("--evaluation-name", help="Necessario se il database contiene piu' valutazioni.")
    parser.add_argument("--tables-only", action="store_true", help="Genera solo le tabelle picchi e ampiezze, senza rigenerare gli altri report e grafici.")
    parser.add_argument("--overwrite", action="store_true", help="Sostituisce i report gia' presenti nella cartella scelta.")
    args = parser.parse_args()
    if args.tables_only:
        generate_peak_amplitude_report(args.database, args.output_directory, args.evaluation_name, overwrite=args.overwrite)
    else:
        generate_excel_reports(args.database, args.output_directory, args.evaluation_name,
                               overwrite=args.overwrite, figures_directory=args.figures_directory)
