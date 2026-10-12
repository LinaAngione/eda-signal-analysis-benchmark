"""Lettura e validazione delle impostazioni modificabili in Scenari.xlsx."""

from __future__ import annotations

import hashlib
import io
import json
import math
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from eda_benchmark.data_management.function_db.function_db import PROJECT_ROOT


DEFAULT_SCENARIOS_PATH = PROJECT_ROOT / "config" / "Scenari.xlsx"
SCENARIO_COLUMNS = (
    "codice_scenario", "descrizione", "numero_segnali_previsti", "durata_s",
    "frequenza_campionamento_hz", "lambda_scr_s", "snr_target_db", "lambda_art_s",
)


def read_scenarios_bytes(content: bytes) -> list[dict[str, Any]]:
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    try:
        if "Scenari" not in workbook.sheetnames:
            raise ValueError("L'Excel deve contenere il foglio Scenari.")
        rows = workbook["Scenari"].iter_rows(values_only=True)
        header = next(rows, ())
        names = [str(value).strip() if value is not None else "" for value in header]
        if any(names.count(name) != 1 for name in SCENARIO_COLUMNS):
            raise ValueError("Intestazioni mancanti o duplicate. Attese: " + ", ".join(SCENARIO_COLUMNS))
        positions = {name: names.index(name) for name in SCENARIO_COLUMNS}
        scenarios = []
        seen = set()
        for row_number, row in enumerate(rows, start=2):
            values = {name: row[index] if index < len(row) else None for name, index in positions.items()}
            if all(value is None or value == "" for value in values.values()):
                continue
            label = f"Riga {row_number}"
            for name in ("codice_scenario", "descrizione"):
                value = values[name]
                if not isinstance(value, str) or not value.strip() or value.strip().startswith("="):
                    raise ValueError(f"{label}: {name} deve contenere testo, senza formule.")
                values[name] = value.strip()
            if values["codice_scenario"] in seen:
                raise ValueError(f"{label}: codice scenario duplicato: {values['codice_scenario']}.")
            seen.add(values["codice_scenario"])
            for name in SCENARIO_COLUMNS[2:]:
                value = values[name]
                if name in {"snr_target_db", "lambda_art_s"} and value in (None, ""):
                    values[name] = None
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ValueError(f"{label}: {name} deve essere un numero finito, senza formule.")
                if name != "snr_target_db" and value <= 0:
                    raise ValueError(f"{label}: {name} deve essere maggiore di zero.")
                if name == "numero_segnali_previsti":
                    if value != int(value) or value >= 1_000_000:
                        raise ValueError(f"{label}: numero_segnali_previsti deve essere un intero da 1 a 999999.")
                    values[name] = int(value)
                else:
                    values[name] = float(value)
            samples = values["durata_s"] * values["frequenza_campionamento_hz"]
            if not math.isclose(samples, round(samples), rel_tol=0, abs_tol=1e-8) or samples < 2:
                raise ValueError(f"{label}: durata × frequenza deve dare un numero intero di almeno 2 campioni.")
            if values["frequenza_campionamento_hz"] <= 0.08:
                raise ValueError(f"{label}: frequenza troppo bassa per il filtro tonico EDArt (0,04 Hz).")
            scenarios.append(values)
        if not scenarios:
            raise ValueError("Inserire almeno uno scenario nel foglio Scenari.")
        return sorted(scenarios, key=lambda item: item["codice_scenario"])
    finally:
        workbook.close()


def read_scenarios(path: Path = DEFAULT_SCENARIOS_PATH) -> list[dict[str, Any]]:
    return read_scenarios_bytes(path.read_bytes())


def scenarios_fingerprint(scenarios: list[dict[str, Any]]) -> str:
    """Confronta i valori, ignorando formattazione e ordine delle righe."""
    canonical = json.dumps(sorted(scenarios, key=lambda row: row["codice_scenario"]),
                           ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
