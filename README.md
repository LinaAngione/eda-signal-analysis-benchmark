# EDA Signal Analysis Benchmark

Bachelor's thesis project focused on comparing tools and
pipelines for electrodermal activity (EDA) signal processing and feature
extraction.

## Project structure

- `src/eda_benchmark/`: reusable project code. Database code is divided into
  the initial `database/prototype/` and the complete `database/main/`.
- `src/eda_benchmark/pipelines/common.py`: caricamento del segnale e salvataggio
  degli output condivisi da tutti i tool EDA.
- `src/eda_benchmark/database/common.py`: connessione SQLite e percorso del
  database, condivisi da generazione, pipeline e valutazioni.
- `src/eda_benchmark/pipelines/executions.py`: configurazioni, stati delle
  esecuzioni e registrazione dei risultati, usati dal benchmark e dal batch CDA.
- `data/`: input, synthetic and processed data.
- `results/`: generated tables, figures and reports.
- `tests/`: automated tests.
- `external/`: optional third-party tools not installed as dependencies.

Third-party source code is not committed. See [`external/README.md`](external/README.md)
for the official download sources and expected local paths.

Gli esperimenti precedenti sono conservati in
[`../archivio/2026-10-11-pulizia/`](../archivio/2026-10-11-pulizia/README.md),
con i percorsi originali e un inventario dei file. Il dataset e il database
operativi rimangono nelle cartelle indicate sopra.

Le funzioni `run_single_signal` restituiscono un `PipelineResult` con
`result_path`, `detections`, `tool_version` ed `elapsed_ms`. Il benchmark usa
questi dati in memoria; CSV e `result.json` continuano a essere salvati.

## Current benchmark scope

The current comparison is limited to Ledalab and NeuroKit2. Tool results are
stored event by event using only SCR peak position and amplitude; onset is kept
out of the comparison for now. The additive SQLite schema and its validation
instructions are documented in
[`src/eda_benchmark/database/main/README.md`](src/eda_benchmark/database/main/README.md).

After registering the tool configurations, NeuroKit2 and both Ledalab
configurations (TTP and CDA) can be executed on all completed signals and
persisted in SQLite with:

```powershell
python src/eda_benchmark/pipelines/run_tool_benchmark.py
```

Before running any tool, the benchmark checks that each tool configuration's
sampling rate matches the sampling rate stored for the selected signals. A
mismatch stops the run; it does not resample the signal.

## Ampiezze native e soglie della prima sperimentazione

La prima analisi delle ampiezze conserva e confronta le definizioni native:
`SCR_Amplitude` per NeuroKit2, `trough2peakAnalysis.amp` per Ledalab TTP e
`analysis.amp` per Ledalab CDA. Nei risultati vengono dichiarate le rispettive
definizioni e l'ampiezza teorica EDArt usata come riferimento. Un confronto con
ampiezze armonizzate e' una possibile fase successiva separata.

Le soglie mantengono i default delle versioni installate: `amplitude_min=0.1`
in NeuroKit2 0.2.13, relativo all'ampiezza massima nel segnale, e `0.01 uS` in Ledalab
3.49, corrispondente al preset di esportazione `leda2.set.export.SCRmin` per
TTP e CDA. Quest'ultimo e' un filtro sugli eventi esportati, distinto dalle
soglie interne dell'analisi Ledalab.

## Event matching method

Detected SCR peaks are associated with ground-truth peaks using the optimal
one-to-one matching principle proposed by Liu and Haralick (2002). The cost of
a valid pair is its absolute temporal distance in samples. Pairs outside the
configured tolerance are represented as high-cost ghost pairs. The assignment
therefore maximizes the number of valid pairs first and, among solutions with
the same cardinality, minimizes total localization error. Unmatched
ground-truth peaks are false negatives and unmatched detections are false
positives.

The primary SciPy implementation and its methodology identifier
`LIU_HARALICK_2002_OPTIMAL_ONE_TO_ONE` are in
[`src/eda_benchmark/evaluation/event_matching.py`](src/eda_benchmark/evaluation/event_matching.py).
An alternative NetworkX implementation is available in
[`src/eda_benchmark/evaluation/event_matching_networkx.py`](src/eda_benchmark/evaluation/event_matching_networkx.py).
Their direct dependencies are pinned in `requirements-evaluation.txt`, and the
equivalence of their optimization objectives is checked by
`tests/evaluation/test_event_matching_implementations.py`.
The reference is G. Liu and R. M. Haralick, *Optimal matching problem in
detection and recognition performance evaluation*, Pattern Recognition 35(10),
2125-2139, 2002, DOI: https://doi.org/10.1016/S0031-3203(01)00204-7.

The 0.5-second evaluation configuration can be registered and applied to all
completed tool executions with:

```powershell
python src/eda_benchmark/evaluation/run_database_evaluation.py
```

The per-signal evaluation metrics can then be exported to CSV with:

```powershell
python src/eda_benchmark/evaluation/export_evaluations_csv.py
```

The exporter also accepts `--database` and `--output` to select different
input and output paths. It rejects an output path that identifies the SQLite
database itself.

L'esportazione corrente, aggiornata il 5 ottobre 2026, contiene 300 righe:
100 per NeuroKit2 (`id_config_tool=1`), 100 per Ledalab TTP (`2`) e 100 per
Ledalab CDA (`3`). Il campo `nome_tool` vale Ledalab per entrambe le sue
configurazioni; per distinguerle si usa `id_config_tool`.

## Bland-Altman dei conteggi SCR

Per confrontare il numero di eventi SCR rilevati da ogni configurazione con
quello della ground truth sullo stesso segnale, installare le dipendenze dei
grafici ed eseguire:

```powershell
python -m pip install -r requirements-plotting.txt
python src/eda_benchmark/evaluation/plot_bland_altman.py
```

Lo script legge le valutazioni gia' presenti nel database senza modificarle e
salva un PNG per configurazione in `results/figures/bland_altman/`. Accetta
`--database`, `--output-directory` e `--evaluation-name` per scegliere dati e
destinazione. Ogni punto rappresenta un segnale: l'asse X e' la media dei due
conteggi, l'asse Y e' `numero_eventi_tool - numero_eventi_gt`. Le linee sono
la differenza media e i limiti di concordanza (media +/- 1,96 deviazioni
standard delle differenze). Un valore positivo indica che il tool rileva piu'
eventi della ground truth. Il diagramma dei conteggi non mostra quali singoli
eventi siano stati abbinati correttamente: per quello servono precision, recall
e F1. I limiti sono descrittivi: prima di interpretarli come limiti di
concordanza generali, controllare se la dispersione delle differenze cresce
con il numero di eventi e considerare che qui sono raggruppati scenari diversi.

Le ampiezze non sono incluse nel diagramma dei conteggi. La prima analisi delle
ampiezze confronta gli output nativi di ciascun tool, dichiarando le rispettive
definizioni e il riferimento teorico EDArt. Un'eventuale armonizzazione delle
ampiezze costituisce una successiva analisi separata.

## Heatmap F1 e PPV per scenario e configurazione

Per confrontare F1 e valore predittivo positivo (PPV, o precisione) dei tool
nei diversi scenari, eseguire:

```powershell
python src/eda_benchmark/evaluation/plot_f1_heatmap.py
```

Lo script rilegge il database a ogni avvio e rileva automaticamente le
configurazioni dei tool e gli scenari registrati. Genera una heatmap per F1 e
una per PPV, entrambe basate sulla media dei valori per segnale. Le celle
riportano il numero di valori definiti; per il PPV, quando non ci sono
rilevazioni positive il valore non è definito e viene escluso dalla media.
Ogni metrica ha un CSV riepilogativo con conteggi, media, mediana e deviazione
standard. Configurazioni e scenari senza valutazioni restano visibili con celle
vuote.

I file vengono salvati in `results/figures/f1_heatmap/`. Per scegliere un
database, una cartella di output o una diversa configurazione di valutazione,
usare `--database`, `--output-directory` e `--evaluation-name`.

`tempo_esecuzione_ms` measures signal-processing work for NeuroKit2
(`eda_clean`, `eda_phasic`, `eda_peaks`) and Ledalab. TTP includes internal
smoothing, peak detection and the amplitude threshold; CDA includes
decomposition, reconstruction of individual SCRs, peak extraction and the
amplitude threshold. Ledalab measures that work inside MATLAB on a signal
already loaded in memory. Results recorded before this timing change still
include MATLAB startup and must be rerun before comparing execution times.

Ledalab CDA stores `analysis.peakTime`, the peak of the reconstructed SCR, and
`analysis.amp`. It does not use the phasic-driver peak for matching. The batch
runner for missing CDA executions is:

```powershell
python src/eda_benchmark/pipelines/ledalab/run_cda_database.py
```

To refresh completed Ledalab times while preserving existing event matches,
run:

```powershell
python src/eda_benchmark/pipelines/run_tool_benchmark.py --tool ledalab --refresh-ledalab-timing
```

The database time is updated only when the new peak positions and amplitudes
match the stored detections.

## Peak evaluation metrics

The current peak tolerance is 0.5 seconds. At the dataset sampling rate of
32 Hz this corresponds to 16 samples, with the boundary included. After the
one-to-one matching, `calculate_peak_detection_metrics` computes:

- true positives: matched peak pairs;
- false positives: unmatched tool detections;
- false negatives: unmatched ground-truth peaks;
- precision, recall and F1 score from those three counts;
- temporal bias, MAE and RMSE in seconds over matched pairs only.

The signed temporal error is always `tool peak - ground-truth peak`, so a
positive bias indicates a late detection. Temporal errors are undefined when
there are no matched pairs and are therefore represented as `None` in Python
and `NULL` in SQLite.

## Signal plots with saved matches

Running `run_database_evaluation.py` as a script now saves additional matching
plots after the database transaction completes. The original signal-generation
plots and `save_signal_plot` are unchanged. Use `--skip-plots` to run only the
database evaluation, or `--plots-directory` to choose another destination.

To draw the existing evaluations without recalculating any matching:

```powershell
python src/eda_benchmark/evaluation/plot_matching.py
```

The default destination is `results/evaluation/event_matching/plots`. Each
`signal_0001`, `signal_0002`, etc. folder contains a PNG for each saved tool
evaluation. The filename includes the tool configuration and evaluation ID so
different algorithms, repetitions and evaluation configurations stay distinct.

Each figure contains the observed EDA and the ground-truth phasic component,
with the stored peak pairs connected on both panels. Blue circles identify
matched ground-truth events, green crosses matched tool detections, orange
triangles false negatives and red crosses false positives. The phasic-panel
labels show the ground-truth event number followed by the tool event number.
Marker heights are sampled from the displayed curve; they are not the native
SCR amplitudes reported by the tools. Ground-truth peak times remain the
theoretical event times, including where overlapping SCRs merge visually.

To plot a single signal or tool configuration:

```powershell
python src/eda_benchmark/evaluation/plot_matching.py --signal-id 1
python src/eda_benchmark/evaluation/plot_matching.py --signal-id 1 --tool-config-id 3
```

`--database`, `--output-directory` and `--evaluation-name` allow plotting another
saved evaluation, such as the separate 0.7-second comparison database.
