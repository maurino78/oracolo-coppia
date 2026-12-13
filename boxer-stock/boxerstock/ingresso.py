"""Lettura di codici.csv (e venduti.csv)."""

from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .testo import normalizza, numero, pulisci_codice


class ErroreIngresso(Exception):
    pass


@dataclass
class Riga:
    numero: int
    codice: str
    descrizione: str
    quantita: int = 1
    condizione: str = ""  # usato / nuovo / '' (= predefinita)
    classe: str = ""  # P/M/G/X opzionale
    avvisi: List[str] = field(default_factory=list)


_SINONIMI_COLONNE = {
    "codice": ("codice", "cod", "codice bmw", "part number", "teilenummer", "numero", "code"),
    "descrizione": ("descrizione", "desc", "descr", "pezzo", "articolo", "beschreibung"),
    "quantita": ("quantita", "qta", "qt", "quantità", "pezzi", "q", "menge", "n"),
    "condizione": ("condizione", "cond", "stato", "zustand"),
    "classe": ("classe", "ingombro", "dimensione", "misura"),
}


def _leggi_testo(percorso: str) -> str:
    with open(percorso, "rb") as fh:
        dati = fh.read()
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return dati.decode(cod)
        except UnicodeDecodeError:
            continue
    raise ErroreIngresso("{}: codifica del file non riconosciuta".format(percorso))


def _separatore(testo: str) -> str:
    prime = [r for r in testo.splitlines() if r.strip()][:5]
    campione = "\n".join(prime)
    conteggi = {s: campione.count(s) for s in (";", "\t", ",")}
    # la virgola è ambigua (decimali): la si usa solo se non ci sono ';' o tab
    if conteggi[";"]:
        return ";"
    if conteggi["\t"]:
        return "\t"
    return ","


def _mappa_intestazione(intest: List[str]) -> Optional[dict]:
    mappa = {}
    for i, nome in enumerate(intest):
        n = normalizza(nome).replace("_", " ")
        for campo, sinonimi in _SINONIMI_COLONNE.items():
            if n in [normalizza(s) for s in sinonimi] and campo not in mappa:
                mappa[campo] = i
    return mappa if ("codice" in mappa or "descrizione" in mappa) else None


def _condizione(v: str) -> str:
    n = normalizza(v)
    if not n:
        return ""
    if n in ("nuovo", "nuova", "nos", "new", "neu", "n", "nuovo nos", "fondo di magazzino"):
        return "nuovo"
    if n in ("usato", "usata", "used", "gebraucht", "u", "revisionato"):
        return "usato"
    return "?"


def leggi_codici(percorso: str) -> Tuple[List[Riga], List[str]]:
    """Restituisce (righe, avvisi). Solleva ErroreIngresso per errori bloccanti."""
    if not os.path.exists(percorso):
        raise ErroreIngresso("Non trovo il file {}".format(percorso))
    testo = _leggi_testo(percorso)
    if not testo.strip():
        raise ErroreIngresso("{} è vuoto".format(os.path.basename(percorso)))
    sep = _separatore(testo)
    righe_csv = list(csv.reader(io.StringIO(testo), delimiter=sep))
    avvisi: List[str] = []
    mappa = _mappa_intestazione(righe_csv[0]) if righe_csv else None
    inizio = 1
    if mappa is None:
        mappa = {"codice": 0, "descrizione": 1, "quantita": 2, "condizione": 3, "classe": 4}
        inizio = 0
        avvisi.append("Intestazione non trovata: uso l'ordine codice;descrizione;quantita")

    def cella(r, campo):
        i = mappa.get(campo)
        return r[i].strip() if i is not None and i < len(r) else ""

    righe: List[Riga] = []
    for n, r in enumerate(righe_csv[inizio:], inizio + 1):
        if not any(c.strip() for c in r) or r[0].strip().startswith("#"):
            continue
        cod_grezzo, descr = cella(r, "codice"), cella(r, "descrizione")
        riga = Riga(n, "", descr)
        if cod_grezzo:
            cod = pulisci_codice(cod_grezzo)
            if cod:
                riga.codice = cod
                if len(cod) != 11:
                    riga.avvisi.append("codice di {} cifre (i codici BMW ne hanno 11)".format(len(cod)))
            elif any(ch.isalpha() for ch in cod_grezzo) and not descr:
                riga.descrizione = cod_grezzo  # descrizione finita nella colonna sbagliata
                riga.avvisi.append("'{}' non è un codice: lo uso come descrizione".format(cod_grezzo))
            else:
                riga.avvisi.append("codice '{}' non valido: cerco per descrizione".format(cod_grezzo))
        if not riga.codice and not riga.descrizione:
            avvisi.append("Riga {}: né codice né descrizione, saltata".format(n))
            continue
        q = cella(r, "quantita")
        if q:
            try:
                qv = numero(q)
                if qv <= 0 or qv != int(qv):
                    raise ValueError
                riga.quantita = int(qv)
            except ValueError:
                riga.avvisi.append("quantità '{}' non valida: uso 1".format(q))
        c = _condizione(cella(r, "condizione"))
        if c == "?":
            riga.avvisi.append("condizione '{}' non riconosciuta (usa 'usato' o 'nuovo')".format(cella(r, "condizione")))
            c = ""
        riga.condizione = c
        cl = cella(r, "classe").upper()[:1]
        riga.classe = cl if cl in ("P", "M", "G", "X") else ""
        righe.append(riga)
    if not righe:
        raise ErroreIngresso("{}: nessuna riga valida".format(os.path.basename(percorso)))
    return righe, avvisi


# ---------------------------------------------------------------- venduti.csv


@dataclass
class Venduto:
    data: str
    codice: str
    descrizione: str
    prezzo: float
    spedizione: float
    condizione: str
    mercato: str
    note: str = ""


def _mercato(v: str) -> str:
    n = normalizza(v)
    if (n in ("de", "ebay_de", "ebay-de", "germania", "deutschland") or n.endswith(" de")
            or "kleinanzeigen" in n or "germania" in n):
        return "EBAY_DE"
    return "EBAY_IT"


def leggi_venduti(percorso: str) -> Tuple[List[Venduto], List[str]]:
    """venduti.csv: data;codice;descrizione;prezzo;spedizione;condizione;mercato;note

    Prezzi di vendita REALI che hai visto (venduti eBay aperti a mano, tue vendite...)."""
    if not os.path.exists(percorso):
        return [], []
    testo = _leggi_testo(percorso)
    sep = _separatore(testo)
    out, avvisi = [], []
    for n, r in enumerate(csv.reader(io.StringIO(testo), delimiter=sep), 1):
        if not r or not any(c.strip() for c in r) or r[0].strip().startswith("#"):
            continue
        if n == 1 and normalizza(r[0]) == "data":
            continue
        r = [c.strip() for c in r] + [""] * 8
        try:
            prezzo = numero(r[3])
        except ValueError:
            avvisi.append("venduti.csv riga {}: prezzo '{}' non valido, saltata".format(n, r[3]))
            continue
        try:
            sped = numero(r[4]) if r[4] else 0.0
        except ValueError:
            sped = 0.0
        cod = pulisci_codice(r[1])
        if not cod and not r[2]:
            avvisi.append("venduti.csv riga {}: manca codice o descrizione, saltata".format(n))
            continue
        cond = _condizione(r[5]) or "usato"
        out.append(Venduto(r[0], cod, r[2], prezzo, sped, "usato" if cond == "?" else cond,
                           _mercato(r[6]), r[7]))
    return out, avvisi
