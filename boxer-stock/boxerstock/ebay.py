"""Client per la Browse API ufficiale di eBay (item_summary/search).

Solo libreria standard (urllib). Gestisce:
- token applicativo (client_credentials), rinnovato da solo quando scade o se eBay risponde 401;
- errori di rete e 5xx con tentativi e attese crescenti;
- 429 (troppe chiamate) rispettando Retry-After;
- limite giornaliero di chiamate contato nello storico;
- cache delle risposte per qualche ora (rilanciare lo stesso lotto non consuma chiamate).
"""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional, Tuple

from . import VERSIONE

HOST = {"produzione": "https://api.ebay.com", "sandbox": "https://api.sandbox.ebay.com"}
SCOPE = "https://api.ebay.com/oauth/api_scope"


class ErroreEbay(Exception):
    """Errore che riguarda una sola ricerca: si passa alla riga successiva."""


class ErroreChiavi(ErroreEbay):
    """Chiavi sbagliate o non autorizzate: inutile continuare."""


class ErroreRete(ErroreEbay):
    """Internet non raggiungibile dopo vari tentativi."""


class ErroreLimite(ErroreEbay):
    """Raggiunto il limite di chiamate giornaliere."""


@dataclass
class Annuncio:
    item_id: str
    titolo: str
    prezzo: float
    spedizione: Optional[float]
    condizione_id: Optional[int]
    condizione_testo: str
    paese: str
    venditore: str
    url: str
    mercato: str
    opzioni: Tuple[str, ...] = ()


def da_item_summary(it: dict, mercato: str) -> Optional[Annuncio]:
    """Converte un itemSummary della Browse API. None se non è in EUR o non ha prezzo."""
    prezzo = it.get("price") or {}
    if prezzo.get("currency") != "EUR":
        return None
    try:
        p = float(prezzo.get("value"))
    except (TypeError, ValueError):
        return None
    sped = None
    for opz in it.get("shippingOptions") or []:
        costo = opz.get("shippingCost") or {}
        if costo.get("currency") == "EUR" and costo.get("value") is not None:
            try:
                v = float(costo["value"])
            except (TypeError, ValueError):
                continue
            sped = v if sped is None else min(sped, v)
    cid = it.get("conditionId")
    try:
        cid = int(cid) if cid is not None else None
    except (TypeError, ValueError):
        cid = None
    return Annuncio(
        item_id=str(it.get("itemId") or it.get("legacyItemId") or ""),
        titolo=it.get("title") or "",
        prezzo=p,
        spedizione=sped,
        condizione_id=cid,
        condizione_testo=it.get("condition") or "",
        paese=((it.get("itemLocation") or {}).get("country") or ""),
        venditore=((it.get("seller") or {}).get("username") or ""),
        url=it.get("itemWebUrl") or "",
        mercato=mercato,
        opzioni=tuple(it.get("buyingOptions") or ()),
    )


def riduci_per_cache(it: dict) -> dict:
    """Tiene solo i campi che servono (meno spazio, meno dati conservati, nessun dato personale)."""
    campi = ("itemId", "legacyItemId", "title", "price", "shippingOptions", "conditionId", "condition",
             "itemLocation", "seller", "itemWebUrl", "buyingOptions")
    out = {k: it[k] for k in campi if k in it}
    if "shippingOptions" in out:
        out["shippingOptions"] = [{"shippingCost": o.get("shippingCost")} for o in out["shippingOptions"]]
    if "seller" in out:
        # il nome del venditore non viene salvato: basta un'impronta per riconoscere i doppioni
        nome = ((it["seller"] or {}).get("username") or "").lower()
        out["seller"] = {"username": "v-" + hashlib.sha256(nome.encode("utf-8")).hexdigest()[:12] if nome else ""}
    if "itemLocation" in out:
        out["itemLocation"] = {"country": (it["itemLocation"] or {}).get("country")}
    return out


# tipo della funzione HTTP: (metodo, url, intestazioni, corpo, timeout) -> (stato, intestazioni, corpo)
Http = Callable[[str, str, dict, Optional[bytes], float], Tuple[int, dict, bytes]]


def http_urllib(metodo: str, url: str, intestazioni: dict, corpo: Optional[bytes],
                timeout: float) -> Tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=corpo, headers=intestazioni, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        try:
            dati = e.read()
        except Exception:
            dati = b""
        return e.code, dict(e.headers or {}), dati


def _messaggio_errore(corpo: bytes) -> str:
    try:
        j = json.loads(corpo.decode("utf-8", "replace"))
        if "errors" in j and j["errors"]:
            e = j["errors"][0]
            return "{} {}".format(e.get("errorId", ""), e.get("message") or e.get("longMessage") or "").strip()
        if "error_description" in j:
            return j["error_description"]
    except Exception:
        pass
    return corpo[:200].decode("utf-8", "replace")


class ClientEbay:
    def __init__(self, client_id: str, client_secret: str, cfg, storico=None, http: Http = None,
                 dormi: Optional[Callable[[float], None]] = None, orologio: Callable[[], float] = time.time,
                 adesso: Callable[[], datetime] = datetime.now):
        self.client_id = client_id
        self.client_secret = client_secret
        self.cfg = cfg
        self.storico = storico
        self.http = http or http_urllib
        self.dormi = dormi or (lambda secondi: time.sleep(secondi))
        self.orologio = orologio
        self.adesso = adesso
        self.base = HOST[cfg.s("api", "ambiente")]
        self.timeout = cfg.f("api", "timeout_secondi")
        self.tentativi = max(1, cfg.i("api", "tentativi"))
        self.pausa = cfg.f("api", "pausa_tra_chiamate")
        self.limite_giorno = cfg.i("api", "limite_chiamate_giorno")
        self._token: Optional[str] = None
        self._scadenza = 0.0
        self.chiamate_fatte = 0
        self.da_cache = 0

    # ------------------------------------------------------------ token
    def _nuovo_token(self) -> None:
        cred = base64.b64encode("{}:{}".format(self.client_id, self.client_secret).encode()).decode()
        corpo = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": SCOPE}).encode()
        intest = {"Authorization": "Basic " + cred, "Content-Type": "application/x-www-form-urlencoded"}
        stato, _, dati = self._con_tentativi("POST", self.base + "/identity/v1/oauth2/token", intest, corpo)
        if stato in (400, 401, 403):
            raise ErroreChiavi("eBay rifiuta le chiavi ({}): {}. Controlla client_id e client_secret "
                               "(devono essere quelle di PRODUZIONE, non Sandbox)".format(stato, _messaggio_errore(dati)))
        if stato != 200:
            raise ErroreEbay("eBay non ha dato il token (errore {}): {}".format(stato, _messaggio_errore(dati)))
        j = json.loads(dati.decode("utf-8"))
        self._token = j["access_token"]
        # rinnovo con 5 minuti di margine (di solito il token vale 2 ore)
        self._scadenza = self.orologio() + float(j.get("expires_in", 7200)) - 300

    def token(self) -> str:
        if not self._token or self.orologio() >= self._scadenza:
            self._nuovo_token()
        return self._token

    def verifica(self) -> str:
        self._token = None
        self.token()
        return "Chiavi valide: token ottenuto."

    # ------------------------------------------------------------ HTTP con tentativi
    def _con_tentativi(self, metodo, url, intest, corpo=None) -> Tuple[int, dict, bytes]:
        attesa = 2.0
        ultimo = None
        for n in range(self.tentativi):
            try:
                stato, h, dati = self.http(metodo, url, intest, corpo, self.timeout)
            except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
                ultimo = e
                if n < self.tentativi - 1:
                    self.dormi(attesa)
                    attesa *= 2
                continue
            if stato == 429 or 500 <= stato < 600:
                if n < self.tentativi - 1:
                    ra = (h or {}).get("Retry-After") or (h or {}).get("retry-after")
                    try:
                        pausa = min(float(ra), 120.0) if ra else attesa
                    except ValueError:
                        pausa = attesa
                    self.dormi(pausa)
                    attesa *= 2
                    continue
            return stato, h, dati
        raise ErroreRete("eBay non raggiungibile ({}). Controlla la connessione internet.".format(ultimo))

    # ------------------------------------------------------------ GET con token e conteggio
    def _get(self, url: str, mercato: str, lingua: str, paese: str, cap: str,
             adesso: datetime) -> Tuple[int, bytes]:
        """GET verso la Browse API: rinnova il token se scaduto, conta la chiamata."""
        contesto = urllib.parse.quote("country={},zip={}".format(paese, cap), safe="")
        stato, dati = 0, b""
        for giro in (1, 2):
            intest = {
                "Authorization": "Bearer " + self.token(),
                "X-EBAY-C-MARKETPLACE-ID": mercato,
                # i costi di spedizione vengono calcolati per un acquirente in quel paese
                "X-EBAY-C-ENDUSERCTX": "contextualLocation=" + contesto,
                "Accept-Language": lingua,
                "User-Agent": "boxer-stock/" + VERSIONE,
            }
            if self.pausa > 0 and self.chiamate_fatte:
                self.dormi(self.pausa)
            stato, _, dati = self._con_tentativi("GET", url, intest)
            self.chiamate_fatte += 1
            if self.storico is not None:
                self.storico.conta_chiamata(adesso)
            if stato == 401 and giro == 1:
                self._token = None  # token scaduto o revocato: se ne chiede uno nuovo e si riprova
                continue
            break
        return stato, dati

    def _controlla_limite(self, adesso: datetime) -> None:
        if self.storico is not None and self.storico.chiamate_oggi(adesso) >= self.limite_giorno:
            raise ErroreLimite("raggiunto il limite di {} chiamate per oggi (config.ini [api] limite_chiamate_giorno)"
                               .format(self.limite_giorno))

    @staticmethod
    def _errori_comuni(stato: int, dati: bytes) -> None:
        if stato == 401 or stato == 403:
            raise ErroreChiavi("accesso negato da eBay ({}): {}".format(stato, _messaggio_errore(dati)))
        if stato == 429:
            raise ErroreLimite("eBay dice che sono state fatte troppe chiamate (429). Riprova più tardi.")

    def cerca_nuovi(self, query: str, mercato: str, lingua: str, paese: str, cap: str,
                    filtro: str = "", ordina: str = "newlyListed", limite: int = 200,
                    inizio: int = 0) -> Tuple[List[dict], int]:
        """Ricerca per la sorveglianza: senza cache, con filtro e ordinamento. Restituisce gli
        itemSummary grezzi (completi: servono date, offerte e prezzo corrente) e il totale."""
        adesso = self.adesso()
        self._controlla_limite(adesso)
        params = {"q": query, "limit": str(max(1, min(200, limite))), "offset": str(max(0, inizio))}
        if ordina:
            params["sort"] = ordina
        if filtro:
            params["filter"] = filtro
        url = self.base + "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(params)
        stato, dati = self._get(url, mercato, lingua, paese, cap, adesso)
        self._errori_comuni(stato, dati)
        if stato != 200:
            raise ErroreEbay("ricerca '{}' su {} fallita (errore {}): {}".format(
                query, mercato, stato, _messaggio_errore(dati)))
        try:
            j = json.loads(dati.decode("utf-8"))
        except ValueError:
            raise ErroreEbay("risposta di eBay non leggibile per '{}'".format(query))
        items = j.get("itemSummaries") or []
        return items, int(j.get("total") or len(items))

    def dettaglio(self, item_id: str, mercato: str, lingua: str, paese: str, cap: str) -> Optional[dict]:
        """getItem: stato attuale di un annuncio. None se eBay non lo trova più (rimosso o concluso)."""
        adesso = self.adesso()
        self._controlla_limite(adesso)
        url = self.base + "/buy/browse/v1/item/" + urllib.parse.quote(item_id, safe="")
        stato, dati = self._get(url, mercato, lingua, paese, cap, adesso)
        self._errori_comuni(stato, dati)
        if stato in (404, 410):
            return None
        if stato != 200:
            raise ErroreEbay("controllo annuncio {} fallito (errore {}): {}".format(
                item_id, stato, _messaggio_errore(dati)))
        try:
            return json.loads(dati.decode("utf-8"))
        except ValueError:
            raise ErroreEbay("risposta di eBay non leggibile per l'annuncio {}".format(item_id))

    # ------------------------------------------------------------ ricerca
    def cerca(self, query: str, mercato: str, usa_cache: bool = True) -> Tuple[List[dict], int]:
        """Restituisce (item_summaries grezzi, totale annunci dichiarato da eBay)."""
        adesso = self.adesso()
        ore = self.cfg.f("api", "cache_ore")
        if self.storico is not None and usa_cache:
            c = self.storico.cache_leggi(query, mercato, adesso, ore)
            if c is not None:
                self.da_cache += 1
                return c["items"], c["total"]
        self._controlla_limite(adesso)
        paese = "DE" if mercato == "EBAY_DE" else "IT"
        cap = self.cfg.s("api", "cap_de" if paese == "DE" else "cap_it")
        params = {"q": query, "limit": str(max(1, min(200, self.cfg.i("api", "limite_annunci"))))}
        url = self.base + "/buy/browse/v1/item_summary/search?" + urllib.parse.urlencode(params)
        stato, dati = self._get(url, mercato, "de-DE" if paese == "DE" else "it-IT", paese, cap, adesso)
        self._errori_comuni(stato, dati)
        if stato != 200:
            raise ErroreEbay("ricerca '{}' su {} fallita (errore {}): {}".format(
                query, mercato, stato, _messaggio_errore(dati)))
        try:
            j = json.loads(dati.decode("utf-8"))
        except ValueError:
            raise ErroreEbay("risposta di eBay non leggibile per '{}'".format(query))
        items = [riduci_per_cache(it) for it in (j.get("itemSummaries") or [])]
        totale = int(j.get("total") or len(items))
        if self.storico is not None:
            self.storico.cache_scrivi(query, mercato, adesso, {"items": items, "total": totale})
        return items, totale
