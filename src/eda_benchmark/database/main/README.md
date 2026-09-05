# Database dei risultati dei tool

Questa cartella contiene l'estensione **non distruttiva** del database dei 100
segnali sintetici. Lo schema di base non viene eliminato o ricreato: vengono
aggiunte le tabelle necessarie a eseguire e confrontare, per ora, Ledalab e
NeuroKit2.

## Ambito attuale

Il confronto usa soltanto:

- campione del picco SCR, indicizzato da zero;
- ampiezza della singola SCR, normalizzata in microSiemens (`uS`).

L'onset ground truth rimane nel dataset sintetico per un eventuale uso futuro,
ma non compare in `evento_scr_tool`, nel matching o nelle metriche attuali.

## Struttura

- `tool_eda`: anagrafica stabile di Ledalab e NeuroKit2;
- `configurazione_tool`: versione, algoritmo, frequenza, nomi degli output,
  definizione dell'ampiezza, parametri e ambiente;
- `esecuzione_tool`: applicazione di una configurazione a un segnale e tempo di
  esecuzione;
- `evento_scr_tool`: picco e ampiezza restituiti dal tool;
- `configurazione_valutazione`: tolleranza sul picco e strategia di matching;
- `valutazione_esecuzione`: valutazione di una singola esecuzione;
- `abbinamento_evento`: coppie uno-a-uno tra ground truth e tool, cioe' i veri
  positivi.

I falsi positivi e i falsi negativi sono gli eventi non abbinati. Le viste
`vista_confronto_eventi` e `vista_metriche_valutazione` calcolano gli errori
evento-per-evento e le metriche aggregate senza duplicare valori derivati.

L'errore con segno e' sempre definito come `tool - ground truth`.

## Scelte da fissare prima del matching

Lo schema non inserisce una tolleranza predefinita. Prima della valutazione
occorre registrare esplicitamente:

1. la tolleranza temporale del picco in secondi;
2. la strategia di matching uno-a-uno;
3. la definizione di ampiezza adottata da ciascuna configurazione del tool.

In particolare, non bisogna assumere che `SCR_Amplitude` di NeuroKit2 e
`amp_ttp` di Ledalab coincidano automaticamente con l'ampiezza teorica di
EDArt: la relazione va documentata e verificata sperimentalmente.

## Comandi

Dal root del progetto:

```powershell
python src/eda_benchmark/database/main/init_tool_database.py
python src/eda_benchmark/database/main/validate_tool_database.py
```

Entrambi i comandi accettano `--database` per indicare un file SQLite diverso.
L'inizializzazione e' idempotente e conserva le quattro tabelle e tutte le
righe del dataset sintetico.
