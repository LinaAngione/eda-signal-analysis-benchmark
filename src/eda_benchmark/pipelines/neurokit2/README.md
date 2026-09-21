# Prova semplice di NeuroKit2

`run_single_signal.py` legge `observed_eda` e gli eventi ground truth dal
dataset, quindi applica:

1. `eda_clean(..., method="neurokit")`;
2. `eda_phasic(..., method="highpass")`;
3. `eda_peaks(..., method="neurokit", amplitude_min=0.1)`.

La soglia `amplitude_min` e' relativa all'ampiezza massima e puo' essere
modificata con `--amplitude-min-relative`.

## Esecuzione

Dal root del progetto:

```powershell
.venv\Scripts\python src/eda_benchmark/pipelines/neurokit2/run_single_signal.py --signal-id 1
```

Gli output vengono salvati in
`results/tool_outputs/neurokit2/single_signal/signal_0001/`:

- `neurokit2_events.csv`: picchi rilevati da NeuroKit2;
- `comparison_candidates.csv`: ground truth e rilevamenti nello stesso formato;
- `result.json`: risultati, versione di NeuroKit2, parametri e tempo di esecuzione.

Il confronto non esegue ancora il matching tra gli eventi e non calcola
metriche.
