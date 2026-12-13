"""Analisi di una riga del lotto: ricerca sui mercati, filtro, doppioni, statistiche, storico."""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .ebay import Annuncio, ErroreChiavi, ErroreEbay, ErroreLimite, ErroreRete, da_item_summary
from .ingresso import Riga
from .ricerca import MERCATI, Esito, Ricerca
from .stati import STATI, stato_da_titolo
from .testo import normalizza


# per i venduti registrati esiste anche "usato" = stato non indicato
STATI_VENDUTI = STATI + ("usato",)


@dataclass
class Statistiche:
    n_grezzi: int
    n: int
    minimo: float
    q1: float
    mediana: float
    q3: float
    massimo: float
    fuori_scala: int

    @property
    def dispersione(self) -> float:
        return (self.q3 - self.q1) / self.mediana if self.mediana else 0.0


def _quartili(v: List[float]) -> Tuple[float, float]:
    if len(v) < 2:
        return v[0], v[0]
    q = statistics.quantiles(v, n=4, method="inclusive")
    return q[0], q[2]


def statistiche(valori: List[float]) -> Optional[Statistiche]:
    """Statistiche robuste. Gli estremi vengono tolti con il metodo dei quartili (IQR) quando
    ci sono almeno 5 annunci; con 3-4 annunci si tolgono solo quelli oltre 3 volte (o sotto
    un terzo) la mediana; con 1-2 annunci non si toglie niente."""
    v = sorted(x for x in valori if x is not None and x > 0)
    if not v:
        return None
    n0 = len(v)
    if n0 >= 5:
        q1, q3 = _quartili(v)
        iqr = q3 - q1
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        tenuti = [x for x in v if lo <= x <= hi]
    elif n0 >= 3:
        med = statistics.median(v)
        tenuti = [x for x in v if med / 3 <= x <= med * 3]
    else:
        tenuti = v
    if not tenuti:
        tenuti = v
    q1, q3 = _quartili(tenuti)
    return Statistiche(n0, len(tenuti), tenuti[0], q1, statistics.median(tenuti), q3, tenuti[-1],
                       n0 - len(tenuti))


@dataclass
class Accettato:
    annuncio: Annuncio
    totale: float  # prezzo + spedizione verso l'acquirente di quel mercato (per l'unità venduta)
    spedizione: float
    spedizione_stimata: bool
    stato: str  # nuovo / revisionato / funzionante / da_revisionare
    unita: str


@dataclass
class DatiMercato:
    mercato: str
    trovati: int = 0
    accettati: List[Accettato] = field(default_factory=list)
    scarti: List[str] = field(default_factory=list)
    stats: Dict[str, Optional[Statistiche]] = field(default_factory=dict)
    precedente: Dict[str, Optional[Tuple[str, float, int]]] = field(default_factory=dict)
    spariti: Dict[str, List[float]] = field(default_factory=dict)
    venduti: Dict[str, List[float]] = field(default_factory=dict)
    invenduti: Dict[str, List[float]] = field(default_factory=dict)  # inserzioni finite senza vendita
    spariti_oggi: int = 0
    troncato: bool = False
    errore: str = ""
    note: List[str] = field(default_factory=list)
    query: List[str] = field(default_factory=list)


@dataclass
class RisultatoRiga:
    riga: Riga
    ricerca: Ricerca
    mercati: Dict[str, DatiMercato] = field(default_factory=dict)
    errore: str = ""
    valutazione: object = None  # economia.Valutazione
    # annunci Kleinanzeigen registrati a mano (prezzi CHIESTI in Germania): dove comprare, non dove vendere
    kleinanzeigen: Dict[str, List[float]] = field(default_factory=dict)

    @property
    def annunci_unici(self) -> int:
        """Annunci distinti su tutti i mercati (lo stesso annuncio visto da .de e .it conta una volta)."""
        ids = set()
        for dm in self.mercati.values():
            ids.update(a.annuncio.item_id for a in dm.accettati)
        return len(ids)


def filtra(ricerca: Ricerca, annunci: List[Annuncio], cfg, mercato: str) -> DatiMercato:
    dm = DatiMercato(mercato)
    dm.trovati = len(annunci)
    candidati: List[Tuple[Annuncio, Esito, str]] = []
    for a in annunci:
        es = ricerca.valuta_titolo(a.titolo)
        if not es.ok:
            dm.scarti.append(es.motivo)
            continue
        if es.unita != ricerca.unita:
            # una coppia si confronta solo con coppie, un pezzo singolo solo con singoli
            dm.scarti.append("unità diversa ({})".format(es.unita))
            continue
        g = stato_da_titolo(a.condizione_id, a.titolo, a.condizione_testo)
        if g == "difettoso":
            dm.scarti.append("rotto/inservibile")
            continue
        candidati.append((a, es, g))

    if ricerca.lati and candidati:
        certi = [c for c in candidati if c[1].lato_certo]
        if len(certi) >= 3:
            dm.scarti.extend(["lato non indicato"] * (len(candidati) - len(certi)))
            candidati = certi
        elif len(certi) < len(candidati):
            dm.note.append("pochi annunci indicano il lato: considerati anche quelli senza lato")
    if ricerca.sigle and candidati:
        certi = [c for c in candidati if c[1].sigla_certa]
        if len(certi) >= 3:
            dm.scarti.extend(["sigla non indicata"] * (len(candidati) - len(certi)))
            candidati = certi

    # doppioni: stesso venditore, stesso titolo, stesso prezzo (annunci ripubblicati o duplicati)
    visti = set()
    unici = []
    for c in candidati:
        a = c[0]
        k = (a.venditore.lower(), normalizza(a.titolo), round(a.prezzo, 2))
        if k in visti:
            dm.scarti.append("doppione")
            continue
        visti.add(k)
        unici.append(c)

    note_sped = [c[0].spedizione for c in unici if c[0].spedizione is not None]
    sped_default = statistics.median(note_sped) if note_sped else cfg.spedizione(mercato, ricerca.classe)
    stimate = 0
    for a, es, g in unici:
        sped = a.spedizione if a.spedizione is not None else sped_default
        stimate += a.spedizione is None
        dm.accettati.append(Accettato(a, round(a.prezzo + sped, 2), sped, a.spedizione is None, g, es.unita))
    if stimate:
        dm.note.append("{} annunci senza costo di spedizione: stimato {:.0f} €".format(stimate, sped_default))
    for st in STATI:
        dm.stats[st] = statistiche([x.totale for x in dm.accettati if x.stato == st])
    return dm


def venduti_per_stato(ricerca: Ricerca, righe: List[tuple]) -> Dict[str, List[float]]:
    """righe: (descrizione, unita, stato, totale) dei venduti registrati con la stessa chiave."""
    out: Dict[str, List[float]] = {s: [] for s in STATI_VENDUTI}
    for descr, unita, stato, totale in righe:
        if ricerca.venduto_compatibile(descr or "", unita or "pezzo"):
            out.setdefault(stato or "usato", []).append(totale)
    return out


def analizza_riga(riga: Riga, ricerca: Ricerca, client, storico, cfg, adesso: datetime,
                  esecuzione: int, usa_cache: bool = True) -> RisultatoRiga:
    """Le eccezioni ErroreChiavi, ErroreRete ed ErroreLimite risalgono: fermano le chiamate API.
    client=None: modalità senza rete (si usano solo venduti registrati e storico)."""
    ris = RisultatoRiga(riga, ricerca)
    for m in MERCATI:
        annunci: Dict[str, Annuncio] = {}
        troncato = False
        errore = ""
        query = ricerca.query(m) if client is not None else []
        for q in query:
            try:
                items, totale = client.cerca(q, m, usa_cache=usa_cache)
            except (ErroreChiavi, ErroreRete, ErroreLimite):
                raise
            except ErroreEbay as e:
                errore = str(e)
                continue
            if totale > len(items):
                troncato = True
            for it in items:
                a = da_item_summary(it, m)
                if a and a.item_id and a.item_id not in annunci:  # stesso annuncio da due query
                    annunci[a.item_id] = a
        dm = filtra(ricerca, list(annunci.values()), cfg, m)
        dm.query = query
        dm.troncato = troncato
        dm.errore = errore
        if troncato:
            dm.note.append("eBay ha più risultati di quelli letti: ricerca troppo generica")
        ris.mercati[m] = dm

        if storico is not None:
            giorni_v = cfg.i("storico", "giorni_venduti")
            dm.venduti = venduti_per_stato(ricerca, storico.manuali(ricerca.chiave_venduti, m, adesso, giorni_v,
                                                                    "venduto"))
            dm.invenduti = venduti_per_stato(ricerca, storico.manuali(ricerca.chiave_venduti, m, adesso, giorni_v,
                                                                      "invenduto"))
            if client is None:  # senza rete: niente osservazioni nuove né annunci spariti
                dm.note.append("senza rete: valutato solo sui venduti registrati")
                continue
            for cond in STATI:
                st = dm.stats.get(cond)
                dm.precedente[cond] = storico.osservazione_precedente(ricerca.chiave, m, cond, adesso)
                storico.salva_osservazione(esecuzione, adesso, ricerca.chiave, m, cond,
                                           st.n if st else 0,
                                           st.minimo if st else None,
                                           st.mediana if st else None,
                                           st.massimo if st else None)
            dm.spariti_oggi = storico.aggiorna_annunci(
                ricerca.chiave, m,
                [{"item_id": x.annuncio.item_id, "prezzo": x.annuncio.prezzo, "spedizione": x.spedizione,
                  "totale": x.totale, "condizione": x.stato, "paese": x.annuncio.paese}
                 for x in dm.accettati],
                adesso, completo=(not troncato and not errore))
            giorni_sp = cfg.i("storico", "giorni_spariti")
            for cond in STATI:
                dm.spariti[cond] = storico.spariti(ricerca.chiave, m, cond, adesso, giorni_sp)
            storico.salva()
    if storico is not None:
        ris.kleinanzeigen = venduti_per_stato(
            ricerca, storico.manuali(ricerca.chiave_venduti, "KA", adesso, cfg.i("storico", "giorni_venduti")))
    return ris
