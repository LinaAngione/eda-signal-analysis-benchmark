"""Crea nuove versioni senza alterare i dataset generati in precedenza."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from eda_benchmark.data_management.dataset.dataset_paths import DatasetPaths
from eda_benchmark.data_management.dataset.init_database import initialize_database
from eda_benchmark.data_management.dataset.scenario_workbook import (
    DEFAULT_SCENARIOS_PATH, read_scenarios_bytes, scenarios_fingerprint,
)
from eda_benchmark.data_management.function_db.function_db import PROJECT_ROOT, save_scenarios


def read_manifest(paths: DatasetPaths) -> dict[str, Any]:
    return json.loads((paths.directory / "dataset.json").read_text(encoding="utf-8"))


def update_manifest(paths: DatasetPaths, **changes: Any) -> None:
    manifest = read_manifest(paths)
    manifest.update(changes)
    target = paths.directory / "dataset.json"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


def prepare_dataset(
    scenarios_path: Path = DEFAULT_SCENARIOS_PATH,
    project_root: Path = PROJECT_ROOT,
) -> tuple[DatasetPaths, bool]:
    content = scenarios_path.read_bytes()
    scenarios = read_scenarios_bytes(content)
    fingerprint = scenarios_fingerprint(scenarios)
    root = project_root.resolve()
    generated = root / "data" / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    numbers = [int(match[1]) for entry in generated.iterdir()
               if entry.is_dir() and (match := re.fullmatch(r"dataset([1-9][0-9]*)", entry.name))]
    if numbers:
        latest = DatasetPaths(root, max(numbers))
        if (latest.directory / "dataset.json").is_file():
            manifest = read_manifest(latest)
            if manifest["scenarios_fingerprint"] == fingerprint:
                if not latest.database.is_file():
                    raise FileNotFoundError(f"Database mancante per {latest.name}. Conservare la cartella e controllare l'errore.")
                saved = read_scenarios_bytes((latest.directory / "scenari.xlsx").read_bytes())
                if scenarios_fingerprint(saved) != fingerprint:
                    raise ValueError(f"La copia degli scenari di {latest.name} e' stata modificata.")
                return latest, False
    number = max(numbers, default=0) + 1
    while True:
        paths = DatasetPaths(root, number)
        # Non riusa cartelle di output preesistenti, anche se manca il database.
        if paths.results.exists() or paths.outputs.exists():
            number += 1
            continue
        try:
            paths.directory.mkdir()
            break
        except FileExistsError:
            number += 1
    (paths.directory / "scenari.xlsx").write_bytes(content)
    manifest = {
        "dataset": paths.name,
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scenarios_fingerprint": fingerprint,
        "scenarios": scenarios,
        "planned_signals": sum(item["numero_segnali_previsti"] for item in scenarios),
        "seed_rule": "id_config_edart * 1000000 + indice_generazione; scenari ordinati per codice",
        "status": "PREPARAZIONE",
    }
    (paths.directory / "dataset.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        initialize_database(paths.database)
        save_scenarios(paths.database, scenarios)
        paths.results.mkdir(parents=True)
        paths.outputs.mkdir(parents=True)
        update_manifest(paths, status="PREPARATO")
    except Exception as error:
        update_manifest(paths, status="FALLITO", error=str(error))
        raise
    return paths, True
