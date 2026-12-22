"""Paper decks for the page (seite_bauen.py). v1.2.1 (Statistik aus manarechner / statistics from manarechner)
DE: Liest decks\\papier\\*.txt (nur oberste Ebene), out\\papier_karten.json und ergebnisse_papier.json und liefert
    Deck-Objekte im Format der Arena-Decks (plus modus, cmd, legal, ident). Ohne Kartendaten werden die Karten
    trotzdem gelistet. Log: nur Anzahlen.
EN: Reads decks\\papier\\*.txt (top level only), out\\papier_karten.json and ergebnisse_papier.json and returns
    deck objects shaped like the Arena decks (plus modus, cmd, legal, ident). Without card data the cards are
    still listed. Log: counts only.
Aufruf / usage: import papierseite; papierseite.decks()   (seite_bauen.py ruft das auf)
"""

import json
import logging
from datetime import datetime
from pathlib import Path

import deckbau
import decknamen
import manarechner
import papierregeln
import rotplan
import spielweise
from papierregeln import FORMATE

VERSION = "1.2.1"  # 1.2.1: Statistik aus manarechner (statistik.py entfaellt); 1.2.0: Spielweise von Claude
HERE = Path(__file__).resolve().parent
log = logging.getLogger("papierseite")
LEGAL = (("S", "standard"), ("P", "pioneer"), ("M", "modern"), ("C", "commander"))
LEER = {"de": "", "en": ""}


def _json(p, leer):
    try:
        x = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return leer
    return x if isinstance(x, type(leer)) else leer


def _buchst(v):
    """Farbangabe als Zeichenkette ("UR" oder ["U", "R"])."""
    return "".join(v) if isinstance(v, (list, tuple)) else str(v or "")


def _legal(k, key):
    lg = k.get("legal")
    v = lg.get(key) if isinstance(lg, dict) else None
    return v is True or v == "legal"


def _stats(fmt, main, side, db):
    """Kurve, Pips, Starthand (manarechner.deck_stats); ohne Kartendaten leer."""
    if not db:
        return {}
    try:
        return manarechner.deck_stats(fmt, main, side, db)
    except Exception as e:  # Statistik ist Beiwerk, nie die Seite stoppen
        log.warning("Statistik uebersprungen: %s", type(e).__name__)
        return {}


def _deck(f, db, erg, rot, std):
    fmt, main, side, _ = deckbau.parse(str(f))
    if fmt not in FORMATE:
        fmt = "Standard"
    cmd = fmt == "Commander"
    namen = [c for part in (main, side) for c in part]
    karten = sorted({c for c in namen if not papierregeln.ist_basic(c)})
    # Farben ersatzweise aus der Arena-Datenbank (shortcut: nur Standard-DB, Karten nur in Pioneer/Modern fehlen weiter)
    kd = lambda c: db.get(c) or std.get(c) or {}  # noqa: E731
    farben = {x for c in namen for x in _buchst(kd(c).get("farbe"))}
    quelle = [side] if cmd else [main, side]  # Commander: Identitaet des Kommandeurs
    ident = {x for part in quelle for c in part for x in _buchst(kd(c).get("ident") or kd(c).get("farbe"))}
    legal = "".join(b for b, key in LEGAL if karten and all(c in db and _legal(db[c], key) for c in karten))
    unbekannt = sum(1 for c in karten if c not in db)
    name = decknamen.anzeige(f.stem)
    b = erg.get(f.stem)
    d = {
        "id": f.stem,
        "modus": "papier",
        "eigen": True,
        "cmd": cmd,
        "pips": [x for x in "WUBRG" if x in farben],
        "ident": "".join(x for x in "WUBRG" if x in ident),
        "name": {"de": name, "en": name},
        "format": {"de": fmt, "en": fmt},
        "archetype": {"de": "Papier-Deck", "en": "Paper deck"},
        "idea": LEER,
        "plan": [],
        "keys": [],
        "mull": LEER,
        "weak": LEER,
        "tips": {"de": [], "en": []},
        "code": "",
        "quelle": deckbau.text_lesen(f),
        "geaendert": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds"),
        "fmt": fmt,
        "need": {},
        "miss": [],
        "cards": [
            [
                n,
                c,
                {k: db.get(c, {}).get(k) or "" for k in ("kosten", "typ", "pt", "text")},
                str(db.get(c, {}).get("selten") or ""),
            ]
            for part in (main, side)
            for c, n in part.items()
        ],
        "nmain": len(main),
        "modi": legal,
        "legal": legal,
        "bracket": None,
        "rotiert": [c for c in karten if fmt == "Standard" and rotplan.rotierend(std.get(c, {}).get("sets"), rot)],
        "bilanz": [[x[0], x[1]] for x in b if isinstance(x, list) and len(x) > 1] if isinstance(b, list) else [],
        "stats": _stats(fmt, main, side, db),
        "unbekannt": unbekannt,
        # leere Legalitaet heisst sonst "nirgends legal"; die Seite zeigt diesen Text statt der leeren Liste
        "legal_hinweis": {
            "de": f"unbekannt, {unbekannt} {'Karte' if unbekannt == 1 else 'Karten'} ohne Daten",
            "en": f"unknown, {unbekannt} {'card' if unbekannt == 1 else 'cards'} without data",
        }
        if unbekannt
        else None,
    }
    # Spielweise von Claude (decks\papier\spielweise\<id>.json) ersetzt die leeren Texte; sw = {stand, veraltet}
    return spielweise.anwenden(d, f.parent / spielweise.ORDNER / f"{f.stem}.json", main, side)


def decks(basis=None, std=None, rot=None):
    """-> Liste der Papier-Decks (nach Dateiname); basis, std (Arena-Standard-Karten), rot (Rotationssets) nur Tests."""
    b = Path(basis) if basis else HERE
    ordner = b / "decks" / "papier"
    if not ordner.is_dir():
        return []
    db = _json(b / "out" / "papier_karten.json", {}).get("karten", {})
    db = db if isinstance(db, dict) else {}
    erg = _json(b / "ergebnisse_papier.json", {})
    if rot is None:
        rot = rotplan.rot_sets(_json(HERE / "rotation.json", {}))
    if std is None:  # gleiche Quelle wie der Rotations-Reiter: Arena-Standard-DB; fehlt sie, rotiert nichts
        std = (deckbau.kartendb("Standard") or {}).get("karten", {})
    out = []
    for f in sorted(ordner.glob("*.txt")):
        try:
            out.append(_deck(f, db, erg, rot, std))
        except Exception as e:  # ein kaputtes Deck darf die Seite nicht stoppen
            log.warning("Papier-Deck uebersprungen: %s", type(e).__name__)
    log.info("papierseite: %d Decks, %d Karten in der Datenbank", len(out), len(db))
    return out
