# English database schema

Updated: 26 October 2026.

The application now uses English table, column, view, index and trigger names. Scientific values, IDs, seeds, configuration JSON, scenario codes, descriptions and external file paths are preserved. Controlled status codes are translated to `IN_PROGRESS`, `COMPLETED` and `FAILED`; `NPZ_COMPRESSO` becomes `NPZ_COMPRESSED`. Existing NPZ, PNG, JSON, CSV and Excel files are not rewritten.

## Databases to use

Use `data/generated/<dataset>/eda_dataset_en.sqlite3`. The default is `prototype/eda_dataset_en.sqlite3`. English copies are available for `prototype`, `200_segnali`, `230_segnali`, `230_segnali_seed_casuali` and `prova_0_7s`. The original `eda_dataset.sqlite3` files are preserved unchanged.

The historical `single_signal/eda_dataset.sqlite3` uses an earlier, incompatible schema (including generator-version and checksum columns). It remains an unchanged archive; migration refuses it rather than discarding fields or inventing missing metadata. It was already incompatible with the current benchmark before this change.

## Migration

```powershell
python src/eda_benchmark/data_management/migrate_database_to_english.py --database data/generated/my_dataset/eda_dataset.sqlite3
```

The command opens the source read-only and creates a sibling `eda_dataset_en.sqlite3`. It refuses an existing destination or an unsupported schema. Before publishing the copy it compares every table cell (with only the documented code translations), both views, referential integrity and the source SHA-256. Keeping the copy beside its source preserves relative signal and image paths. No generation, tool analysis or matching is rerun by the migration.

Application commands deliberately reject the historical Italian schema with a message pointing to migration; they never migrate or modify it automatically. New databases created by the initialization scripts use English names regardless of their filename.

## Table and view mapping

| Historical name | English name |
|---|---|
| `configurazione_edart` | `edart_configuration` |
| `generazione` | `generation` |
| `segnale_eda` | `eda_signal` |
| `evento_scr_gt` | `ground_truth_scr_event` |
| `tool_eda` | `eda_tool` |
| `configurazione_tool` | `tool_configuration` |
| `esecuzione_tool` | `tool_execution` |
| `evento_scr_tool` | `detected_scr_event` |
| `configurazione_valutazione` | `evaluation_configuration` |
| `valutazione_esecuzione` | `execution_evaluation` |
| `abbinamento_evento` | `event_match` |
| `vista_confronto_eventi` | `event_comparison_view` |
| `vista_metriche_valutazione` | `evaluation_metrics_view` |

## Column mapping

Unlisted identifiers (for example `seed`, `driver_sample`, `peak_sample_gt`, `amplitude_gt_us`, `lambda_scr_s` and `lambda_art_s`) already use English or mathematical notation and stay unchanged.

| Historical name | English name |
|---|---|
| `id_config_edart` | `edart_configuration_id` |
| `codice_scenario` | `scenario_code` |
| `descrizione` | `description` |
| `numero_segnali_previsti` | `planned_signal_count` |
| `snr_target_db` | `target_snr_db` |
| `durata_s` | `duration_s` |
| `frequenza_campionamento_hz` | `sampling_rate_hz` |
| `id_generazione` | `generation_id` |
| `indice_generazione` | `generation_index` |
| `data_generazione` | `generated_at` |
| `snr_effettivo_db` | `effective_snr_db` |
| `numero_scr_effettivo` | `actual_scr_count` |
| `numero_artefatti_effettivo` | `actual_artifact_count` |
| `stato` | `status` |
| `messaggio_errore` | `error_message` |
| `id_segnale` | `signal_id` |
| `numero_campioni` | `sample_count` |
| `formato_dati` | `data_format` |
| `percorso_file` | `file_path` |
| `percorso_immagine` | `image_path` |
| `id_evento_gt` | `ground_truth_event_id` |
| `numero_evento` | `event_number` |
| `id_tool` | `tool_id` |
| `codice_tool` | `tool_code` |
| `nome` | `name` |
| `linguaggio` | `language` |
| `id_config_tool` | `tool_configuration_id` |
| `nome_configurazione` | `configuration_name` |
| `versione_tool` | `tool_version` |
| `algoritmo` | `algorithm` |
| `campo_picco` | `peak_field` |
| `campo_ampiezza` | `amplitude_field` |
| `parametri_json` | `parameters_json` |
| `ambiente_json` | `environment_json` |
| `data_registrazione` | `registered_at` |
| `note` | `notes` |
| `id_esecuzione_tool` | `execution_id` |
| `numero_ripetizione` | `repetition_number` |
| `data_inizio` | `started_at` |
| `data_fine` | `finished_at` |
| `tempo_esecuzione_ms` | `execution_time_ms` |
| `percorso_output` | `output_path` |
| `id_evento_tool` | `detected_event_id` |
| `dati_originali_json` | `original_data_json` |
| `id_config_valutazione` | `evaluation_configuration_id` |
| `tolleranza_picco_s` | `peak_tolerance_s` |
| `strategia_matching` | `matching_strategy` |
| `id_valutazione` | `evaluation_id` |
| `data_valutazione` | `evaluated_at` |
| `id_abbinamento` | `match_id` |
| `numero_evento_gt` | `ground_truth_event_number` |
| `numero_evento_tool` | `detected_event_number` |
| `errore_picco_campioni` | `peak_error_samples` |
| `errore_picco_s` | `peak_error_s` |
| `errore_ampiezza_us` | `amplitude_error_us` |
| `errore_assoluto_ampiezza_us` | `absolute_amplitude_error_us` |
| `numero_eventi_gt` | `ground_truth_event_count` |
| `numero_eventi_tool` | `detected_event_count` |
| `veri_positivi` | `true_positives` |
| `falsi_positivi` | `false_positives` |
| `falsi_negativi` | `false_negatives` |
| `precisione` | `precision` |
| `richiamo` | `recall` |
| `mae_picco_s` | `peak_mae_s` |
| `rmse_picco_s` | `peak_rmse_s` |
| `bias_picco_s` | `peak_bias_s` |
| `mae_ampiezza_us` | `amplitude_mae_us` |
| `rmse_ampiezza_us` | `amplitude_rmse_us` |
| `bias_ampiezza_us` | `amplitude_bias_us` |

## Complete current schema

### `edart_configuration`

| Column | Type | Primary key |
|---|---|---|
| `edart_configuration_id` | INTEGER | Yes |
| `scenario_code` | TEXT |  |
| `description` | TEXT |  |
| `planned_signal_count` | INTEGER |  |
| `lambda_scr_s` | REAL |  |
| `lambda_art_s` | REAL |  |
| `target_snr_db` | REAL |  |
| `duration_s` | REAL |  |
| `sampling_rate_hz` | REAL |  |

### `generation`

| Column | Type | Primary key |
|---|---|---|
| `generation_id` | INTEGER | Yes |
| `edart_configuration_id` | INTEGER |  |
| `generation_index` | INTEGER |  |
| `seed` | INTEGER |  |
| `generated_at` | TEXT |  |
| `effective_snr_db` | REAL |  |
| `actual_scr_count` | INTEGER |  |
| `actual_artifact_count` | INTEGER |  |
| `status` | TEXT |  |
| `error_message` | TEXT |  |

### `eda_signal`

| Column | Type | Primary key |
|---|---|---|
| `signal_id` | INTEGER | Yes |
| `generation_id` | INTEGER |  |
| `sample_count` | INTEGER |  |
| `data_format` | TEXT |  |
| `file_path` | TEXT |  |
| `image_path` | TEXT |  |

### `ground_truth_scr_event`

| Column | Type | Primary key |
|---|---|---|
| `ground_truth_event_id` | INTEGER | Yes |
| `signal_id` | INTEGER |  |
| `event_number` | INTEGER |  |
| `driver_sample` | INTEGER |  |
| `onset_sample_gt` | INTEGER |  |
| `peak_sample_gt` | INTEGER |  |
| `amplitude_gt_us` | REAL |  |

### `eda_tool`

| Column | Type | Primary key |
|---|---|---|
| `tool_id` | INTEGER | Yes |
| `tool_code` | TEXT |  |
| `name` | TEXT |  |
| `language` | TEXT |  |
| `description` | TEXT |  |

### `tool_configuration`

| Column | Type | Primary key |
|---|---|---|
| `tool_configuration_id` | INTEGER | Yes |
| `tool_id` | INTEGER |  |
| `configuration_name` | TEXT |  |
| `tool_version` | TEXT |  |
| `algorithm` | TEXT |  |
| `sampling_rate_hz` | REAL |  |
| `peak_field` | TEXT |  |
| `amplitude_field` | TEXT |  |
| `parameters_json` | TEXT |  |
| `environment_json` | TEXT |  |
| `registered_at` | TEXT |  |
| `notes` | TEXT |  |

### `tool_execution`

| Column | Type | Primary key |
|---|---|---|
| `execution_id` | INTEGER | Yes |
| `signal_id` | INTEGER |  |
| `tool_configuration_id` | INTEGER |  |
| `repetition_number` | INTEGER |  |
| `started_at` | TEXT |  |
| `finished_at` | TEXT |  |
| `execution_time_ms` | REAL |  |
| `status` | TEXT |  |
| `output_path` | TEXT |  |
| `error_message` | TEXT |  |

### `detected_scr_event`

| Column | Type | Primary key |
|---|---|---|
| `detected_event_id` | INTEGER | Yes |
| `execution_id` | INTEGER |  |
| `event_number` | INTEGER |  |
| `peak_sample` | INTEGER |  |
| `amplitude_us` | REAL |  |
| `original_data_json` | TEXT |  |

### `evaluation_configuration`

| Column | Type | Primary key |
|---|---|---|
| `evaluation_configuration_id` | INTEGER | Yes |
| `name` | TEXT |  |
| `peak_tolerance_s` | REAL |  |
| `matching_strategy` | TEXT |  |
| `registered_at` | TEXT |  |
| `notes` | TEXT |  |

### `execution_evaluation`

| Column | Type | Primary key |
|---|---|---|
| `evaluation_id` | INTEGER | Yes |
| `execution_id` | INTEGER |  |
| `evaluation_configuration_id` | INTEGER |  |
| `evaluated_at` | TEXT |  |

### `event_match`

| Column | Type | Primary key |
|---|---|---|
| `match_id` | INTEGER | Yes |
| `evaluation_id` | INTEGER |  |
| `ground_truth_event_id` | INTEGER |  |
| `detected_event_id` | INTEGER |  |

### `event_comparison_view`

| Column | Type | Primary key |
|---|---|---|
| `evaluation_id` | INTEGER |  |
| `tool_code` | TEXT |  |
| `configuration_name` | TEXT |  |
| `signal_id` | INTEGER |  |
| `ground_truth_event_number` | INTEGER |  |
| `detected_event_number` | INTEGER |  |
| `peak_sample_gt` | INTEGER |  |
| `peak_sample_tool` | INTEGER |  |
| `peak_error_samples` | Derived |  |
| `peak_error_s` | Derived |  |
| `amplitude_gt_us` | REAL |  |
| `amplitude_tool_us` | REAL |  |
| `amplitude_error_us` | Derived |  |
| `absolute_amplitude_error_us` | Derived |  |

### `evaluation_metrics_view`

| Column | Type | Primary key |
|---|---|---|
| `evaluation_id` | INTEGER |  |
| `execution_id` | INTEGER |  |
| `tool_configuration_id` | INTEGER |  |
| `evaluation_configuration_id` | INTEGER |  |
| `signal_id` | INTEGER |  |
| `ground_truth_event_count` | Derived |  |
| `detected_event_count` | Derived |  |
| `true_positives` | Derived |  |
| `false_positives` | Derived |  |
| `false_negatives` | Derived |  |
| `precision` | Derived |  |
| `recall` | Derived |  |
| `f1_score` | Derived |  |
| `peak_mae_s` | Derived |  |
| `peak_rmse_s` | Derived |  |
| `peak_bias_s` | Derived |  |
| `amplitude_mae_us` | Derived |  |
| `amplitude_rmse_us` | Derived |  |
| `amplitude_bias_us` | Derived |  |

## Verification artifacts

- `outputs/english_schema_baseline_tests.log`: tests before the change.
- `outputs/english_schema_full_tests.log`: tests with the English schema and migration cases.
- `outputs/english_schema_original_hashes.json`: original database checksums.
- `outputs/english_schema_migration_report.json`: full table/view comparisons for the five benchmark databases.
- `outputs/english_schema_verification/verification_report.json`: dataset, output, matching and real-tool integration checks.

The migrated benchmark contains 860 signals and 2,580 completed executions and
evaluations. Every source table cell and both SQL views matched after migration;
matching was also recalculated on separate working copies and reproduced the
same event associations and metrics. All six original database checksums,
including the historical archive, remained unchanged.

A separate two-signal dataset was generated with the real EDArt implementation
and analysed with NeuroKit2 and Ledalab TTP/CDA in MATLAB R2026a. All six
executions and evaluations completed; matching plots, distributions, violin
plots, heatmaps, Bland–Altman plots and Excel reports were generated successfully.
The MATLAB batch interface now writes English status codes; the Python reader
also accepts historical Italian status codes without rewriting old output files.

Final verification: all 113 automated tests passed (105 pre-existing tests and
8 migration/compatibility tests); Python compilation and `git diff --check`
passed. Both validation commands also passed using the new default database.
