import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from boxerstock.analisi import DatiMercato, RisultatoRiga, statistiche  # noqa: E402
from boxerstock.config import Config, ErroreConfig  # noqa: E402
from boxerstock.dizionario import Dizionario  # noqa: E402
from boxerstock.economia import (commissione, costi_unitari, iva_lotto, massimo_da_pagare, percentile,  # noqa: E402
                                 riepiloga, stima_mercato, utile, valuta)
from boxerstock.stati import STATI  # noqa: E402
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


def _dm(mercato, usati=(), nuovi=(), venduti=(), spariti=(), stato="funzionante", generici=(), **per_stato):
    """usati = annunci attivi nello stato indicato; generici = venduti senza stato;
    per_stato = annunci attivi di altri stati (es. revisionato=[...])."""
    dm = DatiMercato(mercato)
    attivi = {st: [] for st in STATI}
    attivi[stato] = list(usati)
    attivi["nuovo"] = list(nuovi)
    for k, v in per_stato.items():
        attivi[k] = list(v)
    dm.stats = {st: statistiche(v) for st, v in attivi.items()}
    dm.venduti = {st: [] for st in STATI}
    dm.venduti[stato] = list(venduti)
    dm.venduti["usato"] = list(generici)
    dm.spariti = {st: [] for st in STATI}
    dm.spariti[stato] = list(spariti)
    return dm


class TestValutazione(unittest.TestCase):
    def test_fonte_priorita(self):
        c = cfg()
        dm = _dm("EBAY_DE", usati=[200] * 10, venduti=[150, 160, 170])
        s = stima_mercato(dm, "funzionante", "M", c)
        self.assertEqual(s.rif_totale, 160)
        self.assertIn("venduti", s.fonte)
        self.assertEqual(s.fiducia, "alta")
        dm = _dm("EBAY_DE", usati=[200] * 10, spariti=[100, 100, 100])
        self.assertEqual(stima_mercato(dm, "funzionante", "M", c).rif_totale, 95)
        dm = _dm("EBAY_DE", usati=[200] * 10)
        self.assertEqual(stima_mercato(dm, "funzionante", "M", c).rif_totale, 170)
        # "usato" generico vale come funzionante
        self.assertEqual(stima_mercato(dm, "usato", "M", c).rif_totale, 170)

    def test_stato_stimato_da_altri_stati(self):
        c = cfg()
        s = stima_mercato(_dm("EBAY_IT", nuovi=[400] * 5), "funzionante", "M", c)
        self.assertEqual(s.fiducia, "bassa")
        self.assertAlmostEqual(s.rif_totale, 400 * 0.85 / 1.8, places=1)
        s = stima_mercato(_dm("EBAY_IT", usati=[200] * 10), "da_revisionare", "M", c)
        self.assertAlmostEqual(s.rif_totale, 200 * 0.85 * 0.55, places=1)
        self.assertEqual(s.fiducia, "media")  # un livello sotto "alta"
        self.assertIn("stimato da funzionante", s.fonte)

    def test_stati_separati(self):
        """Gli annunci revisionati non alzano il prezzo di un pezzo da revisionare."""
        c = cfg()
        dm = _dm("EBAY_DE", usati=[150] * 6, stato="da_revisionare", revisionato=[600] * 6)
        self.assertAlmostEqual(stima_mercato(dm, "da_revisionare", "M", c).rif_totale, 150 * 0.85, places=1)
        self.assertAlmostEqual(stima_mercato(dm, "revisionato", "M", c).rif_totale, 600 * 0.85, places=1)

    def test_percentili_venduti_senza_stato(self):
        c = cfg()
        v = [743, 728, 566, 491, 426, 417, 328, 289, 185]
        self.assertEqual(percentile(v, 25), 328)
        self.assertEqual(percentile(v, 50), 426)
        self.assertEqual(percentile(v, 75), 566)
        self.assertAlmostEqual(percentile([100, 200], 50), 150)
        dm = _dm("EBAY_IT", generici=v)
        self.assertEqual(stima_mercato(dm, "da_revisionare", "M", c).rif_totale, 328)
        self.assertEqual(stima_mercato(dm, "funzionante", "M", c).rif_totale, 426)
        self.assertEqual(stima_mercato(dm, "revisionato", "M", c).rif_totale, 566)
        self.assertIn("25° percentile", stima_mercato(dm, "da_revisionare", "M", c).fonte)
        # sotto il minimo (5) non si usano i percentili: valgono come funzionante
        dm = _dm("EBAY_IT", generici=[300, 400, 500])
        self.assertEqual(stima_mercato(dm, "funzionante", "M", c).rif_totale, 400)
        self.assertAlmostEqual(stima_mercato(dm, "da_revisionare", "M", c).rif_totale, 400 * 0.55, places=1)

    def _ris(self, qta=1, cond="", de=(), it=(), descr="albero a camme R90"):
        r = Riga(1, "", descr, qta, cond)
        ris = RisultatoRiga(r, crea_ricerca("", descr, Dizionario(), stato=cond))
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


BING = "coppia Bing 64/32/2030 + 64/32/2040 R65, da revisionare, completa, pistoni di ricambio inclusi"
VENDUTI_BING = [743, 728, 566, 491, 426, 417, 328, 289, 185]


def cfg_rev():
    c = cfg()
    c.imposta("revisione", "attiva", "si")
    return c


class TestRevisione(unittest.TestCase):
    def _ris(self, descr, generici=(), **attivi):
        r = Riga(1, "", descr, 1, "")
        ric = crea_ricerca("", descr, Dizionario())
        ris = RisultatoRiga(r, ric)
        ris.mercati = {m: _dm(m, generici=generici, **attivi) for m in ("EBAY_DE", "EBAY_IT")}
        return ris

    def test_costo_revisione_coppia(self):
        c = cfg_rev()
        self.assertEqual(c.costo_revisione("carburatore"), (25, 1.5, 25 + 1.5 * 35))
        self.assertIsNone(c.costo_revisione("frecce"))
        v = valuta(self._ris(BING, generici=VENDUTI_BING), c)
        self.assertEqual(v.stato, "da_revisionare")
        self.assertEqual(v.unita, "coppia")
        self.assertIsNotNone(v.revisione)
        self.assertAlmostEqual(v.revisione.costo_revisione_unit, 2 * (25 + 1.5 * 35))

    def test_conviene_revisionare(self):
        c = cfg_rev()
        c.imposta("revisione", "tariffa_oraria", 10)
        ris = self._ris("pinza freno R90S da revisionare", usati=[40] * 8, stato="da_revisionare",
                        revisionato=[200] * 8)
        v = valuta(ris, c)
        self.assertEqual(v.scelto, "revisionato")
        self.assertGreater(v.revisione.max_riga, v.cosi.max_riga)
        self.assertEqual(v.max_riga, v.revisione.max_riga)
        self.assertTrue(any("conviene revisionarlo" in n for n in v.note))

    def test_non_revisionabile_e_nuovo(self):
        c = cfg_rev()
        v = valuta(self._ris("frecce R65 da revisionare", usati=[30] * 8, stato="da_revisionare"), c)
        self.assertIsNone(v.revisione)
        v = valuta(self._ris("carburatore R100 nuovo NOS", nuovi=[300] * 8), c)
        self.assertEqual(v.stato, "nuovo")
        self.assertIsNone(v.revisione)

    def test_revisione_spenta_per_default(self):
        """Finché i pezzi non sono in officina non si sa cosa c'è da fare: niente scenario se non lo chiedi."""
        c = cfg()
        v = valuta(self._ris(BING, generici=VENDUTI_BING), c)
        self.assertIsNone(v.revisione)
        ris = self._ris(BING, generici=VENDUTI_BING)
        ris.riga.revisione = 155.0  # chiesto per questa riga
        self.assertIsNotNone(valuta(ris, c).revisione)

    def test_taratura_bing(self):
        """Il caso reale: 9 coppie Bing 64/32 vendute, lotto da revisionare a 249 €."""
        c = cfg_rev()
        ris = self._ris(BING, generici=VENDUTI_BING)
        ris.riga.revisione = 265.0  # costo usato nella prima prova
        v = valuta(ris, c)
        self.assertEqual(v.scelto, "cosi")
        self.assertEqual(v.cosi.stima.rif_totale, 328)  # 25° percentile
        self.assertEqual(v.revisione.stima.rif_totale, 566)  # 75° percentile
        r = riepiloga([ris], c, 0, prezzo_richiesto=249)
        self.assertAlmostEqual(r.massimo, 136, delta=2)  # ROI 30%
        self.assertAlmostEqual(r.offerta_apertura, 95, delta=2)  # 70%
        self.assertLess(r.utile_al_richiesto, 0)
        # con i vecchi valori (ROI 40%, apertura 60%) era 124 / 75
        c.imposta("vendita", "roi_obiettivo_pct", 40)
        c.imposta("vendita", "offerta_apertura_pct", 60)
        valuta(ris, c)
        r = riepiloga([ris], c, 0, prezzo_richiesto=249)
        self.assertAlmostEqual(r.massimo, 124, delta=2)
        self.assertAlmostEqual(r.offerta_apertura, 75, delta=2)

    def test_taratura_bing_con_revisionati(self):
        """743 e 728 € segnati come revisionati: il lotto R65 conviene revisionarlo."""
        c = cfg_rev()
        ris = self._ris(BING, generici=[566, 491, 426, 417, 328, 289, 185])
        for dm in ris.mercati.values():
            dm.venduti["revisionato"] = [743, 728]
        v = valuta(ris, c)
        self.assertAlmostEqual(v.cosi.stima.rif_totale, 308.5)
        self.assertAlmostEqual(v.revisione.stima.rif_totale, 735.5)
        self.assertEqual(v.scelto, "revisionato")
        r = riepiloga([ris], c, 0, prezzo_richiesto=249)
        self.assertAlmostEqual(r.massimo, 215, delta=2)  # revisione 50 € + 3 ore a coppia = 155 €
        self.assertAlmostEqual(r.offerta_apertura, 151, delta=2)
        self.assertAlmostEqual(v.revisione.costo_revisione_unit, 155)

    def test_revisione_scritta_nella_riga(self):
        """Ogni lotto è un caso a parte: il costo nella riga vince su config.ini; 'no' la esclude."""
        c = cfg_rev()
        ris = self._ris(BING, generici=[566, 491, 426, 417, 328, 289, 185])
        for dm in ris.mercati.values():
            dm.venduti["revisionato"] = [743, 728]
        ris.riga.revisione = 50.0  # solo ricambi: il tuo lavoro non contato
        v = valuta(ris, c)
        self.assertEqual(v.revisione.costo_revisione_unit, 50)
        self.assertAlmostEqual(riepiloga([ris], c).massimo, 287, delta=2)
        ris.riga.revisione = -1.0
        v = valuta(ris, c)
        self.assertIsNone(v.revisione)
        self.assertEqual(v.scelto, "cosi")
        self.assertAlmostEqual(riepiloga([ris], c).massimo, 127, delta=2)


class TestVendutoInvenduto(unittest.TestCase):
    def _ris(self, venduti, invenduti, ka=()):
        r = Riga(1, "", "coppia carburatori Bing 64/32 R75/5", 1, "")
        ris = RisultatoRiga(r, crea_ricerca("", r.descrizione, Dizionario()))
        for m in ("EBAY_DE", "EBAY_IT"):
            dm = _dm(m, venduti=venduti)
            dm.invenduti = {st: [] for st in STATI}
            dm.invenduti["funzionante"] = list(invenduti)
            ris.mercati[m] = dm
        ris.kleinanzeigen = {"funzionante": list(ka)}
        return ris

    def test_percentuale_reale_di_venduto(self):
        c = cfg()
        v = valuta(self._ris([400] * 3, [500] * 7), c)  # 3 venduti su 10 conclusi
        self.assertAlmostEqual(v.probabilita[0], 0.3)
        self.assertTrue(any("30%" in n and "3 su 10" in n for n in v.note))
        self.assertTrue(any("invenduti: 7" in n for n in v.note))
        v2 = valuta(self._ris([400] * 9, [500] * 1), c)  # 90% venduto
        self.assertAlmostEqual(v2.probabilita[0], 0.9)

    def test_pochi_conclusi_o_senza_invenduti(self):
        c = cfg()
        v = valuta(self._ris([400] * 3, [500]), c)  # 4 conclusi < 5: stima
        self.assertAlmostEqual(v.probabilita[0], 0.85)
        v = valuta(self._ris([400] * 6, []), c)
        self.assertTrue(any("INVENDUTI" in n for n in v.note))

    def test_kleinanzeigen(self):
        c = cfg()
        v = valuta(self._ris([700] * 6, [], ka=[250, 260, 300]), c)
        nota = [n for n in v.note if n.startswith("Kleinanzeigen")]
        self.assertEqual(len(nota), 1)
        self.assertIn("mediano 260", nota[0])
        self.assertIn("in Germania si trova anche sotto il tuo massimo", nota[0])
        v = valuta(self._ris([400] * 6, [], ka=[390, 400]), c)
        self.assertIn("non lo compri", [n for n in v.note if n.startswith("Kleinanzeigen")][0])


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
