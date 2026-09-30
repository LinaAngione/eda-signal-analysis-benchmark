# EDA Signal Analysis Benchmark

Bachelor's thesis project focused on comparing tools and
pipelines for electrodermal activity (EDA) signal processing and feature
extraction.

## Project structure

- `src/eda_benchmark/`: reusable project code. Database code is divided into
  the initial `database/prototype/` and the complete `database/main/`.
- `src/eda_benchmark/pipelines/common.py`: caricamento del segnale e salvataggio
  degli output condivisi da tutti i tool EDA.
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

After registering the tool configurations, both pipelines can be executed on
all completed signals and persisted in SQLite with:

```powershell
python src/eda_benchmark/pipelines/run_tool_benchmark.py
```

Before running any tool, the benchmark checks that each tool configuration's
sampling rate matches the sampling rate stored for the selected signals. A
mismatch stops the run; it does not resample the signal.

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

`tempo_esecuzione_ms` measures signal-processing work for NeuroKit2
(`eda_clean`, `eda_phasic`, `eda_peaks`) and Ledalab (internal smoothing,
TTP peak detection, amplitude threshold). Ledalab measures that work inside
MATLAB on a signal already loaded in memory. Results recorded before this
timing change still include MATLAB startup and must be rerun before comparing
execution times between the two tools.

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
