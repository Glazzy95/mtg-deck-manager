"""Deck-Versionen in decks/verlauf/<id>/YYYYMMDD-HHMMSS.txt (alte Fassung vor dem Ueberschreiben). Nichts wird geloescht.
Papier (modus="papier"): dieselbe Struktur unter decks/papier/."""

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import deckbau

VERSION = "1.1.0"
log = logging.getLogger("verlauf")

BASIS = Path(__file__).resolve().parent / "decks"  # Tests lenken das um
V_RE = re.compile(r"\d{8}-\d{6}")
ID_RE = re.compile(r"[\w.\- ]+")  # Aufrufer prueft die Deck-ID; hier nur Schutz vor Pfadtricks


def _basis(modus: str) -> Path | None:
    return BASIS if modus == "arena" else BASIS / "papier" if modus == "papier" else None


def _ordner(did: str, modus: str = "arena") -> Path | None:
    b = _basis(modus)
    return b / "verlauf" / did if b and ID_RE.fullmatch(did) and did not in (".", "..") else None


def _versionen(did: str, modus: str = "arena") -> list[Path]:
    o = _ordner(did, modus)
    return sorted(o.glob("*.txt"), reverse=True) if o and o.is_dir() else []


def sichern(did: str, modus: str = "arena") -> bool:
    """Aktuelle decks/<did>.txt als Version ablegen, nur wenn sie vom neuesten Stand abweicht."""
    o, b = _ordner(did, modus), _basis(modus)
    if not o or not (b / f"{did}.txt").is_file():
        return False
    cur = b / f"{did}.txt"
    text = cur.read_bytes()
    alt = _versionen(did, modus)
    if alt and alt[0].read_bytes() == text:
        return False
    t = datetime.now()
    while (o / f"{t:%Y%m%d-%H%M%S}.txt").exists():  # zwei Speicherungen in einer Sekunde
        t += timedelta(seconds=1)
    o.mkdir(parents=True, exist_ok=True)
    (o / f"{t:%Y%m%d-%H%M%S}.txt").write_bytes(text)
    log.info("version gesichert %s %s", did, f"{t:%Y%m%d-%H%M%S}")
    return True


def _lesen(did: str, v: str | None, modus: str = "arena"):
    """(Format, main, side) der Version v bzw. des aktuellen Decks; None wenn es fehlt."""
    b = _basis(modus)
    if b is None or not ID_RE.fullmatch(did):
        return None
    p = b / f"{did}.txt" if v is None else (_ordner(did, modus) or b) / f"{v}.txt"
    if not p.is_file():
        return None
    fmt, main, side, _ = deckbau.parse(p)
    return fmt, main, side


def liste(did: str, modus: str = "arena") -> dict:
    out = []
    for p in _versionen(did, modus):
        r = _lesen(did, p.stem, modus)
        if r and V_RE.fullmatch(p.stem):
            d = datetime.strptime(p.stem, "%Y%m%d-%H%M%S")
            out.append(
                {"v": p.stem, "datum": d.isoformat(sep=" "), "karten": sum(r[1].values()), "side": sum(r[2].values())}
            )
    return {"deck": did, "versionen": out}


def _delta(a: dict, b: dict) -> tuple[list, list]:
    """Von a nach b: (hinzu, weg) als [[n, name]], nach Name sortiert."""
    plus = [[b[k] - a.get(k, 0), k] for k in sorted(b) if b[k] > a.get(k, 0)]
    minus = [[a[k] - b.get(k, 0), k] for k in sorted(a) if a[k] > b.get(k, 0)]
    return plus, minus


def diff(did: str, v: str, gegen: str | None, modus: str = "arena") -> dict:
    """Wie ging es von Version v zu gegen (None = aktuelles Deck): plus = neu dabei, minus = weggefallen."""
    leer = {"plus": [], "minus": [], "side_plus": [], "side_minus": [], "format_alt": None, "format_neu": None}
    a, b = _lesen(did, v, modus), _lesen(did, gegen, modus)
    if a is None or b is None:
        return leer
    plus, minus = _delta(a[1], b[1])
    sp, sm = _delta(a[2], b[2])
    return {"plus": plus, "minus": minus, "side_plus": sp, "side_minus": sm, "format_alt": a[0], "format_neu": b[0]}
