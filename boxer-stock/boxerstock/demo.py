"""Modalità --demo: un finto server eBay, senza internet e senza chiavi.

Risponde nello stesso formato della Browse API, così la demo passa per tutto il
programma vero (token, cache, filtri, doppioni, storico, report). Dati inventati:
servono solo a vedere come funziona. Anche i codici della demo sono di esempio.

Il finto mercato contiene di proposito gli errori tipici: modelli sbagliati (R900RT),
guarnizioni e viti al posto del pezzo, annunci 'Suche', pezzi difettosi, doppioni,
coppie, prezzi assurdi, annunci senza spedizione, lo stesso annuncio su .de e .it.
"""

from __future__ import annotations

import json
import random
import re
import urllib.parse
from typing import List, Optional

from .testo import compatta_numeri, normalizza

CODICI_DEMO = """codice;descrizione;quantita;condizione;revisione
11 12 1 335 060;cilindro R90/6;2;usato
13 11 1 337 553;carburatore R100;2;usato
;testata sinistra R90S;1;usato
;coppa olio R75/5;1;nuovo
;albero a camme R100;1;usato
;pompa freno R90S;1;usato
;frecce R65;4;usato
;serbatoio R100RS;1;usato
;forcellone R80;1;usato
12 31 1 244 007;alternatore;1;usato
;motorino avviamento R80;1;usato
;portatarga luminoso epoca R60/5;1;usato
;paraolio albero motore R100;5;nuovo
;coppia carburatori Bing 64/32 R80 da revisionare;1;;155
"""

# venduti "registrati a mano" per mostrare la fonte più affidabile
VENDUTI_DEMO = """data;codice;descrizione;prezzo;spedizione;condizione;mercato;note
2026-11-02;11121335060;;140;9,90;usato;DE;venduto eBay.de
2026-11-20;11121335060;;155;9,90;usato;DE;venduto eBay.de
2026-12-01;11121335060;;135;12;usato;DE;Kleinanzeigen
"""

NOMI = ["boxer", "zweiventiler", "moto", "garage", "ricambi", "oldtimer", "classic", "schrauber", "officina",
        "teile", "bavaria", "motorrad", "epoca", "r2v"]


class Parte:
    def __init__(self, pid, termini, modelli, codice, titoli_de, titoli_it, prezzi, n, quota_nuovo=0.2,
                 spariti=0, rumore=()):
        self.pid = pid
        self.termini = termini  # parole che identificano la query (tedesco e italiano)
        self.modelli = modelli  # numeri di modello compatibili nella query (vuoto = qualsiasi)
        self.codice = codice
        self.titoli = {"EBAY_DE": titoli_de, "EBAY_IT": titoli_it}
        self.prezzi = prezzi  # {mercato: {cond: prezzo}}
        self.n = n
        self.quota_nuovo = quota_nuovo
        self.spariti = spariti
        self.rumore = rumore  # (mercato, titolo, prezzo)


P = Parte
CATALOGO: List[Parte] = [
    P("cil", ["zylinder", "cilindro"], [], "11121335060",
      ["BMW R90/6 Zylinder 11121335060", "Zylinder BMW R90 /6 R90S 11 12 1 335 060", "BMW Zylinder 1335060 R 90",
       "Original BMW Zylinder 11 12 1 335 060 Boxer"],
      ["Cilindro BMW R90/6 11121335060", "BMW R90S cilindro 11 12 1 335 060 originale"],
      {"EBAY_DE": {"usato": 175, "nuovo": 520}, "EBAY_IT": {"usato": 150, "nuovo": 480}},
      {"EBAY_DE": 12, "EBAY_IT": 5}, spariti=4,
      rumore=[("EBAY_DE", "BMW R90 Zylinderkopfdichtung passend 11121335060 Dichtung", 19.9),
              ("EBAY_DE", "Suche BMW Zylinder 11121335060", 1.0),
              ("EBAY_DE", "BMW Zylinder R90/6 defekt 11121335060", 40.0),
              ("EBAY_DE", "BMW R90 Zylinder Paar 11 12 1 335 060 links und rechts", 330.0),
              ("EBAY_IT", "BMW R90 cilindro senza codice", 120.0)]),
    # coppie di carburatori in stati diversi: mostra coppie vs singoli e lo scenario revisione
    P("bing", ["vergaser", "carburatore", "carburatori"], ["80"], None,
      ["BMW R80 Bing Vergaser Paar 64/32"], ["Coppia carburatori Bing 64/32 BMW R80"],
      {"EBAY_DE": {"usato": 400, "nuovo": 900}, "EBAY_IT": {"usato": 380, "nuovo": 850}},
      {"EBAY_DE": 0, "EBAY_IT": 0},
      rumore=[("EBAY_DE", "BMW R80 R100 Bing Vergaser Paar 64/32 überholt", 560.0),
              ("EBAY_DE", "Bing Vergaser 64/32/9 64/32/10 BMW R80 generalüberholt", 620.0),
              ("EBAY_DE", "BMW R80 Vergaser Paar Bing 64/32 restauriert", 590.0),
              ("EBAY_DE", "BMW R80 R100 Bing Vergaser Paar 64/32 komplett revidiert", 540.0),
              ("EBAY_DE", "BMW R80 Bing Vergaser Paar 64/32", 380.0),
              ("EBAY_DE", "BMW R80/7 Vergaser links und rechts Bing 64/32", 410.0),
              ("EBAY_DE", "BMW R80 Bing Vergaser Paar 64/32 für Bastler", 240.0),
              ("EBAY_DE", "Paar Bing Vergaser 64/32 BMW R80 zum Überholen", 260.0),
              ("EBAY_DE", "BMW R80 Bing Vergaser Satz 64/32 unrestauriert", 280.0),
              ("EBAY_DE", "BMW R80 Bing Vergaser Paar 64/32 Bastler", 230.0),
              ("EBAY_DE", "BMW R80 Vergaser Bing 64/32/10 links", 170.0),
              ("EBAY_DE", "BMW R80 Bing Vergaser 64/26 Paar", 300.0),
              ("EBAY_IT", "Coppia carburatori Bing 64/32 BMW R80 revisionati", 520.0),
              ("EBAY_IT", "Carburatori Bing 64/32 coppia BMW R80 da revisionare", 220.0),
              ("EBAY_IT", "BMW R80 coppia carburatori Bing 64/32 funzionanti", 360.0)]),
    P("carb", ["vergaser", "carburatore"], [], "13111337553",
      ["BMW R100 Vergaser Bing 13111337553", "Bing Vergaser 64/32 BMW 13 11 1 337 553", "BMW Vergaser 1337553 R100"],
      ["Carburatore Bing BMW R100 13111337553", "BMW carburatore 13 11 1 337 553"],
      {"EBAY_DE": {"usato": 120, "nuovo": 330}, "EBAY_IT": {"usato": 110, "nuovo": 300}},
      {"EBAY_DE": 16, "EBAY_IT": 7},
      rumore=[("EBAY_DE", "Vergaser Dichtsatz Reparatursatz BMW 13111337553", 24.9)]),
    P("testata", ["zylinderkopf", "testata"], ["90"], None,
      ["BMW R90S Zylinderkopf links", "Zylinderkopf links BMW R90S 1975", "BMW R 90 S Zylinderkopf li.",
       "BMW R90S Zylinderkopf links überholt", "BMW R90S Zylinderkopf"],
      ["Testata sinistra BMW R90S", "BMW R90S testata cilindro sx"],
      {"EBAY_DE": {"usato": 240, "nuovo": 600}, "EBAY_IT": {"usato": 210, "nuovo": 550}},
      {"EBAY_DE": 9, "EBAY_IT": 4},
      rumore=[("EBAY_DE", "BMW R90S Zylinderkopf rechts", 230.0),
              ("EBAY_DE", "BMW R900RT Zylinderkopf links", 180.0),
              ("EBAY_DE", "BMW R90S Zylinderkopfdichtung links", 15.0),
              ("EBAY_DE", "BMW R90S Ventildeckel Zylinderkopf links", 60.0),
              ("EBAY_IT", "Testata destra BMW R90S", 200.0)]),
    P("coppa", ["olwanne", "coppa"], ["75"], None,
      ["BMW R75/5 Ölwanne NOS", "Ölwanne BMW R75/5 R60/5 neu", "BMW /5 R75 Olwanne"],
      ["Coppa olio BMW R75/5", "BMW R75/5 coppa olio nuova"],
      {"EBAY_DE": {"usato": 70, "nuovo": 160}, "EBAY_IT": {"usato": 60, "nuovo": 140}},
      {"EBAY_DE": 8, "EBAY_IT": 3}, quota_nuovo=0.5,
      rumore=[("EBAY_DE", "BMW R75/5 Ölwanne Dichtung", 6.5), ("EBAY_DE", "BMW R75/5 Ölwanne Schrauben Satz", 9.0)]),
    P("camme", ["nockenwelle", "albero"], ["100"], None,
      ["BMW R100 Nockenwelle 308°", "Nockenwelle BMW R100RS R100RT", "BMW R 100 Nockenwelle"],
      ["Albero a camme BMW R100", "BMW R100 albero a camme originale"],
      {"EBAY_DE": {"usato": 110, "nuovo": 260}, "EBAY_IT": {"usato": 95, "nuovo": 240}},
      {"EBAY_DE": 7, "EBAY_IT": 2}, spariti=3,
      rumore=[("EBAY_DE", "BMW R100 Nockenwellenrad", 35.0), ("EBAY_DE", "BMW R1100RS Nockenwelle", 90.0)]),
    P("pompafreno", ["hauptbremszylinder", "pompa"], ["90"], None,
      ["BMW R90S Hauptbremszylinder", "Hauptbremszylinder BMW R90S unter Tank"],
      ["Pompa freno BMW R90S"],
      {"EBAY_DE": {"usato": 95, "nuovo": 210}, "EBAY_IT": {"usato": 80, "nuovo": 190}},
      {"EBAY_DE": 5, "EBAY_IT": 1},
      rumore=[("EBAY_DE", "BMW R90S Hauptbremszylinder Reparatursatz", 29.0)]),
    P("frecce", ["blinker", "frecce", "freccia"], ["65"], None,
      ["BMW R65 Blinker hinten", "Blinker BMW R65 R80 original", "BMW R65 Blinker vorne"],
      ["Frecce BMW R65", "BMW R65 freccia posteriore"],
      {"EBAY_DE": {"usato": 14, "nuovo": 45}, "EBAY_IT": {"usato": 8, "nuovo": 40}},
      {"EBAY_DE": 14, "EBAY_IT": 6}),
    P("tank", ["tank", "serbatoio"], ["100"], None,
      ["BMW R100RS Tank", "BMW R100 RS Tank original Lack", "Tank BMW R100RS R100RT 24 Liter"],
      ["Serbatoio BMW R100RS", "BMW R100RS serbatoio originale"],
      {"EBAY_DE": {"usato": 420, "nuovo": 900}, "EBAY_IT": {"usato": 330, "nuovo": 800}},
      {"EBAY_DE": 10, "EBAY_IT": 3},
      rumore=[("EBAY_DE", "BMW R100RS Tankdeckel", 45.0), ("EBAY_DE", "BMW R100RS Tank Emblem", 25.0),
              ("EBAY_DE", "BMW R100 Tank", 300.0)]),
    P("schwinge", ["schwinge", "forcellone"], ["80"], None,
      ["BMW R80 Schwinge", "Schwinge BMW R80 R100 Monolever"],
      ["Forcellone BMW R80"],
      {"EBAY_DE": {"usato": 160, "nuovo": 400}, "EBAY_IT": {"usato": 150, "nuovo": 380}},
      {"EBAY_DE": 4, "EBAY_IT": 2}),
    P("lima", ["lichtmaschine", "alternatore"], [], "12311244007",
      ["BMW Lichtmaschine Rotor 12311244007", "Lichtmaschine BMW 12 31 1 244 007 R80 R100"],
      ["Alternatore BMW 12311244007"],
      {"EBAY_DE": {"usato": 85, "nuovo": 230}, "EBAY_IT": {"usato": 80, "nuovo": 210}},
      {"EBAY_DE": 6, "EBAY_IT": 2}),
    P("anlasser", ["anlasser", "motorino"], ["80"], None,
      ["BMW R80 Anlasser Bosch", "Anlasser BMW R80 R100 Valeo", "BMW R 80 Anlasser"],
      ["Motorino avviamento BMW R80", "BMW R80 motorino di avviamento"],
      {"EBAY_DE": {"usato": 90, "nuovo": 220}, "EBAY_IT": {"usato": 85, "nuovo": 200}},
      {"EBAY_DE": 11, "EBAY_IT": 4}, spariti=6,
      rumore=[("EBAY_DE", "BMW R80 Anlasser Relais", 18.0), ("EBAY_DE", "BMW R80 Anlasser Kohlen Satz", 12.0)]),
    P("paraolio", ["simmerring", "paraolio"], ["100"], None,
      ["BMW R100 Simmerring Kurbelwelle", "Simmerring Kurbelwelle BMW R100 R80 neu"],
      ["Paraolio albero motore BMW R100", "BMW R100 paraolio nuovo"],
      {"EBAY_DE": {"usato": 4, "nuovo": 9}, "EBAY_IT": {"usato": 4, "nuovo": 8}},
      {"EBAY_DE": 10, "EBAY_IT": 8}, quota_nuovo=0.8),
    P("targa", ["portatarga", "targa"], ["60"], None,
      [],
      ["Portatarga luminoso epoca BMW R60/5", "BMW R60/5 portatarga luminoso"],
      {"EBAY_DE": {"usato": 60, "nuovo": 120}, "EBAY_IT": {"usato": 55, "nuovo": 110}},
      {"EBAY_DE": 0, "EBAY_IT": 2}),
]


def _parte_per_query(q: str) -> Optional[Parte]:
    qc = compatta_numeri(q)
    m = re.search(r"\d{7,11}", qc)
    if m:
        for p in CATALOGO:
            if p.codice and p.codice == m.group(0):
                return p
        return None
    tok = set(re.findall(r"[a-z0-9]+", normalizza(q)))
    for p in CATALOGO:
        if any(t in tok for t in p.termini):
            if not p.modelli or any(("r" + mm) in " ".join(tok) for mm in p.modelli):
                return p
    return None


def _item(iid, titolo, prezzo, sped, cond_id, paese, venditore) -> dict:
    it = {
        "itemId": iid,
        "title": titolo,
        "price": {"value": "{:.2f}".format(prezzo), "currency": "EUR"},
        "conditionId": str(cond_id),
        "condition": {1000: "Neu", 1500: "Neu: Sonstige", 3000: "Gebraucht", 7000: "Als Ersatzteil/defekt"}
        .get(cond_id, "Gebraucht"),
        "itemLocation": {"country": paese},
        "seller": {"username": venditore},
        "itemWebUrl": "https://www.ebay.de/itm/demo-" + iid.split("|")[1],
        "buyingOptions": ["FIXED_PRICE"],
    }
    if sped is not None:
        it["shippingOptions"] = [{"shippingCostType": "FIXED", "shippingCost": {"value": "{:.2f}".format(sped),
                                                                                "currency": "EUR"}}]
    return it


def annunci_finti(p: Parte, mercato: str, giro: int) -> List[dict]:
    rnd = random.Random("{}-{}".format(p.pid, mercato))
    paese = "DE" if mercato == "EBAY_DE" else "IT"
    titoli = p.titoli[mercato]
    out: List[dict] = []
    if not titoli:
        return out
    for i in range(p.n[mercato]):
        nuovo = rnd.random() < p.quota_nuovo
        base = p.prezzi[mercato]["nuovo" if nuovo else "usato"]
        prezzo = round(base * rnd.lognormvariate(0, 0.2)) - (0.01 if rnd.random() < 0.5 else 0)
        sped = None if rnd.random() < 0.1 else rnd.choice([4.99, 5.99, 6.9, 7.99, 9.9, 12.0])
        luogo = paese if rnd.random() < 0.85 else rnd.choice(["AT", "NL", "IT" if paese == "DE" else "DE"])
        cond = rnd.choice([1000, 1500]) if nuovo else 3000
        out.append(_item("v1|{}{}{:03d}|0".format(p.pid, paese, i), rnd.choice(titoli), prezzo, sped, cond, luogo,
                         rnd.choice(NOMI) + str(rnd.randint(1, 99))))
    # un prezzo assurdo (scatola NOS da collezione) e un doppione dello stesso venditore
    if len(out) >= 4:
        out.append(_item("v1|{}{}999|0".format(p.pid, paese), titoli[0], p.prezzi[mercato]["usato"] * 7, 9.9, 3000,
                         paese, "collezionista1"))
        dup = dict(out[1])
        dup["itemId"] = out[1]["itemId"].replace("|0", "|1")
        out.append(dup)
    # su eBay.it compaiono anche annunci tedeschi (stesso itemId visto da .de)
    if mercato == "EBAY_IT" and p.titoli["EBAY_DE"] and p.n["EBAY_DE"]:
        for it in annunci_finti(p, "EBAY_DE", giro)[:2]:
            it = dict(it)
            it["shippingOptions"] = [{"shippingCost": {"value": "19.90", "currency": "EUR"}}]
            out.append(it)
    for k, (m, titolo, prezzo) in enumerate(p.rumore):
        if m == mercato:
            out.append(_item("v1|{}{}R{:02d}|0".format(p.pid, paese, k), titolo, prezzo, 6.9, 3000, paese, "vario" + str(k)))
    # annunci presenti solo al primo giro: al secondo "spariscono" (= probabilmente venduti)
    if giro == 0 and mercato == "EBAY_DE":
        for k in range(p.spariti):
            prezzo = round(p.prezzi[mercato]["usato"] * (0.82 + 0.05 * k))
            out.append(_item("v1|{}{}S{:02d}|0".format(p.pid, paese, k), titoli[k % len(titoli)], prezzo, 7.99, 3000,
                             paese, "venduto" + str(k)))
    return out


def http_finto(giro: int = 1):
    """Funzione HTTP finta con la stessa firma di ebay.http_urllib."""

    def http(metodo, url, intestazioni, corpo, timeout):
        if "oauth2/token" in url:
            return 200, {}, json.dumps({"access_token": "demo-token", "expires_in": 7200,
                                        "token_type": "Application Access Token"}).encode()
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        q = (qs.get("q") or [""])[0]
        mercato = intestazioni.get("X-EBAY-C-MARKETPLACE-ID", "EBAY_DE")
        p = _parte_per_query(q)
        items = annunci_finti(p, mercato, giro) if p else []
        return 200, {}, json.dumps({"total": len(items), "itemSummaries": items}).encode()

    return http
