# EDA Signal Analysis Benchmark

Bachelor's thesis project focused on comparing tools and
pipelines for electrodermal activity (EDA) signal processing and feature
extraction.

## Project structure

- `src/eda_benchmark/`: reusable project code. Database code is divided into
  the initial `database/prototype/` and the complete `database/main/`.
- `data/`: input, synthetic and processed data.
- `results/`: generated tables, figures and reports.
- `tests/`: automated tests.
- `external/`: optional third-party tools not installed as dependencies.

Third-party source code is not committed. See [`external/README.md`](external/README.md)
for the official download sources and expected local paths.

The existing experimental code will be migrated into this structure
incrementally, preserving the generated dataset and its SQLite database.

## Current benchmark scope

The current comparison is limited to Ledalab and NeuroKit2. Tool results are
stored event by event using only SCR peak position and amplitude; onset is kept
out of the comparison for now. The additive SQLite schema and its validation
instructions are documented in
[`src/eda_benchmark/database/main/README.md`](src/eda_benchmark/database/main/README.md).
