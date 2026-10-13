# Results

This directory contains outputs produced by the benchmark. Generated files are
kept local and are excluded from Git by default.

## Structure

- `figures/`: comparison plots and diagnostic visualizations, including the
  separate `prototype/` and `prova_0_7s/` experiments.
- `execution_times/`: space for execution-time comparisons.

Matching plots are stored in `../outputs/matching/<dataset>/`; the existing
prototype examples use its `plots/` subdirectory. Excel reports are stored in
`../outputs/reports/`, with the seven automatically generated reports for the
0.7-second experiment in `../outputs/reports/prova_0_7s/`. The report generator
saves PNGs and heatmap summaries in `figures/<dataset>/`, sharing the same
destinations as the standalone plotting scripts. PNGs are embedded in the
Excel files; no separate copy is created in the report directory.

Raw tool outputs for the prototype dataset are stored in
`../outputs/tool_outputs/prototype/<tool>/`, including detected peaks, amplitudes,
configuration metadata and execution logs. Outputs for the separate
0.7-second experiment are stored in `../outputs/tool_outputs/prova_0_7s/`.

Intermediate data that is still used as input by another pipeline belongs in
`data/processed/`, not in this directory.
