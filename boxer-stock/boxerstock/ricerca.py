"""Costruzione delle ricerche e filtro dei titoli degli annunci."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .dizionario import (ESCLUSIONI_GENERALI, ESCLUSIONI_SEMPRE, LATI, OPPOSTI, PAROLE_VUOTE,
                         Dizionario, Voce, lati_in)
from .testo import (Modello, codice_spaziato, normalizza, titolo_ha_codice, titolo_ha_modello,
                    togli_modelli, trova_modelli)

MERCATI = ("EBAY_DE", "EBAY_IT")
NOME_MERCATO = {"EBAY_DE": "eBay.de", "EBAY_IT": "eBay.it"}
SIGLA_MERCATO = {"EBAY_DE": "DE", "EBAY_IT": "IT"}

_RE_COPPIA = re.compile(
    r"(?<![a-z0-9])(?:paar|coppia|pair|2\s?x|2\s?stuck|2\s?stk|2\s?pezzi|2\s?pz|beide|"
    r"dx\s?(?:e|\+|/|-|&)\s?sx|sx\s?(?:e|\+|/|-|&)\s?dx|"
    r"links\s?(?:und|\+|/|&|-)\s?rechts|rechts\s?(?:und|\+|/|&|-)\s?links|"
    r"destro\s?e\s?sinistro|sinistro\s?e\s?destro)(?![a-z0-9])"
)


@dataclass
class Esito:
    ok: bool
    motivo: str = ""
    divisore: int = 1  # 2 se l'annuncio vende una coppia
    lato_certo: bool = True  # False se il titolo non dice il lato cercato


def _contiene(titolo_norm: str, parola: str) -> bool:
    """Parole lunghe: anche dentro parole composte tedesche (Kopfdichtung contiene dichtung).
    Parole corte: solo come parola intera (vite non deve trovare 'avvitare')."""
    if len(parola) >= 6:
        return parola in titolo_norm
    return re.search(r"(?<![a-z0-9])" + re.escape(parola) + r"(?![a-z0-9])", titolo_norm) is not None


@dataclass
class Ricerca:
    chiave: str  # identifica il pezzo nello storico
    descrizione: str
    codice: str = ""
    voce: Optional[Voce] = None
    modelli: List[Modello] = field(default_factory=list)
    lati: List[str] = field(default_factory=list)
    parole_libere: List[str] = field(default_factory=list)  # descrizione non trovata nel dizionario
    classe: str = "M"
    avvisi: List[str] = field(default_factory=list)

    @property
    def per_codice(self) -> bool:
        return bool(self.codice)

    @property
    def etichetta(self) -> str:
        if self.codice:
            return codice_spaziato(self.codice)
        return self.descrizione

    # ------------------------------------------------------------ query
    def _testo_modello(self) -> str:
        return " ".join(m.per_query() for m in self.modelli[:1])

    def query(self, mercato: str) -> List[str]:
        if self.codice:
            q = [self.codice]
            sp = codice_spaziato(self.codice)
            if sp != self.codice:
                q.append(sp)
            return q
        mod = self._testo_modello()
        if self.voce:
            termine = self.voce.query_de() if mercato == "EBAY_DE" else self.voce.query_it()
        else:
            termine = " ".join(self.parole_libere)
        return [re.sub(r"\s+", " ", "BMW {} {}".format(mod, termine)).strip()]

    def query_manuale(self, mercato: str) -> str:
        """Testo per i link da aprire a mano."""
        if self.codice:
            return self.codice
        return self.query(mercato)[0]

    # ------------------------------------------------------------ filtro
    def _accessorio(self, t: str) -> str:
        termini = " ".join(self.voce.termini()) if self.voce else ""
        for e in ESCLUSIONI_GENERALI:
            if e in termini:  # es. cerco 'guarnizione testata': 'dichtung' non va escluso
                continue
            if _contiene(t, e):
                return "accessorio/altro: " + e
        return ""

    def valuta_titolo(self, titolo: str) -> Esito:
        t = normalizza(titolo)
        divisore = 2 if _RE_COPPIA.search(t) else 1

        for e in ESCLUSIONI_SEMPRE:
            if _contiene(t, e):
                return Esito(False, "ricerca/difettoso: " + e)

        if self.codice:
            if not titolo_ha_codice(titolo, self.codice):
                return Esito(False, "codice assente nel titolo")
            # "Dichtung passend für 11121335060": il codice c'è ma il pezzo è un altro
            motivo = self._accessorio(t)
            if motivo:
                return Esito(False, motivo)
            return Esito(True, divisore=divisore)

        # 1) modello
        if self.modelli:
            if not titolo_ha_modello(titolo, self.modelli):
                return Esito(False, "modello diverso o assente")
        elif not re.search(r"(?<![a-z])(bmw|boxer)(?![a-z])", t):
            return Esito(False, "non BMW")

        # 2) pezzo
        if self.voce:
            if not self.voce.regex.search(t):
                return Esito(False, "pezzo diverso")
            termini = " ".join(self.voce.termini())
            for e in self.voce.escludi:
                if e in termini:  # 'feder' non deve escludere 'Federbein' se cerco l'ammortizzatore
                    continue
                # esclusioni specifiche del pezzo: anche dentro le parole composte (Düsennadel)
                if (len(e) >= 4 and e in t) or _contiene(t, e):
                    return Esito(False, "altro pezzo/accessorio: " + e)
            motivo = self._accessorio(t)
            if motivo:
                return Esito(False, motivo)
        else:
            for p in self.parole_libere:
                radice = p[:-1] if len(p) > 4 else p  # cilindro/cilindri
                if not re.search(r"(?<![a-z0-9])" + re.escape(radice), t):
                    return Esito(False, "manca la parola '{}'".format(p))

        # 3) lato
        lato_certo = True
        if self.lati:
            parole_titolo = set(re.findall(r"[a-z]+", t))
            for lato in self.lati:
                ha = any(f in parole_titolo for f in LATI[lato])
                opposto = any(f in parole_titolo for f in LATI[OPPOSTI[lato]])
                if not ha and opposto:
                    return Esito(False, "lato opposto")
                if not ha:
                    lato_certo = False
        return Esito(True, divisore=divisore, lato_certo=lato_certo)


def chiave_pezzo(codice: str, descrizione: str) -> str:
    if codice:
        return "c:" + codice
    return "d:" + normalizza(descrizione)


def crea_ricerca(codice: str, descrizione: str, diz: Dizionario, classe: str = "") -> Ricerca:
    descrizione = (descrizione or "").strip()
    r = Ricerca(chiave=chiave_pezzo(codice, descrizione), descrizione=descrizione, codice=codice)
    voce, _ = diz.cerca(descrizione) if descrizione else (None, "")
    r.voce = voce
    r.modelli = trova_modelli(descrizione)
    if not codice:
        r.lati = lati_in(descrizione)
        if voce is None:
            resto = togli_modelli(descrizione)
            r.parole_libere = [p for p in re.findall(r"[a-z0-9]+", resto)
                               if p not in PAROLE_VUOTE and len(p) >= 3 and p not in _tutte_forme_lato()]
            if descrizione:
                r.avvisi.append("pezzo non presente nel dizionario: ricerca con le parole italiane "
                                "(su eBay.de troverà poco). Aggiungilo a dizionario_extra.csv")
        if not r.modelli:
            r.avvisi.append("nessun modello nella descrizione (es. R90): risultati meno precisi")
    if classe and classe.upper()[:1] in "PMGX":
        r.classe = classe.upper()[:1]
    elif voce:
        r.classe = voce.classe
    return r


def _tutte_forme_lato():
    s = set()
    for forme in LATI.values():
        s.update(forme)
    return s


def coppia_nel_titolo(titolo: str) -> bool:
    return bool(_RE_COPPIA.search(normalizza(titolo)))


def riassumi_scarti(motivi: List[str]) -> List[Tuple[str, int]]:
    conta = {}
    for m in motivi:
        k = m.split(":")[0]
        conta[k] = conta.get(k, 0) + 1
    return sorted(conta.items(), key=lambda kv: -kv[1])
