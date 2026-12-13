"""Finto server eBay per provare la sorveglianza (--sorveglia --demo): annunci inventati su vari
siti europei, in euro, sterline, franchi e zloty, con gli scarti tipici (K100, R1100, USA, viti),
doppioni tra siti, lotti, aste, e annunci di "una settimana fa" che nel frattempo sono stati
venduti, sono rimasti invenduti o sono spariti."""

from __future__ import annotations

import json
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import List

# (id, giro, mercato, titolo, prezzo, valuta, spedizione, paese, asta, offerte, fine in ore da "adesso")
ANNUNCI = [
    # giro 0: una settimana fa
    (101, 0, "EBAY_DE", "BMW R80 Bing Vergaser Paar 64/32", 1.0, "EUR", 14.9, "DE", True, 0, -30),
    (102, 0, "EBAY_DE", "BMW R75/5 Zylinder Paar 11121254410", 350.0, "EUR", 18.0, "DE", False, 0, 22 * 24),
    (103, 0, "EBAY_IT", "Coppia carburatori Bing BMW R65 64/32 revisionati", 420.0, "EUR", 15.0, "IT", False, 0, -2),
    (104, 0, "EBAY_DE", "BMW R90S Hauptbremszylinder unter Tank", 45.0, "EUR", 7.5, "DE", True, 3, 20),
    # giro 1: oggi
    (201, 1, "EBAY_DE", "Bing Vergaser Paar 64/32 BMW R80 für Bastler", 95.0, "EUR", 16.9, "DE", False, 0, 30 * 24),
    (202, 1, "EBAY_AT", "BMW R100 RS Tank original Boxer", 280.0, "EUR", 35.0, "AT", False, 0, 30 * 24),
    (203, 1, "EBAY_CH", "BMW R100GS Paralever Kardan Endantrieb", 240.0, "CHF", 30.0, "CH", False, 0, 30 * 24),
    (204, 1, "EBAY_GB", "BMW R80/7 airhead front mudguard", 40.0, "GBP", 25.0, "GB", True, 2, 30),
    (205, 1, "EBAY_PL", "BMW R65 gaźnik Bing 64/26", 600.0, "PLN", 60.0, "PL", False, 0, 30 * 24),
    (206, 1, "EBAY_FR", "Lot pièces BMW R75/6 R90/6 boxer", 450.0, "EUR", None, "FR", False, 0, 30 * 24),
    (207, 1, "EBAY_DE", "Konvolut BMW Boxer Zweiventiler Teile Nachlass", 900.0, "EUR", None, "DE", False, 0, 30 * 24),
    (208, 1, "EBAY_NL", "BMW K100 RS uitlaat", 120.0, "EUR", 20.0, "NL", False, 0, 30 * 24),
    (209, 1, "EBAY_DE", "BMW R1100GS Vergaser Drosselklappe", 60.0, "EUR", 7.0, "DE", False, 0, 30 * 24),
    (210, 1, "EBAY_IT", "Viti testata BMW R80", 8.0, "EUR", 2.0, "IT", False, 0, 30 * 24),
    (211, 1, "EBAY_ES", "BMW R100 carburador Bing 64/32", 150.0, "EUR", 25.0, "ES", False, 0, 30 * 24),
    (212, 1, "EBAY_BE", "BMW R90/6 benzinetank", 320.0, "EUR", 40.0, "BE", False, 0, 30 * 24),
    (213, 1, "EBAY_DE", "BMW R100 Vergaser Bing NOS", 210.0, "EUR", 45.0, "US", False, 0, 30 * 24),
    (214, 1, "EBAY_IE", "BMW R80GS headlight airhead", 90.0, "EUR", 30.0, "IE", False, 0, 30 * 24),
    (215, 1, "EBAY_IT", "Coppia carburatori Bing BMW R80 64/32 da revisionare", 120.0, "EUR", 15.0, "IT", True, 4, 10),
    (216, 1, "EBAY_DE", "BMW R100RS Zylinderkopf rechts überholt", 290.0, "EUR", 12.0, "DE", False, 0, 30 * 24),
]
# lo stesso annuncio compare anche su un altro sito
DOPPIONI = {"EBAY_AT": [201], "EBAY_CH": [201, 207]}
DOMINIO = {"EBAY_DE": "ebay.de", "EBAY_AT": "ebay.at", "EBAY_CH": "ebay.ch", "EBAY_IT": "ebay.it",
           "EBAY_FR": "ebay.fr", "EBAY_BE": "benl.ebay.be", "EBAY_NL": "ebay.nl", "EBAY_ES": "ebay.es",
           "EBAY_PL": "ebay.pl", "EBAY_GB": "ebay.co.uk", "EBAY_IE": "ebay.ie"}


def _iso(dt: datetime) -> str:
    return datetime.fromtimestamp(dt.timestamp(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _item(a, adesso: datetime, inizio_giro: List[datetime]) -> dict:
    n, giro, mercato, titolo, prezzo, valuta, sped, paese, asta, offerte, fine = a
    origine = inizio_giro[giro] - timedelta(hours=3 + n % 5)
    it = {
        "itemId": "v1|{}00000{}|0".format(n, n), "title": titolo,
        "price": {"value": "{:.2f}".format(prezzo), "currency": valuta},
        "itemLocation": {"country": paese},
        "buyingOptions": ["AUCTION"] if asta else ["FIXED_PRICE", "BEST_OFFER"] if n % 3 == 0 else ["FIXED_PRICE"],
        "itemOriginDate": _iso(origine), "itemCreationDate": _iso(origine),
        "itemEndDate": _iso(adesso + timedelta(hours=fine)),
        "itemWebUrl": "https://www.{}/itm/{}00000{}".format(DOMINIO.get(mercato, "ebay.de"), n, n),
        "conditionId": "3000",
    }
    if sped is not None:
        it["shippingOptions"] = [{"shippingCost": {"value": "{:.2f}".format(sped), "currency": valuta}}]
    if asta:
        it["bidCount"] = offerte
        it["currentBidPrice"] = {"value": "{:.2f}".format(prezzo), "currency": valuta}
    return it


def http_finto_sorveglia(giro: int, adesso_finale: datetime):
    """giro 0 = una settimana fa, giro 1 = oggi. adesso_finale è l'ora del giro di oggi."""
    inizio = [adesso_finale - timedelta(days=8), adesso_finale]

    def http(metodo, url, intestazioni, corpo, timeout):
        if "oauth2/token" in url:
            return 200, {}, json.dumps({"access_token": "demo", "expires_in": 7200}).encode()
        mercato = intestazioni.get("X-EBAY-C-MARKETPLACE-ID", "EBAY_DE")
        if "/item/" in url and "item_summary" not in url:
            return _dettaglio(urllib.parse.unquote(url.rsplit("/", 1)[1]), adesso_finale, inizio)
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        aste = "AUCTION" in (qs.get("filter") or [""])[0]
        scelti = [a for a in ANNUNCI if a[1] <= giro and (a[2] == mercato or a[0] in DOPPIONI.get(mercato, []))
                  and a[8] == aste]
        items = [_item(a, adesso_finale, inizio) for a in scelti]
        items.sort(key=lambda it: it["itemOriginDate"], reverse=True)
        return 200, {}, json.dumps({"total": len(items), "itemSummaries": items}).encode()

    return http


def _dettaglio(item_id: str, adesso: datetime, inizio) -> tuple:
    n = int(item_id.split("|")[1][:3])
    a = next((x for x in ANNUNCI if x[0] == n), None)
    if a is None or n == 102:  # 102: tolto prima della fine -> quasi sempre venduto
        return 404, {}, json.dumps({"errors": [{"errorId": 11001, "message": "Item not found"}]}).encode()
    it = _item(a, adesso, inizio)
    if n == 101:  # asta finita con 9 offerte
        it["bidCount"] = 9
        it["currentBidPrice"] = {"value": "310.00", "currency": "EUR"}
    elif n == 103:  # inserzione scaduta senza vendita
        it["estimatedAvailabilities"] = [{"estimatedAvailabilityStatus": "IN_STOCK", "estimatedSoldQuantity": 0,
                                          "estimatedAvailableQuantity": 1}]
    elif n == 104:  # asta ancora in corso, sono arrivate altre offerte
        it["bidCount"] = 5
        it["currentBidPrice"] = {"value": "62.00", "currency": "EUR"}
    return 200, {}, json.dumps(it).encode()
