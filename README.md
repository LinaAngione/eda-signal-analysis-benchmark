# EDA Signal Analysis Benchmark

Bachelor's thesis project focused on comparing tools and
pipelines for electrodermal activity (EDA) signal processing and feature
extraction.

## Database in inglese (26 ottobre 2026)

Tabelle, colonne, viste, indici e trigger usano nomi inglesi. I database operativi
sono ora `data/generated/<dataset>/eda_dataset_en.sqlite3`; il default resta
il dataset `prototype`. Gli originali `eda_dataset.sqlite3` e tutti i file dei
segnali e degli output esistenti sono conservati senza modifiche.

Per i comandi con `--database`, selezionare la copia `_en.sqlite3`. La
[documentazione dello schema](docs/database_english_schema.md) contiene la
corrispondenza completa dei nomi, la procedura di migrazione e le verifiche.
Il vecchio database `single_signal` usa uno schema precedente ed è conservato
come archivio, separato dai cinque dataset del benchmark migrati.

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
- `src/eda_benchmark/evaluation/tool_evaluation/`: esportazione delle viste in Excel
  (`export_evaluations_excel.py`), report Excel (`generate_excel_reports.py`),
  heatmap (`plot_f1_heatmap.py`) e diagrammi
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
- `outputs/tool_outputs/prototype/`: output delle analisi dei tool sul dataset originale,
  con risultati JSON/CSV, prove singole e log di esecuzione. E' la destinazione
  predefinita delle pipeline; `--output-root` permette di usare una cartella
  diversa, come `outputs/tool_outputs/prova_0_7s/` per la prova separata a 0,7 s.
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

## Current benchmark scope

Per preparare un nuovo dataset, installare le dipendenze ed eseguire dalla
cartella del progetto:

```powershell
python -m pip install -r requirements-dataset.txt
python src/eda_benchmark/data_management/dataset/init_database.py
python src/eda_benchmark/data_management/dataset/insert_scenario.py
python src/eda_benchmark/data_management/dataset/generate_and_store_signal.py
python src/eda_benchmark/data_management/dataset/validate_dataset.py
```

Il database operativo conserva il percorso
`data/generated/prototype/eda_dataset_en.sqlite3`; la riorganizzazione riguarda
le cartelle del codice.

Ogni nuova generazione riceve un seed casuale a 32 bit, salvato nella colonna
`generation.seed` prima di produrre il segnale. I seed sono univoci all'interno
del database. Un nuovo database riceve nuove estrazioni; rilanciando i comandi
sullo stesso database, le generazioni gia' registrate conservano i propri seed.
Con lo stesso seed, gli stessi parametri e lo stesso ambiente del generatore
si possono ricostruire gli stessi vettori. La modifica non cambia i seed o i
segnali dei database precedenti, che usavano la formula basata su scenario e indice.
Sono valide anche realizzazioni senza SCR: EDArt produce fasica e rumore nulli
e lo SNR effettivo resta non definito (`NULL`), anche se era impostato un target.

Alla fine, `generate_and_store_signal.py` crea o aggiorna `Ground_Truth_SCR.xlsx`
nella cartella del database, accanto a `signals/` e `plots/`. Contiene tutti gli
eventi SCR delle generazioni completate (onset, picco e ampiezza, con tempi in
campioni e secondi), i metadati dei segnali e la legenda delle conversioni.
Il riepilogo include anche i segnali senza SCR e viene aggiornato anche quando
non ci sono nuove generazioni o viene usato `--generation-id`.
I tempi in secondi sono valori calcolati all'esportazione. Il file precedente
viene sostituito solo dopo un salvataggio riuscito; se è aperto in Excel,
chiuderlo prima di rilanciare lo script.

### Modificare le quantita' del dataset

In `src/eda_benchmark/data_management/dataset/insert_scenario.py`,
`COMMON["planned_signal_count"]` imposta la quantita' predefinita per scenario.
Per esempio, `20` con i dieci scenari iniziali produce 200 segnali. Per una
quantita' diversa in uno scenario, aggiungere `planned_signal_count=15`
alla sua chiamata `_scenario(...)`. Gli scenari possono essere aggiunti o
rimossi dalla lista `SCENARIOS`, usando codici univoci e conteggi positivi.
Il generatore e il validatore ricavano automaticamente il totale previsto
dalle configurazioni salvate; non ci sono limiti fissi di 10 scenari o 100 segnali.

Le impostazioni gia' salvate non vengono aggiornate da `insert_scenario.py`.
Per applicare modifiche, scegliere un database in una nuova cartella e passare
lo stesso percorso a tutti gli script. Esempio, dalla cartella del progetto:

```powershell
$nuovoDb = "data/generated/prova2/eda_dataset_en.sqlite3"
python src/eda_benchmark/data_management/dataset/init_database.py --database $nuovoDb
python src/eda_benchmark/data_management/dataset/insert_scenario.py --database $nuovoDb
python src/eda_benchmark/data_management/dataset/generate_and_store_signal.py --database $nuovoDb
python src/eda_benchmark/data_management/dataset/validate_dataset.py --database $nuovoDb
```

Il dataset precedente rimane nella sua cartella. Per tool e analisi indicare
lo stesso `--database`: le cartelle predefinite seguono automaticamente il
nome della cartella del database. I tool salvano in
`outputs/tool_outputs/<dataset>/`, il matching in `outputs/matching/<dataset>/`,
i report in `outputs/reports/<dataset>/` e i grafici autonomi in
`results/figures/<dataset>/`. Un percorso esplicito con `--output-root`,
`--output-directory` o `--output` resta rispettato. Il validatore mantiene
i controlli della prima sperimentazione sui vettori di 3840 campioni; le
configurazioni dei tool rimangono a 32 Hz.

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

The current 0.7-second evaluation configuration can be registered and applied to all
completed tool executions with:

```powershell
python src/eda_benchmark/evaluation/matching_evaluation/run_matching_evaluation.py
```

Le due viste del database possono essere esportate in un unico Excel con:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/export_evaluations_excel.py
```

L'esportatore sostituisce il precedente CSV. `Viste_database.xlsx` contiene
esattamente due schede, `event_comparison_view` e `evaluation_metrics_view`,
con tutte le colonne e tutte le valutazioni presenti nel database. Le formule
e le unita' sono documentate nella nota della prima intestazione di ogni scheda.
Accetta `--database` e `--output`; protegge il file SQLite e richiede
`--overwrite` per sostituire un Excel gia' presente.

Per esportare i tempi di esecuzione gia' registrati dai tool:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/export_execution_times_excel.py --database data/generated/prova_0_7s/eda_dataset_en.sqlite3
```

Il file viene salvato in
`outputs/reports/<dataset>/execution_times/Tempi_esecuzione.xlsx`.
`Esecuzioni` contiene una riga per esecuzione con identificativo, segnale,
scenario, tool, algoritmo, frequenza di campionamento, tempo in millisecondi
e date di inizio e fine; non richiede il matching. `Riepilogo` mostra numero di esecuzioni, numero di tempi validi,
media, mediana, minimo, massimo e deviazione standard campionaria dei soli
tempi finiti delle esecuzioni completate. Le ripetizioni restano distinte.
I gruppi sono separati per configurazione e `timing_scope` letto dal JSON
collegato: se non disponibile, l'ambito non viene dedotto e i tempi possono
non essere confrontabili. I tempi assenti restano celle vuote, gli zeri
sono inclusi. Accetta `--output` e `--overwrite`; senza `--database` usa
il prototipo. L'esportazione non avvia nuove esecuzioni dei tool.

Per generare automaticamente tutti i report della prova a 0,7 s, dal terminale
PowerShell nella cartella del progetto:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/generate_excel_reports.py --database data/generated/prova_0_7s/eda_dataset_en.sqlite3
```

Lo script crea sette file in `outputs/reports/prova_0_7s/`: `Heatmap_EDA.xlsx`,
`Tabelle_Bland_Altman.xlsx`, `Bland_Altman_Tempi.xlsx`,
`Bland_Altman_Ampiezze.xlsx`, `Tabelle_picchi_ampiezze.xlsx`,
`Riepilogo_confronto_tool.xlsx` e `Viste_database.xlsx`. I PNG e i CSV delle
heatmap vengono salvati in `results/figures/<dataset>/f1_heatmap/`; i PNG
Bland-Altman in `results/figures/<dataset>/bland_altman/`, come negli script
autonomi. I PNG sono incorporati negli Excel, senza copie nella cartella dei report.
Il database e i report precedenti sono conservati. Usando il database
`prototype` i nuovi report vanno invece in `outputs/reports/prototype/`.

Sono riusate le metriche delle viste SQL e le statistiche delle heatmap.
La valutazione salvata viene selezionata automaticamente quando e' unica;
se ce ne sono piu' di una, specificare `--evaluation-name`. Questa selezione
riguarda i report; l'export delle due viste resta completo. Accetta anche
`--output-directory` e `--overwrite`. I Bland-Altman richiedono almeno due
segnali per tool/scenario per i conteggi e due coppie valide per tempi/ampiezze,
come gli script originali. Ogni report include `Legenda formule`; l'export
delle viste conserva soltanto le due schede richieste.

`Tabelle_picchi_ampiezze.xlsx` segue il modello del prototipo: una riga per
segnale e, sotto ogni metrica, colonne separate per Ledalab TTP, Ledalab CDA e
NeuroKit2. Le tre schede mostrano rilevamento (F1, precisione, recall), errori
temporali (MAE, RMSE, bias in secondi) ed errori di ampiezza (MAE, RMSE, bias
in µS). La riga `Media` calcola la media dei valori definiti per segnale/tool,
con uguale peso per segnale; celle vuote e combinazioni non valutate sono
escluse, mentre gli zeri validi sono inclusi. La scheda `Dati` conserva le
metriche SQL, gli scenari e i conteggi originali. Eventuali configurazioni
multiple dello stesso tool hanno colonne distinte.

Per aggiornare soltanto queste tabelle, senza rigenerare gli altri report:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/generate_excel_reports.py --database data/generated/prova_0_7s/eda_dataset_en.sqlite3 --tables-only --overwrite
```

## Bland-Altman dei conteggi SCR

Per confrontare il numero di eventi SCR rilevati da ogni configurazione con
quello della ground truth sullo stesso segnale, installare le dipendenze dei
grafici ed eseguire:

```powershell
python -m pip install -r requirements-plotting.txt
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --measure counts
```

Lo script legge le valutazioni gia' presenti nel database senza modificarle e
salva tre PNG complessivi e 30 PNG separati per tool e scenario (10 segnali
per gruppo) in `results/figures/<dataset>/bland_altman/`. Accetta
`--database`, `--output-directory` e `--evaluation-name` per scegliere dati e
destinazione. Ogni punto rappresenta un segnale: l'asse X e' la media dei due
conteggi, l'asse Y e' `detected_event_count - ground_truth_event_count`. Le linee sono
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
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --measure times
python src/eda_benchmark/evaluation/tool_evaluation/plot_bland_altman.py --measure amplitudes
```

Ogni punto rappresenta un match, senza medie per segnale. Per i tempi si usa
`peak_sample / sampling_rate_hz`, in secondi dall'inizio del segnale.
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
`event_comparison_view`. Il database e il matching restano in sola lettura.
Senza `--measure` si generano conteggi, tempi e ampiezze; `both` seleziona
conteggi e tempi. I grafici dei conteggi mantengono un punto per segnale.

## Heatmap F1 per scenario e configurazione

Per confrontare F1 dei tool
nei diversi scenari, eseguire:

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/plot_f1_heatmap.py
```

Lo script rilegge il database a ogni avvio e rileva automaticamente le
configurazioni dei tool e gli scenari registrati. Genera solo la heatmap F1,
basata sulla media dei valori per segnale. Le celle riportano il numero di
valori definiti. Il CSV riepilogativo contiene conteggi, media, mediana e
deviazione standard. Configurazioni e scenari senza valutazioni restano
visibili con celle vuote. Anche il report `Heatmap_EDA.xlsx` include solo F1
e la legenda delle formule.

I file vengono salvati in `results/figures/<dataset>/f1_heatmap/`. Per scegliere un
database, una cartella di output o una diversa configurazione di valutazione,
usare `--database`, `--output-directory` e `--evaluation-name`.

`execution_time_ms` measures signal-processing work for NeuroKit2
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

- `event_comparison_view`: errori di picco in campioni e secondi, errore
  di ampiezza in microsiemens e relativo errore assoluto, per ogni coppia.
- `evaluation_metrics_view`: TP, FP, FN, precisione, recall (`recall`),
  F1 e MAE, RMSE, bias del tempo del picco e dell'ampiezza, per valutazione.

Il bias del tempo del picco e' la media di
`(picco_tool - picco_ground_truth) / sampling_rate_hz`, in secondi:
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

La destinazione predefinita e' `outputs/matching/<nome_dataset>/`; per il
prototipo viene riusata la sottocartella `outputs/matching/prototype/plots/`
se gia' presente. Senza `--evaluation-name`, lo script dei soli grafici
seleziona l'unica valutazione salvata nel database; se ce ne sono piu' di una
serve indicare il nome. Each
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
`results/figures/<dataset>/distribuzioni_ground_truth` tre figure PNG/SVG: istogrammi
complessivi, boxplot per scenario con tutti i dati e istogrammi per scenario
con classi e scale comuni. Include i CSV dei singoli segnali, degli eventi e
delle statistiche, oltre alle definizioni e alle formule nel README di output.
Il conteggio usa una osservazione per segnale, mentre le ampiezze usano una
osservazione per SCR teorica. Non applica i tool né ricalcola il matching.
Le opzioni `--database` e `--output-directory` selezionano origine e destinazione.

## Violin delle metriche dei tool

```powershell
python src/eda_benchmark/evaluation/tool_evaluation/plot_violin.py
python src/eda_benchmark/evaluation/tool_evaluation/plot_violin.py --database data/generated/230_segnali_seed_casuali/eda_dataset_en.sqlite3
```

Salva `violin_metriche.png` in `results/figures/<dataset>/violin`:
F1, precisione, recall e MAE di ampiezza, una misura per segnale e configurazione,
su tutti gli scenari. Legge le metriche SQL in sola lettura, esclude i valori
non definiti e indica mediana, quartili e numerosita'. Il MAE riguarda solo
le coppie abbinate e usa le ampiezze native dei tool. Senza opzioni usa il
prototipo; `--output-directory` cambia destinazione e `--evaluation-name`
seleziona il matching quando ne esiste piu' di uno.
