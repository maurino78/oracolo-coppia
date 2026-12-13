# Boxer Stock 2.2 – specifiche

Valutazione di lotti di ricambi BMW boxer 2 valvole (R45–R100), usati e NOS, da rivendere su eBay.de ed eBay.it.
Risponde a: **quanto vale ogni pezzo, dove venderlo, quanto resta netto, quanto pagare al massimo il lotto e con che offerta aprire**.

## 1. Requisiti e vincoli

| Voce | Specifica |
|---|---|
| Sistema | Windows (funziona anche su Linux/macOS) |
| Python | 3.8 o più recente; solo libreria standard (urllib, sqlite3, csv, configparser, statistics, unittest) |
| Dati di mercato | solo **eBay Browse API** ufficiale (`item_summary/search` e `item/{id}`, OAuth client credentials) |
| Niente scraping | Subito, Kleinanzeigen, pagine HTML eBay, Louis, Stark: solo **link da aprire a mano** |
| Venduti | eBay non dà accesso ai prezzi di vendita (Finding API chiusa il 4/2/2025, Marketplace Insights riservata): si usano venduti **registrati da te** e annunci **spariti** tra due controlli |
| Lingua | interfaccia, messaggi e report in italiano |
| Dati salvati | SQLite locale; venditori anonimizzati (hash) o non salvati; titoli e link solo per gli annunci seguiti dalla sorveglianza, cancellati dopo `giorni_archivio` |

## 2. File

| File | Contenuto |
|---|---|
| `codici.csv` | `codice;descrizione;quantita;condizione;classe;unita;revisione` (solo codice o descrizione obbligatori; intestazioni riconosciute anche in altro ordine e con sinonimi; separatore `;` `,` o tab; UTF-8 o cp1252) |
| `venduti.csv` | `data;codice;descrizione;prezzo;spedizione;condizione;mercato;note;unita` (le ultime colonne si possono omettere) |
| `dizionario_extra.csv` | `italiano;tedesco;classe;escludi;unita` (varianti separate da `\|`) |
| `config.ini` | tutti i parametri, commentati; valori mancanti = predefiniti |
| `ebay_chiavi.txt` | `client_id=…` / `client_secret=…` (oppure variabili d'ambiente `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET`); escluso da git |
| `dati/storico.sqlite` | storico prezzi, annunci visti, venduti, cache, contatore chiamate |
| `report/report_AAAAMMGG_HHMM.html/.csv` | report per browser/telefono e per Excel |
| `sorveglia.ini` | sorveglianza: mail (mittente, destinatari, server), orari e giorni, siti, filtri, spedizione, dogana, cambi, archivio; creato da `sorveglia_esempio.ini`; escluso da git |
| `mail_password.txt` | password per le app dell'account che spedisce (oppure variabile `BOXER_MAIL_PASSWORD`); escluso da git |
| `sorveglia_ricerche.csv` | `lingua;tipo;query` (lingua: tutte/de/it/fr/nl/es/pl/en; tipo: modelli/ambiente/lotto; max 100 caratteri) |
| `report/sorveglianza_AAAAMMGG_HHMM.html` | copia della mail di ogni giro |

### Valori delle colonne
- **condizione** (stato): `nuovo` (NOS, new, neu), `revisionato`, `funzionante`, `da_revisionare` (bastler, da sistemare). `usato` = funzionante nelle righe del lotto, "stato non indicato" nei venduti. Vuota → dalla descrizione, poi `condizione_predefinita` (funzionante).
- **unita**: `pezzo`, `coppia`, `set`. Vuota → dalla descrizione → dal dizionario. Un codice BMW, **una** sigla completa (64/32/2030) o **un** lato → pezzo. Però è **coppia** se riga o titolo contengono due codici BMW o due sigle diverse (64/32/2030 + 64/32/2040), entrambi i lati (links+rechts, links und rechts, li./re., L/R, dx+sx, destra e sinistra) oppure Paar, coppia, paio, 2x; "Satz/Set/Kit" = coppia per i pezzi che vanno in coppia, set per gli altri.
- **classe** (ingombro per spedizione/imballo): `P` piccolo, `M` medio, `G` grande, `X` ingombrante; vuota → dal dizionario.
- **mercato** (venduti): `DE`, `IT`, vuoto = entrambi.

## 3. Riconoscimento del pezzo

- **Codice BMW** (11 cifre, con o senza spazi/punti): ricerca per codice, accettato anche con le ultime 7 cifre o con separatori.
- **Descrizione**: dizionario di ~140 voci italiano→tedesco (con umlaut e varianti ae/oe/ue, plurali), vince la corrispondenza che **inizia per prima** ("paraolio albero motore" = paraolio). Pezzi sconosciuti: parole libere + avviso.
- **Modelli**: R45…R100, varianti (R90/6, R90S, R80G/S, R100RS…), intervalli "R45–R100"; R90 non trova R900RT/R1100.
- **Lato**: destro/sinistro/anteriore/posteriore (rechts/links/vorne/hinten, dx/sx); lato opposto scartato.
- **Sigle** (es. `64/32/2030`): annunci con sigla incompatibile scartati ("sigla diversa"); con ≥3 annunci che riportano la sigla si tengono solo quelli.
- **Unità di vendita** (coppie/set): pezzi in coppia per abitudine: carburatore, cilindro, testata, collettore di scarico, ammortizzatore. **Una coppia si confronta solo con coppie, un singolo solo con singoli; nessuna divisione per 2.**

## 4. Filtro degli annunci

Scartati, con motivo riportato nel report: pezzo diverso / accessorio (guarnizioni, viti, kit riparazione…), modello diverso, lato opposto, sigla diversa, unità diversa, "Suche/cerco/compro", aste, **rotti** (kaputt, gebrochen, gerissen, rotto), doppioni (stesso venditore + titolo + prezzo), stesso annuncio visto da .de e .it contato una volta. Prezzo = prezzo + spedizione verso quel mercato (stimata con la mediana se manca).

### Stati dal titolo (il titolo vale più della condizione eBay)
| Stato | Parole (DE / IT / EN) e condizioni eBay |
|---|---|
| nuovo | condizione 1000/1500/1750; senza condizione: NOS, neu OVP, Neuteil, nuovo |
| da_revisionare | für Bastler, zum Überholen, überholungsbedürftig, unüberholt, nicht überholt, defekt, als Ersatzteil, Scheunenfund / da revisionare, da sistemare, da restaurare, per ricambi / for parts; condizione 7000 |
| revisionato | überholt, generalüberholt, revidiert, restauriert, instandgesetzt / revisionato, restaurato, rigenerato / overhauled, rebuilt; condizioni 2000–2500 |
| funzionante | tutto il resto (funktionsfähig, getestet, funzionante…) |
| scartato | kaputt, gebrochen, gerissen, rotto, crepato |

Statistiche (n, min, quartili, mediana, max, fuori scala con IQR da 5 annunci) **separate per stato e mercato**.

## 5. Prezzo realizzabile (per stato, per mercato)

In ordine di priorità, per lo stato della riga:
1. **venduti registrati** dello stesso stato → mediana (fiducia alta da 3 venduti, altrimenti media);
2. **venduti senza stato** (≥ `min_venduti_quantili` = 5) → percentile: da revisionare `quantile_da_revisionare` (25°), funzionante mediana, revisionato `quantile_revisionato` (75°); fiducia media. Con meno di 5 venduti senza stato: valgono come funzionante;
3. **annunci spariti** dello stesso stato (≥3) → mediana × `fattore_prezzo_spariti` (0,95);
4. **annunci attivi** dello stesso stato → mediana × `fattore_prezzo_venduto` (0,85); fiducia da numero e dispersione;
5. **altri stati** → prezzo della fonte migliore × (fattore stato / fattore stato fonte) con `[stati]`: nuovo 1,8 · revisionato 1,35 · funzionante 1 · da revisionare 0,55; fiducia un livello sotto.

I venduti valgono per la riga se: stessa chiave (codice, oppure tipo di pezzo), stessa unità, modello e sigle compatibili (un venduto "64/32" vale per "64/32/2030"; senza modello vale per tutti), mercato uguale o "entrambi", entro `giorni_venduti` (120 giorni: contano gli ultimi mesi).

**Inserzioni concluse e Kleinanzeigen** (colonna `esito` di `venduti.csv`): `venduto`, `invenduto` (inserzione finita senza vendita), `annuncio` (prezzo chiesto). Il mercato `KA` (Kleinanzeigen) è sempre `annuncio` e **non** entra nel prezzo di vendita: è il riferimento di quanto si compra in Germania tra privati, confrontato con il massimo da pagare e con la rivendita stimata. Il programma non legge Kleinanzeigen da solo (condizioni d'uso): i dati si registrano a mano.

## 6. Conti per unità venduta

```
netto = prezzo realizzabile − spedizione reale dall'Italia (classe, mercato) − imballo
        − commissioni eBay − resi (3%) − tempo (20 min × 25 €/h)
```
Commissioni professionali (dic. 2026): eBay.it 12% + 0,35 €/ordine + 0,35% adeguamento normativo; eBay.de 12% fino a 990 € e 3% oltre + 0,35 € (≤10 €) / 0,45 €; IVA sulle commissioni configurabile. Profilo privato: 0.

**Mercato migliore** = netto × fiducia (alta 1 · media 0,9 · bassa 0,7) più alto.
**Probabilità di vendita** = percentuale **reale** di venduto (venduti / inserzioni concluse registrate, mercato migliore) quando le concluse sono almeno `min_conclusi` (5) e c'è almeno un invenduto, con tetto `quota_vendita_massima` (0,95); altrimenti `quota_vendita` (0,85) × fiducia. Il report mostra anche la mediana degli invenduti e avvisa se il prezzo stimato la supera. Oltre `pezzi_pieno_valore` (2) pezzi uguali × 0,6.
Netto < `soglia_inserzione_singola` (8 €) → "vendi in blocco", escluso dal massimo.

## 7. Scenario revisione

**Spento per impostazione** (`[revisione] attiva = no`): finché i pezzi non sono in officina non si sa cosa c'è da revisionare, quindi la valutazione si basa sul mercato reale dello stato dichiarato. Lo scenario si calcola solo per le righe con un importo nella colonna `revisione` (o per tutte con `attiva = si`), per le righe *da revisionare* o *funzionanti*:
```
costo revisione = (ricambi + ore × tariffa_oraria) × pezzi per unità (coppia = 2)
netto revisionato = netto al prezzo da revisionato − costo revisione
```
Il costo si può scrivere **riga per riga** nella colonna `revisione` di `codici.csv` (euro per l'unità, ricambi + lavoro; `no` = non calcolare): vince su `config.ini`, perché ogni lotto è un caso a parte. Con `attiva = si` e colonna vuota si usa:
Predefiniti per UN pezzo (ricambi €, ore): carburatore 25/1,5 (dati reali: 50 € di ricambi e al massimo 3 ore a coppia per la revisione completa, circa 2 ore per una leggera) · cilindro 30/1,5 · testata 80/4 · pinza freno 25/1 · pompa freno 25/1 · motorino avviamento 25/1,5 · alternatore 30/1,5 · ammortizzatore 60/1,5 · forcella 50/3 · cambio 120/6 · coppia conica 100/5; `tariffa_oraria` 35 €/h.
Il report mostra **così com'è** (valore, netto, massimo) e **revisionato** (valore − revisione = netto, massimo) e dice **quale conviene**; nel lotto entra lo scenario con il massimo più alto.

## 8. Massimo da pagare e offerta

```
netto atteso = Σ probabilità × netto        incasso atteso = Σ probabilità × prezzo
IVA: margine = (incasso − prezzo pagato) × 22/122 · ordinario = incasso × 22/122 · forfettario/privato = 0
utile(C) = netto atteso − IVA(C) − C − costi fissi del lotto
massimo = C tale che utile(C) = roi_obiettivo (30%) × C       (bisezione)
offerta d'apertura = massimo × offerta_apertura_pct (70%)
```
Con `--prezzo-richiesto`: differenza dal massimo, utile e rendimento pagando il prezzo chiesto.

## 9. Riga di comando

| Opzione | Effetto |
|---|---|
| `[file]` | lista del lotto (predefinito `codici.csv`) |
| `--demo` | dati finti, senza internet e senza chiavi (due passaggi per mostrare storico e spariti) |
| `--offline` | senza internet e senza chiavi: solo venduti registrati e storico |
| `--prezzo-richiesto EURO` | confronta con il prezzo chiesto dal venditore |
| `--costi-lotto EURO` | costi fissi per prendere il lotto |
| `--profilo professionale\|privato`, `--roi PCT` | sovrascrivono `config.ini` |
| `--config FILE`, `--senza-cache`, `--no-apri` | file di configurazione, ignora cache, non aprire il browser |
| `--verifica-chiavi` | prova le chiavi eBay |
| `--storico CODICE_O_TESTO` | andamento dei prezzi di un pezzo |
| `--sorveglia` | un giro di sorveglianza e la mail (con `--demo`: annunci finti, nessuna mail) |
| `--non-inviare` | con `--sorveglia`: solo il report, niente mail |
| `--prova-mail` | mail di prova con le impostazioni di `sorveglia.ini` |
| `--pianifica`, `--rimuovi-pianificazione`, `--stato-pianificazione` | avvio automatico in Windows (Utilità di pianificazione) |
| `--automatico` | usato dall'avvio pianificato: niente browser, un secondo tentativo dopo 10 minuti se manca la rete, problemi gravi segnalati per mail |
| `--sorveglia-config FILE` | altro file al posto di `sorveglia.ini` |
| `--prova-avvisi` | legge le mail di avviso degli ultimi 7 giorni e mostra gli annunci trovati |
| `--leggi-avviso FILE.eml` | mostra cosa capisce di una mail di avviso salvata |

`avvia.bat`: menu 1 analizza · 2 demo · 3 verifica chiavi · 4 storico · 5 cartella report · 6 test · 7 analizza senza internet · 8 demo sorveglianza · 9 prova mail · S sorveglianza adesso · C prova mail di avviso · A pianifica · B togli pianificazione · E esci; si può trascinare un CSV sull'icona.

## 10. API eBay e robustezza

Token OAuth rinnovato da solo (anche dopo 401 a metà lotto); 4 tentativi con attesa 2/4/8 s e rispetto di `Retry-After`; limite giornaliero (4.500 di 5.000) con contatore; cache 12 ore; fino a 200 annunci per ricerca, avviso se troncati. Errori di rete, chiavi, limite, file, codifiche, separatori, colonne: messaggi in italiano; un errore su una riga non ferma il lotto; il report si produce sempre. Codici di uscita: 0 ok, 1 problemi parziali, 2 errore di ingresso/config/chiavi, 3 errore imprevisto (dettagli in `dati/boxer_stock.log`).

## 11. Report

HTML in un file unico, leggibile da telefono (righe a schede sotto 820 px): riquadri massimo, offerta d'apertura, prezzo richiesto, utile, valore, netto, pezzi; avvisi; una riga per pezzo ordinata per massimo con stato e unità, prezzi DE/IT con fonte, annunci per stato, trend rispetto al controllo precedente, venduti registrati, dove vendere e prezzo d'inserzione, confronto così com'è/revisionato, fiducia, note, link per verifica a mano (venduti eBay.de/.it, Subito, Kleinanzeigen, Louis, Stark, RealOEM, prezzo nuovo BMW) e motivi degli scarti. CSV per Excel (`;`, UTF-8 con BOM) con le stesse colonne più quelle degli scenari.

## 12. Test

143 test automatici (`python -m unittest discover -s tests`), verificati su Python 3.8.20 e 3.13: riconoscimento testi, modelli, sigle, stati, unità, filtro, statistiche, commissioni, IVA, massimo, stime per stato e percentili, scenario revisione, taratura sul caso Bing reale, client eBay con server finto (token, 401, 429, rete), storico e venduti, lettura CSV, demo completa, esecuzione offline; sorveglianza: siti europei, filtro 2 valvole, valute, dogana, esiti venduto/invenduto/sparito, giri successivi senza doppioni, mail con SMTP finto (due account, password sbagliata), orari e XML dell'Utilità di pianificazione; mail di avviso (Kleinanzeigen, Subito, solo testo, link di tracciamento, prezzi, IMAP finto in sola lettura, nessuna rilettura).

## 13. Sorveglianza quotidiana

| Voce | Specifica |
|---|---|
| Siti | tutti i marketplace europei della Browse API: EBAY_DE, EBAY_AT, EBAY_CH, EBAY_IT, EBAY_FR, EBAY_BE (`nl-BE` e `fr-BE`), EBAY_NL, EBAY_ES, EBAY_PL, EBAY_GB, EBAY_IE; ognuno attivabile in `[siti]` |
| Ricerche | per sito: righe di `sorveglia_ricerche.csv` nella lingua del sito + "tutte"; `sort=newlyListed`; due passate (predefinita = prezzo fisso, `filter=buyingOptions:{AUCTION}`); fino a `pagine_massime` × 200 annunci, ci si ferma al primo annuncio con `itemOriginDate` anteriore all'ultimo giro riuscito − 2 ore (primo giro: `giorni_primo_giro`) |
| Spedizione | `X-EBAY-C-ENDUSERCTX: contextualLocation=country=IT,zip=<cap>`: costo verso l'Italia; se manca, stima per classe da `[spedizione]` |
| Filtro | annuncio già in archivio = già visto; stesso `itemId` su più siti = doppione; paese in `escludi_paesi`; titolo con modello R45–R100, oppure "BMW" + parole 2V (Zweiventiler, 2V, airhead, /5 /6 /7, 2 valvole, 2 soupapes, 2 kleppen, 2 válvulas, 2 zawory, 2 valve) senza modelli di altre BMW (K, R850–R1300, R18, R12, nineT, F, G, S1000, C, auto); lotti: "BMW" + "boxer" + parola da lotto; prezzo tra `prezzo_minimo` (non per le aste) e `prezzo_massimo` |
| Costo in officina | prezzo (asta: offerta attuale) + spedizione + dogana fuori UE = (prezzo + spedizione) × (IVA + dazio) + spese fisse; valute convertite con `[cambi]` |
| Valutazione | pezzo e unità dal titolo (senza "Paar/coppia/links+rechts" = pezzo singolo; "Satz" di un pezzo che va a coppie = coppia), stato dal titolo; massimo e valore calcolati come una riga di `codici.csv` con quantità 1, usando venduti registrati e conclusi della sorveglianza |
| Sezioni mail | una riga per annuncio (costo arrivato, massimo, sito, asta): da comprare (costo ≤ massimo), da trattare (costo < 80% del valore), lotti, aste entro `ore_aste` già viste nei giri prima, altri nuovi (primi `righe_altri` = 15); in fondo conteggio venduti/invenduti/spariti e link manuali (Kleinanzeigen, Subito, willhaben, leboncoin, Marktplaats); oggetto: "N da guardare, M nuovi" |
| Archivio | tabella `sorv_annunci` nello storico; si seguono i pezzi riconosciuti non lotti: `getItem` quando l'asta/inserzione è scaduta o dopo 7 giorni, al massimo `controlli_massimi` a giro. Esito: asta finita con offerte = venduto (prezzo finale), senza = invenduto; prezzo fisso esaurito = venduto, scaduto = invenduto, rinnovato = +1 invenduto; non trovato prima della fine = sparito; più pezzi disponibili/venduti = commerciante (non si segue più). Venduti e invenduti di DE/AT → EBAY_DE e IT → EBAY_IT finiscono in `vendite` (`registra_conclusi`). Pulizia dopo `giorni_archivio` |
| Mail | `smtplib`, SSL (465), STARTTLS (587) o in chiaro; mittente e utente SMTP separati dai destinatari (anche più di uno); HTML + testo; nessuna mail se il giro è vuoto (salvo `invia_se_vuota`); errori di autenticazione, server e destinatari spiegati in italiano |
| Pianificazione | `schtasks /Create /XML`: un'attività "Boxer Stock Sorveglianza" con un innesco giornaliero (o settimanale nei giorni scelti) per ogni orario, `StartWhenAvailable` (recupera gli avvii saltati a PC spento), `pythonw.exe` senza finestra; fuori da Windows viene proposta la riga per crontab |
| Chiamate | circa 130 ricerche + fino a 250 controlli a giro |
| Siti di annunci | Kleinanzeigen, Subito, willhaben, leboncoin, Marktplaats, 2dehands, tutti.ch: **mai letti direttamente**. Con `[avvisi] attiva = si` si leggono via IMAP (SSL, sola lettura: `select readonly`, `BODY.PEEK`) le mail di avviso delle ricerche salvate arrivate dal giorno dell'ultimo giro, riconosciute dal dominio del mittente; Message-ID già letti in `sorv_mail`. Da ogni mail (HTML, altrimenti testo): link agli annunci anche dentro i link di tracciamento, titolo = testo più lungo dei link all'annuncio, prezzo = prima cifra con €/EUR/CHF nel blocco, "VB/trattabile"; "zu verschenken"/assente = prezzo da chiedere. Filtro: si scartano solo le altre BMW sicure; valutazione come eBay, spedizione stimata; mai ricontrollati con getItem; sezione "Kleinanzeigen, Subito e altri". `--prova-avvisi`, `--leggi-avviso FILE.eml` |

## 14. Prove di taratura

### Prima prova (13/12/2026, valori 2.1 originali)
Venduti coppie Bing 64/32 (eBay, 90 giorni, stato non indicato): 743, 728, 566, 491, 426, 417, 328, 289, 185 €.
Lotto *coppia Bing 64/32/2030 + 64/32/2040 R65, da revisionare, completa, pistoni di ricambio inclusi*, richiesti 249 €:
massimo 124 €, apertura 75 € (ROI 40%, apertura 60%, da revisionare = 25° percentile = 328 €).

### Seconda prova (valori attuali: ROI 30%, apertura 70%)
743 e 728 € segnati **revisionati** (venditore polacco, set abbinati per R65); gli altri 7 senza stato.

| Lotto | Prezzo usato | Massimo | Apertura | Utile all'apertura | Pagando il richiesto |
|---|---|---|---|---|---|
| R65 da revisionare, richiesti 249 € | revisionato 735,5 € (mediana dei 2) − 265 € revisione → **conviene revisionarlo** (così com'è: 308 €, max 127 €) | **140 €** | **98 €** | 76 € | −47 € |
| R75/5 64/32/9 + /10 revisionata, richiesti 350 € | 458 € (75° percentile dei 7 senza stato: i 2 revisionati sono R65 e non valgono per R75/5) | **195 €** | **136 €** | 106 € | −69 € |
| R75/5, se i revisionati R65 valessero anche per R75/5 | 735,5 € | 321 € | 225 € | 175 € | +73 € |

Costo revisione carburatore aggiornato con i dati reali: 50 € di ricambi + 3 ore a 35 €/h = 155 € a coppia (revisione leggera: 2 ore, ~120 €). Lotto R65 a 249 €:

| Costo revisione | Massimo | Apertura | Pagando 249 € |
|---|---|---|---|
| 155 € (completa, valore di config.ini) | 215 € | 151 € | +37 € (15%) |
| 120 € (leggera, colonna `revisione` = 120) | 239 € | 167 € | +63 € (25%) |
| `no` (venduto così com'è) | 127 € | 89 € | −65 € |

### Terza prova: mercato reale, revisione non conteggiata
Impostazione nuova: valutazione sul mercato reale dello stato dichiarato, revisione solo se chiesta, Kleinanzeigen come riferimento d'acquisto (6 annunci di coppie Bing 64/32 visti il 13/12/2026, prezzi chiesti).

| Lotto | Prezzo di rivendita | Massimo | Apertura | Kleinanzeigen stesso set | Pagando il richiesto |
|---|---|---|---|---|---|
| R65 2030/2040 da revisionare, 249 € | 308 € (25° percentile) | 127 € | 89 € | 249 € VB, in vendita da oltre un anno (prima 279 €) | −65 € |
| R75/5 9/10 revisionata, 350 € | 458 € (75° percentile) | 195 € | 136 € | 249 € (stato non indicato, venditore professionale) | −69 € |

Revisionate in Germania (altri set): 410–460 € chiesti da privati, 520–699 € dai negozi specializzati.
Manca ancora il dato più importante: gli **invenduti** eBay degli ultimi mesi (link "Conclusi" nel report), per avere la percentuale reale di venduto.
