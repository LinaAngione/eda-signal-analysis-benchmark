# Confronto delle ampiezze SCR nei quattro esperimenti

Confronto del 19 ottobre 2026. Stesse configurazioni native e matching a 0,5 s. Database letti in sola lettura.

## Risultato

Con uguale peso per segnale, NeuroKit2 mantiene il MAE di ampiezza piu basso e cambia pochissimo fra i due esperimenti da 230. TTP riduce MAE e RMSE; CDA aumenta entrambi, con un peggioramento marcato nello scenario con poche SCR. Le differenze dipendono dal nuovo campione: gli algoritmi e i parametri non sono cambiati.

La graduatoria dipende anche dall’aggregazione: considerando tutti i singoli match, CDA aveva MAE minore di NeuroKit2 nei dataset precedenti, mentre nel nuovo i due MAE sono quasi uguali (0,1230 e 0,1234 µS). Non e corretto attribuire un unico primato delle ampiezze senza specificare aggregazione e metrica.

## Medie delle metriche per segnale

Per ogni segnale, MAE, RMSE e bias si calcolano sui match salvati. Si fa poi la media aritmetica dei valori definiti fra i segnali, dando lo stesso peso a ogni segnale. I segnali senza match hanno NULL e sono esclusi dalla rispettiva media. Unita: µS.

| Tool | Metrica | 100 | 200 | 230 precedenti | 230 casuali |
|---|---|---:|---:|---:|---:|
| NeuroKit2 | MAE | 0.1349 | 0.1347 | 0.1247 | 0.1243 |
| NeuroKit2 | RMSE | 0.1738 | 0.1748 | 0.1620 | 0.1593 |
| NeuroKit2 | BIAS | -0.0893 | -0.0897 | -0.0832 | -0.0859 |
| Ledalab TTP | MAE | 0.2767 | 0.2453 | 0.2497 | 0.2286 |
| Ledalab TTP | RMSE | 0.4570 | 0.3958 | 0.4191 | 0.3554 |
| Ledalab TTP | BIAS | 0.1501 | 0.1173 | 0.1244 | 0.1166 |
| Ledalab CDA | MAE | 0.1409 | 0.1396 | 0.1369 | 0.1526 |
| Ledalab CDA | RMSE | 0.1903 | 0.1887 | 0.1846 | 0.1956 |
| Ledalab CDA | BIAS | 0.0971 | 0.0937 | 0.0897 | 0.0946 |

Fra i due esperimenti da 230:

- NeuroKit2: MAE -0.34%; media RMSE -1.64%.
- Ledalab TTP: MAE -8.45%; media RMSE -15.22%.
- Ledalab CDA: MAE +11.54%; media RMSE +5.94%.

Il bias e tool meno GT: NeuroKit2 tende a sottostimare, TTP e CDA tendono a sovrastimare nelle medie complessive. Il segno complessivo non implica lo stesso comportamento in ogni scenario o evento.

## Tutti i singoli match: confronto per evento

Qui ogni match ha peso 1. MAE = media(|tool−GT|); RMSE = radice(media((tool−GT)^2)); bias = media(tool−GT). Questi risultati non coincidono in generale con le medie per segnale.

| Esperimento | Tool | Match con ampiezza valida | MAE (µS) | RMSE (µS) | Bias (µS) |
|---|---|---:|---:|---:|---:|
| 100 | NeuroKit2 | 833 | 0.1388 | 0.2246 | -0.0901 |
| 100 | Ledalab TTP | 797 | 0.2375 | 0.5763 | 0.0960 |
| 100 | Ledalab CDA | 1075 | 0.1252 | 0.2319 | 0.0851 |
| 200 | NeuroKit2 | 1657 | 0.1377 | 0.2259 | -0.0922 |
| 200 | Ledalab TTP | 1603 | 0.2197 | 0.5222 | 0.0753 |
| 200 | Ledalab CDA | 2114 | 0.1218 | 0.2256 | 0.0773 |
| 230 precedenti | NeuroKit2 | 1948 | 0.1269 | 0.2114 | -0.0849 |
| 230 precedenti | Ledalab TTP | 1844 | 0.2251 | 0.5702 | 0.0835 |
| 230 precedenti | Ledalab CDA | 2406 | 0.1183 | 0.2207 | 0.0744 |
| 230 casuali | NeuroKit2 | 1944 | 0.1230 | 0.1986 | -0.0855 |
| 230 casuali | Ledalab TTP | 1758 | 0.1957 | 0.4571 | 0.0692 |
| 230 casuali | Ledalab CDA | 2324 | 0.1234 | 0.2357 | 0.0758 |

## Bland–Altman complessivo sui singoli match: confronto fra i due 230

| Tool | Bias precedente | Bias nuovo | Limiti precedenti | Limiti nuovi |
|---|---:|---:|---|---|
| NeuroKit2 | -0.0849 | -0.0855 | [-0.4644; 0.2946] | [-0.4368; 0.2657] |
| Ledalab TTP | 0.0835 | 0.0692 | [-1.0220; 1.1890] | [-0.8164; 0.9548] |
| Ledalab CDA | 0.0744 | 0.0758 | [-0.3329; 0.4817] | [-0.3617; 0.5133] |

I limiti sono bias ± 1,96 DS, con DS delle differenze e divisore N. Sono descrittivi: i match dello stesso segnale sono correlati e gli scenari qui sono mescolati. I limiti non sono intervalli di confidenza e non correggono le osservazioni ripetute. NeuroKit2 restringe la dispersione; TTP la riduce ma mantiene limiti ampi; CDA mostra un lieve allargamento.

## MAE e bias per scenario: i due esperimenti da 230

| Scenario | Tool | MAE precedente | MAE nuovo | Bias precedente | Bias nuovo |
|---|---|---:|---:|---:|---:|
| SCN_001_PULITO | NeuroKit2 | 0.0613 | 0.0580 | -0.0384 | -0.0307 |
| SCN_001_PULITO | Ledalab TTP | 0.3132 | 0.3019 | 0.2056 | 0.2052 |
| SCN_001_PULITO | Ledalab CDA | 0.1409 | 0.1261 | 0.0912 | 0.0868 |
| SCN_002_POCHI_SCR | NeuroKit2 | 0.0330 | 0.0425 | -0.0289 | -0.0303 |
| SCN_002_POCHI_SCR | Ledalab TTP | 0.2521 | 0.3439 | 0.1851 | 0.2621 |
| SCN_002_POCHI_SCR | Ledalab CDA | 0.1064 | 0.2712 | 0.0781 | 0.2059 |
| SCN_003_MOLTI_SCR | NeuroKit2 | 0.0851 | 0.0770 | -0.0430 | -0.0452 |
| SCN_003_MOLTI_SCR | Ledalab TTP | 0.2659 | 0.2107 | 0.1285 | 0.0948 |
| SCN_003_MOLTI_SCR | Ledalab CDA | 0.1074 | 0.1033 | 0.0664 | 0.0703 |
| SCN_004_RUMORE_BASSO | NeuroKit2 | 0.0968 | 0.1101 | -0.0654 | -0.0876 |
| SCN_004_RUMORE_BASSO | Ledalab TTP | 0.2145 | 0.1499 | 0.1225 | 0.0465 |
| SCN_004_RUMORE_BASSO | Ledalab CDA | 0.0788 | 0.0832 | 0.0202 | -0.0239 |
| SCN_005_RUMORE_ALTO | NeuroKit2 | 0.2415 | 0.2499 | -0.2361 | -0.2468 |
| SCN_005_RUMORE_ALTO | Ledalab TTP | 0.1578 | 0.1421 | -0.0354 | -0.0082 |
| SCN_005_RUMORE_ALTO | Ledalab CDA | 0.1533 | 0.1446 | 0.1030 | 0.0806 |
| SCN_006_BASSA_DENSITA_ARTEFATTI | NeuroKit2 | 0.0674 | 0.0623 | -0.0144 | -0.0185 |
| SCN_006_BASSA_DENSITA_ARTEFATTI | Ledalab TTP | 0.3261 | 0.3518 | 0.2359 | 0.2589 |
| SCN_006_BASSA_DENSITA_ARTEFATTI | Ledalab CDA | 0.1310 | 0.1409 | 0.1112 | 0.0987 |
| SCN_007_ALTA_DENSITA_ARTEFATTI | NeuroKit2 | 0.1172 | 0.0905 | 0.0213 | 0.0165 |
| SCN_007_ALTA_DENSITA_ARTEFATTI | Ledalab TTP | 0.2776 | 0.2347 | 0.2013 | 0.1337 |
| SCN_007_ALTA_DENSITA_ARTEFATTI | Ledalab CDA | 0.1739 | 0.1839 | 0.1522 | 0.1649 |
| SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA | NeuroKit2 | 0.0893 | 0.1410 | -0.0440 | -0.0710 |
| SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA | Ledalab TTP | 0.1897 | 0.1707 | 0.0974 | 0.0721 |
| SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA | Ledalab CDA | 0.0638 | 0.1118 | 0.0418 | 0.0263 |
| SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA | NeuroKit2 | 0.2666 | 0.2302 | -0.2106 | -0.2204 |
| SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA | Ledalab TTP | 0.2143 | 0.1095 | 0.0563 | 0.0486 |
| SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA | Ledalab CDA | 0.2014 | 0.1054 | 0.1241 | 0.0631 |
| SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA | NeuroKit2 | 0.2866 | 0.2847 | -0.2423 | -0.2077 |
| SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA | Ledalab TTP | 0.2464 | 0.1913 | -0.0197 | -0.0425 |
| SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA | Ledalab CDA | 0.2308 | 0.2369 | 0.1221 | 0.1371 |

In CDA, nello scenario con poche SCR, il MAE medio per segnale sale da 0,1064 a 0,2712 µS. La mediana sale da 0,0402 a 0,1237 µS e nel nuovo campione alcuni segnali con uno o due match hanno MAE vicino o superiore a 1 µS: non e quindi soltanto una differenza trascurabile nella media globale.

## Interpretazione delle ampiezze

- Riferimento: ampiezza teorica della singola SCR EDArt.
- NeuroKit2: SCR_Amplitude; TTP: trough2peakAnalysis.amp; CDA: analysis.amp.
- Si confrontano definizioni native, non ampiezze armonizzate: l’unita µS comune non le rende grandezze perfettamente equivalenti.
- L’analisi usa solo eventi abbinati entro 0,5 s. Non misura l’ampiezza degli eventi mancati o dei falsi positivi; un MAE inferiore non implica automaticamente un rilevamento migliore. I tool non hanno necessariamente abbinato gli stessi eventi.
- MAE e RMSE piu bassi indicano minore disaccordo rispetto alla GT sugli eventi considerati; il bias descrive il verso medio dell’errore.
- I database da 100, 200 e 230 precedenti condividono segnali. Il nuovo dataset usa una nuova estrazione; non sono stati eseguiti test di significativita.

## Fonti

C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\prototype\eda_dataset.sqlite3
C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\200_segnali\eda_dataset.sqlite3
C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\230_segnali\eda_dataset.sqlite3
C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\230_segnali_seed_casuali\eda_dataset.sqlite3
