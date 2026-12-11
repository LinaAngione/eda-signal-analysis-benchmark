# Esperimento definitivo della tesi

230 segnali sintetici EDArt: 30 per S01–S03 e 20 per S04–S10, 120 s a 32 Hz.
2.593 eventi SCR ground truth, inclusa una realizzazione senza SCR.
Ogni generazione conserva il proprio seed casuale a 32 bit.

Database operativo: `eda_dataset_230.sqlite3`.
Vettori in `signals/`, immagini in `plots/`, ground truth in `Ground_Truth_SCR.xlsx`.
Tre configurazioni (NeuroKit2, Ledalab TTP e CDA), 690 esecuzioni e valutazioni.
Matching Liu–Haralick inclusivo ±0,5 s. Ampiezze native conservate, eventualmente NULL.

Questa cartella contiene il dataset originale utilizzato nelle analisi della tesi.
Il database, i segnali NPZ, le immagini e l'Excel GT sono pubblicati senza rigenerarli.
L'Excel GT e `impostazioni_dataset.json` conservano i nomi storici dei campi;
i valori degli eventi GT nell'Excel coincidono con quelli del database.
Per schema e percorsi attuali fare riferimento al database e alla
[documentazione dello schema](../../../docs/schema_database.md).

I 690 JSON dei risultati dei tool, referenziati da `tool_execution.output_path`,
sono inclusi in [`outputs/tool_outputs/eda_dataset_230/`](../../../outputs/tool_outputs/eda_dataset_230/).
Le loro indicazioni `batch_log` sono percorsi storici dei log MATLAB sulla macchina
dell'esperimento: i log non sono inclusi e non servono per validare i dati o
generare i report. L'ambito di misura dei tempi è conservato nei JSON.

Per installazione, validazione e report vedere il [README principale](../../../README.md).
