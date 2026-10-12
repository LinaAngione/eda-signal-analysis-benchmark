# EDA Signal Analysis Benchmark

Bachelor's thesis project focused on comparing tools and
pipelines for electrodermal activity (EDA) signal processing and feature
extraction.

## Project structure

- `src/eda_benchmark/`: codice del progetto. Gli script di `data_management/`
  sono organizzati per funzione e lavorano sullo stesso file SQLite:
  - `data_management/dataset/`: `init_database.py`, `insert_scenario.py`,
    `edart_extended.py`, `generate_and_store_signal.py` e `validate_dataset.py`
    preparano gli scenari, i segnali sintetici e la ground truth.
  - `data_management/benchmark/`: `init_tool_database.py`,
    `insert_tool_configurations.py`, `insert_matching_configuration.py` e
    `validate_tool_database.py` gestiscono lo schema e le configurazioni del
    confronto tra tool.
- `src/eda_benchmark/evaluation/matching_evaluation/`: algoritmo e tipi del
  matching (`LiuHaralick_event_matching.py`, `event_matching_common.py`),
  applicazione al database (`run_matching_evaluation.py`) e grafici degli
  abbinamenti (`plot_matching.py`).
- `src/eda_benchmark/evaluation/tool_evaluation/`: esportazione CSV
  (`export_evaluations_csv.py`), heatmap (`plot_f1_heatmap.py`) e diagrammi
  Bland-Altman (`plot_bland_altman.py`) dei risultati del confronto tra tool.
- `src/eda_benchmark/pipelines/common_tool/`: caricamento dei segnali e salvataggio
  degli output condivisi (`common_tool.py`), insieme all'avvio del benchmark
  generale (`run_tool_benchmark.py`).
- `src/eda_benchmark/data_management/function_db/function_db.py`: punto di accesso condiviso al
  database per generazione, configurazioni, esecuzioni, valutazioni e grafici.
  Ogni operazione gestisce apertura, transazione e chiusura della connessione.
  Il modulo e la sua documentazione sono raccolti nella cartella `function_db/`.
  Parametri, risultati ed esempi sono nella
  [documentazione dell'API Python](src/eda_benchmark/data_management/function_db/API.md).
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

Le query e i salvataggi SQLite sono in `data_management/function_db/function_db.py`. Gli altri
script chiamano funzioni dedicate, come `load_signal_metadata`,
`load_configurations`, `complete_execution`, `load_evaluations` e
`load_saved_matchings`. I dati restituiti sono gia' in memoria e la connessione
e' chiusa prima dell'analisi con NeuroKit2/MATLAB o del disegno dei grafici.
Le operazioni collegate vengono salvate nella stessa transazione; il matching
mantiene atomico il ricalcolo di tutte le valutazioni. Il calcolo delle coppie
rimane nel valutatore e viene passato alla funzione DB.
`open_database` garantisce commit/rollback e chiusura anche in caso di errore;
gli inizializzatori dello schema usano questo contesto, conservando nei propri
file le definizioni delle tabelle e delle viste. I vettori NPZ e le immagini
rimangono gestiti dagli script del dataset e delle pipeline.

## Dataset numerati e scenari Excel

Le impostazioni modificabili sono in `config/Scenari.xlsx`, foglio `Scenari`.
Ogni riga definisce uno scenario. Il foglio `Guida` descrive le colonne e le
unità. Per aggiungere uno scenario inserire una riga completa, per rimuoverlo
eliminare la riga. Rumore e artefatti disabilitati si indicano con celle vuote.
Non modificare le intestazioni e non inserire formule nelle impostazioni.

Se necessario, installare le dipendenze Excel e dei grafici nell'ambiente Python del progetto:

```powershell
python -m pip install -r requirements-dataset.txt
python -m pip install -r requirements-plotting.txt
```

Dopo aver modificato e salvato l'Excel, eseguire dalla cartella del progetto:

```powershell
python src/eda_benchmark/data_management/dataset/generate_and_store_signal.py
```

Il comando crea `data/generated/dataset1`, poi `dataset2`, ecc. quando i valori
differiscono da quelli dell'ultima versione. Colorazione, larghezza delle
colonne e ordine delle righe non creano una versione. Se l'ultima versione
con le stesse impostazioni è completa, il comando non rigenera i segnali.
Una generazione interrotta può essere ripresa con lo stesso Excel. I file già
completati sono conservati. Il file `.generation.lock` impedisce due
generazioni contemporanee dello stesso dataset: dopo un arresto forzato,
verificare che non ci siano processi attivi prima di rimuovere un eventuale
blocco rimasto.

Ogni dataset contiene `scenari.xlsx` (copia delle impostazioni utilizzate),
`dataset.json` (parametri, seed, data e stato), `eda_dataset.sqlite3`,
`signals/` e `plots/`. Non modificare le copie degli scenari nelle versioni
precedenti. I seed sono deterministici e registrati nel database. La
generazione prepara anche le configurazioni dei tool e del matching.

Gli output sono separati attraverso lo stesso numero:

| Contenuto | Destinazione |
|---|---|
| Segnali, grafici del segnale e database | `data/generated/datasetN/` |
| Riepilogo Excel della GT | `outputs/datasetN/Ground_Truth_SCR.xlsx` |
| Output dei tool | `results/datasetN/tool_outputs/` |
| Grafici del matching | `results/datasetN/evaluation/event_matching/plots/` |
| Heatmap, Bland–Altman e distribuzioni della GT | `results/datasetN/figures/` |
| Metriche esportate | `outputs/datasetN/export-valutazioni/valutazioni.csv` |

Per selezionare una versione negli script usare sempre `--dataset N`. Esempio
per il dataset 1, nell'ordine:

```powershell
python src/eda_benchmark/data_management/dataset/validate_dataset.py --dataset 1
python src/eda_benchmark/pipelines/common_tool/run_tool_benchmark.py --dataset 1
python src/eda_benchmark/evaluation/matching_evaluation/run_matching_evaluation.py --dataset 1
python src/eda_benchmark/evaluation/tool_evaluation/export_evaluations_csv.py --dataset 1
python src/eda_benchmark/evaluation/tool_evaluation/plot_f1_heatmap.py --dataset 1
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --dataset 1
python src/eda_benchmark/data_management/dataset/plot_dataset_distributions.py --dataset 1
```

È possibile selezionare un solo tool con `--tool neurokit2` o `--tool ledalab`.
L'export GT è automatico dopo la generazione. Per ricrearlo separatamente:

```powershell
python src/eda_benchmark/data_management/dataset/export_ground_truth.py --dataset 1
```

Per leggere un Excel diverso usare `generate_and_store_signal.py --scenarios
percorso.xlsx`. `insert_scenario.py` senza opzioni prepara soltanto la nuova
versione leggendo lo stesso Excel. Per riprendere esplicitamente una versione
incompleta usare `generate_and_store_signal.py --dataset N`.

Durata, numero di scenari e numero di segnali possono variare. Sono supportate
frequenze diverse fra scenari: le configurazioni dei tool sono registrate per
frequenza e ciascun segnale viene associato a quella corrispondente. Con il
filtro NeuroKit2 attuale a 3 Hz la frequenza deve essere maggiore di 6 Hz.

I dati della prima sperimentazione restano in
`data/generated/prototype/eda_dataset.sqlite3`, con i precedenti risultati.
Gli script di analisi/esecuzione senza `--dataset` mantengono quel database e
i vecchi percorsi predefiniti. `--database` consente un percorso esplicito ed
è alternativo a `--dataset`. Per un dataset numerato vengono comunque
riconosciute le relative destinazioni. Un percorso di output fornito
esplicitamente con `--output-directory`, `--output-root`, `--plots-directory`
o `--output` sostituisce la destinazione automatica.

The current comparison is limited to Ledalab and NeuroKit2. Tool results are
stored event by event using only SCR peak position and amplitude; onset is kept
out of the comparison for now. The additive SQLite schema and its validation
instructions are documented in
[`src/eda_benchmark/data_management/benchmark/README.md`](src/eda_benchmark/data_management/benchmark/README.md).

After registering the tool configurations, NeuroKit2 and both Ledalab
configurations (TTP and CDA) can be executed on all completed signals and
persisted in SQLite with:

```powershell
python src/eda_benchmark/pipelines/common_tool/run_tool_benchmark.py
```

Per Ledalab, quando sono selezionati piu' segnali, il benchmark usa una sola
sessione MATLAB per configurazione: una per TTP e una per CDA, anziche'
riavviare MATLAB per ogni segnale. Ogni segnale conserva output e tempo di
elaborazione separati. Le esecuzioni gia' completate vengono saltate.
Per eseguire soltanto TTP o soltanto CDA usare `--tool ledalab` insieme a
`--ledalab-algorithm TTP` o `--ledalab-algorithm CDA`.
Il benchmark restituisce soltanto il numero di esecuzioni fallite e lo stampa
alla fine; se il numero e' maggiore di zero, il comando termina con errore.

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
[`src/eda_benchmark/evaluation/matching_evaluation/LiuHaralick_event_matching.py`](src/eda_benchmark/evaluation/matching_evaluation/LiuHaralick_event_matching.py).
Its direct dependency is pinned in `requirements-evaluation.txt`, and its
behavior is checked by `tests/evaluation/test_event_matching.py`.
The alternative NetworkX implementation and its comparison tests were archived
on 11 October 2026 in
[`../archivio/2026-10-11-pulizia/matching-networkx/`](../archivio/2026-10-11-pulizia/matching-networkx/README.md).
The reference is G. Liu and R. M. Haralick, *Optimal matching problem in
detection and recognition performance evaluation*, Pattern Recognition 35(10),
2125-2139, 2002, DOI: https://doi.org/10.1016/S0031-3203(01)00204-7.

The 0.5-second evaluation configuration can be registered and applied to all
completed tool executions with:

```powershell
python src/eda_benchmark/evaluation/matching_evaluation/run_matching_evaluation.py
```

The per-signal evaluation metrics can then be exported to CSV with:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/export_evaluations_csv.py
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
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --measure counts --output-directory results/figures/bland_altman/conteggi
```

Lo script legge le valutazioni gia' presenti nel database senza modificarle e
salva tre PNG complessivi e 30 PNG separati per tool e scenario (10 segnali
per gruppo) in `results/figures/bland_altman/conteggi/`. Accetta
`--database`, `--output-directory` e `--evaluation-name` per scegliere dati e
destinazione. Ogni punto rappresenta un segnale: l'asse X e' la media dei due
conteggi, l'asse Y e' `numero_eventi_tool - numero_eventi_gt`. Le linee sono
la differenza media e i limiti di concordanza (media +/- 1,96 deviazioni
standard delle differenze). Un valore positivo indica che il tool rileva piu'
eventi della ground truth. Il diagramma dei conteggi non mostra quali singoli
eventi siano stati abbinati correttamente: per quello servono precision, recall
e F1. I limiti sono descrittivi: prima di interpretarli come limiti di
concordanza generali, controllare se la dispersione delle differenze cresce
con il numero di eventi. Nei grafici complessivi sono raggruppati scenari diversi;
nei grafici per scenario bias e limiti sono ricalcolati sui soli segnali di quel
gruppo. La deviazione standard usa il divisore N (`ddof=0`); gli assi hanno scale
comuni ai tool dello stesso scenario. I conteggi includono anche gli eventi non
abbinati. Da Python, `create_bland_altman_plots(..., by_scenario=True)` genera
soltanto i grafici per scenario; il valore predefinito mantiene quelli complessivi.

Le ampiezze non sono incluse nel diagramma dei conteggi. La prima analisi delle
ampiezze confronta gli output nativi di ciascun tool, dichiarando le rispettive
definizioni e il riferimento teorico EDArt. Un'eventuale armonizzazione delle
ampiezze costituisce una successiva analisi separata.

## Bland-Altman dei singoli match, per scenario

Per confrontare i tempi dei picchi o le ampiezze native di ogni coppia SCR
abbinata, separando configurazione tool e scenario:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --measure times --output-directory results/figures/bland_altman/tempi
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --measure amplitudes --output-directory results/figures/bland_altman/ampiezza
```

Ogni punto rappresenta un match, senza medie per segnale. Per i tempi si usa
`peak_sample / frequenza_campionamento_hz`, in secondi dall'inizio del segnale.
Per le ampiezze si usano i valori nativi GT e tool in microsiemens. L'asse X
rimane la media dei due valori della singola coppia; l'asse Y e' tool meno GT.
Le coppie con ampiezze mancanti/non finite sono escluse dal solo confronto
delle ampiezze. Servono almeno due match validi per ciascun gruppo presente.
Uno scenario senza match non produce un grafico.

Si salva un PNG per combinazione tool/scenario: nel dataset corrente sono
30 grafici dei tempi e 30 delle ampiezze. I nomi includono `tool_<id>` e
`scenario_<id>`, con prefissi `bland_altman_tempi_scr_valutazione_` e
`bland_altman_ampiezze_scr_valutazione_`. Per uno stesso scenario le scale
sono uguali fra i tool. La linea dello zero e' evidenziata.

Bias e limiti `bias +/- 1,96 * DS` sono calcolati sulle differenze dei singoli
match di quel tool/scenario, con divisore N. Ogni match ha peso 1: i segnali
con piu' match contribuiscono piu' punti. I limiti sono descrittivi, poiche'
match dello stesso segnale possono essere correlati; non costituiscono una
correzione per osservazioni ripetute. Si includono solo le coppie salvate
entro la tolleranza scelta, senza falsi positivi/falsi negativi. Le ampiezze
mantengono le proprie definizioni native, senza armonizzazione.

I dati provengono da `load_matched_event_pairs()` e dalla vista canonica
`vista_confronto_eventi`. Il database e il matching restano in sola lettura.
Senza `--measure` si generano conteggi, tempi e ampiezze; `both` seleziona
conteggi e tempi. I grafici dei conteggi mantengono un punto per segnale.

## Heatmap F1 e PPV per scenario e configurazione

Per confrontare F1 e valore predittivo positivo (PPV, o precisione) dei tool
nei diversi scenari, eseguire:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/plot_f1_heatmap.py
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
`analysis.amp`. It does not use the phasic-driver peak for matching. Both TTP
and CDA batches are managed by the general benchmark. For missing TTP
executions only, run:

```powershell
python src/eda_benchmark/pipelines/common_tool/run_tool_benchmark.py --tool ledalab --ledalab-algorithm TTP
```

Use `--ledalab-algorithm CDA` for CDA, or omit that option for both.
The previous CDA-only script and MATLAB batch helper are preserved in
[`../archivio/2026-10-11-pulizia/ledalab-cda-batch/`](../archivio/2026-10-11-pulizia/ledalab-cda-batch/README.md).

To refresh completed Ledalab times while preserving existing event matches,
run:

```powershell
python src/eda_benchmark/pipelines/common_tool/run_tool_benchmark.py --tool ledalab --refresh-ledalab-timing
```

The database time is updated only when the new peak positions and amplitudes
match the stored detections.

## Metriche di valutazione

La tolleranza del matching e' 0,5 secondi: a 32 Hz corrisponde a 16 campioni,
con il limite incluso. Python calcola gli abbinamenti; le metriche sono
calcolate soltanto dalle viste definite in `init_tool_database.py`:

- `vista_confronto_eventi`: errori di picco in campioni e secondi, errore
  di ampiezza in microsiemens e relativo errore assoluto, per ogni coppia.
- `vista_metriche_valutazione`: TP, FP, FN, precisione, recall (`richiamo`),
  F1 e MAE, RMSE, bias del tempo del picco e dell'ampiezza, per valutazione.

Il bias del tempo del picco e' la media di
`(picco_tool - picco_ground_truth) / frequenza_campionamento_hz`, in secondi:
un valore positivo indica ritardo, un valore negativo anticipo. Il bias
dell'ampiezza e' la media di `ampiezza_tool - ampiezza_ground_truth`, in
microsiemens. MAE, RMSE e bias usano soltanto le coppie abbinate; senza coppie
valgono `NULL`. Precisione, recall e F1 valgono `NULL` quando il rispettivo
denominatore e' zero. Le letture Python convertono `NULL` in `None`.

CSV e grafici leggono queste viste. Il risultato Python del matching conserva
gli abbinamenti, gli eventi non abbinati e i rispettivi conteggi.

## Signal plots with saved matches

Running `run_matching_evaluation.py` as a script now saves additional matching
plots after the database transaction completes. The original signal-generation
plots and `save_signal_plot` are unchanged. Use `--skip-plots` to run only the
database evaluation, or `--plots-directory` to choose another destination.

To draw the existing evaluations without recalculating any matching:

```powershell
python src/eda_benchmark/evaluation/matching_evaluation/plot_matching.py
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
python src/eda_benchmark/evaluation/matching_evaluation/plot_matching.py --signal-id 1
python src/eda_benchmark/evaluation/matching_evaluation/plot_matching.py --signal-id 1 --tool-config-id 3
```

`--database`, `--output-directory` and `--evaluation-name` allow plotting another
saved evaluation, such as the separate 0.7-second comparison database.

## Distribuzioni delle caratteristiche del dataset

Per rappresentare la ground truth dei segnali generati:

```powershell
python src/eda_benchmark/data_management/dataset/plot_dataset_distributions.py
```

Lo script legge il database in sola lettura e salva in
`results/figures/distribuzioni_ground_truth` tre figure PNG/SVG: istogrammi
complessivi, boxplot per scenario con tutti i dati e istogrammi per scenario
con classi e scale comuni. Include i CSV dei singoli segnali, degli eventi e
delle statistiche, oltre alle definizioni e alle formule nel README di output.
Il conteggio usa una osservazione per segnale, mentre le ampiezze usano una
osservazione per SCR teorica. Non applica i tool né ricalcola il matching.
Le opzioni `--database` e `--output-directory` selezionano origine e destinazione.
