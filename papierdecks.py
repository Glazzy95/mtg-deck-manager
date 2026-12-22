"""papierdecks 1.0.3: Papier-Decks in decks\\papier\\<id>.txt (getrennt von Arena).
DE: Schreiben, Kopieren aus Arena, Regelpruefung als Hinweis (Datei wird immer geschrieben).
EN: Paper decks in their own folder; rule errors are shown as notes, never block saving.
"""

import logging
import os
import re
from datetime import datetime
from pathlib import Path

import atomar
import deckbau
import decknamen
import papierdb
import papierregeln
import preise
import verlauf

VERSION = "1.0.3"
log = logging.getLogger("papierdecks")
HERE = Path(__file__).resolve().parent
ORDNER = HERE / "decks" / "papier"  # Tests lenken das um
ARENA = HERE / "decks"
KOPIE = {"Standard": "Standard", "Explorer": "Pioneer", "Brawl": "Commander"}  # alles andere -> Modern
WINDOWS_GERAET = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", re.IGNORECASE)
FMT_ZEILE = re.compile(r"\s*#\s*Format:", re.IGNORECASE)
NAME_SCHRIFT = "Der Name braucht lateinische Buchstaben oder Ziffern. / The name needs Latin letters or digits."


UNVOLLSTAENDIG = {"de": "Name, Format und Liste nötig.", "en": "Name, format and list needed."}


def gibt_es(did: str) -> dict:
    return {
        "de": f"Ein Deck „{did}“ gibt es schon. Anderen Namen wählen.",
        "en": f"A deck “{did}” already exists. Choose another name.",
    }


def deck_id(name) -> str:
    """Dateiname aus dem Decknamen: nur A-Z, 0-9, - und _ (kein Pfad moeglich). Kein Text: leer."""
    if not isinstance(name, str):
        return ""
    did = re.sub(r"[^A-Za-z0-9_-]+", "-", decknamen.latein(name)).strip("-_")[:60]
    return "" if WINDOWS_GERAET.fullmatch(did) else did  # CON, NUL, COM1 ... sind unter Windows keine Dateinamen


def name_schrift(name) -> bool:
    """True, wenn der Name Zeichen ohne lateinische Entsprechung hat und deshalb keine ID ergibt."""
    return isinstance(name, str) and not deck_id(name) and any(ord(c) > 127 for c in name)


def _fehlerzeilen(fmt: str, text: str) -> list:
    """Regelfehler als eine Teil-Zeile mit ✗-Zeilen (leer = keine)."""
    _, main, side, _ = deckbau.parse_lines(text.splitlines())
    try:
        fehler, _ = papierregeln.pruefen(
            fmt,
            main,
            side,
            papierdb.mit_kand(
                papierdb.lesen().get("karten", {}),
                {*main, *side},
                preise.standard()["karten"],
            ),
        )
    except Exception as e:  # Regelpruefung darf das Speichern nie kippen; kein Text der Ausnahme
        log.error("regeln %s", type(e).__name__)
        return []
    if not fehler:
        return []
    return [
        [
            "Regeln",
            True,
            {
                "de": "\n".join("✗ " + f["de"] for f in fehler),
                "en": "\n".join("✗ " + f["en"] for f in fehler),
            },
        ]
    ]


def _schreiben(did: str, fmt: str, roh: str) -> None:
    zeilen = [z for z in roh.splitlines() if not FMT_ZEILE.match(z)]
    ORDNER.mkdir(parents=True, exist_ok=True)
    ziel = ORDNER / f"{did}.txt"
    atomar.schreiben(ziel, f"# Format: {fmt}\n" + "\n".join(zeilen).strip() + "\n")


def _nachladen(text: str) -> None:
    """Unbekannte Karten bei Scryfall nachholen; best effort, nur Anzahl im Log."""
    _, main, side, _ = deckbau.parse_lines(text.splitlines())
    try:
        r = papierdb.nachladen(sorted({*main, *side}))
        log.info("nachladen neu=%s unbekannt=%s", r.get("neu"), len(r.get("unbekannt") or []))
    except Exception as e:
        log.error("nachladen %s", type(e).__name__)


VERALTET = {
    "de": "Deck wurde in einem anderen Fenster geändert oder gelöscht, nichts gespeichert. Text sichern und Seite neu laden. Hilft das nicht: im Sync-Menü „Nur neu bauen“.",
    "en": "Deck was changed or deleted in another window, nothing saved. Copy your text and reload the page. If that does not help: “Rebuild only” in the sync menu.",
}


def stand(pfad) -> str | None:
    """Aenderungszeit wie "geaendert" in der Seite (ISO, Sekunden); None, wenn die Datei fehlt."""
    try:
        return datetime.fromtimestamp(os.path.getmtime(pfad)).isoformat(timespec="seconds")
    except OSError:
        return None


def speichern(d: dict) -> tuple[bool, list, str | None]:
    """Papier-Deck aus dem Editor; -> (ok, teile, id). Regelfehler: ok bleibt True."""
    did, fmt, roh = deck_id(d.get("name", "")), d.get("format"), d.get("text", "")
    if not did and name_schrift(d.get("name")):
        return False, [["Deck", False, NAME_SCHRIFT]], None
    if not did or fmt not in papierregeln.FORMATE or not isinstance(roh, str) or not roh.strip():
        return False, [["Deck", False, UNVOLLSTAENDIG]], None
    if deckbau.menge_zu_gross(roh.splitlines()):
        return False, [["Deck", False, deckbau.MENGE_ZU_GROSS]], None
    if d.get("stand") and d["stand"] != stand(ORDNER / f"{did}.txt"):
        return False, [["Deck", False, VERALTET]], None
    if (ORDNER / f"{did}.txt").exists() and d.get("ueberschreiben") is not True:
        return False, [["Deck", False, gibt_es(did)]], None
    verlauf.sichern(did, "papier")
    _schreiben(did, fmt, roh)
    log.info("papier-deck gespeichert %s", did)
    _nachladen(roh)
    teile = [["Deck", True, did], *_fehlerzeilen(fmt, roh)]
    return True, teile, did


def kopieren(arena_id: str) -> tuple[int, dict]:
    """Arena-Deck als neues Papier-Deck (gleiche id); 409 wenn es schon existiert."""
    quelle = ARENA / f"{arena_id}.txt"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}", str(arena_id)) or not quelle.is_file():
        return 404, {
            "ok": False,
            "id": None,
            "teile": [["Deck", False, {"de": "Deck nicht gefunden.", "en": "Deck not found."}]],
        }
    if (ORDNER / f"{arena_id}.txt").exists():
        return 409, {
            "ok": False,
            "id": arena_id,
            "teile": [["Deck", False, {"de": "Papier-Deck gibt es schon.", "en": "The paper deck already exists."}]],
        }
    roh = deckbau.text_lesen(quelle)
    fmt = KOPIE.get(deckbau.parse_lines(roh.splitlines())[0], "Modern")
    _schreiben(arena_id, fmt, roh)
    log.info("papier-deck kopiert %s", arena_id)
    _nachladen(roh)
    return 200, {
        "ok": True,
        "id": arena_id,
        "teile": [["Deck", True, arena_id], *_fehlerzeilen(fmt, roh)],
    }


def selbsttest() -> None:
    assert deck_id("Mein Deck: Über/..\\x") == "Mein-Deck-Ueber-x" and deck_id("../..") == ""  # noqa: S101
    assert KOPIE.get("Explorer") == "Pioneer" and KOPIE.get("Historic", "Modern") == "Modern"  # noqa: S101
    assert speichern({"name": "x", "format": "Legacy", "text": "4 Opt"})[2] is None  # noqa: S101
    assert speichern({"name": "../..", "format": "Modern", "text": "4 Opt"})[2] is None  # noqa: S101
    assert kopieren("../app")[0] == 404 and kopieren(None)[0] == 404  # noqa: S101


if __name__ == "__main__":
    selbsttest()
    print("selbsttest ok", VERSION)
