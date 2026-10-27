import ast
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eda_benchmark.data_management.schema_translation import TABLE_NAMES, COLUMN_NAMES, VIEW_NAMES, STATUS_VALUES
from eda_benchmark.data_management.dataset.init_database import SCHEMA_SQL
from eda_benchmark.data_management.benchmark.init_tool_database import TOOL_SCHEMA_SQL

mapping = TABLE_NAMES | COLUMN_NAMES | VIEW_NAMES | STATUS_VALUES
extra = {"nome_tool":"tool_name", "descrizione_scenario":"scenario_description", "numero_coppie_scr":"matched_scr_count",
         "ampiezza_gt_media_us":"mean_gt_amplitude_us", "ampiezza_tool_media_us":"mean_tool_amplitude_us", "numero_picchi_gt":"ground_truth_peak_count"}
mapping |= extra
generic = {"generazione", "nome", "note", "descrizione", "stato", "linguaggio", "algoritmo", "precisione", "richiamo"}
pattern = re.compile(r"\b(?:"+"|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True))+r")\b")
def translate(text, technical):
    return pattern.sub(lambda m: mapping[m.group()] if technical or m.group() not in generic else m.group(), text)

for name in subprocess.check_output(["git", "diff", "--name-only"], cwd=ROOT, text=True).splitlines():
    if not name.endswith(".md"):
        continue
    text = subprocess.check_output(["git", "show", "HEAD:"+name], cwd=ROOT).decode("utf-8-sig")
    parts = re.split(r"(```[\s\S]*?```|`[^`\n]+`)", text)
    result = "".join(translate(part, part.startswith("`")) for part in parts)
    result = result.replace("eda_dataset.sqlite3", "eda_dataset_en.sqlite3")
    (ROOT/name).write_text(result, encoding="utf-8", newline="\n")

doc = ROOT / "docs/database_english_schema.md"
doc.parent.mkdir(exist_ok=True)
lines = ["# English database schema", "", "Updated: 26 October 2026.", "",
    "The application now uses English table, column, view, index and trigger names. Scientific values, IDs, seeds, configuration JSON, scenario codes, descriptions and external file paths are preserved. Controlled status codes are translated to `IN_PROGRESS`, `COMPLETED` and `FAILED`; `NPZ_COMPRESSO` becomes `NPZ_COMPRESSED`. Existing NPZ, PNG, JSON, CSV and Excel files are not rewritten.", "",
    "## Databases to use", "",
    "Use `data/generated/<dataset>/eda_dataset_en.sqlite3`. The default is `prototype/eda_dataset_en.sqlite3`. English copies are available for `prototype`, `200_segnali`, `230_segnali`, `230_segnali_seed_casuali` and `prova_0_7s`. The original `eda_dataset.sqlite3` files are preserved unchanged.", "",
    "The historical `single_signal/eda_dataset.sqlite3` uses an earlier, incompatible schema (including generator-version and checksum columns). It remains an unchanged archive; migration refuses it rather than discarding fields or inventing missing metadata. It was already incompatible with the current benchmark before this change.", "",
    "## Migration", "", "```powershell",
    "python src/eda_benchmark/data_management/migrate_database_to_english.py --database data/generated/my_dataset/eda_dataset.sqlite3", "```", "",
    "The command opens the source read-only and creates a sibling `eda_dataset_en.sqlite3`. It refuses an existing destination or an unsupported schema. Before publishing the copy it compares every table cell (with only the documented code translations), both views, referential integrity and the source SHA-256. Keeping the copy beside its source preserves relative signal and image paths. No generation, tool analysis or matching is rerun by the migration.", "",
    "Application commands deliberately reject the historical Italian schema with a message pointing to migration; they never migrate or modify it automatically. New databases created by the initialization scripts use English names regardless of their filename.", "",
    "## Table and view mapping", "", "| Historical name | English name |", "|---|---|"]
lines += [f"| `{old}` | `{new}` |" for old,new in (TABLE_NAMES | VIEW_NAMES).items()]
lines += ["", "## Column mapping", "", "Unlisted identifiers (for example `seed`, `driver_sample`, `peak_sample_gt`, `amplitude_gt_us`, `lambda_scr_s` and `lambda_art_s`) already use English or mathematical notation and stay unchanged.", "", "| Historical name | English name |", "|---|---|"]
lines += [f"| `{old}` | `{new}` |" for old,new in COLUMN_NAMES.items()]
lines += ["", "## Complete current schema", ""]
with sqlite3.connect(":memory:") as db:
    db.executescript(SCHEMA_SQL + TOOL_SCHEMA_SQL)
    for name in list(TABLE_NAMES.values()) + list(VIEW_NAMES.values()):
        lines += [f"### `{name}`", "", "| Column | Type | Primary key |", "|---|---|---|"]
        lines += [f"| `{row[1]}` | {row[2] or 'Derived'} | {'Yes' if row[5] else ''} |" for row in db.execute(f'PRAGMA table_info("{name}")')]
        lines += [""]
lines += ["## Verification artifacts", "",
    "- `outputs/english_schema_baseline_tests.log`: tests before the change.",
    "- `outputs/english_schema_full_tests.log`: tests with the English schema and migration cases.",
    "- `outputs/english_schema_original_hashes.json`: original database checksums.",
    "- `outputs/english_schema_migration_report.json`: full table/view comparisons for the five benchmark databases.",
    "- `outputs/english_schema_verification/verification_report.json`: dataset, output, matching and real-tool integration checks.", ""]
doc.write_text("\n".join(lines), encoding="utf-8")
print(doc)
