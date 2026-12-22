"""pcs 1.1.0: PC-Liste fuer den Sync (pcs.json), Datei-Helfer je PC und Vermerk, welcher PC zuletzt geliefert hat.
DE: pcs.json im Projektordner, Liste von {"name","host","ordner","python","label"}. Fehlt sie, gilt nur dieser PC.
    Jeder PC exportiert mit seiner eigenen Arena-Installation. Bei der Sammlung gewinnt der neueste Sync.
    Werte gehen in die ssh-Befehlszeile: darum streng geprueft (keine Leerzeichen, kein " & | ; % ^).
    1.1.0: ersetzen() und anker_zurueck() aus gosync.py (Dateien erst ganz holen, dann ersetzen). Logs nur Dateiname
    und Fehlertyp.
EN: pcs.json in the project folder, list of PCs to sync from. Missing: only this PC. Each PC exports with its own
    local Arena install. Collection: latest sync wins. Values go into the ssh command line: strictly checked.
Aufruf / usage: import pcs; pcs.liste(); pcs.finden("go")
"""

import datetime
import json
import logging
import os
import re
import shutil

import atomar

VERSION = "1.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
STANDARD: list = []
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,19}")
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ORDNER = re.compile(r"[A-Za-z]:\\[A-Za-z0-9_.\\-]{1,200}")
PYTHON = re.compile(r"[A-Za-z0-9_.\\-]{1,100}\.exe")
LABEL = re.compile(r"[^\x00-\x1f<>]{1,40}")
RESERVIERT = {"neo", "pc"}  # /api/bauen/neo = dieser PC; /api/bauen/pc ist die allgemeine Route
log = logging.getLogger("app.pcs")


def _pruefen(p):
    """Ein Eintrag aus pcs.json -> sauberes dict oder None."""
    if not isinstance(p, dict) or not all(isinstance(p.get(k), str) for k in ("name", "host", "ordner")):
        return None
    py, label = p.get("python", r"py64\python.exe"), p.get("label", p["name"])
    if not (isinstance(py, str) and isinstance(label, str)):
        return None
    if not (NAME.fullmatch(p["name"]) and HOST.fullmatch(p["host"]) and ORDNER.fullmatch(p["ordner"])):
        return None
    if not (PYTHON.fullmatch(py) and LABEL.fullmatch(label)) or ".." in p["ordner"] or p["name"] in RESERVIERT:
        return None
    return {"name": p["name"], "host": p["host"], "ordner": p["ordner"].rstrip("\\"), "python": py, "label": label}


def liste():
    """Gueltige PCs aus pcs.json; ungueltige Eintraege fallen weg (Log nur Nummer). Ohne Datei: STANDARD."""
    try:
        with open(os.path.join(HERE, "pcs.json"), encoding="utf-8") as f:
            roh = json.load(f)
    except FileNotFoundError:
        return [dict(p) for p in STANDARD]
    except (OSError, ValueError) as e:
        log.info("pcs.json unlesbar: %s", type(e).__name__)
        return [dict(p) for p in STANDARD]
    gut, namen = [], set()
    for i, p in enumerate(roh if isinstance(roh, list) else []):
        x = _pruefen(p)
        if x is None or x["name"] in namen:
            log.info("pcs.json: Eintrag %d ungueltig", i)
            continue
        namen.add(x["name"])
        gut.append(x)
    return gut


def finden(name):
    return next((p for p in liste() if p["name"] == name), None) if isinstance(name, str) else None


def ist_lokal(pc):
    """True, wenn der Eintrag dieser PC ist (Rechnername = name oder host): dann ohne ssh."""
    return os.environ.get("COMPUTERNAME", "").lower() in {pc["name"].lower(), pc["host"].lower()}


def vermerken(here, pc_name):
    """out\\sync_stand.json: welcher PC wann zuletzt die Sammlung geliefert hat (nur Name und Zeit)."""
    ziel = os.path.join(here, "out", "sync_stand.json")
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    atomar.schreiben(ziel, json.dumps({"pc": pc_name, "zeit": datetime.datetime.now().isoformat(timespec="seconds")}))


def stand(here):
    """Letzter Vermerk {"pc","zeit"} oder None (keine oder kaputte Datei: Menue zeigt dann keinen Stand)."""
    try:
        with open(os.path.join(here, "out", "sync_stand.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("pc"), str) and isinstance(d.get("zeit"), str) else None
    except (OSError, ValueError):
        return None


def _zuruecknehmen(fertig: list, alt: str | None) -> int:
    """Nach einem Fehler: Sicherung der gescheiterten Datei weg, schon ersetzte zurueck. -> Anzahl Fehlschlaege."""
    kaputt = 0
    if alt and os.path.exists(alt):  # Ziel der gescheiterten Datei ist unveraendert
        try:
            os.remove(alt)
        except OSError:
            kaputt += 1
    for z, a in fertig:
        try:
            if a:
                os.replace(a, z)
            else:  # vorher gab es keine Datei: die neue wieder weg
                os.remove(z)
        except OSError:
            kaputt += 1
    return kaputt


def _sicherung_name(ziel: str) -> str:
    """Freier Name fuer die Sicherung: ziel.alt, sonst ziel.alt2, ... (eine liegengebliebene Sicherung bleibt erhalten)."""
    alt, n = ziel + ".alt", 1
    while os.path.exists(alt):
        n += 1
        alt = f"{ziel}.alt{n}"
    return alt


def ersetzen(out, quellen):
    """Alle Dateien nach out\\ ersetzen; bei Fehler (z. B. CSV in Excel offen) die schon ersetzten zurücknehmen."""
    fertig = []
    for q in quellen:
        ziel = os.path.join(out, os.path.basename(q))
        alt = None
        try:
            if os.path.exists(ziel):
                alt = _sicherung_name(ziel)
                shutil.copy2(ziel, alt)
            os.replace(q, ziel)
            fertig.append((ziel, alt))
        except OSError as e:
            name = os.path.basename(q)
            log.info("go-sync ersetzen %s: %s", name, type(e).__name__)
            if _zuruecknehmen(fertig, alt):
                return (f"Ersetzen fehlgeschlagen ({name}); Rücknahme unvollständig, Sammlung neu holen. / "
                        f"Replacing failed ({name}); undo incomplete, fetch the collection again.")
            return (f"Ersetzen fehlgeschlagen ({name}; Datei evtl. in einem anderen Programm geöffnet). Alte Sammlung bleibt. / "
                    f"Replacing failed ({name}; maybe open in another program). The old collection stays.")
    for _, a in fertig:
        if not a:
            continue
        try:
            os.remove(a)
        except OSError as e:  # nur eine liegengebliebene Sicherung, die Sammlung ist schon ersetzt
            log.info("go-sync sicherung %s: %s", os.path.basename(a), type(e).__name__)
    return ""


def anker_zurueck(here, tmp, run, ssh_opt, go_scp, host="go"):
    """Auf dem PC host erneuerte anchors.json zurückholen (nur gültig: Liste "Name:Zahl").
    Ersetzt die eigene Datei: sync.sammlung hat sie vorher dorthin kopiert, zurück kommen dieselben Karten mit neuen
    Anzahlen. Ohne das Ersetzen veralten die Anzahlen und der Speicher-Scan findet nichts mehr."""
    p = os.path.join(tmp, "anchors.json")
    rc, _ = run(["scp", "-q", *ssh_opt, f"{host}:{go_scp}/anchors.json", p], 60)
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        if rc == 0 and isinstance(d, list) and d and all(isinstance(s, str) and re.fullmatch(r".+:\d+", s) for s in d):
            os.replace(p, os.path.join(here, "anchors.json"))
    except (OSError, ValueError) as e:
        log.info("anker zurueck: %s", type(e).__name__)
