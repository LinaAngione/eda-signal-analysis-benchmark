# Schema del database EDA

Il database predefinito è `data/generated/230_segnali_seed_casuali/eda_dataset_230.sqlite3`:
230 segnali, 2.593 eventi ground truth, 690 esecuzioni e valutazioni.
Lo schema è definito in `data_management/dataset/init_database.py` e
`data_management/benchmark/init_tool_database.py`. Gli schemi storici e le
procedure di migrazione sono conservati in `old/`; il codice attivo non li converte.

## Convenzioni

- SQLite conserva metadati, eventi, configurazioni, esecuzioni e matching. I vettori sono in NPZ compressi, i grafici in PNG.
- Campioni indicizzati da zero; tempi in secondi, tempi di elaborazione in millisecondi, ampiezze in µS.
- Gli errori con segno sono sempre tool meno ground truth.
- `native_scr_count` è il conteggio nativo sull'intero segnale; `detected_event_count` conta i rilevamenti ammessi al matching.
- Precision, recall e F1 usano i rilevamenti e gli abbinamenti; i confronti dei conteggi usano il conteggio nativo.
- I picchi con ampiezza mancante restano nella detection; gli errori di ampiezza usano soltanto le coppie con ampiezza disponibile.
- I risultati non definiti sono NULL; zero e NULL restano distinti. `matched_amplitude_count` esplicita il numero di coppie utilizzabili per l'ampiezza.
- Chiavi esterne abilitate in ogni connessione; vincoli e trigger impediscono abbinamenti incoerenti o fuori tolleranza.
- `parameters_json` ed `environment_json` conservano configurazione e provenienza dell'esperimento.

## Tabelle

### `detected_scr_event`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `detected_event_id` | INTEGER | PK |
| `execution_id` | INTEGER | NOT NULL, FK → tool_execution.execution_id |
| `event_number` | INTEGER | NOT NULL |
| `peak_sample` | INTEGER | NOT NULL |
| `amplitude_us` | REAL |  |

### `eda_signal`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `signal_id` | INTEGER | PK |
| `generation_id` | INTEGER | NOT NULL, FK → generation.generation_id |
| `sample_count` | INTEGER | NOT NULL |
| `file_path` | TEXT | NOT NULL |
| `image_path` | TEXT |  |

### `eda_tool`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `tool_id` | INTEGER | PK |
| `tool_code` | TEXT | NOT NULL |
| `name` | TEXT | NOT NULL |

### `edart_configuration`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `edart_configuration_id` | INTEGER | PK |
| `scenario_code` | TEXT | NOT NULL |
| `description` | TEXT | NOT NULL |
| `planned_signal_count` | INTEGER | NOT NULL |
| `lambda_scr_s` | REAL | NOT NULL |
| `lambda_art_s` | REAL |  |
| `target_snr_db` | REAL |  |
| `duration_s` | REAL | NOT NULL |
| `sampling_rate_hz` | REAL | NOT NULL |

### `evaluation_configuration`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `evaluation_configuration_id` | INTEGER | PK |
| `name` | TEXT | NOT NULL |
| `peak_tolerance_s` | REAL | NOT NULL |
| `matching_strategy` | TEXT | NOT NULL |
| `notes` | TEXT |  |

### `event_match`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `match_id` | INTEGER | PK |
| `evaluation_id` | INTEGER | NOT NULL, FK → execution_evaluation.evaluation_id |
| `ground_truth_event_id` | INTEGER | NOT NULL, FK → ground_truth_scr_event.ground_truth_event_id |
| `detected_event_id` | INTEGER | NOT NULL, FK → detected_scr_event.detected_event_id |

### `execution_evaluation`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `evaluation_id` | INTEGER | PK |
| `execution_id` | INTEGER | NOT NULL, FK → tool_execution.execution_id |
| `evaluation_configuration_id` | INTEGER | NOT NULL, FK → evaluation_configuration.evaluation_configuration_id |

### `generation`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `generation_id` | INTEGER | PK |
| `edart_configuration_id` | INTEGER | NOT NULL, FK → edart_configuration.edart_configuration_id |
| `generation_index` | INTEGER | NOT NULL |
| `seed` | INTEGER | NOT NULL |
| `generated_at` | TEXT | NOT NULL |
| `effective_snr_db` | REAL |  |
| `actual_artifact_count` | INTEGER |  |
| `status` | TEXT | NOT NULL |
| `error_message` | TEXT |  |

### `ground_truth_scr_event`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `ground_truth_event_id` | INTEGER | PK |
| `signal_id` | INTEGER | NOT NULL, FK → eda_signal.signal_id |
| `event_number` | INTEGER | NOT NULL |
| `driver_sample` | INTEGER | NOT NULL |
| `peak_sample_gt` | INTEGER | NOT NULL |
| `amplitude_gt_us` | REAL | NOT NULL |

### `tool_configuration`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `tool_configuration_id` | INTEGER | PK |
| `tool_id` | INTEGER | NOT NULL, FK → eda_tool.tool_id |
| `configuration_name` | TEXT | NOT NULL |
| `tool_version` | TEXT | NOT NULL |
| `algorithm` | TEXT | NOT NULL |
| `sampling_rate_hz` | REAL | NOT NULL |
| `peak_field` | TEXT | NOT NULL |
| `amplitude_field` | TEXT | NOT NULL |
| `parameters_json` | TEXT | NOT NULL |
| `environment_json` | TEXT | NOT NULL |
| `notes` | TEXT |  |

### `tool_execution`

| Colonna | Tipo | Vincoli principali |
|---|---|---|
| `execution_id` | INTEGER | PK |
| `signal_id` | INTEGER | NOT NULL, FK → eda_signal.signal_id |
| `tool_configuration_id` | INTEGER | NOT NULL, FK → tool_configuration.tool_configuration_id |
| `repetition_number` | INTEGER | NOT NULL |
| `started_at` | TEXT | NOT NULL |
| `finished_at` | TEXT |  |
| `execution_time_ms` | REAL |  |
| `status` | TEXT | NOT NULL |
| `output_path` | TEXT |  |
| `error_message` | TEXT |  |
| `native_scr_count` | INTEGER |  |

## Viste derivate

`event_comparison_view` contiene una riga per coppia abbinata, con errori temporali e di ampiezza.
`evaluation_metrics_view` contiene una riga per valutazione, con conteggi, punteggi, errori e numerosità delle ampiezze.
Le metriche si calcolano nelle viste e non sono duplicate in altre tabelle.

### `evaluation_metrics_view`

`evaluation_id`, `execution_id`, `tool_configuration_id`, `evaluation_configuration_id`, `signal_id`, `ground_truth_event_count`, `detected_event_count`, `true_positives`, `false_positives`, `false_negatives`, `precision`, `recall`, `f1_score`, `peak_mae_s`, `peak_rmse_s`, `peak_bias_s`, `amplitude_mae_us`, `amplitude_rmse_us`, `amplitude_bias_us`, `native_scr_count`, `matched_amplitude_count`.

### `event_comparison_view`

`evaluation_id`, `tool_code`, `configuration_name`, `signal_id`, `ground_truth_event_number`, `detected_event_number`, `peak_sample_gt`, `peak_sample_tool`, `peak_error_samples`, `peak_error_s`, `amplitude_gt_us`, `amplitude_tool_us`, `amplitude_error_us`, `absolute_amplitude_error_us`.

## Verifica

Dalla cartella del progetto, con `PYTHONPATH=src`:

```powershell
.venv\Scripts\python -m eda_benchmark.data_management.dataset.validate_dataset
.venv\Scripts\python -m eda_benchmark.data_management.benchmark.validate_tool_database
```
