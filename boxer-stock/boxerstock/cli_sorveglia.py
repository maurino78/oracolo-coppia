"""Comandi della sorveglianza: --sorveglia, --prova-mail, --pianifica, --rimuovi-pianificazione."""

from __future__ import annotations

import logging
import os
import pathlib
import time
import webbrowser
from datetime import datetime, timedelta

from .config import leggi_chiavi
from .avvisi import ErroreAvvisi, annunci_da_mail, leggi_casella
from .demo_sorveglia import http_finto_sorveglia, mail_avvisi_finte
from .ebay import ClientEbay
from .ingresso import leggi_venduti
from .pianifica import ErrorePianifica, leggi_giorni, leggi_orari, mostra, pianifica, rimuovi
from .posta import ErroreMail, ImpostazioniMail, componi, invia, leggi_password
from .sorveglianza import (ConfigSorveglia, ErroreSorveglia, Rapporto, esegui_giro, html_mail, leggi_ricerche,
                           oggetto_mail, prepara_config, testo_mail)
from .storico import Storico

log = logging.getLogger("boxer_stock")


def comando_sorveglianza(args, cfg, diz, base: str, dati: str, adesso: datetime, chiave_venduto) -> int:
    percorso, creato = prepara_config(base, args.sorveglia_config)
    if creato:
        print("Ho creato {}: aprilo con il Blocco note e scrivi l'account che spedisce (mittente),\n"
              "il tuo indirizzo che riceve (destinatari) e gli orari. La password per le app del\n"
              "mittente va in mail_password.txt (una riga sola).\n".format(os.path.basename(percorso)))
    try:
        cs = ConfigSorveglia(percorso)
    except ErroreSorveglia as ex:
        print("ERRORE: {}".format(ex))
        return 2
    imp = ImpostazioniMail(cs, os.path.join(base, "mail_password.txt"))

    if args.rimuovi_pianificazione:
        print(rimuovi())
        return 0
    if args.stato_pianificazione:
        print(mostra())
        return 0
    if args.pianifica:
        try:
            orari = leggi_orari(cs.s("orari", "orari"))
            giorni = leggi_giorni(cs.s("orari", "giorni"))
            print(pianifica(orari, giorni, base))
        except ErrorePianifica as ex:
            print("ERRORE: {}".format(ex))
            return 2
        for p in imp.problemi():
            print(" attenzione: " + p)
        return 0
    if args.leggi_avviso:
        return _leggi_avviso(args.leggi_avviso)
    if args.prova_avvisi:
        return _prova_avvisi(cs, imp, base, adesso)
    if args.prova_mail:
        return _prova_mail(imp, adesso)
    return _sorveglia(args, cfg, cs, imp, diz, base, dati, adesso, chiave_venduto)


def _prova_mail(imp: ImpostazioniMail, adesso: datetime) -> int:
    problemi = imp.problemi()
    if problemi:
        print("Non posso mandare la mail:")
        for p in problemi:
            print("  - " + p)
        return 2
    m = componi(imp, "{}: mail di prova".format(imp.oggetto),
                "Mail di prova di Boxer Stock ({}).\n\nSe la leggi, la sorveglianza quotidiana può scriverti.\n"
                "Mittente: {}\nDestinatari: {}\n".format(adesso.strftime("%d/%m/%Y %H:%M"), imp.mittente,
                                                        ", ".join(imp.destinatari)))
    try:
        invia(imp, m)
    except ErroreMail as ex:
        print("ERRORE: {}".format(ex))
        return 1
    print("Mail di prova spedita da {} a {}. Controlla anche nello spam.".format(imp.mittente, ", ".join(imp.destinatari)))
    return 0


def _importa_venduti(storico: Storico, base: str, diz, chiave_venduto) -> None:
    venduti, _ = leggi_venduti(os.path.join(base, "venduti.csv"))
    if venduti:
        storico.importa_venduti(venduti, lambda v: chiave_venduto(v, diz))


def _casella(cs: ConfigSorveglia, imp: ImpostazioniMail, base: str):
    """(server, porta, utente, password, cartella) della casella dove arrivano le mail di avviso."""
    utente = cs.s("avvisi", "utente") or imp.utente
    nome = cs.s("avvisi", "file_password") or "mail_password.txt"
    password = leggi_password(nome if os.path.isabs(nome) else os.path.join(base, nome))
    return cs.s("avvisi", "server"), cs.i("avvisi", "porta"), utente, password, cs.s("avvisi", "cartella")


def _lettore_avvisi(cs, imp, base: str, demo: bool):
    if demo:
        return lambda dal, letta: [x for x in mail_avvisi_finte() if not letta(x[0])]
    if not cs.si("avvisi", "attiva"):
        return None
    server, porta, utente, password, cartella = _casella(cs, imp, base)
    if not utente or not password:
        def manca(dal, letta):
            raise ErroreAvvisi("in sorveglia.ini [avvisi] manca l'account (utente) o la sua password per le app")
        return manca
    massimo = cs.i("avvisi", "mail_massime")
    return lambda dal, letta: leggi_casella(server, porta, utente, password, cartella, dal, letta, massimo=massimo)


def _prova_avvisi(cs, imp, base: str, adesso: datetime) -> int:
    server, porta, utente, password, cartella = _casella(cs, imp, base)
    if not utente or not password:
        print("In sorveglia.ini [avvisi] scrivi l'account dove arrivano le mail di avviso (utente) e metti la sua\n"
              "password per le app nel file indicato da file_password.")
        return 2
    print("Leggo {} su {} (ultimi 7 giorni, sola lettura)...".format(utente, server))
    try:
        mail = leggi_casella(server, porta, utente, password, cartella, adesso - timedelta(days=7), lambda m: False)
    except ErroreAvvisi as ex:
        print("ERRORE: {}".format(ex))
        return 1
    if not mail:
        print("Nessuna mail di avviso negli ultimi 7 giorni da Kleinanzeigen, Subito, willhaben, leboncoin,\n"
              "Marktplaats, 2dehands o tutti.ch. Hai salvato le ricerche con l'avviso via mail?")
        return 0
    for _, grezza in mail:
        _stampa_avviso(grezza)
    return 0


def _leggi_avviso(percorso: str) -> int:
    """Prova a leggere una mail di avviso salvata come file .eml (per controllare che venga capita)."""
    try:
        with open(percorso, "rb") as fh:
            grezza = fh.read()
    except OSError as ex:
        print("ERRORE: non riesco ad aprire {} ({})".format(percorso, ex))
        return 2
    return 0 if _stampa_avviso(grezza) else 1


def _stampa_avviso(grezza: bytes) -> bool:
    sito, annunci, oggetto = annunci_da_mail(grezza)
    if sito is None:
        print("- '{}': non è una mail di avviso di un sito conosciuto".format(oggetto))
        return False
    print("- {} · '{}': {} annunci".format(sito.nome, oggetto, len(annunci)))
    for a in annunci:
        print("    {:<55.55} {:>10}{}".format(a.titolo, "{:.0f} €".format(a.prezzo) if a.prezzo else "?",
                                             " VB" if a.trattabile else ""))
    return bool(annunci)


def _sorveglia(args, cfg, cs: ConfigSorveglia, imp: ImpostazioniMail, diz, base, dati, adesso, chiave_venduto) -> int:
    ricerche, avvisi = leggi_ricerche(os.path.join(base, "sorveglia_ricerche.csv"))
    demo = bool(args.demo)
    if demo:
        print("SORVEGLIANZA DEMO: annunci inventati, nessuna connessione e nessuna mail.\n")
        cartella = os.path.join(dati, "demo")
        os.makedirs(cartella, exist_ok=True)
        db = os.path.join(cartella, "storico_sorveglia_demo.sqlite")
        if os.path.exists(db):
            os.remove(db)
        storico = Storico(db)
    else:
        cid, sec, _ = leggi_chiavi(os.path.join(base, "ebay_chiavi.txt"))
        if not cid or not sec:
            print("Mancano le chiavi eBay (ebay_chiavi.txt): vedi LEGGIMI.md. Per provare: --sorveglia --demo")
            _avvisa_problema(imp, cs, args, adesso, "mancano le chiavi eBay (ebay_chiavi.txt)")
            return 2
        storico = Storico(os.path.join(dati, "storico.sqlite"))
    try:
        _importa_venduti(storico, base, diz, chiave_venduto)
        if demo:
            prima = adesso - timedelta(days=8)
            c0 = ClientEbay("demo", "demo", cfg, storico, http=http_finto_sorveglia(0, adesso),
                            dormi=lambda s: None, adesso=lambda: prima)
            esegui_giro(c0, storico, cfg, cs, diz, ricerche, prima, demo=True)
            client = ClientEbay("demo", "demo", cfg, storico, http=http_finto_sorveglia(1, adesso),
                                dormi=lambda s: None, adesso=lambda: adesso)
        else:
            client = ClientEbay(cid, sec, cfg, storico)
        print("Cerco su {} siti eBay: {}".format(len(cs.siti()), ", ".join(s.nome for s in cs.siti())))
        lettore = _lettore_avvisi(cs, imp, base, demo)
        rap = esegui_giro(client, storico, cfg, cs, diz, ricerche, adesso, demo=demo, avvisi=lettore)
        if rap.bloccato.startswith("rete") and args.automatico and not rap.nuovi:
            log.warning("sorveglianza: rete assente, riprovo tra 10 minuti")
            time.sleep(600)
            adesso = datetime.now().replace(microsecond=0)
            client.adesso = lambda: datetime.now().replace(microsecond=0)
            rap = esegui_giro(client, storico, cfg, cs, diz, ricerche, adesso, demo=demo, avvisi=lettore)
    finally:
        storico.chiudi()
    rap.avvisi += avvisi
    return _consegna(args, cs, imp, rap, base, demo)


def _consegna(args, cs, imp, rap: Rapporto, base: str, demo: bool) -> int:
    cartella = os.path.join(base, "report")
    os.makedirs(cartella, exist_ok=True)
    nome = "sorveglianza_{}{}.html".format("demo_" if demo else "", rap.inizio.strftime("%Y%m%d_%H%M"))
    p_html = os.path.join(cartella, nome)
    pagina = html_mail(rap, cs)
    with open(p_html, "w", encoding="utf-8") as fh:
        fh.write(pagina)
    _stampa(rap)
    log.info("sorveglianza: %d nuovi, %d affari, %d lotti, %d chiamate, bloccato=%s",
             len(rap.nuovi), len(rap.affari), len(rap.lotti), rap.chiamate, rap.bloccato or "no")
    esito = 0 if not rap.bloccato else 1
    if demo or args.non_inviare:
        print("\nMail NON inviata ({}). Report: {}".format("demo" if demo else "--non-inviare", p_html))
        _apri(args, p_html)
        return esito
    if rap.vuoto and not rap.bloccato and not cs.si("mail", "invia_se_vuota"):
        print("\nNiente di nuovo: mail non inviata (sorveglia.ini [mail] invia_se_vuota = no). Report: " + p_html)
        return esito
    try:
        invia(imp, componi(imp, oggetto_mail(cs, rap), testo_mail(rap, cs), pagina))
        print("\nMail spedita a {}. Report: {}".format(", ".join(imp.destinatari), p_html))
    except ErroreMail as ex:
        log.error("sorveglianza: mail non spedita: %s", ex)
        print("\nERRORE mail: {}\nIl report è comunque qui: {}".format(ex, p_html))
        _apri(args, p_html)
        return 1
    return esito


def _avvisa_problema(imp, cs, args, adesso, problema: str) -> None:
    """In automatico, un problema che blocca la sorveglianza arriva per mail (se la mail è configurata)."""
    if not args.automatico or imp.problemi():
        return
    try:
        invia(imp, componi(imp, "{}: PROBLEMA sorveglianza {}".format(imp.oggetto, adesso.strftime("%d/%m")),
                           "La sorveglianza non è partita: {}.".format(problema)))
    except ErroreMail:
        pass


def _apri(args, percorso: str) -> None:
    if args.automatico or args.no_apri:
        return
    try:
        webbrowser.open(pathlib.Path(percorso).resolve().as_uri())
    except Exception:
        pass


def _stampa(rap: Rapporto) -> None:
    print("\n" + "=" * 64)
    print(" Annunci letti: {}   nuovi boxer 2 valvole: {}   già visti: {}   doppioni: {}".format(
        rap.letti, len(rap.nuovi), rap.gia_visti, rap.doppioni))
    print(" Affari sotto il massimo: {}   sotto il mercato: {}   lotti: {}   aste in chiusura: {}".format(
        len(rap.affari), len(rap.sotto_mercato), len(rap.lotti), len(rap.aste)))
    print(" Conclusi dall'ultimo giro: {}   registrati nello storico: {}   chiamate API: {}".format(
        len(rap.conclusi), rap.registrati, rap.chiamate))
    print("=" * 64)
    for t in rap.affari[:10]:
        print(" AFFARE  {:<50.50} costo {:>8}  max {:>8}".format(t.titolo, _e(t.totale), _e(t.massimo)))
    if rap.bloccato:
        print(" PROBLEMA: " + rap.bloccato)
    for x in rap.errori[:10]:
        print(" errore: " + x)
    for x in rap.avvisi:
        print(" avviso: " + x)


def _e(v) -> str:
    from .testo import euro
    return euro(v)


