"""rotplan 1.2.2: Rotations-Planer. Welche Karten rotieren, Status je Deck, Ersatzkarten.
DE: Quelle der Rotation ist rotation.json (wie seite_bauen: Karte rotiert, wenn alle Standard-Drucke aus
    rotierenden Sets stammen). Ersatz nur aus Sets ausserhalb der Rotation.
EN: Source is rotation.json. Replacements only from sets outside the rotation.
"""

import ast
import json
import logging
from pathlib import Path

import budget
import deckbau
import papierregeln
import preise

VERSION = "1.2.3"
HERE = Path(__file__).resolve().parent
LOG = logging.getLogger("rotplan")
MAXERSATZ = 3
GESCHWAECHT = 8  # so viele rotierende Kopien darf ein Deck haben, wenn alle Ersatz haben
_cache: dict = {}  # je Modus: {modus: (key, data)}


def rotierend(sets, rot: set) -> bool:
    """True, wenn die Karte nur in rotierenden Sets gedruckt wurde (leere Setliste = unbekannt = nein)."""
    return bool(sets) and {s.upper() for s in sets} <= rot


def rot_sets(rot: dict) -> set:
    return {s.upper() for s in rot.get("sets", [])}


def _ersatz_arena(karte, alle, farben, db, rot, eigen, kaufbar):
    """Eigene Karten zuerst (budget.kandidaten), dann craftbare mit Seltenheit. -> [[name, info]]."""
    out = [[n, "own"] for n, _ in budget.kandidaten(karte, alle, farben, db, eigen)]
    k = db.get(karte, {})
    ht, mw = budget.haupttyp(k.get("typ")), budget.manawert(k.get("kosten"))
    if ht != "Land":
        roh = [
            (abs(mw2 - mw), r, n, rar)
            for n, ht2, mw2, f2, r, rar in kaufbar
            if ht2 == ht and f2 <= farben and abs(mw2 - mw) <= 1 and alle.get(n, 0) < 4
        ]
        out += [[n, rar] for _, _, n, rar in sorted(roh)[: MAXERSATZ - len(out)] if n not in {o[0] for o in out}]
    return out[:MAXERSATZ]


def _ersatz_papier(karte, alle, farben, db, rot):
    """Papier: Ersatz aus budget.ersatz_papier; bei kaputten Daten leer."""
    try:
        kand = preise.standard().get("karten", {})
        ok = {n: v for n, v in kand.items() if n in db and not rotierend(db[n].get("sets"), rot)}
        if karte in kand:
            ok[karte] = kand[karte]  # Quellkarte muss dabei sein, sonst liefert ersatz_papier nichts
        elif karte in db:  # z. B. Nichtbasisland: nicht in papier_standard, Daten aus der Arena-Kartenliste (db)
            q = db[karte]
            ok[karte] = {
                "typ": budget.haupttyp(q.get("typ")),
                "mw": budget.manawert(q.get("kosten")),
                "farbe": q.get("farbe") or "",
                "eur": 0.0,
            }
        return [[n, eur] for n, eur in budget.ersatz_papier(karte, alle, farben, ok)][:MAXERSATZ]
    except (TypeError, ValueError, KeyError, AttributeError, OSError):
        LOG.warning("ersatz_papier unbrauchbar, Ersatz leer")
        return []


def _namen() -> dict:
    """{deck_id: {"de","en"}} aus den Dict-Literalen in seite_bauen.py (ohne es zu importieren; es baut beim Import die Seite)."""
    p = HERE / "seite_bauen.py"
    try:
        baum = ast.parse(p.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return {}
    aus = {}
    for n in ast.walk(baum):
        if isinstance(n, ast.Dict):
            try:
                d = {
                    k.value: ast.literal_eval(v)
                    for k, v in zip(n.keys, n.values, strict=True)
                    if isinstance(k, ast.Constant)
                }
            except ValueError:
                continue
            nm = d.get("name")
            if (
                isinstance(d.get("id"), str)
                and isinstance(nm, dict)
                and isinstance(nm.get("de"), str)
                and isinstance(nm.get("en"), str)
            ):
                aus[d["id"]] = {"de": nm["de"], "en": nm["en"]}
    return aus


def _deck(did, pfad, db, rot, modus, eigen, kaufbar, namen):
    fmt, main, side, _ = deckbau.parse(str(pfad))
    karten = [c for t in (main, side) for c in t if not papierregeln.ist_basic(c)]
    unbekannt = [c for c in karten if c not in db]
    if modus == "papier":
        # nur Standard-Decks; fehlende Karten werden nicht als rotierend gewertet, nur gemeldet
        if fmt != "Standard" or not karten:
            return None
    elif fmt != "Standard":  # kein Standard-Deck: rotiert nichts (wie seite_bauen)
        return None
    karten = [c for c in karten if c in db]  # unbekannte Karten rotieren nicht, werden nur gemeldet
    alle = budget.zaehlen(main, side)
    rotk = sorted(c for c in set(karten) if rotierend(db[c].get("sets"), rot))
    farben = budget.deckfarben(set(alle), db)
    ersatz = []
    for c in rotk:
        e = (
            _ersatz_papier(c, alle, farben, db, rot)
            if modus == "papier"
            else _ersatz_arena(c, alle, farben, db, rot, eigen, kaufbar)
        )
        ersatz.append([c, e])
    kopien = sum(alle[c] for c in rotk)
    if not rotk:
        status = "ok"
    elif kopien <= GESCHWAECHT and all(e for _, e in ersatz):
        status = "geschwaecht"
    else:
        status = "kaputt"
    fallback = did.replace("-", " ").replace("_", " ")
    hinweis = (
        {
            "de": f"{len(unbekannt)} Karten nicht in den Standard-Daten, nicht geprüft.",
            "en": f"{len(unbekannt)} cards not in the Standard data, not checked.",
        }
        if unbekannt
        else None
    )
    out = {
        "id": did,
        "name": ({} if modus == "papier" else namen.get(did)) or {"de": fallback, "en": fallback},
        "status": status,
        "rotierend": [[c, alle[c]] for c in rotk],
        "ersatz": ersatz,
    }
    if hinweis:
        out["hinweis"] = hinweis
    return out


def rotation(modus: str, *, ordner=None, rot=None, db=None) -> dict:
    """{"wann","sets","decks":[{"id","name","status","rotierend":[[name,n]],"ersatz":[[alt,[[neu,info]]]]}]}.
    Die Schluesselwoerter ordner/rot/db sind nur fuer Tests."""
    standard = HERE / "decks" / ("papier" if modus == "papier" else "")
    ordner = Path(ordner) if ordner else standard
    pfade = [
        HERE / "rotation.json",
        HERE / "out" / "karten_Standard.json",
        HERE / "out" / "preise.json",
        HERE / "seite_bauen.py",
    ]
    dateien = sorted(ordner.glob("*.txt"))
    key = (
        modus,
        tuple(p.stat().st_mtime if p.exists() else 0 for p in [*pfade, *dateien]),
        tuple(p.name for p in dateien),
    )
    test = ordner != standard or rot is not None or db is not None
    if not test and _cache.get(modus, (None,))[0] == key:
        return _cache[modus][1]
    if rot is None:
        try:
            rot = json.loads(pfade[0].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rot = {"sets": [], "wann": None}
    if db is None:
        db = (deckbau.kartendb("Standard") or {}).get("karten", {})
    rs = rot_sets(rot)
    eigen = [p for p in budget.eigene(db) if not rotierend(db[p[0]].get("sets"), rs)]
    kaufbar = [
        (
            n,
            budget.haupttyp(k["typ"]),
            budget.manawert(k["kosten"]),
            set(k.get("farbe", "")),
            budget.RANG.get(k["seltenheit"], 0),
            k["seltenheit"],
        )
        for n, k in db.items()
        if k.get("besitz", 0) < 4 and not rotierend(k.get("sets"), rs) and not papierregeln.ist_basic(n)
    ]
    namen = _namen()
    decks = []
    for p in dateien:
        try:
            d = _deck(p.stem, p, db, rs, modus, eigen, kaufbar, namen)
        except (OSError, ValueError, KeyError):
            LOG.warning("Deck %s uebersprungen", p.stem)
            continue
        if d:
            decks.append(d)
    rang = {"kaputt": 0, "geschwaecht": 1, "ok": 2}
    decks.sort(key=lambda d: (rang[d["status"]], d["id"]))
    out = {"wann": rot.get("wann"), "sets": sorted(rs), "decks": decks}
    if not test:
        _cache[modus] = (key, out)
    LOG.info("rotation modus=%s decks=%d", modus, len(decks))
    return out
