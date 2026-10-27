"""Create and verify an English-schema sibling without changing the source DB."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid

SRC_DIRECTORY = Path(__file__).resolve().parents[2]
if str(SRC_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(SRC_DIRECTORY))

from eda_benchmark.data_management.dataset.init_database import SCHEMA_SQL
from eda_benchmark.data_management.benchmark.init_tool_database import TOOL_SCHEMA_SQL
from eda_benchmark.data_management.schema_translation import (
    COLUMN_NAMES, TABLE_NAMES, VIEW_NAMES, translate_value,
)

BASE_TABLES = set(list(TABLE_NAMES)[:4])


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _columns(connection: sqlite3.Connection, name: str) -> list[str]:
    return [row[1] for row in connection.execute(f"PRAGMA table_info({_quote(name)})")]


def _rows(connection: sqlite3.Connection, name: str, columns: list[str]) -> list[tuple]:
    fields = ", ".join(map(_quote, columns))
    order = ", ".join(str(index + 1) for index in range(len(columns)))
    return connection.execute(f"SELECT {fields} FROM {_quote(name)} ORDER BY {order}").fetchall()


def _check_integrity(connection: sqlite3.Connection) -> None:
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity_check failed.")
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("Foreign-key violations found.")


def verify_equivalence(source: sqlite3.Connection, target: sqlite3.Connection) -> dict:
    """Compare every cell and both views, including NULLs, IDs and floating values."""
    source_tables = {
        row[0] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if source_tables not in (BASE_TABLES, set(TABLE_NAMES)):
        raise ValueError(f"Unsupported source tables: {sorted(source_tables)}")
    expected_tables = {TABLE_NAMES[name] for name in source_tables}
    target_tables = {row[0] for row in target.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )}
    if target_tables != expected_tables:
        raise ValueError("Target table set differs from the mapped source.")
    counts = {}
    for old, new in TABLE_NAMES.items():
        if old not in source_tables:
            continue
        columns = _columns(source, old)
        mapped = [COLUMN_NAMES.get(name, name) for name in columns]
        if mapped != _columns(target, new):
            raise ValueError(f"Unsupported columns or order in {old}.")
        expected = [tuple(translate_value(old, col, value) for col, value in zip(columns, row))
                    for row in _rows(source, old, columns)]
        actual = _rows(target, new, mapped)
        if expected != actual:
            raise ValueError(f"Data mismatch in {old} -> {new}.")
        counts[new] = len(actual)
    source_views = {row[0] for row in source.execute(
        "SELECT name FROM sqlite_master WHERE type='view'"
    )}
    expected_views = set(VIEW_NAMES) if source_tables == set(TABLE_NAMES) else set()
    if source_views != expected_views:
        raise ValueError(f"Unsupported source views: {sorted(source_views)}")
    view_counts = {}
    for old in sorted(source_views):
        new = VIEW_NAMES[old]
        columns = _columns(source, old)
        mapped = [COLUMN_NAMES.get(name, name) for name in columns]
        if mapped != _columns(target, new):
            raise ValueError(f"View columns differ: {old}.")
        before = _rows(source, old, columns)
        after = _rows(target, new, mapped)
        if before != after:
            raise ValueError(f"Derived results changed: {old}.")
        view_counts[new] = len(after)
    _check_integrity(target)
    return {"table_rows": counts, "view_rows": view_counts,
            "all_cells_equal": True, "derived_results_equal": True,
            "integrity_check": "ok", "foreign_key_violations": 0}


def migrate_database(source_path: Path, destination_path: Path | None = None) -> dict:
    """Copy to a new sibling, translating names and controlled status/format codes."""
    source_path = source_path.resolve(strict=True)
    destination_path = (destination_path or source_path.with_stem(source_path.stem + "_en")).resolve()
    if source_path == destination_path or destination_path.exists():
        raise FileExistsError(f"Destination already exists: {destination_path}")
    if destination_path.parent != source_path.parent:
        raise ValueError("The English copy must remain beside the source to preserve relative file paths.")
    before_hash = file_sha256(source_path)
    temporary = destination_path.with_name(f".{destination_path.stem}.{uuid.uuid4().hex}.sqlite3")
    try:
        with temporary.open("xb"):
            pass
        with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source:
            source.execute("PRAGMA foreign_keys = ON")
            source.execute("BEGIN")
            _check_integrity(source)
            tables = {row[0] for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )}
            if tables not in (BASE_TABLES, set(TABLE_NAMES)):
                raise ValueError(f"Unsupported Italian schema: {sorted(tables)}")
            with closing(sqlite3.connect(temporary)) as target:
                target.execute("PRAGMA foreign_keys = ON")
                schema = SCHEMA_SQL + (TOOL_SCHEMA_SQL if tables == set(TABLE_NAMES) else "")
                target.executescript("BEGIN IMMEDIATE;\n" + schema)
                for old, new in TABLE_NAMES.items():
                    if old not in tables:
                        continue
                    columns = _columns(source, old)
                    mapped = [COLUMN_NAMES.get(name, name) for name in columns]
                    if mapped != _columns(target, new):
                        raise ValueError(f"Unsupported columns in {old}; no data copied.")
                    values = (tuple(translate_value(old, col, value) for col, value in zip(columns, row))
                              for row in _rows(source, old, columns))
                    fields = ", ".join(map(_quote, mapped))
                    placeholders = ", ".join("?" for _ in mapped)
                    target.executemany(f"INSERT INTO {_quote(new)} ({fields}) VALUES ({placeholders})", values)
                report = verify_equivalence(source, target)
                target.commit()
        if file_sha256(source_path) != before_hash:
            raise RuntimeError("The source changed during migration; the English copy was not published.")
        # Atomic no-clobber publication: link fails if another file now exists.
        os.link(temporary, destination_path)
        return {"source": str(source_path), "destination": str(destination_path),
                "source_sha256": before_hash, "source_unchanged": True, **report}
    finally:
        if temporary.exists():
            temporary.unlink()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True, help="Original Italian database (read only)")
    parser.add_argument("--output", type=Path, help="New sibling database; default: <original_stem>_en.sqlite3")
    args = parser.parse_args()
    print(json.dumps(migrate_database(args.database, args.output), indent=2))


if __name__ == "__main__":
    main()
