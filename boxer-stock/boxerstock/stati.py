"""Stato dell'usato (nuovo / revisionato / funzionante / da revisionare) e unità di vendita
(pezzo / coppia / set), ricavati dal titolo degli annunci o dalla descrizione del lotto."""

from __future__ import annotations

import re
from typing import Optional

from .testo import normalizza, sigle

STATI = ("nuovo", "revisionato", "funzionante", "da_revisionare")
STATI_USATO = ("revisionato", "funzionante", "da_revisionare")
NOME_STATO = {"nuovo": "nuovo/NOS", "revisionato": "revisionato", "funzionante": "funzionante",
              "da_revisionare": "da revisionare", "usato": "usato (stato non indicato)"}
UNITA = ("pezzo", "coppia", "set")
PEZZI_PER_UNITA = {"pezzo": 1, "coppia": 2, "set": 1}

# l'ordine conta: "nicht überholt" e "zum Überholen" vanno riconosciuti PRIMA di "überholt"
_ROTTO = ["kaputt", "gebrochen", "gerissen", "rotto", "rotta", "rotti", "crepat", "spaccat", "broken"]
_DA_REVISIONARE = [
    "fur bastler", "fuer bastler", "bastler", "zum uberholen", "zum ueberholen", "uberholungsbedurftig",
    "ueberholungsbeduerftig", "restaurierungsbedurftig", "reparaturbedurftig", "unuberholt", "nicht uberholt",
    "nicht ueberholt", "unrestauriert", "nicht restauriert", "scheunenfund", "defekt", "als ersatzteil",
    "da revisionare", "da sistemare", "da restaurare", "da rivedere", "non revisionat", "per ricambi",
    "for parts", "needs rebuild", "to restore",
]
_REVISIONATO = [
    "generaluberholt", "generalueberholt", "uberholt", "ueberholt", "revidiert", "restauriert", "instandgesetzt",
    "neu aufgebaut", "revisionat", "restaurat", "rigenerat", "ricondizionat", "overhauled", "rebuilt", "restored",
]
_FUNZIONANTE = ["funzionant", "funktionsfahig", "funktioniert", "lauft", "getestet", "testato", "working"]


def _ha(t: str, parole) -> Optional[str]:
    for p in parole:
        if re.search(r"(?<![a-z])" + re.escape(p), t):
            return p
    return None


def stato_da_titolo(cond_id: Optional[int], titolo: str = "", testo_cond: str = "") -> str:
    """'nuovo', 'revisionato', 'funzionante', 'da_revisionare' oppure 'difettoso' (scartato).

    Il titolo vale più della condizione scelta dal venditore: chi scrive "überholt"
    lo dice apposta, mentre la condizione eBay è spesso un generico "Gebraucht"."""
    t = normalizza(titolo + " " + testo_cond)
    if cond_id in (1000, 1500, 1750):
        return "nuovo"
    if _ha(t, _ROTTO):
        return "difettoso"
    if _ha(t, _DA_REVISIONARE):
        return "da_revisionare"
    if _ha(t, _REVISIONATO):
        return "revisionato"
    if cond_id is not None and 2000 <= cond_id <= 2500:  # ricondizionato dal venditore
        return "revisionato"
    if cond_id == 7000:  # "per ricambi / non funzionante": per pezzi revisionabili è una base da revisionare
        return "da_revisionare"
    if cond_id is None and re.search(r"(?<![a-z])(nos|new old stock|neu ovp|neuteil|nuovo|nuova)(?![a-z])", t):
        return "nuovo"
    return "funzionante"


def stato_da_descrizione(descrizione: str) -> str:
    """Stato scritto nella descrizione del lotto, '' se non c'è."""
    t = normalizza(descrizione)
    if _ha(t, _DA_REVISIONARE):
        return "da_revisionare"
    if _ha(t, _REVISIONATO):
        return "revisionato"
    if _ha(t, _FUNZIONANTE):
        return "funzionante"
    if re.search(r"(?<![a-z])(nos|nuovo|nuova|nuovi|new old stock)(?![a-z])", t):
        return "nuovo"
    return ""


def stato_da_cella(v: str) -> str:
    """Valore della colonna condizione: restituisce uno stato, 'usato' (non indicato), '' o '?'."""
    n = normalizza(v).replace(" ", "_").replace("-", "_")
    if not n:
        return ""
    mappa = {
        "nuovo": "nuovo", "nuova": "nuovo", "nos": "nuovo", "new": "nuovo", "neu": "nuovo", "n": "nuovo",
        "revisionato": "revisionato", "revisionata": "revisionato", "restaurato": "revisionato",
        "uberholt": "revisionato", "r": "revisionato",
        "funzionante": "funzionante", "f": "funzionante", "funktionsfahig": "funzionante",
        "da_revisionare": "da_revisionare", "darevisionare": "da_revisionare", "da_sistemare": "da_revisionare",
        "bastler": "da_revisionare", "d": "da_revisionare",
        "usato": "usato", "usata": "usato", "used": "usato", "gebraucht": "usato", "u": "usato",
    }
    return mappa.get(n, "?")


# ---------------------------------------------------------------- unità

_RE_COPPIA = re.compile(
    r"(?<![a-z0-9])(?:paar|paarweise|vergaserpaar|coppia(?!\s+conica)|paio|pair|2\s?x|2\s?stuck|2\s?stk|"
    r"2\s?pezzi|2\s?pz|beide|links\s?(?:und|\+|/|&|-)\s?rechts|rechts\s?(?:und|\+|/|&|-)\s?links|"
    r"dx\s?(?:e|\+|/|-|&)\s?sx|sx\s?(?:e|\+|/|-|&)\s?dx|destro\s?e\s?sinistro|sinistro\s?e\s?destro)(?![a-z0-9])"
)
_RE_SET = re.compile(r"(?<![a-z0-9])(?:satz|set|kit|konvolut|lotto|stock|serie|[3-9]\s?x|[3-9]\s?stuck|"
                     r"[3-9]\s?pezzi)(?![a-z0-9])")


def unita_da_testo(testo: str, predefinita: str = "pezzo") -> str:
    """Unità venduta da un annuncio (o scritta in una descrizione).

    - coppia: "Paar", "coppia", "links und rechts", "dx e sx", oppure due sigle diverse
      tipo 64/32/2030 + 64/32/2040 (carburatore destro e sinistro);
    - set: "Satz", "Set", "Kit", "Konvolut", "lotto", "3x" ... Per i pezzi che si vendono in
      coppia (carburatori, cilindri...) "Satz/Set" vuol dire proprio la coppia.
    """
    t = normalizza(testo)
    if _RE_COPPIA.search(t):
        return "coppia"
    complete = [s for s in sigle(testo) if s.count("/") == 2]
    if len(complete) >= 2:
        return "coppia"
    if _RE_SET.search(t):
        return "coppia" if predefinita == "coppia" else "set"
    return "pezzo"


def unita_da_cella(v: str) -> str:
    n = normalizza(v)
    if not n:
        return ""
    if n in ("pezzo", "pz", "singolo", "1", "einzeln", "stuck"):
        return "pezzo"
    if n in ("coppia", "paio", "paar", "2", "pair"):
        return "coppia"
    if n in ("set", "kit", "serie", "satz", "lotto"):
        return "set"
    return "?"
