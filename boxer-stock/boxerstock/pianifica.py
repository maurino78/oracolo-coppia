"""Pianificazione automatica in Windows (Utilità di pianificazione, comando schtasks).

Si crea UNA attività "Boxer Stock Sorveglianza" con un avvio per ogni orario di sorveglia.ini.
'Esegui appena possibile se un avvio è stato saltato' è attivo: se alle 7 il PC era spento,
la sorveglianza parte alla prima accensione (e cerca comunque dall'ultimo giro riuscito).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from xml.sax.saxutils import escape

NOME_ATTIVITA = "Boxer Stock Sorveglianza"

GIORNI = {"lun": "Monday", "mar": "Tuesday", "mer": "Wednesday", "gio": "Thursday", "ven": "Friday",
          "sab": "Saturday", "dom": "Sunday"}
_SINONIMI_GIORNI = {"lunedi": "lun", "martedi": "mar", "mercoledi": "mer", "giovedi": "gio", "venerdi": "ven",
                    "sabato": "sab", "domenica": "dom"}


class ErrorePianifica(Exception):
    pass


def leggi_orari(testo: str) -> List[Tuple[int, int]]:
    """'07:00, 19.30, 6' -> [(6,0), (7,0), (19,30)]."""
    out = []
    for pezzo in re.split(r"[,;\s]+", testo or ""):
        if not pezzo:
            continue
        m = re.match(r"^(\d{1,2})(?:[:.](\d{2}))?$", pezzo)
        if not m:
            raise ErrorePianifica("orario '{}' non valido: scrivi per esempio 07:00".format(pezzo))
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if h > 23 or mi > 59:
            raise ErrorePianifica("orario '{}' non valido".format(pezzo))
        if (h, mi) not in out:
            out.append((h, mi))
    if not out:
        raise ErrorePianifica("in sorveglia.ini [orari] scrivi almeno un orario (es. orari = 07:00)")
    return sorted(out)


def leggi_giorni(testo: str) -> List[str]:
    """'tutti' -> [] (ogni giorno); 'lun, mer, ven' -> ['lun','mer','ven']."""
    t = (testo or "").strip().lower()
    if not t or t in ("tutti", "ogni giorno", "sempre"):
        return []
    out = []
    for p in re.split(r"[,;\s]+", t):
        if not p:
            continue
        p = p.replace("ì", "i")
        p = _SINONIMI_GIORNI.get(p, p[:3])
        if p not in GIORNI:
            raise ErrorePianifica("giorno '{}' non valido: usa lun mar mer gio ven sab dom".format(p))
        if p not in out:
            out.append(p)
    return out


def xml_attivita(orari: List[Tuple[int, int]], giorni: List[str], comando: str, argomenti: str,
                 cartella: str, adesso: Optional[datetime] = None) -> str:
    adesso = adesso or datetime.now()
    domani = (adesso + timedelta(days=1)).date() if adesso else None
    inneschi = []
    for h, m in orari:
        inizio = "{}T{:02d}:{:02d}:00".format(domani.isoformat(), h, m)
        if giorni:
            calendario = ("<ScheduleByWeek><DaysOfWeek>" + "".join("<{}/>".format(GIORNI[g]) for g in giorni)
                          + "</DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek>")
        else:
            calendario = "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>"
        inneschi.append("    <CalendarTrigger><StartBoundary>{}</StartBoundary><Enabled>true</Enabled>{}"
                        "</CalendarTrigger>".format(inizio, calendario))
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Boxer Stock: cerca ogni giorno i ricambi BMW boxer 2 valvole su eBay e manda la mail.</Description></RegistrationInfo>
  <Triggers>
{inneschi}
  </Triggers>
  <Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{comando}</Command>
      <Arguments>{argomenti}</Arguments>
      <WorkingDirectory>{cartella}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
""".format(inneschi="\n".join(inneschi), comando=escape(comando), argomenti=escape(argomenti),
           cartella=escape(cartella))


def comando_python() -> str:
    """pythonw.exe se c'è (nessuna finestra nera alle 7 del mattino), altrimenti python.exe."""
    exe = sys.executable or "python"
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return w if os.name == "nt" and os.path.exists(w) else exe


def descrivi(orari: List[Tuple[int, int]], giorni: List[str]) -> str:
    o = ", ".join("{:02d}:{:02d}".format(h, m) for h, m in orari)
    g = "ogni giorno" if not giorni else ", ".join(giorni)
    return "{} alle {}".format(g, o)


def pianifica(orari, giorni, base: str, esegui=subprocess.run) -> str:
    script = os.path.join(base, "boxer_stock.py")
    xml = xml_attivita(orari, giorni, comando_python(), '"{}" --sorveglia --automatico'.format(script), base)
    if os.name != "nt":
        righe = ["{} {} * * {} cd '{}' && {} boxer_stock.py --sorveglia --automatico".format(
            mi, hh, ",".join(str(list(GIORNI).index(g) + 1) for g in giorni) or "*", base, sys.executable)
            for hh, mi in orari]
        return ("La pianificazione automatica è per Windows. Su questo sistema aggiungi a 'crontab -e':\n  "
                + "\n  ".join(righe))
    fd, percorso = tempfile.mkstemp(suffix=".xml")
    os.close(fd)
    try:
        with open(percorso, "w", encoding="utf-16") as fh:
            fh.write(xml)
        r = esegui(["schtasks", "/Create", "/TN", NOME_ATTIVITA, "/XML", percorso, "/F"],
                   capture_output=True, text=True)
    finally:
        try:
            os.remove(percorso)
        except OSError:
            pass
    if r.returncode != 0:
        raise ErrorePianifica("Windows non ha creato l'attività: {}".format((r.stderr or r.stdout or "").strip()))
    return "Sorveglianza pianificata: {}. (Attività '{}' in Utilità di pianificazione)".format(
        descrivi(orari, giorni), NOME_ATTIVITA)


def rimuovi(esegui=subprocess.run) -> str:
    if os.name != "nt":
        return "Su questo sistema togli la riga di boxer_stock da 'crontab -e'."
    r = esegui(["schtasks", "/Delete", "/TN", NOME_ATTIVITA, "/F"], capture_output=True, text=True)
    if r.returncode != 0:
        return "Nessuna sorveglianza pianificata da togliere."
    return "Sorveglianza automatica tolta."


def mostra(esegui=subprocess.run) -> str:
    if os.name != "nt":
        return "Su questo sistema guarda 'crontab -l'."
    r = esegui(["schtasks", "/Query", "/TN", NOME_ATTIVITA, "/FO", "LIST"], capture_output=True, text=True)
    if r.returncode != 0:
        return "La sorveglianza automatica NON è pianificata."
    return (r.stdout or "").strip()
