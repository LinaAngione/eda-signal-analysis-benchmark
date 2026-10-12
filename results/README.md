# Results

This directory contains outputs produced by the benchmark. Generated files are
kept local and are excluded from Git by default.

## Structure

Per i dataset numerati, le stesse sottocartelle sono create all'interno di
`results/datasetN/`. Tabelle Excel ed esportazioni sono in `outputs/datasetN/`.
Gli script scelgono queste destinazioni automaticamente con `--dataset N`.
Le cartelle precedenti restano associate alla prima sperimentazione.

- `tool_outputs/<tool>/`: raw outputs returned by each EDA tool, such as
  detected events, peaks, amplitudes, extracted features and decomposed
  signals.
- `evaluation/event_matching/`: matches between detected events and ground
  truth, including true positives, false positives and false negatives.
- `evaluation/metrics/`: precision, recall, F1 score, temporal errors,
  amplitude errors and metrics grouped by scenario.
- `evaluation/execution_times/`: execution-time measurements for each tool and
  configuration.
- `tables/`: final summary tables prepared for analysis or inclusion in the
  thesis.
- `figures/`: final comparison plots and diagnostic visualizations.
- `reports/`: generated Markdown, HTML or PDF reports.

Intermediate data that is still used as input by another pipeline belongs in
`data/processed/`, not in this directory.
