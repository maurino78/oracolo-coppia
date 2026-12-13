import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from boxerstock.dizionario import Dizionario, lati_in, plurale_it  # noqa: E402
from boxerstock.ricerca import crea_ricerca  # noqa: E402
from boxerstock.testo import (Modello, codice_spaziato, euro, normalizza, numero, pulisci_codice,  # noqa: E402
                              titolo_ha_codice, titolo_ha_modello, trova_modelli)

DIZ = Dizionario()


class TestCodici(unittest.TestCase):
    def test_pulisci(self):
        self.assertEqual(pulisci_codice("11 12 1 335 060"), "11121335060")
        self.assertEqual(pulisci_codice("11.12.1.335.060"), "11121335060")
        self.assertEqual(pulisci_codice("abc"), "")
        self.assertEqual(pulisci_codice("123"), "")

    def test_spaziato(self):
        self.assertEqual(codice_spaziato("11121335060"), "11 12 1 335 060")

    def test_codice_nel_titolo(self):
        c = "11121335060"
        self.assertTrue(titolo_ha_codice("BMW Zylinder 11121335060", c))
        self.assertTrue(titolo_ha_codice("BMW Zylinder 11 12 1 335 060", c))
        self.assertTrue(titolo_ha_codice("Zylinder 11-12-1-335-060 R90", c))
        self.assertTrue(titolo_ha_codice("Zylinder 1335060 R90", c), "ultime 7 cifre")
        # un modello subito prima del codice non deve 'mangiarlo' (bug della prima prova)
        self.assertTrue(titolo_ha_codice("Cilindro BMW R90/6 11121335060", c))
        self.assertFalse(titolo_ha_codice("BMW Zylinder 111213350601", c), "codice più lungo")
        self.assertFalse(titolo_ha_codice("BMW Zylinder 11121335061", c))


class TestModelli(unittest.TestCase):
    def test_trova(self):
        self.assertEqual(trova_modelli("BMW R90/6")[0], Modello("90", "6", None))
        self.assertEqual(trova_modelli("BMW R 100 RS")[0], Modello("100", None, "rs"))
        self.assertEqual(trova_modelli("R80G/S")[0], Modello("80", None, "gs"))
        self.assertEqual(trova_modelli("r90s")[0], Modello("90", None, "s"))

    def test_r90_non_trova_r900(self):
        self.assertEqual(trova_modelli("BMW R900RT Zylinder"), [])
        self.assertEqual(trova_modelli("BMW R1100RS"), [])
        self.assertFalse(titolo_ha_modello("BMW R900RT", [Modello("90")]))

    def test_intervallo(self):
        nums = {m.num for m in trova_modelli("Ventildeckel BMW R45 - R100")}
        self.assertTrue({"45", "60", "75", "90", "100"} <= nums)

    def test_compatibilita(self):
        self.assertTrue(titolo_ha_modello("BMW R90S Zylinder", [Modello("90")]))
        self.assertTrue(titolo_ha_modello("BMW R 90 /6", [Modello("90", "6")]))
        self.assertFalse(titolo_ha_modello("BMW R90/6", [Modello("90", None, "s")]))
        self.assertFalse(titolo_ha_modello("BMW R75/5", [Modello("90")]))


class TestTesto(unittest.TestCase):
    def test_normalizza(self):
        self.assertEqual(normalizza("Ölwanne STÖẞEL"), "olwanne stossel")
        self.assertEqual(normalizza("  Zylinder,  links! "), "zylinder links")

    def test_numero(self):
        self.assertEqual(numero("12,50"), 12.5)
        self.assertEqual(numero("1.234,5"), 1234.5)
        self.assertEqual(numero("7"), 7.0)
        with self.assertRaises(ValueError):
            numero("abc")

    def test_euro(self):
        self.assertEqual(euro(1234.4), "1.234 €")
        self.assertEqual(euro(12.5, 2), "12,50 €")
        self.assertEqual(euro(None), "–")


class TestDizionario(unittest.TestCase):
    def test_plurali(self):
        self.assertEqual(plurale_it("cilindro"), "cilindri")
        self.assertEqual(plurale_it("pompa"), "pompe")
        self.assertEqual(plurale_it("parafango"), "parafanghi")
        self.assertEqual(plurale_it("manubrio"), "manubri")

    def test_cerca(self):
        for testo, atteso in [("cilindri R100", "cilindro"), ("Albero a camme R80", "albero a camme"),
                              ("coppa olio R75/5", "coppa olio"), ("testate R90S", "testata"),
                              ("pompa freno r90s", "pompa freno"), ("frecce R65", "freccia"),
                              ("paraolio albero motore R100", "paraolio"),
                              ("guarnizione testata R90", "guarnizione testata"),
                              ("cavo frizione R80", "cavo frizione"), ("ruota anteriore R100", "ruota anteriore")]:
            v, _ = DIZ.cerca(testo)
            self.assertIsNotNone(v, testo)
            self.assertEqual(v.nome, atteso, testo)

    def test_query_tedesca_con_umlaut(self):
        v, _ = DIZ.cerca("coppa olio")
        self.assertEqual(v.query_de(), "Ölwanne")
        self.assertIn("oelwanne", v.tedesco)  # variante 'oe' riconosciuta nei titoli

    def test_lati(self):
        self.assertEqual(lati_in("testata sinistra R90S"), ["sinistro"])
        self.assertEqual(lati_in("pedane anteriori"), ["anteriore"])


class TestFiltroTitoli(unittest.TestCase):
    def ok(self, ric, titolo):
        return ric.valuta_titolo(titolo).ok

    def test_cilindro_per_descrizione(self):
        r = crea_ricerca("", "cilindro R90", DIZ)
        self.assertEqual(r.query("EBAY_DE"), ["BMW R90 Zylinder"])
        self.assertEqual(r.query("EBAY_IT"), ["BMW R90 cilindro"])
        self.assertTrue(self.ok(r, "BMW R90/6 Zylinder"))
        self.assertTrue(self.ok(r, "Zylinder BMW R 90 S rechts"))
        self.assertTrue(self.ok(r, "Cilindri BMW R90"))
        self.assertFalse(self.ok(r, "BMW R90 Zylinderkopf"), "testata, non cilindro")
        self.assertFalse(self.ok(r, "BMW R90 Zylinder Kopf"), "con testata")
        self.assertFalse(self.ok(r, "BMW R900RT Zylinder"), "modello sbagliato")
        self.assertFalse(self.ok(r, "BMW R90 Zylinderfußdichtung"), "guarnizione")
        self.assertFalse(self.ok(r, "Dichtung Zylinder BMW R90"), "guarnizione")
        self.assertFalse(self.ok(r, "BMW R90 Hauptbremszylinder"), "pompa freno")
        self.assertFalse(self.ok(r, "Suche Zylinder BMW R90"), "annuncio di ricerca")
        self.assertFalse(self.ok(r, "Schrauben Zylinder BMW R90"), "viti")

    def test_bmw_non_obbligatorio_se_c_e_il_modello(self):
        r = crea_ricerca("", "cilindro R90", DIZ)
        self.assertTrue(self.ok(r, "Zylinder R90/6 1975"))

    def test_senza_modello_serve_bmw(self):
        r = crea_ricerca("", "carburatore", DIZ)
        self.assertTrue(self.ok(r, "Bing Vergaser BMW"))
        self.assertFalse(self.ok(r, "Bing Vergaser Zündapp"))

    def test_lato(self):
        r = crea_ricerca("", "testata sinistra R90S", DIZ)
        self.assertTrue(r.valuta_titolo("BMW R90S Zylinderkopf links").lato_certo)
        self.assertFalse(self.ok(r, "BMW R90S Zylinderkopf rechts"))
        es = r.valuta_titolo("BMW R90S Zylinderkopf")
        self.assertTrue(es.ok)
        self.assertFalse(es.lato_certo)

    def test_coppia(self):
        # gli ammortizzatori si vendono in coppia: un singolo non vale per la coppia e viceversa
        r = crea_ricerca("", "ammortizzatore R100", DIZ)
        self.assertEqual(r.unita, "coppia")
        self.assertEqual(r.valuta_titolo("BMW R100 Federbeine Paar").unita, "coppia")
        self.assertEqual(r.valuta_titolo("BMW R100 Federbein links und rechts").unita, "coppia")
        self.assertEqual(r.valuta_titolo("BMW R100 Federbein").unita, "pezzo")
        r = crea_ricerca("", "ammortizzatore singolo R100", DIZ, unita="pezzo")
        self.assertEqual(r.unita, "pezzo")
        # un lato o un codice = pezzo singolo
        self.assertEqual(crea_ricerca("", "testata sinistra R90S", DIZ).unita, "pezzo")
        self.assertEqual(crea_ricerca("11121335060", "cilindro", DIZ).unita, "pezzo")
        self.assertEqual(crea_ricerca("", "albero a camme R100", DIZ).unita, "pezzo")

    def test_codice_o_lato_ma_coppia(self):
        """Codice o lato = pezzo singolo, TRANNE con due codici/sigle diverse o entrambi i lati."""
        d = DIZ
        # pezzo singolo
        self.assertEqual(crea_ricerca("11121335060", "cilindro R90/6", d).unita, "pezzo")
        self.assertEqual(crea_ricerca("", "testata sinistra R90S", d).unita, "pezzo")
        self.assertEqual(crea_ricerca("", "carburatore Bing 64/32/2030 R65", d).unita, "pezzo")
        # due sigle o due codici diversi
        self.assertEqual(crea_ricerca("", "Bing 64/32/9 + 64/32/10 R75/5", d).unita, "coppia")
        self.assertEqual(crea_ricerca("", "carburatore sinistro 64/32/2030 e 64/32/2040 R65", d).unita, "coppia")
        self.assertEqual(crea_ricerca("11121335060", "cilindri + 11 12 1 335 059 R90/6", d).unita, "coppia")
        # entrambi i lati
        for descr in ("testata destra e sinistra R90S", "testate dx+sx R100", "testate sx/dx R100",
                      "cilindri links+rechts R90", "collettori L/R R90S", "testate li./re. R100"):
            self.assertEqual(crea_ricerca("", descr, d).unita, "coppia", descr)
        # Paar / Satz / coppia anche con codice o lato
        for cod, descr in (("11121335060", "cilindri Paar"), ("11121335060", "cilindri Satz"),
                           ("11121335060", "coppia cilindri"), ("", "testata sinistra R90S Paar")):
            self.assertEqual(crea_ricerca(cod, descr, d).unita, "coppia", descr)
        # Satz di un pezzo che non va in coppia = set
        self.assertEqual(crea_ricerca("", "frecce Satz R65", d).unita, "set")

    def test_titoli_coppia(self):
        r = crea_ricerca("11121335060", "cilindro R90/6", DIZ)
        u = lambda t: r.valuta_titolo(t).unita  # noqa: E731
        self.assertEqual(u("BMW Zylinder 11121335060"), "pezzo")
        self.assertEqual(u("BMW Zylinder 11121335060 links"), "pezzo")
        self.assertEqual(u("BMW Zylinder 11121335060 links+rechts"), "coppia")
        self.assertEqual(u("BMW Zylinder 11121335060 L/R"), "coppia")
        self.assertEqual(u("BMW Zylinder 11121335060 + 11121335059"), "coppia")
        self.assertEqual(u("BMW Zylinder 11121335060 Satz"), "coppia")
        self.assertEqual(u("BMW Zylinder 11121335060 Paar"), "coppia")
        r = crea_ricerca("", "coppia carburatori Bing 64/32 R75", DIZ)
        self.assertEqual(r.valuta_titolo("BMW R75/5 Vergaser 64/32/9 64/32/10").unita, "coppia")
        self.assertEqual(r.valuta_titolo("BMW R75/5 Vergaser 64/32/9 rechts").unita, "pezzo")
        self.assertEqual(r.valuta_titolo("BMW R75/5 Vergaser rechts links").unita, "coppia")

    def test_sigle_bing(self):
        r = crea_ricerca("", "coppia Bing 64/32/2030 + 64/32/2040 R65, da revisionare, completa, "
                             "pistoni di ricambio inclusi", DIZ)
        self.assertEqual(r.voce.nome, "carburatore")
        self.assertEqual(r.unita, "coppia")
        self.assertEqual(r.stato, "da_revisionare")
        self.assertEqual(r.sigle, ["64/32/2030", "64/32/2040"])
        self.assertEqual(r.chiave_venduti, "v:carburatore")
        self.assertEqual(r.valuta_titolo("BMW R65 Bing Vergaser Paar 64/32/2030 64/32/2040").unita, "coppia")
        self.assertFalse(r.valuta_titolo("BMW R65 Bing Vergaser 64/26 Paar").ok)
        self.assertTrue(r.venduto_compatibile("coppia carburatori Bing 64/32", "coppia"))
        self.assertFalse(r.venduto_compatibile("coppia carburatori Bing 64/32", "pezzo"))
        self.assertFalse(r.venduto_compatibile("coppia carburatori Bing 64/26", "coppia"))
        self.assertFalse(r.venduto_compatibile("coppia carburatori Bing R100RS", "coppia"))
        self.assertTrue(r.venduto_compatibile("coppia carburatori Bing", "coppia"))

    def test_sigle(self):
        from boxerstock.testo import sigle, sigle_compatibili
        self.assertEqual(sigle("Bing 64/32/2030 R65"), ["64/32/2030"])
        self.assertEqual(sigle("BMW R90/6 Zylinder"), [])
        self.assertTrue(sigle_compatibili("64/32", "64/32/2030"))
        self.assertFalse(sigle_compatibili("64/32/9", "64/32/2030"))

    def test_parola_di_esclusione_che_e_il_pezzo(self):
        r = crea_ricerca("", "guarnizione testata R100", DIZ)
        self.assertTrue(self.ok(r, "BMW R100 Zylinderkopfdichtung"))

    def test_carburatore_esclude_ricambi_del_carburatore(self):
        r = crea_ricerca("", "carburatore R100", DIZ)
        self.assertTrue(self.ok(r, "BMW R100 Bing Vergaser 64/32"))
        self.assertFalse(self.ok(r, "BMW R100 Vergaser Schwimmer"))
        self.assertFalse(self.ok(r, "BMW R100 Vergaser Düsennadel"))

    def test_per_codice(self):
        r = crea_ricerca("11121335060", "cilindro", DIZ)
        self.assertEqual(r.query("EBAY_DE"), ["11121335060", "11 12 1 335 060"])
        self.assertTrue(self.ok(r, "Zylinder 11 12 1 335 060"))
        self.assertFalse(self.ok(r, "Zylinder BMW R90"))
        self.assertFalse(self.ok(r, "Zylinderfußdichtung passend 11121335060"))
        self.assertTrue(self.ok(r, "Zylinder 11121335060 defekt"))  # accettato, ma come "da revisionare"
        self.assertFalse(self.ok(r, "Suche Zylinder 11121335060"))

    def test_pezzo_sconosciuto(self):
        r = crea_ricerca("", "portatarga luminoso epoca R60/5", DIZ)
        r2 = crea_ricerca("", "aggeggio strano R60/5", DIZ)
        self.assertIsNone(r2.voce)
        self.assertIn("aggeggio", r2.parole_libere)
        self.assertTrue(any("dizionario" in a for a in r2.avvisi))
        self.assertIsNotNone(r.voce)



class TestEsclusioniCheSonoIlPezzo(unittest.TestCase):
    def test_ammortizzatore_non_escluso_da_feder(self):
        r = crea_ricerca("", "ammortizzatore R100", DIZ)
        self.assertTrue(r.valuta_titolo("BMW R100 Federbein hinten").ok)
        self.assertFalse(r.valuta_titolo("BMW R100 Lenkungsdämpfer").ok)

    def test_cambio_non_esclude_original(self):
        r = crea_ricerca("", "cambio R100", DIZ)
        self.assertTrue(r.valuta_titolo("BMW R100 Getriebe original").ok)
        self.assertFalse(r.valuta_titolo("BMW R100 Getriebe Öl").ok)


if __name__ == "__main__":
    unittest.main()
