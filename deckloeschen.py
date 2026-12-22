"""deckloeschen 1.2.0: Deck in den Papierkorb legen und wiederherstellen (verschieben, nie loeschen), samt Routen.
DE: Arena: decks\\papierkorb\\, Papier: decks\\papier\\papierkorb\\. Gleicher Name im Papierkorb: Zeitstempel
    "<id>.<JJJJMMTT-HHMMSS>.txt". Verlauf, Notizen, Spielweise (decks\\spielweise), Ergebnisse und Bild bleiben
    unberuehrt (gehoeren zur ID). Alle Listen im Projekt lesen decks\\*.txt ohne Unterordner, ein Deck im Papierkorb
    ist darum weder Deck noch Vorlage. loeschen()/wiederherstellen() erwarten
    eine geprüfte ID und A.lock beim Aufrufer; hier gilt zusaetzlich ergebnisse.LOCK. Im Log nur Modus und Ergebnis.
    Routen (1.2.0, aus routen_loeschen.py): POST /api/deck/loeschen {modus, deck}, POST /api/deck/wiederherstellen
    {modus, eintrag}, GET /api/deck/papierkorb?modus=. IDs streng geprueft (ergebnisse.deck_ok, Eintrag per Muster),
    nie ein Pfad aus der Eingabe. Gesperrt wie Umbenennen (A.lock), danach Seite neu bauen wie nach dem Speichern.
EN: Moves a deck file into a trash folder and back; nothing is ever deleted. Routes check ids strictly and hold A.lock.
Aufruf / usage: import deckloeschen; deckloeschen.liste("arena")  |  routen.py sammelt GET/POST ein
"""

import logging
import os
import re
from datetime import datetime
from pathlib import Path

import ergebnisse

VERSION = "1.2.0"  # 1.2.0: Routen aus routen_loeschen.py; 1.1.1: Doku Spielweise bleibt liegen
log = logging.getLogger("deckloeschen")
MODI = ("arena", "papier")
KORB = "papierkorb"
# Eintrag im Papierkorb: <id> oder <id>.<Zeitstempel>[-n]
EINTRAG_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]{0,59})(\.\d{8}-\d{6}(?:-\d{1,3})?)?")
FORMAT_RE = re.compile(r"\s*#\s*Format:\s*(.+)", re.I)
TEXTE = {
    "fehlt": ("Deck nicht gefunden.", "Deck not found."),
    "kollision": (
        "Ein Deck mit diesem Namen gibt es schon. Nichts wurde überschrieben.",
        "A deck with this name already exists. Nothing was overwritten.",
    ),
    "modus": ("Modus ungültig.", "Invalid mode."),
}


def _fehler(art: str) -> dict:
    de, en = TEXTE[art]
    return {"ok": False, "art": art, "fehler": {"de": de, "en": en}}


def _ordner(modus: str) -> Path | None:
    return ergebnisse._ordner(modus)  # eine Quelle fuer die Deck-Ordner (Tests lenken ergebnisse.HERE um)


def korb(modus: str) -> Path:
    return _ordner(modus) / KORB


def loeschen(modus: str, did: str) -> dict:
    """Deckdatei in den Papierkorb verschieben. -> {"ok","eintrag"} oder Fehler (art: fehlt)."""
    o = _ordner(modus)
    if o is None or not ergebnisse.DECK_RE.fullmatch(str(did)):
        return _fehler("modus" if o is None else "fehlt")
    with ergebnisse.LOCK:
        quelle = o / f"{did}.txt"
        if not quelle.is_file():
            return _fehler("fehlt")
        k = korb(modus)
        k.mkdir(exist_ok=True)
        name, i = did, 0
        while (k / f"{name}.txt").exists():
            stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
            name = f"{did}.{stamp}" + (f"-{i}" if i else "")
            i += 1
        quelle.rename(k / f"{name}.txt")  # rename: ueberschreibt unter Windows nie
        os.utime(k / f"{name}.txt")  # Dateizeit = Loeschzeit: Papierkorb sortiert und zeigt danach
    log.info("deck in papierkorb modus=%s", modus)
    return {"ok": True, "eintrag": name}


def wiederherstellen(modus: str, eintrag: str) -> dict:
    """Datei aus dem Papierkorb zurueck an den Platz der ID; gibt es die ID wieder, Fehler "kollision"."""
    o = _ordner(modus)
    m = EINTRAG_RE.fullmatch(eintrag) if isinstance(eintrag, str) else None
    if o is None or not m:
        return _fehler("modus" if o is None else "fehlt")
    did = m.group(1)
    with ergebnisse.LOCK:
        quelle = korb(modus) / f"{eintrag}.txt"
        if not quelle.is_file():
            return _fehler("fehlt")
        ziel = o / f"{did}.txt"
        if ziel.exists():
            return _fehler("kollision")
        quelle.rename(ziel)
    log.info("deck wiederhergestellt modus=%s", modus)
    return {"ok": True, "id": did}


def liste(modus: str) -> list[dict]:
    """Papierkorb des Modus, zuletzt geloescht zuerst: [{"eintrag","id","format","zeit"}] (zeit: Loeschzeit)."""
    o = _ordner(modus)
    if o is None or not korb(modus).is_dir():
        return []
    out = []
    for p in sorted(korb(modus).glob("*.txt"), key=lambda x: x.stat().st_mtime, reverse=True):
        m = EINTRAG_RE.fullmatch(p.stem)
        if not m:
            continue
        try:
            kopf = p.read_text(encoding="utf-8", errors="replace").splitlines()[:5]
        except OSError:
            kopf = []
        fmt = next((f.group(1).strip() for z in kopf if (f := FORMAT_RE.match(z))), "")
        zeit = datetime.fromtimestamp(p.stat().st_mtime).isoformat(sep=" ", timespec="minutes")
        out.append({"eintrag": p.stem, "id": m.group(1), "format": fmt, "zeit": zeit})
    return out


# ---------- Routen ----------
def _antwort(code: int, de: str, en: str) -> tuple:
    return code, {"fehler": {"de": de, "en": en}}


def _app():
    import routen  # noqa: PLC0415 - erst zur Laufzeit: routen importiert dieses Modul

    return routen.A


def _gesperrt() -> tuple | None:
    import umbenennen  # noqa: PLC0415

    if umbenennen.offen():
        return _antwort(409, "Altes Umbenennen offen, erst reparieren.", "Previous rename still open, repair first.")
    return None


def _nachbau(app, modus: str, did: str | None) -> tuple[bool, list]:
    """Arena: deckbau.py fuer die ID (out\\deck_<id>.arena.txt), dann Seite neu bauen wie nach dem Speichern."""
    if did and modus == "arena":
        app.run([*app.PY, "deckbau.py", did])
    ok, teile = app.bauen("", nur_seite=True)
    return ok, [list(t) for t in teile]


def g_papierkorb(q):
    modus = q.get("modus", "arena")
    if modus not in MODI:
        return _antwort(400, "Modus ungültig.", "Invalid mode.")
    return 200, {"eintraege": liste(modus)}


def p_loeschen(d):
    modus, did = d.get("modus"), d.get("deck")
    if modus not in MODI or not ergebnisse.deck_ok(did, modus):
        return _antwort(400, "Deck oder Modus ungültig.", "Invalid deck or mode.")
    return _lauf(modus, lambda: loeschen(modus, did), None)


def p_wiederherstellen(d):
    modus, eintrag = d.get("modus"), d.get("eintrag")
    m = EINTRAG_RE.fullmatch(eintrag) if isinstance(eintrag, str) else None
    if modus not in MODI or not m:
        return _antwort(400, "Eintrag oder Modus ungültig.", "Invalid entry or mode.")
    return _lauf(modus, lambda: wiederherstellen(modus, eintrag), m.group(1))


def _lauf(modus: str, aktion, did_nach: str | None) -> tuple:
    """Unter A.lock (nicht parallel zu Speichern, Umbenennen, Neubau); danach die Seite neu bauen."""
    if (g := _gesperrt()) is not None:
        return g
    app = _app()
    if not app.lock.acquire(blocking=False):
        return _antwort(409, "Ein Lauf ist noch nicht fertig.", "A run is still in progress.")
    try:
        r = aktion()
        log.info("deck papierkorb modus=%s ok=%s", modus, r["ok"])
        if not r["ok"]:
            return {"fehlt": 404, "kollision": 409}.get(r["art"], 400), {"ok": False, "fehler": r["fehler"]}
        ok, teile = _nachbau(app, modus, did_nach)
        return 200, {**r, "ok": True, "gebaut": ok, "teile": teile}
    finally:
        app.lock.release()


GET = {"/api/deck/papierkorb": g_papierkorb}
POST = {"/api/deck/loeschen": p_loeschen, "/api/deck/wiederherstellen": p_wiederherstellen}


def selbsttest() -> None:
    """Ungueltige Eingaben geben 400, ohne Dateien und ohne Server."""
    for boese in ("../x", "", None, "a/b", "papierkorb/x", "x" * 61):
        assert p_loeschen({"modus": "arena", "deck": boese})[0] == 400, boese  # noqa: S101
        assert p_wiederherstellen({"modus": "arena", "eintrag": boese})[0] == 400, boese  # noqa: S101
    assert p_loeschen({"modus": "x", "deck": "a"})[0] == 400  # noqa: S101
    assert g_papierkorb({"modus": "x"})[0] == 400  # noqa: S101
