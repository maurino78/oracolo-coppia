"""Comando principale: python boxer_stock.py [codici.csv] [--demo] ..."""

from __future__ import annotations

import argparse
import logging
import os
import pathlib
import sys
import traceback
import webbrowser
from datetime import datetime, timedelta
from typing import List, Optional

from . import VERSIONE
from .analisi import RisultatoRiga, analizza_riga
from .config import Config, ErroreConfig, leggi_chiavi
from .demo import CODICI_DEMO, VENDUTI_DEMO, http_finto
from .dizionario import Dizionario, carica_extra
from .ebay import ClientEbay, ErroreChiavi, ErroreEbay, ErroreLimite, ErroreRete
from .economia import riepiloga, valuta
from .ingresso import ErroreIngresso, leggi_codici, leggi_venduti
from .report import scrivi_csv, scrivi_html
from .ricerca import SIGLA_MERCATO, chiave_pezzo, crea_ricerca
from .stati import NOME_STATO
from .storico import Storico
from .testo import euro, normalizza, numero, pulisci_codice

log = logging.getLogger("boxer_stock")


def _console_sicura():
    for flusso in (sys.stdout, sys.stderr):
        try:
            flusso.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def _euro_arg(s: str) -> float:
    """Accetta 150, 150,50, 1.200 ..."""
    try:
        v = numero(s)
    except ValueError:
        raise argparse.ArgumentTypeError("'{}' non è un numero".format(s))
    if v < 0:
        raise argparse.ArgumentTypeError("non può essere negativo")
    return v


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="boxer_stock",
        description="Valuta un lotto di ricambi BMW boxer 2V: quanto vale, dove venderlo, quanto pagarlo al massimo.")
    p.add_argument("file", nargs="?", default="codici.csv", help="lista dei ricambi (predefinito: codici.csv)")
    p.add_argument("--demo", action="store_true", help="prova con dati finti, senza internet e senza chiavi")
    p.add_argument("--config", default="config.ini", help="file di configurazione (predefinito: config.ini)")
    p.add_argument("--costi-lotto", type=_euro_arg, default=None, metavar="EURO",
                   help="costi fissi per prendere il lotto (viaggio, furgone...)")
    p.add_argument("--profilo", choices=("professionale", "privato"), help="sovrascrive [vendita] profilo")
    p.add_argument("--roi", type=_euro_arg, metavar="PCT", help="rendimento minimo voluto in %% (sovrascrive config)")
    p.add_argument("--offline", action="store_true",
                   help="senza internet e senza chiavi: valuta solo con i venduti registrati (venduti.csv)")
    p.add_argument("--prezzo-richiesto", type=_euro_arg, default=None, metavar="EURO",
                   help="prezzo chiesto dal venditore: il report dice se sta sotto il massimo")
    p.add_argument("--senza-cache", action="store_true", help="ignora le risposte salvate nelle ultime ore")
    p.add_argument("--no-apri", action="store_true", help="non aprire il report nel browser")
    p.add_argument("--verifica-chiavi", action="store_true", help="controlla solo che le chiavi eBay funzionino")
    p.add_argument("--storico", metavar="CODICE_O_TESTO", help="mostra lo storico dei prezzi di un pezzo")
    g = p.add_argument_group("sorveglianza quotidiana (rastrello su tutti gli eBay europei)")
    g.add_argument("--sorveglia", action="store_true",
                   help="cerca gli annunci nuovi di boxer 2 valvole e manda la mail (con --demo: prova finta)")
    g.add_argument("--non-inviare", action="store_true", help="con --sorveglia: prepara il report ma non manda la mail")
    g.add_argument("--automatico", action="store_true",
                   help="usato dall'avvio pianificato: niente browser, un nuovo tentativo se manca la rete")
    g.add_argument("--prova-mail", action="store_true", help="manda una mail di prova con le impostazioni di sorveglia.ini")
    g.add_argument("--prova-avvisi", action="store_true",
                   help="legge le mail di avviso di Kleinanzeigen, Subito... degli ultimi 7 giorni e mostra gli annunci")
    g.add_argument("--leggi-avviso", metavar="FILE.eml", help="mostra cosa capisce di una mail di avviso salvata")
    g.add_argument("--pianifica", action="store_true",
                   help="avvio automatico in Windows agli orari di sorveglia.ini")
    g.add_argument("--rimuovi-pianificazione", action="store_true", help="toglie l'avvio automatico")
    g.add_argument("--stato-pianificazione", action="store_true", help="mostra se l'avvio automatico è attivo")
    g.add_argument("--sorveglia-config", default="sorveglia.ini", metavar="FILE",
                   help="impostazioni della sorveglianza (predefinito: sorveglia.ini)")
    p.add_argument("--versione", action="version", version="Boxer Stock " + VERSIONE)
    return p


def _percorso(base: str, nome: str) -> str:
    return nome if os.path.isabs(nome) else os.path.join(base, nome)


def _imposta_log(cartella_dati: str) -> None:
    os.makedirs(cartella_dati, exist_ok=True)
    h = logging.FileHandler(os.path.join(cartella_dati, "boxer_stock.log"), encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    for vecchio in log.handlers:
        vecchio.close()
    log.handlers[:] = [h]
    log.setLevel(logging.INFO)


def mostra_storico(storico: Storico, testo: str) -> int:
    cod = pulisci_codice(testo)
    chiave = chiave_pezzo(cod, testo)
    serie = storico.serie(chiave)
    if not serie:
        simili = storico.chiavi_simili(cod or normalizza(testo))
        if not simili:
            print("Nessuno storico per '{}'.".format(testo))
            return 1
        print("Nessuno storico esatto. Pezzi simili nello storico:")
        for s in simili[:20]:
            print("  ", s[2:])
        return 1
    print("Storico di {}  (mediana del prezzo totale, spedizione compresa)".format(chiave[2:]))
    print("{:<17} {:<3} {:<7} {:>4} {:>9} {:>9} {:>9}".format("data", "", "cond", "n", "min", "mediana", "max"))
    for data, m, cond, n, mn, med, mx in serie:
        if not n:
            continue
        print("{:<17} {:<3} {:<7} {:>4} {:>9} {:>9} {:>9}".format(
            data[:16], SIGLA_MERCATO.get(m, m), cond, n, euro(mn), euro(med), euro(mx)))
    return 0


def esegui(argv: Optional[List[str]] = None, base: Optional[str] = None) -> int:
    _console_sicura()
    args = _parser().parse_args(argv)
    base = base or os.getcwd()
    dati = os.path.join(base, "dati")
    _imposta_log(dati)
    try:
        return _esegui(args, base, dati)
    except KeyboardInterrupt:
        print("\nInterrotto.")
        return 130
    except Exception as ex:  # ultima rete di sicurezza: messaggio chiaro + dettagli nel log
        log.error("errore imprevisto: %s\n%s", ex, traceback.format_exc())
        print("\nERRORE IMPREVISTO: {}\nI dettagli sono in {}".format(ex, os.path.join(dati, "boxer_stock.log")))
        return 3


def _esegui(args, base: str, dati: str) -> int:
    try:
        cfg = Config(_percorso(base, args.config))
    except ErroreConfig as ex:
        print("ERRORE nella configurazione: {}".format(ex))
        return 2
    if args.profilo:
        cfg.imposta("vendita", "profilo", args.profilo)
    if args.roi is not None:
        cfg.imposta("vendita", "roi_obiettivo_pct", args.roi)
    costi_fissi = args.costi_lotto if args.costi_lotto is not None else cfg.f("lotto", "costi_fissi")

    voci_extra, avv_diz = carica_extra(_percorso(base, "dizionario_extra.csv"))
    diz = Dizionario(voci_extra)

    if args.storico:
        st = Storico(os.path.join(dati, "storico.sqlite"))
        try:
            return mostra_storico(st, args.storico)
        finally:
            st.chiudi()

    adesso = datetime.now().replace(microsecond=0)
    if (args.sorveglia or args.prova_mail or args.prova_avvisi or args.leggi_avviso or args.pianifica or args.rimuovi_pianificazione
            or args.stato_pianificazione):
        from .cli_sorveglia import comando_sorveglianza
        return comando_sorveglianza(args, cfg, diz, base, dati, adesso, _chiave_venduto)
    if args.demo:
        return _demo(args, cfg, diz, base, dati, adesso, costi_fissi)

    if args.offline:
        storico = Storico(os.path.join(dati, "storico.sqlite"))
        try:
            print("SENZA RETE: valuto solo con i venduti registrati e lo storico.\n")
            return _analizza(_percorso(base, args.file), cfg, diz, storico, None, base, adesso, costi_fissi, args,
                             demo=False, avvisi_extra=avv_diz)
        finally:
            storico.chiudi()

    cid, sec, origine = leggi_chiavi(_percorso(base, "ebay_chiavi.txt"))
    if not cid or not sec:
        print("Mancano le chiavi eBay.\n"
              "  1) Crea il file ebay_chiavi.txt accanto al programma con:\n"
              "       client_id=LA-TUA-APP-ID\n"
              "       client_secret=IL-TUO-CERT-ID\n"
              "  2) Le chiavi si ottengono gratis su developer.ebay.com (vedi LEGGIMI.md).\n"
              "  Per provare subito senza chiavi:  python boxer_stock.py --demo\n"
              "  Per valutare solo con i tuoi venduti:  python boxer_stock.py codici.csv --offline")
        return 2

    storico = Storico(os.path.join(dati, "storico.sqlite"))
    try:
        storico.pulisci_cache(adesso, cfg.f("api", "cache_ore"))
        client = ClientEbay(cid, sec, cfg, storico)
        if args.verifica_chiavi:
            try:
                print(client.verifica() + " (chiavi da {})".format(origine))
                print("Chiamate usate oggi: {} su {}".format(storico.chiamate_oggi(adesso),
                                                           cfg.i("api", "limite_chiamate_giorno")))
                return 0
            except ErroreEbay as ex:
                print("ERRORE: {}".format(ex))
                return 2
        percorso_in = _percorso(base, args.file)
        return _analizza(percorso_in, cfg, diz, storico, client, base, adesso, costi_fissi, args,
                         demo=False, avvisi_extra=avv_diz, usa_cache=not args.senza_cache)
    finally:
        storico.chiudi()


def _demo(args, cfg, diz, base, dati, adesso, costi_fissi) -> int:
    print("MODALITÀ DEMO: dati inventati, nessuna connessione a internet.\n")
    cartella = os.path.join(dati, "demo")
    os.makedirs(cartella, exist_ok=True)
    db = os.path.join(cartella, "storico_demo.sqlite")
    if os.path.exists(db):
        os.remove(db)
    codici = os.path.join(cartella, "codici_demo.csv")
    venduti = os.path.join(cartella, "venduti_demo.csv")
    with open(codici, "w", encoding="utf-8") as fh:
        fh.write(CODICI_DEMO)
    with open(venduti, "w", encoding="utf-8") as fh:
        fh.write(VENDUTI_DEMO)
    storico = Storico(db)
    try:
        # primo giro "35 giorni fa": serve a riempire lo storico (trend e annunci spariti)
        prima = adesso - timedelta(days=35)
        righe, _ = leggi_codici(codici)
        es0 = storico.nuova_esecuzione(prima, codici, True)
        c0 = ClientEbay("demo", "demo", cfg, storico, http=http_finto(0), dormi=lambda s: None,
                        adesso=lambda: prima)
        for r in righe:
            analizza_riga(r, _ricerca_riga(r, diz), c0, storico, cfg, prima, es0)
        client = ClientEbay("demo", "demo", cfg, storico, http=http_finto(1), dormi=lambda s: None,
                            adesso=lambda: adesso)
        return _analizza(codici, cfg, diz, storico, client, base, adesso, costi_fissi, args, demo=True,
                         percorso_venduti=venduti)
    finally:
        storico.chiudi()


def _analizza(percorso_in, cfg, diz, storico, client, base, adesso, costi_fissi, args, demo: bool,
              avvisi_extra=None, usa_cache=True, percorso_venduti=None) -> int:
    try:
        righe, avvisi = leggi_codici(percorso_in)
    except ErroreIngresso as ex:
        print("ERRORE: {}".format(ex))
        if not os.path.exists(percorso_in):
            print("Crea il file con le colonne  codice;descrizione;quantita  (vedi codici_esempio.csv)")
        return 2
    avvisi = list(avvisi_extra or []) + avvisi

    venduti, avv_v = leggi_venduti(percorso_venduti or os.path.join(base, "venduti.csv"))
    avvisi += avv_v
    if venduti:
        nuovi = storico.importa_venduti(venduti, lambda v: _chiave_venduto(v, diz))
        if nuovi:
            print("Registrati {} nuovi prezzi di vendita da venduti.csv".format(nuovi))

    es = storico.nuova_esecuzione(adesso, percorso_in, demo)
    errori: List[str] = []
    risultati: List[RisultatoRiga] = []
    bloccato = ""
    print("Analizzo {} righe da {}\n".format(len(righe), os.path.basename(percorso_in)))
    for k, r in enumerate(righe, 1):
        ric = _ricerca_riga(r, diz)
        etichetta = ric.etichetta + (" ({})".format(r.descrizione) if r.codice and r.descrizione else "")
        if bloccato:
            ris = RisultatoRiga(r, ric, errore="non cercato: " + bloccato)
        else:
            try:
                ris = analizza_riga(r, ric, client, storico, cfg, adesso, es, usa_cache=usa_cache)
            except ErroreChiavi as ex:
                bloccato = str(ex)
                errori.append("Chiavi eBay: {}".format(ex))
                ris = RisultatoRiga(r, ric, errore=str(ex))
            except ErroreRete as ex:
                bloccato = "nessuna connessione"
                errori.append("{} Le righe rimaste non sono state cercate: rilancia quando la rete funziona "
                              "(le ricerche già fatte restano in cache).".format(ex))
                ris = RisultatoRiga(r, ric, errore=str(ex))
            except ErroreLimite as ex:
                bloccato = "limite chiamate raggiunto"
                errori.append("{} Rilancia domani: le righe già cercate restano in cache.".format(ex))
                ris = RisultatoRiga(r, ric, errore=str(ex))
            except ErroreEbay as ex:
                errori.append("Riga {}: {}".format(r.numero, ex))
                ris = RisultatoRiga(r, ric, errore=str(ex))
            except Exception as ex:  # un errore su una riga non deve fermare il lotto
                log.error("riga %s: %s\n%s", r.numero, ex, traceback.format_exc())
                errori.append("Riga {}: errore imprevisto ({}), dettagli nel log".format(r.numero, ex))
                ris = RisultatoRiga(r, ric, errore=str(ex))
        if ris.mercati:
            valuta(ris, cfg)
        risultati.append(ris)
        _stampa_riga(k, len(righe), etichetta, ris)

    riep = riepiloga(risultati, cfg, costi_fissi, getattr(args, "prezzo_richiesto", None))
    cartella_rep = os.path.join(base, "report")
    os.makedirs(cartella_rep, exist_ok=True)
    nome = "report_{}{}".format("demo_" if demo else "", adesso.strftime("%Y%m%d_%H%M"))
    p_html = os.path.join(cartella_rep, nome + ".html")
    p_csv = os.path.join(cartella_rep, nome + ".csv")
    info = {
        "demo": demo, "data": adesso.strftime("%d/%m/%Y %H:%M"), "file": os.path.basename(percorso_in),
        "fonte": ("senza rete: solo venduti registrati e storico" if client is None else
                  "chiamate API: {}, da cache: {}".format(getattr(client, "chiamate_fatte", 0),
                                                         getattr(client, "da_cache", 0))),
        "avvisi": avvisi, "errori": errori,
    }
    try:
        scrivi_html(p_html, risultati, riep, cfg, info)
        scrivi_csv(p_csv, risultati)
    except PermissionError:
        print("ERRORE: non riesco a scrivere il report (file aperto in Excel?). Chiudilo e rilancia.")
        return 1

    print("\n" + "=" * 64)
    print(" Valore di mercato del lotto:   {:>12}".format(euro(riep.valore_mercato)))
    print(" Netto atteso (prima dell'IVA): {:>12}".format(euro(riep.netto_atteso)))
    print(" MASSIMO DA PAGARE:             {:>12}".format(euro(riep.massimo)))
    print(" Offerta d'apertura:            {:>12}".format(euro(riep.offerta_apertura)))
    print(" Utile atteso all'apertura:     {:>12}".format(euro(riep.utile_all_apertura)))
    if riep.prezzo_richiesto is not None:
        diff = riep.prezzo_richiesto - riep.massimo
        print(" Prezzo richiesto:              {:>12}   ({} {} il massimo)".format(
            euro(riep.prezzo_richiesto), euro(abs(diff)), "SOPRA" if diff > 0 else "sotto"))
        print(" Utile atteso pagando il richiesto: {:>8}   (rendimento {:.0f}%)".format(
            euro(riep.utile_al_richiesto), riep.rendimento_al_richiesto_pct))
    print(" Dove vendere: eBay.de {} pezzi, eBay.it {} pezzi; in blocco {} righe".format(
        riep.per_mercato.get("EBAY_DE", 0), riep.per_mercato.get("EBAY_IT", 0), riep.in_blocco))
    print("=" * 64)
    _stampa_scenari(risultati)
    for x in avvisi:
        print(" avviso: " + x)
    for x in errori:
        print(" PROBLEMA: " + x)
    print("\nReport:  {}\nExcel:   {}".format(p_html, p_csv))
    if not args.no_apri:
        try:
            webbrowser.open(pathlib.Path(p_html).resolve().as_uri())
        except Exception:
            pass
    return 1 if errori else 0


def _stampa_riga(k: int, tot: int, etichetta: str, ris: RisultatoRiga) -> None:
    v = ris.valutazione
    testa = "[{:>2}/{}] {:<38.38}".format(k, tot, etichetta)
    if ris.errore and not ris.mercati:
        print(testa + " ! " + ris.errore[:60])
        return
    conta = " ".join("{} {:>2}".format(SIGLA_MERCATO[m], len(dm.accettati)) for m, dm in ris.mercati.items())
    if v and v.migliore:
        esito = "netto {:>7}  max {:>7}  {}{}{}".format(
            euro(v.netto_unit), "blocco" if v.blocco else euro(v.max_riga), SIGLA_MERCATO[v.migliore],
            " revisionato" if v.scelto == "revisionato" else "",
            "" if v.fiducia != "bassa" else " (pochi dati)")
    else:
        esito = "nessun prezzo"
    print("{} {}  {}".format(testa, conta, esito))


def _stampa_scenari(risultati: List[RisultatoRiga]) -> None:
    """Per i pezzi revisionabili: confronto così com'è / revisionato."""
    for ris in risultati:
        v = ris.valutazione
        if not v or not v.revisione or not v.cosi:
            continue
        c, rv = v.cosi, v.revisione
        print(" {}  [{} · {}]".format(ris.ricerca.etichetta[:50], NOME_STATO.get(v.stato, v.stato), v.unita))
        if c.stima:
            print("   così com'è:  vale {:>9}  netto {:>9}  max {:>9}  ({}, fiducia {})".format(
                euro(c.stima.rif_totale), euro(c.netto_unit), euro(c.max_riga), c.stima.fonte, c.fiducia))
        if rv.stima:
            print("   revisionato: vale {:>9}  − revisione {:>8} = netto {:>9}  max {:>9}".format(
                euro(rv.stima.rif_totale), euro(rv.costo_revisione_unit), euro(rv.netto_unit), euro(rv.max_riga)))
        print("   → conviene {}".format("REVISIONARLO" if v.scelto == "revisionato" else "venderlo COSÌ COM'È"))
    print()


def _ricerca_riga(r, diz):
    return crea_ricerca(r.codice, r.descrizione, diz, r.classe, r.unita, r.condizione)


def _chiave_venduto(v, diz) -> str:
    """Chiave di un venduto registrato; completa anche l'unità se non è scritta."""
    ric = crea_ricerca(v.codice, v.descrizione, diz, unita=v.unita)
    v.unita = ric.unita
    return ric.chiave_venduti


def main() -> None:
    base = os.path.dirname(os.path.abspath(sys.argv[0]))
    sys.exit(esegui(sys.argv[1:], base))
