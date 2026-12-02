"""Applica il matching configurato a tutte le esecuzioni tool completate."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

SRC_DIRECTORY = Path(__file__).resolve().parents[3]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    recalculate_evaluations,
)
from eda_benchmark.data_management.benchmark.insert_matching_configuration import (
    DEFAULT_EVALUATION_NAME,
    insert_matching_configuration,
)
from eda_benchmark.evaluation.matching_evaluation.LiuHaralick_event_matching import (
    LIU_HARALICK_STRATEGY,
    match_events_one_to_one,
)
from eda_benchmark.evaluation.matching_evaluation.event_matching_common import tolerance_seconds_to_samples
from eda_benchmark.evaluation.matching_evaluation.plot_matching import (
    matching_plots_directory,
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
    """Calcola il matching e ne delega il salvataggio atomico al modulo DB."""

    database_path = database_path.resolve()

    total_matches = 0
    total_false_positives = 0
    total_false_negatives = 0

    def evaluate_events(
        ground_truth: list[tuple[int, int]],
        detections: list[tuple[int, int]],
        tolerance_seconds: float,
        sampling_rate_hz: float,
    ) -> list[tuple[int, int]]:
        nonlocal total_matches, total_false_positives, total_false_negatives
        tolerance_samples = tolerance_seconds_to_samples(
            tolerance_seconds, sampling_rate_hz,
        )
        result = match_events_one_to_one(
            [int(row[1]) for row in ground_truth],
            [int(row[1]) for row in detections],
            tolerance_samples,
        )
        total_matches += result.true_positives
        total_false_positives += result.false_positives
        total_false_negatives += result.false_negatives
        return [
            (int(ground_truth[match.ground_truth_index][0]),
             int(detections[match.detection_index][0]))
            for match in result.matches
        ]

    count = recalculate_evaluations(
        database_path, configuration_name, LIU_HARALICK_STRATEGY, evaluate_events,
    )
    return DatabaseEvaluationSummary(
        evaluations=count, matches=total_matches,
        false_positives=total_false_positives, false_negatives=total_false_negatives,
    )


def run_matching_evaluation(
    database_path: Path,
) -> tuple[int, bool, DatabaseEvaluationSummary]:
    """Registra la configurazione predefinita e la applica al database."""

    configuration_id, created = insert_matching_configuration(database_path)
    summary = apply_evaluation_configuration(database_path)
    return configuration_id, created, summary


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Applica il matching Liu-Haralick con la tolleranza configurata "
            "a tutte le esecuzioni tool completate."
        )
    )
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE_PATH)
    parser.add_argument(
        "--plots-directory", type=Path,
        help="Cartella dei nuovi grafici con gli abbinamenti, divisi per segnale.",
    )
    parser.add_argument(
        "--skip-plots", action="store_true",
        help="Calcola e salva soltanto il matching nel database.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_arguments()
    config_id, created, result = run_matching_evaluation(arguments.database)
    config_outcome = "creata" if created else "gia' presente"
    print(f"Configurazione valutazione {config_id}: {config_outcome}.")
    print(
        "Valutazione completata: "
        f"esecuzioni={result.evaluations}, TP={result.matches}, "
        f"FP={result.false_positives}, FN={result.false_negatives}."
    )
    if not arguments.skip_plots:
        # Il matching e' gia' stato salvato e la transazione e' conclusa.
        plots_directory = arguments.plots_directory or matching_plots_directory(arguments.database)
        paths = create_matching_plots(arguments.database, plots_directory, DEFAULT_EVALUATION_NAME)
        print(f"Creati {len(paths)} grafici in {plots_directory.resolve()}.")
