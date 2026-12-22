"""papiersammlung 1.1.0: eigene Papier-Karten in papier_sammlung.json {"stand","karten":{name:n}}.
DE: Atomar geschrieben, n 0..999, 0 entfernt, Preise aus preise.lesen(). Log: nur Anzahlen, nie Kartennamen.
    Neu: GET /api/papier/einkauf?decks=a,b&budget=50 (Einkaufsliste ueber mehrere Decks, nur Preis-Cache).
EN: Own paper cards, written atomically; n 0..999, 0 removes; prices from preise.lesen(). Log: counts only.
    New: GET /api/papier/einkauf (shopping list across several decks, price cache only).
"""

import json
import logging
import re
import sys
import threading
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I laesst den Skriptordner weg
import atomar  # noqa: E402

VERSION = "1.1.0"
DATEI = Path(__file__).resolve().parent / "papier_sammlung.json"  # Tests lenken das um
MAX = 999
LOG = logging.getLogger("papiersammlung")
_lock = threading.Lock()


class Besitz(dict):
    """Sammlung nach Vorderseite zusammengefasst (siehe vorn); anzahl() ist darauf O(1)."""


def _vorn(name: str) -> str:
    return name.split(" // ")[0]


def vorn(besitz: dict) -> Besitz:
    """{name: n} -> {Vorderseite: Summe}; 'A // B' und 'A' zaehlen zusammen."""
    out = Besitz()
    for k, n in besitz.items():
        out[_vorn(k)] = out.get(_vorn(k), 0) + n
    return out


def anzahl(besitz: dict, name: str) -> int:
    """Kopien von name in besitz; beide Schreibweisen von Doppelkarten (Vorderseite) zaehlen."""
    return (besitz if isinstance(besitz, Besitz) else vorn(besitz)).get(_vorn(name), 0)


def _n(v) -> int:
    return min(MAX, max(0, v)) if isinstance(v, int) and not isinstance(v, bool) else 0


def _roh() -> dict:
    d = json.loads(atomar.lesen(DATEI))
    if not isinstance(d["karten"], dict):
        raise ValueError("karten")
    return d


def _sauber(k: dict) -> dict:
    return {n: m for n, v in k.items() if isinstance(n, str) and (m := _n(v))}


def lesen() -> dict:
    try:
        d = _roh()
        k = d["karten"]
    except (OSError, ValueError, KeyError, TypeError):
        return {"stand": None, "karten": {}}
    return {"stand": d.get("stand"), "karten": _sauber(k)}


class Unlesbar(OSError):
    """Sammlungsdatei vorhanden, aber nicht lesbar: Schreiben verweigert."""

    meldung = {
        "de": "Sammlungsdatei unlesbar, nichts geschrieben.",
        "en": "Collection file unreadable, nothing written.",
    }


def _bestand() -> tuple[dict, dict]:
    """Karten als Grundlage zum Schreiben: genau einmal lesen. Fehlt = leer, sonst Unlesbar (nie ueberschreiben)."""
    try:
        roh = _roh()["karten"]
    except FileNotFoundError:
        return {}, {}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Unlesbar("unlesbar") from e
    # Eintraege, die _sauber nicht zaehlt (z. B. "4" statt 4): beim Schreiben unveraendert lassen
    fremd = {n: v for n, v in roh.items() if not (isinstance(v, int) and not isinstance(v, bool))}
    return _sauber(roh), fremd


def _schreiben(karten: dict) -> dict:
    out = {"stand": date.today().isoformat(), "karten": dict(sorted(karten.items()))}
    atomar.schreiben(DATEI, json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    LOG.info("gespeichert: %d Karten", len(karten))
    return out


def setzen(neu: dict) -> dict:
    """Ersetzt Mengen {name: n}; n 0 entfernt. Liefert lesen()."""
    with _lock:
        k, fremd = _bestand()
        for name, v in neu.items():
            k[name] = _n(v)
            fremd.pop(name, None)
        _schreiben({**fremd, **{n: m for n, m in k.items() if m}})
    return lesen()


def plus(neu: dict) -> dict:
    """Addiert Mengen {name: n} (Summe hoechstens 999). Liefert lesen()."""
    with _lock:
        k, fremd = _bestand()
        for name, v in neu.items():
            k[name] = _n(k.get(name, 0) + _n(v))
            fremd.pop(name, None)
        _schreiben({**fremd, **{n: m for n, m in k.items() if m}})
    return lesen()


def wert() -> dict:
    """Summe n * eur; ohne_preis = Anzahl verschiedener Karten ohne Preis."""
    import preise  # spaet: preise <-> papierdb <-> Sammlung

    pk = preise.lesen()["karten"]
    summe, ohne = 0.0, 0
    for name, n in lesen()["karten"].items():
        e = (pk.get(name) or {}).get("eur")
        if isinstance(e, int | float) and not isinstance(e, bool):
            summe += n * e
        else:
            ohne += 1
    return {"wert_eur": round(summe, 2), "ohne_preis": ohne}


# ---------- Einkaufsliste ueber mehrere Decks ----------
DECKS = Path(__file__).resolve().parent / "decks" / "papier"  # Tests lenken das um
DECK_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}")
BUDGET_MAX = 100000
MAX_DECKS = 200


def einkauf(ids: list[str] | None, budget: float | None) -> dict:
    """Fehlliste: je Karte hoechster Bedarf ueber die Decks minus Besitz (Annahme: ein Exemplar liegt in mehreren
    Decks). Preise nur aus dem Cache; guenstigste zuerst, ohne Preis am Ende. Mit budget: ab der ersten Zeile, die
    nicht mehr passt, abgeschnitten; Karten ohne Preis entfallen dann (Kosten unbekannt)."""
    import deckbau  # spaet, wie preise
    import papierregeln
    import preise

    alle = sorted(p.stem for p in DECKS.glob("*.txt") if DECK_RE.fullmatch(p.stem))
    gewaehlt = alle if ids is None else [i for i in alle if i in ids]
    bedarf: dict[str, int] = {}
    voll: dict[str, str] = {}
    for did in gewaehlt:
        try:
            _, main, side, _ = deckbau.parse(str(DECKS / f"{did}.txt"))
        except (OSError, ValueError):
            continue
        je: dict[str, int] = {}
        for name in {*main, *side}:
            ziel = deckbau.gleich(name)  # "A-X", "X" und "X // Y" zaehlen als eine Karte
            je[ziel] = je.get(ziel, 0) + main.get(name, 0) + side.get(name, 0)
            voll[ziel] = max(voll.get(ziel, ""), name.removeprefix("A-"), key=len)  # "X // Y" anzeigen, nicht nur "X"
        for ziel, n in je.items():
            if not papierregeln.ist_basic(ziel):
                bedarf[ziel] = max(bedarf.get(ziel, 0), n)
    have = vorn(lesen()["karten"])
    pk = preise.lesen()["karten"]
    zeilen = []
    for ziel, n in bedarf.items():
        name = voll[ziel]
        fehlt = n - anzahl(have, name)
        if fehlt <= 0:
            continue
        e = (pk.get(name) or pk.get("A-" + name) or pk.get(_vorn(name)) or {}).get("eur")
        e = e if isinstance(e, int | float) and not isinstance(e, bool) else None
        zeilen.append({"name": name, "n": fehlt, "eur": e, "summe": None if e is None else round(fehlt * e, 2)})
    zeilen.sort(key=lambda z: (z["eur"] is None, z["eur"] or 0, z["name"]))
    ohne = sum(1 for z in zeilen if z["eur"] is None)
    abgeschnitten = 0
    if budget is not None:
        rest, keep = round(budget * 100), []  # in Cent: kein Float-Rest am Budgetrand
        for z in zeilen:
            if z["summe"] is None or round(z["summe"] * 100) > rest:
                break
            rest -= round(z["summe"] * 100)
            keep.append(z)
        abgeschnitten = len(zeilen) - len(keep)
        zeilen = keep
    LOG.info("einkauf: %d decks, %d zeilen", len(gewaehlt), len(zeilen))
    return {
        "verfuegbar": alle,
        "zeilen": zeilen,
        "summe": round(sum(z["summe"] or 0 for z in zeilen), 2),
        "ohne_preis": ohne,
        "abgeschnitten": abgeschnitten,
    }


def g_einkauf(q):
    """GET /api/papier/einkauf?decks=a,b&budget=50 (beides optional; decks fehlt = alle)."""
    roh = q.get("decks")
    ids = None
    if roh is not None:
        ids = str(roh).split(",") if roh else []
        if len(ids) > MAX_DECKS or not all(DECK_RE.fullmatch(i) for i in ids):
            return 400, {"fehler": {"de": "Deck ungültig.", "en": "Invalid deck."}}
    b = q.get("budget")
    if b not in (None, ""):
        try:
            b = float(b)
        except (TypeError, ValueError):
            b = -1.0
        if not 0 <= b <= BUDGET_MAX:  # NaN faellt hier ebenfalls durch
            return 400, {"fehler": {"de": "Budget ungültig.", "en": "Invalid budget."}}
    else:
        b = None
    return 200, einkauf(ids, b)


GET = {"/api/papier/einkauf": g_einkauf}
POST: dict = {}
