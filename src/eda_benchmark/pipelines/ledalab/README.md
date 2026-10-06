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
definizione. `result.json` conserva i rilevamenti prima del matching;
nel benchmark il matching dei picchi è calcolato separatamente nel database
con tolleranza inclusiva di 0,5 s.

Nei nuovi `result.json`, `execution_time_ms` misura soltanto l'elaborazione
eseguita in MATLAB sui dati gia' caricati: smoothing interno, rilevamento TTP
e applicazione della soglia di ampiezza. Ledalab esegue queste operazioni
anche durante l'importazione; l'helper le ripete in memoria per cronometrarle
senza includere avvio di MATLAB, lettura del file o scrittura dei risultati.
Questo intervallo corrisponde alla parte di elaborazione misurata per
NeuroKit2 (`eda_clean`, `eda_phasic`, `eda_peaks`), pur essendo diverse le
operazioni specifiche dei due algoritmi. I tempi Ledalab salvati prima di
questa modifica includevano l'intero processo MATLAB e richiedono una nuova
esecuzione per essere confrontati con i tempi NeuroKit2.

Per impostazione predefinita, la pipeline cerca `Ledalab.m` in
`external/ledalab-349/ledalab-349/`. Per un'installazione diversa usare
`--ledalab-directory` indicando la cartella che contiene `Ledalab.m`.

Dal 5 ottobre 2026 tutte le 100 esecuzioni TTP e tutte le 100 CDA nel database
registrano il tempo della sola elaborazione. L'ultimo aggiornamento riguarda
TTP sul segnale 41: 3.9271 ms, con picchi e ampiezze identici a quelli gia'
valutati. I risultati storici che comprendevano l'avvio di MATLAB restano
conservati nei loro file originali.

Per ricalcolare i tempi Ledalab di un segnale dal root del progetto eseguire:

```powershell
python src/eda_benchmark/pipelines/run_tool_benchmark.py --tool ledalab --signal-id 41 --refresh-ledalab-timing
```

Il comando registra il nuovo tempo soltanto quando picchi e ampiezze
coincidono con quelli gia' salvati; in tal caso conserva eventi e abbinamenti
e collega il nuovo `result.json`. Se i rilevamenti cambiano, conserva il tempo
precedente e segnala l'errore. Richiede MATLAB e Ledalab installati.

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
