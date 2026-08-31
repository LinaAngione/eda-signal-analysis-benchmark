# EDA Signal Analysis Benchmark

Bachelor's thesis project focused on benchmarking and comparing tools and
pipelines for electrodermal activity (EDA) signal processing and feature
extraction.

## Project structure

- `src/eda_benchmark/`: reusable project code. Database code is divided into
  the initial `database/prototype/` and the complete `database/main/`.
- `scripts/`: executable scripts for dataset generation, tool execution and
  result export.
- `data/`: input, synthetic and processed data.
- `results/`: generated tables, figures and reports.
- `tests/`: automated tests.
- `external/`: optional third-party tools not installed as dependencies.

Third-party source code is not committed. See [`external/README.md`](external/README.md)
for the official download sources and expected local paths.

The existing experimental code will be migrated into this structure
incrementally, preserving the generated dataset and its SQLite database.
