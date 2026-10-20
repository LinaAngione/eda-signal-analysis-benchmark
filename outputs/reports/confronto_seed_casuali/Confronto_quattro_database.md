# Confronto dei quattro esperimenti EDA

Analisi del 19 ottobre 2026. I database precedenti da 100, 200 e 230 segnali sono stati letti senza modifiche. Nel nuovo database sono state aggiunte le analisi NeuroKit2 e Ledalab TTP/CDA, con matching uno a uno Liu–Haralick e tolleranza inclusiva 0,5 s.

## Interpretazione

Il nuovo campione conferma la graduatoria complessiva NeuroKit2 > Ledalab TTP > Ledalab CDA. NeuroKit2 ha il F1 medio maggiore in tutti i dieci scenari anche con i nuovi seed. Nei due esperimenti da 230, il F1 medio varia di +1,04 punti percentuali per NeuroKit2, -1,68 per TTP e +0,89 per CDA.

Le differenze sono contenute nelle medie globali, ma alcune medie per scenario variano di circa 8–10 punti percentuali: TTP con alta densita di artefatti sale da 0,524 a 0,620, TTP con rumore basso scende da 0,745 a 0,668, e NeuroKit2 con molte SCR e contaminazione alta sale da 0,436 a 0,526. Nello scenario con alta densita di artefatti, NeuroKit2 e TTP sono quasi pari nel nuovo campione (0,623 e 0,620).

CDA conserva il recall medio maggiore (0,876), ma la precisione media rimane bassa (0,256), coerentemente con molti falsi positivi. NeuroKit2 mantiene un equilibrio migliore fra precisione (0,700) e recall (0,784). Queste conclusioni sono descrittive; un singolo nuovo campione non quantifica da solo l'incertezza dei risultati.

## Campioni e comparabilità

| Esperimento | Segnali | Eventi SCR GT | Segnali nei primi tre scenari | Segnali negli altri scenari |
|---|---:|---:|---|---|
| 100 | 100 | 1160 | 10, 10, 10 | 10, 10, 10, 10, 10, 10, 10 |
| 200 | 200 | 2320 | 20, 20, 20 | 20, 20, 20, 20, 20, 20, 20 |
| 230 precedenti | 230 | 2690 | 30, 30, 30 | 20, 20, 20, 20, 20, 20, 20 |
| 230 casuali | 230 | 2593 | 30, 30, 30 | 20, 20, 20, 20, 20, 20, 20 |

I database precedenti condividono segnali e non costituiscono tre repliche indipendenti. Il nuovo database usa nuovi seed salvati e non contiene segnali identici a quelli precedenti. I due esperimenti da 230 hanno lo stesso numero di segnali per scenario: sono il confronto piu diretto per osservare le variazioni associate a una nuova realizzazione casuale.

Le configurazioni dei tool (versioni, algoritmi, frequenze, parametri e definizioni di picco e ampiezza) coincidono in tutti e quattro gli esperimenti.

## F1 medio sui segnali

| Tool | 100 | 200 | 230 precedenti | 230 casuali | Differenza casuali − precedenti (punti percentuali) |
|---|---:|---:|---:|---:|---:|
| NeuroKit2 | 0.6669 | 0.6701 | 0.6921 | 0.7025 | +1.04 |
| Ledalab TTP | 0.5273 | 0.5325 | 0.5555 | 0.5387 | -1.68 |
| Ledalab CDA | 0.3278 | 0.3288 | 0.3489 | 0.3579 | +0.89 |

![F1 medio nei quattro esperimenti](C:/Users/linaa/Desktop/Uni/Tesi/EDA/eda-signal-analysis-benchmark/outputs/reports/confronto_seed_casuali/Confronto_F1.png)

## Media F1 con uguale peso a ciascuno scenario

| Tool | 100 | 200 | 230 precedenti | 230 casuali |
|---|---:|---:|---:|---:|
| NeuroKit2 | 0.6669 | 0.6701 | 0.6743 | 0.6855 |
| Ledalab TTP | 0.5273 | 0.5325 | 0.5336 | 0.5178 |
| Ledalab CDA | 0.3278 | 0.3288 | 0.3271 | 0.3332 |

Questa media assegna peso 1/10 a ognuno dei dieci scenari, dopo aver calcolato la media per segnale entro lo scenario. Evita che il maggior peso degli scenari puliti nei dataset da 230 alteri il confronto con i dataset da 100 e 200.

## Altre metriche medie per segnale

| Tool | Metrica | 100 | 200 | 230 precedenti | 230 casuali |
|---|---|---:|---:|---:|---:|
| NeuroKit2 | Precisione / PPV | 0.6610 | 0.6685 | 0.6966 | 0.6998 |
| NeuroKit2 | Recall | 0.7615 | 0.7539 | 0.7625 | 0.7835 |
| NeuroKit2 | MAE picco (s) | 0.1983 | 0.1962 | 0.1941 | 0.1925 |
| NeuroKit2 | RMSE picco (s) | 0.2311 | 0.2296 | 0.2274 | 0.2272 |
| NeuroKit2 | MAE ampiezza (µS) | 0.1349 | 0.1347 | 0.1247 | 0.1243 |
| NeuroKit2 | RMSE ampiezza (µS) | 0.1738 | 0.1748 | 0.1620 | 0.1593 |
| NeuroKit2 | MAE conteggio SCR | 7.7900 | 7.4250 | 6.7435 | 5.8000 |
| Ledalab TTP | Precisione / PPV | 0.5091 | 0.5200 | 0.5511 | 0.5379 |
| Ledalab TTP | Recall | 0.6972 | 0.7014 | 0.6995 | 0.6849 |
| Ledalab TTP | MAE picco (s) | 0.1980 | 0.2030 | 0.2035 | 0.2118 |
| Ledalab TTP | RMSE picco (s) | 0.2364 | 0.2406 | 0.2417 | 0.2491 |
| Ledalab TTP | MAE ampiezza (µS) | 0.2767 | 0.2453 | 0.2497 | 0.2286 |
| Ledalab TTP | RMSE ampiezza (µS) | 0.4570 | 0.3958 | 0.4191 | 0.3554 |
| Ledalab TTP | MAE conteggio SCR | 19.7800 | 20.1000 | 17.7739 | 17.8783 |
| Ledalab CDA | Precisione / PPV | 0.2285 | 0.2293 | 0.2469 | 0.2558 |
| Ledalab CDA | Recall | 0.8903 | 0.8828 | 0.8683 | 0.8758 |
| Ledalab CDA | MAE picco (s) | 0.1854 | 0.1841 | 0.1861 | 0.1832 |
| Ledalab CDA | RMSE picco (s) | 0.2022 | 0.2009 | 0.2037 | 0.2009 |
| Ledalab CDA | MAE ampiezza (µS) | 0.1409 | 0.1396 | 0.1369 | 0.1526 |
| Ledalab CDA | RMSE ampiezza (µS) | 0.1903 | 0.1887 | 0.1846 | 0.1956 |
| Ledalab CDA | MAE conteggio SCR | 66.2900 | 65.3350 | 58.7174 | 58.9174 |

## F1 per scenario: tutti i dataset

| Scenario | Tool | 100 | 200 | 230 precedenti | 230 casuali | Differenza fra i due 230 (punti percentuali) |
|---|---|---:|---:|---:|---:|---:|
| SCN_001_PULITO | NeuroKit2 | 0.8172 | 0.8208 | 0.8268 | 0.8575 | +3.07 |
| SCN_001_PULITO | Ledalab TTP | 0.7499 | 0.6938 | 0.6829 | 0.6688 | -1.41 |
| SCN_001_PULITO | Ledalab CDA | 0.6725 | 0.5198 | 0.5123 | 0.5636 | +5.13 |
| SCN_002_POCHI_SCR | NeuroKit2 | 0.8097 | 0.8275 | 0.8302 | 0.7909 | -3.92 |
| SCN_002_POCHI_SCR | Ledalab TTP | 0.6674 | 0.6884 | 0.7199 | 0.6727 | -4.73 |
| SCN_002_POCHI_SCR | Ledalab CDA | 0.2016 | 0.2966 | 0.3359 | 0.3437 | +0.78 |
| SCN_003_MOLTI_SCR | NeuroKit2 | 0.7436 | 0.7406 | 0.7743 | 0.7986 | +2.43 |
| SCN_003_MOLTI_SCR | Ledalab TTP | 0.6768 | 0.7124 | 0.7023 | 0.6924 | -0.99 |
| SCN_003_MOLTI_SCR | Ledalab CDA | 0.6535 | 0.6856 | 0.6361 | 0.6602 | +2.41 |
| SCN_004_RUMORE_BASSO | NeuroKit2 | 0.8355 | 0.8542 | 0.8542 | 0.8337 | -2.06 |
| SCN_004_RUMORE_BASSO | Ledalab TTP | 0.7300 | 0.7454 | 0.7454 | 0.6678 | -7.77 |
| SCN_004_RUMORE_BASSO | Ledalab CDA | 0.1873 | 0.1989 | 0.1989 | 0.2004 | +0.14 |
| SCN_005_RUMORE_ALTO | NeuroKit2 | 0.3198 | 0.3284 | 0.3284 | 0.3469 | +1.85 |
| SCN_005_RUMORE_ALTO | Ledalab TTP | 0.2047 | 0.2075 | 0.2075 | 0.1957 | -1.18 |
| SCN_005_RUMORE_ALTO | Ledalab CDA | 0.1411 | 0.1442 | 0.1442 | 0.1347 | -0.96 |
| SCN_006_BASSA_DENSITA_ARTEFATTI | NeuroKit2 | 0.7932 | 0.7727 | 0.7727 | 0.8195 | +4.68 |
| SCN_006_BASSA_DENSITA_ARTEFATTI | Ledalab TTP | 0.6308 | 0.6376 | 0.6376 | 0.6384 | +0.08 |
| SCN_006_BASSA_DENSITA_ARTEFATTI | Ledalab CDA | 0.4792 | 0.4897 | 0.4897 | 0.5232 | +3.35 |
| SCN_007_ALTA_DENSITA_ARTEFATTI | NeuroKit2 | 0.5864 | 0.6070 | 0.6070 | 0.6234 | +1.64 |
| SCN_007_ALTA_DENSITA_ARTEFATTI | Ledalab TTP | 0.5401 | 0.5245 | 0.5245 | 0.6203 | +9.58 |
| SCN_007_ALTA_DENSITA_ARTEFATTI | Ledalab CDA | 0.4549 | 0.4686 | 0.4686 | 0.4596 | -0.91 |
| SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA | NeuroKit2 | 0.7819 | 0.8012 | 0.8012 | 0.8059 | +0.47 |
| SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA | Ledalab TTP | 0.6694 | 0.7265 | 0.7265 | 0.6556 | -7.09 |
| SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA | Ledalab CDA | 0.1880 | 0.1933 | 0.1933 | 0.1863 | -0.70 |
| SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA | NeuroKit2 | 0.5182 | 0.5121 | 0.5121 | 0.4526 | -5.96 |
| SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA | Ledalab TTP | 0.1416 | 0.1423 | 0.1423 | 0.1062 | -3.62 |
| SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA | Ledalab CDA | 0.0779 | 0.0774 | 0.0774 | 0.0555 | -2.19 |
| SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA | NeuroKit2 | 0.4630 | 0.4364 | 0.4364 | 0.5261 | +8.97 |
| SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA | Ledalab TTP | 0.2622 | 0.2470 | 0.2470 | 0.2602 | +1.32 |
| SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA | Ledalab CDA | 0.2216 | 0.2141 | 0.2141 | 0.2046 | -0.95 |

Le maggiori variazioni fra i due dataset da 230 sono:

- Ledalab TTP, SCN_007_ALTA_DENSITA_ARTEFATTI: +9.58 punti percentuali di F1.
- NeuroKit2, SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA: +8.97 punti percentuali di F1.
- Ledalab TTP, SCN_004_RUMORE_BASSO: -7.77 punti percentuali di F1.
- Ledalab TTP, SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA: -7.09 punti percentuali di F1.
- NeuroKit2, SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA: -5.96 punti percentuali di F1.
- Ledalab CDA, SCN_001_PULITO: +5.13 punti percentuali di F1.

## Graduatorie

- 100: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- 200: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- 230 precedenti: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- 230 casuali: NeuroKit2 > Ledalab TTP > Ledalab CDA.

Vincitore F1 per scenario nel nuovo campione:

- SCN_001_PULITO: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_002_POCHI_SCR: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_003_MOLTI_SCR: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_004_RUMORE_BASSO: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_005_RUMORE_ALTO: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_006_BASSA_DENSITA_ARTEFATTI: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_007_ALTA_DENSITA_ARTEFATTI: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_008_CONTAMINAZIONE_LIEVE_COMBINATA: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_009_POCHI_SCR_CONTAMINAZIONE_ALTA: NeuroKit2 > Ledalab TTP > Ledalab CDA.
- SCN_010_MOLTI_SCR_CONTAMINAZIONE_ALTA: NeuroKit2 > Ledalab TTP > Ledalab CDA.

## Tempi registrati

| Tool | Media 100 (ms) | Media 200 (ms) | Media 230 precedenti (ms) | Media 230 casuali (ms) |
|---|---:|---:|---:|---:|
| NeuroKit2 | 21.04 | 18.24 | 18.68 | 34.99 |
| Ledalab TTP | 8.32 | 0.89 | 1.14 | 0.81 |
| Ledalab CDA | 1013.49 | 422.86 | 1039.19 | 1383.51 |

I tempi sono misure di esecuzioni distinte. Non consentono, da soli, di attribuire una differenza al campionamento o alla quantita dei segnali: risentono anche delle condizioni di esecuzione. Per conclusioni sulle prestazioni temporali servono ripetizioni in condizioni controllate.

## Definizioni e limiti

- Le metriche di ogni segnale sono lette dalla vista SQL vista_metriche_valutazione. Il confronto per scenario e complessivo usa medie aritmetiche dei valori definiti, non la formula F1 applicata alle medie di precisione e recall.
- Precisione = TP/(TP+FP); recall = TP/(TP+FN); F1 = 2TP/(2TP+FP+FN). Un denominatore zero produce NULL, escluso dalla sola media di quella metrica.
- MAE e RMSE del picco e dell’ampiezza si riferiscono ai soli eventi abbinati, con differenza tool meno GT. Qui si mediano le metriche per segnale; non si raggruppano tutti i match in un unico calcolo.
- Il MAE del conteggio e la media di abs(numero_eventi_tool − numero_eventi_gt), con peso uguale per segnale.
- Le ampiezze sono quelle native: SCR_Amplitude (NeuroKit2), trough2peakAnalysis.amp (TTP), analysis.amp (CDA). La comune unita µS non elimina le differenze fra le definizioni.
- Il nuovo campione include una realizzazione senza SCR. Non viene scartata; le metriche non definite sono escluse dalla rispettiva media. Le numerosita effettive sono riportate sotto.
- Questi sono confronti descrittivi: una differenza osservata non e, da sola, prova di significativita statistica o di validita su segnali reali.

| Tool nuovo dataset | N F1 | N precisione | N recall | N MAE picco | N MAE ampiezza |
|---|---:|---:|---:|---:|---:|
| NeuroKit2 | 230 | 230 | 229 | 229 | 229 |
| Ledalab TTP | 230 | 230 | 229 | 227 | 227 |
| Ledalab CDA | 230 | 230 | 229 | 227 | 227 |

## Fonti e verifiche

- C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\prototype\eda_dataset.sqlite3
- C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\200_segnali\eda_dataset.sqlite3
- C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\230_segnali\eda_dataset.sqlite3
- C:\Users\linaa\Desktop\Uni\Tesi\EDA\eda-signal-analysis-benchmark\data\generated\230_segnali_seed_casuali\eda_dataset.sqlite3

Tre configurazioni per segnale; tutte le esecuzioni e le valutazioni previste sono complete. Controlli di integrita SQLite e chiavi esterne superati. Le impronte SHA-256 dei tre database precedenti sono invariate; le quattro tabelle originarie dei segnali e della ground truth del nuovo dataset sono invariate.
