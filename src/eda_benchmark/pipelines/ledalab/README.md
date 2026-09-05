# Prova Ledalab su un singolo segnale

`run_single_signal.py` legge dal database un segnale sintetico completato,
carica `observed_eda` dal relativo NPZ e lo passa a Ledalab 3.49 tramite MATLAB
in modalita' batch.

## Output confrontati

L'algoritmo usato e' TTP (`trough-to-peak`). Per ogni risposta sopra soglia
vengono restituiti:

- `peak_sample`: `trough2peakAnalysis.peaktime_idx` convertito da indice MATLAB
  1-based a campione 0-based;
- `peak_time_s`: tempo del picco in secondi;
- `amplitude_us`: `trough2peakAnalysis.amp`, cioe' ampiezza trough-to-peak sul
  segnale smussato internamente da Ledalab.

La soglia predefinita e' `0.01 uS`, corrispondente al preset di Ledalab 3.49,
ma puo' essere cambiata con `--amplitude-min-us`.

L'ampiezza Ledalab e `amplitude_gt_us` non hanno automaticamente la stessa
definizione: il file finale le conserva entrambe, senza calcolare ancora un
errore. Anche il matching dei picchi e' rinviato fino alla scelta esplicita di
una tolleranza temporale.

## Esecuzione

Dal root del progetto, usando un ambiente Python con NumPy:

```powershell
python src/eda_benchmark/pipelines/ledalab/run_single_signal.py --signal-id 1
```

Per impostazione predefinita vengono creati in
`results/tool_outputs/ledalab/single_signal/signal_0001/`:

- `ledalab_input.txt`: input a due colonne per Ledalab;
- `ledalab_ttp.csv`: output grezzo normalizzato del ponte MATLAB;
- `comparison_candidates.csv`: ground truth e Ledalab nello stesso formato;
- `result.json`: risultato completo con metadati e definizioni;
- `matlab_ledalab.log`: log dell'esecuzione;
- `batchmode_protocol.mat`: protocollo prodotto automaticamente da Ledalab.

Lo script non inserisce ancora risultati nel database e non modifica le tabelle
del dataset.
