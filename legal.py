"""legal 1.1.0: Arena-Deck legal machen (Vorschlag fuer den Editor, speichert nichts).
DE: Tauscht jede Karte, die laut deckbau.kartendb(fmt) im Format nicht legal ist, gegen eine legale Karte:
    gleicher Haupttyp, Farben in den Deckfarben (gleiche oder enthaltene Farben bevorzugt), Manawert +-1
    (naeher bevorzugt). Reihenfolge: zuerst im Besitz mit genug freien Kopien, sonst nach geringster Seltenheit.
    Hoechstens 4 Kopien je Karte (Basislaender frei), auch mit Karten, die schon im Deck sind.
    Nichtbasisland -> legales Land, das nur Deckfarben erzeugt (moeglichst dieselben Farben), sonst Basislaender
    nach Farbanteil. Ohne Ersatz: Karte entfernen; Luecken im Hauptdeck mit Basislaendern auffuellen.
    Sideboard genauso, aber ohne Auffuellen. Deterministisch: gleiche Eingabe, gleiches Ergebnis.
EN: Swaps every card that is not legal in the format for a legal card with the same main type, colours within
    the deck colours, mana value +-1. Owned copies first, then lowest rarity. At most 4 copies (basics free).
    Nonbasic land -> legal land of the deck colours, else basics by colour share. No replacement: remove the card,
    fill the main deck back up with basics. Sideboard the same, without filling. Deterministic.
Reuses budget.haupttyp/manawert/RANG/BASIS (same heuristics as the budget swap).
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I laesst den Skriptordner weg
import budget  # noqa: E402
import deckbau  # noqa: E402
import papierregeln  # noqa: E402

VERSION = "1.1.0"  # 1.1.0: Brawl (Singleton, Kommandeur-Identitaet, Kommandozone fest)
WUBRG = "WUBRG"
# Kartendaten einer nicht legalen Karte: erst das eigene Format, dann die groesseren Arena-Listen
INFO_FORMATE = ("Timeless", "Historic", "Explorer", "Alchemy", "Standard")
ADD = re.compile(r"Add ([^.|]*)")
SYMBOL = re.compile(r"\{([WUBRG])\}")


def landfarben(k):
    """Farben, die ein Land erzeugt: {X} nur aus "Add ..."-Teilen (keine Aktivierungskosten)."""
    return {f for teil in ADD.findall((k or {}).get("text", "")) for f in SYMBOL.findall(teil)}


def _info(c, db):
    if c in db:
        return db[c]
    for f in INFO_FORMATE:
        k = ((deckbau.kartendb(f) or {}).get("karten") or {}).get(c)
        if k:
            return k
    return None


def _pool(db, brawl=False):
    """Legale Nicht-Basis-Karten des Formats: (Name, Haupttyp, Manawert, Farben, Rang, Besitz<=4, Landfarben)."""
    out = []
    for name, k in db.items():
        if papierregeln.ist_basic(name):
            continue
        ht = budget.haupttyp(k.get("typ"))
        out.append(
            (
                name,
                ht,
                budget.manawert(k.get("kosten")),
                set(k["ident"] if brawl and isinstance(k.get("ident"), str) else k.get("farbe") or ""),
                budget.RANG.get(k.get("seltenheit"), 0),
                min(k.get("besitz") or 0, 4),
                landfarben(k) if ht == "Land" else set(),
            )
        )
    return out


def _waehle(k, rest, alle, farben, pool, grenze=4):
    """Bester Ersatz fuer rest Kopien der Karte k: (Name, Kopien) oder None."""
    ht, mw, fc = budget.haupttyp(k.get("typ")), budget.manawert(k.get("kosten")), set(k.get("farbe") or "")
    lf = landfarben(k) if ht == "Land" else set()
    best, zahl = None, deckbau.kopien(alle, {})
    for name, ht2, mw2, f2, rang, besitz, lf2 in pool:
        if ht2 != ht:
            continue
        frei = grenze - zahl.get(deckbau.gleich(name), 0)  # Brawl: Singleton
        if frei <= 0:
            continue
        if ht == "Land":
            if not lf2 or not lf2 <= farben:
                continue
            nah = (-len(lf2 & lf), len(lf2 - lf))
        else:
            if not f2 <= farben or abs(mw2 - mw) > 1:
                continue
            nah = (0 if f2 <= fc else 1, abs(mw2 - mw))
        m = min(rest, frei)
        fehlt = besitz - alle.get(name, 0) < m  # nicht genug eigene Kopien
        key = (fehlt, rang if fehlt else 0, nah, name)
        if best is None or key < best[0]:
            best = (key, name, m)
    return best[1:] if best else None


def _gewicht(teile, infos):
    """Farbanteil fuer Basislaender: Mana-Symbole in den Kosten, sonst Kartenfarben."""
    w = {}
    for teil in teile:
        for c, n in teil.items():
            for ch in (infos.get(c) or {}).get("kosten") or "":
                if ch in WUBRG:
                    w[ch] = w.get(ch, 0) + n
    if not w:
        for teil in teile:
            for c, n in teil.items():
                for ch in (infos.get(c) or {}).get("farbe") or "":
                    w[ch] = w.get(ch, 0) + n
    return w


def basislaender(n, gewicht):
    """n Basislaender nach Farbanteil (groesster Rest, bei Gleichstand WUBRG-Reihenfolge): {Name: Anzahl}."""
    fs = [f for f in WUBRG if gewicht.get(f)]
    if n <= 0 or not fs:
        return {}
    tot = sum(gewicht[f] for f in fs)
    roh = {f: n * gewicht[f] / tot for f in fs}
    out = {f: int(roh[f]) for f in fs}
    for f in sorted(fs, key=lambda f: (-(roh[f] - out[f]), WUBRG.index(f)))[: n - sum(out.values())]:
        out[f] += 1
    return {budget.BASIS[f]: k for f, k in out.items() if k}


def _text(roh, main, side, suf, kommandeur=False):
    """Kommentarzeilen bleiben; Karten mit Druck aus der Eingabe behalten ihn. Brawl: Commander statt Sideboard."""
    zeile = lambda c, n: f"{n} {c}" + (f" ({suf[c][0]}) {suf[c][1]}" if c in suf else "")  # noqa: E731
    z = [x.strip() for x in roh.splitlines() if x.strip().startswith("#")]
    if kommandeur:
        z += ["Commander"] + [zeile(c, n) for c, n in side.items() if n > 0] + [""]
        side = {}
    z += ["Deck"] + [zeile(c, n) for c, n in main.items() if n > 0]
    if any(n > 0 for n in side.values()):
        z += ["", "Sideboard"] + [zeile(c, n) for c, n in side.items() if n > 0]
    return "\n".join(z)


def legal_machen(roh, fmt=None):
    """roh = Editor-Text. -> dict (siehe unten) oder None, wenn die Kartenliste des Formats fehlt."""
    fmt0, main, side, suf = deckbau.parse_lines(roh.splitlines(), fmt if fmt in budget.FORMATE else "Standard")
    fmt = fmt if fmt in budget.FORMATE else fmt0
    kdb = deckbau.kartendb(fmt)
    if kdb is None:
        return None
    db = kdb["karten"]
    ok_ = lambda c: papierregeln.ist_basic(c) or c in db  # noqa: E731
    infos = {c: _info(c, db) for c in budget.zaehlen(main, side)}
    farben = {
        f
        for c, k in infos.items()
        if k and budget.haupttyp(k.get("typ")) != "Land"
        for f in (k.get("farbe") or "")
    }
    brawl = fmt == "Brawl"
    kmd = next(iter(side), None)
    if brawl and kmd in infos and infos[kmd]:  # Brawl: erlaubt ist die Farbidentitaet des Kommandeurs
        farben = deckbau.ident(kmd, infos[kmd])
    gewicht = _gewicht((main, side), infos)
    pool = _pool(db, brawl)
    alle = {c: n for c, n in budget.zaehlen(main, side).items() if ok_(c)}
    getauscht, entfernt, luecke = {}, [], 0
    neu_teile = []
    for teil in (main, side):
        neu = {}
        if brawl and teil is side:  # Kommandozone nie automatisch tauschen
            neu_teile.append(dict(side))
            continue
        for c, n in teil.items():
            if ok_(c):
                neu[c] = neu.get(c, 0) + n
                continue
            k, rest = infos.get(c), n
            while rest > 0 and k:
                b = _waehle(k, rest, alle, farben, pool, 1 if brawl else 4)
                if not b:
                    break
                name, m = b
                neu[name] = neu.get(name, 0) + m
                alle[name] = alle.get(name, 0) + m
                getauscht[(c, name)] = getauscht.get((c, name), 0) + m
                rest -= m
            if rest and k and budget.haupttyp(k.get("typ")) == "Land":  # kein legales Land: Basislaender
                for name, m in basislaender(rest, gewicht).items():
                    neu[name] = neu.get(name, 0) + m
                    getauscht[(c, name)] = getauscht.get((c, name), 0) + m
                    rest -= m
            if rest:
                entfernt.append([c, rest])
                if teil is main:
                    luecke += rest
        neu_teile.append(neu)
    main2, side2 = neu_teile
    aufgefuellt = 0
    for name, m in basislaender(luecke, gewicht).items():  # Hauptdeck wieder auf die alte Kartenzahl
        main2[name] = main2.get(name, 0) + m
        aufgefuellt += m
    fehler = deckbau.check(main2, side2, kdb)
    geaendert = bool(getauscht or entfernt)
    return {
        "format": fmt,
        "text": _text(roh, main2, side2, suf, fmt == "Brawl") if geaendert else roh,
        "getauscht": [[a, n, m] for (a, n), m in getauscht.items()],
        "entfernt": entfernt,
        "aufgefuellt": aufgefuellt,
        "anzahl": [sum(main2.values()), sum(side2.values())],
        "vorher": [sum(main.values()), sum(side.values())],
        "fehler": fehler,
        "ok": not fehler if brawl else not any(e["de"].endswith(deckbau.NICHT_LEGAL) for e in fehler),
        "geaendert": geaendert,
    }


if __name__ == "__main__":
    assert landfarben({"text": "{T}: Add {U} or {R}. | {3oW}, {T}: Draw."}) == {"U", "R"}  # noqa: S101
    assert basislaender(5, {"U": 3, "R": 1}) == {"Island": 4, "Mountain": 1}  # noqa: S101
    assert basislaender(2, {"U": 1, "R": 1}) == {"Island": 1, "Mountain": 1} and basislaender(3, {}) == {}  # noqa: S101
    print("selbsttest ok", VERSION)
