# Pipeline Ledalab TTP e CDA

`run_single_signal.py` legge dal database un segnale sintetico completato,
carica `observed_eda` dal relativo NPZ e lo passa a Ledalab 3.49 tramite MATLAB
in modalita' batch.

## Configurazioni disponibili

Il benchmark mantiene due configurazioni Ledalab distinte:

- TTP (`trough-to-peak`) usa `trough2peakAnalysis.peaktime_idx` e
  `trough2peakAnalysis.amp`;
- CDA (`Continuous Decomposition Analysis`) usa `analysis.peakTime`, cioe' il
  picco della SCR ricostruita, e `analysis.amp`. Il picco del driver
  `analysis.impulsePeakTime` non viene usato per il matching.

Entrambe applicano dopo il rilevamento la soglia assoluta predefinita di
`0.01 uS`. CDA usa l'ottimizzazione predefinita di Ledalab con due valori
iniziali. Per i segnali del benchmark Ledalab puo' ridurre internamente la
risoluzione durante la preanalisi, ma applica il risultato finale ai dati alla
risoluzione completa.

Se due componenti CDA ricostruite hanno esattamente lo stesso campione di
picco, il benchmark conserva quella con ampiezza maggiore. Questa regola rende
i picchi temporali univoci, come richiesto dal matching uno a uno, senza usare
il picco del driver per distinguerli artificialmente.

## Output TTP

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

Per CDA l'ampiezza e' quella della risposta ricostruita dal picco del driver ed
e' quindi piu' vicina, sul piano concettuale, alla risposta individuale salvata
nella ground truth. Resta una stima dipendente dal modello di Ledalab.

Nei nuovi `result.json`, `execution_time_ms` misura soltanto l'elaborazione
eseguita in MATLAB sui dati gia' caricati. Per TTP comprende smoothing interno,
rilevamento e soglia; per CDA comprende decomposizione, ricostruzione delle SCR,
estrazione dei picchi e soglia. Non include avvio di MATLAB, lettura del file o
scrittura dei risultati.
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
python src/eda_benchmark/pipelines/common_tool/run_tool_benchmark.py --tool ledalab --signal-id 41 --refresh-ledalab-timing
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

Per provare CDA:

```powershell
python src/eda_benchmark/pipelines/ledalab/run_single_signal.py --signal-id 1 --algorithm CDA
```

Per elaborare tutte le esecuzioni TTP mancanti mantenendo una sola sessione
MATLAB, usare il benchmark generale:

```powershell
python src/eda_benchmark/pipelines/common_tool/run_tool_benchmark.py --tool ledalab --ledalab-algorithm TTP
```

Sostituire `TTP` con `CDA` per CDA; omettere `--ledalab-algorithm` per eseguire
entrambe. Con piu' segnali, ogni configurazione usa una sola sessione MATLAB.
Il modulo interno `database_batch.py` prepara il lotto e salva gli eventi;
`run_ledalab_batch.m` richiama gli stessi helper TTP/CDA della prova singola.
Le esecuzioni completate vengono saltate e un errore su un segnale viene
registrato senza perdere gli altri risultati. Il ricalcolo dei tempi con
`--refresh-ledalab-timing` conserva eventi e abbinamenti quando coincidono.
La modalita' batch mantiene un tempo di elaborazione separato per ogni segnale;
il log MATLAB e il riepilogo del lotto sono conservati sotto `_batch_runs`.
Il precedente script dedicato alla CDA e il suo helper batch sono conservati
in [`../../../../../archivio/2026-10-11-pulizia/ledalab-cda-batch/`](../../../../../archivio/2026-10-11-pulizia/ledalab-cda-batch/README.md).

Per impostazione predefinita vengono creati in
`outputs/tool_outputs/230_segnali_seed_casuali_position_matching/ledalab/single_signal/signal_0001/`:

Con un diverso `--database`, la cartella degli output segue automaticamente il dataset. `--output-directory` resta disponibile per scegliere
una destinazione esplicita.

- `ledalab_input.txt`: input a due colonne per Ledalab;
- `ledalab_ttp.csv` o `ledalab_cda.csv`: output grezzo normalizzato del ponte
  MATLAB;
- `comparison_candidates.csv`: ground truth e Ledalab nello stesso formato;
- `result.json`: risultato completo con metadati e definizioni;
- `matlab_ledalab.log`: log dell'esecuzione;
- `batchmode_protocol.mat`: protocollo prodotto automaticamente da Ledalab.

La prova singola non inserisce risultati nel database. Il benchmark generale
registra esecuzioni ed eventi nelle tabelle tool, senza modificare il dataset.
