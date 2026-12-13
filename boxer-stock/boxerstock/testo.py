"""Normalizzazione dei testi, dei codici BMW e dei modelli (R45 ... R100)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Set

# ---------------------------------------------------------------- testo


def senza_accenti(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


_PUNTEGGIATURA = re.compile(r"[,;:()\[\]{}!?\"'+*_|#~<>=]")


def normalizza(s: Optional[str]) -> str:
    """Minuscolo, senza accenti/umlaut (ä->a, ß->ss), punteggiatura -> spazio.

    Si tengono '/' e '-' perché servono per i modelli (R90/6) e i codici."""
    if not s:
        return ""
    s = s.replace("ß", "ss").replace("ẞ", "ss").replace(" ", " ")
    s = senza_accenti(s.lower())
    s = _PUNTEGGIATURA.sub(" ", s)
    s = s.replace(".", " ")
    return re.sub(r"\s+", " ", s).strip()


def varianti_umlaut(termine: str) -> Set[str]:
    """'Stößel' -> {'stossel', 'stoessel'}: nei titoli si trovano entrambe."""
    t = termine.lower().replace("ß", "ss")
    a = normalizza(t)
    b = normalizza(t.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue"))
    return {a, b}


def parole(s: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", normalizza(s))


# ---------------------------------------------------------------- codici BMW


def pulisci_codice(s: Optional[str]) -> str:
    """Restituisce solo le cifre se sono un codice plausibile (7-11 cifre), altrimenti ''.

    I codici BMW hanno 11 cifre (es. 11 12 1 335 060); spesso si citano
    anche solo le ultime 7."""
    cifre = re.sub(r"\D", "", s or "")
    return cifre if 7 <= len(cifre) <= 11 else ""


def codice_spaziato(c: str) -> str:
    """11121335060 -> '11 12 1 335 060' (formato del catalogo BMW)."""
    if len(c) != 11:
        return c
    return "{} {} {} {} {}".format(c[0:2], c[2:4], c[4], c[5:8], c[8:11])


def compatta_numeri(testo: str) -> str:
    """Toglie spazi, punti, trattini e barre in mezzo alle cifre."""
    return re.sub(r"(?<=\d)[\s.\-/]+(?=\d)", "", testo or "")


def _regex_codice(cifre: str):
    # tra una cifra e l'altra sono ammessi spazio, punto, trattino o barra (max 2 caratteri)
    corpo = r"[\s.\-/]{0,2}".join(re.escape(c) for c in cifre)
    return re.compile(r"(?<![\d])" + corpo + r"(?![\d])")


def titolo_ha_codice(titolo: str, codice: str) -> bool:
    """Il titolo contiene il codice, scritto unito o con separatori (11 12 1 335 060, 11-12-1-335-060).
    Accetta anche le sole ultime 7 cifre (1335060), molto usate negli annunci."""
    if not codice:
        return False
    t = titolo or ""
    if _regex_codice(codice).search(t):
        return True
    if len(codice) == 11:
        return bool(_regex_codice(codice[4:]).search(t))
    return False


# ---------------------------------------------------------------- modelli

MODELLI_NUM = ("45", "50", "60", "65", "75", "80", "90", "100")

_RE_MODELLO = re.compile(
    r"(?<![a-z0-9])r\s?-?\s?(45|50|60|65|75|80|90|100)"
    r"(?:\s?/\s?([5-7]))?"
    r"(?:\s?(rs|rt|gs|g/s|st|cs|ls|s|t|r))?"
    r"(?![a-z0-9])"
)
# "R45 - R100", "R 60 bis R 100", "R60-R100": l'annuncio vale per tutti i modelli in mezzo
_RE_INTERVALLO = re.compile(
    r"(?<![a-z0-9])r\s?(45|50|60|65|75|80|90|100)(?:\s?/\s?[5-7])?\s?(?:-|bis|a|to|until)\s?"
    r"r\s?(45|50|60|65|75|80|90|100)(?![0-9])"
)


@dataclass(frozen=True)
class Modello:
    num: str
    serie: Optional[str] = None  # 5, 6, 7
    suffisso: Optional[str] = None  # s, rs, rt, gs ...

    def testo(self) -> str:
        s = "R" + self.num
        if self.serie:
            s += "/" + self.serie
        if self.suffisso:
            s += self.suffisso.upper()
        return s

    def per_query(self) -> str:
        # niente barra nella ricerca eBay: "R90/6" -> "R90"
        return "R" + self.num + (self.suffisso.upper() if self.suffisso else "")


def trova_modelli(testo: str) -> List[Modello]:
    t = normalizza(testo)
    trovati = []
    for m in _RE_MODELLO.finditer(t):
        suff = m.group(3)
        if suff == "g/s":
            suff = "gs"
        trovati.append(Modello(m.group(1), m.group(2), suff))
    for m in _RE_INTERVALLO.finditer(t):
        a, b = MODELLI_NUM.index(m.group(1)), MODELLI_NUM.index(m.group(2))
        if a > b:
            a, b = b, a
        for n in MODELLI_NUM[a : b + 1]:
            trovati.append(Modello(n))
    # senza doppioni, ordine stabile
    visti, unici = set(), []
    for m in trovati:
        if m not in visti:
            visti.add(m)
            unici.append(m)
    return unici


def togli_modelli(testo: str) -> str:
    t = _RE_INTERVALLO.sub(" ", normalizza(testo))
    return re.sub(r"\s+", " ", _RE_MODELLO.sub(" ", t)).strip()


def modello_compatibile(cercato: Modello, trovato: Modello) -> bool:
    if cercato.num != trovato.num:
        return False
    if cercato.serie and trovato.serie and cercato.serie != trovato.serie:
        return False
    if cercato.suffisso and cercato.suffisso != trovato.suffisso:
        return False
    return True


def titolo_ha_modello(titolo: str, cercati: List[Modello]) -> bool:
    trovati = trova_modelli(titolo)
    return any(modello_compatibile(c, t) for c in cercati for t in trovati)


# ---------------------------------------------------------------- numeri


def numero(s) -> float:
    """Converte '12,50', '1.234,5', '12.5', ' 7 ' in float. Solleva ValueError."""
    if isinstance(s, (int, float)):
        return float(s)
    t = str(s).strip().replace("€", "").replace("EUR", "").strip()
    if not t:
        raise ValueError("vuoto")
    if "," in t and "." in t:
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    return float(t)


def euro(v: Optional[float], decimali: int = 0) -> str:
    """Formato italiano: 1.234 € / 12,50 €."""
    if v is None:
        return "–"
    s = "{:,.{d}f}".format(v, d=decimali)
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return s + " €"


# ---------------------------------------------------------------- sigle (es. carburatori Bing 64/32/2030)

_RE_SIGLA = re.compile(r"(?<![a-z0-9/])\d{2,3}(?:/\d{1,4}){1,2}(?![0-9/])")


def sigle(testo: str) -> List[str]:
    """Sigle tecniche tipo '64/32' o '64/32/2030' (i modelli R90/6 sono esclusi)."""
    t = togli_modelli(testo)
    visti = []
    for s in _RE_SIGLA.findall(t):
        if s not in visti:
            visti.append(s)
    return visti


def sigle_compatibili(a: str, b: str) -> bool:
    """'64/32' è compatibile con '64/32/2030'; '64/32/9' non lo è con '64/32/2030'."""
    pa, pb = a.split("/"), b.split("/")
    n = min(len(pa), len(pb))
    return pa[:n] == pb[:n]
