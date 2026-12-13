"""Storico dei prezzi in SQLite.

Cosa si salva (il minimo indispensabile):
- osservazioni: per ogni pezzo, mercato e condizione, numero di annunci e mediana del giorno;
- annunci_visti: id annuncio, prezzo, spedizione, condizione, paese, prima/ultima volta visto.
  Niente titoli, foto o venditori. Serve a capire quali annunci SPARISCONO tra un controllo e
  l'altro: sono (quasi sempre) venduti, e il loro prezzo è il dato più vicino al venduto reale;
- vendite: venduti, invenduti e annunci Kleinanzeigen che registri tu in venduti.csv;
- cache: risposte API recenti (con titoli), cancellate dopo 'cache_ore' ore;
- chiamate: contatore giornaliero delle chiamate API, per non sforare il limite.
"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta
from typing import List, Optional, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS esecuzioni (
    id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL, file TEXT, demo INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS osservazioni (
    id INTEGER PRIMARY KEY AUTOINCREMENT, esecuzione INTEGER, data TEXT NOT NULL,
    chiave TEXT NOT NULL, mercato TEXT NOT NULL, condizione TEXT NOT NULL,
    n INTEGER, minimo REAL, mediana REAL, massimo REAL
);
CREATE INDEX IF NOT EXISTS ix_oss ON osservazioni(chiave, mercato, condizione, data);
CREATE TABLE IF NOT EXISTS annunci_visti (
    item_id TEXT NOT NULL, mercato TEXT NOT NULL, chiave TEXT NOT NULL,
    prezzo REAL, spedizione REAL, totale REAL, condizione TEXT, paese TEXT,
    primo_visto TEXT, ultimo_visto TEXT, stato TEXT DEFAULT 'attivo', data_sparito TEXT,
    PRIMARY KEY (item_id, mercato, chiave)
);
CREATE TABLE IF NOT EXISTS vendite (
    id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT, chiave TEXT NOT NULL, descrizione TEXT,
    mercato TEXT, stato TEXT, unita TEXT, prezzo REAL, spedizione REAL, note TEXT,
    UNIQUE (data, chiave, descrizione, mercato, stato, unita, prezzo, spedizione, note)
);
CREATE TABLE IF NOT EXISTS cache (
    query TEXT NOT NULL, mercato TEXT NOT NULL, data TEXT NOT NULL, json TEXT NOT NULL,
    PRIMARY KEY (query, mercato)
);
CREATE TABLE IF NOT EXISTS chiamate (giorno TEXT PRIMARY KEY, n INTEGER NOT NULL);
"""

FMT = "%Y-%m-%d %H:%M:%S"


def _d(dt: datetime) -> str:
    return dt.strftime(FMT)


def _p(s: str) -> datetime:
    return datetime.strptime(s[:19], FMT)


class Storico:
    def __init__(self, percorso: str):
        self.percorso = percorso
        cartella = os.path.dirname(os.path.abspath(percorso))
        os.makedirs(cartella, exist_ok=True)
        self.db = sqlite3.connect(percorso)
        self.db.executescript(SCHEMA)
        try:  # storici della 2.1: aggiunge la colonna esito (venduto / invenduto / annuncio)
            self.db.execute("ALTER TABLE vendite ADD COLUMN esito TEXT DEFAULT 'venduto'")
        except sqlite3.OperationalError:
            pass
        self.db.commit()

    def chiudi(self):
        self.db.commit()
        self.db.close()

    # ------------------------------------------------------------ esecuzioni
    def nuova_esecuzione(self, adesso: datetime, file: str, demo: bool) -> int:
        c = self.db.execute("INSERT INTO esecuzioni(data, file, demo) VALUES (?,?,?)", (_d(adesso), file, int(demo)))
        self.db.commit()
        return c.lastrowid

    # ------------------------------------------------------------ osservazioni
    def salva_osservazione(self, es: int, adesso: datetime, chiave: str, mercato: str, cond: str,
                           n: int, minimo, mediana, massimo) -> None:
        self.db.execute(
            "INSERT INTO osservazioni(esecuzione,data,chiave,mercato,condizione,n,minimo,mediana,massimo)"
            " VALUES (?,?,?,?,?,?,?,?,?)", (es, _d(adesso), chiave, mercato, cond, n, minimo, mediana, massimo))

    def osservazione_precedente(self, chiave: str, mercato: str, cond: str,
                                prima_di: datetime) -> Optional[Tuple[str, float, int]]:
        """Ultima osservazione con dati, di almeno un giorno prima (data, mediana, n)."""
        r = self.db.execute(
            "SELECT data, mediana, n FROM osservazioni WHERE chiave=? AND mercato=? AND condizione=?"
            " AND data < ? AND mediana IS NOT NULL ORDER BY data DESC LIMIT 1",
            (chiave, mercato, cond, _d(prima_di - timedelta(hours=20)))).fetchone()
        return (r[0], r[1], r[2]) if r else None

    def serie(self, chiave: str) -> List[tuple]:
        return self.db.execute(
            "SELECT data, mercato, condizione, n, minimo, mediana, massimo FROM osservazioni"
            " WHERE chiave=? ORDER BY data", (chiave,)).fetchall()

    def chiavi_simili(self, testo: str) -> List[str]:
        return [r[0] for r in self.db.execute(
            "SELECT DISTINCT chiave FROM osservazioni WHERE chiave LIKE ? ORDER BY chiave", ("%" + testo + "%",))]

    # ------------------------------------------------------------ annunci visti / spariti
    def aggiorna_annunci(self, chiave: str, mercato: str, annunci: List[dict], adesso: datetime,
                         completo: bool) -> int:
        """Registra gli annunci trovati oggi; segna come spariti quelli che c'erano e ora non ci sono.

        annunci: dict con item_id, prezzo, spedizione, totale, condizione, paese.
        completo=False (risultati troncati o ricerca fallita): non si segna niente come sparito.
        Restituisce quanti annunci sono spariti in questo giro."""
        ora = _d(adesso)
        ids = {a["item_id"] for a in annunci}
        spariti = 0
        if completo:
            attivi = self.db.execute(
                "SELECT item_id FROM annunci_visti WHERE chiave=? AND mercato=? AND stato='attivo'",
                (chiave, mercato)).fetchall()
            for (iid,) in attivi:
                if iid not in ids:
                    self.db.execute(
                        "UPDATE annunci_visti SET stato='sparito', data_sparito=? WHERE item_id=? AND mercato=? AND chiave=?",
                        (ora, iid, mercato, chiave))
                    spariti += 1
        for a in annunci:
            self.db.execute(
                "INSERT INTO annunci_visti(item_id,mercato,chiave,prezzo,spedizione,totale,condizione,paese,"
                "primo_visto,ultimo_visto,stato) VALUES (?,?,?,?,?,?,?,?,?,?,'attivo')"
                " ON CONFLICT(item_id,mercato,chiave) DO UPDATE SET prezzo=excluded.prezzo,"
                " spedizione=excluded.spedizione, totale=excluded.totale, condizione=excluded.condizione,"
                " ultimo_visto=excluded.ultimo_visto, stato='attivo', data_sparito=NULL",
                (a["item_id"], mercato, chiave, a["prezzo"], a["spedizione"], a["totale"], a["condizione"],
                 a.get("paese", ""), ora, ora))
        return spariti

    def spariti(self, chiave: str, mercato: str, cond: str, adesso: datetime, giorni: int) -> List[float]:
        """Totali (prezzo+spedizione) degli annunci spariti negli ultimi 'giorni'."""
        return [r[0] for r in self.db.execute(
            "SELECT totale FROM annunci_visti WHERE chiave=? AND mercato=? AND condizione=? AND stato='sparito'"
            " AND data_sparito >= ?", (chiave, mercato, cond, _d(adesso - timedelta(days=giorni))))]

    # ------------------------------------------------------------ venduti registrati a mano
    def importa_venduti(self, venduti, chiave_da) -> int:
        """chiave_da(venduto) -> chiave ('c:codice' oppure 'v:tipo di pezzo')."""
        nuovi = 0
        for v in venduti:
            try:
                c = self.db.execute(
                    "INSERT OR IGNORE INTO vendite(data,chiave,descrizione,mercato,stato,unita,prezzo,spedizione,"
                    "note,esito) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (v.data, chiave_da(v), v.descrizione, v.mercato, v.condizione, v.unita, v.prezzo,
                     v.spedizione, v.note, getattr(v, "esito", "venduto")))
                nuovi += c.rowcount
            except sqlite3.Error:
                continue
        self.db.commit()
        return nuovi

    def manuali(self, chiave: str, mercato: str, adesso: datetime, giorni: int,
                esito: Optional[str] = None) -> List[tuple]:
        """(descrizione, unita, stato, totale) registrati in venduti.csv per quella chiave e mercato.
        mercato 'EBAY_DE'/'EBAY_IT' comprende anche le righe 'TUTTI'; 'KA' = annunci Kleinanzeigen.
        esito: 'venduto', 'invenduto', 'annuncio' oppure None (tutti). Senza data valgono sempre."""
        sql = ("SELECT data, descrizione, unita, stato, prezzo, spedizione, COALESCE(esito,'venduto') FROM vendite"
               " WHERE chiave=? AND (mercato=? OR (mercato='TUTTI' AND ? <> 'KA'))")
        righe = self.db.execute(sql, (chiave, mercato, mercato)).fetchall()
        limite = adesso - timedelta(days=giorni)
        out = []
        for data, descr, unita, stato, prezzo, sped, es in righe:
            if esito and es != esito:
                continue
            dt = _data_flessibile(data)
            if dt is None or dt >= limite:
                out.append((descr, unita, stato, prezzo + (sped or 0)))
        return out

    def vendite(self, chiave: str, mercato: str, adesso: datetime, giorni: int) -> List[tuple]:
        """Solo i VENDUTI: (descrizione, unita, stato, totale)."""
        return self.manuali(chiave, mercato, adesso, giorni, "venduto")

    # ------------------------------------------------------------ cache
    def pulisci_cache(self, adesso: datetime, ore: float) -> None:
        self.db.execute("DELETE FROM cache WHERE data < ?", (_d(adesso - timedelta(hours=ore)),))
        self.db.commit()

    def cache_leggi(self, query: str, mercato: str, adesso: datetime, ore: float):
        if ore <= 0:
            return None
        r = self.db.execute("SELECT data, json FROM cache WHERE query=? AND mercato=?", (query, mercato)).fetchone()
        if not r or _p(r[0]) < adesso - timedelta(hours=ore):
            return None
        return json.loads(r[1])

    def cache_scrivi(self, query: str, mercato: str, adesso: datetime, dati) -> None:
        self.db.execute("INSERT OR REPLACE INTO cache(query, mercato, data, json) VALUES (?,?,?,?)",
                        (query, mercato, _d(adesso), json.dumps(dati)))
        self.db.commit()

    # ------------------------------------------------------------ chiamate API
    def chiamate_oggi(self, adesso: datetime) -> int:
        r = self.db.execute("SELECT n FROM chiamate WHERE giorno=?", (adesso.strftime("%Y-%m-%d"),)).fetchone()
        return r[0] if r else 0

    def conta_chiamata(self, adesso: datetime) -> int:
        g = adesso.strftime("%Y-%m-%d")
        self.db.execute("INSERT INTO chiamate(giorno, n) VALUES (?,1) ON CONFLICT(giorno) DO UPDATE SET n=n+1", (g,))
        self.db.commit()
        return self.chiamate_oggi(adesso)

    def salva(self):
        self.db.commit()


def _data_flessibile(s: str) -> Optional[datetime]:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None
