"""Sorveglianza quotidiana ("rastrello"): cerca su TUTTI i siti eBay europei della Browse API
gli annunci nuovi di ricambi BMW boxer 2 valvole, li valuta e manda una mail.

Come cerca
- 11 siti: DE, AT, CH, IT, FR, BE (olandese e francese), NL, ES, PL, GB, IE;
- per ogni sito le ricerche di sorveglia_ricerche.csv nella sua lingua più quelle "tutte",
  ordinate dalle più recenti (sort=newlyListed): si legge finché si arriva all'ultimo giro;
- due passate: inserzioni a prezzo fisso (le sole che eBay dà di norma) e aste;
- lo stesso annuncio visto su più siti conta una volta (stesso itemId);
- filtro locale: tiene solo i boxer 2 valvole (via K, R850-R1250, F, G, S, C, auto...);
- prezzi in sterline, franchi e zloty convertiti in euro; dogana per merce fuori UE;
  spedizione calcolata verso l'Italia (CAP di sorveglia.ini).

Cosa impara
Gli annunci dei pezzi riconosciuti vengono ricontrollati (getItem) alla fine dell'asta o una volta
a settimana: venduto, invenduto o sparito prima della fine. Con [archivio] registra_conclusi = si i
venduti e gli invenduti di eBay.de/.at e eBay.it entrano nello storico come quelli di venduti.csv.
"""

from __future__ import annotations

import calendar
import configparser
import html
import os
import re
import shutil
import sqlite3
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from . import VERSIONE
from .analisi import analizza_riga
from .economia import valuta
from .ebay import ErroreChiavi, ErroreEbay, ErroreLimite, ErroreRete
from .ingresso import Riga
from .ricerca import crea_ricerca
from .stati import codici_bmw, stato_da_descrizione, stato_da_titolo, unita_da_testo
from .testo import euro, normalizza, numero, trova_modelli

e = html.escape


# ---------------------------------------------------------------- siti

@dataclass(frozen=True)
class Sito:
    codice: str
    mercato: str
    lingua: str  # lingua delle ricerche
    accetta: str  # Accept-Language
    dominio: str
    nome: str


SITI: Dict[str, Sito] = {s.codice: s for s in (
    Sito("DE", "EBAY_DE", "de", "de-DE", "www.ebay.de", "eBay.de"),
    Sito("AT", "EBAY_AT", "de", "de-AT", "www.ebay.at", "eBay.at"),
    Sito("CH", "EBAY_CH", "de", "de-CH", "www.ebay.ch", "eBay.ch"),
    Sito("IT", "EBAY_IT", "it", "it-IT", "www.ebay.it", "eBay.it"),
    Sito("FR", "EBAY_FR", "fr", "fr-FR", "www.ebay.fr", "eBay.fr"),
    Sito("BE_NL", "EBAY_BE", "nl", "nl-BE", "benl.ebay.be", "eBay.be (NL)"),
    Sito("BE_FR", "EBAY_BE", "fr", "fr-BE", "befr.ebay.be", "eBay.be (FR)"),
    Sito("NL", "EBAY_NL", "nl", "nl-NL", "www.ebay.nl", "eBay.nl"),
    Sito("ES", "EBAY_ES", "es", "es-ES", "www.ebay.es", "eBay.es"),
    Sito("PL", "EBAY_PL", "pl", "pl-PL", "www.ebay.pl", "eBay.pl"),
    Sito("GB", "EBAY_GB", "en", "en-GB", "www.ebay.co.uk", "eBay.co.uk"),
    Sito("IE", "EBAY_IE", "en", "en-IE", "www.ebay.ie", "eBay.ie"),
)}

# Unione Europea: niente dogana
UE = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE", "IT", "LT",
      "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"}

# siti i cui conclusi entrano nello storico (stessi mercati dove vendi)
MERCATO_STORICO = {"DE": "EBAY_DE", "AT": "EBAY_DE", "IT": "EBAY_IT"}


# ---------------------------------------------------------------- impostazioni

PREDEFINITI = {
    "mail": {"mittente": "", "utente": "", "destinatari": "", "server": "smtp.gmail.com", "porta": "465",
             "sicurezza": "ssl", "oggetto": "Boxer Stock", "invia_se_vuota": "no"},
    "orari": {"orari": "07:00", "giorni": "tutti", "giorni_primo_giro": "3"},
    "siti": {k: "si" for k in SITI},
    "filtri": {"prezzo_minimo": "15", "prezzo_massimo": "6000", "escludi_paesi": "US, CA, AU, CN, HK, JP, TW, TH",
               "aste": "si", "pagine_massime": "3", "righe_altri": "80", "controlli_massimi": "250",
               "ore_aste": "48"},
    "spedizione": {"cap": "53036", "P": "15", "M": "22", "G": "35", "X": "80"},
    "dogana": {"iva_pct": "22", "dazio_pct": "0", "spese_fisse": "15"},
    "cambi": {"GBP": "1.17", "CHF": "1.06", "PLN": "0.23"},
    "archivio": {"registra_conclusi": "si", "giorni_archivio": "60"},
}


class ErroreSorveglia(Exception):
    pass


class ConfigSorveglia:
    def __init__(self, percorso: Optional[str] = None):
        self.percorso = percorso
        self.cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
        self.cp.optionxform = str
        self.cp.read_dict(PREDEFINITI)
        if percorso and os.path.exists(percorso):
            try:
                with open(percorso, encoding="utf-8-sig") as fh:
                    self.cp.read_file(fh)
            except UnicodeDecodeError:
                with open(percorso, encoding="cp1252") as fh:
                    self.cp.read_file(fh)
            except configparser.Error as ex:
                raise ErroreSorveglia("sorveglia.ini non leggibile: {}".format(ex))

    def s(self, sez: str, k: str) -> str:
        return self.cp.get(sez, k, fallback=PREDEFINITI.get(sez, {}).get(k, "")).strip()

    def f(self, sez: str, k: str) -> float:
        v = self.s(sez, k)
        try:
            return numero(v)
        except ValueError:
            raise ErroreSorveglia("sorveglia.ini: in [{}] '{}' deve essere un numero (trovato '{}')".format(sez, k, v))

    def i(self, sez: str, k: str) -> int:
        return int(round(self.f(sez, k)))

    def si(self, sez: str, k: str) -> bool:
        return normalizza(self.s(sez, k)) in ("si", "s", "yes", "true", "1", "ja", "on")

    def siti(self) -> List[Sito]:
        out = []
        for k in SITI:
            if self.si("siti", k):
                out.append(SITI[k])
        return out

    def cambio(self, valuta: str) -> Optional[float]:
        if valuta == "EUR":
            return 1.0
        if not self.cp.has_option("cambi", valuta):
            return None
        return self.f("cambi", valuta)

    def escludi_paesi(self) -> List[str]:
        return [x.strip().upper() for x in re.split(r"[,;\s]+", self.s("filtri", "escludi_paesi")) if x.strip()]


def prepara_config(base: str, nome: str = "sorveglia.ini") -> Tuple[str, bool]:
    """Percorso di sorveglia.ini; se manca lo crea copiando il modello. (percorso, appena_creato)."""
    p = nome if os.path.isabs(nome) else os.path.join(base, nome)
    if os.path.exists(p):
        return p, False
    modello = os.path.join(base, "sorveglia_esempio.ini")
    if os.path.exists(modello):
        shutil.copyfile(modello, p)
        return p, True
    return p, False


# ---------------------------------------------------------------- ricerche

@dataclass
class RicercaSorv:
    lingua: str
    tipo: str  # modelli / ambiente / lotto
    query: str


RICERCHE_PREDEFINITE = [
    RicercaSorv("tutte", "modelli", "BMW (R45, R50/5, R60/5, R60/6, R60/7, R65, R65LS, R75/5, R75/6, R75/7)"),
    RicercaSorv("tutte", "modelli", "BMW (R80, R80/7, R80GS, R80RT, R80ST, R90/6, R90S, R100, R100RS, R100RT, R100GS)"),
    RicercaSorv("de", "ambiente", "BMW (Zweiventiler, 2V, Airhead, 2-Ventiler) Boxer"),
    RicercaSorv("de", "lotto", "BMW (Konvolut, Teilekonvolut, Nachlass, Werkstattauflösung, Sammlung, Scheunenfund) Boxer"),
    RicercaSorv("it", "ambiente", "BMW boxer (2 valvole, 2V, airhead)"),
    RicercaSorv("it", "lotto", "BMW (stock, lotto, blocco, svuoto, rimanenze) ricambi (R65, R75, R80, R90, R100, boxer)"),
    RicercaSorv("en", "ambiente", "BMW (airhead, 2 valve, 2V) boxer"),
]
LINGUE = ("tutte", "de", "it", "fr", "nl", "es", "pl", "en")
TIPI = ("modelli", "ambiente", "lotto")


def leggi_ricerche(percorso: str) -> Tuple[List[RicercaSorv], List[str]]:
    if not percorso or not os.path.exists(percorso):
        return list(RICERCHE_PREDEFINITE), []
    out, avvisi = [], []
    for cod in ("utf-8-sig", "cp1252"):
        try:
            with open(percorso, encoding=cod) as fh:
                righe = fh.read().splitlines()
            break
        except UnicodeDecodeError:
            continue
    else:
        return list(RICERCHE_PREDEFINITE), ["sorveglia_ricerche.csv: codifica non riconosciuta, uso le predefinite"]
    for n, r in enumerate(righe, 1):
        r = r.strip()
        if not r or r.startswith("#"):
            continue
        parti = [x.strip() for x in r.split(";", 2)]
        if n == 1 and normalizza(parti[0]) == "lingua":
            continue
        if len(parti) < 3 or not parti[2]:
            avvisi.append("sorveglia_ricerche.csv riga {}: servono lingua;tipo;query".format(n))
            continue
        lingua, tipo, q = normalizza(parti[0]) or "tutte", normalizza(parti[1]) or "modelli", parti[2]
        if lingua not in LINGUE:
            avvisi.append("sorveglia_ricerche.csv riga {}: lingua '{}' sconosciuta ({})".format(
                n, parti[0], ", ".join(LINGUE)))
            continue
        if tipo not in TIPI:
            avvisi.append("sorveglia_ricerche.csv riga {}: tipo '{}' sconosciuto ({})".format(n, parti[1], ", ".join(TIPI)))
            continue
        if len(q) > 100:
            avvisi.append("sorveglia_ricerche.csv riga {}: la ricerca supera i 100 caratteri, eBay la "
                          "taglierebbe: accorciala".format(n))
            continue
        out.append(RicercaSorv(lingua, tipo, q))
    if not out:
        avvisi.append("sorveglia_ricerche.csv non contiene ricerche valide: uso le predefinite")
        return list(RICERCHE_PREDEFINITE), avvisi
    return out, avvisi


def ricerche_per_sito(ricerche: List[RicercaSorv], sito: Sito) -> List[RicercaSorv]:
    return [r for r in ricerche if r.lingua in ("tutte", sito.lingua)]


# ---------------------------------------------------------------- filtro boxer 2 valvole

_RE_ALTRE_BMW = re.compile(
    r"(?<![a-z0-9])(?:"
    r"k\s?-?\s?(?:1|25|50|65|75|100|1100|1200|1300|1600)(?:\s?(?:rs|rt|lt|gt|s|r|gs))?"
    r"|r\s?-?\s?(?:850|1100|1150|1200|1250|1300|18|12|ninet|nine\s?t)(?:\s?(?:rs|rt|gs|r|s|c|cl|st))?"
    r"|f\s?(?:650|700|750|800|850|900)|g\s?(?:310|450|650)|s\s?1000|c\s?(?:400|600|650)|hp2"
    r"|e\s?(?:[1-9]\d)|x[1-7]|z[1-4]|mini|pkw|auto|car|cars|golf|cabrio|kombi|touring|limousine|motorhaube"
    r"|oilhead|4v|vierventil|4 valvole|wasserboxer|lc"
    r")(?![a-z0-9])")
_RE_AMBIENTE = re.compile(
    r"(?<![a-z0-9])(?:zweiventil\w*|2\s?-?\s?ventil\w*|2v|airhead\w*|2 valvole|2 soupapes|deux soupapes|"
    r"2 valvulas|2 kleppen|2 zawory|2 valve|two valve|/5|/6|/7|monolever|monoleva)(?![a-z0-9])")
_RE_LOTTO = re.compile(
    r"(?<![a-z0-9])(?:konvolut|teilekonvolut|ersatzteilkonvolut|nachlass|werkstattauflosung|"
    r"werkstattaufloesung|sammlung|scheunenfund|teilepaket|teile paket|restposten|lagerraumung|"
    r"lotto|stock|blocco|svuoto|rimanenze|lot(?! de \d)(?! of \d)|destockage|partij|kavel|lote|zestaw|pakiet|job ?lot|bundle)"
    r"(?![a-z0-9])")


def e_lotto(titolo: str) -> bool:
    return bool(_RE_LOTTO.search(normalizza(titolo)))


def e_boxer_2v(titolo: str, tipo: str = "modelli") -> Tuple[bool, str]:
    """(tenere?, motivo). Tiene i titoli con un modello R45-R100, oppure 'BMW' con parole tipiche
    del 2 valvole (Zweiventiler, airhead, /5 /6 /7...). Per i lotti basta 'BMW' + 'boxer'."""
    t = normalizza(titolo)
    if trova_modelli(titolo):
        return True, "modello"
    if "bmw" not in t.split() and "bmw" not in t:
        return False, "non BMW"
    if _RE_ALTRE_BMW.search(t):
        return False, "altra BMW (K, R1100+, F, G, auto...)"
    if _RE_AMBIENTE.search(t):
        return True, "boxer 2V"
    if tipo == "lotto" and re.search(r"(?<![a-z])boxer(?![a-z])", t) and _RE_LOTTO.search(t):
        return True, "lotto boxer"
    return False, "nessun modello 2 valvole"


# ---------------------------------------------------------------- annunci

def data_ebay(s: Optional[str]) -> Optional[datetime]:
    """'2026-12-13T08:15:00.000Z' (UTC) -> ora locale senza fuso."""
    if not s:
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})", s)
    if not m:
        return None
    utc = calendar.timegm(tuple(int(x) for x in m.groups()) + (0, 0, 0))
    return datetime.fromtimestamp(utc)


def _importo(d: Optional[dict], cs: ConfigSorveglia) -> Tuple[Optional[float], str]:
    if not d:
        return None, ""
    valuta_ = (d.get("currency") or "").upper()
    try:
        v = float(d.get("value"))
    except (TypeError, ValueError):
        return None, valuta_
    c = cs.cambio(valuta_)
    if c is None:
        # eBay a volte dà anche l'importo già convertito
        if (d.get("convertedFromCurrency") or "").upper() == "EUR" and d.get("convertedFromValue"):
            try:
                return float(d["convertedFromValue"]), valuta_
            except (TypeError, ValueError):
                pass
        return None, valuta_
    return round(v * c, 2), valuta_


@dataclass
class Trovato:
    item_id: str
    sito: str
    mercato: str
    titolo: str
    url: str
    valuta: str
    prezzo: float  # in euro (asta: offerta attuale)
    spedizione: Optional[float]  # verso l'Italia, in euro; None = non indicata
    sped_stimata: float = 0.0
    dogana: float = 0.0
    paese: str = ""
    opzioni: Tuple[str, ...] = ()
    offerte: int = 0
    fine: Optional[datetime] = None
    origine: Optional[datetime] = None
    condizione_id: Optional[int] = None
    tipo_ricerca: str = "modelli"
    lotto: bool = False
    # valutazione
    voce: str = ""
    chiave: str = ""
    unita: str = "pezzo"
    stato_pezzo: str = ""
    classe: str = "M"
    valore: float = 0.0  # valore di mercato stimato (prezzo + spedizione a cui si vende)
    massimo: float = 0.0  # massimo da pagare, tutto compreso, per il tuo rendimento minimo
    fiducia: str = "nessuna"
    nota: str = ""

    @property
    def asta(self) -> bool:
        return "AUCTION" in self.opzioni

    @property
    def totale(self) -> float:
        """Quanto costa arrivato in officina: prezzo + spedizione (o stima) + dogana."""
        sped = self.spedizione if self.spedizione is not None else self.sped_stimata
        return round(self.prezzo + sped + self.dogana, 2)

    @property
    def margine(self) -> float:
        return self.massimo - self.totale if self.massimo > 0 else 0.0


def da_summary(it: dict, sito: Sito, cs: ConfigSorveglia, tipo: str = "modelli") -> Optional[Trovato]:
    opz = tuple(it.get("buyingOptions") or ())
    if "AUCTION" in opz and it.get("currentBidPrice"):
        prezzo, val = _importo(it.get("currentBidPrice"), cs)
    else:
        prezzo, val = _importo(it.get("price"), cs)
    if prezzo is None:
        return None
    sped = None
    for o in it.get("shippingOptions") or []:
        v, _ = _importo(o.get("shippingCost"), cs)
        if v is not None:
            sped = v if sped is None else min(sped, v)
    cid = it.get("conditionId")
    try:
        cid = int(cid) if cid is not None else None
    except (TypeError, ValueError):
        cid = None
    try:
        offerte = int(it.get("bidCount") or 0)
    except (TypeError, ValueError):
        offerte = 0
    titolo = it.get("title") or ""
    return Trovato(
        item_id=str(it.get("itemId") or it.get("legacyItemId") or ""), sito=sito.codice, mercato=sito.mercato,
        titolo=titolo, url=it.get("itemWebUrl") or "", valuta=val, prezzo=prezzo, spedizione=sped,
        paese=((it.get("itemLocation") or {}).get("country") or "").upper(), opzioni=opz, offerte=offerte,
        fine=data_ebay(it.get("itemEndDate")),
        origine=data_ebay(it.get("itemOriginDate") or it.get("itemCreationDate")),
        condizione_id=cid, tipo_ricerca=tipo, lotto=e_lotto(titolo))


def completa_costi(t: Trovato, cs: ConfigSorveglia) -> None:
    if t.spedizione is None:
        t.sped_stimata = cs.f("spedizione", t.classe if t.classe in "PMGX" else "M")
    if t.paese and t.paese not in UE:
        base = t.prezzo + (t.spedizione if t.spedizione is not None else t.sped_stimata)
        t.dogana = round(base * (cs.f("dogana", "dazio_pct") + cs.f("dogana", "iva_pct")) / 100
                         + cs.f("dogana", "spese_fisse"), 2)


def stato_registrabile(t: Trovato) -> str:
    """Stato da scrivere nello storico: '' = non indicato (come in venduti.csv senza condizione)."""
    if t.condizione_id in (1000, 1500, 1750):
        return "nuovo"
    return stato_da_descrizione(t.titolo)


def valuta_annuncio(t: Trovato, diz, storico, cfg, adesso: datetime) -> None:
    """Riconosce il pezzo dal titolo e lo valuta con lo storico (venduti registrati e conclusi)."""
    codici = codici_bmw(t.titolo)
    codice = codici[0] if len(codici) == 1 else ""
    stato = stato_da_titolo(t.condizione_id, t.titolo)
    if stato == "difettoso":
        stato = "da_revisionare"
    # in un titolo eBay, senza "Paar", "coppia", "links + rechts"... è un pezzo singolo
    voce, _ = diz.cerca(t.titolo)
    unita = unita_da_testo((codice + " " + t.titolo).strip(), "pezzo")
    if unita == "set" and voce is not None and voce.unita == "coppia":
        unita = "coppia"  # "Vergaser Satz" = la coppia
    ric = crea_ricerca(codice, t.titolo, diz, unita=unita, stato=stato)
    t.unita = ric.unita
    t.classe = ric.classe or "M"
    t.stato_pezzo = stato
    if ric.voce is None and not codice:
        return
    t.voce = ric.voce.nome if ric.voce else "codice " + codice
    t.chiave = ric.chiave_venduti
    if t.lotto:
        return  # un lotto non si valuta dal titolo
    riga = Riga(numero=0, codice=codice, descrizione=t.titolo, quantita=1, condizione=stato, unita=ric.unita)
    try:
        ris = analizza_riga(riga, ric, None, storico, cfg, adesso, 0)
        v = valuta(ris, cfg)
    except Exception:  # una valutazione storta non deve fermare la mail
        return
    if v is None or not v.migliore:
        return
    t.valore = round(v.valore_mercato, 2)
    t.massimo = round(v.max_riga, 2)
    t.fiducia = v.fiducia


# ---------------------------------------------------------------- archivio (nello storico.sqlite)

SCHEMA = """
CREATE TABLE IF NOT EXISTS sorv_giri (
    id INTEGER PRIMARY KEY AUTOINCREMENT, inizio TEXT NOT NULL, fine TEXT, ok INTEGER DEFAULT 0,
    chiamate INTEGER DEFAULT 0, nuovi INTEGER DEFAULT 0, demo INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sorv_annunci (
    item_id TEXT PRIMARY KEY, sito TEXT, mercato TEXT, titolo TEXT, url TEXT, valuta TEXT,
    prezzo REAL, spedizione REAL, totale REAL, paese TEXT, opzioni TEXT, offerte INTEGER,
    fine TEXT, origine TEXT, primo_visto TEXT, ultimo_controllo TEXT,
    stato TEXT DEFAULT 'attivo', prezzo_finale REAL, data_esito TEXT,
    voce TEXT, chiave TEXT, unita TEXT, stato_pezzo TEXT, valore REAL, massimo REAL,
    lotto INTEGER DEFAULT 0, segui INTEGER DEFAULT 0, rinnovi INTEGER DEFAULT 0, registrato INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_sorv_stato ON sorv_annunci(stato, segui, fine);
"""

FMT = "%Y-%m-%d %H:%M:%S"


def _d(dt: Optional[datetime]) -> Optional[str]:
    return dt.strftime(FMT) if dt else None


def _p(s: Optional[str]) -> Optional[datetime]:
    return datetime.strptime(s[:19], FMT) if s else None


class Archivio:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.db.executescript(SCHEMA)
        self.db.commit()

    def nuovo_giro(self, adesso: datetime, demo: bool) -> int:
        c = self.db.execute("INSERT INTO sorv_giri(inizio, demo) VALUES (?,?)", (_d(adesso), int(demo)))
        self.db.commit()
        return c.lastrowid

    def chiudi_giro(self, giro: int, adesso: datetime, ok: bool, chiamate: int, nuovi: int) -> None:
        self.db.execute("UPDATE sorv_giri SET fine=?, ok=?, chiamate=?, nuovi=? WHERE id=?",
                        (_d(adesso), int(ok), chiamate, nuovi, giro))
        self.db.commit()

    def ultimo_giro_ok(self) -> Optional[datetime]:
        r = self.db.execute("SELECT MAX(inizio) FROM sorv_giri WHERE ok=1").fetchone()
        return _p(r[0]) if r and r[0] else None

    def conosciuto(self, item_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM sorv_annunci WHERE item_id=?", (item_id,)).fetchone() is not None

    def aggiungi(self, t: Trovato, adesso: datetime) -> None:
        segui = 1 if (t.chiave and not t.lotto) else 0
        self.db.execute(
            "INSERT OR IGNORE INTO sorv_annunci(item_id,sito,mercato,titolo,url,valuta,prezzo,spedizione,totale,"
            "paese,opzioni,offerte,fine,origine,primo_visto,ultimo_controllo,voce,chiave,unita,stato_pezzo,"
            "valore,massimo,lotto,segui) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (t.item_id, t.sito, t.mercato, t.titolo, t.url, t.valuta, t.prezzo, t.spedizione, t.totale, t.paese,
             ",".join(t.opzioni), t.offerte, _d(t.fine), _d(t.origine), _d(adesso), _d(adesso), t.voce, t.chiave,
             t.unita, stato_registrabile(t), t.valore, t.massimo, int(t.lotto), segui))

    def da_controllare(self, adesso: datetime, massimo: int) -> List[tuple]:
        """Annunci seguiti da ricontrollare: aste finite, inserzioni arrivate alla scadenza,
        e comunque tutti una volta a settimana."""
        settimana = _d(adesso - timedelta(days=7))
        return self.db.execute(
            "SELECT item_id, sito, mercato, opzioni, fine, prezzo, spedizione FROM sorv_annunci "
            "WHERE stato='attivo' AND segui=1 AND ((fine IS NOT NULL AND fine <= ?) OR ultimo_controllo <= ?) "
            "ORDER BY fine LIMIT ?", (_d(adesso), settimana, max(0, massimo))).fetchall()

    def esito(self, item_id: str, stato: str, adesso: datetime, prezzo_finale: Optional[float] = None) -> None:
        self.db.execute("UPDATE sorv_annunci SET stato=?, data_esito=?, prezzo_finale=?, ultimo_controllo=? "
                        "WHERE item_id=?", (stato, _d(adesso), prezzo_finale, _d(adesso), item_id))

    def aggiorna_attivo(self, item_id: str, adesso: datetime, prezzo: Optional[float], offerte: int,
                        fine: Optional[datetime], rinnovato: bool, segui: bool = True) -> None:
        self.db.execute(
            "UPDATE sorv_annunci SET ultimo_controllo=?, prezzo=COALESCE(?, prezzo), offerte=?, "
            "fine=COALESCE(?, fine), rinnovi=rinnovi+?, segui=? WHERE item_id=?",
            (_d(adesso), prezzo, offerte, _d(fine), int(rinnovato), int(segui), item_id))

    def riga(self, item_id: str) -> Optional[sqlite3.Row]:
        self.db.row_factory = sqlite3.Row
        try:
            return self.db.execute("SELECT * FROM sorv_annunci WHERE item_id=?", (item_id,)).fetchone()
        finally:
            self.db.row_factory = None

    def aste_in_scadenza(self, adesso: datetime, ore: float) -> List[sqlite3.Row]:
        self.db.row_factory = sqlite3.Row
        try:
            return self.db.execute(
                "SELECT * FROM sorv_annunci WHERE stato='attivo' AND opzioni LIKE '%AUCTION%' AND fine > ? "
                "AND fine <= ? ORDER BY fine", (_d(adesso), _d(adesso + timedelta(hours=ore)))).fetchall()
        finally:
            self.db.row_factory = None

    def conclusi_dal(self, da: datetime) -> List[sqlite3.Row]:
        self.db.row_factory = sqlite3.Row
        try:
            return self.db.execute(
                "SELECT * FROM sorv_annunci WHERE stato IN ('venduto','invenduto','sparito') AND data_esito >= ? "
                "ORDER BY stato, voce", (_d(da),)).fetchall()
        finally:
            self.db.row_factory = None

    def statistiche_voci(self, adesso: datetime, giorni: int) -> List[tuple]:
        """(voce, venduti, invenduti, spariti, prezzo medio venduto) negli ultimi giorni."""
        return self.db.execute(
            "SELECT voce, SUM(stato='venduto'), SUM(stato='invenduto') + SUM(rinnovi), SUM(stato='sparito'), "
            "AVG(CASE WHEN stato='venduto' THEN prezzo_finale END) FROM sorv_annunci "
            "WHERE voce <> '' AND (data_esito >= ? OR rinnovi > 0) GROUP BY voce "
            "HAVING SUM(stato IN ('venduto','invenduto','sparito')) + SUM(rinnovi) > 0 "
            "ORDER BY 2 DESC, 1", (_d(adesso - timedelta(days=giorni)),)).fetchall()

    def registra_conclusi(self, adesso: datetime) -> int:
        """Venduti e invenduti di eBay.de/.at e .it nello storico, come righe di venduti.csv."""
        righe = self.db.execute(
            "SELECT item_id, sito, chiave, titolo, unita, stato_pezzo, prezzo_finale, prezzo, spedizione, stato "
            "FROM sorv_annunci WHERE registrato=0 AND stato IN ('venduto','invenduto') AND chiave <> ''"
        ).fetchall()
        n = 0
        for item_id, sito, chiave, titolo, unita, stato_p, pf, prezzo, sped, stato in righe:
            mercato = MERCATO_STORICO.get(sito)
            if mercato:
                c = self.db.execute(
                    "INSERT OR IGNORE INTO vendite(data,chiave,descrizione,mercato,stato,unita,prezzo,spedizione,"
                    "note,esito) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (adesso.strftime("%Y-%m-%d"), chiave, titolo, mercato, stato_p or "", unita or "pezzo",
                     pf if pf is not None else prezzo, sped or 0, "sorveglianza " + item_id, stato))
                n += c.rowcount
            self.db.execute("UPDATE sorv_annunci SET registrato=1 WHERE item_id=?", (item_id,))
        self.db.commit()
        return n

    def pulisci(self, adesso: datetime, giorni: int) -> None:
        limite = _d(adesso - timedelta(days=giorni))
        self.db.execute("DELETE FROM sorv_annunci WHERE (stato <> 'attivo' AND data_esito < ?) "
                        "OR (stato='attivo' AND segui=0 AND primo_visto < ?)", (limite, limite))
        self.db.commit()


# ---------------------------------------------------------------- controllo degli annunci seguiti

def esito_dettaglio(j: Optional[dict], opzioni: str, fine: Optional[datetime], adesso: datetime,
                    cs: ConfigSorveglia) -> Tuple[str, Optional[float], dict]:
    """('venduto'|'invenduto'|'sparito'|'attivo'|'commerciante', prezzo finale, aggiornamenti)."""
    if j is None:
        # non c'è più: se mancava ancora tempo alla fine, quasi sempre è stato comprato (o ritirato)
        if fine is None or adesso < fine:
            return "sparito", None, {}
        return "invenduto" if "AUCTION" not in opzioni else "sparito", None, {}
    asta = "AUCTION" in (j.get("buyingOptions") or opzioni.split(","))
    fine_nuova = data_ebay(j.get("itemEndDate"))
    try:
        offerte = int(j.get("bidCount") or 0)
    except (TypeError, ValueError):
        offerte = 0
    disp = (j.get("estimatedAvailabilities") or [{}])[0] or {}
    try:
        venduti = int(disp.get("estimatedSoldQuantity") or 0)
    except (TypeError, ValueError):
        venduti = 0
    try:
        disponibili = int(disp.get("estimatedAvailableQuantity") or 0)
    except (TypeError, ValueError):
        disponibili = 0
    if asta:
        prezzo, _ = _importo(j.get("currentBidPrice") or j.get("price"), cs)
    else:
        prezzo, _ = _importo(j.get("price"), cs)
    if venduti > 1 or disponibili > 1:
        return "commerciante", prezzo, {"offerte": offerte, "fine": fine_nuova}
    finito = fine_nuova is not None and fine_nuova <= adesso
    if asta and finito:
        return ("venduto", prezzo, {}) if offerte > 0 else ("invenduto", None, {})
    if not asta and (venduti >= 1 or disp.get("estimatedAvailabilityStatus") == "OUT_OF_STOCK"):
        return "venduto", prezzo, {}
    if not asta and finito:
        return "invenduto", None, {}
    rinnovato = bool(fine and fine_nuova and fine_nuova > fine + timedelta(days=1) and fine <= adesso)
    return "attivo", prezzo, {"offerte": offerte, "fine": fine_nuova, "rinnovato": rinnovato}


# ---------------------------------------------------------------- il giro

@dataclass
class Rapporto:
    inizio: datetime
    dal: datetime
    siti: List[Sito] = field(default_factory=list)
    nuovi: List[Trovato] = field(default_factory=list)
    aste: List[sqlite3.Row] = field(default_factory=list)
    conclusi: List[sqlite3.Row] = field(default_factory=list)
    statistiche: List[tuple] = field(default_factory=list)
    scartati: Dict[str, int] = field(default_factory=dict)
    letti: int = 0
    doppioni: int = 0
    gia_visti: int = 0
    controllati: int = 0
    registrati: int = 0
    chiamate: int = 0
    ricerche: int = 0
    errori: List[str] = field(default_factory=list)
    avvisi: List[str] = field(default_factory=list)
    bloccato: str = ""
    demo: bool = False

    def _ok(self, t: Trovato) -> bool:
        return not t.lotto

    @property
    def affari(self) -> List[Trovato]:
        x = [t for t in self.nuovi if self._ok(t) and t.massimo > 0 and t.totale <= t.massimo]
        return sorted(x, key=lambda t: -t.margine)

    @property
    def sotto_mercato(self) -> List[Trovato]:
        a = set(id(t) for t in self.affari)
        x = [t for t in self.nuovi if self._ok(t) and id(t) not in a and t.valore > 0 and t.totale < 0.8 * t.valore]
        return sorted(x, key=lambda t: t.totale / t.valore)

    @property
    def lotti(self) -> List[Trovato]:
        return sorted([t for t in self.nuovi if t.lotto], key=lambda t: t.totale)

    @property
    def altri(self) -> List[Trovato]:
        usati = set(id(t) for t in self.affari + self.sotto_mercato + self.lotti)
        x = [t for t in self.nuovi if id(t) not in usati]
        return sorted(x, key=lambda t: (t.voce == "", t.voce, t.totale))

    @property
    def vuoto(self) -> bool:
        return not (self.nuovi or self.aste or self.conclusi)


def _prezzo_ok(t: Trovato, cs: ConfigSorveglia) -> bool:
    minimo, massimo = cs.f("filtri", "prezzo_minimo"), cs.f("filtri", "prezzo_massimo")
    if minimo > 0 and t.totale < minimo and not t.asta:  # le aste partono basse: si tengono
        return False
    if massimo > 0 and t.prezzo > massimo:
        return False
    return True


def esegui_giro(client, storico, cfg, cs: ConfigSorveglia, diz, ricerche: List[RicercaSorv],
                adesso: datetime, demo: bool = False, log=None) -> Rapporto:
    arch = Archivio(storico.db)
    ultimo = arch.ultimo_giro_ok()
    dal = (ultimo - timedelta(hours=2)) if ultimo else adesso - timedelta(days=max(1, cs.i("orari", "giorni_primo_giro")))
    rap = Rapporto(inizio=adesso, dal=dal, siti=cs.siti(), demo=demo)
    giro = arch.nuovo_giro(adesso, demo)
    chiamate_prima = getattr(client, "chiamate_fatte", 0)
    escludi = set(cs.escludi_paesi())
    cap = cs.s("spedizione", "cap")
    pagine = max(1, cs.i("filtri", "pagine_massime"))
    passate = [""] + (["buyingOptions:{AUCTION}"] if cs.si("filtri", "aste") else [])
    visti_giro: Dict[str, Trovato] = {}

    def scarta(motivo: str) -> None:
        rap.scartati[motivo] = rap.scartati.get(motivo, 0) + 1

    try:
        for sito in rap.siti:
            for r in ricerche_per_sito(ricerche, sito):
                for filtro in passate:
                    for pag in range(pagine):
                        try:
                            items, totale = client.cerca_nuovi(r.query, sito.mercato, sito.accetta, "IT", cap,
                                                               filtro=filtro, limite=200, inizio=pag * 200)
                        except (ErroreChiavi, ErroreRete, ErroreLimite):
                            raise
                        except ErroreEbay as ex:
                            rap.errori.append("{}: {}".format(sito.nome, ex))
                            break
                        rap.ricerche += 1
                        vecchi = 0
                        for it in items:
                            rap.letti += 1
                            iid = str(it.get("itemId") or "")
                            origine = data_ebay(it.get("itemOriginDate") or it.get("itemCreationDate"))
                            if origine and origine < dal:
                                vecchi += 1
                                continue
                            if not iid:
                                continue
                            if iid in visti_giro:
                                rap.doppioni += 1
                                continue
                            if arch.conosciuto(iid):
                                rap.gia_visti += 1
                                visti_giro[iid] = None
                                continue
                            t = da_summary(it, sito, cs, r.tipo)
                            visti_giro[iid] = t
                            if t is None:
                                scarta("valuta sconosciuta")
                                continue
                            if t.paese in escludi:
                                scarta("fuori Europa ({})".format(t.paese))
                                continue
                            ok, motivo = e_boxer_2v(t.titolo, r.tipo)
                            if not ok:
                                scarta(motivo)
                                continue
                            valuta_annuncio(t, diz, storico, cfg, adesso)
                            completa_costi(t, cs)
                            if not _prezzo_ok(t, cs):
                                scarta("fuori dai prezzi di [filtri]")
                                continue
                            rap.nuovi.append(t)
                            arch.aggiungi(t, adesso)
                        storico.db.commit()
                        # risultati dal più nuovo: quando arrivano quelli già passati ci si ferma
                        if vecchi or len(items) < 200 or (pag + 1) * 200 >= totale:
                            break
        _controlla(client, arch, cs, adesso, rap)
    except ErroreChiavi as ex:
        rap.bloccato = "chiavi eBay: {}".format(ex)
    except ErroreRete as ex:
        rap.bloccato = "rete: {}".format(ex)
    except ErroreLimite as ex:
        rap.bloccato = "limite chiamate: {}".format(ex)
    if cs.si("archivio", "registra_conclusi"):
        rap.registrati = arch.registra_conclusi(adesso)
    rap.aste = arch.aste_in_scadenza(adesso, cs.f("filtri", "ore_aste"))
    rap.conclusi = arch.conclusi_dal(dal)
    rap.statistiche = arch.statistiche_voci(adesso, cs.i("archivio", "giorni_archivio"))
    rap.chiamate = getattr(client, "chiamate_fatte", 0) - chiamate_prima
    arch.pulisci(adesso, cs.i("archivio", "giorni_archivio"))
    # il giro conta come riuscito se le ricerche sono state fatte (anche con qualche errore singolo)
    arch.chiudi_giro(giro, adesso, ok=not rap.bloccato, chiamate=rap.chiamate, nuovi=len(rap.nuovi))
    return rap


def _controlla(client, arch: Archivio, cs: ConfigSorveglia, adesso: datetime, rap: Rapporto) -> None:
    for item_id, sito, mercato, opzioni, fine, prezzo, sped in arch.da_controllare(adesso, cs.i("filtri", "controlli_massimi")):
        s = SITI.get(sito) or SITI["DE"]
        try:
            j = client.dettaglio(item_id, mercato, s.accetta, "IT", cs.s("spedizione", "cap"))
        except (ErroreChiavi, ErroreRete, ErroreLimite):
            raise
        except ErroreEbay as ex:
            rap.errori.append("controllo {}: {}".format(item_id, ex))
            continue
        rap.controllati += 1
        stato, prezzo_f, agg = esito_dettaglio(j, opzioni or "", _p(fine), adesso, cs)
        if stato in ("venduto", "invenduto", "sparito"):
            arch.esito(item_id, stato, adesso, prezzo_f if stato == "venduto" else None)
        else:
            arch.aggiorna_attivo(item_id, adesso, prezzo_f, agg.get("offerte", 0), agg.get("fine"),
                                 agg.get("rinnovato", False), segui=(stato != "commerciante"))
    arch.db.commit()


# ---------------------------------------------------------------- mail: testo e HTML

def link_manuali() -> List[Tuple[str, List[Tuple[str, str]]]]:
    """Ricerche da aprire a mano sui siti di annunci che non hanno un'API pubblica."""
    parole = ["bmw r100", "bmw r80", "bmw r75", "bmw r65", "bmw r90", "bmw zweiventiler", "bmw boxer konvolut"]
    q = urllib.parse.quote_plus
    siti = [
        ("Kleinanzeigen.de", lambda p: "https://www.kleinanzeigen.de/s-{}/k0".format(p.replace(" ", "-"))),
        ("Subito.it", lambda p: "https://www.subito.it/annunci-italia/vendita/usato/?q={}".format(q(p))),
        ("willhaben.at", lambda p: "https://www.willhaben.at/iad/kaufen-und-verkaufen/marktplatz?keyword={}".format(q(p))),
        ("leboncoin.fr", lambda p: "https://www.leboncoin.fr/recherche?text={}".format(q(p))),
        ("marktplaats.nl", lambda p: "https://www.marktplaats.nl/q/{}/".format(q(p))),
    ]
    return [(nome, [(p, f(p)) for p in parole]) for nome, f in siti]


_GIORNI = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")


def _quando(dt: Optional[datetime], adesso: datetime) -> str:
    if not dt:
        return ""
    ore = (dt - adesso).total_seconds() / 3600
    if ore < 0:
        return "finita"
    if ore < 1:
        return "tra {} min".format(max(1, int(ore * 60)))
    if ore < 48:
        return "tra {:.0f} ore ({} {})".format(ore, _GIORNI[dt.weekday()], dt.strftime("%H:%M"))
    return dt.strftime("%d/%m %H:%M")


def _costi(t: Trovato) -> str:
    parti = [euro(t.prezzo, 2 if t.prezzo < 100 else 0)]
    if t.spedizione is not None:
        parti.append("+ sped. {}".format(euro(t.spedizione, 2)))
    else:
        parti.append("+ sped.? (stima {})".format(euro(t.sped_stimata)))
    if t.dogana:
        parti.append("+ dogana {}".format(euro(t.dogana)))
    if t.valuta and t.valuta != "EUR":
        parti.append("[{}]".format(t.valuta))
    return " ".join(parti)


def oggetto_mail(cs: ConfigSorveglia, rap: Rapporto) -> str:
    base = cs.s("mail", "oggetto") or "Boxer Stock"
    if rap.bloccato and not rap.nuovi:
        return "{}: PROBLEMA sorveglianza {}".format(base, rap.inizio.strftime("%d/%m"))
    pezzi = []
    if rap.affari:
        pezzi.append("{} affari".format(len(rap.affari)))
    if rap.lotti:
        pezzi.append("{} lotti".format(len(rap.lotti)))
    if rap.aste:
        pezzi.append("{} aste in chiusura".format(len(rap.aste)))
    pezzi.append("{} nuovi".format(len(rap.nuovi)))
    return "{}: {} ({})".format(base, ", ".join(pezzi), rap.inizio.strftime("%d/%m %H:%M"))


def testo_mail(rap: Rapporto) -> str:
    a = rap.inizio
    out = ["BOXER STOCK - sorveglianza eBay europea del {}".format(a.strftime("%d/%m/%Y %H:%M")),
           "Annunci messi dal {} su {} siti.".format(rap.dal.strftime("%d/%m %H:%M"), len(rap.siti)), ""]
    if rap.bloccato:
        out += ["!! PROBLEMA: {}".format(rap.bloccato), ""]

    def blocco(titolo: str, lista: List[Trovato], limite: int = 1000):
        if not lista:
            return
        out.append("== {} ({}) ==".format(titolo, len(lista)))
        for t in lista[:limite]:
            riga = "- [{}] {} | {} = {}".format(SITI[t.sito].nome, t.titolo, _costi(t), euro(t.totale))
            if t.massimo:
                riga += " | massimo {} (valore {}, fiducia {})".format(euro(t.massimo), euro(t.valore), t.fiducia)
            if t.asta:
                riga += " | asta, {} offerte, {}".format(t.offerte, _quando(t.fine, a))
            out.append(riga)
            out.append("  " + t.url)
        out.append("")

    blocco("AFFARI: sotto il tuo massimo", rap.affari)
    blocco("Sotto il mercato (da trattare)", rap.sotto_mercato)
    blocco("Lotti, Konvolut, Nachlass", rap.lotti)
    if rap.aste:
        out.append("== Aste che finiscono entro poco ({}) ==".format(len(rap.aste)))
        for r in rap.aste:
            out.append("- [{}] {} | {} | {} offerte | {}".format(
                SITI.get(r["sito"], SITI["DE"]).nome, r["titolo"], euro(r["prezzo"]), r["offerte"] or 0,
                _quando(_p(r["fine"]), a)))
            out.append("  " + (r["url"] or ""))
        out.append("")
    blocco("Altri annunci nuovi", rap.altri, 80)
    if rap.conclusi:
        out.append("== Conclusi dall'ultimo giro ({}) ==".format(len(rap.conclusi)))
        for r in rap.conclusi:
            out.append("- {} {} | {}".format(r["stato"].upper(), euro(r["prezzo_finale"]) if r["prezzo_finale"] else "",
                                             r["titolo"]))
        out.append("")
    out.append("Chiamate API: {}, annunci letti: {}, nuovi boxer 2V: {}, già visti: {}, doppioni tra siti: {}".format(
        rap.chiamate, rap.letti, len(rap.nuovi), rap.gia_visti, rap.doppioni))
    for x in rap.errori[:20]:
        out.append("errore: " + x)
    return "\n".join(out)


_STILE_TAB = 'style="border-collapse:collapse;width:100%;font-size:14px"'
_TD = 'style="border-top:1px solid #e4e7eb;padding:6px 4px;vertical-align:top"'


def _tabella_trovati(lista: List[Trovato], adesso: datetime, limite: int = 1000) -> str:
    righe = []
    for t in lista[:limite]:
        val = ""
        if t.massimo:
            colore = "#1b7f3b" if t.totale <= t.massimo else "#5f6b7a"
            val = '<b style="color:{}">max {}</b><br><small>vale {} · fiducia {}</small>'.format(
                colore, euro(t.massimo), euro(t.valore), e(t.fiducia))
        elif t.voce:
            val = "<small>{}: nessun venduto registrato</small>".format(e(t.voce))
        extra = []
        if t.asta:
            extra.append("asta · {} offerte · {}".format(t.offerte, e(_quando(t.fine, adesso))))
        if "BEST_OFFER" in t.opzioni:
            extra.append("proposta d'acquisto")
        if t.spedizione is None:
            extra.append("spedizione da chiedere")
        if t.dogana:
            extra.append("fuori UE: dogana stimata")
        righe.append(
            "<tr><td {td}><a href=\"{url}\">{tit}</a><br><small>{sito} · {paese}{extra}<br>{costi}</small></td>"
            "<td {td} align=\"right\" nowrap><b>{tot}</b></td><td {td} width=\"30%\">{val}</td></tr>".format(
                td=_TD, url=e(t.url), tit=e(t.titolo), sito=e(SITI[t.sito].nome), paese=e(t.paese or "?"),
                extra=(" · " + " · ".join(extra)) if extra else "", tot=euro(t.totale), costi=e(_costi(t)), val=val))
    if len(lista) > limite:
        righe.append("<tr><td {} colspan=3><small>... e altri {}</small></td></tr>".format(_TD, len(lista) - limite))
    return "<table {}>{}</table>".format(_STILE_TAB, "".join(righe))


def html_mail(rap: Rapporto, cs: ConfigSorveglia) -> str:
    a = rap.inizio
    h = ['<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">'
         '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Boxer Stock sorveglianza</title>'
         '</head><body style="font-family:Segoe UI,Arial,sans-serif;color:#1f2933;max-width:900px;margin:auto;padding:8px">']
    h.append("<h2 style=\"margin:4px 0\">Boxer Stock · sorveglianza eBay europea{}</h2>".format(
        " (DEMO: dati inventati)" if rap.demo else ""))
    h.append("<p style=\"color:#5f6b7a;margin:0 0 10px\">{} · annunci messi dal {} · siti: {}</p>".format(
        a.strftime("%d/%m/%Y %H:%M"), rap.dal.strftime("%d/%m %H:%M"), e(", ".join(s.nome for s in rap.siti))))
    if rap.bloccato:
        h.append('<p style="background:#fdecea;color:#b3261e;padding:8px"><b>Problema:</b> {}</p>'.format(e(rap.bloccato)))

    def sez(titolo: str, spiega: str, lista: List[Trovato], limite: int = 1000):
        if not lista:
            return
        h.append("<h3 style=\"margin:18px 0 4px\">{} ({})</h3><p style=\"margin:0 0 4px;color:#5f6b7a\">"
                 "<small>{}</small></p>".format(e(titolo), len(lista), e(spiega)))
        h.append(_tabella_trovati(lista, a, limite))

    sez("Affari: sotto il tuo massimo", "Costo arrivato in officina (prezzo + spedizione + dogana) sotto il massimo "
        "da pagare calcolato con i venduti registrati e il tuo rendimento minimo.", rap.affari)
    sez("Sotto il mercato", "Costano meno dell'80% del valore stimato ma più del tuo massimo: da trattare.",
        rap.sotto_mercato)
    sez("Lotti, Konvolut, Nachlass", "Da guardare a mano: il valore va fatto pezzo per pezzo con codici.csv.",
        rap.lotti)
    if rap.aste:
        h.append("<h3 style=\"margin:18px 0 4px\">Aste in chiusura ({})</h3>".format(len(rap.aste)))
        righe = []
        for r in rap.aste:
            mx = ""
            if r["massimo"]:
                mx = "max {}".format(euro(r["massimo"]))
            righe.append("<tr><td {td}><a href=\"{u}\">{t}</a><br><small>{s} · {o} offerte · {q}</small></td>"
                         "<td {td} align=right nowrap><b>{p}</b></td><td {td} width=\"30%\">{m}</td></tr>".format(
                             td=_TD, u=e(r["url"] or ""), t=e(r["titolo"] or ""),
                             s=e(SITI.get(r["sito"], SITI["DE"]).nome), o=r["offerte"] or 0, p=euro(r["prezzo"]),
                             q=e(_quando(_p(r["fine"]), a)), m=mx))
        h.append("<table {}>{}</table>".format(_STILE_TAB, "".join(righe)))
    sez("Altri annunci nuovi", "Boxer 2 valvole messi in vendita dall'ultimo giro.", rap.altri,
        max(1, cs.i("filtri", "righe_altri")))
    if rap.conclusi or rap.statistiche:
        h.append("<h3 style=\"margin:18px 0 4px\">Cosa si vende</h3><p style=\"margin:0;color:#5f6b7a\"><small>"
                 "Annunci seguiti dalla sorveglianza: venduto = asta con offerte o inserzione esaurita; invenduto = "
                 "finita senza vendita o rinnovata; sparito = tolto prima della fine (di solito venduto).</small></p>")
        if rap.conclusi:
            righe = ["<tr><td {td}><b>{s}</b></td><td {td}><a href=\"{u}\">{t}</a></td><td {td} align=right>{p}</td></tr>".format(
                td=_TD, s=e(r["stato"]), u=e(r["url"] or ""), t=e(r["titolo"] or ""),
                p=euro(r["prezzo_finale"]) if r["prezzo_finale"] else "") for r in rap.conclusi]
            h.append("<table {}>{}</table>".format(_STILE_TAB, "".join(righe)))
        if rap.statistiche:
            righe = ["<tr><td {td}>{v}</td><td {td} align=right>{a}</td><td {td} align=right>{b}</td>"
                     "<td {td} align=right>{c}</td><td {td} align=right>{q}</td><td {td} align=right>{m}</td></tr>".format(
                         td=_TD, v=e(v or ""), a=int(ven or 0), b=int(inv or 0), c=int(sp or 0),
                         q="{:.0f}%".format(100 * ((ven or 0) + (sp or 0)) / max(1, (ven or 0) + (inv or 0) + (sp or 0))),
                         m=euro(med) if med else "–")
                     for v, ven, inv, sp, med in rap.statistiche[:40]]
            h.append("<table {}><tr><th align=left>pezzo</th><th>venduti</th><th>invenduti</th><th>spariti</th>"
                     "<th>% via</th><th>prezzo medio</th></tr>{}</table>".format(_STILE_TAB, "".join(righe)))
    h.append("<h3 style=\"margin:18px 0 4px\">Da guardare a mano</h3><p style=\"margin:0;color:#5f6b7a\"><small>"
             "Siti di annunci senza API pubblica: il programma non li legge, qui ci sono le ricerche pronte.</small></p>")
    for nome, links in link_manuali():
        h.append("<p style=\"margin:4px 0\"><b>{}</b>: {}</p>".format(
            e(nome), " · ".join('<a href="{}">{}</a>'.format(e(u), e(p)) for p, u in links)))
    scart = ", ".join("{} {}".format(n, e(m)) for m, n in sorted(rap.scartati.items(), key=lambda x: -x[1]))
    h.append("<p style=\"color:#5f6b7a;font-size:12px;margin-top:18px\">Ricerche {} · chiamate API {} · annunci letti {} "
             "· nuovi boxer 2V {} · già visti {} · doppioni tra siti {} · ricontrollati {} · registrati nello storico {}"
             "<br>Scartati: {}</p>".format(rap.ricerche, rap.chiamate, rap.letti, len(rap.nuovi), rap.gia_visti,
                                          rap.doppioni, rap.controllati, rap.registrati, scart or "nessuno"))
    for x in rap.errori[:30]:
        h.append("<p style=\"color:#b26a00;font-size:12px;margin:0\">errore: {}</p>".format(e(x)))
    for x in rap.avvisi:
        h.append("<p style=\"color:#b26a00;font-size:12px;margin:0\">avviso: {}</p>".format(e(x)))
    h.append("<p style=\"color:#9aa5b1;font-size:11px\">Boxer Stock {} · dati dalla Browse API ufficiale di eBay. "
             "I prezzi in sterline, franchi e zloty sono convertiti con i cambi di sorveglia.ini.</p>".format(VERSIONE))
    h.append("</body></html>")
    return "\n".join(h)
