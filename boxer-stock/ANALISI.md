# Analisi della prima versione e scelte della nuova

*Dicembre 2026. Le informazioni su API e commissioni eBay sono state verificate sulle pagine ufficiali eBay in questa data; vanno ricontrollate ogni tanto perché eBay le cambia spesso.*

## In breve

L'idea della prima versione è giusta: un comando, i codici BMW come chiave, la Browse API ufficiale, i link per le verifiche a mano, un report. Il difetto principale non è tecnico ma economico: **il programma rispondeva "quanto chiedono gli altri" quando la domanda è "quanto mi resta in tasca, e quindi quanto posso pagare"**. Il 30% della mediana è un numero fisso che non tiene conto di niente: per un serbatoio da 400 € è troppo prudente, per una coppia di frecce da 20 € ti fa perdere soldi (solo la spedizione e il tuo tempo superano il prezzo).

La nuova versione calcola il **netto per pezzo** (prezzo realizzabile meno spedizione reale dall'Italia, imballo, commissioni, resi e tempo), sceglie il **mercato dove il netto è più alto**, tiene conto che **non tutto si vende** e che **dieci pezzi uguali non si vendono al prezzo di uno**, e ricava il prezzo massimo del lotto che lascia il rendimento minimo che vuoi.

---

## 1. Cosa si può fare davvero con le API eBay (verificato a dicembre 2026)

| Cosa serve | API ufficiale | Stato reale |
|---|---|---|
| Annunci **attivi** (prezzo chiesto) | **Browse API** `item_summary/search` | Aperta a tutti, gratuita. Di norma 5.000 chiamate al giorno. Token applicativo (client_credentials) valido circa 2 ore. |
| Annunci **venduti** di altri venditori | **Marketplace Insights API** (`item_sales/search`, ultimi 90 giorni) | *Limited Release*: eBay non la concede ai nuovi sviluppatori. In pratica **non è ottenibile** per un uso come il tuo. |
| Venduti / completati "alla vecchia" | Finding API `findCompletedItems` | **Chiusa il 4 febbraio 2025** insieme a tutta la Finding API. |
| Le **tue** vendite | Sell/Trading API | Solo il tuo account: utile in futuro per registrare in automatico le tue vendite, non per il mercato. |

**Conclusione onesta: oggi non esiste un modo ufficiale e accessibile per scaricare i prezzi di vendita reali di eBay.** I servizi a pagamento che promettono "sold data via API" li ricavano quasi sempre leggendo le pagine di eBay, cioè proprio lo scraping che hai escluso.

Subito.it, Kleinanzeigen.de, Louis.de e Motorrad-Stark non offrono API pubbliche per cercare annunci o prezzi: per loro restano i link da aprire a mano.

Cosa ho fatto per avvicinarmi comunque al prezzo reale, senza violare nessuna regola:

1. **I tuoi venduti (`venduti.csv`)**: quando apri il link "Venduti eBay.de" del report e vedi a quanto sono andati 3-4 pezzi, li scrivi in una riga ciascuno. Da quel momento quel pezzo viene valutato sui venduti veri: è la fonte più affidabile e ha la precedenza su tutto.
2. **Annunci spariti**: lo storico ricorda gli annunci visti. Se tra un controllo e l'altro un annuncio sparisce, quasi sempre è stato venduto (a volte ritirato). Il suo prezzo è molto più vicino al venduto di quello degli annunci ancora in vetrina, che spesso sono proprio quelli troppo cari. Funziona da solo, ma serve rilanciare il programma ogni tanto (anche solo una volta al mese sui pezzi che hai in magazzino).
3. **Solo in mancanza d'altro, annunci attivi × 0,85**: chi vende chiede più di quanto incassa. Lo 0,85 è una mia stima prudente: con qualche venduto registrato capirai se nel tuo settore è più giusto 0,8 o 0,9 e lo cambi in `config.ini`.

Altre cose da sapere sulle API:
- Prima di usare le chiavi di **produzione** eBay chiede di iscriversi alle notifiche di cancellazione account oppure di dichiarare che non conservi dati eBay ("Not persisting eBay data"). Il programma non salva dati personali (né nomi dei venditori, né titoli, né foto a lungo termine: solo numero d'annuncio, prezzo, spedizione, condizione e paese), ma la dichiarazione la fai tu: ti spiego le opzioni nel LEGGIMI.
- La Browse API restituisce di default solo annunci "Compralo Subito". Le aste le ho escluse di proposito: il prezzo di un'asta in corso non è un prezzo di vendita.
- **Non ho potuto provare il programma contro eBay vero** perché non ho chiavi: l'ho costruito sulla documentazione ufficiale e provato con un finto server che risponde nello stesso formato. Alla prima esecuzione reale usa `--verifica-chiavi` e guarda il dettaglio "verifica a mano" di 2-3 righe.

---

## 2. Cosa andava bene nella prima versione

- Solo libreria standard, un comando, gira su Windows: giusto per chi ha poco tempo. **L'ho mantenuto: nessun pacchetto esterno da installare.**
- Browse API ufficiale con token client_credentials: è l'unica via corretta.
- Ricerca del codice sia unito che spaziato: giusta (gli annunci usano entrambi).
- Tenere solo annunci in EUR e con il codice nel titolo: buona idea, mantenuta.
- Ricerca per descrizione con traduzione in tedesco: indispensabile per i lotti senza codici.
- Link già pronti per i siti senza API: corretto e rispettoso delle regole.
- CSV con `;` per Excel italiano e modalità `--demo`: mantenuti.

## 3. Cosa non andava (oltre alle debolezze che conoscevi già)

**Economia**
- *30% della mediana*: non dipende dai costi. Su un pezzo da 20 € spedizione (7–13 €) + tempo (8 €) + commissioni superano il ricavo; su un pezzo da 400 € il 30% lascia sul tavolo molti soldi. Per pezzi diversi serve un calcolo per pezzo.
- *La mediana più bassa tra DE e IT*: mescola due mercati invece di scegliere quello dove vendere. La domanda giusta è "dove mi resta di più?".
- *"La Germania è più cara del X%"*: confronto ingannevole. Il compratore tedesco paga il prezzo più una spedizione nazionale da 5 €, tu spedisci dall'Italia a 13–18 € (un serbatoio 28 €, un telaio 60 €). Un pezzo "più caro del 10% in Germania" spesso rende di meno venduto in Germania. Ora il confronto è sul **totale pagato dall'acquirente** e sul **netto dopo la tua spedizione**.
- *La quantità*: moltiplicare per la quantità presuppone di vendere tutto allo stesso prezzo. Con 6 cilindri uguali e 4 annunci sul mercato non è così.
- *Il tuo tempo*: 15–25 minuti per pezzo (foto, testo, domande, imballo, posta). A 25 €/ora sono 8 € a pezzo: è il motivo per cui la minuteria va venduta in blocco.

**Ricerca e filtri**
- *Codice nel titolo*: gli annunci scrivono il codice in mille modi (`11121335060`, `11 12 1 335 060`, `11-12-1-335-060`, spesso solo le ultime 7 cifre `1335060`). Ora sono riconosciuti tutti. Attenzione anche al caso "R90/6 11121335060": un confronto ingenuo che toglie gli spazi tra le cifre unisce il 6 al codice e lo perde (era un errore reale, trovato e coperto da un test).
- *Codice presente ma pezzo diverso*: "Zylinderfußdichtung passend für 11121335060" contiene il codice del cilindro ma è una guarnizione. Ora anche le ricerche per codice scartano guarnizioni, viti, adesivi, annunci "Suche"/"cerco" e i pezzi difettosi.
- *Una sola lingua*: tradurre tutto in tedesco anche per eBay.it trova poco, perché gli italiani scrivono in italiano. Ora eBay.de si cerca in tedesco, eBay.it in italiano, e il filtro accetta i titoli in entrambe le lingue.
- *Parole composte tedesche*: "Zylinder" è contenuto in "Zylinderkopf" e "Zylinderkopfdichtung". Il filtro ora confronta parole intere (con i plurali tedeschi) e ha esclusioni specifiche per ogni pezzo. Ho dovuto fare attenzione al contrario: "Feder" (molla) va escluso per la valvola ma non per l'ammortizzatore, che in tedesco è "Federbein".
- *Umlaut*: "Ölwanne", "Oelwanne" e "Olwanne" sono la stessa parola: riconosciute tutte; nelle ricerche si usa la grafia corretta.
- *Modelli*: "R90" non trova più "R900RT" né "R1100"; "R90/6", "R 90 S", "R80G/S" sono letti correttamente; "R45–R100" vale per tutti i modelli in mezzo.
- *"BMW" obbligatorio*: inutile se c'è il modello (R90 è già BMW), dannoso perché scarta titoli come "Zylinder R90/6". Ora serve solo quando la descrizione non ha un modello.
- *Lato*: una testata sinistra e una destra sono pezzi diversi. Ora "destra/sinistra/anteriore/posteriore" (e rechts/links/vorne/hinten, dx/sx) contano: il lato opposto è scartato.
- *Coppie* (corretto nella 2.1): nella 2.0 il prezzo di una coppia veniva diviso per due. Sbagliato: una coppia di carburatori o di cilindri vale più di due singoli. Ora ogni riga ha un'**unità** (pezzo/coppia/set) e una coppia si confronta solo con coppie, un singolo solo con singoli. Carburatori, cilindri, testate, collettori di scarico e ammortizzatori sono coppia per abitudine.
- *Pezzo principale*: in italiano il pezzo è la prima parola ("**paraolio** albero motore", "**guarnizione** testata"): il dizionario ora sceglie la corrispondenza che inizia per prima, non la più lunga.
- *Fuori scala 0,4–2,5×*: con 3 annunci non significa niente, con 30 è troppo rigido. Ora: metodo dei quartili (IQR) da 5 annunci in su, soglia larga con 3–4, niente con 1–2, e il report mostra quanti annunci sono stati scartati e perché.

**Robustezza**
- Token scaduto (dopo 2 ore) → ora rinnovato da solo, anche se eBay risponde 401 a metà lotto.
- Limite di chiamate e risposta 429 → attesa e nuovo tentativo; contatore giornaliero; **cache di 12 ore** (rilanciare lo stesso lotto non consuma chiamate).
- Rete assente, chiavi sbagliate, file aperto in Excel, CSV con codifica di Excel (cp1252), separatore `,` o `;`, colonne in ordine diverso, quantità scritte male: ognuno ha un messaggio in italiano che dice cosa fare. Un errore su una riga non ferma il lotto, e il report si produce sempre con quello che c'è.

## 4. Cose a cui forse non hai pensato

1. **Fisco.** Comprare lotti per rivenderli pezzo per pezzo, in modo continuativo, è attività commerciale. Con la partita IVA dell'officina:
   - per l'usato comprato da privati (eredità, smontaggi, Kleinanzeigen) esiste il **regime del margine**: l'IVA si paga solo sulla differenza tra vendita e acquisto, ma servono i documenti d'acquisto giusti (dichiarazione del cedente privato). Per i pezzi **NOS comprati con fattura** da un'officina che chiude si applica invece l'IVA ordinaria (e quella d'acquisto si detrae). Il programma permette di scegliere il regime (`margine`, `ordinario`, `forfettario`) perché cambia molto il prezzo massimo: **fallo verificare al commercialista**.
   - In regime forfettario l'IVA sulle commissioni eBay (fatturate dall'estero) di solito non si recupera: si imposta `iva_su_commissioni_pct = 22`.
   - **DAC7**: le piattaforme online (eBay compresa) comunicano al fisco chi supera 30 vendite o 2.000 € l'anno. Il conto privato "per fare prima" non è una scappatoia, e da professionale paghi commissioni (12% + 0,35 € per ordine nei ricambi moto) che il programma conteggia.
2. **Le commissioni eBay si pagano anche sulla spedizione**, non solo sul prezzo del pezzo: conteggiato.
3. **Da professionale** devi garantire il recesso di 14 giorni e la garanzia legale (sull'usato riducibile a 12 mesi): ci saranno resi. Ho messo un costo medio dei resi (3% del prezzo, modificabile).
4. **Capitale fermo e saturazione.** Un pezzo che si vende in 18 mesi vale meno di uno che si vende in una settimana. Il programma lo considera in modo semplice: quota di invenduto, valore ridotto oltre i primi 2 pezzi uguali, fiducia più bassa se i dati sono pochi. E dagli annunci spariti si vede quanto gira un pezzo.
5. **La regola 80/20 dei lotti.** Di solito 5–10 pezzi fanno l'80% del valore. Il report è ordinato dal pezzo che giustifica di più il prezzo: controlla bene quelli in cima, gli altri contano poco.
6. **Minuteria e pezzi da pochi euro**: sotto ~8 € di netto il report dice "vendi in blocco" (lotti misti, "Konvolut" su Kleinanzeigen, o a un'altra officina) e non li conta nel prezzo massimo. Sono un guadagno extra, non la base dell'offerta.
7. **Pezzi ingombranti** (telai, carter, forcelle, ruote): la spedizione verso la Germania si mangia la differenza di prezzo. Spesso conviene la vendita con ritiro (Subito, Kleinanzeigen). Per i **telai** servono i documenti: un telaio punzonato senza documenti ha un mercato diverso e qualche rischio.
8. **Codici sostituiti.** BMW ha cambiato molti codici negli anni: lo stesso pezzo può avere 2–3 numeri. Il report ha il link a RealOEM, che mostra modelli compatibili e sostituzioni. Nel file puoi mettere più righe, una per codice.
9. **Il prezzo del nuovo BMW** è un tetto naturale per un usato: il link "Prezzo nuovo BMW" (Leebmann24) aiuta a non sopravvalutare. Fanno eccezione i pezzi fuori produzione, dove il NOS vale di più.
10. **Su eBay.de vendi meglio in tedesco**, con il codice BMW nel titolo e le misure nella descrizione: chi compra ricambi boxer cerca quasi sempre per codice.
11. **Offerta d'apertura**: il report dà il massimo e un'offerta d'apertura (60% del massimo) per trattare con margine.

## 5. Cosa ho fatto diversamente, in sintesi

- Programma diviso in moduli piccoli (ricerca, eBay, statistiche, economia, storico, report) con test automatici (91 nella 2.1); nessuna dipendenza esterna, funziona da Python 3.8 (verificato su 3.8.20 e 3.13).
- Prezzo di riferimento **spedizione compresa**, separato per **nuovo/NOS** e **usato** (con difettosi esclusi), su ogni mercato.
- **Netto per pezzo e prezzo massimo del lotto** con commissioni, spedizione, imballo, resi, tempo, IVA secondo il regime, costi fissi del lotto e rendimento minimo, tutto in `config.ini`.
- **Doppioni**: stesso annuncio trovato da due ricerche, stesso venditore con lo stesso titolo e prezzo, stesso annuncio visto da eBay.de e da eBay.it: contati una volta.
- **Storico SQLite**: andamento dei prezzi, annunci spariti, venduti registrati, cache, contatore chiamate (`--storico CODICE` per vederlo).
- **Report** leggibile dal telefono (le righe diventano schede), con per ogni pezzo: prezzo realizzabile e netto per mercato, dove vendere e a che prezzo mettere l'inserzione, fiducia, motivi degli scarti e link per verificare.
- **Dizionario** di circa 140 ricambi boxer con classi di ingombro, plurali, sinonimi ed esclusioni, ampliabile senza toccare il codice (`dizionario_extra.csv`).

## 5-bis. Versione 2.1: stati, coppie, revisione

- **Tre stati dell'usato** (più il nuovo/NOS): *revisionato* (überholt, revidiert, restauriert, revisionato), *funzionante*, *da revisionare* (für Bastler, zum Überholen, defekt, da revisionare). Ricavati dal titolo: il titolo conta più della condizione eBay, che è quasi sempre un generico "Gebraucht". Statistiche separate per stato: gli annunci revisionati non gonfiano più il prezzo di un pezzo da revisionare. Solo "kaputt/gebrochen/rotto" è scartato.
- **Sigle** (es. Bing 64/32/2030): se scritte nella descrizione, un 64/26 viene scartato.
- **Venduti senza stato**: con almeno 5 venduti, da revisionare = 25° percentile, funzionante = mediana, revisionato = 75° percentile. Se per uno stato mancano dati, lo si stima dagli altri con fattori configurabili.
- **Scenario revisione**: per i pezzi revisionabili si calcola anche "lo revisiono e lo vendo" (valore da revisionato − ricambi − ore × tua tariffa) e si tiene lo scenario che permette di pagare di più.
- **`--offline`** e **`--prezzo-richiesto`**: valutazione solo con i venduti, e confronto immediato con quanto chiede il venditore.

## 6. Limiti che restano (detti chiaramente)

- Finché non registri venduti o non si accumulano annunci spariti, la base sono gli annunci attivi × 0,85: è una stima.
- Il dizionario l'ho scritto io: le traduzioni tedesche sono quelle usate negli annunci, ma tu conosci i pezzi meglio di me. Se una ricerca per descrizione trova cose strane, apri "verifica a mano" e guarda cosa ha scartato.
- Le tariffe di spedizione predefinite sono indicative: **mettici le tue** (è la cosa che sposta di più il risultato sui pezzi piccoli).
- I venduti senza stato sono una media di pezzi diversi (rotti, completi, revisionati): i percentili sono un'approssimazione. Se sai lo stato di un venduto, scrivilo.
- "Accessori" inclusi in un lotto (es. pistoni di ricambio con i carburatori) non sono valutati: sono margine in più, non conteggiato.
- I codici della demo sono di esempio, non verificati sul catalogo BMW.
- Non ho potuto provare con le chiavi eBay vere (vedi sopra).
