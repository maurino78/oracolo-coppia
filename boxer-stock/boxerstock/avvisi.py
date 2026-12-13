"""Annunci da Kleinanzeigen, Subito, willhaben, leboncoin, Marktplaats, 2dehands e tutti.ch
presi dalle MAIL DI AVVISO che quei siti ti mandano per le ricerche salvate.

Il programma non entra in quei siti e non ne legge le pagine (le loro condizioni lo vietano):
legge in sola lettura la TUA casella di posta (IMAP), trova le mail di avviso arrivate dall'ultimo
giro e ne estrae titolo, prezzo e link degli annunci. Non segna le mail come lette e non le sposta.
"""

from __future__ import annotations

import email
import hashlib
import imaplib
import re
import socket
import ssl
import urllib.parse
from dataclasses import dataclass
from datetime import datetime
from email.header import decode_header, make_header
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Callable, List, Optional, Tuple

from .testo import normalizza


@dataclass(frozen=True)
class SitoAnnunci:
    codice: str
    nome: str
    domini: Tuple[str, ...]  # domini dei mittenti delle mail di avviso
    paese: str
    link: str  # espressione dei link agli annunci


SITI_ANNUNCI = (
    SitoAnnunci("KA", "Kleinanzeigen", ("kleinanzeigen.de",), "DE", r"kleinanzeigen\.de/s-anzeige/"),
    SitoAnnunci("SUB", "Subito", ("subito.it",), "IT", r"subito\.it/[\w\-/]+?-\d{6,}\.htm"),
    SitoAnnunci("WH", "willhaben", ("willhaben.at",), "AT", r"willhaben\.at/iad/kaufen-und-verkaufen/d/"),
    SitoAnnunci("LBC", "leboncoin", ("leboncoin.fr",), "FR", r"leboncoin\.fr/(?:ad/[\w\-]+/\d+|[\w\-]+/\d+\.htm)"),
    SitoAnnunci("MP", "Marktplaats", ("marktplaats.nl",), "NL", r"marktplaats\.nl/v/[^\s\"'<>]*?/m\d+"),
    SitoAnnunci("2DH", "2dehands", ("2dehands.be", "2ememain.be"), "BE", r"(?:2dehands|2ememain)\.be/v/[^\s\"'<>]*?/m\d+"),
    SitoAnnunci("TUT", "tutti.ch", ("tutti.ch",), "CH", r"tutti\.ch/[a-z]{2}/(?:vi|q)/"),
)


class ErroreAvvisi(Exception):
    pass


@dataclass
class AnnuncioMail:
    sito: str  # codice di SITI_ANNUNCI
    titolo: str
    prezzo: Optional[float]  # None = da chiedere / regalo / non scritto
    url: str
    trattabile: bool = False

    @property
    def id(self) -> str:
        return "ext:{}:{}".format(self.sito, hashlib.sha256(_url_pulito(self.url).encode("utf-8")).hexdigest()[:16])


def sito_da_mittente(mittente: str) -> Optional[SitoAnnunci]:
    dominio = parseaddr(mittente or "")[1].lower().rsplit("@", 1)[-1]
    for s in SITI_ANNUNCI:
        if any(dominio == d or dominio.endswith("." + d) for d in s.domini):
            return s
    return None


# ---------------------------------------------------------------- lettura della mail

class _Html(HTMLParser):
    """Sequenza di ('a', href, testo) e ('t', testo) nell'ordine della pagina."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pezzi: List[tuple] = []
        self._href: Optional[str] = None
        self._testo: List[str] = []
        self._salta = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "title"):
            self._salta += 1
        elif tag == "a":
            self._href = dict(attrs).get("href") or ""
            self._testo = []
        elif tag == "img" and self._href is not None:
            alt = dict(attrs).get("alt") or ""
            if alt:
                self._testo.append(alt)

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "title"):
            self._salta = max(0, self._salta - 1)
        elif tag == "a" and self._href is not None:
            self.pezzi.append(("a", self._href, _spazi(" ".join(self._testo))))
            self._href = None

    def handle_data(self, data):
        if self._salta:
            return
        if self._href is not None:
            self._testo.append(data)
        elif data.strip():
            self.pezzi.append(("t", _spazi(data)))


def _spazi(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace(" ", " ")).strip()


def _url_pulito(u: str) -> str:
    """Toglie i parametri di tracciamento (utm_..., ecc.): lo stesso annuncio ha lo stesso link."""
    p = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((p.scheme or "https", p.netloc.lower(), p.path.rstrip("/"), "", ""))


def link_annuncio(href: str, sito: SitoAnnunci) -> Optional[str]:
    """Il link all'annuncio, anche se nascosto dentro un link di tracciamento della newsletter."""
    if not href:
        return None
    candidati = [href]
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
        for valori in q.values():
            for v in valori:
                v = urllib.parse.unquote(v)
                if v.startswith("http"):
                    candidati.append(v)
    except ValueError:
        pass
    for c in candidati:
        if re.search(sito.link, c, re.IGNORECASE):
            return c
    return None


_RE_PREZZO = re.compile(
    r"(?:€|eur|chf|fr\.)\s?(\d{1,3}(?:[.\s']\d{3})*(?:,\d{1,2})?|\d+(?:,\d{1,2})?)"
    r"|(\d{1,3}(?:[.\s']\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)\s?(?:€|eur\b|euro\b|chf\b|\.-)",
    re.IGNORECASE)
_RE_TRATTABILE = re.compile(r"(?<![a-z])(vb|verhandlungsbasis|trattabile|n\.?\s?o\.?\s?t\.?\s?k\.?|bieden|"
                            r"a negocier|à négocier)(?![a-z])", re.IGNORECASE)
_NON_TITOLI = re.compile(
    r"(?<![a-zäöüé])(abmelden|unsubscribe|disiscriv\w*|cancella\w* iscrizione|impressum|datenschutz\w*|privacy|"
    r"einstellungen|suchauftr\w*|suchagent\w*|ricerca salvata|ricerche salvate|alle anzeigen|alle ergebnisse|"
    r"vedi tutti|tous les|toutes les|bekijk alle|app|hilfe|aiuto|kontakt)(?![a-zäöüé])"
    r"|^\s*(mehr|more|plus|meer|altro|ansehen|vedi|voir)\s*$", re.IGNORECASE)


def prezzo_da_testo(t: str) -> Optional[float]:
    if re.search(r"(?<![a-z])(zu verschenken|gratis|regalo|gratuit|te koop gevraagd)(?![a-z])", t, re.IGNORECASE):
        return None
    m = _RE_PREZZO.search(t or "")
    if not m:
        return None
    v = (m.group(1) or m.group(2)).replace(" ", "").replace("'", "")
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    elif re.search(r"\.\d{3}$", v):
        v = v.replace(".", "")
    try:
        x = float(v)
    except ValueError:
        return None
    return x if 0 < x < 1_000_000 else None


def annunci_da_html(html: str, sito: SitoAnnunci) -> List[AnnuncioMail]:
    p = _Html()
    try:
        p.feed(html or "")
        p.close()
    except Exception:  # HTML rotto: si tiene quello letto
        pass
    pezzi = p.pezzi
    # posizione di ogni annuncio: primo link che porta a lui
    blocchi: List[Tuple[int, str]] = []
    visti = {}
    for i, x in enumerate(pezzi):
        if x[0] == "a":
            u = link_annuncio(x[1], sito)
            if u:
                k = _url_pulito(u)
                if k not in visti:
                    visti[k] = u
                    blocchi.append((i, k))
    out = []
    for n, (inizio, k) in enumerate(blocchi):
        fine = blocchi[n + 1][0] if n + 1 < len(blocchi) else len(pezzi)
        # titolo: il testo più lungo dei link verso questo annuncio
        titoli = [x[2] for x in pezzi[inizio:fine] if x[0] == "a" and _url_pulito(link_annuncio(x[1], sito) or "") == k
                  and x[2] and not _NON_TITOLI.search(x[2])]
        testo = " ".join((x[2] if x[0] == "a" else x[1]) for x in pezzi[inizio:fine])
        titolo = max(titoli, key=len) if titoli else ""
        if not titolo:
            continue
        resto = testo.replace(titolo, " ", 1)
        out.append(AnnuncioMail(sito.codice, titolo, prezzo_da_testo(resto) or prezzo_da_testo(titolo), visti[k],
                                bool(_RE_TRATTABILE.search(resto))))
    return out


def annunci_da_testo(testo: str, sito: SitoAnnunci) -> List[AnnuncioMail]:
    """Mail solo testo: il titolo è la riga prima del link, il prezzo la prima cifra vicina."""
    righe = [r.strip() for r in (testo or "").splitlines()]
    out, visti = [], set()
    for i, r in enumerate(righe):
        for u in re.findall(r"https?://\S+", r):
            link = link_annuncio(u.rstrip(">).,"), sito)
            if not link or _url_pulito(link) in visti:
                continue
            visti.add(_url_pulito(link))
            vicine = [x for x in righe[max(0, i - 3):i] + [r.replace(u, "")] if x and "http" not in x]
            titolo = next((x for x in reversed(vicine) if len(x) > 8 and not prezzo_da_testo(x) and
                           not _NON_TITOLI.search(x)), "")
            if titolo:
                vicino = " ".join(righe[max(0, i - 3):i + 2])
                out.append(AnnuncioMail(sito.codice, titolo, prezzo_da_testo(vicino.replace(titolo, " ")), link,
                                        bool(_RE_TRATTABILE.search(vicino))))
    return out


def _testo_parte(parte) -> str:
    dati = parte.get_payload(decode=True) or b""
    cs = parte.get_content_charset() or "utf-8"
    try:
        return dati.decode(cs, "replace")
    except LookupError:
        return dati.decode("utf-8", "replace")


def annunci_da_mail(grezza: bytes) -> Tuple[Optional[SitoAnnunci], List[AnnuncioMail], str]:
    """(sito, annunci, oggetto) da una mail intera. Sito None = non è un avviso conosciuto."""
    m = email.message_from_bytes(grezza)
    sito = sito_da_mittente(m.get("From", ""))
    try:
        oggetto = str(make_header(decode_header(m.get("Subject", ""))))
    except Exception:
        oggetto = m.get("Subject", "")
    if sito is None:
        return None, [], oggetto
    html, testo = "", ""
    for parte in (m.walk() if m.is_multipart() else [m]):
        tipo = parte.get_content_type()
        if tipo == "text/html" and not html:
            html = _testo_parte(parte)
        elif tipo == "text/plain" and not testo:
            testo = _testo_parte(parte)
    annunci = annunci_da_html(html, sito) if html else []
    if not annunci and testo:
        annunci = annunci_da_testo(testo, sito)
    return sito, annunci, oggetto


# ---------------------------------------------------------------- casella IMAP

ConnettiImap = Callable[[str, int, float], object]

_MESI = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def connetti_imap(server: str, porta: int, timeout: float):
    try:
        return imaplib.IMAP4_SSL(server, porta, ssl_context=ssl.create_default_context(), timeout=timeout)
    except TypeError:  # Python 3.8: niente timeout
        socket.setdefaulttimeout(timeout)
        return imaplib.IMAP4_SSL(server, porta, ssl_context=ssl.create_default_context())


def leggi_casella(server: str, porta: int, utente: str, password: str, cartella: str, dal: datetime,
                  gia_letti: Callable[[str], bool], connetti: Optional[ConnettiImap] = None,
                  massimo: int = 300) -> List[Tuple[str, bytes]]:
    """(Message-ID, mail intera) degli avvisi arrivati dal giorno 'dal', in sola lettura."""
    connetti = connetti or connetti_imap
    try:
        c = connetti(server, porta, 60)
    except (OSError, socket.timeout, ssl.SSLError) as ex:
        raise ErroreAvvisi("server di posta {}:{} non raggiungibile ({})".format(server, porta, ex))
    try:
        try:
            c.login(utente, password)
        except imaplib.IMAP4.error as ex:
            raise ErroreAvvisi("la casella {} rifiuta utente o password ({}). Con Gmail serve la password per "
                               "le app e l'IMAP attivo".format(utente, _corto(ex)))
        stato, _ = c.select(_cartella_imap(cartella), readonly=True)
        if stato != "OK":
            raise ErroreAvvisi("cartella '{}' non trovata nella casella {}".format(cartella, utente))
        giorno = "{:02d}-{}-{}".format(dal.day, _MESI[dal.month - 1], dal.year)
        stato, dati = c.search(None, "SINCE", giorno)
        if stato != "OK":
            raise ErroreAvvisi("ricerca nella casella non riuscita")
        numeri = (dati[0] or b"").split()[-max(1, massimo) * 4:]
        out = []
        for n in reversed(numeri):  # dalle più recenti
            stato, d = c.fetch(n, "(BODY.PEEK[HEADER.FIELDS (FROM MESSAGE-ID)])")
            if stato != "OK" or not d or not isinstance(d[0], tuple):
                continue
            intest = email.message_from_bytes(d[0][1])
            if sito_da_mittente(intest.get("From", "")) is None:
                continue
            mid = (intest.get("Message-ID") or "").strip() or "n{}-{}".format(giorno, n.decode())
            if gia_letti(mid):
                continue
            stato, d = c.fetch(n, "(BODY.PEEK[])")
            if stato == "OK" and d and isinstance(d[0], tuple):
                out.append((mid, d[0][1]))
            if len(out) >= massimo:
                break
        return out
    except (imaplib.IMAP4.abort, OSError, socket.timeout) as ex:
        raise ErroreAvvisi("lettura della casella interrotta ({})".format(_corto(ex)))
    finally:
        try:
            c.logout()
        except Exception:
            pass


def _cartella_imap(nome: str) -> str:
    nome = nome or "INBOX"
    return '"{}"'.format(nome) if " " in nome and not nome.startswith('"') else nome


def _corto(ex) -> str:
    t = ex.args[0] if getattr(ex, "args", None) else ex
    if isinstance(t, bytes):
        t = t.decode("utf-8", "replace")
    return re.sub(r"\s+", " ", str(t))[:200]


def e_rumore(titolo: str) -> bool:
    """Titoli che non sono annunci (pulsanti, intestazioni)."""
    t = normalizza(titolo)
    return len(t) < 6 or bool(_NON_TITOLI.search(titolo))
