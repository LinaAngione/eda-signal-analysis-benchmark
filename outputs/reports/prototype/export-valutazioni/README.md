# Valutazioni del benchmark

`valutazioni.csv`, aggiornato il 5 ottobre 2026, contiene 300 valutazioni:

| id_config_tool | Configurazione | Segnali |
|---|---|---:|
| 1 | NeuroKit2 0.2.13, highpass e picchi neurokit | 100 |
| 2 | Ledalab 3.49, TTP | 100 |
| 3 | Ledalab 3.49, CDA | 100 |

Ogni riga rappresenta una valutazione su un segnale. TTP e CDA hanno entrambi
`nome_tool=Ledalab` e si distinguono tramite `id_config_tool`.

Il matching e' ottimo uno-a-uno con tolleranza inclusiva di 0,5 s, equivalente
a 16 campioni a 32 Hz. Le metriche temporali e di ampiezza riguardano soltanto
le coppie abbinate; quando non vi sono abbinamenti restano vuote.

Le ampiezze mantengono le definizioni native dei tool. I relativi errori
descrivono l'accordo con l'ampiezza teorica EDArt secondo queste definizioni.
Un'eventuale armonizzazione costituisce un'analisi successiva separata.

`tempo_esecuzione_ms` misura per tutte le configurazioni la sola elaborazione
del segnale. Le 100 esecuzioni TTP escludono ora l'avvio di MATLAB, compreso il
segnale 41, aggiornato in 3.9271 ms. La nuova misura conserva gli eventi e gli
abbinamenti gia' valutati.

`valutazioni_v1.csv` e' un'esportazione storica e non rappresenta il benchmark
completo attuale. Per aggiornare il file corrente si usa
`src/eda_benchmark/evaluation/export_evaluations_csv.py`.
