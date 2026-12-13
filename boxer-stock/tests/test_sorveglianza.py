"""Sorveglianza quotidiana: siti europei, filtro boxer 2 valvole, valute, dogana, archivio, mail, orari."""

import glob
import io
import os
import shutil
import smtplib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta

QUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, QUI)

from boxerstock import cli  # noqa: E402
from boxerstock import pianifica as pf  # noqa: E402
from boxerstock import posta  # noqa: E402
from boxerstock import sorveglianza as sv  # noqa: E402
from boxerstock.config import Config  # noqa: E402
from boxerstock.demo_sorveglia import http_finto_sorveglia  # noqa: E402
from boxerstock.dizionario import Dizionario  # noqa: E402
from boxerstock.ebay import ClientEbay  # noqa: E402
from boxerstock.storico import Storico  # noqa: E402

ADESSO = datetime(2026, 12, 13, 7, 0, 0)


def cs_vuota(**sezioni):
    cs = sv.ConfigSorveglia(None)
    for sez, valori in sezioni.items():
        for k, v in valori.items():
            cs.cp.set(sez, k, str(v))
    return cs


class TestSiti(unittest.TestCase):
    def test_tutti_i_siti_europei_della_browse_api(self):
        mercati = {s.mercato for s in sv.SITI.values()}
        self.assertEqual(mercati, {"EBAY_DE", "EBAY_AT", "EBAY_CH", "EBAY_IT", "EBAY_FR", "EBAY_BE", "EBAY_NL",
                                   "EBAY_ES", "EBAY_PL", "EBAY_GB", "EBAY_IE"})
        # il Belgio in entrambe le lingue
        self.assertEqual({s.accetta for s in sv.SITI.values() if s.mercato == "EBAY_BE"}, {"nl-BE", "fr-BE"})
        self.assertEqual(len(cs_vuota().siti()), 12)

    def test_spegnere_un_sito(self):
        cs = cs_vuota(siti={"PL": "no", "GB": "no"})
        codici = [s.codice for s in cs.siti()]
        self.assertNotIn("PL", codici)
        self.assertNotIn("GB", codici)
        self.assertIn("DE", codici)

    def test_modello_ini_ha_tutti_i_siti(self):
        cs = sv.ConfigSorveglia(os.path.join(QUI, "sorveglia_esempio.ini"))
        self.assertEqual(len(cs.siti()), 12)
        self.assertEqual(cs.s("mail", "mittente"), "")  # da riempire a mano
        self.assertEqual(cs.s("orari", "orari"), "07:00")

    def test_ricerche_per_lingua(self):
        ricerche, avvisi = sv.leggi_ricerche(os.path.join(QUI, "sorveglia_ricerche.csv"))
        self.assertEqual(avvisi, [])
        for s in sv.SITI.values():
            proprie = [r for r in sv.ricerche_per_sito(ricerche, s) if r.lingua == s.lingua]
            self.assertTrue(proprie, "nessuna ricerca nella lingua di " + s.nome)
        self.assertTrue(all(len(r.query) <= 100 for r in ricerche))

    def test_ricerca_troppo_lunga(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "r.csv")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("lingua;tipo;query\nde;modelli;" + "x" * 101 + "\nxx;modelli;BMW R100\nde;lotto;BMW Konvolut\n")
            ricerche, avvisi = sv.leggi_ricerche(p)
            self.assertEqual(len(ricerche), 1)
            self.assertEqual(len(avvisi), 2)
        finally:
            shutil.rmtree(d)


class TestFiltro(unittest.TestCase):
    def test_tiene_i_2_valvole(self):
        for t in ("BMW R100RS Tank", "R80/7 Vergaser links", "BMW R 75/5 Zylinder", "BMW Zweiventiler Boxer Tank",
                  "BMW airhead boxer seat", "Bing 64/32 BMW R65", "BMW /5 Schutzblech"):
            self.assertTrue(sv.e_boxer_2v(t)[0], t)

    def test_scarta_le_altre(self):
        for t in ("BMW K100 RS Auspuff", "BMW R1100GS Vergaser", "BMW R18 Classic Sitzbank", "BMW E30 Motorhaube",
                  "BMW R1200GS Boxer Tank", "Honda CB750 Vergaser", "BMW F650 Tank"):
            self.assertFalse(sv.e_boxer_2v(t)[0], t)

    def test_lotti(self):
        self.assertTrue(sv.e_lotto("Konvolut BMW Boxer Teile"))
        self.assertTrue(sv.e_lotto("BMW Werkstattauflösung R80"))
        self.assertTrue(sv.e_lotto("BMW R100 job lot spares"))
        self.assertFalse(sv.e_lotto("BMW R100 lot de 2 bougies"))
        self.assertTrue(sv.e_boxer_2v("Konvolut BMW Boxer Teile", "lotto")[0])
        self.assertFalse(sv.e_boxer_2v("Konvolut BMW Boxer Teile", "modelli")[0])


class TestPrezzi(unittest.TestCase):
    def test_valute(self):
        cs = cs_vuota()
        self.assertEqual(sv._importo({"value": "100", "currency": "GBP"}, cs)[0], 117.0)
        self.assertEqual(sv._importo({"value": "100", "currency": "EUR"}, cs)[0], 100.0)
        self.assertIsNone(sv._importo({"value": "100", "currency": "USD"}, cs)[0])
        cs = cs_vuota(cambi={"GBP": "1,2"})
        self.assertEqual(sv._importo({"value": "10", "currency": "GBP"}, cs)[0], 12.0)

    def _it(self, **k):
        it = {"itemId": "v1|1|0", "title": "BMW R100 Tank", "price": {"value": "200", "currency": "CHF"},
              "shippingOptions": [{"shippingCost": {"value": "20", "currency": "CHF"}}],
              "itemLocation": {"country": "CH"}, "buyingOptions": ["FIXED_PRICE"],
              "itemEndDate": "2026-12-20T10:00:00.000Z", "itemOriginDate": "2026-12-12T10:00:00.000Z"}
        it.update(k)
        return it

    def test_dogana_fuori_ue(self):
        cs = cs_vuota()
        t = sv.da_summary(self._it(), sv.SITI["CH"], cs)
        sv.completa_costi(t, cs)
        self.assertEqual(t.prezzo, 212.0)
        self.assertEqual(t.spedizione, 21.2)
        self.assertAlmostEqual(t.dogana, round(233.2 * 0.22 + 15, 2))
        self.assertAlmostEqual(t.totale, round(233.2 + t.dogana, 2))

    def test_ue_senza_dogana_e_spedizione_stimata(self):
        cs = cs_vuota()
        t = sv.da_summary(self._it(price={"value": "50", "currency": "EUR"}, shippingOptions=[],
                                   itemLocation={"country": "DE"}), sv.SITI["DE"], cs)
        sv.completa_costi(t, cs)
        self.assertEqual(t.dogana, 0)
        self.assertIsNone(t.spedizione)
        self.assertEqual(t.totale, 50 + 22)  # stima classe M

    def test_asta_usa_offerta_attuale(self):
        cs = cs_vuota()
        t = sv.da_summary(self._it(price={"value": "1", "currency": "EUR"}, buyingOptions=["AUCTION"],
                                   currentBidPrice={"value": "80", "currency": "EUR"}, bidCount=3,
                                   itemLocation={"country": "DE"}), sv.SITI["DE"], cs)
        self.assertTrue(t.asta)
        self.assertEqual(t.prezzo, 80.0)
        self.assertEqual(t.offerte, 3)

    def test_data_ebay_utc(self):
        d = sv.data_ebay("2026-12-13T08:15:00.000Z")
        self.assertIsNotNone(d)
        self.assertIsNone(sv.data_ebay("ieri"))


class TestEsiti(unittest.TestCase):
    cs = cs_vuota()

    def test_sparito_prima_della_fine(self):
        self.assertEqual(sv.esito_dettaglio(None, "FIXED_PRICE", ADESSO + timedelta(days=5), ADESSO, self.cs)[0],
                         "sparito")

    def test_asta_finita(self):
        fine = "2026-12-12T10:00:00.000Z"
        j = {"buyingOptions": ["AUCTION"], "itemEndDate": fine, "bidCount": 4,
             "currentBidPrice": {"value": "150", "currency": "EUR"}}
        self.assertEqual(sv.esito_dettaglio(j, "AUCTION", None, ADESSO, self.cs)[:2], ("venduto", 150.0))
        j["bidCount"] = 0
        self.assertEqual(sv.esito_dettaglio(j, "AUCTION", None, ADESSO, self.cs)[0], "invenduto")

    def test_prezzo_fisso(self):
        j = {"buyingOptions": ["FIXED_PRICE"], "itemEndDate": "2027-01-10T10:00:00.000Z",
             "price": {"value": "90", "currency": "EUR"},
             "estimatedAvailabilities": [{"estimatedSoldQuantity": 1, "estimatedAvailabilityStatus": "OUT_OF_STOCK"}]}
        self.assertEqual(sv.esito_dettaglio(j, "FIXED_PRICE", None, ADESSO, self.cs)[:2], ("venduto", 90.0))
        j["estimatedAvailabilities"] = [{"estimatedSoldQuantity": 0, "estimatedAvailableQuantity": 1}]
        self.assertEqual(sv.esito_dettaglio(j, "FIXED_PRICE", None, ADESSO, self.cs)[0], "attivo")
        j["estimatedAvailabilities"] = [{"estimatedSoldQuantity": 7, "estimatedAvailableQuantity": 20}]
        self.assertEqual(sv.esito_dettaglio(j, "FIXED_PRICE", None, ADESSO, self.cs)[0], "commerciante")


class TestGiro(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.st = Storico(os.path.join(self.dir, "s.sqlite"))
        self.cfg = Config(None)
        self.cs = cs_vuota()
        self.diz = Dizionario()
        self.ric, _ = sv.leggi_ricerche(os.path.join(QUI, "sorveglia_ricerche.csv"))

    def tearDown(self):
        self.st.chiudi()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _giro(self, giro, adesso):
        c = ClientEbay("x", "y", self.cfg, self.st, http=http_finto_sorveglia(giro, ADESSO), dormi=lambda s: None,
                       adesso=lambda: adesso)
        return sv.esegui_giro(c, self.st, self.cfg, self.cs, self.diz, self.ric, adesso)

    def test_due_giri(self):
        prima = ADESSO - timedelta(days=8)
        r0 = self._giro(0, prima)
        self.assertEqual(len(r0.nuovi), 4)
        r1 = self._giro(1, ADESSO)
        titoli = [t.titolo for t in r1.nuovi]
        self.assertNotIn("BMW K100 RS uitlaat", titoli)  # altra BMW
        self.assertNotIn("BMW R1100GS Vergaser Drosselklappe", titoli)
        self.assertNotIn("BMW R100 Vergaser Bing NOS", titoli)  # dagli USA
        self.assertNotIn("Viti testata BMW R80", titoli)  # sotto il prezzo minimo
        self.assertEqual(len(titoli), len(set(titoli)))  # nessun doppione tra siti
        self.assertGreater(r1.doppioni, 0)
        self.assertEqual({t.sito for t in r1.nuovi} >= {"DE", "AT", "CH", "IT", "FR", "BE_NL", "ES", "PL",
                                                        "GB", "IE"}, True)
        self.assertEqual(len(r1.lotti), 2)
        stati = {r["titolo"]: r["stato"] for r in r1.conclusi}
        self.assertEqual(stati["BMW R80 Bing Vergaser Paar 64/32"], "venduto")
        self.assertEqual(stati["BMW R75/5 Zylinder Paar 11121254410"], "sparito")
        self.assertEqual(stati["Coppia carburatori Bing BMW R65 64/32 revisionati"], "invenduto")
        self.assertEqual(r1.registrati, 2)  # venduto .de e invenduto .it nello storico
        n = self.st.db.execute("SELECT COUNT(*) FROM vendite WHERE note LIKE 'sorveglianza%'").fetchone()[0]
        self.assertEqual(n, 2)
        # terzo giro subito dopo: niente di nuovo
        r2 = self._giro(1, ADESSO + timedelta(hours=1))
        self.assertEqual(r2.nuovi, [])

    def test_mail_composta(self):
        self._giro(0, ADESSO - timedelta(days=8))
        r = self._giro(1, ADESSO)
        h = sv.html_mail(r, self.cs)
        t = sv.testo_mail(r)
        o = sv.oggetto_mail(self.cs, r)
        self.assertIn("nuovi", o)
        self.assertIn("eBay.pl", h)
        self.assertIn("kleinanzeigen.de", h)
        self.assertIn("dogana", h)
        self.assertIn("Konvolut", t)

    def test_affare_con_venduti_registrati(self):
        for prezzo in (300, 320, 290, 310, 305, 315):
            self.st.db.execute("INSERT INTO vendite(data,chiave,descrizione,mercato,stato,unita,prezzo,spedizione,"
                               "note,esito) VALUES ('2026-12-01','v:carburatore','coppia carburatori Bing 64/32 R80',"
                               "'EBAY_DE','',  'coppia', ?, 15, ?, 'venduto')", (prezzo, str(prezzo)))
        self.st.db.commit()
        self._giro(0, ADESSO - timedelta(days=8))
        r = self._giro(1, ADESSO)
        titoli = [t.titolo for t in r.affari]
        self.assertIn("Bing Vergaser Paar 64/32 BMW R80 für Bastler", titoli)
        for t in r.affari:
            self.assertLessEqual(t.totale, t.massimo)


class SmtpFinto:
    inviati = []

    def __init__(self, *a, rifiuta=False):
        self.rifiuta = rifiuta
        self.login_fatto = None

    def login(self, u, p):
        if self.rifiuta:
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
        self.login_fatto = (u, p)

    def send_message(self, m, from_addr=None, to_addrs=None):
        SmtpFinto.inviati.append((from_addr, tuple(to_addrs), m["Subject"], m))

    def quit(self):
        pass


class TestPosta(unittest.TestCase):
    def _imp(self, **mail):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "mail_password.txt")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("abcd efgh ilmn opqr\n")
        base = {"mittente": "programma@gmail.com", "destinatari": "io@officina.it, socio@esempio.de"}
        base.update(mail)
        return posta.ImpostazioniMail(cs_vuota(mail=base), p)

    def test_due_account_separati(self):
        imp = self._imp()
        self.assertEqual(imp.problemi(), [])
        self.assertEqual(imp.utente, "programma@gmail.com")
        self.assertEqual(imp.destinatari, ["io@officina.it", "socio@esempio.de"])
        SmtpFinto.inviati = []
        posta.invia(imp, posta.componi(imp, "prova", "ciao", "<b>ciao</b>"),
                    connetti=lambda *a: SmtpFinto())
        da, a, ogg, m = SmtpFinto.inviati[0]
        self.assertEqual(da, "programma@gmail.com")
        self.assertEqual(a, ("io@officina.it", "socio@esempio.de"))
        self.assertTrue(m.is_multipart())

    def test_manca_qualcosa(self):
        imp = self._imp(mittente="", destinatari="non-una-mail")
        p = " ".join(imp.problemi())
        self.assertIn("mittente", p)
        self.assertIn("non-una-mail", p)
        with self.assertRaises(posta.ErroreMail):
            posta.invia(imp, posta.componi(imp, "x", "y"), connetti=lambda *a: SmtpFinto())

    def test_password_sbagliata(self):
        imp = self._imp()
        with self.assertRaises(posta.ErroreMail) as cm:
            posta.invia(imp, posta.componi(imp, "x", "y"), connetti=lambda *a: SmtpFinto(rifiuta=True))
        self.assertIn("password per le app", str(cm.exception))

    def test_password_da_file(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "pw.txt")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("# commento\npassword = segreta\n")
        vecchia = os.environ.pop("BOXER_MAIL_PASSWORD", None)
        try:
            self.assertEqual(posta.leggi_password(p), "segreta")
            self.assertEqual(posta.leggi_password(os.path.join(d, "manca.txt")), "")
        finally:
            if vecchia is not None:
                os.environ["BOXER_MAIL_PASSWORD"] = vecchia


class TestOrari(unittest.TestCase):
    def test_orari(self):
        self.assertEqual(pf.leggi_orari("19:30, 07:00; 7.00 13"), [(7, 0), (13, 0), (19, 30)])
        for sbagliato in ("25:00", "ore 7", ""):
            with self.assertRaises(pf.ErrorePianifica):
                pf.leggi_orari(sbagliato)

    def test_giorni(self):
        self.assertEqual(pf.leggi_giorni("tutti"), [])
        self.assertEqual(pf.leggi_giorni("lun, mercoledì, VEN"), ["lun", "mer", "ven"])
        with self.assertRaises(pf.ErrorePianifica):
            pf.leggi_giorni("lun, festivi")

    def test_xml(self):
        x = pf.xml_attivita([(7, 0), (19, 30)], ["lun", "ven"], r"C:\Python\pythonw.exe",
                            r'"C:\boxer\boxer_stock.py" --sorveglia --automatico', r"C:\boxer", ADESSO)
        self.assertEqual(x.count("<CalendarTrigger>"), 2)
        self.assertIn("2026-12-14T07:00:00", x)
        self.assertIn("2026-12-14T19:30:00", x)
        self.assertIn("<Monday/><Friday/>", x)
        self.assertIn("<StartWhenAvailable>true</StartWhenAvailable>", x)
        self.assertIn('"C:\\boxer\\boxer_stock.py" --sorveglia --automatico', x)
        x = pf.xml_attivita([(7, 0)], [], "py", "a", "c", ADESSO)
        self.assertIn("<DaysInterval>1</DaysInterval>", x)

    def test_pianifica_windows_finto(self):
        chiamate = []

        class R:
            returncode = 0
            stdout = stderr = ""

        def esegui(cmd, **k):
            chiamate.append(cmd)
            return R()
        vecchio = pf.os.name
        try:
            pf.os.name = "nt"
            msg = pf.pianifica([(7, 0)], [], tempfile.gettempdir(), esegui=esegui)
        finally:
            pf.os.name = vecchio
        self.assertIn("ogni giorno alle 07:00", msg)
        self.assertEqual(chiamate[0][:3], ["schtasks", "/Create", "/TN"])


class TestComando(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        for f in ("sorveglia_esempio.ini", "sorveglia_ricerche.csv", "venduti.csv"):
            shutil.copy(os.path.join(QUI, f), self.base)

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def _esegui(self, argv):
        out = io.StringIO()
        with redirect_stdout(out):
            codice = cli.esegui(argv, self.base)
        return codice, out.getvalue()

    def test_demo(self):
        codice, out = self._esegui(["--sorveglia", "--demo", "--no-apri"])
        self.assertEqual(codice, 0, out)
        self.assertIn("Ho creato sorveglia.ini", out)  # copiato dal modello
        self.assertTrue(os.path.exists(os.path.join(self.base, "sorveglia.ini")))
        self.assertIn("Mail NON inviata", out)
        self.assertIn("12 siti", out)
        pagine = glob.glob(os.path.join(self.base, "report", "sorveglianza_demo_*.html"))
        self.assertEqual(len(pagine), 1)

    def test_senza_chiavi(self):
        codice, out = self._esegui(["--sorveglia", "--no-apri"])
        self.assertEqual(codice, 2)
        self.assertIn("chiavi eBay", out)

    def test_prova_mail_senza_impostazioni(self):
        codice, out = self._esegui(["--prova-mail"])
        self.assertEqual(codice, 2)
        self.assertIn("mittente", out)
        self.assertIn("mail_password.txt", out)

    def test_ignorati_da_git(self):
        with open(os.path.join(QUI, ".gitignore"), encoding="utf-8") as fh:
            g = fh.read()
        self.assertIn("sorveglia.ini", g)
        self.assertIn("mail_password.txt", g)


if __name__ == "__main__":
    unittest.main()
