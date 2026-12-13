"""Conti economici: commissioni, costi per pezzo, netto, prezzo massimo del lotto.

Modello (tutto configurabile in config.ini):

  prezzo realizzabile (spedizione compresa) = quanto paga davvero l'acquirente di quel mercato
      fonte, in ordine di affidabilità:
        1. venduti registrati da te (venduti.csv) dello stesso stato; se lo stato non è indicato
           e i venduti sono almeno 5, percentili: da revisionare 25°, funzionante 50°, revisionato 75°
        2. annunci spariti tra un controllo e l'altro (quasi sempre venduti) x fattore_prezzo_spariti
        3. mediana degli annunci attivi x fattore_prezzo_venduto (chi vende chiede più di quanto incassa)
        4. senza dati per quello stato: dagli altri stati con i fattori di [stati]
      per i pezzi revisionabili si calcola anche lo scenario "revisionato" (prezzo da revisionato
      meno ricambi e ore di [revisione_pezzi]) e si tiene quello che permette di pagare di più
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
from typing import Dict, List, Optional, Tuple

from .analisi import DatiMercato, RisultatoRiga
from .ricerca import MERCATI
from .stati import NOME_STATO, PEZZI_PER_UNITA, STATI, STATI_USATO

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


def percentile(valori: List[float], pct: float) -> float:
    """Percentile con interpolazione lineare (metodo 'inclusivo': 0 = minimo, 100 = massimo)."""
    v = sorted(valori)
    if len(v) == 1:
        return v[0]
    pos = (len(v) - 1) * pct / 100
    i = int(pos)
    if i >= len(v) - 1:
        return v[-1]
    return v[i] + (v[i + 1] - v[i]) * (pos - i)


def _quantile_stato(stato: str, cfg) -> float:
    if stato == "da_revisionare":
        return cfg.f("stati", "quantile_da_revisionare")
    if stato == "revisionato":
        return cfg.f("stati", "quantile_revisionato")
    return 50.0


def _prezzo_diretto(dm: DatiMercato, stato: str, cfg) -> Optional[Tuple[float, str, str, int]]:
    """(prezzo, fonte, fiducia, n) da dati di QUELLO stato, None se mancano."""
    venduti = dm.venduti.get(stato) or []
    if venduti:
        return (statistics.median(venduti), "venduti registrati {} ({})".format(NOME_STATO[stato], len(venduti)),
                "alta" if len(venduti) >= 3 else "media", len(venduti))
    generici = dm.venduti.get("usato") or []
    if stato in STATI_USATO and len(generici) >= cfg.i("stati", "min_venduti_quantili"):
        q = _quantile_stato(stato, cfg)
        return (percentile(generici, q),
                "venduti registrati senza stato ({}), {}° percentile".format(len(generici), int(round(q))),
                "media", len(generici))
    if stato == "funzionante" and generici:  # pochi venduti senza stato: valgono come funzionante
        return (statistics.median(generici), "venduti registrati senza stato ({})".format(len(generici)),
                "media" if len(generici) >= 3 else "bassa", len(generici))
    spariti = dm.spariti.get(stato) or []
    if len(spariti) >= 3:
        return (statistics.median(spariti) * cfg.f("vendita", "fattore_prezzo_spariti"),
                "annunci {} spariti, prob. venduti ({})".format(NOME_STATO[stato], len(spariti)),
                "alta" if len(spariti) >= 6 else "media", len(spariti))
    st = dm.stats.get(stato)
    if st:
        return (st.mediana * cfg.f("vendita", "fattore_prezzo_venduto"),
                "annunci attivi {} ({})".format(NOME_STATO[stato], st.n),
                fiducia_statistiche(st.n, st.dispersione), st.n)
    return None


def prezzo_stato(dm: DatiMercato, stato: str, cfg) -> Optional[Tuple[float, str, str, int]]:
    """Prezzo realizzabile per uno stato. Se per quello stato non ci sono dati lo si ricava dagli
    altri stati con i fattori di [stati] (un livello di fiducia in meno)."""
    if stato not in STATI:  # "usato" generico = funzionante
        stato = "funzionante"
    diretto = _prezzo_diretto(dm, stato, cfg)
    if diretto:
        return diretto
    fonti = []
    for altro in STATI:
        if altro == stato:
            continue
        d = _prezzo_diretto(dm, altro, cfg)
        if d:
            fonti.append((altro, d))
    if not fonti:
        return None
    # base preferita: i venduti reali, poi la fiducia più alta, poi più dati
    fonti.sort(key=lambda f: (f[1][1].startswith("venduti"), ORDINE_FIDUCIA.index(f[1][2]), f[1][3]),
               reverse=True)
    altro, (prezzo, fonte, fid, n) = fonti[0]
    fattore = cfg.f("stati", stato) / cfg.f("stati", altro)
    fid = ORDINE_FIDUCIA[max(1, ORDINE_FIDUCIA.index(fid) - 1)]
    return (prezzo * fattore, "stimato da {}: {} x {:.2f}".format(NOME_STATO[altro], fonte, fattore), fid, n)


def stima_mercato(dm: DatiMercato, stato: str, classe: str, cfg) -> Optional[StimaMercato]:
    p = prezzo_stato(dm, stato, cfg)
    if p is None:
        return None
    rif, fonte, fiducia, n = p
    st = dm.stats.get(stato)
    costi = costi_unitari(rif, dm.mercato, classe, cfg)
    return StimaMercato(dm.mercato, round(rif, 2), fonte, fiducia, n, st.mediana if st else None, costi,
                        round(rif - sum(costi.values()), 2))


@dataclass
class Scenario:
    """Un modo di vendere la riga: così com'è, oppure dopo averla revisionata."""
    nome: str  # "cosi" / "revisionato"
    stato: str
    mercati: Dict[str, Optional[StimaMercato]] = field(default_factory=dict)
    migliore: Optional[str] = None
    costo_revisione_unit: float = 0.0  # per unità venduta (una coppia = due pezzi)
    netto_unit: float = 0.0  # già tolto il costo della revisione
    incasso_unit: float = 0.0
    fiducia: str = "nessuna"
    probabilita: List[float] = field(default_factory=list)
    atteso_netto: float = 0.0
    atteso_incasso: float = 0.0
    max_riga: float = 0.0
    n_venduti: int = 0  # inserzioni concluse registrate (mercato migliore)
    n_invenduti: int = 0
    fonte_probabilita: str = ""

    @property
    def stima(self) -> Optional[StimaMercato]:
        return self.mercati.get(self.migliore) if self.migliore else None

    @property
    def quota_venduto(self) -> Optional[float]:
        tot = self.n_venduti + self.n_invenduti
        return self.n_venduti / tot if tot else None


def probabilita_base(dm: Optional[DatiMercato], fiducia: str, cfg) -> Tuple[float, str, int, int]:
    """Probabilità di vendere un'unità. Se in venduti.csv ci sono abbastanza inserzioni concluse
    (vendute + invendute), si usa la percentuale REALE di venduto; altrimenti quota_vendita x fiducia."""
    nv = sum(len(x) for x in dm.venduti.values()) if dm else 0
    ni = sum(len(x) for x in dm.invenduti.values()) if dm else 0
    if ni and nv + ni >= cfg.i("vendita", "min_conclusi"):
        p = min(nv / (nv + ni), cfg.f("vendita", "quota_vendita_massima"))
        return p, "venduto il {:.0f}% delle inserzioni concluse ({} su {})".format(
            nv / (nv + ni) * 100, nv, nv + ni), nv, ni
    p = cfg.f("vendita", "quota_vendita") * FATTORE_FIDUCIA[fiducia]
    motivo = "stima: quota_vendita {:.2f} x fiducia {}".format(cfg.f("vendita", "quota_vendita"), fiducia)
    if nv and not ni:
        motivo += " (registra anche gli INVENDUTI per avere la percentuale reale)"
    return p, motivo, nv, ni


@dataclass
class Valutazione:
    stato: str
    unita: str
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
    cosi: Optional[Scenario] = None
    revisione: Optional[Scenario] = None  # None se il pezzo non si revisiona
    scelto: str = "cosi"  # quale scenario entra nel conto del lotto

    @property
    def condizione(self) -> str:  # compatibilità con la 2.0
        return self.stato

    @property
    def stima(self) -> Optional[StimaMercato]:
        return self.mercati.get(self.migliore) if self.migliore else None

    @property
    def valore_mercato(self) -> float:
        """Valore di mercato della riga COSÌ COM'È."""
        s = self.cosi.stima if self.cosi else None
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


def _scenario(ris: RisultatoRiga, nome: str, stato: str, cfg, costo_rev: float = 0.0) -> Scenario:
    sc = Scenario(nome, stato, costo_revisione_unit=costo_rev)
    classe = ris.ricerca.classe
    for m in MERCATI:
        dm = ris.mercati.get(m)
        sc.mercati[m] = stima_mercato(dm, stato, classe, cfg) if dm else None
    validi = [x for x in sc.mercati.values() if x is not None]
    if not validi:
        return sc
    # mercato migliore = netto ATTESO più alto: un prezzo alto visto su 1-2 annunci vale meno
    # di uno un po' più basso confermato da tanti annunci o da vendite reali
    validi.sort(key=lambda x: x.netto * FATTORE_FIDUCIA[x.fiducia], reverse=True)
    best = validi[0]
    sc.migliore = best.mercato
    sc.netto_unit = round(best.netto - costo_rev, 2)
    sc.incasso_unit = best.rif_totale
    sc.fiducia = best.fiducia
    base, sc.fonte_probabilita, sc.n_venduti, sc.n_invenduti = probabilita_base(
        ris.mercati.get(best.mercato), sc.fiducia, cfg)
    pieni = max(1, cfg.i("vendita", "pezzi_pieno_valore"))
    rid = cfg.f("vendita", "riduzione_pezzi_oltre")
    q = ris.riga.quantita
    sc.probabilita = [round(base if i < pieni else base * rid, 3) for i in range(q)]
    if sc.netto_unit > 0:
        sc.atteso_netto = sum(p * sc.netto_unit for p in sc.probabilita)
        sc.atteso_incasso = sum(p * sc.incasso_unit for p in sc.probabilita)
        sc.max_riga = massimo_da_pagare(sc.atteso_netto, sc.atteso_incasso, cfg)
    return sc


def valuta(ris: RisultatoRiga, cfg) -> Valutazione:
    stato = ris.ricerca.stato or ris.riga.condizione or cfg.condizione_predefinita
    unita = ris.ricerca.unita
    v = Valutazione(stato, unita, ris.ricerca.classe, ris.riga.quantita)
    v.cosi = _scenario(ris, "cosi", stato, cfg)

    voce = ris.ricerca.voce.nome if ris.ricerca.voce else ""
    # Lo scenario revisione si calcola solo se lo chiedi: finché i pezzi non sono in officina non si sa
    # cosa c'è da fare. Colonna 'revisione' con un importo = calcolalo per quella riga.
    revisionabile = stato in ("da_revisionare", "funzionante")
    su_misura = getattr(ris.riga, "revisione", None)
    costo = None
    if revisionabile and su_misura is not None:
        if su_misura >= 0:  # costo scritto nella riga: ogni lotto è un caso a parte
            costo = su_misura
            v.note.append("revisione: costo indicato nella riga, {:.0f} €".format(su_misura))
    elif revisionabile and cfg.s("revisione", "attiva").lower() in ("si", "sì", "yes", "1", "true"):
        rev = cfg.costo_revisione(voce)
        if rev is not None:
            costo = rev[2] * PEZZI_PER_UNITA.get(unita, 1)
    if costo is not None:
        v.revisione = _scenario(ris, "revisionato", "revisionato", cfg, costo)

    sc = v.cosi
    if v.revisione and v.revisione.migliore and (sc.migliore is None or v.revisione.max_riga > sc.max_riga):
        sc = v.revisione
        v.scelto = "revisionato"
    v.mercati = sc.mercati
    v.migliore = sc.migliore
    v.netto_unit, v.incasso_unit, v.fiducia = sc.netto_unit, sc.incasso_unit, sc.fiducia
    v.probabilita = sc.probabilita
    if v.migliore is None:
        v.note.append("nessun prezzo trovato: controlla a mano con i link")
        ris.valutazione = v
        return v
    de, it = v.mercati.get("EBAY_DE"), v.mercati.get("EBAY_IT")
    if de and it and it.rif_totale > 0:
        v.diff_de_it_pct = (de.rif_totale - it.rif_totale) / it.rif_totale * 100
    pieni = max(1, cfg.i("vendita", "pezzi_pieno_valore"))
    if v.quantita > pieni:
        v.note.append("{} pezzi uguali: oltre i primi {} si conta una vendita meno probabile".format(v.quantita, pieni))
    if v.revisione and v.revisione.migliore and v.cosi.migliore:
        if v.scelto == "revisionato":
            v.note.append("conviene revisionarlo: massimo {:.0f} € contro {:.0f} € così com'è".format(
                v.revisione.max_riga, v.cosi.max_riga))
        else:
            v.note.append("conviene venderlo così com'è: massimo {:.0f} € contro {:.0f} € revisionandolo".format(
                v.cosi.max_riga, v.revisione.max_riga))

    if v.netto_unit < cfg.f("vendita", "soglia_inserzione_singola"):
        v.blocco = True
        v.note.append("netto per pezzo {:.0f} €: non conviene un'inserzione singola, vendi in blocco "
                      "o insieme ad altri pezzi (non conteggiato nel massimo)".format(v.netto_unit))
    else:
        v.atteso_netto, v.atteso_incasso, v.max_riga = sc.atteso_netto, sc.atteso_incasso, sc.max_riga
    if v.fiducia == "bassa":
        v.note.append("pochi dati: prezzo da confermare con i venduti (link)")
    v.note.append("probabilità di vendita {:.0f}%: {}".format(v.probabilita[0] * 100, sc.fonte_probabilita)
                  if v.probabilita else sc.fonte_probabilita)
    dm = ris.mercati.get(v.migliore)
    inv = [x for xs in dm.invenduti.values() for x in xs] if dm else []
    if inv:
        mi = statistics.median(inv)
        v.note.append("invenduti: {} inserzioni, mediana {:.0f} €{}".format(
            len(inv), mi, " (il prezzo stimato è sopra: rischio di non vendere)" if v.incasso_unit > mi else ""))
    _nota_kleinanzeigen(ris, v)
    ris.valutazione = v
    return v


def _nota_kleinanzeigen(ris: RisultatoRiga, v: Valutazione) -> None:
    """Confronto con i prezzi chiesti su Kleinanzeigen (Germania, privati): dove si può comprare."""
    ka = getattr(ris, "kleinanzeigen", None) or {}
    stesso = ka.get(v.stato) or []
    tutti = [x for xs in ka.values() for x in xs]
    if not tutti:
        return
    base, cosa = (stesso, NOME_STATO.get(v.stato, v.stato)) if stesso else (tutti, "tutti gli stati")
    med = statistics.median(base)
    testo = "Kleinanzeigen: {} ({}), prezzo chiesto {}{:.0f} € (da trattare)".format(
        "1 annuncio" if len(base) == 1 else "{} annunci".format(len(base)), cosa,
        "" if len(base) == 1 else "mediano ", med)
    if v.max_riga and v.max_riga < med:
        testo += ": il tuo massimo è sotto, in Germania non lo compri a questo prezzo"
    elif v.max_riga:
        testo += ": in Germania si trova anche sotto il tuo massimo"
    if v.incasso_unit:
        testo += "; rivendita stimata {:.0f} € ({:+.0f}%)".format(v.incasso_unit, (v.incasso_unit - med) / med * 100)
    v.note.append(testo)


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
    prezzo_richiesto: Optional[float] = None
    utile_al_richiesto: Optional[float] = None
    rendimento_al_richiesto_pct: Optional[float] = None


def riepiloga(risultati: List[RisultatoRiga], cfg, costi_fissi: float = 0.0,
              prezzo_richiesto: Optional[float] = None) -> Riepilogo:
    vals = [r.valutazione for r in risultati if r.valutazione is not None]
    netto = sum(v.atteso_netto for v in vals)
    incasso = sum(v.atteso_incasso for v in vals)
    mx = massimo_da_pagare(netto, incasso, cfg, costi_fissi)
    apertura = mx * cfg.f("vendita", "offerta_apertura_pct") / 100
    per_m = {m: 0 for m in MERCATI}
    for v in vals:
        if v.migliore and not v.blocco:
            per_m[v.migliore] += v.quantita
    ut_rich = utile(prezzo_richiesto, netto, incasso, cfg, costi_fissi) if prezzo_richiesto is not None else None
    return Riepilogo(
        prezzo_richiesto=prezzo_richiesto,
        utile_al_richiesto=ut_rich,
        rendimento_al_richiesto_pct=(ut_rich / prezzo_richiesto * 100) if prezzo_richiesto else None,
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
