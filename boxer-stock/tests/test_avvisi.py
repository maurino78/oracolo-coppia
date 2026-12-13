"""Annunci di Kleinanzeigen, Subito... letti dalle mail di avviso (mai dal sito)."""

import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from email.message import EmailMessage

QUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, QUI)

from boxerstock import avvisi as av  # noqa: E402
from boxerstock import cli  # noqa: E402
from boxerstock import sorveglianza as sv  # noqa: E402
from boxerstock.config import Config  # noqa: E402
from boxerstock.demo_sorveglia import http_finto_sorveglia, mail_avvisi_finte  # noqa: E402
from boxerstock.dizionario import Dizionario  # noqa: E402
from boxerstock.ebay import ClientEbay  # noqa: E402
from boxerstock.storico import Storico  # noqa: E402

ADESSO = datetime(2026, 12, 13, 7, 0, 0)
KA = [s for s in av.SITI_ANNUNCI if s.codice == "KA"][0]


def mail(mittente, html=None, testo="vedi html", mid="<1@x>"):
    m = EmailMessage()
    m["From"] = mittente
    m["Subject"] = "Neue Anzeigen"
    m["Message-ID"] = mid
    m.set_content(testo)
    if html:
        m.add_alternative(html, subtype="html")
    return bytes(m)


class TestLettura(unittest.TestCase):
    def test_mittenti(self):
        self.assertEqual(av.sito_da_mittente("Kleinanzeigen <noreply@mail.kleinanzeigen.de>").codice, "KA")
        self.assertEqual(av.sito_da_mittente("noreply@subito.it").codice, "SUB")
        self.assertEqual(av.sito_da_mittente("x@marktplaats.nl").codice, "MP")
        self.assertIsNone(av.sito_da_mittente("amico@gmail.com"))
        self.assertIsNone(av.sito_da_mittente("truffa@kleinanzeigen.de.example.com"))

    def test_demo(self):
        (_, ka), (_, sub) = mail_avvisi_finte()
        s, a, _ = av.annunci_da_mail(ka)
        self.assertEqual(s.nome, "Kleinanzeigen")
        titoli = {x.titolo: x for x in a}
        self.assertEqual(titoli["BMW R100RS Vergaser Bing Paar"].prezzo, 180.0)
        self.assertTrue(titoli["BMW R100RS Vergaser Bing Paar"].trattabile)
        self.assertIsNone(titoli["BMW R80 Sitzbank"].prezzo)  # zu verschenken
        # link di tracciamento: si trova l'annuncio dentro
        self.assertIn("/s-anzeige/", titoli["Konvolut BMW Zweiventiler Teile R75/5 R90/6"].url)
        self.assertEqual(len(a), 4)  # i link "gestisci ricerche" e "abmelden" non sono annunci
        s, a, _ = av.annunci_da_mail(sub)
        self.assertEqual([(x.titolo, x.prezzo) for x in a],
                         [("Carburatori Bing BMW R75/6 coppia", 230.0), ("Cilindro BMW R65", 90.0)])

    def test_stesso_annuncio_stesso_id(self):
        a = av.AnnuncioMail("KA", "x", 1, "https://www.kleinanzeigen.de/s-anzeige/a/123-1?utm_source=a")
        b = av.AnnuncioMail("KA", "x", 1, "https://www.kleinanzeigen.de/s-anzeige/a/123-1?utm_source=b")
        self.assertEqual(a.id, b.id)

    def test_prezzi(self):
        for t, v in (("180 € VB", 180), ("€ 1.250", 1250), ("1.250,50 €", 1250.5), ("CHF 90.-", 90),
                     ("90 EUR", 90), ("Prezzo: 75€", 75)):
            self.assertEqual(av.prezzo_da_testo(t), v, t)
        for t in ("Zu verschenken", "Preis auf Anfrage", "R100 /7 1978"):
            self.assertIsNone(av.prezzo_da_testo(t), t)

    def test_solo_testo(self):
        g = mail("noreply@kleinanzeigen.de", testo="Neue Anzeigen\n\nBMW R90S Tank original\n320 € VB\n"
                 "https://www.kleinanzeigen.de/s-anzeige/bmw-r90s-tank/2955555555-305-1\n\nAbmelden: "
                 "https://www.kleinanzeigen.de/abmelden\n")
        s, a, _ = av.annunci_da_mail(g)
        self.assertEqual([(x.titolo, x.prezzo, x.trattabile) for x in a], [("BMW R90S Tank original", 320.0, True)])

    def test_mail_non_di_avviso(self):
        s, a, _ = av.annunci_da_mail(mail("amico@gmail.com", "<a href='https://www.kleinanzeigen.de/s-anzeige/x/1'>x</a>"))
        self.assertIsNone(s)
        self.assertEqual(a, [])


class ImapFinto:
    def __init__(self, mails, rifiuta=False):
        self.mails = mails
        self.rifiuta = rifiuta
        self.sola_lettura = None
        self.cercato = None

    def login(self, u, p):
        if self.rifiuta:
            raise av.imaplib.IMAP4.error(b"[AUTHENTICATIONFAILED] Invalid credentials")

    def select(self, cartella, readonly=False):
        self.sola_lettura = readonly
        return "OK", [b"3"]

    def search(self, charset, *criteri):
        self.cercato = criteri
        return "OK", [" ".join(str(i + 1) for i in range(len(self.mails))).encode()]

    def fetch(self, n, cosa):
        assert "PEEK" in cosa  # mai segnare come lette
        g = self.mails[int(n) - 1]
        if "HEADER.FIELDS" in cosa:
            return "OK", [(b"x", g.split(b"\n\n", 1)[0])]
        return "OK", [(b"x", g)]

    def logout(self):
        pass


class TestCasella(unittest.TestCase):
    def test_legge_solo_avvisi_nuovi(self):
        mails = [mail("amico@gmail.com", mid="<a@x>"), mail_avvisi_finte()[0][1], mail_avvisi_finte()[1][1]]
        finto = ImapFinto(mails)
        letti = {"<sub-demo-1@subito.it>"}
        out = av.leggi_casella("imap", 993, "u", "p", "INBOX", ADESSO, lambda m: m in letti,
                               connetti=lambda *a: finto)
        self.assertEqual([m for m, _ in out], ["<ka-demo-1@kleinanzeigen.de>"])
        self.assertTrue(finto.sola_lettura)
        self.assertEqual(finto.cercato, ("SINCE", "13-Dec-2026"))

    def test_password_sbagliata(self):
        with self.assertRaises(av.ErroreAvvisi) as cm:
            av.leggi_casella("imap", 993, "u", "p", "INBOX", ADESSO, lambda m: False,
                             connetti=lambda *a: ImapFinto([], rifiuta=True))
        self.assertIn("password per le app", str(cm.exception))


class TestNelGiro(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.st = Storico(os.path.join(self.dir, "s.sqlite"))
        self.cfg, self.cs, self.diz = Config(None), sv.ConfigSorveglia(None), Dizionario()
        self.ric, _ = sv.leggi_ricerche(os.path.join(QUI, "sorveglia_ricerche.csv"))

    def tearDown(self):
        self.st.chiudi()
        shutil.rmtree(self.dir, ignore_errors=True)

    def _giro(self, adesso, avvisi):
        c = ClientEbay("x", "y", self.cfg, self.st, http=http_finto_sorveglia(1, ADESSO), dormi=lambda s: None,
                       adesso=lambda: adesso)
        return sv.esegui_giro(c, self.st, self.cfg, self.cs, self.diz, self.ric, adesso, avvisi=avvisi)

    def test_avvisi_nella_mail(self):
        lettore = lambda dal, letta: [x for x in mail_avvisi_finte() if not letta(x[0])]  # noqa: E731
        r = self._giro(ADESSO, lettore)
        privati = [t for t in r.nuovi if t.fonte]
        titoli = [t.titolo for t in privati]
        self.assertIn("BMW R100RS Vergaser Bing Paar", titoli)
        self.assertNotIn("BMW K100 Tank", titoli)  # altra BMW
        self.assertEqual(r.mail_avvisi, 2)
        konv = [t for t in privati if t.titolo.startswith("Konvolut")][0]
        self.assertTrue(konv.lotto)
        self.assertIn(konv, r.lotti)
        sitzbank = [t for t in privati if t.titolo == "BMW R80 Sitzbank"][0]
        self.assertNotIn(sitzbank, r.affari)  # senza prezzo non è mai un affare
        h = sv.html_mail(r, self.cs)
        self.assertIn("Kleinanzeigen", h)
        self.assertIn("prezzo da chiedere", h)
        # gli annunci delle mail non si ricontrollano con eBay
        n = self.st.db.execute("SELECT COUNT(*) FROM sorv_annunci WHERE item_id LIKE 'ext:%' AND segui=1").fetchone()[0]
        self.assertEqual(n, 0)
        # giro dopo: le stesse mail non vengono rilette
        r2 = self._giro(ADESSO + timedelta(hours=12), lettore)
        self.assertEqual([t for t in r2.nuovi if t.fonte], [])

    def test_casella_irraggiungibile(self):
        def rotto(dal, letta):
            raise av.ErroreAvvisi("server di posta non raggiungibile")
        r = self._giro(ADESSO, rotto)
        self.assertTrue(r.nuovi)  # eBay va avanti lo stesso
        self.assertTrue(any("mail di avviso" in x for x in r.errori))


class TestComandi(unittest.TestCase):
    def test_leggi_avviso_da_file(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        for f in ("sorveglia_esempio.ini",):
            shutil.copy(os.path.join(QUI, f), d)
        p = os.path.join(d, "avviso.eml")
        with open(p, "wb") as fh:
            fh.write(mail_avvisi_finte()[1][1])
        out = io.StringIO()
        with redirect_stdout(out):
            codice = cli.esegui(["--leggi-avviso", p], d)
        self.assertEqual(codice, 0, out.getvalue())
        self.assertIn("Subito", out.getvalue())
        self.assertIn("Cilindro BMW R65", out.getvalue())

    def test_modello_ini(self):
        cs = sv.ConfigSorveglia(os.path.join(QUI, "sorveglia_esempio.ini"))
        self.assertFalse(cs.si("avvisi", "attiva"))
        self.assertEqual(cs.s("avvisi", "server"), "imap.gmail.com")


if __name__ == "__main__":
    unittest.main()
