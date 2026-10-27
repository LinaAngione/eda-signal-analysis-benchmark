# Distribuzioni della ground truth EDA

I grafici descrivono il dataset sintetico generato, con una vista complessiva e
una per scenario. Non usano i picchi rilevati dai tool.

- `01_distribuzioni_complessive`: istogrammi dei picchi per segnale e delle ampiezze SCR.
- `02_confronto_scenari`: boxplot con tutti i singoli valori sovrapposti.
- `03_istogrammi_per_scenario`: istogrammi con classi e scale uguali fra scenari.

Ogni figura è disponibile in PNG a 220 dpi e SVG vettoriale.
`caratteristiche_per_segnale.csv` contiene un record per segnale;
`ampiezze_eventi_gt.csv` contiene un record per evento;
`riepilogo_statistico.csv` contiene le statistiche globali e per scenario.
`verifica.json` conserva i conteggi, le classi degli istogrammi e il database di origine.

## Definizioni e formule

- Picchi: numero di righe in `ground_truth_scr_event` per segnale completato, anche zero.
  Sono picchi teorici delle singole SCR: le sovrapposizioni possono produrre meno
  massimi osservabili nella curva fasica. Il conteggio è verificato contro
  `generazione.actual_scr_count`.
- Ampiezza: `amplitude_gt_us`, in µS, teorica della singola SCR isolata.
  Non coincide necessariamente con l'altezza della curva osservata o della
  componente fasica sommata in corrispondenza del picco.
- Tempo del picco: `peak_sample_gt / sampling_rate_hz`, in secondi.
- Picchi/minuto: `ground_truth_peak_count * 60 / duration_s`.
- Media: `sum(x_i)/N`; DS campionaria: `sqrt(sum((x_i-media)^2)/(N-1))`,
  non definita per N<2 (campo vuoto nei CSV).
- Mediana, quartili, p05 e p95: percentili 50, 25, 75, 5 e 95 con interpolazione
  lineare (`numpy.percentile(method="linear")`); min e max sono i valori estremi.
- Boxplot: box fra q1 e q3; baffi fino ai dati più estremi entro
  `[q1-1.5*IQR, q3+1.5*IQR]`, con `IQR=q3-q1`. Tutti i valori, anche oltre
  i baffi, compaiono come punti. Lo spostamento verticale dei punti migliora
  la leggibilità e non modifica i valori sull'asse orizzontale.
- Istogrammi globali: frequenze assolute. Per scenario: `100*nella_classe/N`,
  con N pari ai segnali oppure alle SCR dello scenario. La somma delle classi
  vale 100%. Ampiezze: bordi comuni calcolati con Freedman–Diaconis sul totale
  degli eventi; larghezza di riferimento `2*IQR/N^(1/3)` (NumPy adatta il numero
  intero di classi all'intervallo dei dati). Nessun valore estremo viene escluso.
- Le ampiezze globali aggregano gli eventi: i segnali con più SCR pesano di più.
  Le medie e mediane delle ampiezze **per segnale** sono conservate separatamente
  nel relativo CSV; non sono usate come osservazioni negli istogrammi SCR.
- Un segnale senza SCR contribuisce con zero al conteggio, ma ha media e mediana
  dell'ampiezza non definite. Un gruppo senza eventi ha statistiche d'ampiezza
  vuote e N=0.

Le statistiche sono descrittive del dataset presente. Piccole differenze fra
scenari non dimostrano da sole differenze fra distribuzioni generatrici:
nel generatore attuale le ampiezze seguono la stessa regola
`10**Normal(-0.496, 0.200)` in tutti gli scenari.

Il database è aperto in sola lettura; segnali, tool e matching restano intatti.
Per aggiornare i grafici, dalla radice del progetto:

```powershell
python src/eda_benchmark/data_management/dataset/plot_dataset_distributions.py
```

Opzioni: `--database` e `--output-directory`.
