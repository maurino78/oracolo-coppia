"""Invio della mail della sorveglianza (solo libreria standard: smtplib).

Due account separati:
- il MITTENTE è l'account che spedisce (di solito un Gmail creato apposta per il programma);
  la sua password per le app sta in mail_password.txt (mai su GitHub) o nella variabile
  d'ambiente BOXER_MAIL_PASSWORD;
- i DESTINATARI sono gli indirizzi che ricevono (il tuo account personale).
"""

from __future__ import annotations

import os
import re
import smtplib
import socket
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Callable, List, Optional

_RE_MAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}$", re.IGNORECASE)


class ErroreMail(Exception):
    pass


def indirizzi(testo: str) -> List[str]:
    """'a@x.it, b@y.de; c@z.com' -> lista."""
    return [x.strip() for x in re.split(r"[,;\s]+", testo or "") if x.strip()]


def indirizzo_valido(a: str) -> bool:
    return bool(_RE_MAIL.match(a or ""))


def leggi_password(percorso: str) -> str:
    v = os.environ.get("BOXER_MAIL_PASSWORD", "").strip()
    if v:
        return v
    if not os.path.exists(percorso):
        return ""
    with open(percorso, encoding="utf-8-sig") as fh:
        for r in fh:
            r = r.strip()
            if r and not r.startswith("#"):
                if "=" in r and r.split("=", 1)[0].strip().lower() in ("password", "app_password"):
                    r = r.split("=", 1)[1].strip()
                return r.strip('"').strip("'")
    return ""


class ImpostazioniMail:
    def __init__(self, cs, percorso_password: str):
        self.mittente = cs.s("mail", "mittente")
        self.utente = cs.s("mail", "utente") or self.mittente
        self.destinatari = indirizzi(cs.s("mail", "destinatari"))
        self.server = cs.s("mail", "server")
        self.porta = cs.i("mail", "porta")
        self.sicurezza = cs.s("mail", "sicurezza").lower()
        self.oggetto = cs.s("mail", "oggetto") or "Boxer Stock"
        self.percorso_password = percorso_password
        self.password = leggi_password(percorso_password)

    def problemi(self) -> List[str]:
        """Cosa manca per poter spedire (lista vuota = tutto a posto)."""
        p = []
        if not self.mittente:
            p.append("in sorveglia.ini [mail] manca 'mittente' (l'account che spedisce)")
        elif not indirizzo_valido(self.mittente):
            p.append("in sorveglia.ini [mail] il mittente '{}' non sembra un indirizzo email".format(self.mittente))
        if not self.destinatari:
            p.append("in sorveglia.ini [mail] manca 'destinatari' (il tuo indirizzo che riceve)")
        for d in self.destinatari:
            if not indirizzo_valido(d):
                p.append("in sorveglia.ini [mail] il destinatario '{}' non sembra un indirizzo email".format(d))
        if not self.server:
            p.append("in sorveglia.ini [mail] manca 'server' (es. smtp.gmail.com)")
        if self.sicurezza not in ("ssl", "starttls", "nessuna"):
            p.append("in sorveglia.ini [mail] sicurezza deve essere ssl, starttls oppure nessuna")
        if not self.password:
            p.append("manca la password per le app dell'account mittente: scrivila in {} "
                     "(una riga sola)".format(os.path.basename(self.percorso_password)))
        return p


def componi(imp: ImpostazioniMail, oggetto: str, testo: str, html: Optional[str] = None) -> EmailMessage:
    m = EmailMessage()
    m["From"] = "Boxer Stock <{}>".format(imp.mittente)
    m["To"] = ", ".join(imp.destinatari)
    m["Subject"] = oggetto
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain=(imp.mittente.split("@")[-1] or "boxer-stock"))
    m.set_content(testo)
    if html:
        m.add_alternative(html, subtype="html")
    return m


# tipo della funzione che crea la connessione: (server, porta, sicurezza, timeout) -> oggetto SMTP
Connetti = Callable[[str, int, str, float], object]


def connetti_smtp(server: str, porta: int, sicurezza: str, timeout: float):
    if sicurezza == "ssl":
        return smtplib.SMTP_SSL(server, porta, timeout=timeout, context=ssl.create_default_context())
    s = smtplib.SMTP(server, porta, timeout=timeout)
    if sicurezza == "starttls":
        s.starttls(context=ssl.create_default_context())
    return s


def invia(imp: ImpostazioniMail, messaggio: EmailMessage, connetti: Optional[Connetti] = None,
          timeout: float = 60) -> None:
    problemi = imp.problemi()
    if problemi:
        raise ErroreMail("; ".join(problemi))
    connetti = connetti or connetti_smtp
    try:
        s = connetti(imp.server, imp.porta, imp.sicurezza, timeout)
        try:
            s.login(imp.utente, imp.password)
            s.send_message(messaggio, from_addr=imp.mittente, to_addrs=imp.destinatari)
        finally:
            try:
                s.quit()
            except Exception:
                pass
    except smtplib.SMTPAuthenticationError as e:
        raise ErroreMail("il server di posta rifiuta utente o password ({}). Con Gmail serve la "
                         "'password per le app' (verifica in due passaggi attiva), non la password "
                         "normale.".format(_corto(e)))
    except smtplib.SMTPRecipientsRefused as e:
        raise ErroreMail("destinatari rifiutati: {}".format(", ".join(e.recipients)))
    except (smtplib.SMTPException, ssl.SSLError) as e:
        raise ErroreMail("errore del server di posta: {}".format(_corto(e)))
    except (socket.timeout, socket.gaierror, ConnectionError, OSError) as e:
        raise ErroreMail("server di posta {}:{} non raggiungibile ({}). Controlla server, porta e "
                         "sicurezza in sorveglia.ini".format(imp.server, imp.porta, _corto(e)))


def _corto(e) -> str:
    t = str(e)
    if isinstance(getattr(e, "smtp_error", None), bytes):
        t = "{} {}".format(getattr(e, "smtp_code", ""), e.smtp_error.decode("utf-8", "replace"))
    return re.sub(r"\s+", " ", t)[:200]
