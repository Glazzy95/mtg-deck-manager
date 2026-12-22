"""logpos 1.1.0: Log-Bausteine fuer matches.py (Zeitstempel, JSON-Objekte, neuer Teil, Matchende) und Log-Waechter.
DE: Position = Ende der letzten vollstaendigen Zeile, damit eine halb geschriebene Zeile spaeter ganz gelesen wird.
    1.1.0: waechter() aus logwaechter.py: liest die Player.log neu, wenn sich Aenderungszeit oder Groesse aendern
    (Daemon-Thread von app.py). Arena ueberschreibt die Log bei jedem Start. Geloggt werden nur Anzahlen/Fehlertyp.
EN: The stored position is the end of the last complete line; a half-written line is re-read later.
    No log contents are kept or logged.
Aufruf / usage: import logpos; logpos.objekte(text)  |  threading.Thread(target=logpos.waechter, daemon=True).start()
"""

import bisect
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

VERSION = "1.1.0"
KOPF = re.compile(
    r"\[UnityCrossThreadLogger\](\d{1,2})([./])(\d{1,2})[./](\d{4}) (\d{1,2}):(\d\d):(\d\d)(?: ?([AaPp][Mm]))?"
)
RAND = 32  # Ueberlappung in Byte: Marker, der ueber die gespeicherte Position hinausragt
KENN = 256  # die ersten Byte der Datei als Kennung; anders = rotiertes Log
MARKER = (b"MatchCompleted", b"finalMatchResult")


def kennung(p: Path) -> bytes:
    with p.open("rb") as f:
        return f.read(KENN)


def neuer_teil(p: Path, ab: int) -> tuple[bool, int]:
    """(steht im Teil ab Byte `ab` ein Match-Ende?, neue Position = Ende der letzten ganzen Zeile, nie vor `ab`)."""
    start = max(0, ab - RAND)
    with p.open("rb") as f:
        f.seek(start)
        rest = f.read()
    nl = rest.rfind(b"\n")
    return any(m in rest for m in MARKER), max(ab, start + nl + 1 if nl >= 0 else ab)


def gleiche_datei(alt: dict | None, kenn: bytes, groesse: int) -> bool:
    """Wuchs dieselbe Datei weiter (gleicher Anfang, nicht kleiner als die gemerkte Position)?"""
    return alt is not None and kenn[: len(alt["kenn"])] == alt["kenn"] and groesse >= alt["pos"]


def zeiten(text: str) -> tuple[list, list]:
    """Zeitstempel im Text. Mit "/" gilt Monat/Tag; steht irgendwo vorn eine Zahl ueber 12, dann Tag/Monat (en-GB).
    shortcut: Tag/Monat ist bis zum 12. des Monats nicht erkennbar, bei Bedarf das Windows-Datumsformat abfragen."""
    pos, werte, koepfe = [], [], list(KOPF.finditer(text))
    tag_vorn = any(m[2] == "/" and int(m[1]) > 12 for m in koepfe)
    for m in koepfe:
        a, sep, b, jahr, hh, mi, ss, ampm = m.groups()
        if ampm:  # en-US 12-Stunden-Zeit: 12 AM = 0, PM +12
            hh = str(int(hh) % 12 + (12 if ampm.lower() == "pm" else 0))
        tag, mon = (int(a), int(b)) if sep == "." or tag_vorn else (int(b), int(a))
        try:
            z = datetime(int(jahr), mon, tag, int(hh), int(mi), int(ss)).isoformat()
        except ValueError:
            continue
        pos.append(m.start())
        werte.append(z)
    return pos, werte


def objekte(text: str):
    """(zeit, objekt) je JSON-Objekt im Text; kaputte Stellen werden uebersprungen."""
    pos, werte = zeiten(text)
    dec, i = json.JSONDecoder(), 0
    while True:
        i = text.find("{", i)
        if i < 0:
            return
        try:
            obj, ende = dec.raw_decode(text, i)
        except (ValueError, RecursionError):  # zu tief verschachtelte Zeile: Stelle ueberspringen
            i += 1
            continue
        k = bisect.bisect_right(pos, i) - 1
        yield (werte[k] if k >= 0 else ""), obj
        i = ende


def waechter() -> None:
    """Endlosschleife: alle 120 s pruefen, ob sich die Player.log geaendert hat, dann Matches einlesen."""
    import matches  # noqa: PLC0415 - matches importiert dieses Modul
    import mtga_export  # noqa: PLC0415
    import umbenennen  # noqa: PLC0415

    log = logging.getLogger("app")
    pfad = os.path.join(mtga_export.ARENA_LOG_DIR, "Player.log")
    zuletzt = None
    while True:
        try:
            st = os.stat(pfad)
            # offenes Umbenennen-Journal: ergebnisse.json nicht anfassen, der Rollback wuerde Neues ueberschreiben
            if (st.st_mtime, st.st_size) != zuletzt and not umbenennen.offen():
                r = matches.einlesen_lokal()
                if not r.get("fehler"):  # bei Fehler nach 120 s erneut versuchen
                    zuletzt = (st.st_mtime, st.st_size)
                log.info("matches (log geaendert) neu=%s offen=%s", r.get("neu"), r.get("offen"))
        except FileNotFoundError:
            pass  # Arena nie gestartet: nichts zu lesen, kein Fehler
        except Exception as e:
            log.error("matches waechter %s", type(e).__name__)
        time.sleep(120)
