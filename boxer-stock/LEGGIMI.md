# Boxer Stock – guida rapida

Dai al programma la lista dei ricambi di un lotto (BMW boxer 2 valvole, R45–R100).
Lui cerca su eBay.de ed eBay.it e ti dice, per ogni pezzo e per tutto il lotto:

- **quanto vale davvero** (spedizione compresa), separando nuovo/NOS, revisionato, funzionante e
  da revisionare, e confrontando le coppie solo con coppie e i pezzi singoli solo con singoli;
- **se conviene revisionarlo** prima di venderlo (ricambi + tue ore) o venderlo così com'è;
- **dove conviene venderlo** e a che prezzo mettere l'inserzione;
- **quanto ti resta in tasca** dopo spedizione, commissioni eBay, imballo e tempo;
- **quanto puoi pagare al massimo il lotto** e con quale offerta aprire la trattativa.

Il risultato è una pagina che si apre nel browser (anche dal telefono) e un file per Excel.

In più c'è la **sorveglianza quotidiana** (punto 7): ogni giorno, agli orari che scegli tu, il
programma passa al rastrello **tutti gli eBay europei** cercando ricambi boxer 2 valvole messi in
vendita da poco e ti manda una mail con affari, lotti e aste in chiusura.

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

| codice | descrizione | quantita | condizione | classe | unita |
|---|---|---|---|---|---|
| 11 12 1 335 060 | cilindro R90/6 | 2 | funzionante | | pezzo |
| | testata sinistra R90S | 1 | da_revisionare | | |
| | coppa olio R75/5 | 1 | nuovo | | |
| | coppia carburatori Bing 64/32 R80 | 1 | da_revisionare | | coppia |

- **codice**: il codice BMW a 11 cifre, con o senza spazi. Se non c'è, lascia vuoto.
- **descrizione**: in italiano, **sempre con il modello** (R90, R100RS, R75/5) e, se conta, il lato
  (destro/sinistro, anteriore/posteriore). Senza codice è la descrizione che guida la ricerca.
  Scrivi anche le **sigle** se le sai (es. Bing `64/32/2030`): un 64/26 non verrà confuso con un 64/32.
- **quantita**: quante unità (quante coppie, se l'unità è la coppia).
- **condizione** (facoltativa): `nuovo` (o `NOS`), `revisionato`, `funzionante`, `da_revisionare`.
  Se è vuota il programma la legge dalla descrizione ("da revisionare", "revisionato"...), altrimenti
  vale `funzionante`. `usato` vale come funzionante.
- **unita** (facoltativa): `pezzo`, `coppia` o `set`. Se è vuota: "coppia", "paio", "dx e sx" o due sigle
  nella descrizione = coppia. Carburatori, cilindri, testate, collettori di scarico e ammortizzatori sono
  **coppia** per abitudine, a meno che tu scriva un lato (destro/sinistro), una sola sigla (64/32/2030) o il
  codice BMW, che indicano un pezzo singolo. Due codici o due sigle diverse, entrambi i lati (dx+sx,
  links+rechts, L/R), "Paar", "Satz" o "coppia" fanno di nuovo una coppia. **Le coppie non si dividono per 2**: una coppia si confronta solo con annunci di coppie.
- **revisione** (facoltativa): se scrivi un importo (euro per unità, ricambi + lavoro) il report calcola anche
  "lo revisiono e lo vendo revisionato". Vuota = niente scenario revisione: finché i pezzi non sono in
  officina non si sa cosa c'è da fare (in `config.ini`, `[revisione] attiva = si` lo calcola per tutti). Ogni lotto è un caso
  a parte: se il tuo lavoro in quel periodo non lo venderesti ai clienti, scrivi solo i ricambi.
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
python boxer_stock.py lotto.csv --offline   senza internet né chiavi: solo i tuoi venduti.csv
python boxer_stock.py --prezzo-richiesto 249  confronta con il prezzo chiesto dal venditore
python boxer_stock.py --storico 11121335060 andamento del prezzo di un pezzo
python boxer_stock.py --help                tutte le opzioni
```

### c) Leggi il report

In alto ci sono i numeri che contano:

- **Massimo da pagare**: oltre questa cifra il lotto non ti dà il rendimento minimo che hai scelto (30% predefinito).
- **Offerta d'apertura**: da dove partire nella trattativa.
- **Utile atteso**: quanto ti resta se chiudi all'offerta d'apertura.

Sotto, una riga per pezzo, **dal più importante al meno importante**:

- per eBay.de ed eBay.it: **prezzo realizzabile** (quanto paga l'acquirente, spedizione compresa), **netto**,
  da dove viene il prezzo e quanti annunci;
- **Dove vendere** e a che prezzo mettere l'inserzione (più la spedizione);
- **Fiducia**: *alta* = tanti dati o venduti veri; *bassa* = pochi annunci, controlla a mano;
- per i pezzi revisionabili: **così com'è** (valore, netto, massimo) contro **revisionato** (valore da
  revisionato − ricambi − tue ore) e quale **conviene**; nel conto del lotto entra quello che conviene;
- se hai dato `--prezzo-richiesto`: di quanto il prezzo chiesto sta sopra o sotto il massimo e che utile
  ti lascerebbe;
- **verifica a mano**: link già pronti a venduti eBay.de/.it, Subito, Kleinanzeigen, Louis, Stark,
  RealOEM (modelli e codici sostituiti) e prezzo del nuovo BMW, più cosa è stato cercato e cosa scartato (e perché).

Colori: **giallo** = cercato per descrizione (meno preciso); **grigio** = conviene vendere in blocco; **rosso** = nessun prezzo.

**Sul telefono**: il report è un file unico (`report\report_....html`). Mandalo a te stesso
(email, WhatsApp, Telegram) o mettilo in OneDrive/Google Drive e aprilo: si adatta allo schermo.
Puoi anche lanciare l'analisi dal PC prima di andare a vedere un lotto e portarti il report sul telefono.

### d) Insegna al programma il mercato vero (5 minuti che valgono molto)

eBay non permette di scaricare i prezzi di **vendita** né le inserzioni finite **invendute** (vedi ANALISI.md).
Il report però ha i link già pronti: **"Venduti eBay.de/.it"** (solo venduti) e **"Conclusi eBay.de/.it"**
(venduti + invenduti degli ultimi mesi). Guardali e scrivi in **`venduti.csv`** quello che vedi:

```
data;codice;descrizione;prezzo;spedizione;condizione;mercato;note;unita;esito
2026-12-13;;coppia carburatori Bing 64/32 R65;743;;revisionato;;eBay;coppia;venduto
2026-12-13;;coppia carburatori Bing 64/32;390;;;DE;finita senza offerte;coppia;invenduto
2026-12-13;;coppia carburatori Bing 64/32/9 64/32/10 R75/5;249;;;KA;Kleinanzeigen, VB;coppia;
```

- **esito**: `venduto` (o vuoto), `invenduto` (inserzione finita senza vendita: metti l'ultimo prezzo chiesto),
  `annuncio` (ancora in vendita).
- Con almeno 5 inserzioni concluse (vendute + invendute) il programma usa la **percentuale reale di venduto**
  come probabilità di vendita, al posto della stima fissa (85% × fiducia). Il report mostra anche il prezzo
  mediano degli invenduti: se la tua stima è sopra, rischi di non vendere.
- **mercato**: `DE`, `IT`, vuoto = entrambi; **`KA` = Kleinanzeigen**. Gli annunci Kleinanzeigen non si usano
  per il prezzo di vendita: servono per sapere **a quanto si compra in Germania**. Il report li confronta
  con il tuo massimo ("in Germania si trova anche sotto il tuo massimo" / "non lo compri a questo prezzo").
- **condizione**: lo stato, se lo sai (`revisionato`, `funzionante`, `da_revisionare`, `nuovo`). Se la lasci
  vuota e i venduti sono almeno 5: da revisionare = 25° percentile, funzionante = mediana, revisionato =
  75° percentile.
- **descrizione**: tipo di pezzo, modello e sigle: un venduto "Bing 64/32" vale per "64/32/2030",
  un "64/26" no; un venduto per R65 non vale per una R75/5.
- Contano gli ultimi **120 giorni** (`giorni_venduti` in `config.ini`).

Con `--offline` puoi valutare un lotto **solo** con questi dati, senza internet e senza chiavi.
Il programma **non legge Kleinanzeigen da solo**: le sue condizioni d'uso vietano la lettura automatica.

### e) Pezzo non riconosciuto?

Se il report dice "pezzo non presente nel dizionario", aggiungilo a **`dizionario_extra.csv`**:
```
italiano;tedesco;classe;escludi;unita
portatarga luminoso;Kennzeichenhalter|Kennzeichenträger;P;Beleuchtung;pezzo
```
(le varianti si separano con `|`; "escludi" sono parole che, se nel titolo, indicano un altro pezzo;
"unita" facoltativa: `pezzo`, `coppia` o `set`, come si vende di solito).

---

## 4. Le impostazioni che contano (`config.ini`)

Si apre con il Blocco note. Ogni voce è spiegata nel file. Le più importanti:

| Voce | Cosa cambia | Predefinito |
|---|---|---|
| `[spedizione_it]`, `[spedizione_de]` | **Mettici le tue tariffe reali** per classe P/M/G/X. È quello che sposta di più il risultato sui pezzi piccoli. | 7/10/15/35 € IT – 13/18/28/60 € DE |
| `profilo` | `professionale` o `privato` (commissioni eBay) | professionale |
| `regime_iva` | `margine`, `ordinario`, `forfettario` – **chiedi al commercialista** | margine |
| `roi_obiettivo_pct` | rendimento minimo sul prezzo pagato | 30 |
| `minuti_per_pezzo`, `costo_orario` | quanto vale il tuo tempo | 20 min, 25 €/h |
| `fattore_prezzo_venduto` | quanto si incassa rispetto al prezzo chiesto negli annunci | 0,85 |
| `quota_vendita` | quanta parte del lotto pensi di vendere | 0,85 |
| `offerta_apertura_pct` | offerta d'apertura in % del massimo | 70 |
| `[stati]` | percentili per i venduti senza stato; valore di ogni stato rispetto al funzionante | 25° / 75°; nuovo 1,8 · revisionato 1,35 · da revisionare 0,55 |
| `[revisione] tariffa_oraria` | la tua tariffa d'officina per lo scenario revisione | 35 €/h |
| `[revisione_pezzi]` | ricambi € e ore per revisionare UN pezzo (la coppia vale doppio); si cambia riga per riga con la colonna `revisione` | carburatore 25 € + 1,5 h (= 50 € + 3 h a coppia) ... |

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
| `sorveglia.ini` | mail, orari e siti della sorveglianza (si crea da solo da `sorveglia_esempio.ini`) |
| `mail_password.txt` | la password per le app dell'account che spedisce (da creare, **non condividerlo**) |
| `sorveglia_ricerche.csv` | le parole cercate dalla sorveglianza, per lingua |
| `report\` | i report HTML e CSV (uno per ogni analisi) |
| `dati\` | storico dei prezzi (`storico.sqlite`) e registro errori |
| `lotto_bing_r65.csv` | il lotto di prova della taratura (coppia Bing R65) |
| `ANALISI.md` | perché il programma è fatto così e cosa è possibile con eBay |
| `SPECIFICHE.md` | le specifiche complete del programma (formule, file, opzioni) |
| `boxer_stock.py`, `boxerstock\`, `tests\` | il programma e i suoi test (`avvia.bat` → 6; `avvia.bat` → 7 = senza internet) |

Per fare una copia di sicurezza dello storico basta copiare la cartella `dati`.

---

## 7. Sorveglianza quotidiana: il rastrello su tutti gli eBay europei

### Cosa fa
A ogni orario che scegli, il programma:

1. cerca su **12 siti**: eBay.de, .at, .ch, .it, .fr, .be (olandese e francese), .nl, .es, .pl,
   .co.uk, .ie — sono tutti i siti europei che l'API ufficiale di eBay permette di interrogare
   (Portogallo, Svezia, Danimarca, Cechia ecc. non hanno un eBay interrogabile: i loro venditori
   compaiono comunque su eBay.de);
2. per ogni sito usa le ricerche nella sua lingua (`sorveglia_ricerche.csv`): modelli R45–R100,
   parole come *Zweiventiler*, *airhead*, *2 valvole*, e le parole dei lotti (*Konvolut, Nachlass,
   Werkstattauflösung, Sammlung, Scheunenfund, stock, lotto, lot, partij, lote...*); guarda sia le
   inserzioni a prezzo fisso sia le aste;
3. tiene solo gli annunci **messi dopo l'ultimo giro**, e solo i boxer 2 valvole (scarta K, R850–R1250,
   F, G, R18, auto...). Lo stesso annuncio visto su più siti conta una volta;
4. calcola **quanto ti costa arrivato in officina**: prezzo + spedizione verso l'Italia + **dogana** se
   viene da fuori UE (Svizzera, Regno Unito). Sterline, franchi e zloty sono convertiti in euro;
5. se riconosce il pezzo, lo valuta con i tuoi venduti e calcola il **massimo da pagare**;
6. ti manda la mail.

### La mail
Corta, una riga per annuncio con il costo **arrivato in officina** (spedizione e dogana comprese) e, se il
pezzo è riconosciuto, il tuo **massimo**:
- **Da comprare**: costano meno del tuo massimo;
- **Da trattare**: sotto il valore di mercato ma sopra il massimo;
- **Lotti** (Konvolut, Nachlass, stock...);
- **Aste che chiudono** nelle prossime 48 ore (quelle trovate nei giorni prima);
- **Altri nuovi** (i primi 15, si cambia con `righe_altri`).

In fondo una riga con quanti annunci seguiti si sono venduti, invenduti o spariti (il programma li
ricontrolla e li registra da solo nello storico, così le valutazioni migliorano col tempo) e i link per
cercare a mano su Kleinanzeigen, Subito, willhaben, leboncoin e Marktplaats.

Se nel giro non c'è niente di nuovo la mail non parte (si cambia con `invia_se_vuota`). Il report della
mail resta comunque in `report\sorveglianza_AAAAMMGG_HHMM.html`.

### Prepararla (una volta sola, 10 minuti)

**Due account di posta separati**: uno che **spedisce** (consigliato un Gmail nuovo, usato solo dal
programma) e il tuo che **riceve**.

1. Crea l'account che spedisce (es. un Gmail nuovo). In quell'account: *Gestisci il tuo account Google →
   Sicurezza → Verifica in due passaggi* (attivala) → poi cerca **Password per le app**, creane una
   chiamata "Boxer Stock": è un codice di 16 lettere.
2. Accanto al programma crea il file `mail_password.txt` e scrivici **solo** quel codice (una riga).
3. Avvia una volta `avvia.bat` → **9** (prova mail): il programma crea `sorveglia.ini`. Aprilo con il
   Blocco note e scrivi:
   ```
   [mail]
   mittente = l-account-che-spedisce@gmail.com
   destinatari = il-tuo-indirizzo@...        (più indirizzi separati da virgola)
   [orari]
   orari = 07:00                              (anche più orari: 07:00, 19:00)
   giorni = tutti                             (oppure: lun, mer, ven)
   ```
   Con un account non Gmail cambia `server`, `porta` e `sicurezza` (nel file ci sono gli esempi per
   Outlook, Libero, Aruba).
4. `avvia.bat` → **9** di nuovo: deve arrivarti la mail di prova (guarda anche nello spam).
5. `avvia.bat` → **A** (pianifica): Windows farà partire la sorveglianza da solo agli orari scelti, anche
   senza finestre aperte. Se a quell'ora il PC è spento, parte alla prima accensione. Ogni volta che
   cambi gli orari in `sorveglia.ini` rifai **A**. Per toglierla: **B**.

Per vedere come funziona senza internet e senza mail: `avvia.bat` → **8** (demo della sorveglianza).

### Kleinanzeigen, Subito e gli altri siti di annunci

Questi siti non hanno un'API e **vietano i programmi** che leggono le loro pagine o entrano con il tuo
account (rischi il blocco dell'account). Però tutti, col tuo account, ti mandano una mail quando esce
un annuncio nuovo per una ricerca salvata. Il programma legge **quelle mail**, dalla tua casella, in
sola lettura (non le segna come lette, non le sposta, non le cancella).

1. Su ogni sito, col tuo account, cerca e **salva la ricerca con l'avviso via mail**, per esempio
   `bmw r100`, `bmw r80`, `bmw r75`, `bmw zweiventiler`, `bmw boxer konvolut`:
   - Kleinanzeigen: dopo la ricerca, *Suchauftrag speichern* (avviso via E-Mail);
   - Subito: *Salva ricerca* con le notifiche via mail attive;
   - willhaben: *Suchagent speichern*; leboncoin: *Sauvegarder la recherche* + alerte e-mail;
   - Marktplaats / 2dehands: *Zoekopdracht opslaan* con e-mail; tutti.ch: *Suchabo*.
2. In `sorveglia.ini`, sezione `[avvisi]`, metti `attiva = si`.
   - Se gli avvisi arrivano all'account del programma (quello che spedisce), non serve altro.
   - Se arrivano al tuo indirizzo personale: scrivilo in `utente`, crea una password per le app anche per
     quell'account, mettila in un file (es. `avvisi_password.txt`) e scrivi il nome in `file_password`.
     Oppure, più semplice: in Gmail crea un filtro che **inoltra** le mail di questi siti all'account del
     programma.
3. Prova: `python boxer_stock.py --prova-avvisi` (o `avvia.bat` → **C**) mostra gli annunci trovati
   nelle mail degli ultimi 7 giorni.

Gli annunci finiscono nella mail del mattino: quelli sotto il tuo massimo in **Da comprare**, i lotti in
**Lotti**, gli altri in **Kleinanzeigen, Subito e altri**, con il prezzo chiesto ("trattabile" se c'è VB).

Le mail di avviso possono cambiare aspetto. Se una non viene capita, salvala come file `.eml`
(in Gmail: ⋮ → *Scarica il messaggio*) e controlla con `python boxer_stock.py --leggi-avviso file.eml`.

### Le impostazioni di `sorveglia.ini`
| Voce | Cosa cambia | Predefinito |
|---|---|---|
| `[siti]` | `si`/`no` per ogni eBay | tutti `si` |
| `prezzo_minimo`, `prezzo_massimo` | sotto/sopra questi prezzi l'annuncio non entra (viti, moto intere) | 15 € / 6.000 € |
| `escludi_paesi` | paesi da cui non compri | US, CA, AU, CN, HK, JP, TW, TH |
| `aste` | cercare anche le aste | si |
| `[spedizione] cap` | il tuo CAP: la spedizione è calcolata come la vedresti tu | 53036 |
| `[spedizione] P M G X` | spedizione stimata quando l'annuncio non la dice | 15/22/35/80 € |
| `[dogana]` | IVA all'importazione, dazio e spese dello spedizioniere per merce fuori UE | 22% + 15 € |
| `[cambi]` | euro per sterlina, franco, zloty: aggiornali ogni tanto | 1,17 · 1,06 · 0,23 |
| `registra_conclusi` | i conclusi di eBay.de/.at/.it entrano nello storico | si |
| `[avvisi] attiva` | leggere le mail di avviso di Kleinanzeigen, Subito... | no |

**Quante chiamate usa**: circa 130 ricerche a giro più fino a 250 controlli, cioè meno di 400. Con tre
giri al giorno si resta lontani dal limite di 5.000 chiamate.

**Nota sui dati eBay**: le regole dell'API eBay chiedono di non conservare i dati degli annunci più del
necessario. Il programma tiene titolo e link solo degli annunci che segue e li cancella dopo
`giorni_archivio` (60) giorni; non salva mai i nomi dei venditori.

