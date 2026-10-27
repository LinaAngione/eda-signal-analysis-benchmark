"""Migration audit for the six existing datasets; never modifies old databases."""
import json
from pathlib import Path
import sys
import sqlite3
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from eda_benchmark.data_management.migrate_database_to_english import migrate_database, file_sha256, verify_equivalence

manifest = json.loads((ROOT / "outputs/english_schema_original_hashes.json").read_text(encoding="utf-8"))
reports = []
for relative, original_hash in manifest.items():
    source = ROOT / relative
    if file_sha256(source) != original_hash:
        raise RuntimeError(f"Original changed since baseline: {source}")
    if source.parent.name == "single_signal":
        print("ARCHIVE", source, "earlier schema preserved unchanged", flush=True)
        continue
    target = source.with_stem(source.stem + "_en")
    if target.exists():
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro", uri=True)) as old:
            with closing(sqlite3.connect(target.as_uri()+"?mode=ro", uri=True)) as new:
                result = verify_equivalence(old, new)
        report = {"source": str(source), "destination": str(target), "source_sha256": original_hash,
                  "source_unchanged": True, **result}
    else:
        report = migrate_database(source)
    reports.append(report)
    (ROOT / "outputs/english_schema_migration_report.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(source.parent.name, report["table_rows"], flush=True)
for relative, original_hash in manifest.items():
    assert file_sha256(ROOT / relative) == original_hash, relative
print("All source hashes unchanged; every row and both views verified.")
