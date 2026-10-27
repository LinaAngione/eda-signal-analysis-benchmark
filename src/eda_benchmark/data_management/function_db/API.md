# API Python del database

Questa pagina descrive le funzioni pubbliche di [`function_db.py`](function_db.py).
Gli script le importano e le chiamano direttamente. Parametri e risultati sono
oggetti Python: percorsi `Path`, liste, tuple e dataclass.

## Convenzioni comuni

- `database_path: Path`: percorso del database SQLite. È un parametro obbligatorio
  nelle funzioni che accedono al database. Si può passare `DEFAULT_DATABASE_PATH`,
  che identifica `data/generated/prototype/eda_dataset_en.sqlite3` nel progetto.
- Gli identificativi sono quelli salvati nelle rispettive tabelle; i campioni
  del segnale sono indicizzati da zero.
- Frequenze in Hz, tempi dei picchi e tolleranze in secondi, tempi di elaborazione
  in millisecondi, ampiezze in microsiemens (`uS`), SNR in decibel.
- `None` rappresenta un valore assente o una metrica non definita, secondo il
  significato del campo. Una funzione con ritorno `None` termina senza restituire
  un risultato; un errore viene comunicato tramite un'eccezione.
- Le letture materializzano i risultati in memoria e chiudono la connessione.
  Le scritture collegate sono confermate nella stessa transazione. Un errore
  nella transazione annulla le sue scritture e la connessione viene chiusa.
- Le connessioni abilitano le chiavi esterne. Gli errori SQLite, per esempio
  `sqlite3.OperationalError` o `sqlite3.IntegrityError`, vengono propagati al
  chiamante. Le sezioni seguenti riportano anche gli errori specifici delle funzioni.
- Il controllo dell'esistenza del database e' centralizzato in `open_database`:
  un file assente genera `FileNotFoundError`. La creazione richiede `create=True`,
  usato dall'inizializzatore del dataset.
- Gli esempi assumono che `src` sia accessibile agli import Python, come già
  avviene negli script del progetto.

## Tipi restituiti e formati degli eventi

| Tipo | Contenuto |
| --- | --- |
| `GroundTruthEvent` | Tupla `(event_number, peak_sample_gt, amplitude_gt_us)`. |
| `Detection` | Tupla `(event_number, peak_sample, peak_time_s, amplitude_us)`. |
| Evento per `save_generated_signal` | Tupla `(event_number, driver_sample, onset_sample_gt, peak_sample_gt, amplitude_gt_us)`. |
| `DatabaseRow` | Riga `sqlite3.Row`, leggibile per nome del campo o per posizione. `dict(row)` la converte in un dizionario. |
| `ToolConfiguration` | Dataclass immutabile con configurazione e parametri di un tool. |
| `GenerationParameters` | Dataclass immutabile con scenario, seed e parametri di una generazione. |
| `PeakEvent` | Dataclass immutabile `(event_id, event_number, peak_sample)`. |
| `SavedMatching` | Dataclass immutabile con valutazione, eventi e coppie già salvate. |

`ToolConfiguration` contiene:

```text
tool_configuration_id, tool_code, tool_name, configuration_name,
tool_version, algorithm, sampling_rate_hz, parameters
```

`parameters` è un dizionario ottenuto dal JSON registrato nel database.

`GenerationParameters` contiene:

```text
generation_id, scenario_code, seed, duration_s, fs,
lambda_scr_s, lambda_art_s, target_snr_db
```

`lambda_art_s` e `target_snr_db` possono essere `None`.

`SavedMatching` contiene:

```text
evaluation_id, signal_id, tool_configuration_id, tool_code,
tool_name, algorithm, repetition, tolerance_seconds,
ground_truth, detections, pairs
```

`ground_truth` e `detections` sono tuple di `PeakEvent`. Ogni elemento di `pairs`
è `(ground_truth_event_id, detected_event_id)`: sono identificativi del database, non posizioni
nelle liste e non numeri progressivi degli eventi.

## Lettura dei segnali e delle configurazioni

### `load_signal_ids(database_path, signal_id)`

- **Descrizione:** restituisce gli identificativi dei segnali con generazione
  `COMPLETED`.
- **Parametri:** `database_path: Path`; `signal_id: int | None`. Passare `None`
  per leggere tutti i segnali completati.
- **Valore restituito:** `list[int]`, ordinata per ID quando si richiedono tutti
  i segnali; per un singolo segnale restituisce `[signal_id]`.
- **Errori:** `RuntimeError` se non trova segnali completati con il filtro richiesto.

```python
signal_ids = load_signal_ids(DEFAULT_DATABASE_PATH, None)
```

### `load_signal_metadata(database_path, signal_id)`

- **Descrizione:** legge metadati ed eventi ground truth di un segnale.
- **Parametri:** `database_path: Path`; `signal_id: int`.
- **Valore restituito:** `(signal_row, ground_truth_rows)`. `signal_row` è
  `(scenario_code, sampling_rate_hz, sample_count, file_path,
  generation_id)` oppure `None` se il segnale non esiste o la generazione non è
  completata. `ground_truth_rows` è una lista di `GroundTruthEvent`, ordinata per
  numero evento.
- **Effetti:** sola lettura. Non carica i vettori NPZ; per ottenere anche i
  vettori si usa `pipelines.common_tool.common_tool.load_signal`.

```python
metadata, ground_truth = load_signal_metadata(DEFAULT_DATABASE_PATH, 1)
if metadata is not None:
    scenario, fs, samples, npz_path, generation_id = metadata
```

### `load_dataset_characteristics(database_path)`

- **Descrizione:** legge in sola lettura, nello stesso snapshot, tutti i segnali
  con generazione `COMPLETED` e i relativi eventi SCR ground truth.
- **Valore restituito:** `(signals, events)`, due liste di `DatabaseRow`.
  `signals` contiene identificativi, scenario, descrizione, durata, frequenza,
  numero di campioni, conteggio salvato nella generazione e `ground_truth_peak_count`
  calcolato contando le righe degli eventi. Include i segnali senza eventi con
  conteggio zero, seed, indice di generazione, parametri SCR/rumore/artefatti,
  SNR misurato e stato. `events` contiene ID, segnale, numero evento, campioni
  del driver, dell'onset e del picco, e ampiezza teorica in microsiemens.
- **Errori:** `ValueError` se il controllo delle chiavi esterne rileva violazioni.
  Se non esistono segnali completati, restituisce due liste vuote.
- **Uso:** riepilogo Excel GT, statistiche descrittive e grafici del dataset, separati dalle metriche
  di valutazione dei tool.

### `load_configurations(database_path, requested_tool_codes)`

- **Descrizione:** legge tutte le configurazioni associate ai tool richiesti.
- **Parametri:** `database_path: Path`; `requested_tool_codes: tuple[str, ...]`,
  per esempio `("LEDALAB", "NEUROKIT2")`.
- **Valore restituito:** `list[ToolConfiguration]`, ordinata per codice tool e
  ID della configurazione. Ledalab può avere configurazioni separate TTP e CDA.
- **Errori:** `RuntimeError` se manca una configurazione per uno dei codici
  richiesti; gli errori di decodifica JSON dei parametri vengono propagati.

```python
configurations = load_configurations(
    DEFAULT_DATABASE_PATH, ("LEDALAB", "NEUROKIT2"),
)
```

### `validate_sampling_rates(database_path, configurations, signal_ids)`

- **Descrizione:** verifica che ciascuna configurazione tool dichiari la stessa
  frequenza di campionamento di ciascun segnale richiesto.
- **Parametri:** `database_path: Path`; `configurations: list[ToolConfiguration]`;
  `signal_ids: list[int]`, contenente ID esistenti.
- **Valore restituito:** `None` se le frequenze coincidono, con tolleranza
  assoluta di `1e-9` Hz.
- **Errori:** `ValueError` in caso di frequenze incoerenti; `KeyError` se una
  configurazione viene confrontata con un ID segnale non trovato.
- **Effetti:** sola lettura; non ricampiona i segnali.

## Generazioni e salvataggio dei segnali

### `create_missing_generations(database_path)`

- **Descrizione:** crea le righe di generazione mancanti fino al numero previsto
  per ciascuno scenario. Ogni nuova riga ha stato `IN_PROGRESS` e un seed casuale
  a 32 bit estratto con `secrets.randbits(32)`, non gia' usato nel database.
  Il seed viene salvato prima della generazione: le righe esistenti conservano
  il proprio seed e lo stesso seed con gli stessi parametri riproduce il segnale.
- **Parametri:** `database_path: Path`.
- **Valore restituito:** `list[int]` con gli ID delle sole generazioni create;
  `[]` se tutte le righe previste esistono già.
- **Errori:** `RuntimeError` se non sono presenti configurazioni EDArt.
- **Effetti:** inserisce tutte le righe mancanti in una transazione. Non genera
  vettori, immagini o eventi SCR.

### `pending_generation_ids(database_path)`

- **Descrizione:** legge le generazioni in stato `IN_PROGRESS` che non hanno ancora
  un segnale associato.
- **Parametri:** `database_path: Path`.
- **Valore restituito:** `list[int]` ordinata per ID; `[]` se non ci sono
  generazioni in attesa. Le generazioni `FAILED` non sono incluse.
- **Effetti:** sola lettura.

### `read_generation_parameters(database_path, generation_id)`

- **Descrizione:** legge i parametri necessari per generare un singolo segnale.
- **Parametri:** `database_path: Path`; `generation_id: int`.
- **Valore restituito:** `GenerationParameters`.
- **Errori:** `ValueError` se la generazione non esiste o non è in stato `IN_PROGRESS`.
- **Effetti:** sola lettura.

### `save_generated_signal(database_path, generation_id, expected_samples, npz_path, image_path, events, effective_snr, artifact_count)`

- **Descrizione:** registra metadati del segnale ed eventi GT e completa la
  generazione, aggiornandone SNR e conteggi.
- **Parametri:** `database_path: Path`; `generation_id: int`;
  `expected_samples: int`; `npz_path: str` e `image_path: str`, con i percorsi
  relativi alla cartella del database; `events: list[tuple[int, int, int, int,
  float]]` nel formato indicato sopra; `effective_snr: float | None`;
  `artifact_count: int`.
- **Valore restituito:** `int`, ID del nuovo segnale.
- **Errori:** `RuntimeError` se la generazione non può passare da `IN_PROGRESS` a
  `COMPLETED`; errori SQLite se dati, unicità o relazioni non rispettano lo schema.
- **Effetti:** salvataggio atomico di segnale, eventi e stato della generazione.
  NPZ e PNG devono essere già stati prodotti dallo script del generatore.
  La funzione non scrive né elimina file e non esegue la validazione numerica
  dei vettori o degli eventi effettuata dal generatore.

### `mark_generation_failed(database_path, generation_id, error)`

- **Descrizione:** registra una generazione fallita e il messaggio dell'errore.
- **Parametri:** `database_path: Path`; `generation_id: int`; `error: Exception`.
- **Valore restituito:** `None`.
- **Effetti:** aggiorna soltanto generazioni ancora `IN_PROGRESS`, imposta
  `FAILED` e svuota SNR e conteggi. Se l'ID non esiste o lo stato è diverso,
  l'aggiornamento non modifica righe. Non rimuove file.

## Registrazione delle configurazioni

### `save_scenarios(database_path, scenarios)`

- **Descrizione:** inserisce gli scenari EDArt mancanti e verifica quelli già
  presenti senza sovrascriverli.
- **Parametri:** `database_path: Path`; `scenarios: list[dict[str, Any]]`.
  Ogni dizionario contiene `scenario_code`, `description`,
  `planned_signal_count`, `duration_s`, `sampling_rate_hz`,
  `lambda_scr_s`, `lambda_art_s` e `target_snr_db`.
- **Valore restituito:** `(created, existing_count)`, due interi con i conteggi
  degli scenari creati e già presenti tra quelli richiesti.
- **Errori:** `FileNotFoundError` se il database non esiste; `ValueError` se la
  lista è vuota o uno scenario esistente ha valori diversi; `sqlite3.IntegrityError`
  per violazioni dei vincoli dello schema, inclusi conteggi non positivi.
- **Effetti:** una transazione per tutti gli scenari. Il numero di scenari e il
  totale dei segnali sono variabili; lo script `dataset.insert_scenario`
  prepara gli scenari definiti in `SCENARIOS`. I valori già salvati restano immutabili.

### `save_tool_configurations(database_path, configurations)`

- **Descrizione:** inserisce le configurazioni tool mancanti e verifica quelle
  già registrate.
- **Parametri:** `database_path: Path`;
  `configurations: list[tuple[str, str, tuple[Any, ...]]]`. Ogni elemento è
  `(tool_code, configuration_name, values)`, dove `values` segue l'ordine di
  `TOOL_CONFIGURATION_COLUMNS`:

  ```text
  configuration_name, tool_version, algorithm, sampling_rate_hz,
  peak_field, amplitude_field, parameters_json, environment_json, notes
  ```

  Il nome in `values` deve corrispondere a `configuration_name`. I due campi
  JSON devono essere già serializzati come stringhe; lo script
  `benchmark.insert_tool_configurations` prepara questo formato.
- **Valore restituito:** `(created, existing)`, due interi.
- **Errori:** `FileNotFoundError` se il database non esiste; `RuntimeError` se
  un tool non è registrato; `ValueError` se una configurazione esistente ha
  valori diversi.
- **Effetti:** inserimento atomico dell'intero gruppo di configurazioni.

### `save_evaluation_configuration(database_path, name, tolerance, strategy, notes)`

- **Descrizione:** registra una configurazione di valutazione o verifica che
  quella già presente abbia gli stessi valori.
- **Parametri:** `database_path: Path`; `name: str`; `tolerance: float`, in
  secondi; `strategy: str`; `notes: str`.
- **Valore restituito:** `(configuration_id, created)`, con ID intero e
  booleano `True` per una nuova configurazione, `False` per una già presente.
- **Errori:** `FileNotFoundError` se il database non esiste; `ValueError` se
  il nome identifica una configurazione con valori differenti.
- **Effetti:** inserimento idempotente. La configurazione corrente viene
  preparata da `benchmark.insert_matching_configuration`.

## Ciclo di vita delle esecuzioni dei tool

### `completed_execution_id(database_path, signal_id, configuration_id)`

- **Descrizione:** cerca l'esecuzione completata di un tool su un segnale,
  limitatamente alla ripetizione numero 1.
- **Parametri:** `database_path: Path`; `signal_id: int`;
  `configuration_id: int`, ID della configurazione tool.
- **Valore restituito:** `int | None`: ID dell'esecuzione oppure `None` se non
  esiste una ripetizione 1 completata per quella coppia.
- **Effetti:** sola lettura.

### `begin_execution(database_path, signal_id, configuration_id, output_path)`

- **Descrizione:** crea o riavvia la ripetizione numero 1 dell'esecuzione.
- **Parametri:** `database_path: Path`; `signal_id: int`;
  `configuration_id: int`; `output_path: Path`, percorso dell'output previsto.
- **Valore restituito:** `(execution_id, should_run)`. `should_run` è `False`
  se l'esecuzione è già `COMPLETED`; negli altri casi è `True`.
- **Effetti:** quando deve partire, imposta `IN_PROGRESS`, registra l'inizio e
  il percorso dell'output. Al riavvio elimina le precedenti rilevazioni e
  svuota fine, tempo ed errore. Una già completata viene conservata.
  Non avvia MATLAB o NeuroKit2 e non crea i file di output.

### `complete_execution(database_path, execution_id, elapsed_ms, result_path, detections)`

- **Descrizione:** salva le rilevazioni di un'esecuzione e la completa.
- **Parametri:** `database_path: Path`; `execution_id: int`, ID esistente;
  `elapsed_ms: float`; `result_path: Path`, percorso del risultato già prodotto;
  `detections: list[Detection]`.
- **Valore restituito:** `None`.
- **Errori:** `ValueError` se le rilevazioni non superano `validate_detections`;
  errori SQLite se i dati non rispettano lo schema.
- **Effetti:** sostituisce gli eventi dell'esecuzione, salva tempo e percorso,
  registra la fine, imposta `COMPLETED` e cancella il messaggio d'errore.
  Tutte queste scritture sono nella stessa transazione. Il tempo del picco
  viene conservato in `original_data_json`; non vengono create valutazioni.

### `refresh_completed_timing(database_path, execution_id, started_at, elapsed_ms, result_path, detections)`

- **Descrizione:** aggiorna la misura del tempo di un'esecuzione completata
  quando la nuova analisi produce gli stessi eventi salvati.
- **Parametri:** `database_path: Path`; `execution_id: int`; `started_at: str`,
  data ISO 8601 dell'inizio; `elapsed_ms: float`; `result_path: Path`;
  `detections: list[Detection]`.
- **Valore restituito:** `None`.
- **Errori:** `ValueError` se gli eventi sono invalidi, se il tempo è negativo
  o non finito oppure se numero, campione del picco o ampiezza differiscono
  da quelli salvati. `RuntimeError` se l'esecuzione non è più `COMPLETED`.
- **Effetti:** aggiorna inizio, fine, durata e percorso dell'output; conserva
  eventi, abbinamenti e valutazioni. Il confronto usa l'uguaglianza esatta di
  numero evento, campione e ampiezza, dopo aver validato le rilevazioni.

### `fail_execution(database_path, execution_id, error)`

- **Descrizione:** registra il fallimento di un'esecuzione.
- **Parametri:** `database_path: Path`; `execution_id: int`, ID dell'esecuzione
  avviata; `error: Exception`.
- **Valore restituito:** `None`.
- **Effetti:** elimina le rilevazioni dell'esecuzione, imposta `FAILED`,
  registra fine e messaggio d'errore e svuota il tempo di elaborazione.
  L'intera operazione è nella stessa transazione.

### `validate_detections(detections)`

- **Descrizione:** controlla la struttura delle rilevazioni prima del salvataggio.
- **Parametri:** `detections: list[Detection]`.
- **Valore restituito:** `None`; una lista vuota è ammessa.
- **Errori:** `ValueError` se i numeri evento non sono consecutivi da 1,
  i campioni del picco sono duplicati o negativi, i tempi sono negativi o non
  finiti oppure le ampiezze sono non finite o minori o uguali a zero.
- **Effetti:** non accede al database. Non controlla il limite superiore del
  campione rispetto alla lunghezza del segnale né la corrispondenza tempo/campione.

## Lettura e aggiornamento delle valutazioni

### `load_evaluation_views(database_path)`

Legge `event_comparison_view` e `evaluation_metrics_view` nello stesso
snapshot, senza ricalcolare metriche. Restituisce un dizionario
`nome_vista -> (nomi_colonne, righe)`, con righe come tuple e tutti i valori
originali, compresi `None` e zero. Include tutte le valutazioni del database.

### `load_report_evaluation(database_path, evaluation_name=None)`

Seleziona una configurazione con valutazioni salvate. Restituisce una
`DatabaseRow` con `evaluation_configuration_id`, `name`, `peak_tolerance_s`.
Senza nome serve esattamente una configurazione; nessuna o piu' di una
generano `ValueError`. Con nome seleziona soltanto quella configurazione.

### `load_execution_times(database_path)`

Legge tutte le esecuzioni dei tool in sola lettura, senza dipendere dalle
valutazioni o dal matching. Restituisce `list[DatabaseRow]`, ordinata per
configurazione, segnale e ripetizione, con identificativi, scenario, nome tool,
configurazione, versione, algoritmo, frequenza, ripetizione, tempo in ms,
stato, date, percorso del risultato e messaggio di errore. Le esecuzioni
fallite e in corso sono incluse; i tempi NULL restano `None`.

### `load_evaluations(database_path)`

- **Descrizione:** legge le metriche per tutte le valutazioni disponibili,
  arricchite con tool, scenario e dati della generazione.
- **Parametri:** `database_path: Path`.
- **Valore restituito:** `list[DatabaseRow]`; `[]` se non ci sono valutazioni.
  Le righe sono ordinate per nome tool, codice scenario, indice generazione
  e ID valutazione. I campi restituiti sono:

  ```text
  evaluation_id, signal_id, evaluation_configuration_id, tool_name, tool_configuration_id,
  sampling_rate_hz, execution_time_ms, scenario_code,
  effective_snr_db, actual_scr_count, actual_artifact_count,
  ground_truth_event_count, detected_event_count, true_positives, false_positives,
  false_negatives, precision, recall, f1_score,
  peak_mae_s, peak_rmse_s, peak_bias_s,
  amplitude_mae_us, amplitude_rmse_us, amplitude_bias_us
  ```

- **Effetti:** sola lettura. Non esporta file CSV e non ricalcola il matching.

```python
evaluations = load_evaluations(DEFAULT_DATABASE_PATH)
records = [dict(row) for row in evaluations]
```

### `load_event_counts(database_path, evaluation_name)`

- **Descrizione:** legge i conteggi GT e tool per la configurazione di
  valutazione richiesta, usati dai grafici Bland-Altman.
- **Parametri:** `database_path: Path`; `evaluation_name: str`.
- **Valore restituito:** `list[DatabaseRow]`, con campi `tool_configuration_id`,
  `evaluation_configuration_id`, `signal_id`, `tool_name`, `algorithm`,
  `ground_truth_event_count`, `detected_event_count`. L'ordine è per configurazione tool
  e segnale; restituisce `[]` se non trova valutazioni.
- **Effetti:** sola lettura. Se esistono più ripetizioni valutate per lo stesso
  segnale/configurazione, vengono restituite più righe; il grafico verifica
  separatamente l'indipendenza dei punti.

### `load_matched_event_pairs(database_path, evaluation_name=DEFAULT_EVALUATION_NAME)`

- **Descrizione:** una riga per coppia SCR salvata, senza medie per segnale.
  Usata dai Bland-Altman dei tempi e delle ampiezze per scenario.
- **Valore restituito:** `list[DatabaseRow]`, ordinata per configurazione tool,
  scenario, segnale, ripetizione ed evento GT. Restituisce `[]` se non trova
  match della valutazione richiesta. Campi:

  ```text
  evaluation_id, evaluation_configuration_id, tool_configuration_id, signal_id,
  edart_configuration_id, scenario_code, scenario_description, tool_name, algorithm,
  repetition_number, sampling_rate_hz, peak_tolerance_s,
  match_id, ground_truth_event_id, detected_event_id, ground_truth_event_number,
  detected_event_number, peak_sample_gt, peak_sample_tool, amplitude_gt_us,
  amplitude_tool_us, peak_error_s, amplitude_error_us
  ```

- **Effetti:** sola lettura della vista canonica `event_comparison_view` e
  dei metadati associati. Non modifica eventi, metriche o matching. Le ampiezze
  sono native in µS; valori mancanti restano `None`. I tempi si ottengono
  dividendo i campioni dei picchi per la frequenza del segnale.

### `load_mean_matched_amplitudes(database_path, evaluation_name)`

- **Descrizione:** legge le ampiezze medie GT e tool sulle stesse coppie SCR
  abbinate, con una riga per valutazione del segnale/configurazione tool.
- **Parametri:** `database_path: Path`; `evaluation_name: str`.
- **Valore restituito:** `list[DatabaseRow]` con `evaluation_id`,
  `tool_configuration_id`, `evaluation_configuration_id`, `signal_id`, `edart_configuration_id`,
  `tool_name`, `algorithm`, `matched_scr_count`, `mean_gt_amplitude_us` e
  `mean_tool_amplitude_us`. L'ordine e' per tool, segnale e ripetizione.
  Include soltanto esecuzioni completate della valutazione richiesta;
  restituisce `[]` se non ne trova. I segnali senza match hanno conteggio 0
  e medie `None`, non ampiezze zero. Le ampiezze sono native, in microsiemens.
- **Effetti:** sola lettura. Non ricalcola il matching. Rimane disponibile per
  analisi delle medie; i Bland-Altman correnti usano `load_matched_event_pairs`.

### `load_performance_metrics(database_path, evaluation_name)`

- **Descrizione:** legge configurazioni, scenari e metriche da un unico
  snapshot del database; la heatmap usa solo F1.
- **Parametri:** `database_path: Path`; `evaluation_name: str`.
- **Valore restituito:** `(configurations, scenarios, metric_rows)`, tre liste
  di `DatabaseRow`:
  - `configurations`: `tool_configuration_id`, `tool_name`, `algorithm`,
    `configuration_name`, `tool_version`; comprende tutte le configurazioni.
  - `scenarios`: `edart_configuration_id`, `scenario_code`, `description`;
    comprende tutti gli scenari.
  - `metric_rows`: `tool_configuration_id`, `edart_configuration_id`, `f1_score`, `ppv`;
    contiene solo le valutazioni richieste. `ppv` corrisponde a `precision`.
- **Errori:** `ValueError` se il nome della configurazione di valutazione non
  esiste. Le liste possono essere vuote quando non ci sono dati associati.
- **Effetti:** sola lettura. Non aggrega le metriche e non disegna le heatmap.

### `load_saved_matchings(database_path, evaluation_name=DEFAULT_EVALUATION_NAME, signal_id=None, tool_configuration_id=None)`

- **Descrizione:** legge valutazioni, eventi e coppie di matching già salvate,
  limitatamente alle esecuzioni `COMPLETED`.
- **Parametri:** `database_path: Path`; `evaluation_name: str`, predefinito
  `"LIU_HARALICK_2002_TOL_0_5S"`; `signal_id: int | None` e
  `tool_configuration_id: int | None`, filtri opzionali. `None` non applica
  quel filtro.
- **Valore restituito:** `list[SavedMatching]`, ordinata per segnale,
  configurazione tool e numero ripetizione.
  Ogni oggetto contiene gli eventi `ground_truth` e `detections` con
  `event_id`, `event_number` e `peak_sample`, e le coppie `pairs` come
  `(ground_truth_event_id, detected_event_id)`. Contiene anche
  `evaluation_configuration_id`, `scenario_id` e `sampling_rate_hz` del
  segnale per i grafici sui tempi. I tempi si ottengono come
  `peak_sample / sampling_rate_hz`, con campioni numerati da zero.
- **Errori:** `FileNotFoundError` se il database non esiste; `ValueError` se
  nessuna valutazione salvata corrisponde ai filtri, anche quando il nome richiesto
  non esiste.
- **Effetti:** sola lettura; non ricalcola il matching.

### `recalculate_evaluations(database_path, configuration_name, expected_strategy, evaluate_events)`

- **Descrizione:** crea o aggiorna le valutazioni di tutte le esecuzioni
  completate e sostituisce i loro abbinamenti. Il calcolo delle coppie viene
  fornito dal chiamante.
- **Parametri:** `database_path: Path`; `configuration_name: str`;
  `expected_strategy: str`; `evaluate_events`, funzione con questa firma:

  ```python
  def evaluate_events(
      ground_truth: list[tuple[int, int]],
      detections: list[tuple[int, int]],
      tolerance_seconds: float,
      sampling_rate_hz: float,
  ) -> list[tuple[int, int]]:
      ...
  ```

  Ogni evento in ingresso è `(id_evento, campione_picco)`. La funzione deve
  restituire coppie `(ground_truth_event_id, detected_event_id)` valide per quella esecuzione.
  Il valutatore del progetto converte la tolleranza in campioni e applica il
  matching Liu-Haralick uno a uno. La funzione fornita non deve avviare altri
  accessi al database mentre questa transazione è aperta.
- **Valore restituito:** `int`, numero delle esecuzioni valutate.
- **Errori:** `RuntimeError` se la configurazione non esiste o non ci sono
  esecuzioni completate; `ValueError` se la strategia registrata differisce da
  `expected_strategy`; vengono propagati anche gli errori del calcolo e di SQLite.
- **Effetti:** una sola transazione, aperta con `BEGIN IMMEDIATE`, per l'intero
  gruppo. Un errore annulla anche i salvataggi delle esecuzioni già elaborate.
  Conserva gli ID delle valutazioni esistenti e ne aggiorna la data. Non modifica
  eventi GT o rilevazioni dei tool. Le metriche rimangono derivate dalle viste SQL.

## Dati per i validatori

### `load_dataset_validation_data(database_path)`

- **Descrizione:** legge in memoria i dati che `dataset.validate_dataset`
  usa per controllare dataset, NPZ e PNG.
- **Parametri:** `database_path: Path`.
- **Valore restituito:** `dict[str, Any]` con queste chiavi:
  - `configurations`: righe `(edart_configuration_id, scenario_code,
    planned_signal_count, sampling_rate_hz, target_snr_db, lambda_art_s)`.
  - `generations`: righe `(generation_id, edart_configuration_id, generation_index,
    stato, effective_snr_db, actual_scr_count, actual_artifact_count,
    signal_id, sample_count, file_path, image_path)`.
  - `foreign_key_violations`: righe di `PRAGMA foreign_key_check`; `[]` se le
    relazioni sono valide.
  - `events`: righe `(signal_id, driver_sample, peak_sample_gt)`, ordinate
    per segnale e numero evento.
- **Effetti:** sola lettura. Non apre i file NPZ/PNG e non verifica da sola
  che il dataset contenga tutti i segnali previsti: questi controlli sono nel validatore.

### `load_tool_validation_data(database_path)`

- **Descrizione:** controlla la presenza delle tabelle e delle viste dei tool
  e legge i dati usati da `main.validate_tool_database`.
- **Parametri:** `database_path: Path`.
- **Valore restituito:** `dict[str, Any]` con queste chiavi:
  - `foreign_key_violations`: righe di `PRAGMA foreign_key_check`.
  - `tool_codes`: righe a un campo con il codice del tool.
  - `event_columns`: righe di `PRAGMA table_info(detected_scr_event)`.
  - `configurations`: righe `(tool_configuration_id, parameters_json, environment_json)`.
  - `events`: righe `(execution_id, event_number, peak_sample, sample_count)`.
  - `incoherent_matches`: righe a un campo con gli ID degli abbinamenti
    incompatibili con segnale, esecuzione o tolleranza.
  - `metrics`: righe `(evaluation_id, ground_truth_event_count, detected_event_count,
    true_positives, false_positives, false_negatives, precisione, richiamo, f1_score)`.
  - `counts`: dizionario dei conteggi delle sette tabelle dello schema tool.
- **Errori:** `ValueError` se le tabelle richieste o le viste di valutazione
  sono assenti.
- **Effetti:** sola lettura. I controlli sui valori, sui JSON e sulle formule
  delle metriche vengono completati dal validatore.

## Connessioni e funzioni di supporto

### `open_database(database_path, *, read_only=False, create=False)`

- **Descrizione:** fornisce una connessione SQLite gestita da un blocco `with`.
  È usata internamente dalle funzioni DB e dagli inizializzatori dello schema.
- **Parametri:** `database_path: Path`; `read_only: bool`, parametro nominato
  opzionale con valore predefinito `False`; `create: bool`, anch'esso nominato
  e predefinito a `False`, permette la creazione solo durante l'inizializzazione.
- **Valore restituito:** context manager che espone una `sqlite3.Connection`
  valida all'interno del blocco.
- **Errori:** `FileNotFoundError` se il database non esiste e la creazione non
  e' richiesta. Gli errori SQLite durante apertura, query o commit vengono
  propagati. Con `read_only=True` un database assente non viene mai creato e le
  scritture vengono rifiutate. Con `create=True` e `read_only=False` SQLite puo'
  creare un database assente se la cartella esiste; la funzione non crea cartelle
  o tabelle.
- **Effetti:** abilita le chiavi esterne, conferma o annulla la transazione e
  chiude sempre la connessione, anche in caso di errore durante il commit.
  In sola lettura apre una transazione per mantenere lo stesso snapshot tra
  più query. Connessioni e cursori non vanno conservati dopo il blocco.

### `utc_now()`

- **Descrizione:** produce la data corrente UTC per gli stati delle esecuzioni.
- **Parametri:** nessuno.
- **Valore restituito:** stringa ISO 8601 con millisecondi e fuso UTC, per esempio
  `"2026-10-11T10:30:00.123+00:00"`.
- **Effetti:** non accede al database.

### `stored_output_path(result_path)`

- **Descrizione:** prepara un percorso da conservare nel database.
- **Parametri:** `result_path: Path`.
- **Valore restituito:** `str`: percorso relativo al root del progetto, con
  separatori `/`, quando il file è al suo interno; percorso assoluto negli altri
  casi.
- **Effetti:** non accede al database e non crea o verifica l'esistenza del file.

## Esempio di lettura

```python
from eda_benchmark.data_management.function_db.function_db import (
    DEFAULT_DATABASE_PATH,
    load_configurations,
    load_signal_ids,
    load_signal_metadata,
    validate_sampling_rates,
)

database_path = DEFAULT_DATABASE_PATH
signal_ids = load_signal_ids(database_path, None)
configurations = load_configurations(database_path, ("NEUROKIT2", "LEDALAB"))
validate_sampling_rates(database_path, configurations, signal_ids)

metadata, ground_truth = load_signal_metadata(database_path, signal_ids[0])
print(metadata)
print(f"Eventi ground truth: {len(ground_truth)}")
```

Ogni chiamata apre e chiude autonomamente la propria connessione. Le
elaborazioni dei segnali avvengono dopo il recupero dei dati.

## Esempio del ciclo di un'esecuzione

```python
from pathlib import Path
from eda_benchmark.data_management.function_db.function_db import (
    begin_execution,
    complete_execution,
    fail_execution,
)

output_path = Path("outputs/tool_outputs/prototype/esempio/result.json")
execution_id, should_run = begin_execution(
    database_path, signal_id, configuration_id, output_path,
)

if should_run:
    try:
        # Questa funzione rappresenta il runner: analizza il segnale e salva
        # il risultato su file, restituendo anche rilevazioni e tempo in memoria.
        result_path, detections, elapsed_ms = analizza_e_salva_output()
        complete_execution(
            database_path, execution_id, elapsed_ms, result_path, detections,
        )
    except Exception as error:
        fail_execution(database_path, execution_id, error)
        raise
```

`analizza_e_salva_output` è un segnaposto, non una funzione del modulo DB;
`signal_id` e `configuration_id` devono provenire dai dati registrati.
Il runner effettivo del progetto segue questo flusso in
[`pipelines/common_tool/run_tool_benchmark.py`](../../pipelines/common_tool/run_tool_benchmark.py).
Le tre chiamate rappresentano tre operazioni distinte, ciascuna con la propria
transazione; il tool lavora senza una connessione DB aperta.
