"""Lettura di config.ini con valori predefiniti e messaggi d'errore chiari."""

from __future__ import annotations

import configparser
import os
from typing import Dict, Optional, Tuple

from .testo import numero

PREDEFINITI: Dict[str, Dict[str, str]] = {
    "vendita": {
        "profilo": "professionale",
        "regime_iva": "margine",
        "iva_pct": "22",
        "iva_su_commissioni_pct": "0",
        "condizione_predefinita": "funzionante",
        "fattore_prezzo_venduto": "0.85",
        "fattore_prezzo_spariti": "0.95",
        "quota_vendita": "0.85",
        "min_conclusi": "5",
        "quota_vendita_massima": "0.95",
        "pezzi_pieno_valore": "2",
        "riduzione_pezzi_oltre": "0.6",
        "roi_obiettivo_pct": "30",
        "offerta_apertura_pct": "70",
        "minuti_per_pezzo": "20",
        "costo_orario": "25",
        "resi_pct": "3",
        "soglia_inserzione_singola": "8",
    },
    "commissioni_de": {
        "pct": "12", "soglia": "990", "pct_oltre": "3",
        "fisso_ordine": "0.35", "fisso_ordine_sopra_10": "0.45", "adeguamento_pct": "0",
    },
    "commissioni_it": {
        "pct": "12", "soglia": "0", "pct_oltre": "12",
        "fisso_ordine": "0.35", "fisso_ordine_sopra_10": "0.35", "adeguamento_pct": "0.35",
    },
    "spedizione_it": {"P": "7", "M": "10", "G": "15", "X": "35"},
    "spedizione_de": {"P": "13", "M": "18", "G": "28", "X": "60"},
    "imballo": {"P": "0.5", "M": "1.5", "G": "3", "X": "10"},
    "lotto": {"costi_fissi": "0"},
    "api": {
        "ambiente": "produzione",
        "cap_de": "80331",
        "cap_it": "20121",
        "limite_annunci": "200",
        "limite_chiamate_giorno": "4500",
        "cache_ore": "12",
        "timeout_secondi": "25",
        "tentativi": "4",
        "pausa_tra_chiamate": "0.3",
    },
    "storico": {"giorni_spariti": "120", "giorni_venduti": "120"},
    # valore di ogni stato rispetto al "funzionante", usato solo quando per quello stato
    # mancano dati e si deve stimarlo dagli altri stati
    "stati": {
        "nuovo": "1.8", "revisionato": "1.35", "funzionante": "1", "da_revisionare": "0.55",
        # venduti senza stato indicato: se sono almeno min_venduti_quantili, il da revisionare
        # vale il quantile basso, il funzionante la mediana, il revisionato il quantile alto
        "quantile_da_revisionare": "25", "quantile_revisionato": "75", "min_venduti_quantili": "5",
    },
    "revisione": {"attiva": "no", "tariffa_oraria": "35"},
}

# costo della revisione per UN pezzo: "ricambi_euro ore" (per una coppia si raddoppia)
REVISIONE_PREDEFINITA: Dict[str, str] = {
    "carburatore": "25 1.5",
    "cilindro": "30 1.5",
    "testata": "80 4",
    "pinza freno": "25 1",
    "pompa freno": "25 1",
    "motorino avviamento": "25 1.5",
    "alternatore": "30 1.5",
    "ammortizzatore": "60 1.5",
    "forcella": "50 3",
    "cambio": "120 6",
    "coppia conica": "100 5",
}

TESTUALI = {("api", "ambiente"), ("api", "cap_de"), ("api", "cap_it"), ("vendita", "profilo"),
             ("vendita", "regime_iva"), ("vendita", "condizione_predefinita"), ("revisione", "attiva")}
PROFILI = ("professionale", "privato")
REGIMI = ("margine", "ordinario", "forfettario", "nessuno")
CONDIZIONI = ("nuovo", "revisionato", "funzionante", "da_revisionare")
CLASSI = ("P", "M", "G", "X")
NOME_CLASSE = {"P": "piccolo", "M": "medio", "G": "grande", "X": "ingombrante"}


class ErroreConfig(Exception):
    pass


class Config:
    def __init__(self, percorso: Optional[str] = None):
        self.percorso = percorso
        self.cp = configparser.ConfigParser(inline_comment_prefixes=(";", "#"))
        self.cp.optionxform = str  # rispetta maiuscole (P, M, G, X)
        self.cp.read_dict(PREDEFINITI)
        self.cp.read_dict({"revisione_pezzi": REVISIONE_PREDEFINITA})
        if percorso and os.path.exists(percorso):
            try:
                with open(percorso, encoding="utf-8-sig") as fh:
                    self.cp.read_file(fh)
            except UnicodeDecodeError:
                with open(percorso, encoding="cp1252") as fh:
                    self.cp.read_file(fh)
            except configparser.Error as e:
                raise ErroreConfig("config.ini non leggibile: {}".format(e))
        self.valida()

    # ------------------------------------------------------------ accesso
    def s(self, sez: str, chiave: str) -> str:
        return self.cp.get(sez, chiave, fallback=PREDEFINITI.get(sez, {}).get(chiave, "")).strip()

    def f(self, sez: str, chiave: str) -> float:
        v = self.s(sez, chiave)
        try:
            return numero(v)
        except ValueError:
            raise ErroreConfig("config.ini: in [{}] il valore di '{}' deve essere un numero (trovato '{}')"
                               .format(sez, chiave, v))

    def i(self, sez: str, chiave: str) -> int:
        return int(round(self.f(sez, chiave)))

    def imposta(self, sez: str, chiave: str, valore) -> None:
        if not self.cp.has_section(sez):
            self.cp.add_section(sez)
        self.cp.set(sez, chiave, str(valore))

    # ------------------------------------------------------------ comodità
    @property
    def profilo(self) -> str:
        return self.s("vendita", "profilo").lower()

    @property
    def regime_iva(self) -> str:
        if self.profilo == "privato":
            return "nessuno"
        return self.s("vendita", "regime_iva").lower()

    def spedizione(self, mercato: str, classe: str) -> float:
        sez = "spedizione_de" if mercato == "EBAY_DE" else "spedizione_it"
        return self.f(sez, classe)

    def imballo(self, classe: str) -> float:
        return self.f("imballo", classe)

    @property
    def condizione_predefinita(self) -> str:
        c = self.s("vendita", "condizione_predefinita").lower()
        return "funzionante" if c == "usato" else c

    def revisione(self, voce: str) -> Optional[Tuple[float, float]]:
        """(ricambi €, ore) per revisionare UN pezzo di quel tipo, None se non è revisionabile."""
        if not voce or not self.cp.has_option("revisione_pezzi", voce):
            return None
        v = self.cp.get("revisione_pezzi", voce).replace(";", " ").split()
        if not v:
            return None
        try:
            ricambi = numero(v[0])
            ore = numero(v[1]) if len(v) > 1 else 0.0
        except ValueError:
            raise ErroreConfig("config.ini: in [revisione_pezzi] '{}' deve essere 'ricambi_euro ore' "
                               "(es. 45 2,5), trovato '{}'".format(voce, " ".join(v)))
        return ricambi, ore

    def costo_revisione(self, voce: str) -> Optional[Tuple[float, float, float]]:
        """(ricambi, ore, costo totale) per UN pezzo, alla tariffa oraria di [revisione]."""
        r = self.revisione(voce)
        if r is None:
            return None
        return r[0], r[1], r[0] + r[1] * self.f("revisione", "tariffa_oraria")

    # ------------------------------------------------------------ verifica
    def valida(self) -> None:
        if self.profilo not in PROFILI:
            raise ErroreConfig("config.ini: [vendita] profilo deve essere 'professionale' o 'privato'")
        if self.s("vendita", "regime_iva").lower() not in REGIMI:
            raise ErroreConfig("config.ini: [vendita] regime_iva deve essere uno tra: " + ", ".join(REGIMI))
        if self.condizione_predefinita not in CONDIZIONI:
            raise ErroreConfig("config.ini: [vendita] condizione_predefinita deve essere uno tra: "
                               + ", ".join(CONDIZIONI))
        for sez, chiavi in PREDEFINITI.items():
            for k, v in chiavi.items():
                if (sez, k) in TESTUALI:
                    continue
                self.f(sez, k)  # solleva ErroreConfig se non è un numero
        for k in ("fattore_prezzo_venduto", "quota_vendita", "riduzione_pezzi_oltre"):
            v = self.f("vendita", k)
            if not 0 < v <= 1.5:
                raise ErroreConfig("config.ini: [vendita] {} = {} non ha senso (di solito tra 0,5 e 1)".format(k, v))
        for k in self.cp.options("revisione_pezzi"):
            self.revisione(k)
        for k in ("quantile_da_revisionare", "quantile_revisionato"):
            if not 1 <= self.f("stati", k) <= 99:
                raise ErroreConfig("config.ini: [stati] {} deve essere tra 1 e 99".format(k))
        for k in CONDIZIONI:
            if self.f("stati", k) <= 0:
                raise ErroreConfig("config.ini: [stati] {} deve essere maggiore di zero".format(k))
        if self.s("api", "ambiente") not in ("produzione", "sandbox"):
            raise ErroreConfig("config.ini: [api] ambiente deve essere 'produzione' o 'sandbox'")


def leggi_chiavi(percorso_file: str) -> Tuple[str, str, str]:
    """Chiavi eBay da variabili d'ambiente o da ebay_chiavi.txt.

    Restituisce (client_id, client_secret, origine). Valori vuoti se mancano.
    Il file può contenere 'client_id=...' e 'client_secret=...' oppure due righe."""
    cid = os.environ.get("EBAY_CLIENT_ID", "").strip()
    sec = os.environ.get("EBAY_CLIENT_SECRET", "").strip()
    if cid and sec:
        return cid, sec, "variabili d'ambiente"
    if not os.path.exists(percorso_file):
        return "", "", ""
    valori = {}
    righe = []
    with open(percorso_file, encoding="utf-8-sig") as fh:
        for r in fh:
            r = r.strip()
            if not r or r.startswith("#"):
                continue
            if "=" in r or ":" in r:
                sep = "=" if "=" in r else ":"
                k, v = r.split(sep, 1)
                valori[k.strip().lower().replace(" ", "_").replace("-", "_")] = v.strip().strip('"').strip("'")
            else:
                righe.append(r)
    cid = valori.get("client_id") or valori.get("app_id") or valori.get("appid") or (righe[0] if righe else "")
    sec = (valori.get("client_secret") or valori.get("cert_id") or valori.get("certid")
           or (righe[1] if len(righe) > 1 else ""))
    return cid.strip(), sec.strip(), os.path.basename(percorso_file)
