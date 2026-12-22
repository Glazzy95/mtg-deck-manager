"""meta 1.4.1: Meta-Decks: Archetypen aus decks/meta/*.txt (voll) und Meta-Abgleich.
DE: Kopfzeile "# Meta: <Name>, <Quelle> (<Datum>)". Farbpaare "farben:XY" und "?" gibt es immer dazu.
EN: Archetypes come from decks/meta/*.txt; colour pairs and "?" are always appended.
"""

import json
import logging
import re
from itertools import combinations
from pathlib import Path

import deckbau
import papierdb
import papierregeln
import papiersammlung
import rotplan
from preise import standard as papier_standard

HERE = Path(__file__).resolve().parent
KOPF = re.compile(r"#\s*Meta:\s*(.+?),\s*(.+?)\s*\((?:.*?,\s*)?(\d\d\.\d\d\.\d{4})\)\s*$")
FARBEN = "WUBRG"
_cache: dict = {"key": None, "data": None}
_abgl: dict = {"key": None, "data": None}
VERSION = "1.4.1"
LOG = logging.getLogger("meta")


def _farben(pfad: Path, fmt_karten: dict) -> str:
    """Farben der Nicht-Land-Karten, in WUBRG-Reihenfolge."""
    try:
        _fmt, main, _side, _suf = deckbau.parse(str(pfad))
    except (OSError, ValueError):
        return ""
    cols = set()
    for name in main:
        cols |= set(fmt_karten.get(name, {}).get("farbe", ""))
    return "".join(c for c in FARBEN if c in cols)


def archetypen() -> list:
    """[{"id","name","farben","quelle"}..., {"id":"farben:UB","name":{de,en}}..., {"id":"?","name":{de,en}}]."""
    dateien = sorted((HERE / "decks" / "meta").glob("*.txt"))
    kdb = HERE / "out" / "karten_Standard.json"
    key = tuple(p.stat().st_mtime for p in [*dateien, *([kdb] if kdb.exists() else [])])
    if key == _cache["key"]:
        return _cache["data"]
    try:
        karten = json.loads(kdb.read_text(encoding="utf-8")).get("karten", {})
    except (OSError, ValueError):
        karten = {}
    out = []
    for p in dateien:
        kopf = next((z for z in p.read_text(encoding="utf-8", errors="replace").splitlines() if z.startswith("# Meta:")), "")
        m = KOPF.match(kopf)
        name, quelle, datum = (m.group(1), m.group(2), m.group(3)) if m else (p.stem, "", "")
        out.append({"id": p.stem, "name": name, "farben": _farben(p, karten), "quelle": quelle, "datum": datum})
    for a, b in combinations(FARBEN, 2):
        out.append({"id": f"farben:{a}{b}", "name": {"de": f"Farben {a}{b}", "en": f"Colours {a}{b}"}})
    out.append({"id": "?", "name": {"de": "Unbekannt", "en": "Unknown"}})
    _cache.update(key=key, data=out)
    return out


def _preise() -> dict | None:
    try:
        return json.loads((HERE / "out" / "preise.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _eine(
    a: dict, p: Path, by: dict, preise: dict | None, rot: set, besitz: dict | None = None, pdb: dict | None = None
) -> dict:
    fmt, main, side, _ = deckbau.parse(str(p))
    kdb = deckbau.kartendb(fmt)
    db = (kdb or {}).get("karten", {})
    alle = {c: main.get(c, 0) + side.get(c, 0) for c in set(main) | set(side)}
    tot, miss = deckbau.craft_need([(fmt, main, side)], by)
    basic = papierregeln.ist_basic
    karten = [c for c in alle if not basic(c)]
    ges = sum(alle.values())
    if besitz is None:  # Arena
        hat = sum(n if basic(c) else min(n, deckbau.owned(c, by, kdb)) for c, n in alle.items())
        legal = all(c in db for c in karten) if kdb else None  # None = Kartendaten fehlen
    else:  # Papier: eigene Karten, Legalitaet aus papierdb (Format des Decks)
        pdb = pdb or {}
        fehlen = {c: n - papiersammlung.anzahl(besitz, c) for c, n in alle.items() if not basic(c)}
        hat = ges - sum(max(0, m) for m in fehlen.values())
        miss = {
            c: ((pdb.get(c) or {}).get("selten") or db.get(c, {}).get("seltenheit"), m)
            for c, m in fehlen.items()
            if m > 0
        }
        # Karte ohne Daten gilt nicht als illegal; nur bekannte Karten mit legal[fmt] is False machen es
        legal = not any(((pdb.get(c) or {}).get("legal") or {}).get(fmt.lower()) is False for c in karten)
    eur, ohne, fehlt_eur = None, 0, None
    if preise is not None:
        pk = preise.get("karten", {})
        eur = round(sum(n * (pk.get(c, {}).get("eur") or 0) for c, n in alle.items()), 2)
        ohne = sum(1 for c in karten if not pk.get(c, {}).get("eur"))
        if besitz is not None:  # Papier-Sammlung: nur fehlende Kopien, Basics frei
            fehlt_eur = round(
                sum(
                    max(0, n - papiersammlung.anzahl(besitz, c)) * (pk.get(c, {}).get("eur") or 0)
                    for c, n in alle.items()
                    if not basic(c)
                ),
                2,
            )
    return {
        "id": a["id"],
        "name": a["name"],
        "farben": a.get("farben", ""),
        "quelle": a.get("quelle", ""),
        "legal": legal,
        "rotiert": sorted(c for c in karten if rotplan.rotierend(db.get(c, {}).get("sets"), rot)),
        "besitz_anteil": round(hat / ges, 3) if ges else 0,
        "need": {r[0]: tot[r] for r in deckbau.RAR},
        "fehlend": [[c, r or "?", m] for c, (r, m) in sorted(miss.items())],
        "eur": eur,
        "fehlt_eur": fehlt_eur,  # eur minus eigene Papier-Karten (None ausserhalb Papier)
        "ohne_preis": ohne,  # Anzahl verschiedener Karten ohne Preis (eur ist dann eine Untergrenze)
    }


def abgleich(modus: str) -> dict:
    """Meta-Listen gegen Sammlung, Legalitaet, Rotation und Preise; modus arena|papier."""
    liste = [a for a in archetypen() if "datum" in a]
    pfade = [HERE / "out" / n for n in ("mtga_collection.json", "preise.json", "karten_Standard.json")]
    pfade += [papiersammlung.DATEI, papierdb._datei()]
    key = (
        modus,
        tuple(p.stat().st_mtime if p.exists() else 0 for p in [HERE / "rotation.json", *pfade]),
        tuple(a["id"] for a in liste),
        tuple((HERE / "decks" / "meta" / f"{a['id']}.txt").stat().st_mtime for a in liste),
    )
    if key == _abgl["key"]:
        return _abgl["data"]
    try:
        by = deckbau.collection()
    except OSError:  # Papier-Modus ohne Arena-Sammlung: leer statt 500
        if modus != "papier":
            raise
        by = {}
    preise = _preise() if modus == "papier" else None
    besitz = papiersammlung.vorn(papiersammlung.lesen()["karten"]) if modus == "papier" else None
    pdb = None
    if modus == "papier":  # Tauschkandidaten (papier_standard) ergaenzen, was papierdb noch nicht kennt
        kand = papier_standard()["karten"]
        pdb = papierdb.mit_kand(papierdb.lesen()["karten"], kand, kand)
    try:
        rot = rotplan.rot_sets(json.loads((HERE / "rotation.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        rot = set()
    decks = []
    for a in liste:
        try:
            decks.append(_eine(a, HERE / "decks" / "meta" / f"{a['id']}.txt", by, preise, rot, besitz, pdb))
        except (OSError, ValueError):
            LOG.warning("Meta-Deck %s uebersprungen", a["id"])
    if modus == "papier":
        decks.sort(key=lambda d: (d["eur"] is None, d["eur"] or 0))
    else:
        decks.sort(key=lambda d: (d["need"]["m"] + d["need"]["r"], sum(d["need"].values())))
    stand = (preise or {}).get("stand") if modus == "papier" else (deckbau.kartendb("Standard") or {}).get("log_datum")
    out = {"stand": stand, "decks": decks}
    _abgl.update(key=key, data=out)
    LOG.info("abgleich modus=%s decks=%d", modus, len(decks))
    return out
