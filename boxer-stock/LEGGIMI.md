# Boxer Stock – guida rapida

Dai al programma la lista dei ricambi di un lotto (BMW boxer 2 valvole, R45–R100).
Lui cerca su eBay.de ed eBay.it e ti dice, per ogni pezzo e per tutto il lotto:

- **quanto vale davvero** (spedizione compresa, nuovo/NOS separato dall'usato);
- **dove conviene venderlo** e a che prezzo mettere l'inserzione;
- **quanto ti resta in tasca** dopo spedizione, commissioni eBay, imballo e tempo;
- **quanto puoi pagare al massimo il lotto** e con quale offerta aprire la trattativa.

Il risultato è una pagina che si apre nel browser (anche dal telefono) e un file per Excel.

---

## 1. Installazione su Windows (una volta sola, 10 minuti)

1. **Installa Python.** Vai su <https://www.python.org/downloads/>, scarica l'ultima versione
   (va bene qualsiasi versione dalla 3.8 in su) e avviala.
   Nella prima schermata **spunta "Add python.exe to PATH"**, poi "Install Now".
2. **Copia la cartella `boxer-stock`** dove vuoi (per esempio in Documenti).
3. **Prova subito la demo:** doppio clic su **`avvia.bat`**, poi tasto **2**.
   La demo usa dati inventati, non serve internet né le chiavi eBay.
   Alla fine si apre il report nel browser.

Non serve installare altro: il programma usa solo ciò che c'è già in Python.

> Se Windows mostra "PC protetto da Windows" al primo avvio di `avvia.bat`: "Ulteriori informazioni" → "Esegui comunque".

---

## 2. Le chiavi eBay, passo per passo (gratis, una volta sola)

Servono per leggere gli annunci tramite il canale ufficiale di eBay.

1. Vai su <https://developer.ebay.com> → **Register** (in alto a destra).
   Compila il modulo (meglio con l'email dell'officina), accetta il contratto di licenza API e premi **Join**.
   L'approvazione arriva per email, di solito **entro un giorno lavorativo**.
2. Quando l'account è attivo, entra e apri **Application Keys** (<https://developer.ebay.com/my/keys>).
3. Scrivi un nome per l'applicazione (es. `boxer-stock`) e, nella colonna **Production** (non Sandbox),
   premi **Create a keyset**. Se chiede di confermare i tuoi dati, confermali.
4. Vedrai il messaggio **"Your Keyset is currently disabled"**: è normale.
   eBay chiede a tutti di dire come gestiscono le richieste di cancellazione degli account.
   Clicca il link del messaggio (o **Notifications** sotto il keyset di Production) e scegli una delle due strade:
   - **esenzione**: attiva *Not persisting eBay data*, scegli il motivo che ti corrisponde e premi **Submit**.
     Boxer Stock non salva dati personali (né nomi dei venditori né degli acquirenti): conserva solo numero
     d'annuncio, prezzo, spedizione, condizione e paese per lo storico dei prezzi. **La dichiarazione però la fai tu**:
     leggi le opzioni e scegli quella vera per te. eBay avverte che dichiarazioni sbagliate possono portare
     alla sospensione dell'account sviluppatore.
   - oppure **iscrizione alle notifiche**: richiede un indirizzo web che risponda a eBay. È più complicato; se ti serve, chiedi a chi ti segue il sito.
5. Torna su **Application Keys**: il keyset di Production ora è attivo. Copia:
   - **App ID (Client ID)**
   - **Cert ID (Client Secret)** – è una password, non darla a nessuno.
   (Il Dev ID non serve.)
6. Nella cartella `boxer-stock` copia `ebay_chiavi_ESEMPIO.txt`, rinomina la copia in **`ebay_chiavi.txt`**,
   aprila con il Blocco note e incolla i due valori:
   ```
   client_id=Mario-boxerst-PRD-1234abcd
   client_secret=PRD-abcd1234efgh5678
   ```
7. Doppio clic su `avvia.bat` → tasto **3** (Verifica le chiavi). Deve dire **"Chiavi valide"**.

Limite: eBay concede di norma 5.000 ricerche al giorno. Ogni riga del lotto ne usa 2–4.
Il programma si ferma da solo a 4.500 e rilanciare lo stesso lotto nelle 12 ore successive non ne consuma.

---

## 3. Uso quotidiano

### a) Prepara la lista del lotto: `codici.csv`

Apri `codici_esempio.csv` con Excel e salvalo con il nome **`codici.csv`**
(*File → Salva con nome → CSV (delimitato dal separatore di elenco)*). Una riga per pezzo:

| codice | descrizione | quantita | condizione |
|---|---|---|---|
| 11 12 1 335 060 | cilindro R90/6 | 2 | usato |
| | testata sinistra R90S | 1 | usato |
| | coppa olio R75/5 | 1 | nuovo |

- **codice**: il codice BMW a 11 cifre, con o senza spazi. Se non c'è, lascia vuoto.
- **descrizione**: in italiano, **sempre con il modello** (R90, R100RS, R75/5) e, se conta, il lato
  (destro/sinistro, anteriore/posteriore). Senza codice è la descrizione che guida la ricerca.
- **quantita**: pezzi singoli (una coppia di ammortizzatori = 2).
- **condizione** (facoltativa): `usato` o `nuovo` (vale anche `NOS`). Vuota = usato.
- Colonna facoltativa **classe** per l'ingombro: `P` piccolo, `M` medio, `G` grande, `X` ingombrante.
  Di solito non serve: il programma la deduce dal tipo di pezzo.

### b) Lancia l'analisi

Doppio clic su **`avvia.bat`** → tasto **1**. Ti chiede i costi fissi per prendere il lotto
(viaggio, furgone): scrivi la cifra o premi Invio. Dopo qualche minuto si apre il report.

Puoi anche **trascinare un qualsiasi file CSV sopra `avvia.bat`**: analizza quello.

Da riga di comando (per chi vuole):
```
python boxer_stock.py                       analizza codici.csv
python boxer_stock.py lotto_rossi.csv       analizza un altro file
python boxer_stock.py --costi-lotto 150     con 150 € di costi per il ritiro
python boxer_stock.py --demo                demo con dati finti
python boxer_stock.py --storico 11121335060 andamento del prezzo di un pezzo
python boxer_stock.py --help                tutte le opzioni
```

### c) Leggi il report

In alto ci sono i numeri che contano:

- **Massimo da pagare**: oltre questa cifra il lotto non ti dà il rendimento minimo che hai scelto (40% predefinito).
- **Offerta d'apertura**: da dove partire nella trattativa.
- **Utile atteso**: quanto ti resta se chiudi all'offerta d'apertura.

Sotto, una riga per pezzo, **dal più importante al meno importante**:

- per eBay.de ed eBay.it: **prezzo realizzabile** (quanto paga l'acquirente, spedizione compresa), **netto**,
  da dove viene il prezzo e quanti annunci;
- **Dove vendere** e a che prezzo mettere l'inserzione (più la spedizione);
- **Fiducia**: *alta* = tanti dati o venduti veri; *bassa* = pochi annunci, controlla a mano;
- **verifica a mano**: link già pronti a venduti eBay.de/.it, Subito, Kleinanzeigen, Louis, Stark,
  RealOEM (modelli e codici sostituiti) e prezzo del nuovo BMW, più cosa è stato cercato e cosa scartato (e perché).

Colori: **giallo** = cercato per descrizione (meno preciso); **grigio** = conviene vendere in blocco; **rosso** = nessun prezzo.

**Sul telefono**: il report è un file unico (`report\report_....html`). Mandalo a te stesso
(email, WhatsApp, Telegram) o mettilo in OneDrive/Google Drive e aprilo: si adatta allo schermo.
Puoi anche lanciare l'analisi dal PC prima di andare a vedere un lotto e portarti il report sul telefono.

### d) Insegna al programma i prezzi veri (5 minuti che valgono molto)

eBay non permette di scaricare i prezzi di **vendita** (vedi ANALISI.md). Quando apri il link
"Venduti eBay.de" e vedi a quanto sono andati davvero alcuni pezzi, scrivili in **`venduti.csv`**:

```
data;codice;descrizione;prezzo;spedizione;condizione;mercato;note
2026-11-20;11 12 1 335 060;;155;9,90;usato;DE;venduti eBay
2026-12-02;;testata sinistra R90S;190;12;usato;IT;mia vendita
```

Da quel momento quel pezzo viene valutato sui venduti veri. Scrivi anche le **tue** vendite.
Per i pezzi senza codice usa **la stessa descrizione** che hai scritto in `codici.csv`, così il programma li riconosce.

Inoltre, ogni volta che rilanci il programma, lo storico confronta gli annunci con l'ultima volta:
quelli spariti sono quasi sempre venduti e diventano un secondo riferimento di prezzo.
Conviene rilanciare ogni tanto i pezzi che hai in magazzino.

### e) Pezzo non riconosciuto?

Se il report dice "pezzo non presente nel dizionario", aggiungilo a **`dizionario_extra.csv`**:
```
italiano;tedesco;classe;escludi
portatarga luminoso;Kennzeichenhalter|Kennzeichenträger;P;Beleuchtung
```
(le varianti si separano con `|`; "escludi" sono parole che, se nel titolo, indicano un altro pezzo).

---

## 4. Le impostazioni che contano (`config.ini`)

Si apre con il Blocco note. Ogni voce è spiegata nel file. Le più importanti:

| Voce | Cosa cambia | Predefinito |
|---|---|---|
| `[spedizione_it]`, `[spedizione_de]` | **Mettici le tue tariffe reali** per classe P/M/G/X. È quello che sposta di più il risultato sui pezzi piccoli. | 7/10/15/35 € IT – 13/18/28/60 € DE |
| `profilo` | `professionale` o `privato` (commissioni eBay) | professionale |
| `regime_iva` | `margine`, `ordinario`, `forfettario` – **chiedi al commercialista** | margine |
| `roi_obiettivo_pct` | rendimento minimo sul prezzo pagato | 40 |
| `minuti_per_pezzo`, `costo_orario` | quanto vale il tuo tempo | 20 min, 25 €/h |
| `fattore_prezzo_venduto` | quanto si incassa rispetto al prezzo chiesto negli annunci | 0,85 |
| `quota_vendita` | quanta parte del lotto pensi di vendere | 0,85 |

---

## 5. Problemi comuni

| Messaggio | Cosa fare |
|---|---|
| *Python non trovato* | Reinstalla Python spuntando "Add python.exe to PATH", poi riapri `avvia.bat`. |
| *Mancano le chiavi eBay* | Crea `ebay_chiavi.txt` (punto 2). Per provare intanto: tasto 2 (demo). |
| *eBay rifiuta le chiavi* | Hai copiato le chiavi di Sandbox invece di Production, oppure il keyset è ancora "disabled" (punto 2.4). |
| *eBay non raggiungibile* | Manca internet. Rilancia dopo: le ricerche già fatte restano in memoria per 12 ore. |
| *raggiunto il limite di chiamate* | Rilancia domani: le righe già fatte non vengono ripetute. |
| *non riesco a scrivere il report* | Il CSV del report è aperto in Excel: chiudilo e rilancia. |
| *nessun modello nella descrizione* | Aggiungi il modello (es. "R100") alla descrizione: i risultati diventano molto più precisi. |
| Qualcos'altro | I dettagli tecnici sono in `dati\boxer_stock.log`. |

---

## 6. I file della cartella

| File | A cosa serve |
|---|---|
| `avvia.bat` | doppio clic per usare il programma |
| `codici.csv` | **la lista del lotto** (la crei tu da `codici_esempio.csv`) |
| `venduti.csv` | i prezzi di vendita veri che registri tu |
| `config.ini` | le impostazioni |
| `dizionario_extra.csv` | pezzi aggiunti da te al dizionario |
| `ebay_chiavi.txt` | le tue chiavi eBay (da creare, **non condividerlo**) |
| `report\` | i report HTML e CSV (uno per ogni analisi) |
| `dati\` | storico dei prezzi (`storico.sqlite`) e registro errori |
| `ANALISI.md` | perché il programma è fatto così e cosa è possibile con eBay |
| `boxer_stock.py`, `boxerstock\`, `tests\` | il programma e i suoi test (`avvia.bat` → 6) |

Per fare una copia di sicurezza dello storico basta copiare la cartella `dati`.
