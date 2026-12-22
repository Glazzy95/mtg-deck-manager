"""deckbild 1.0.0: Kopfbild eines Decks aus Scryfall (Bildformat "art") mit Kuenstlername, samt Route.
DE: Karte = Kommandeur, sonst die seltenste, haeufigste Nichtland-Karte des Hauptdecks.
    Bild nach out\\bilder\\<sid>-art.webp, Name und Kuenstler nach out\\deckbilder.json; danach kein Netz mehr.
    Ohne Kuenstlername kein Bild (Scryfall-Regel).
    Route: GET /api/deckbild?modus=&deck= -> {bild, karte, kuenstler}; offline oder ohne Karte ist bild null.
EN: Deck header art from Scryfall with the artist's name, cached locally. No artist, no image (Scryfall's rule).
Test: python -I _test\\test_deckbild.py
"""

import http.client
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import deckbau
import ergebnisse
import papierdb
import papierregeln
import preise

VERSION = "1.0.0"
log = logging.getLogger("app.deckbild")
BILDER = Path(__file__).resolve().parent / "out" / "bilder"  # Tests lenken um
HOST = "cards.scryfall.io"
MAXBYTES = 2 * 1024 * 1024
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
RANG = {"mythic": 3, "rare": 2, "uncommon": 1}
LEER = {"bild": None, "karte": None, "kuenstler": None}
_lock = threading.Lock()  # ein Abruf zur selben Zeit, schuetzt auch die JSON-Datei
SPERRE = 300  # Sekunden ohne Netzversuch nach einem Netzfehler: offline wartet nicht jedes Deck auf das Zeitlimit
_offline = {"bis": 0.0}


class Offline(OSError):
    """Netz war eben nicht erreichbar: kein neuer Versuch."""


def _netz(fn, *a):
    """fn(*a) mit Sperrzeit nach Netzfehlern; eine HTTP-Antwort (404 usw.) heisst: online."""
    if time.monotonic() < _offline["bis"]:
        raise Offline
    try:
        return fn(*a)
    except urllib.error.HTTPError:
        raise
    except (OSError, http.client.HTTPException):
        _offline["bis"] = time.monotonic() + SPERRE
        raise


class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_a):
        return None  # 3xx wird zum HTTPError


_opener = urllib.request.build_opener(_KeineWeiterleitung)


def _karte(modus: str, deck_id: str) -> tuple[str, dict] | None:
    """(Name, papierdb-Eintrag) der Karte fuer das Bild; laedt fehlende Kartendaten einmal nach."""
    fmt, main, side, _ = deckbau.parse(str(ergebnisse._ordner(modus) / f"{deck_id}.txt"))
    vorrat = side if fmt in ("Brawl", "Commander") and side else main
    # Arena-Neufassungen "A-Name" unter dem Papiernamen, sonst doppelt im Papier-Kartenpool
    zahl = {n.removeprefix("A-"): z for n, z in vorrat.items() if not papierregeln.ist_basic(n)}
    namen = list(zahl)
    db = papierdb.lesen()["karten"]
    fehlt = [n for n in namen if not papierdb.karte(n, db)]
    if fehlt and time.monotonic() >= _offline["bis"]:
        if papierdb.nachladen(fehlt).get("offline"):
            _offline["bis"] = time.monotonic() + SPERRE
        db = papierdb.lesen()["karten"]
    wahl = [(n, k) for n in namen if (k := papierdb.karte(n, db)) and UUID.fullmatch(str(k.get("sid")))]
    wahl = [x for x in wahl if "Land" not in (x[1].get("typ") or "")] or wahl
    return max(wahl, key=lambda x: (RANG.get(x[1].get("selten"), 0), zahl[x[0]], x[1].get("mw") or 0), default=None)


def _laden(url: str) -> bytes:
    u = urllib.parse.urlsplit(url)
    if (u.scheme, u.netloc) != ("https", HOST):
        raise ValueError("fremde Adresse")
    req = urllib.request.Request(url, headers={"User-Agent": preise.UA, "Accept": "image/webp"})  # noqa: S310
    with _opener.open(req, timeout=preise.TIMEOUT) as r:
        daten = r.read(MAXBYTES + 1)
    if len(daten) > MAXBYTES or daten[:4] != b"RIFF" or daten[8:12] != b"WEBP":
        raise ValueError("kein WebP oder zu gross")
    return daten


def holen(modus: str, deck_id: str) -> dict:
    with _lock:
        wahl = _karte(modus, deck_id)
        if not wahl:
            return LEER
        sid = wahl[1]["sid"]
        ziel, liste = BILDER / f"{sid}-art.webp", BILDER.parent / "deckbilder.json"
        alle = preise._lesen_strikt(liste)  # gesperrt: OSError, nicht ueberschreiben
        if sid not in alle or not ziel.is_file():
            c = _netz(preise._http, f"/cards/{sid}")
            seite = c if c.get("image_uris") else (c.get("card_faces") or [{}])[0]
            kuenstler, url = seite.get("artist") or c.get("artist"), (seite.get("image_uris") or {}).get("art")
            if not kuenstler or not url or c.get("image_status") in ("missing", "placeholder"):
                return LEER
            daten = _netz(_laden, url)
            ziel.parent.mkdir(parents=True, exist_ok=True)
            preise.atomar.schreiben(ziel, daten)
            alle[sid] = {"karte": seite.get("name") or wahl[0], "kuenstler": kuenstler}
            preise._schreiben(liste, alle)
        return {"bild": f"/bild/{ziel.name}", **alle[sid]}


def g_deckbild(q):
    modus, deck = q.get("modus", "arena"), q.get("deck")
    if modus not in ("arena", "papier") or not ergebnisse.deck_ok(deck, modus):
        return 400, {"fehler": {"de": "Deck oder Modus ungültig.", "en": "Invalid deck or mode."}}
    try:
        return 200, holen(modus, deck)
    except (OSError, ValueError, http.client.HTTPException) as e:  # offline: die Seite zeigt weiter das Farbband
        log.warning("deckbild: %s", type(e).__name__)
        return 200, LEER


GET = {"/api/deckbild": g_deckbild}
POST: dict = {}
