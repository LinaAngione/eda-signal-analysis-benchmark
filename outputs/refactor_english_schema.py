"""One-time identifier refactor; retained with the migration audit artifacts."""
import ast
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eda_benchmark.data_management.schema_translation import (
    TABLE_NAMES, COLUMN_NAMES, VIEW_NAMES, STATUS_VALUES,
)

def sql_constant(path, name):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError(name)

fixture = ROOT / "tests/fixtures/legacy_schema.sql"
if fixture.exists():
    raise FileExistsError(fixture)
fixture.parent.mkdir(exist_ok=True)
fixture.write_text(
    "-- Historical schema, frozen before the English migration. Do not translate.\n"
    + sql_constant(ROOT / "src/eda_benchmark/data_management/dataset/init_database.py", "SCHEMA_SQL")
    + sql_constant(ROOT / "src/eda_benchmark/data_management/benchmark/init_tool_database.py", "TOOL_SCHEMA_SQL"),
    encoding="utf-8",
)
manifest = {}
for path in sorted((ROOT / "data/generated").glob("*/eda_dataset.sqlite3")):
    manifest[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
(ROOT / "outputs/english_schema_original_hashes.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

objects = {
    "idx_generazione_configurazione": "idx_generation_configuration",
    "idx_evento_segnale": "idx_ground_truth_event_signal",
    "idx_segnale_percorso_immagine": "idx_signal_image_path",
    "idx_configurazione_tool_tool": "idx_tool_configuration_tool",
    "idx_esecuzione_tool_segnale": "idx_tool_execution_signal",
    "idx_esecuzione_tool_configurazione": "idx_tool_execution_configuration",
    "idx_evento_scr_tool_esecuzione": "idx_detected_event_execution",
    "idx_valutazione_esecuzione_tool": "idx_evaluation_execution",
    "idx_abbinamento_valutazione": "idx_event_match_evaluation",
    "trg_evento_scr_tool_peak_insert": "trg_detected_event_peak_insert",
    "trg_evento_scr_tool_peak_update": "trg_detected_event_peak_update",
    "trg_valutazione_esecuzione_insert": "trg_execution_evaluation_insert",
    "trg_valutazione_esecuzione_update": "trg_execution_evaluation_update",
    "trg_abbinamento_evento_insert": "trg_event_match_insert",
    "trg_abbinamento_evento_update": "trg_event_match_update",
}
aliases = {
    "nome_tool": "tool_name",
    "descrizione_scenario": "scenario_description",
    "numero_coppie_scr": "matched_scr_count",
    "ampiezza_gt_media_us": "mean_gt_amplitude_us",
    "ampiezza_tool_media_us": "mean_tool_amplitude_us",
    "numero_picchi_gt": "ground_truth_peak_count",
    "conteggi": "counts",
    "errori": "errors",
    "NPZ_COMPRESSO": "NPZ_COMPRESSED",
}
mapping = TABLE_NAMES | COLUMN_NAMES | VIEW_NAMES | STATUS_VALUES | objects | aliases
pattern = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + r")\b")
paths = list((ROOT / "src").rglob("*.py")) + list((ROOT / "tests").rglob("*.py"))
paths += list((ROOT / "src").rglob("*.md")) + [ROOT / "README.md"]
changed = []
for path in paths:
    if path.name == "schema_translation.py":
        continue
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    translated = pattern.sub(lambda m: mapping[m.group()], text)
    if translated != text:
        path.write_bytes(translated.encode("utf-8"))
        changed.append(path.relative_to(ROOT).as_posix())
print(json.dumps({"changed": changed, "original_databases": list(manifest)}, indent=2))
