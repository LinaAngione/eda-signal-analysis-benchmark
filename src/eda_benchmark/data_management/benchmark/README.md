# Database del benchmark EDA

Gli script di questa cartella aggiungono lo schema del confronto, registrano
le configurazioni dei tool e della valutazione e verificano i risultati.
La preparazione degli scenari EDArt, dei segnali sintetici e della ground
truth si trova nella cartella `../dataset/`.

Tabelle, viste, unità e convenzioni sono descritte nello
[schema del database](../../../../docs/schema_database.md).
Per il dataset definitivo e il flusso completo vedere il
[README principale](../../../../README.md).

## Comandi

Dal root del progetto:

```powershell
python src/eda_benchmark/data_management/benchmark/init_tool_database.py
python src/eda_benchmark/data_management/benchmark/insert_tool_configurations.py
python src/eda_benchmark/data_management/benchmark/insert_matching_configuration.py
python src/eda_benchmark/evaluation/matching_evaluation/run_matching_evaluation.py
python src/eda_benchmark/evaluation/tool_evaluation/export_evaluations_excel.py
python src/eda_benchmark/data_management/benchmark/validate_tool_database.py
```

I comandi accettano `--database` per indicare un file SQLite diverso.
L'esportatore accetta inoltre `--output` per scegliere il percorso dell'Excel
con le due viste; `--overwrite` consente di sostituire un file gia' presente.
