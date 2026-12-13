"""Lettura di codici.csv (e venduti.csv)."""

from __future__ import annotations

import csv
import io
import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .stati import NOME_STATO, stato_da_cella, unita_da_cella
from .testo import normalizza, numero, pulisci_codice


class ErroreIngresso(Exception):
    pass


@dataclass
class Riga:
    numero: int
    codice: str
    descrizione: str
    quantita: int = 1
    condizione: str = ""  # nuovo / revisionato / funzionante / da_revisionare / '' (= dalla descrizione o predefinita)
    classe: str = ""  # P/M/G/X opzionale
    unita: str = ""  # pezzo / coppia / set / '' (= dalla descrizione o dal dizionario)
    revisione: Optional[float] = None  # costo revisione dell'unità per QUESTA riga; None = config, -1 = non calcolare
    avvisi: List[str] = field(default_factory=list)


_SINONIMI_COLONNE = {
    "codice": ("codice", "cod", "codice bmw", "part number", "teilenummer", "numero", "code"),
    "descrizione": ("descrizione", "desc", "descr", "pezzo", "articolo", "beschreibung"),
    "quantita": ("quantita", "qta", "qt", "quantità", "pezzi", "q", "menge", "n"),
    "condizione": ("condizione", "cond", "stato", "zustand"),
    "classe": ("classe", "ingombro", "dimensione", "misura"),
    "unita": ("unita", "unità", "unit", "einheit", "tipo vendita"),
    "revisione": ("revisione", "costo revisione", "costo_revisione", "revisione euro"),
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
        mappa = {"codice": 0, "descrizione": 1, "quantita": 2, "condizione": 3, "classe": 4, "unita": 5}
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
        c = stato_da_cella(cella(r, "condizione"))
        if c == "?":
            riga.avvisi.append("condizione '{}' non riconosciuta (usa nuovo, revisionato, funzionante o "
                               "da_revisionare)".format(cella(r, "condizione")))
            c = ""
        riga.condizione = "" if c == "usato" else c
        u = unita_da_cella(cella(r, "unita"))
        if u == "?":
            riga.avvisi.append("unità '{}' non riconosciuta (usa pezzo, coppia o set)".format(cella(r, "unita")))
            u = ""
        riga.unita = u
        rv = cella(r, "revisione")
        if rv:
            if normalizza(rv) in ("no", "n", "nessuna", "-", "non revisionare"):
                riga.revisione = -1.0
            else:
                try:
                    riga.revisione = numero(rv.replace("€", "").strip())
                    if riga.revisione < 0:
                        raise ValueError
                except ValueError:
                    riga.revisione = None
                    riga.avvisi.append("revisione '{}' non valida (scrivi i euro, oppure 'no'): uso config.ini"
                                       .format(rv))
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
    condizione: str  # stato, oppure 'usato' = stato non indicato
    mercato: str  # EBAY_DE, EBAY_IT o TUTTI
    note: str = ""
    unita: str = ""  # pezzo/coppia/set, '' = dalla descrizione o dal dizionario
    esito: str = "venduto"  # venduto / invenduto (inserzione finita senza vendita) / annuncio (prezzo chiesto)


def _mercato(v: str) -> str:
    n = normalizza(v)
    if n in ("ka", "kleinanzeigen", "kleinanzeigen.de", "ebay kleinanzeigen") or "kleinanzeigen" in n:
        return "KA"  # annunci tra privati in Germania: riferimento per COMPRARE, non per vendere
    if (n in ("de", "ebay_de", "ebay-de", "ebay.de", "germania", "deutschland") or n.endswith(" de")
            or n.endswith(".de") or "germania" in n):
        return "EBAY_DE"
    if n in ("it", "ebay_it", "ebay-it", "ebay.it", "italia", "subito") or n.endswith(" it") or n.endswith(".it"):
        return "EBAY_IT"
    # vuoto, "eBay", "entrambi", "tutti": vale per tutti e due i mercati
    return "TUTTI"


_COLONNE_VENDUTI = ("data", "codice", "descrizione", "prezzo", "spedizione", "condizione", "mercato", "note",
                    "unita", "esito")


def _esito(v: str) -> str:
    n = normalizza(v)
    if not n or n in ("venduto", "venduta", "v", "sold", "verkauft"):
        return "venduto"
    if n in ("invenduto", "invenduta", "non venduto", "non venduta", "i", "unsold", "nicht verkauft", "scaduto",
             "finito", "concluso senza vendita"):
        return "invenduto"
    if n in ("annuncio", "in vendita", "chiesto", "a", "angebot", "richiesta"):
        return "annuncio"
    return "?"


def leggi_venduti(percorso: str) -> Tuple[List[Venduto], List[str]]:
    """venduti.csv: data;codice;descrizione;prezzo;spedizione;condizione;mercato;note;unita;esito

    Prezzi di vendita REALI che hai visto (venduti eBay aperti a mano, tue vendite...).
    Le ultime colonne si possono omettere. condizione: nuovo / revisionato / funzionante /
    da_revisionare, oppure vuota o 'usato' se lo stato non lo sai. mercato vuoto = vale per DE e IT;
    KA = annuncio Kleinanzeigen (riferimento d'acquisto). esito: venduto (vuoto), invenduto, annuncio."""
    if not os.path.exists(percorso):
        return [], []
    testo = _leggi_testo(percorso)
    sep = _separatore(testo)
    out, avvisi = [], []
    pos = {c: i for i, c in enumerate(_COLONNE_VENDUTI)}
    for n, r in enumerate(csv.reader(io.StringIO(testo), delimiter=sep), 1):
        if not r or not any(c.strip() for c in r) or r[0].strip().startswith("#"):
            continue
        if normalizza(r[0]) == "data":  # intestazione: rispetta l'ordine delle colonne
            nomi = [normalizza(c).replace("à", "a") for c in r]
            pos = {c: nomi.index(c) for c in _COLONNE_VENDUTI if c in nomi}
            continue
        r = [c.strip() for c in r]

        def cella(campo):
            i = pos.get(campo)
            return r[i] if i is not None and i < len(r) else ""

        try:
            prezzo = numero(cella("prezzo"))
            if prezzo <= 0:
                raise ValueError
        except ValueError:
            avvisi.append("venduti.csv riga {}: prezzo '{}' non valido, saltata".format(n, cella("prezzo")))
            continue
        try:
            sped = numero(cella("spedizione")) if cella("spedizione") else 0.0
        except ValueError:
            sped = 0.0
        cod = pulisci_codice(cella("codice"))
        descr = cella("descrizione")
        if not cod and not descr:
            avvisi.append("venduti.csv riga {}: manca codice o descrizione, saltata".format(n))
            continue
        stato = stato_da_cella(cella("condizione")) or "usato"
        if stato == "?":
            avvisi.append("venduti.csv riga {}: condizione '{}' non riconosciuta, considerata {}".format(
                n, cella("condizione"), NOME_STATO["usato"]))
            stato = "usato"
        unita = unita_da_cella(cella("unita"))
        if unita == "?":
            avvisi.append("venduti.csv riga {}: unità '{}' non riconosciuta, la ricavo dalla descrizione".format(
                n, cella("unita")))
            unita = ""
        esito = _esito(cella("esito"))
        if esito == "?":
            avvisi.append("venduti.csv riga {}: esito '{}' non riconosciuto (venduto, invenduto o annuncio), "
                          "saltata".format(n, cella("esito")))
            continue
        mercato = _mercato(cella("mercato"))
        if mercato == "KA":
            esito = "annuncio"  # su Kleinanzeigen non si vede il prezzo finale: è sempre un prezzo chiesto
        out.append(Venduto(cella("data"), cod, descr, prezzo, sped, stato, mercato, cella("note"), unita, esito))
    return out, avvisi
