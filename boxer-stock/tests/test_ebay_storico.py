import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from boxerstock.config import Config, leggi_chiavi  # noqa: E402
from boxerstock.ebay import (ClientEbay, ErroreChiavi, ErroreEbay, ErroreLimite, ErroreRete,  # noqa: E402
                             da_item_summary, gruppo_condizione)
from boxerstock.ingresso import ErroreIngresso, leggi_codici, leggi_venduti  # noqa: E402
from boxerstock.ricerca import chiave_pezzo  # noqa: E402
from boxerstock.storico import Storico  # noqa: E402

ADESSO = datetime(2026, 12, 13, 10, 0, 0)

ITEM = {"itemId": "v1|1|0", "title": "BMW R90 Zylinder", "price": {"value": "150.00", "currency": "EUR"},
        "shippingOptions": [{"shippingCost": {"value": "9.90", "currency": "EUR"}},
                            {"shippingCost": {"value": "6.90", "currency": "EUR"}}],
        "conditionId": "3000", "itemLocation": {"country": "DE"}, "seller": {"username": "x"}}


class HttpFinto:
    """Risponde con una sequenza di risposte preparate e registra le richieste."""

    def __init__(self, risposte):
        self.risposte = list(risposte)
        self.richieste = []

    def __call__(self, metodo, url, intest, corpo, timeout):
        self.richieste.append((metodo, url, dict(intest)))
        r = self.risposte.pop(0)
        if isinstance(r, Exception):
            raise r
        stato, corpo_r = r[0], r[1]
        h = r[2] if len(r) > 2 else {}
        return stato, h, json.dumps(corpo_r).encode() if not isinstance(corpo_r, bytes) else corpo_r


TOKEN = (200, {"access_token": "T1", "expires_in": 7200})
RISULTATO = (200, {"total": 1, "itemSummaries": [ITEM]})


class TestAnnunci(unittest.TestCase):
    def test_da_item_summary(self):
        a = da_item_summary(ITEM, "EBAY_DE")
        self.assertEqual(a.prezzo, 150.0)
        self.assertEqual(a.spedizione, 6.9)  # la spedizione più economica
        self.assertEqual(a.paese, "DE")
        self.assertEqual(a.condizione_id, 3000)

    def test_valuta_diversa_scartata(self):
        it = dict(ITEM, price={"value": "150", "currency": "GBP"})
        self.assertIsNone(da_item_summary(it, "EBAY_DE"))

    def test_spedizione_assente(self):
        it = dict(ITEM)
        del it["shippingOptions"]
        self.assertIsNone(da_item_summary(it, "EBAY_DE").spedizione)

    def test_condizioni(self):
        self.assertEqual(gruppo_condizione(1000), "nuovo")
        self.assertEqual(gruppo_condizione(1500), "nuovo")
        self.assertEqual(gruppo_condizione(3000), "usato")
        self.assertEqual(gruppo_condizione(7000), "difettoso")
        self.assertEqual(gruppo_condizione(None, "BMW Zylinder NOS"), "nuovo")
        self.assertEqual(gruppo_condizione(None, "BMW Zylinder defekt"), "difettoso")
        self.assertEqual(gruppo_condizione(None, "BMW Zylinder"), "usato")


class TestClient(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.st = Storico(os.path.join(self.dir, "s.sqlite"))
        self.cfg = Config(None)
        self.pause = []

    def tearDown(self):
        self.st.chiudi()
        shutil.rmtree(self.dir, ignore_errors=True)

    def client(self, http, **kw):
        return ClientEbay("id", "sec", self.cfg, self.st, http=http, dormi=self.pause.append,
                          adesso=lambda: ADESSO, **kw)

    def test_ricerca_e_intestazioni(self):
        h = HttpFinto([TOKEN, RISULTATO])
        items, tot = self.client(h).cerca("BMW R90 Zylinder", "EBAY_DE")
        self.assertEqual(len(items), 1)
        metodo, url, intest = h.richieste[1]
        self.assertIn("item_summary/search", url)
        self.assertIn("q=BMW+R90+Zylinder", url)
        self.assertEqual(intest["X-EBAY-C-MARKETPLACE-ID"], "EBAY_DE")
        self.assertIn("country%3DDE", intest["X-EBAY-C-ENDUSERCTX"])
        self.assertEqual(intest["Authorization"], "Bearer T1")
        self.assertTrue(h.richieste[0][2]["Authorization"].startswith("Basic "))

    def test_cache(self):
        h = HttpFinto([TOKEN, RISULTATO])
        c = self.client(h)
        c.cerca("q", "EBAY_DE")
        c.cerca("q", "EBAY_DE")  # dalla cache: nessuna nuova richiesta
        self.assertEqual(len(h.richieste), 2)
        self.assertEqual(c.da_cache, 1)
        self.assertEqual(self.st.chiamate_oggi(ADESSO), 1)

    def test_token_scaduto_si_rinnova(self):
        h = HttpFinto([TOKEN, (401, {"errors": [{"message": "expired"}]}), (200, {"access_token": "T2"}), RISULTATO])
        items, _ = self.client(h).cerca("q", "EBAY_DE")
        self.assertEqual(len(items), 1)
        self.assertEqual(h.richieste[-1][2]["Authorization"], "Bearer T2")

    def test_token_rinnovato_quando_scade(self):
        ora = [1000.0]
        h = HttpFinto([(200, {"access_token": "T1", "expires_in": 600}), RISULTATO,
                       (200, {"access_token": "T2", "expires_in": 600}), RISULTATO])
        c = self.client(h, orologio=lambda: ora[0])
        c.cerca("a", "EBAY_DE", usa_cache=False)
        ora[0] += 400  # oltre la scadenza meno il margine di 5 minuti
        c.cerca("b", "EBAY_DE", usa_cache=False)
        self.assertEqual(h.richieste[-1][2]["Authorization"], "Bearer T2")

    def test_chiavi_sbagliate(self):
        h = HttpFinto([(401, {"error_description": "client authentication failed"})])
        with self.assertRaises(ErroreChiavi) as e:
            self.client(h).cerca("q", "EBAY_DE")
        self.assertIn("client authentication failed", str(e.exception))

    def test_429_attende_e_riprova(self):
        h = HttpFinto([TOKEN, (429, {}, {"Retry-After": "3"}), RISULTATO])
        items, _ = self.client(h).cerca("q", "EBAY_DE")
        self.assertEqual(len(items), 1)
        self.assertIn(3.0, self.pause)

    def test_errore_server_riprova(self):
        h = HttpFinto([TOKEN, (503, {}), (500, {}), RISULTATO])
        items, _ = self.client(h).cerca("q", "EBAY_DE")
        self.assertEqual(len(items), 1)

    def test_rete_assente(self):
        self.cfg.imposta("api", "tentativi", 3)
        h = HttpFinto([socket.timeout("timeout")] * 3)
        with self.assertRaises(ErroreRete):
            self.client(h).cerca("q", "EBAY_DE")
        self.assertEqual(self.pause, [2.0, 4.0])

    def test_errore_400_solo_per_quella_ricerca(self):
        h = HttpFinto([TOKEN, (400, {"errors": [{"errorId": 12001, "message": "bad q"}]})])
        with self.assertRaises(ErroreEbay) as e:
            self.client(h).cerca("q", "EBAY_DE")
        self.assertNotIsInstance(e.exception, (ErroreChiavi, ErroreRete, ErroreLimite))
        self.assertIn("bad q", str(e.exception))

    def test_limite_giornaliero(self):
        self.cfg.imposta("api", "limite_chiamate_giorno", 1)
        h = HttpFinto([TOKEN, RISULTATO])
        c = self.client(h)
        c.cerca("a", "EBAY_DE")
        with self.assertRaises(ErroreLimite):
            c.cerca("b", "EBAY_DE")


class TestStorico(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.st = Storico(os.path.join(self.dir, "s.sqlite"))

    def tearDown(self):
        self.st.chiudi()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _a(self, iid, tot):
        return {"item_id": iid, "prezzo": tot - 5, "spedizione": 5, "totale": tot, "condizione": "usato", "paese": "DE"}

    def test_annunci_spariti(self):
        prima = ADESSO - timedelta(days=10)
        self.st.aggiorna_annunci("c:1", "EBAY_DE", [self._a("a", 100), self._a("b", 120), self._a("c", 140)], prima, True)
        n = self.st.aggiorna_annunci("c:1", "EBAY_DE", [self._a("a", 100)], ADESSO, True)
        self.assertEqual(n, 2)
        self.assertEqual(sorted(self.st.spariti("c:1", "EBAY_DE", "usato", ADESSO, 30)), [120, 140])
        # se il risultato è incompleto non si segna niente come sparito
        n = self.st.aggiorna_annunci("c:1", "EBAY_DE", [], ADESSO, False)
        self.assertEqual(n, 0)
        # un annuncio che ricompare torna attivo
        self.st.aggiorna_annunci("c:1", "EBAY_DE", [self._a("a", 100), self._a("b", 120)], ADESSO, True)
        self.assertEqual(self.st.spariti("c:1", "EBAY_DE", "usato", ADESSO, 30), [140])

    def test_osservazione_precedente(self):
        self.st.salva_osservazione(1, ADESSO - timedelta(days=30), "c:1", "EBAY_DE", "usato", 5, 90, 100, 120)
        self.st.salva_osservazione(2, ADESSO, "c:1", "EBAY_DE", "usato", 6, 95, 110, 130)
        data, med, n = self.st.osservazione_precedente("c:1", "EBAY_DE", "usato", ADESSO)
        self.assertEqual(med, 100)

    def test_venduti(self):
        with open(os.path.join(self.dir, "v.csv"), "w", encoding="utf-8") as fh:
            fh.write("data;codice;descrizione;prezzo;spedizione;condizione;mercato;note\n"
                     "2026-11-01;11 12 1 335 060;;140;9,90;usato;eBay.de;\n"
                     "01/12/2026;;cilindro R90;120;;usato;IT;\n"
                     "2026-11-01;;;abc;;;;\n")
        v, avv = leggi_venduti(os.path.join(self.dir, "v.csv"))
        self.assertEqual(len(v), 2)
        self.assertEqual(len(avv), 1)
        self.assertEqual(self.st.importa_venduti(v, chiave_pezzo), 2)
        self.assertEqual(self.st.importa_venduti(v, chiave_pezzo), 0, "niente doppioni se rilanci")
        self.assertEqual(self.st.venduti("c:11121335060", "EBAY_DE", "usato", ADESSO, 365), [149.9])
        self.assertEqual(self.st.venduti("d:cilindro r90", "EBAY_IT", "usato", ADESSO, 365), [120])


class TestIngresso(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def scrivi(self, testo, codifica="utf-8-sig"):
        p = os.path.join(self.dir, "c.csv")
        with open(p, "w", encoding=codifica, newline="") as fh:
            fh.write(testo)
        return p

    def test_excel_italiano(self):
        p = self.scrivi("codice;descrizione;quantita\n11 12 1 335 060;cilindro;2\n;testata R90S;\n", "cp1252")
        righe, avv = leggi_codici(p)
        self.assertEqual(righe[0].codice, "11121335060")
        self.assertEqual(righe[0].quantita, 2)
        self.assertEqual(righe[1].codice, "")
        self.assertEqual(righe[1].quantita, 1)

    def test_virgola_e_colonne_in_altro_ordine(self):
        p = self.scrivi("Descrizione,Qtà,Codice,Condizione\ncoppa olio R75,1,,NOS\n")
        righe, _ = leggi_codici(p)
        self.assertEqual(righe[0].descrizione, "coppa olio R75")
        self.assertEqual(righe[0].condizione, "nuovo")

    def test_errori_di_riga(self):
        p = self.scrivi("codice;descrizione;quantita\nabc;;x\n;;\n123;cilindro;0\n")
        righe, avv = leggi_codici(p)
        self.assertEqual(righe[0].descrizione, "abc")
        self.assertTrue(any("quantità" in a for a in righe[0].avvisi))
        self.assertTrue(any("non valido" in a for a in righe[1].avvisi))
        self.assertEqual(righe[1].quantita, 1)

    def test_senza_intestazione(self):
        p = self.scrivi("11121335060;cilindro;3\n")
        righe, avv = leggi_codici(p)
        self.assertEqual(righe[0].quantita, 3)
        self.assertTrue(avv)

    def test_file_mancante_o_vuoto(self):
        with self.assertRaises(ErroreIngresso):
            leggi_codici(os.path.join(self.dir, "non_esiste.csv"))
        with self.assertRaises(ErroreIngresso):
            leggi_codici(self.scrivi("codice;descrizione;quantita\n"))


class TestChiavi(unittest.TestCase):
    def test_file_chiavi(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "k.txt")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("# commento\nclient_id = Mario-app-PRD-123\nclient_secret = PRD-abc\n")
            vecchi = {k: os.environ.pop(k, None) for k in ("EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET")}
            try:
                cid, sec, _ = leggi_chiavi(p)
                self.assertEqual((cid, sec), ("Mario-app-PRD-123", "PRD-abc"))
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write("AAA\nBBB\n")
                self.assertEqual(leggi_chiavi(p)[:2], ("AAA", "BBB"))
                self.assertEqual(leggi_chiavi(os.path.join(d, "manca.txt"))[:2], ("", ""))
            finally:
                for k, v in vecchi.items():
                    if v is not None:
                        os.environ[k] = v
        finally:
            shutil.rmtree(d, ignore_errors=True)



class TestPrivacyEDizionarioExtra(unittest.TestCase):
    def test_nome_venditore_non_salvato(self):
        from boxerstock.ebay import riduci_per_cache
        r = riduci_per_cache(dict(ITEM, seller={"username": "mario_rossi", "feedbackScore": 10}))
        self.assertNotIn("mario", json.dumps(r))
        self.assertTrue(r["seller"]["username"].startswith("v-"))
        self.assertEqual(r["seller"]["username"],
                         riduci_per_cache(dict(ITEM, seller={"username": "Mario_Rossi"}))["seller"]["username"])

    def test_dizionario_extra(self):
        from boxerstock.dizionario import Dizionario, carica_extra
        from boxerstock.ricerca import crea_ricerca
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "x.csv")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("italiano;tedesco;classe;escludi\n# commento\n"
                         "portatarga luminoso;Kennzeichenhalter|Kennzeichenträger;P;Beleuchtung\nsolo italiano;;;\n")
            voci, avv = carica_extra(p)
            self.assertEqual(len(voci), 1)
            self.assertEqual(len(avv), 1)
            r = crea_ricerca("", "portatarga luminoso R60/5", Dizionario(voci))
            self.assertEqual(r.query("EBAY_DE"), ["BMW R60 Kennzeichenhalter"])
            self.assertTrue(r.valuta_titolo("BMW R60/5 Kennzeichenträger").ok)
            self.assertFalse(r.valuta_titolo("BMW R60/5 Kennzeichenhalter Beleuchtung").ok)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
