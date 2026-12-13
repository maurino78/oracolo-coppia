"""Prova completa: la demo e un'esecuzione 'vera' con un eBay finto, dall'inizio al report."""

import csv
import glob
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

QUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, QUI)

from boxerstock import cli  # noqa: E402
from boxerstock.demo import http_finto  # noqa: E402


def esegui(argv, base):
    out = io.StringIO()
    with redirect_stdout(out):
        codice = cli.esegui(argv, base)
    return codice, out.getvalue()


class TestDemo(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def test_demo_completa(self):
        codice, out = esegui(["--demo", "--no-apri"], self.base)
        self.assertEqual(codice, 0, out)
        self.assertIn("MASSIMO DA PAGARE", out)
        html_files = glob.glob(os.path.join(self.base, "report", "report_demo_*.html"))
        csv_files = glob.glob(os.path.join(self.base, "report", "report_demo_*.csv"))
        self.assertEqual(len(html_files), 1)
        with open(html_files[0], encoding="utf-8") as fh:
            h = fh.read()
        self.assertIn('name="viewport"', h)  # leggibile dal telefono
        self.assertIn("DEMO", h)
        self.assertIn("venduti registrati", h)  # fonte venduti.csv
        self.assertIn("spariti", h)  # storico: annunci spariti
        self.assertIn("LH_Sold=1", h)  # link ai venduti
        self.assertIn("kleinanzeigen.de", h)
        with open(csv_files[0], encoding="utf-8-sig") as fh:
            righe = list(csv.reader(fh, delimiter=";"))
        self.assertEqual(len(righe), 15)  # intestazione + 14 righe
        self.assertIn("max_riga", righe[0])
        self.assertIn("max_revisionato", righe[0])
        # coppia di carburatori: solo coppie, stati separati, scenario revisione
        self.assertIn("unità diversa", h)
        self.assertIn("sigla diversa", h)
        self.assertIn("<b>conviene ", h)
        self.assertIn("Conclusi eBay.de", h)
        self.assertIn("revisionato: vale", h)
        # rumore filtrato: la testata destra e la R900RT non devono finire nei prezzi
        self.assertIn("lato opposto", h)
        self.assertIn("modello diverso", h)

    def test_demo_due_volte(self):
        self.assertEqual(esegui(["--demo", "--no-apri"], self.base)[0], 0)
        self.assertEqual(esegui(["--demo", "--no-apri"], self.base)[0], 0)


class TestEsecuzioneNormale(unittest.TestCase):
    """Esecuzione senza --demo, con chiavi finte e la rete sostituita dal server finto."""

    def setUp(self):
        self.base = tempfile.mkdtemp()
        with open(os.path.join(self.base, "ebay_chiavi.txt"), "w", encoding="utf-8") as fh:
            fh.write("client_id=a\nclient_secret=b\n")
        with open(os.path.join(self.base, "codici.csv"), "w", encoding="utf-8") as fh:
            fh.write("codice;descrizione;quantita\n11 12 1 335 060;cilindro R90/6;1\n;serbatoio R100RS;1\n")
        self.env = mock.patch.dict(os.environ, {"EBAY_CLIENT_ID": "", "EBAY_CLIENT_SECRET": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.base, ignore_errors=True)

    def test_con_server_finto_e_cache(self):
        with mock.patch("boxerstock.ebay.http_urllib", http_finto(1)):
            codice, out = esegui(["--no-apri"], self.base)
            self.assertEqual(codice, 0, out)
            self.assertIn("chiamate API: 6", open(glob.glob(os.path.join(self.base, "report", "*.html"))[0],
                                                  encoding="utf-8").read())
            codice, out = esegui(["--no-apri", "--costi-lotto", "100"], self.base)
            self.assertEqual(codice, 0)
        self.assertTrue(os.path.exists(os.path.join(self.base, "dati", "storico.sqlite")))
        codice, out = esegui(["--storico", "11121335060"], self.base)
        self.assertEqual(codice, 0)
        self.assertIn("mediana", out)

    def test_chiavi_rifiutate(self):
        def http(metodo, url, h, corpo, t):
            return 401, {}, json.dumps({"error_description": "client authentication failed"}).encode()
        with mock.patch("boxerstock.ebay.http_urllib", http):
            codice, out = esegui(["--no-apri"], self.base)
        self.assertEqual(codice, 1)
        self.assertIn("rifiuta le chiavi", out)
        self.assertTrue(glob.glob(os.path.join(self.base, "report", "*.html")), "il report si fa lo stesso")

    def test_senza_rete(self):
        import urllib.error

        def http(metodo, url, h, corpo, t):
            raise urllib.error.URLError("no route")
        with mock.patch("boxerstock.ebay.http_urllib", http), mock.patch("time.sleep"):
            codice, out = esegui(["--no-apri"], self.base)
        self.assertEqual(codice, 1)
        self.assertIn("connessione", out)

    def test_mancano_chiavi(self):
        os.remove(os.path.join(self.base, "ebay_chiavi.txt"))
        codice, out = esegui(["--no-apri"], self.base)
        self.assertEqual(codice, 2)
        self.assertIn("--demo", out)

    def test_offline_taratura_bing(self):
        """Senza rete e senza chiavi: valuta con i venduti registrati (il caso reale delle coppie Bing)."""
        os.remove(os.path.join(self.base, "ebay_chiavi.txt"))
        with open(os.path.join(self.base, "venduti.csv"), "w", encoding="utf-8") as fh:
            fh.write("data;codice;descrizione;prezzo;spedizione;condizione;mercato;note;unita\n")
            for p in (743, 728, 566, 491, 426, 417, 328, 289, 185):
                fh.write(";;coppia carburatori Bing 64/32;{};;;;;coppia\n".format(p))
            fh.write(";;carburatore Bing 64/32 sinistro;150;;;;;\n")  # un singolo: non deve contare
        with open(os.path.join(self.base, "lotto.csv"), "w", encoding="utf-8") as fh:
            fh.write("codice;descrizione;quantita;revisione\n;coppia Bing 64/32/2030 + 64/32/2040 R65, da revisionare, "
                     "completa, pistoni di ricambio inclusi;1;265\n")
        codice, out = esegui(["lotto.csv", "--offline", "--prezzo-richiesto", "249", "--no-apri"], self.base)
        self.assertEqual(codice, 0, out)
        self.assertIn("SENZA RETE", out)
        self.assertIn("25° percentile", out)
        self.assertIn("da revisionare · coppia", out)
        self.assertIn("MASSIMO DA PAGARE:                    136 €", out)
        self.assertIn("Offerta d'apertura:                    95 €", out)
        self.assertIn("SOPRA il massimo", out)
        self.assertIn("venderlo COSÌ COM'È", out)

    def test_manca_il_file(self):
        codice, out = esegui(["--no-apri", "non_esiste.csv"], self.base)
        self.assertEqual(codice, 2)
        self.assertIn("Non trovo", out)


if __name__ == "__main__":
    unittest.main()
