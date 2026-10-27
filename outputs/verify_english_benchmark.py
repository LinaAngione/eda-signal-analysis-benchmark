"""Read-only verification of migrated experiments and live end-to-end smoke run."""
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eda_benchmark.data_management.dataset.init_database import initialize_database
from eda_benchmark.data_management.benchmark.init_tool_database import initialize_tool_database
from eda_benchmark.data_management.dataset.generate_and_store_signal import generate_and_store_signal, save_ground_truth_excel
from eda_benchmark.data_management.dataset.validate_dataset import validate_dataset
from eda_benchmark.data_management.dataset.plot_dataset_distributions import create_distributions
from eda_benchmark.data_management.benchmark.validate_tool_database import validate_tool_database
from eda_benchmark.data_management.benchmark.insert_tool_configurations import insert_tool_configurations
from eda_benchmark.data_management.function_db.function_db import (
    save_scenarios, create_missing_generations, load_signal_ids, load_evaluations,
    load_report_evaluation, open_database, PROJECT_ROOT,
)
from eda_benchmark.data_management.migrate_database_to_english import file_sha256
from eda_benchmark.pipelines.common_tool.common_tool import load_signal
from eda_benchmark.pipelines.common_tool.run_tool_benchmark import run_benchmark
from eda_benchmark.evaluation.matching_evaluation.run_matching_evaluation import run_matching_evaluation, apply_evaluation_configuration
from eda_benchmark.evaluation.matching_evaluation.plot_matching import create_matching_plots
from eda_benchmark.evaluation.tool_evaluation.generate_excel_reports import generate_excel_reports
from eda_benchmark.evaluation.tool_evaluation.export_execution_times_excel import export_execution_times_excel
from eda_benchmark.evaluation.tool_evaluation.plot_violin import create_violin_plots

AUDIT = ROOT / "outputs/english_schema_verification"
AUDIT.mkdir(exist_ok=True)
resume = "--resume" in sys.argv
report = (json.loads((AUDIT / "verification_report.json").read_text(encoding="utf-8")) if resume else
          {"migrated_datasets": [], "historical_archive": "data/generated/single_signal/eda_dataset.sqlite3: earlier schema; preserved unchanged"})
migrations = json.loads((ROOT / "outputs/english_schema_migration_report.json").read_text(encoding="utf-8"))
originals = json.loads((ROOT / "outputs/english_schema_original_hashes.json").read_text(encoding="utf-8"))
for item in ([] if resume else migrations):
    source, target = Path(item["source"]), Path(item["destination"])
    before_hash = file_sha256(target)
    dataset = validate_dataset(target)
    tools = validate_tool_database(target)
    for signal_id in load_signal_ids(target, None):
        load_signal(target, signal_id)
    with open_database(target, read_only=True) as db:
        output_rows = db.execute("SELECT execution_id, signal_id, output_path FROM tool_execution WHERE status='COMPLETED'").fetchall()
    for execution_id, signal_id, relative in output_rows:
        path = Path(relative)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        content = json.loads(path.read_text(encoding="utf-8"))
        assert content["signal"]["id"] == signal_id, (execution_id, path)
    # An independent working copy can recalculate all matches without changing experiments.
    recalculated = AUDIT / (target.parent.name + "_recalculated.sqlite3")
    if recalculated.exists():
        raise FileExistsError(recalculated)
    with closing(sqlite3.connect(target.as_uri()+"?mode=ro", uri=True)) as original:
        with closing(sqlite3.connect(recalculated)) as working:
            original.backup(working)
    with open_database(recalculated, read_only=True) as db:
        names = [r[0] for r in db.execute("SELECT name FROM evaluation_configuration")]
    for name in names:
        apply_evaluation_configuration(recalculated, name)
    with closing(sqlite3.connect(target.as_uri()+"?mode=ro", uri=True)) as old:
        with closing(sqlite3.connect(recalculated.as_uri()+"?mode=ro", uri=True)) as new:
            for view in ("event_comparison_view", "evaluation_metrics_view"):
                sql = f'SELECT * FROM {view} ORDER BY 1,2,3,4,5,6'
                assert old.execute(sql).fetchall() == new.execute(sql).fetchall(), (target, view)
            sql = "SELECT evaluation_id, ground_truth_event_id, detected_event_id FROM event_match ORDER BY 1,2,3"
            assert old.execute(sql).fetchall() == new.execute(sql).fetchall(), target
    # A fresh evaluation changes timestamps and may allocate new match IDs;
    # the event associations and every derived metric must remain identical.
    assert file_sha256(target) == before_hash, target
    report["migrated_datasets"].append({"dataset": target.parent.name, "dataset_validation": dataset,
        "benchmark_validation": tools, "json_outputs_checked": len(output_rows),
        "matching_recalculated": True, "migrated_copy_unchanged": True})
    print("VERIFIED", target.parent.name, dataset, tools, flush=True)
    (AUDIT / "verification_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

smoke = AUDIT / "fresh_dataset"
database = smoke / "eda_dataset_en.sqlite3"
if database.exists() and not resume:
    raise FileExistsError(database)
if not resume:
    initialize_database(database)
    save_scenarios(database, [{"scenario_code": "SMOKE_TEST", "description": "Independent integration test",
        "planned_signal_count": 2, "duration_s": 120, "sampling_rate_hz": 32,
        "lambda_scr_s": 10, "lambda_art_s": None, "target_snr_db": None}])
    for generation_id in create_missing_generations(database):
        generate_and_store_signal(database, generation_id)
    save_ground_truth_excel(database)
initialize_tool_database(database)
insert_tool_configurations(database)
failures = run_benchmark(database, ("LEDALAB", "NEUROKIT2"), smoke / "tool_outputs")
assert failures == 0, failures
_, _, summary = run_matching_evaluation(database)
assert summary.evaluations == 6, summary
create_matching_plots(database, smoke / "matching_plots")
create_distributions(database, smoke / "distributions")
create_violin_plots(database, smoke / "violin")
generate_excel_reports(database, smoke / "reports")
export_execution_times_excel(database, smoke / "reports" / "execution_times.xlsx")
report["fresh_integration"] = {"dataset_validation": validate_dataset(database),
    "benchmark_validation": validate_tool_database(database), "matching": asdict(summary),
    "real_libraries": ["EDArt", "NeuroKit2", "Ledalab TTP (MATLAB)", "Ledalab CDA (MATLAB)"],
    "reports_and_plots_generated": True}
for relative, expected in originals.items():
    assert file_sha256(ROOT / relative) == expected, relative
report["all_original_database_hashes_unchanged"] = True
(AUDIT / "verification_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2), flush=True)
