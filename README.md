# EDA Signal Analysis Benchmark

Benchmark della tesi per confrontare NeuroKit2 e Ledalab su segnali EDA sintetici generati con EDArt.

## Esperimento predefinito

- **230 segnali**, 10 scenari: 30 realizzazioni per S01–S03, 20 per S04–S10.
- Durata **120 s**, campionamento **32 Hz**, 3.840 campioni per segnale.
- Seed casuale a 32 bit salvato per ogni generazione; **2.593 SCR ground truth** nel dataset della tesi.
- Metodi: **NeuroKit2 0.2.13**, **Ledalab 3.4.9 TTP e CDA**.
- Matching Liu–Haralick uno a uno con tolleranza inclusiva di **±0,5 s** (16 campioni).
- Database: `data/generated/eda_dataset_230/eda_dataset_230.sqlite3`.

I conteggi nativi dei tool sono distinti dagli eventi usati nel matching. Precision, recall e F1 usano le associazioni; gli errori temporali e di ampiezza usano le coppie abbinate, con ampiezza disponibile per il secondo confronto. Le definizioni native delle ampiezze restano distinte. Le metriche per segnale sono calcolate nelle viste SQLite; i riepiloghi escludono i valori non definiti.

## Ambiente

Ambiente dell'esperimento: Windows, **Python 3.14.2** e **MATLAB R2026a**. Per validare il dataset e generare i report dai risultati salvati basta Python con le dipendenze indicate.

Per scaricare il progetto con il dataset definitivo:

```powershell
git clone https://github.com/LinaAngione/eda-signal-analysis-benchmark.git
cd eda-signal-analysis-benchmark
```

Dalla cartella del progetto:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
```

Le dipendenze principali sono fissate alle versioni dell'esperimento. EDArt serve per generare nuovi segnali; MATLAB e Ledalab servono per eseguire le pipeline Ledalab. Installazione e percorsi attesi sono descritti in [external/README.md](external/README.md). MATLAB deve essere disponibile come `matlab`, oppure indicato con `--matlab`.

## Dataset incluso

Il [dataset definitivo](data/generated/eda_dataset_230/README.md) è incluso nel repository:

- `eda_dataset_230.sqlite3`: scenari, seed, ground truth, configurazioni, 690 esecuzioni e valutazioni, abbinamenti e viste delle metriche;
- `signals/`: i 230 segnali NPZ con le componenti sintetiche;
- `plots/`: le 230 immagini PNG dei segnali;
- `Ground_Truth_SCR.xlsx`: esportazione della ground truth;
- `impostazioni_dataset.json`: impostazioni originali della generazione.

Sono inclusi anche i 690 `result.json` dei tool in `outputs/tool_outputs/eda_dataset_230/`, nelle sottocartelle `ledalab/` e `neurokit2/`. I percorsi registrati nel database sono relativi al progetto. I JSON conservano gli output originali e l'ambito di misura dei tempi; abbinamenti e metriche definitive sono nel database.

## Uso sui risultati della tesi

Nella stessa sessione PowerShell, con `PYTHONPATH=src`, i comandi seguenti usano automaticamente il database incluso. La generazione dei report legge i risultati salvati e non riesegue i tool o il matching. Per questi comandi non occorre installare EDArt, MATLAB o Ledalab.

```powershell
.venv\Scripts\python -m eda_benchmark.data_management.dataset.validate_dataset
.venv\Scripts\python -m eda_benchmark.data_management.benchmark.validate_tool_database
.venv\Scripts\python -m eda_benchmark.evaluation.tool_evaluation.generate_excel_reports
.venv\Scripts\python -m eda_benchmark.evaluation.tool_evaluation.export_execution_times_excel
```

I report Excel vengono creati in `outputs/reports/eda_dataset_230/`; le figure in `results/figures/eda_dataset_230/`: sei heatmap con CSV, violin a sei pannelli e Bland–Altman. Per sostituire Excel già esistenti usare `--overwrite`. Questi report e grafici derivati, i log, gli esperimenti precedenti e gli strumenti esterni sono esclusi da Git.

## Nuovi esperimenti

Installare prima EDArt e Ledalab nei percorsi indicati in [external/README.md](external/README.md). Modificare `COMMON` e `SCENARIOS` in `src/eda_benchmark/data_management/dataset/insert_scenario.py` e scegliere un **nuovo** percorso `--database`, da passare a tutti gli script, inclusi quelli di validazione e report. Il profilo della tesi usa 120 s e 32 Hz.

Ordine di esecuzione: `dataset.init_database` → `dataset.insert_scenario` → `dataset.generate_and_store_signal` → `benchmark.init_tool_database` → `benchmark.insert_tool_configurations` → `benchmark.insert_matching_configuration` → `pipelines.common_tool.run_tool_benchmark` → `evaluation.matching_evaluation.run_matching_evaluation`. I primi sei moduli hanno prefisso `eda_benchmark.data_management`; gli ultimi due `eda_benchmark`.

La generazione assegna nuovi seed casuali; alla ripresa genera solo i segnali mancanti e conserva i seed registrati. Per analizzare esattamente il dataset della tesi usare i file inclusi. Il benchmark salta le esecuzioni completate. Nessun reset o migrazione dei database è automatico.

## Struttura e verifiche

`src/eda_benchmark/`: generazione e database (`data_management`), adapter dei tool (`pipelines`), matching e report (`evaluation`), percorsi (`utils`). Schema e convenzioni dei dati: [docs/schema_database.md](docs/schema_database.md).

Le verifiche automatiche sono in `tests/`. Per eseguire l'intera suite serve anche EDArt nel percorso indicato in `external/README.md`:

```powershell
.venv\Scripts\python -m unittest discover -s tests -v
```
