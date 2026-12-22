"""Deck-Analyse fuer den Deck-Editor (v0.5.0).
DE: Prueft eine eingefuegte Liste (Arena- oder Moxfield-Text) auf Legalitaet und Wildcard-Bedarf und schlaegt
    fuer fehlende Karten Ersatz aus der eigenen Sammlung vor (gleiche Farben, gleicher Haupttyp, Manawert +-1).
    budget=True tauscht so lange, bis der Bedarf in die Wildcards passt. Heuristik, keine Spielstaerke-Pruefung.
EN: Checks a pasted list for legality and wildcard need and suggests owned replacements (same colours, same main
    type, mana value +-1). budget=True swaps until the need fits the wildcards. Heuristic, not a strength check.
    modus="papier" (Standard, Pioneer, Modern, Commander): Regeln aus papierregeln, Preise aus preise.json,
    Sammlung aus papiersammlung; budget=True tauscht nur FEHLENDE teure Karten gegen guenstigere Standard-Karten
    (gefiltert nach Legalitaet/Identitaet), bis fehlt_eur <= budget_eur. Ersatz nur nach Preis gewaehlt.
EN: Paper mode: rules from papierregeln, prices from preise.json, owned copies from papiersammlung; budget=True
    swaps only MISSING expensive cards for cheaper Standard cards until fehlt_eur <= budget_eur.
"""

import json
import logging
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I laesst den Skriptordner weg
import deckbau  # noqa: E402
import papierdb  # noqa: E402
import papierregeln  # noqa: E402
import papiersammlung  # noqa: E402
import preise  # noqa: E402

log = logging.getLogger("budget")

VERSION = "0.5.0"  # 0.5.0: Brawl (Singleton, Identitaet, kein Budget-Text)
RANG = {"common": 0, "uncommon": 1, "rare": 2, "mythic": 3, "land": 0}
BASIS = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
FORMATE = ("Standard", "Alchemy", "Explorer", "Historic", "Timeless", "Brawl")


def manawert(kosten):
    """'2RR' -> 4, 'X1U' -> 2; Hybrid in Klammern zaehlt 1."""
    n = 0
    for tok in re.findall(r"\([^)]*\)|\d+|[A-Z]", kosten or ""):
        if tok.isdigit():
            n += int(tok)
        elif tok != "X":
            n += 1
    return n


def haupttyp(typ):
    for t in ("Land", "Cre", "Plane", "Inst", "Sorc", "Ench", "Art"):
        if t in (typ or ""):
            return t
    return typ or ""


def deckfarben(karten, db):
    return {f for c in karten for f in db.get(c, {}).get("farbe", "")}


def eigene(db, brawl=False):
    """Nur besessene Karten des Formats, vorberechnet: [(Name, Besitz, Haupttyp, Manawert, Farben, Rang)]."""
    return [
        (
            c,
            x["besitz"],
            haupttyp(x["typ"]),
            manawert(x["kosten"]),
            set(x["ident"] if brawl and isinstance(x.get("ident"), str) else x.get("farbe", "")),
            RANG.get(x["seltenheit"], 0),
        )
        for c, x in db.items()
        if x.get("besitz") and not papierregeln.ist_basic(c)
    ]


def kandidaten(karte, alle, farben, db, pool, grenze=4):
    """Eigene Karten als Ersatz, beste zuerst: (Name, verfuegbare Anzahl). alle = Deck + Sideboard zusammen.
    grenze = hoechste Kopienzahl (Brawl: 1)."""
    k = db.get(karte)
    if not k:
        return []
    ht, mw = haupttyp(k["typ"]), manawert(k["kosten"])
    if ht == "Land":  # Nichtbasisland -> Basisland der haeufigsten Deckfarbe
        pips = {}
        for c, n in alle.items():
            for ch in db.get(c, {}).get("kosten", ""):
                if ch in BASIS:
                    pips[ch] = pips.get(ch, 0) + n
        f = max(pips, key=pips.get) if pips else next(iter(sorted(farben)), "")
        return [(BASIS[f], 99)] if f in BASIS else []
    out, zahl = [], deckbau.kopien(alle, {})
    for name, besitz, ht2, mw2, f2, rang in pool:
        frei = min(besitz, grenze) - zahl.get(deckbau.gleich(name), 0)  # hoechstens 4 Kopien (Brawl 1), auch bei mehreren Drucken
        if frei > 0 and ht2 == ht and f2 <= farben and abs(mw2 - mw) <= 1:
            out.append((abs(mw2 - mw), -rang, name, frei))
    return [(n, frei) for *_, n, frei in sorted(out)[:3]]


def zaehlen(main, side):
    return {c: main.get(c, 0) + side.get(c, 0) for c in set(main) | set(side)}


def tauschen(fmt, main, side, db, by, wild, pool):
    """Tauscht fehlende Karten gegen eigene, bis der Bedarf in die Wildcards passt. Aendert main/side."""
    farben = deckfarben(set(main) | set(side), db)
    getauscht = []
    for _ in range(120):  # je Runde ein Tausch; Obergrenze gegen Endlosschleifen
        tot, miss = deckbau.craft_need([(fmt, main, side)], by)
        ueber = [r for r in deckbau.RAR if tot[r] > wild.get(r, 0)]
        alle = zaehlen(main, side)
        ziel = sorted((alle.get(c, 0), -RANG.get(r, 0), c, m) for c, (r, m) in miss.items() if r in ueber)
        ziel = [z for z in ziel if kandidaten(z[2], alle, farben, db, pool)]
        if not ziel:
            break
        _, _, c, m = ziel[0]  # Karte mit den wenigsten Kopien zuerst: 4er sind meist der Kern
        neu, frei = kandidaten(c, alle, farben, db, pool)[0]
        n = min(m, frei)
        for teil in (main, side):  # zuerst aus dem Deck, Rest aus dem Sideboard
            a = min(n, teil.get(c, 0))
            if a:
                teil[c] -= a
                teil[neu] = teil.get(neu, 0) + a
                n -= a
        getauscht.append([c, neu, min(m, frei) - n])
        for teil in (main, side):
            for k in [k for k, v in teil.items() if v <= 0]:
                del teil[k]
    return getauscht


def text(main, side, kommandeur=False):
    if kommandeur:  # Arena-Commander: Commander, Leerzeile, Deck
        return "\n".join(
            ["Commander"]
            + [f"{n} {c}" for c, n in side.items() if n > 0]
            + ["", "Deck"]
            + [f"{n} {c}" for c, n in main.items() if n > 0]
        )
    z = ["Deck"] + [f"{n} {c}" for c, n in main.items() if n > 0]
    if any(n > 0 for n in side.values()):
        z += ["", "Sideboard"] + [f"{n} {c}" for c, n in side.items() if n > 0]
    return "\n".join(z)


def _farbgewicht(alle, kand):
    """Farben nach Kartenzahl im Deck, haeufigste zuerst (fuer Basisland-Ersatz)."""
    w = {}
    for c, n in alle.items():
        for f in kand.get(c, {}).get("farbe", ""):
            w[f] = w.get(f, 0) + n
    return [f for f, _ in sorted(w.items(), key=lambda x: -x[1])]


def _ersatz(info, karte, alle, farben, kand):
    """Papier-Ersatz fuer eine Karte (info = {typ, mw, farbe}), beste zuerst: [(Name, eur, frei)], hoechstens 5."""
    ht, mw = info["typ"], info["mw"]
    if ht == "Land":  # Nichtbasisland -> Basisland der haeufigsten Deckfarbe
        fs = [f for f in _farbgewicht(alle, kand) + sorted(farben) if f in BASIS]
        b = BASIS[fs[0]] if fs else None
        e = kand.get(b, {}).get("eur", 0.0)
        return [(b, e, 99)] if b and b != karte else []
    out = []
    for name, k in kand.items():
        frei = 4 - alle.get(name, 0)
        if frei <= 0 or name == karte or k["typ"] != ht or not set(k["farbe"]) <= farben or abs(k["mw"] - mw) > 1:
            continue
        out.append((abs(k["mw"] - mw), k["eur"], name, frei))
    return [(n, e, f) for _, e, n, f in sorted(out)[:5]]


def ersatz_papier(karte, alle, farben, kandidaten):
    """Guenstige Standard-Ersatzkarten fuer karte: [(Name, eur)], beste zuerst (gleiche Farben, Haupttyp, MW +-1).
    alle = Deck + Sideboard {Name: n}; farben = Menge der Deckfarben; kandidaten = papier_standard["karten"]."""
    k = kandidaten.get(karte)
    if not k:
        return []
    info = {"typ": k["typ"], "mw": k["mw"]}
    return [(n, e) for n, e, _ in _ersatz(info, karte, alle, set(farben), kandidaten)]


HINWEIS_TAUSCH = {
    "de": "Ersatz nur nach Preis gewählt, Spielstärke nicht geprüft. Vor dem Kauf selbst ansehen.",
    "en": "Replacement chosen by price only, playing strength not checked. Look at it yourself before buying.",
}
HINWEIS_POOL = {
    "de": "Ersatz nur aus Standard-Karten.",
    "en": "Replacements come from Standard cards only.",
}


def _legal(fmt, name, kand, karten):
    for q in (kand.get(name), karten.get(name)):
        v = ((q or {}).get("legal") or {}).get(fmt.lower())
        if v is not None:
            return bool(v)
    return fmt == "Standard"  # Standardliste ohne legal-Feld: Standard-Karten sind Standard-legal


def _ers(c, alle, x):
    """Papier-Ersatz fuer Karte c nach Preis, beste zuerst: [(Name, eff_eur, max_Kopien, eur)], hoechstens 5.
    eff_eur = 0 bei Karten, die schon in der Sammlung liegen (nur deren freie Kopien zaehlen)."""
    k = x["info"](c)
    eur_c = x["eur"](c) or 0.0
    if k["typ"] == "Land":  # Nichtbasisland -> Basisland der haeufigsten erlaubten Farbe
        fs = [f for f in _farbgewicht(alle, x["farbk"]) + sorted(x["erlaubt"]) if f in BASIS and f in x["erlaubt"]]
        return [(BASIS[fs[0]], 0.0, 999, 0.0)] if fs and BASIS[fs[0]] != c else []
    out = []
    for name, q in x["kand"].items():
        if name == c or name in x["sperre"] or q["typ"] != k["typ"] or abs(q["mw"] - k["mw"]) > 1:
            continue
        if not set(q.get("ident") or q["farbe"]) <= x["erlaubt"] or not _legal(x["fmt"], name, x["kand"], x["karten"]):
            continue
        frei = papierregeln.grenze(x["fmt"], name, q) - alle.get(name, 0)
        eig = papiersammlung.anzahl(x["besitz"], name) - alle.get(name, 0)
        eff = 0.0 if eig > 0 else q["eur"]
        if frei > 0 and eff < eur_c:
            out.append((abs(q["mw"] - k["mw"]), eff, name, min(frei, eig) if eig > 0 else frei, q["eur"]))
    return [(n, e, m, p) for _, e, n, m, p in sorted(out)[:5]]


def _papier(main, side, fmt, budget, budget_eur, karten=None, besitz=None):
    kand = preise.standard()["karten"]
    if karten is None:
        karten = papierdb.lesen()["karten"]  # einmal lesen; nur nach dem Nachladen noch einmal
        fehlen = [c for c in zaehlen(main, side) if c not in karten]
        if fehlen:
            try:  # Karten in Deck/Preisen, aber nicht in papierdb: best effort holen
                papierdb.nachladen(fehlen)
            except Exception as e:  # Netz darf die Rechnung nie kippen
                log.warning("papierdb nachladen %s", type(e).__name__)
            karten = papierdb.lesen()["karten"]
    besitz = papiersammlung.vorn(papiersammlung.lesen()["karten"] if besitz is None else besitz)
    pr = preise.lesen()
    if budget_eur is None:
        budget_eur = pr["budget_eur"]
    cmd = fmt == "Commander"
    fehler, inf = papierregeln.pruefen(fmt, main, side, papierdb.mit_kand(karten, {*main, *side}, kand))
    basic = papierregeln.ist_basic
    eur = lambda c: pr["karten"].get(c, {}).get("eur", karten.get(c, {}).get("eur"))  # noqa: E731
    fehlt = lambda c, n: 0 if basic(c) else max(0, n - papiersammlung.anzahl(besitz, c))  # noqa: E731
    fehlsumme = lambda a: sum(fehlt(c, n) * (eur(c) or 0) for c, n in a.items())  # noqa: E731

    def info(c):
        k = karten.get(c) or {}
        if "typ" in k:
            return {"typ": haupttyp(k["typ"]), "mw": manawert(k.get("kosten"))}
        q = kand.get(c)
        return {"typ": haupttyp(q["typ"]), "mw": q["mw"]} if q else {"typ": "", "mw": 0}

    farbk = {**kand, **karten}
    alle = zaehlen(main, side)
    erlaubt = set(inf["ident"]) if cmd else {f for c in alle for f in farbk.get(c, {}).get("farbe", "")}
    x = {"fmt": fmt, "kand": kand, "karten": karten, "besitz": besitz, "eur": eur, "info": info, "farbk": farbk}
    x |= {"erlaubt": erlaubt, "sperre": set(side) if cmd else set()}

    def kt(name):
        k = karten.get(name) or {}
        return k.get("kosten") or kand.get(name, {}).get("kosten") or "", k.get("typ") or kand.get(name, {}).get("typ")

    getauscht = {}
    for _ in range(200 if budget else 0):
        alle = zaehlen(main, side)
        rest = fehlsumme(alle) - budget_eur
        if rest <= 0.005:
            break
        for _, c in sorted(
            ((fehlt(c, n) * eur(c), c) for c, n in alle.items() if fehlt(c, n) and eur(c) and c not in x["sperre"]),
            reverse=True,
        ):
            ers = _ers(c, alle, x)
            if ers:
                break
        else:
            break
        neu, eff, nmax, _ = ers[0]
        gain = eur(c) - eff
        n = min(math.ceil(rest / gain), fehlt(c, alle[c]), nmax)
        for teil in (main, side):  # zuerst aus dem Deck, dann aus dem Sideboard
            a = min(n, teil.get(c, 0))
            if a:
                teil[c] -= a
                teil[neu] = teil.get(neu, 0) + a
                n -= a
                g = getauscht.setdefault((c, neu), [c, neu, 0, 0.0, *kt(neu)])
                g[2] += a
                g[3] = round(g[3] + a * gain, 2)
        for teil in (main, side):
            for k in [k for k, v in teil.items() if v <= 0]:
                del teil[k]
    alle = zaehlen(main, side)
    fehlt_eur = round(fehlsumme(alle), 2)
    teuer = []
    for _, c in sorted(((fehlt(c, n) * eur(c), c) for c, n in alle.items() if fehlt(c, n) and eur(c)), reverse=True)[
        :8
    ]:
        ers = _ers(c, alle, x) if c not in x["sperre"] else []
        teuer.append([c, alle[c], eur(c), [[n, p, *kt(n)] for n, _, _, p in ers[:3]], fehlt(c, alle[c])])
    unbekannt = sorted(c for c in alle if c not in karten and c not in kand and not basic(c))
    hinweise = [HINWEIS_POOL] if fmt != "Standard" else []
    if unbekannt:
        hinweise.append(
            {
                "de": f"{len(unbekannt)} Karten ohne Daten (unbekannt): {', '.join(unbekannt[:5])}",
                "en": f"{len(unbekannt)} cards without data (unknown): {', '.join(unbekannt[:5])}",
            }
        )
    meldung = None
    if budget and fehlt_eur > budget_eur:
        meldung = {
            "de": "Budget reicht nicht: keine günstigere Karte mehr.",
            "en": "Budget not enough: no cheaper card left.",
        }
    return {
        "format": fmt,
        "anzahl": [sum(main.values()), sum(side.values())],
        "fehler": fehler,
        "kommandeur": inf["kommandeur"],
        "ident": inf["ident"],
        "modus": "papier",
        "summe_eur": round(sum(n * (eur(c) or 0) for c, n in alle.items()), 2),
        "fehlt_eur": fehlt_eur,
        "budget_eur": budget_eur,
        "ueber": fehlt_eur > budget_eur,
        "teuer": teuer,
        "ohne_preis": sorted(c for c in alle if eur(c) is None),
        "unbekannt": unbekannt,
        "getauscht": list(getauscht.values()),
        "meldung": meldung,
        "hinweise": hinweise,
        "hinweis_tausch": HINWEIS_TAUSCH,
        "text": text(main, side, cmd) if budget else None,
    }


def analyse(
    roh, fmt=None, wild=None, budget=False, neu_laden=True, modus="arena", budget_eur=None, karten=None, besitz=None
):
    # neu_laden: deckbau.kartendb folgt der Datei-mtime selbst (kein clear noetig)
    fmt0, main, side, _ = deckbau.parse_lines(roh.splitlines(), fmt if fmt in FORMATE else "Standard")
    if modus == "papier":  # karten/besitz nur fuer Tests: sonst papierdb und papiersammlung
        fmt = fmt if fmt in papierregeln.FORMATE else fmt0 if fmt0 in papierregeln.FORMATE else "Standard"
        return _papier(main, side, fmt, budget, budget_eur, karten, besitz)
    fmt = fmt if fmt in FORMATE else fmt0
    kdb = deckbau.kartendb(fmt)
    if kdb is None:
        return {
            "fehler": [
                {
                    "de": f"Kartenliste {fmt} fehlt: im Sync-Menü „Nur neu bauen“ wählen.",
                    "en": f"Card list {fmt} missing: choose “Rebuild only” in the sync menu.",
                }
            ]
        }
    db, by = kdb["karten"], deckbau.collection()
    brawl = fmt == "Brawl"
    pool = eigene(db, brawl)
    wild = wild or json.load(open(os.path.join(deckbau.HERE, "wildcards.json"), encoding="utf-8"))
    # Brawl: kein Auto-Tausch (Singleton und Kommandeur-Identitaet wuerden brechen)
    getauscht = tauschen(fmt, main, side, db, by, wild, pool) if budget and fmt != "Brawl" else []
    fehler = deckbau.check(main, side, kdb)
    tot, miss = deckbau.craft_need([(fmt, main, side)], by)
    farben = deckfarben(set(main) | set(side), db)
    kmd = next(iter(side), None)
    if brawl and kmd in db:  # Brawl: Ersatz nur in der Farbidentitaet des Kommandeurs, je Karte 1 Kopie
        farben = deckbau.ident(kmd, db[kmd])
    alle = zaehlen(main, side)
    return {
        "format": fmt,
        "anzahl": [sum(main.values()), sum(side.values())],
        "fehler": fehler,
        "need": tot,
        "wild": {r: wild.get(r, 0) for r in deckbau.RAR},
        "ueber": [r for r in deckbau.RAR if tot[r] > wild.get(r, 0)],
        "miss": [
            [c, r or "?", m, kandidaten(c, alle, farben, db, pool, 1 if brawl else 4)]
            for c, (r, m) in sorted(miss.items())
        ],
        "getauscht": getauscht,
        "text": text(main, side) if budget and not brawl else None,  # Brawl: kein Tausch, also kein Budget-Text
    }


def wildcard_rang(decks, wild, rot=(), top=15):
    """Rangliste der besten Crafts (Arena). decks = [{"id","name","miss":{Karte: (Seltenheit, Kopien)},"s","n"}].
    Punkte je Karte = Summe ueber ihre Decks von (1, oder 4 wenn es die einzige fehlende Karte des Decks ist)
    x (0,75 + 0,5 x Quote, Quote = (s+1)/(n+2): ohne Spiele 1,0), geteilt durch die Kopien; rotierend x 0,5.
    reicht = Wildcards reichen, wenn man die Liste von oben abarbeitet."""
    karten = {}
    for d in decks:
        faktor = 0.75 + 0.5 * (d.get("s", 0) + 1) / (d.get("n", 0) + 2)
        for c, (rar, m) in d["miss"].items():
            if rar not in deckbau.RAR:
                continue
            k = karten.setdefault(c, {"karte": c, "rar": rar, "m": 0, "decks": 0, "fertig": [], "punkte": 0.0})
            k["m"] = max(k["m"], m)
            k["decks"] += 1
            fertig = len(d["miss"]) == 1  # letzte fehlende Karte des Decks
            if fertig:
                k["fertig"].append(d["name"])
            k["punkte"] += (4 if fertig else 1) * faktor
    rest = {r: wild.get(r, 0) for r in deckbau.RAR}
    out = []
    for k in karten.values():
        k["rot"] = k["karte"] in rot
        k["punkte"] = round(k["punkte"] / k["m"] * (0.5 if k["rot"] else 1), 2)
        out.append(k)
    out.sort(key=lambda k: (-k["punkte"], -RANG.get(k["rar"], 0), k["karte"]))
    for k in out[:top]:
        k["reicht"] = rest[k["rar"]] >= k["m"]
        if k["reicht"]:
            rest[k["rar"]] -= k["m"]
    return out[:top]


def g_wildcard_rang(q):
    """GET /api/wildcard-rang: Top 15 Crafts ueber alle eigenen Decks (nur Arena). Logs: nur Anzahlen."""
    import decknamen  # noqa: PLC0415 - lazy: rotplan/ergebnisse importieren budget bzw. meta
    import ergebnisse  # noqa: PLC0415
    import rotplan  # noqa: PLC0415

    if q.get("modus", "arena") != "arena":
        return 400, {"fehler": {"de": "Nur im Arena-Modus.", "en": "Arena mode only."}}
    try:
        by = deckbau.collection()
    except (OSError, ValueError, KeyError, TypeError):
        return 200, {"liste": [], "wild": {}}  # noch keine oder kaputte Sammlung
    std = (deckbau.kartendb("Standard") or {}).get("karten", {})
    try:
        rot = rotplan.rot_sets(json.load(open(os.path.join(deckbau.HERE, "rotation.json"), encoding="utf-8")))
        wild = json.load(open(os.path.join(deckbau.HERE, "wildcards.json"), encoding="utf-8"))
    except (OSError, ValueError):
        rot, wild = set(), {}
    if not isinstance(wild, dict):
        wild = {}
    decks = []
    for f in sorted(os.listdir(os.path.join(deckbau.HERE, "decks"))):
        if not f.endswith(".txt") or decknamen.ist_fremd(f[:-4]):  # Arena-Vorlagen anderer Spieler zaehlen nicht
            continue
        try:
            fmt, main, side, _ = deckbau.parse(os.path.join(deckbau.HERE, "decks", f))
            if deckbau.kartendb(fmt) is None:
                continue
            miss = {c: v for c, v in deckbau.craft_need([(fmt, main, side)], by)[1].items() if v[0]}
            s, n = ergebnisse.siegquote(f[:-4])["gesamt"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if miss:
            decks.append({"id": f[:-4], "name": decknamen.anzeige(f[:-4]), "miss": miss, "s": s, "n": n})
    rotk = {c for d in decks for c in d["miss"] if rotplan.rotierend(std.get(c, {}).get("sets"), rot)}
    liste = wildcard_rang(decks, wild, rotk)
    log.info("wildcard-rang decks=%d zeilen=%d", len(decks), len(liste))
    return 200, {"liste": liste, "wild": {r: wild.get(r, 0) for r in deckbau.RAR}}


GET = {"/api/wildcard-rang": g_wildcard_rang}
POST: dict = {}


def _syn(besitz):
    """Testdaten ohne Dateien: X rare, Y/Z common, alles gruene Kreaturen."""
    k = {"X": ("rare", "1G"), "Y": ("common", "1G"), "Z": ("common", "2G"), "Forest": ("land", "")}
    deckbau._cache["Standard"] = {
        "karten": {
            c: {
                "seltenheit": r,
                "set": "xyz",
                "nr": "1",
                "besitz": papiersammlung.anzahl(besitz, c),
                "kosten": kk,
                "typ": "Land" if c == "Forest" else "Cre",
                "farbe": "" if c == "Forest" else "G",
            }
            for c, (r, kk) in k.items()
        }
    }
    deckbau.collection = lambda: {
        c: [{"count": n, "name": c, "set": "xyz", "collector_number": "1"}] for c, n in besitz.items()
    }
    return {"common": 99, "uncommon": 99, "rare": 0, "mythic": 0}


if __name__ == "__main__":
    import mtga_export  # Wildcard-Muster: mit und ohne Leerzeichen, letzter Block gewinnt

    alt = '"WildCardCommons": 5, "WildCardUnCommons":6,"WildCardRares" :7,"WildCardMythics":8 '
    neu = '"WildCardCommons":1,"WildCardUnCommons":2,"WildCardRares":3,"WildCardMythics":4'
    assert mtga_export.find_wildcards(alt + neu) == {"common": 1, "uncommon": 2, "rare": 3, "mythic": 4}  # noqa: S101
    assert mtga_export.find_wildcards(alt) == {"common": 5, "uncommon": 6, "rare": 7, "mythic": 8}  # noqa: S101
    assert mtga_export.find_wildcards("nichts") is None  # noqa: S101
    ohne_rare = '"WildCardCommons":9,"WildCardUnCommons":8,"WildCardMythics":2'  # Arena laesst 0-Felder weg
    assert mtga_export.find_wildcards(alt + ohne_rare) == {"common": 9, "uncommon": 8, "rare": 0, "mythic": 2}  # noqa: S101
    assert manawert("2RR") == 4 and manawert("X1U") == 2 and manawert("") == 0  # noqa: S101
    assert manawert("(R/G)(R/G)") == 2  # noqa: S101
    assert haupttyp("Art/Cre") == "Cre" and haupttyp("Land") == "Land"  # noqa: S101
    _, m, s, _ = deckbau.parse_lines(["Deck", "4 Shock", "", "Sideboard:", "2 Duress"])
    assert m == {"Shock": 4} and s == {"Duress": 2}  # noqa: S101
    # Pruefer-Faelle A-C (2026-12-03): Karte in Deck und Sideboard, Kopien ueber 4, Besitz ueber 4
    for roh, besitz, rare in [
        ("Deck\n2 X\n58 Forest\n\nSideboard\n2 X\n", {"Y": 4, "Z": 4}, 0),
        ("Deck\n4 X\n3 Y\n53 Forest\n\nSideboard\n1 Y\n", {"Y": 4}, 4),
        ("Deck\n4 X\n4 Y\n52 Forest\n", {"Y": 8}, 4),
    ]:
        w = _syn(besitz)
        a = analyse(roh, "Standard", w, budget=True, neu_laden=False)
        _, m2, s2, _ = deckbau.parse_lines(a["text"].splitlines())
        alle2 = zaehlen(m2, s2)
        assert sum(m2.values()) == 60 and all(n <= 4 for c, n in alle2.items() if c != "Forest"), a  # noqa: S101
        assert a["need"]["rare"] == rare and not [e for e in a["fehler"] if "Kopien" in e["de"]], a  # noqa: S101
    # Papier-Tests: _test\test_budget.py
    print("selbsttest ok", VERSION)
