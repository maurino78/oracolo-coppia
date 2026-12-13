import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from boxerstock.analisi import DatiMercato, RisultatoRiga, statistiche  # noqa: E402
from boxerstock.config import Config, ErroreConfig  # noqa: E402
from boxerstock.dizionario import Dizionario  # noqa: E402
from boxerstock.economia import (commissione, costi_unitari, iva_lotto, massimo_da_pagare, riepiloga,  # noqa: E402
                                 stima_mercato, utile, valuta)
from boxerstock.ingresso import Riga  # noqa: E402
from boxerstock.ricerca import crea_ricerca  # noqa: E402


def cfg(**vendita):
    c = Config(None)
    for k, v in vendita.items():
        c.imposta("vendita", k, v)
    return c


class TestStatistiche(unittest.TestCase):
    def test_vuoto(self):
        self.assertIsNone(statistiche([]))

    def test_estremi_tolti(self):
        s = statistiche([100, 110, 120, 105, 115, 1, 900])
        self.assertEqual(s.n_grezzi, 7)
        self.assertEqual(s.n, 5)
        self.assertEqual(s.mediana, 110)
        self.assertEqual(s.fuori_scala, 2)

    def test_pochi_dati_non_tocca(self):
        s = statistiche([50, 500])
        self.assertEqual(s.n, 2)

    def test_tre_dati(self):
        s = statistiche([100, 110, 1000])
        self.assertEqual(s.n, 2)
        self.assertEqual(s.massimo, 110)


class TestCommissioni(unittest.TestCase):
    def test_professionale_it(self):
        c = cfg()
        # 12% + 0,35 € + 0,35% su 100 €
        self.assertAlmostEqual(commissione(100, "EBAY_IT", c), 12 + 0.35 + 0.35, places=2)

    def test_professionale_de_scaglione(self):
        c = cfg()
        self.assertAlmostEqual(commissione(1000, "EBAY_DE", c), 990 * 0.12 + 10 * 0.03 + 0.45, places=2)
        self.assertAlmostEqual(commissione(8, "EBAY_DE", c), 8 * 0.12 + 0.35, places=2)

    def test_iva_su_commissioni(self):
        c = cfg(iva_su_commissioni_pct=22)
        self.assertAlmostEqual(commissione(100, "EBAY_IT", c), (12 + 0.35 + 0.35) * 1.22, places=2)

    def test_privato(self):
        self.assertEqual(commissione(100, "EBAY_IT", cfg(profilo="privato")), 0)

    def test_costi(self):
        k = costi_unitari(100, "EBAY_DE", "M", cfg())
        self.assertEqual(k["spedizione"], 18)
        self.assertEqual(k["imballo"], 1.5)
        self.assertAlmostEqual(k["tempo"], 20 / 60 * 25)
        self.assertAlmostEqual(k["resi"], 3)


class TestIvaEMassimo(unittest.TestCase):
    def test_iva(self):
        self.assertAlmostEqual(iva_lotto(122, 0, cfg(regime_iva="ordinario")), 22)
        self.assertAlmostEqual(iva_lotto(122, 22, cfg(regime_iva="margine")), 100 * 22 / 122)
        self.assertEqual(iva_lotto(122, 0, cfg(regime_iva="forfettario")), 0)
        self.assertEqual(iva_lotto(122, 200, cfg(regime_iva="margine")), 0)

    def test_massimo_rispetta_roi(self):
        for reg in ("margine", "ordinario", "forfettario"):
            c = cfg(regime_iva=reg, roi_obiettivo_pct=40)
            mx = massimo_da_pagare(1000, 1500, c)
            self.assertGreater(mx, 0)
            self.assertAlmostEqual(utile(mx, 1000, 1500, c), 0.4 * mx, delta=0.01)

    def test_forfettario_senza_iva(self):
        c = cfg(regime_iva="forfettario", roi_obiettivo_pct=0)
        self.assertAlmostEqual(massimo_da_pagare(1000, 1500, c), 1000, delta=0.01)

    def test_costi_fissi(self):
        c = cfg(regime_iva="forfettario", roi_obiettivo_pct=0)
        self.assertAlmostEqual(massimo_da_pagare(1000, 1500, c, fissi=200), 800, delta=0.01)

    def test_niente_netto(self):
        self.assertEqual(massimo_da_pagare(0, 0, cfg()), 0)
        self.assertEqual(massimo_da_pagare(-50, 10, cfg()), 0)


def _dm(mercato, usati=(), nuovi=(), venduti=(), spariti=()):
    dm = DatiMercato(mercato)
    dm.stats = {"usato": statistiche(list(usati)), "nuovo": statistiche(list(nuovi))}
    dm.venduti = {"usato": list(venduti), "nuovo": []}
    dm.spariti = {"usato": list(spariti), "nuovo": []}
    return dm


class TestValutazione(unittest.TestCase):
    def test_fonte_priorita(self):
        c = cfg()
        dm = _dm("EBAY_DE", usati=[200] * 10, venduti=[150, 160, 170])
        s = stima_mercato(dm, "usato", "M", c)
        self.assertEqual(s.rif_totale, 160)
        self.assertIn("venduti", s.fonte)
        dm = _dm("EBAY_DE", usati=[200] * 10, spariti=[100, 100, 100])
        self.assertEqual(stima_mercato(dm, "usato", "M", c).rif_totale, 95)
        dm = _dm("EBAY_DE", usati=[200] * 10)
        self.assertEqual(stima_mercato(dm, "usato", "M", c).rif_totale, 170)

    def test_usato_stimato_dal_nuovo(self):
        c = cfg()
        s = stima_mercato(_dm("EBAY_IT", nuovi=[400] * 5), "usato", "M", c)
        self.assertEqual(s.fiducia, "bassa")
        self.assertAlmostEqual(s.rif_totale, 400 * 0.85 * 0.55, places=1)

    def _ris(self, qta=1, cond="usato", de=(), it=()):
        r = Riga(1, "", "cilindro R90", qta, cond)
        ris = RisultatoRiga(r, crea_ricerca("", "cilindro R90", Dizionario()))
        ris.mercati = {"EBAY_DE": _dm("EBAY_DE", usati=de), "EBAY_IT": _dm("EBAY_IT", usati=it)}
        return ris

    def test_mercato_migliore_e_differenza(self):
        v = valuta(self._ris(de=[300] * 10, it=[200] * 10), cfg())
        self.assertEqual(v.migliore, "EBAY_DE")
        self.assertAlmostEqual(v.diff_de_it_pct, 50, places=1)

    def test_spedizione_verso_germania_puo_far_vincere_italia(self):
        c = cfg()
        c.imposta("spedizione_de", "X", 120)
        ris = self._ris(de=[310] * 10, it=[300] * 10)
        ris.ricerca.classe = "X"
        self.assertEqual(valuta(ris, c).migliore, "EBAY_IT")

    def test_pezzi_uguali_e_blocco(self):
        v = valuta(self._ris(qta=5, de=[200] * 10), cfg())
        self.assertEqual(len(v.probabilita), 5)
        self.assertGreater(v.probabilita[0], v.probabilita[4])
        v = valuta(self._ris(de=[20] * 10), cfg())
        self.assertTrue(v.blocco)
        self.assertEqual(v.atteso_netto, 0)

    def test_nessun_dato(self):
        v = valuta(self._ris(), cfg())
        self.assertIsNone(v.migliore)
        self.assertEqual(v.max_riga, 0)

    def test_riepilogo(self):
        c = cfg()
        a, b = self._ris(qta=2, de=[300] * 10), self._ris(de=[20] * 10)
        valuta(a, c)
        valuta(b, c)
        r = riepiloga([a, b], c, costi_fissi=0)
        self.assertEqual(r.pezzi, 3)
        self.assertEqual(r.in_blocco, 1)
        self.assertGreater(r.massimo, 0)
        self.assertLess(r.offerta_apertura, r.massimo)
        self.assertGreater(r.utile_all_apertura, r.utile_al_massimo)


class TestConfig(unittest.TestCase):
    def test_valori_errati(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.ini")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("[vendita]\nroi_obiettivo_pct = tanto\n")
            with self.assertRaises(ErroreConfig) as e:
                Config(p)
            self.assertIn("roi_obiettivo_pct", str(e.exception))
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("[vendita]\nprofilo = boh\n")
            with self.assertRaises(ErroreConfig):
                Config(p)

    def test_virgola_decimale(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.ini")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("[vendita]\nfattore_prezzo_venduto = 0,8 ; commento\n")
            self.assertEqual(Config(p).f("vendita", "fattore_prezzo_venduto"), 0.8)


if __name__ == "__main__":
    unittest.main()
