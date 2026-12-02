# EDA Signal Analysis Benchmark

Benchmark della tesi per confrontare NeuroKit2 e Ledalab su segnali EDA sintetici generati con EDArt.

## Esperimento predefinito

- **230 segnali**, 10 scenari: 30 realizzazioni per S01–S03, 20 per S04–S10.
- Durata **120 s**, campionamento **32 Hz**, 3.840 campioni per segnale.
- Seed casuale a 32 bit salvato per ogni generazione; **2.593 SCR ground truth** nel dataset della tesi.
- Metodi: **NeuroKit2 0.2.13**, **Ledalab 3.4.9 TTP e CDA**.
- Matching Liu–Haralick uno a uno con tolleranza inclusiva di **±0,5 s** (16 campioni).
- Database: `data/generated/230_segnali_seed_casuali/eda_dataset_230.sqlite3`.

I conteggi nativi dei tool sono distinti dagli eventi usati nel matching. Precision, recall e F1 usano le associazioni; gli errori temporali e di ampiezza usano le coppie abbinate, con ampiezza disponibile per il secondo confronto. Le definizioni native delle ampiezze restano distinte. Le metriche per segnale sono calcolate nelle viste SQLite; i riepiloghi escludono i valori non definiti.

## Ambiente

Windows, **Python 3.14.2** e **MATLAB R2026a**. Dalla cartella del progetto:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
```

Le dipendenze principali sono fissate alle versioni dell'esperimento. Collocare i tool esterni in `external/EDArt_python/EDArt.py` e `external/ledalab-349/ledalab-349/Ledalab.m`; fonti e installazione in [external/README.md](external/README.md). MATLAB deve essere disponibile come `matlab`, oppure indicato con `--matlab`.

## Uso sui risultati della tesi

Tutti i comandi seguenti usano automaticamente il database definitivo. La generazione dei report legge i risultati salvati e non riesegue i tool o il matching.

```powershell
.venv\Scripts\python -m eda_benchmark.data_management.dataset.validate_dataset
.venv\Scripts\python -m eda_benchmark.data_management.benchmark.validate_tool_database
.venv\Scripts\python -m eda_benchmark.evaluation.tool_evaluation.generate_excel_reports
.venv\Scripts\python -m eda_benchmark.evaluation.tool_evaluation.export_execution_times_excel
.venv\Scripts\python -m eda_benchmark.data_management.dataset.plot_dataset_distributions
```

I report Excel sono in `outputs/reports/230_segnali_seed_casuali_position_matching/excel/`; le figure in `results/figures/230_segnali_seed_casuali_position_matching/`. Sono inclusi sei heatmap con CSV, violin a sei pannelli, Bland–Altman complessivi e per scenario e distribuzioni della ground truth. Per sostituire Excel già esistenti usare `--overwrite`.

## Nuovi esperimenti

Modificare `COMMON` e `SCENARIOS` in `data_management/dataset/insert_scenario.py` e scegliere un **nuovo** percorso `--database`, da passare a tutti gli script. Il profilo della tesi usa 120 s e 32 Hz.

Ordine di esecuzione: `dataset.init_database` → `dataset.insert_scenario` → `dataset.generate_and_store_signal` → `benchmark.init_tool_database` → `benchmark.insert_tool_configurations` → `benchmark.insert_matching_configuration` → `pipelines.common_tool.run_tool_benchmark` → `evaluation.matching_evaluation.run_matching_evaluation`. I primi sei moduli hanno prefisso `eda_benchmark.data_management`; gli ultimi due `eda_benchmark`.

La generazione riprende solo i segnali mancanti e conserva i seed registrati. Il benchmark salta le esecuzioni completate. Nessun reset o migrazione dei database è automatico.

## Struttura e verifiche

`src/eda_benchmark/`: generazione e database (`data_management`), adapter dei tool (`pipelines`), matching e report (`evaluation`), percorsi (`utils`). Schema e convenzioni dei dati: [docs/database_english_schema.md](docs/database_english_schema.md).

Le verifiche automatiche sono in `tests/`:

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```

Dati, output, strumenti esterni e `old/` restano locali e sono esclusi da Git. `old/` conserva esperimenti precedenti, script temporanei sostituiti e versioni anteriori alla pulizia; il manifest permette di risalire ai percorsi originali.
