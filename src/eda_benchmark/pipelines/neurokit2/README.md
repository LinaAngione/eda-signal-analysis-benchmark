# Prova semplice di NeuroKit2

`run_single_signal.py` legge `observed_eda` e gli eventi ground truth dal
dataset, quindi applica:

1. `eda_clean(..., method="neurokit")`;
2. `eda_phasic(..., method="highpass")`;
3. `eda_peaks(..., method="neurokit", amplitude_min=0.1)`.

La soglia `amplitude_min` e' relativa alla prominenza massima e puo' essere
modificata con `--amplitude-min-relative`.
Il cutoff di pulizia (3 Hz), l'ordine del filtro di pulizia (4) e l'ordine
del filtro fasico (2) sono i default della versione di NeuroKit2 registrata;
l'adapter li lascia alla libreria. Il cutoff fasico di 0,05 Hz viene passato
esplicitamente. La frequenza del tool deve coincidere con quella del segnale:
il benchmark la verifica prima di avviare le esecuzioni.

## Esecuzione

Dal root del progetto:

```powershell
.venv\Scripts\python src/eda_benchmark/pipelines/neurokit2/run_single_signal.py --signal-id 1
```

Gli output vengono salvati in
`outputs/tool_outputs/230_segnali_seed_casuali_position_matching/neurokit2/single_signal/signal_0001/`:

Con un diverso `--database`, la cartella degli output segue automaticamente il dataset. `--output-directory` resta disponibile per scegliere
una destinazione esplicita.

- `neurokit2_events.csv`: picchi rilevati da NeuroKit2;
- `comparison_candidates.csv`: ground truth e rilevamenti nello stesso formato;
- `result.json`: risultati, versione di NeuroKit2, parametri e tempo di esecuzione.

Questa prova singola non esegue il matching. Nel benchmark, abbinamenti e
metriche dei picchi sono calcolati separatamente e salvati nel database con
tolleranza inclusiva di 0,5 s.
