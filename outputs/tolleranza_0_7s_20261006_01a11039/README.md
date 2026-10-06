# Valutazione separata con tolleranza ±0,7 s

Data: 6 ottobre 2026.

Sono stati rivalutati i 300 risultati esistenti: 100 segnali per ciascuna delle
configurazioni NeuroKit2, Ledalab TTP e Ledalab CDA. I segnali, i picchi rilevati,
le ampiezze native e i tempi di elaborazione provengono dalle esecuzioni originali.
È stato ricalcolato solo il matching, con le metriche che dipendono dalle coppie.

Il database originale e tutti i file preesistenti in `outputs` sono rimasti
invariati. La verifica confronta i loro SHA-256 prima e dopo il lavoro.
La copia `eda_dataset_tolleranza_0_7s.sqlite3` contiene le valutazioni originali
a 0,5 s e le 300 nuove valutazioni a 0,7 s, registrate come
`LIU_HARALICK_2002_TOL_0_7S`. Gli script e i default della pipeline restano quelli
del progetto originale.

## Regola applicata

Matching ottimo uno a uno Liu–Haralick: prima si massimizza il numero di coppie
valide, poi si minimizza la somma degli errori temporali assoluti. La tolleranza
è inclusiva e simmetrica rispetto al picco ground truth.

A 32 Hz, `floor(0,7 × 32) = 22` campioni: lo scarto massimo effettivamente ammesso
è 0,6875 s. Uno scarto di 23 campioni equivale a 0,71875 s e supera la soglia.
La tolleranza nominale precedente di 0,5 s corrisponde a 16 campioni.

## File

- `Risultati_0_7s_e_confronto_0_5s.xlsx`: confronto delle metriche, riepilogo per
  scenario, 600 righe per segnale (300 per ciascuna tolleranza), legenda formule.
- `valutazioni_0_7s.csv`: le 300 nuove valutazioni e i relativi metadati.
- `abbinamenti_0_7s.csv`: le 2.905 coppie abbinate, con identificativi, picchi,
  ampiezze ed errori.
- `confronto_per_segnale_0_5s_0_7s.csv`: valori e differenze per le 300 esecuzioni.
- `riepilogo_0_5s_0_7s.csv`: medie e conteggi per tool, scenario e tolleranza,
  con il numero di segnali validi per ciascuna metrica.
- `eda_dataset_tolleranza_0_7s.sqlite3`: database separato e riproducibile.
- `verifica.json`: controlli numerici, integrità e hash dei file originali.

## Risultati principali

| Tool | F1 medio a 0,5 s | F1 medio a 0,7 s | TP a 0,5 s | TP a 0,7 s |
|---|---:|---:|---:|---:|
| Ledalab TTP | 0,5273 | 0,5828 | 797 | 893 |
| Ledalab CDA | 0,3278 | 0,3487 | 1.075 | 1.117 |
| NeuroKit2 | 0,6669 | 0,7042 | 833 | 895 |

Le coppie complessive passano da 2.705 a 2.905 (+200). Con le liste di eventi
immutate, FP e FN diminuiscono di 200 ciascuno. Il criterio più permissivo
fa aumentare l'F1 e ammette anche abbinamenti con scarto temporale maggiore:
MAE e RMSE temporali medi aumentano per tutti i tool. Queste differenze
descrivono la sensibilità dei risultati alla regola di matching.

Le medie sono aritmetiche per segnale. Le metriche micro sono calcolate sui
conteggi complessivi e sono esposte separatamente. Gli errori si riferiscono
alle sole coppie abbinate; le medie degli errori escludono i segnali privi di
coppie. La legenda dell'Excel dichiara formule, unità e popolazioni. Le ampiezze
mantengono le definizioni native già adottate nel benchmark.

## Verifiche

Gli obiettivi del matching sono stati verificati su tutte le 300 nuove
valutazioni anche con l'implementazione alternativa NetworkX. Le nove metriche
sono state controllate indipendentemente sulle coppie salvate. Sono stati
verificati l'integrità SQLite, i vincoli di unicità e le chiavi esterne.
I valori dell'Excel sono stati verificati prima e dopo il salvataggio, insieme
al ricalcolo delle formule e alla leggibilità delle quattro schede.
