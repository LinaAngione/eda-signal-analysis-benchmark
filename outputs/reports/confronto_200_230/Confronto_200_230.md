# Confronto fra gli esperimenti da 200 e 230 segnali

Analisi del 19 ottobre 2026. Fonti: `data/generated/200_segnali/eda_dataset.sqlite3` e `data/generated/230_segnali/eda_dataset.sqlite3`, viste SQL del benchmark. Nessun database modificato.

## Esito

Le conclusioni sul rilevamento restano stabili: NeuroKit2 ha F1 medio maggiore, seguito da Ledalab TTP e Ledalab CDA, in entrambi gli esperimenti e in tutti i dieci scenari. La media F1 sui segnali aumenta di circa 2 punti percentuali per tutti i tool; gran parte di questo incremento deriva dal maggior peso degli scenari puliti.

## Comparabilità e segnali comuni

- Stesse configurazioni dei tool e matching Liu–Haralick a tolleranza inclusiva 0,5 s.
- I 200 segnali comuni, identificati da scenario e indice di generazione, hanno tutti i vettori NPZ identici.
- Le metriche di rilevamento e gli errori di picco/ampiezza dei 200 segnali comuni coincidono (tolleranza numerica 1e-12).
- Il nuovo dataset aggiunge soltanto dieci segnali per ciascuno dei primi tre scenari; gli altri sette scenari restano identici.
- I due esperimenti sono quindi campioni annidati, non repliche indipendenti.

## F1 complessivo: media per segnale

| Tool | 200 segnali | 230 segnali | Differenza in punti percentuali |
|---|---:|---:|---:|
| NeuroKit2 | 0.6701 | 0.6921 | +2.20 |
| Ledalab TTP | 0.5325 | 0.5555 | +2.30 |
| Ledalab CDA | 0.3288 | 0.3489 | +2.01 |

Gli scenari puliti passano da 60/200 = 30,00% a 90/230 = 39,13% del campione. Poiché questi scenari sono più facili per i tool, il confronto delle medie complessive risente del cambiamento della composizione.

## F1 dando uguale peso ai dieci scenari

Per ciascun tool: media aritmetica delle dieci medie F1 per scenario, con peso 1/10 per scenario.

| Tool | 200 segnali | 230 segnali | Differenza in punti percentuali |
|---|---:|---:|---:|
| NeuroKit2 | 0.6701 | 0.6743 | +0.42 |
| Ledalab TTP | 0.5325 | 0.5336 | +0.11 |
| Ledalab CDA | 0.3288 | 0.3271 | -0.18 |

Il cambiamento è molto piccolo quando gli scenari mantengono lo stesso peso. Questa è una descrizione della sensibilità alla composizione, non un test di significatività.

## Primi tre scenari: F1 medio

| Scenario | Tool | 20 segnali | 30 segnali | Differenza in punti percentuali |
|---|---|---:|---:|---:|
| SCN_001_PULITO | NeuroKit2 | 0.8208 | 0.8268 | +0.60 |
| SCN_001_PULITO | Ledalab TTP | 0.6938 | 0.6829 | -1.08 |
| SCN_001_PULITO | Ledalab CDA | 0.5198 | 0.5123 | -0.75 |
| SCN_002_POCHI_SCR | NeuroKit2 | 0.8275 | 0.8302 | +0.27 |
| SCN_002_POCHI_SCR | Ledalab TTP | 0.6884 | 0.7199 | +3.15 |
| SCN_002_POCHI_SCR | Ledalab CDA | 0.2966 | 0.3359 | +3.93 |
| SCN_003_MOLTI_SCR | NeuroKit2 | 0.7406 | 0.7743 | +3.37 |
| SCN_003_MOLTI_SCR | Ledalab TTP | 0.7124 | 0.7023 | -1.01 |
| SCN_003_MOLTI_SCR | Ledalab CDA | 0.6856 | 0.6361 | -4.95 |

La maggiore variazione F1 per scenario è CDA nello scenario con molte SCR: -4,95 punti percentuali. CDA con poche SCR aumenta di 3,93 punti; NeuroKit2 con molte SCR aumenta di 3,37 punti. La graduatoria resta invariata. Negli altri sette scenari le metriche sono identiche.

## Precisione, richiamo ed errori

Le seguenti grandezze sono medie aritmetiche delle metriche per segnale, escludendo i valori SQL NULL. Gli errori sono calcolati sui soli match; le ampiezze conservano le definizioni native dei tool.

| Tool | Metrica | 200 segnali | 230 segnali |
|---|---|---:|---:|
| NeuroKit2 | Precisione | 0.6685 | 0.6966 |
| NeuroKit2 | Recall | 0.7539 | 0.7625 |
| NeuroKit2 | MAE picco (s) | 0.1962 | 0.1941 |
| NeuroKit2 | RMSE picco (s) | 0.2296 | 0.2274 |
| NeuroKit2 | MAE ampiezza (µS) | 0.1347 | 0.1247 |
| NeuroKit2 | RMSE ampiezza (µS) | 0.1748 | 0.1620 |
| Ledalab TTP | Precisione | 0.5200 | 0.5511 |
| Ledalab TTP | Recall | 0.7014 | 0.6995 |
| Ledalab TTP | MAE picco (s) | 0.2030 | 0.2035 |
| Ledalab TTP | RMSE picco (s) | 0.2406 | 0.2417 |
| Ledalab TTP | MAE ampiezza (µS) | 0.2453 | 0.2497 |
| Ledalab TTP | RMSE ampiezza (µS) | 0.3958 | 0.4191 |
| Ledalab CDA | Precisione | 0.2293 | 0.2469 |
| Ledalab CDA | Recall | 0.8828 | 0.8683 |
| Ledalab CDA | MAE picco (s) | 0.1841 | 0.1861 |
| Ledalab CDA | RMSE picco (s) | 0.2009 | 0.2037 |
| Ledalab CDA | MAE ampiezza (µS) | 0.1396 | 0.1369 |
| Ledalab CDA | RMSE ampiezza (µS) | 0.1887 | 0.1846 |

Gli errori temporali medi cambiano di circa 0,5–2,1 ms. Il MAE di ampiezza passa da 0,135 a 0,125 µS per NeuroKit2, da 0,245 a 0,250 µS per TTP e da 0,140 a 0,137 µS per CDA. Questi confronti complessivi risentono anch’essi dei diversi pesi degli scenari.

## Tempi di elaborazione: variazione rilevante

| Tool | Media 200 segnali (ms) | Media 230 segnali (ms) |
|---|---:|---:|
| NeuroKit2 | 18.24 | 18.68 |
| Ledalab TTP | 0.89 | 1.14 |
| Ledalab CDA | 422.86 | 1039.19 |

Il tempo CDA aumenta molto. Anche limitandosi agli stessi 200 segnali, la media passa da 422,86 a 1106,56 ms e la mediana da 388,75 a 918,18 ms. La differenza non può quindi essere spiegata soltanto dall’aggiunta di 30 segnali. I JSON CDA ispezionati riportano in entrambi i casi `timing_scope=signal_processing_only`; l’aumento non è presentabile come un effetto del maggior numero di segnali. La causa non è stabilita da questo confronto: per un confronto prestazionale dei tempi servono ripetizioni in condizioni di esecuzione controllate.

## Interpretazione per la tesi

Il dataset ampliato conferma la graduatoria dei tool. Le medie F1 nei tre scenari puliti si aggiornano con dieci realizzazioni aggiuntive, mentre gli altri scenari non forniscono nuove osservazioni. L’aumento dell’F1 medio globale non dimostra un miglioramento dei tool: dipende prevalentemente dalla maggiore quota di segnali puliti. Per confrontare equamente questi due disegni sperimentali è utile riportare le metriche per scenario e la media che assegna uguale peso ai dieci scenari.
