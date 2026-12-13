"""Conti economici: commissioni, costi per pezzo, netto, prezzo massimo del lotto.

Modello (tutto configurabile in config.ini):

  prezzo realizzabile (spedizione compresa) = quanto paga davvero l'acquirente di quel mercato
      fonte, in ordine di affidabilità:
        1. venduti registrati da te (venduti.csv)
        2. annunci spariti tra un controllo e l'altro (quasi sempre venduti) x fattore_prezzo_spariti
        3. mediana degli annunci attivi x fattore_prezzo_venduto (chi vende chiede più di quanto incassa)
  - spedizione reale dall'Italia verso quel mercato (per classe di ingombro)
  - imballo
  - commissioni eBay (sul totale pagato, spedizione compresa) + IVA sulle commissioni se non la recuperi
  - resi (percentuale del prezzo)
  - tempo (foto, inserzione, imballo, posta) x costo orario
  = netto per pezzo, prima del costo d'acquisto e dell'IVA sulle vendite

Il prezzo massimo del lotto è quello che, pagato, lascia ancora il rendimento minimo voluto
(roi_obiettivo_pct) sul capitale, tenendo conto che non tutto si vende (quota_vendita) e che
più pezzi uguali si vendono peggio (riduzione_pezzi_oltre).
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .analisi import DatiMercato, RisultatoRiga
from .ricerca import MERCATI

FATTORE_FIDUCIA = {"alta": 1.0, "media": 0.9, "bassa": 0.7, "nessuna": 0.0}
ORDINE_FIDUCIA = ["nessuna", "bassa", "media", "alta"]


def _min_fiducia(a: str, b: str) -> str:
    return a if ORDINE_FIDUCIA.index(a) < ORDINE_FIDUCIA.index(b) else b


def commissione(totale: float, mercato: str, cfg) -> float:
    """Commissione eBay su una vendita (totale = prezzo + spedizione pagati dall'acquirente)."""
    if cfg.profilo == "privato" or totale <= 0:
        return 0.0
    sez = "commissioni_de" if mercato == "EBAY_DE" else "commissioni_it"
    pct, soglia, pct_oltre = cfg.f(sez, "pct"), cfg.f(sez, "soglia"), cfg.f(sez, "pct_oltre")
    if soglia > 0 and totale > soglia:
        var = soglia * pct / 100 + (totale - soglia) * pct_oltre / 100
    else:
        var = totale * pct / 100
    fisso = cfg.f(sez, "fisso_ordine_sopra_10") if totale > 10 else cfg.f(sez, "fisso_ordine")
    c = var + fisso + totale * cfg.f(sez, "adeguamento_pct") / 100
    return c * (1 + cfg.f("vendita", "iva_su_commissioni_pct") / 100)


def costi_unitari(totale: float, mercato: str, classe: str, cfg) -> Dict[str, float]:
    tempo = cfg.f("vendita", "minuti_per_pezzo") / 60 * cfg.f("vendita", "costo_orario")
    return {
        "spedizione": cfg.spedizione(mercato, classe),
        "imballo": cfg.imballo(classe),
        "commissioni": commissione(totale, mercato, cfg),
        "resi": totale * cfg.f("vendita", "resi_pct") / 100,
        "tempo": tempo,
    }


def fiducia_statistiche(n: int, dispersione: float) -> str:
    if n >= 8 and dispersione < 0.6:
        return "alta"
    if n >= 4:
        return "media"
    if n >= 1:
        return "bassa"
    return "nessuna"


@dataclass
class StimaMercato:
    mercato: str
    rif_totale: float  # prezzo realizzabile, spedizione compresa
    fonte: str
    fiducia: str
    n: int
    mediana_annunci: Optional[float]
    costi: Dict[str, float]
    netto: float

    @property
    def prezzo_articolo(self) -> float:
        """Prezzo da mettere nell'inserzione, facendo pagare la spedizione al costo."""
        return self.rif_totale - self.costi["spedizione"]


def stima_mercato(dm: DatiMercato, cond: str, classe: str, cfg) -> Optional[StimaMercato]:
    st = dm.stats.get(cond)
    altra = "nuovo" if cond == "usato" else "usato"
    st_altra = dm.stats.get(altra)
    venduti = dm.venduti.get(cond) or []
    spariti = dm.spariti.get(cond) or []
    med = st.mediana if st else None
    if venduti:
        rif = statistics.median(venduti)
        fonte = "venduti registrati ({})".format(len(venduti))
        fiducia = "alta" if len(venduti) >= 3 else "media"
        n = len(venduti)
    elif len(spariti) >= 3:
        rif = statistics.median(spariti) * cfg.f("vendita", "fattore_prezzo_spariti")
        fonte = "annunci spariti, prob. venduti ({})".format(len(spariti))
        fiducia = "alta" if len(spariti) >= 6 else "media"
        n = len(spariti)
    elif st:
        rif = st.mediana * cfg.f("vendita", "fattore_prezzo_venduto")
        fonte = "annunci attivi ({})".format(st.n)
        fiducia = fiducia_statistiche(st.n, st.dispersione)
        n = st.n
    elif st_altra:
        rif = st_altra.mediana * cfg.f("vendita", "fattore_prezzo_venduto")
        if cond == "usato":
            rif *= cfg.f("vendita", "fattore_usato_da_nuovo")
            fonte = "stimato dai prezzi del nuovo/NOS ({})".format(st_altra.n)
        else:
            fonte = "stimato dai prezzi dell'usato ({}), prudente".format(st_altra.n)
        fiducia = "bassa"
        n = st_altra.n
    else:
        return None
    costi = costi_unitari(rif, dm.mercato, classe, cfg)
    return StimaMercato(dm.mercato, round(rif, 2), fonte, fiducia, n, med, costi, round(rif - sum(costi.values()), 2))


@dataclass
class Valutazione:
    condizione: str
    classe: str
    quantita: int
    mercati: Dict[str, Optional[StimaMercato]] = field(default_factory=dict)
    migliore: Optional[str] = None
    netto_unit: float = 0.0
    incasso_unit: float = 0.0
    fiducia: str = "nessuna"
    probabilita: List[float] = field(default_factory=list)
    atteso_netto: float = 0.0
    atteso_incasso: float = 0.0
    blocco: bool = False  # non vale la pena un'inserzione singola
    max_riga: float = 0.0
    diff_de_it_pct: Optional[float] = None
    note: List[str] = field(default_factory=list)

    @property
    def stima(self) -> Optional[StimaMercato]:
        return self.mercati.get(self.migliore) if self.migliore else None

    @property
    def valore_mercato(self) -> float:
        s = self.stima
        return s.rif_totale * self.quantita if s else 0.0


def iva_lotto(incasso: float, costo_acquisto: float, cfg) -> float:
    """IVA dovuta sulle vendite secondo il regime scelto (stima, da far verificare al commercialista)."""
    reg = cfg.regime_iva
    aliq = cfg.f("vendita", "iva_pct")
    if reg == "ordinario":
        return incasso * aliq / (100 + aliq)
    if reg == "margine":
        return max(0.0, incasso - costo_acquisto) * aliq / (100 + aliq)
    return 0.0


def utile(costo: float, netto: float, incasso: float, cfg, fissi: float = 0.0) -> float:
    return netto - iva_lotto(incasso, costo, cfg) - costo - fissi


def massimo_da_pagare(netto: float, incasso: float, cfg, fissi: float = 0.0) -> float:
    """Il prezzo più alto che lascia un utile >= roi_obiettivo x prezzo pagato."""
    roi = cfg.f("vendita", "roi_obiettivo_pct") / 100

    def g(c):
        return utile(c, netto, incasso, cfg, fissi) - roi * c

    if netto <= 0 or g(0.0) <= 0:
        return 0.0
    lo, hi = 0.0, netto
    for _ in range(80):
        mid = (lo + hi) / 2
        if g(mid) > 0:
            lo = mid
        else:
            hi = mid
    return lo


def valuta(ris: RisultatoRiga, cfg) -> Valutazione:
    cond = ris.riga.condizione or cfg.s("vendita", "condizione_predefinita")
    classe = ris.ricerca.classe
    v = Valutazione(cond, classe, ris.riga.quantita)
    for m in MERCATI:
        dm = ris.mercati.get(m)
        v.mercati[m] = stima_mercato(dm, cond, classe, cfg) if dm else None
    validi = [s for s in v.mercati.values() if s is not None]
    if not validi:
        v.note.append("nessun prezzo trovato: controlla a mano con i link")
        ris.valutazione = v
        return v
    # mercato migliore = netto ATTESO più alto: un prezzo alto visto su 1-2 annunci vale meno
    # di uno un po' più basso confermato da tanti annunci o da vendite reali
    validi.sort(key=lambda s: s.netto * FATTORE_FIDUCIA[s.fiducia], reverse=True)
    best = validi[0]
    v.migliore = best.mercato
    v.netto_unit = best.netto
    v.incasso_unit = best.rif_totale
    v.fiducia = best.fiducia
    de, it = v.mercati.get("EBAY_DE"), v.mercati.get("EBAY_IT")
    if de and it and it.rif_totale > 0:
        v.diff_de_it_pct = (de.rif_totale - it.rif_totale) / it.rif_totale * 100

    base = cfg.f("vendita", "quota_vendita") * FATTORE_FIDUCIA[v.fiducia]
    pieni = max(1, cfg.i("vendita", "pezzi_pieno_valore"))
    rid = cfg.f("vendita", "riduzione_pezzi_oltre")
    v.probabilita = [round(base if i < pieni else base * rid, 3) for i in range(v.quantita)]
    if v.quantita > pieni:
        v.note.append("{} pezzi uguali: oltre i primi {} si conta una vendita meno probabile".format(v.quantita, pieni))

    if v.netto_unit < cfg.f("vendita", "soglia_inserzione_singola"):
        v.blocco = True
        v.note.append("netto per pezzo {:.0f} €: non conviene un'inserzione singola, vendi in blocco "
                      "o insieme ad altri pezzi (non conteggiato nel massimo)".format(v.netto_unit))
    else:
        v.atteso_netto = sum(p * v.netto_unit for p in v.probabilita)
        v.atteso_incasso = sum(p * v.incasso_unit for p in v.probabilita)
        v.max_riga = massimo_da_pagare(v.atteso_netto, v.atteso_incasso, cfg)
    if v.fiducia == "bassa":
        v.note.append("pochi dati: prezzo da confermare con i venduti (link)")
    ris.valutazione = v
    return v


@dataclass
class Riepilogo:
    righe: int
    pezzi: int
    valore_mercato: float
    netto_atteso: float
    incasso_atteso: float
    iva_al_massimo: float
    massimo: float
    offerta_apertura: float
    utile_al_massimo: float
    utile_all_apertura: float
    costi_fissi: float
    per_mercato: Dict[str, int]
    in_blocco: int
    senza_prezzo: int
    fiducia_bassa: int


def riepiloga(risultati: List[RisultatoRiga], cfg, costi_fissi: float = 0.0) -> Riepilogo:
    vals = [r.valutazione for r in risultati if r.valutazione is not None]
    netto = sum(v.atteso_netto for v in vals)
    incasso = sum(v.atteso_incasso for v in vals)
    mx = massimo_da_pagare(netto, incasso, cfg, costi_fissi)
    apertura = mx * cfg.f("vendita", "offerta_apertura_pct") / 100
    per_m = {m: 0 for m in MERCATI}
    for v in vals:
        if v.migliore and not v.blocco:
            per_m[v.migliore] += v.quantita
    return Riepilogo(
        righe=len(risultati),
        pezzi=sum(r.riga.quantita for r in risultati),
        valore_mercato=sum(v.valore_mercato for v in vals),
        netto_atteso=netto,
        incasso_atteso=incasso,
        iva_al_massimo=iva_lotto(incasso, mx, cfg),
        massimo=mx,
        offerta_apertura=apertura,
        utile_al_massimo=utile(mx, netto, incasso, cfg, costi_fissi),
        utile_all_apertura=utile(apertura, netto, incasso, cfg, costi_fissi),
        costi_fissi=costi_fissi,
        per_mercato=per_m,
        in_blocco=sum(1 for v in vals if v.blocco),
        senza_prezzo=sum(1 for v in vals if v.migliore is None),
        fiducia_bassa=sum(1 for v in vals if v.fiducia == "bassa"),
    )
