"""Applica il matching configurato a tutte le esecuzioni tool completate."""

from __future__ import annotations

import argparse
import sys
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


SRC_DIRECTORY = Path(__file__).resolve().parents[2]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.database.main.init_tool_database import ( 
    DEFAULT_DATABASE_PATH,
    connect,
)
from eda_benchmark.database.main.insert_evaluation_configuration import ( 
    DEFAULT_EVALUATION_NAME,
    insert_evaluation_configuration,
)
from eda_benchmark.evaluation.event_matching import ( 
    LIU_HARALICK_STRATEGY,
    match_events_one_to_one,
    tolerance_seconds_to_samples,
)

from eda_benchmark.evaluation.plot_matching import (
    DEFAULT_PLOTS_DIRECTORY,
    create_matching_plots,
)


@dataclass(frozen=True)
class DatabaseEvaluationSummary:
    evaluations: int
    matches: int
    false_positives: int
    false_negatives: int


def apply_evaluation_configuration(
    database_path: Path,
    configuration_name: str = DEFAULT_EVALUATION_NAME,
) -> DatabaseEvaluationSummary:
    """Ricalcola atomicamente gli abbinamenti per le esecuzioni completate."""

    database_path = database_path.resolve()
    if not database_path.is_file():
        raise FileNotFoundError(f"Database non trovato: {database_path}")

    total_matches = 0
    total_false_positives = 0
    total_false_negatives = 0

    with closing(connect(database_path)) as connection, connection:
        configuration = connection.execute(
            """
            SELECT id_config_valutazione, tolleranza_picco_s,
                   strategia_matching
            FROM configurazione_valutazione
            WHERE nome = ?
            """,
            (configuration_name,),
        ).fetchone()
        if configuration is None:
            raise RuntimeError(
                f"Configurazione di valutazione non trovata: {configuration_name}"
            )

        configuration_id = int(configuration[0])
        tolerance_seconds = float(configuration[1])
        strategy = str(configuration[2])
        if strategy != LIU_HARALICK_STRATEGY:
            raise ValueError(f"Strategia di matching non supportata: {strategy}")

        executions = connection.execute(
            """
            SELECT e.id_esecuzione_tool, e.id_segnale,
                   ce.frequenza_campionamento_hz
            FROM esecuzione_tool AS e
            JOIN segnale_eda AS s ON s.id_segnale = e.id_segnale
            JOIN generazione AS g ON g.id_generazione = s.id_generazione
            JOIN configurazione_edart AS ce
                ON ce.id_config_edart = g.id_config_edart
            JOIN configurazione_tool AS ct
                ON ct.id_config_tool = e.id_config_tool
            JOIN tool_eda AS t ON t.id_tool = ct.id_tool
            WHERE e.stato = 'COMPLETATA'
            ORDER BY t.codice_tool, e.id_segnale, e.numero_ripetizione
            """
        ).fetchall()
        if not executions:
            raise RuntimeError("Nessuna esecuzione tool completata da valutare.")

        for execution_id, signal_id, sampling_rate_hz in executions:
            ground_truth = connection.execute(
                """
                SELECT id_evento_gt, peak_sample_gt
                FROM evento_scr_gt
                WHERE id_segnale = ?
                ORDER BY numero_evento
                """,
                (signal_id,),
            ).fetchall()
            detections = connection.execute(
                """
                SELECT id_evento_tool, peak_sample
                FROM evento_scr_tool
                WHERE id_esecuzione_tool = ?
                ORDER BY numero_evento
                """,
                (execution_id,),
            ).fetchall()

            tolerance_samples = tolerance_seconds_to_samples(
                tolerance_seconds,
                float(sampling_rate_hz),
            )
            result = match_events_one_to_one(
                [int(row[1]) for row in ground_truth],
                [int(row[1]) for row in detections],
                tolerance_samples,
            )

            evaluation = connection.execute(
                """
                SELECT id_valutazione
                FROM valutazione_esecuzione
                WHERE id_esecuzione_tool = ? AND id_config_valutazione = ?
                """,
                (execution_id, configuration_id),
            ).fetchone()
            if evaluation is None:
                evaluation_id = connection.execute(
                    """
                    INSERT INTO valutazione_esecuzione (
                        id_esecuzione_tool, id_config_valutazione
                    ) VALUES (?, ?)
                    """,
                    (execution_id, configuration_id),
                ).lastrowid
            else:
                evaluation_id = int(evaluation[0])
                connection.execute(
                    "DELETE FROM abbinamento_evento WHERE id_valutazione = ?",
                    (evaluation_id,),
                )
                connection.execute(
                    """
                    UPDATE valutazione_esecuzione
                    SET data_valutazione = CURRENT_TIMESTAMP
                    WHERE id_valutazione = ?
                    """,
                    (evaluation_id,),
                )

            connection.executemany(
                """
                INSERT INTO abbinamento_evento (
                    id_valutazione, id_evento_gt, id_evento_tool
                ) VALUES (?, ?, ?)
                """,
                [
                    (
                        evaluation_id,
                        int(ground_truth[match.ground_truth_index][0]),
                        int(detections[match.detection_index][0]),
                    )
                    for match in result.matches
                ],
            )

            total_matches += result.true_positives
            total_false_positives += result.false_positives
            total_false_negatives += result.false_negatives

    return DatabaseEvaluationSummary(
        evaluations=len(executions),
        matches=total_matches,
        false_positives=total_false_positives,
        false_negatives=total_false_negatives,
    )


def run_database_evaluation(
    database_path: Path,
) -> tuple[int, bool, DatabaseEvaluationSummary]:
    """Registra la configurazione predefinita e la applica al database."""

    configuration_id, created = insert_evaluation_configuration(database_path)
    summary = apply_evaluation_configuration(database_path)
    return configuration_id, created, summary


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Applica il matching Liu-Haralick con tolleranza di 0,5 secondi "
            "a tutte le esecuzioni tool completate."
        )
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--plots-directory", type=Path, default=DEFAULT_PLOTS_DIRECTORY,
        help="Cartella dei nuovi grafici con gli abbinamenti, divisi per segnale.",
    )
    parser.add_argument(
        "--skip-plots", action="store_true",
        help="Calcola e salva soltanto il matching nel database.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    config_id, created, result = run_database_evaluation(arguments.database)
    config_outcome = "creata" if created else "gia' presente"
    print(f"Configurazione valutazione {config_id}: {config_outcome}.")
    print(
        "Valutazione completata: "
        f"esecuzioni={result.evaluations}, TP={result.matches}, "
        f"FP={result.false_positives}, FN={result.false_negatives}."
    )
    if not arguments.skip_plots:
        # Il matching e' gia' stato salvato e la transazione e' conclusa.
        paths = create_matching_plots(arguments.database, arguments.plots_directory)
        print(f"Creati {len(paths)} grafici in {arguments.plots_directory.resolve()}.")
