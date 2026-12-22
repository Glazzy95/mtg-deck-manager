"""Deck files -> Arena import text, ownership + wildcard check (v0.5.1).
DE: Liest decks\\<name>.txt ("4 Kartenname" oder "4 Kartenname (SET) Nr", Abschnitte Deck/Sideboard,
    "# Format: Standard|Historic"), prueft Besitz und Wildcards, schreibt out\\deck_<name>.arena.txt
    (Deck und Sideboard getrennt). Kartendaten aus out\\karten_<Format>.json (kartendb.py).
    Einzeldeck: Exit 1 = Regelfehler, 2 = Daten fehlen, 3 = nur Wildcard-Budget ueberschritten.
    --alle prueft alle decks\\*.txt gegen wildcards.json (Exit 1 bei Fehler/Ueberschreitung, Exit 2 = Daten fehlen).
    Decks anderer Spieler (Arena-Vorlagen Player_/Precon_, decknamen.ist_fremd) prueft --alle nicht (ab 0.3.4).
EN: Reads decks\\<name>.txt ("4 Card" or "4 Card (SET) No", sections Deck/Sideboard, "# Format: ..."),
    checks ownership and wildcards, writes out\\deck_<name>.arena.txt (deck and sideboard separated).
    Card data from out\\karten_<format>.json. --alle checks all decks\\*.txt against wildcards.json
    (exit 1 on error/over budget, exit 2 = data missing).
Usage: python -I deckbau.py <name> | python -I deckbau.py --alle
"""
import glob, json, os, re, sys, time

VERSION = "0.5.1"  # 0.5.1: up to seven/nine als Grenze; 0.5.0: Brawl; 0.3.4: --alle
HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda *a: os.path.join(HERE, *a)
sys.path.insert(0, HERE)  # python -I nimmt den Skriptordner nicht auf
import papierregeln  # noqa: E402

LINE = re.compile(r"^\s*(\d+)[xX]?\s+(.+?)(?:\s+\(([A-Za-z0-9]+)\)\s+(\S+))?(?:\s+\*[A-Z]+\*)?\s*$")
RAR = ("common", "uncommon", "rare", "mythic")
_cache = {}
_FEHLT = object()
_stand = {}  # fmt -> mtime der Kartendatei beim Laden


def parse(path):
    """-> (format, main{name:n}, side{name:n}, suffix{name:(set,nr)})"""
    with open(path, encoding="utf-8", errors="replace") as f:  # Nicht-UTF-8-Datei: kein Abbruch
        return parse_lines(f)


def parse_lines(lines, fmt="Standard"):
    """Wie parse, aber aus Textzeilen (Editor, eingefügte Meta-Liste). fmt = Format ohne Kopfzeile "# Format:"."""
    sec, main, side, suf, seen = "main", {}, {}, {}, False
    for line in lines:
        s = line.strip()
        if s.startswith("#"):
            m = re.match(r"#\s*Format:\s*(\w+)", s, re.I)
            if m:
                fmt = m.group(1).capitalize()
            continue
        if not s:
            if seen and sec == "main":
                sec = "side"  # Arena: Leerzeile trennt Deck und Sideboard
            continue
        kopf = s.lower().rstrip(":")
        if kopf in ("deck", "sideboard", "companion", "commander"):  # Arena- und Moxfield-Export
            sec = "main" if kopf == "deck" else "side"
            if kopf == "companion" and fmt == "Brawl":
                sec = "aus"  # Brawl kennt keinen Begleiter: nie in die Kommandozone zaehlen
            continue
        m = LINE.match(line)
        if not m or len(m.group(1)) > 6:  # int() ab 4301 Ziffern: ValueError (Python-Grenze), so eine Zeile zaehlt nicht
            continue
        n, name = int(m.group(1)), m.group(2)
        if sec == "aus":
            continue
        d = main if sec == "main" else side
        d[name] = d.get(name, 0) + n
        seen = seen or sec == "main"
        if m.group(3):
            suf.setdefault(name, (m.group(3).upper(), m.group(4)))
    return fmt, main, side, suf


MENGE_ZU_GROSS = "Anzahl zu groß: höchstens 6 Stellen je Zeile. / Count too large: at most 6 digits per line."


def menge_zu_gross(zeilen) -> bool:
    """True, wenn eine Kartenzeile mehr als 6 Ziffern als Anzahl hat (parse_lines uebergeht sie)."""
    return any(re.match(r"\s*\d{7,}[xX]?\s+\S", z) for z in zeilen)


def _json(pfad):
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def kartendb(fmt):
    p = P("out", f"karten_{fmt}.json")
    m = os.path.getmtime(p) if os.path.exists(p) else None
    d = _cache.get(fmt, _FEHLT)  # ein Lesen: clear() zwischen zwei Zugriffen darf nicht stören
    if d is not _FEHLT and _stand.get(fmt, m) == m:  # ohne _stand = eingespielte Testdaten (budget._syn)
        return d
    d = _json(p) if m is not None else None
    _cache[fmt], _stand[fmt] = d, m
    return d


def collection():
    by = {}
    for c in _json(P("out", "mtga_collection.json"))["cards"]:
        by.setdefault(c["name"], []).append(c)
    return by


def beliebig(c, db):
    """Karten mit "any number of cards named" im Kartentext (Relentless Rats u. a.) haben kein 4er-Limit."""
    return "any number of cards named" in ((db or {}).get("karten", {}).get(c) or {}).get("text", "")


ZAHL = {"seven": 7, "nine": 9}


def max_kopien(c, db, standard=4):
    """Kopiengrenze: None = beliebig, 7/9 bei "up to seven/nine cards named", sonst standard (Brawl: 1)."""
    if beliebig(c, db):
        return None
    text = ((db or {}).get("karten", {}).get(c) or {}).get("text", "")
    m = re.search(r"up to (seven|nine) cards named", text)
    return ZAHL[m.group(1)] if m else standard


BASIS_IDENT = {"Plains": "W", "Island": "U", "Swamp": "B", "Mountain": "R", "Forest": "G"}


def ident(c, k):
    """Farbidentitaet aus Arena-Daten: Farbe, Kosten, {Symbole} im Regeltext ohne Erinnerungstext, Basisland-Art."""
    if c.removeprefix("Snow-Covered ") in BASIS_IDENT:
        return {BASIS_IDENT[c.removeprefix("Snow-Covered ")]}
    if isinstance(k.get("ident"), str):  # kartendb 0.6.0: ColorIdentity der Arena-DB (inkl. Rueckseiten)
        return set(k["ident"])
    # Erinnerungstext in (...) weg, aber Hybrid/Phyrexian in {o9o(G/P)} bleibt: erst {..}-Gruppen, dann (...)
    text = re.sub(r"\{[^}]*\}|\([^)]*\)", lambda m: m.group(0) if m.group(0)[0] == "{" else "", k.get("text", ""))
    symbole = "".join(re.findall(r"\{[^}]*\}", text))
    return {f for f in "WUBRG" if f in (k.get("farbe", "") + k.get("kosten", "") + symbole)}


def ident_text(c, k):
    """Farbidentitaet als WUBRG-Text (Reihenfolge fest)."""
    s = ident(c, k)
    return "".join(f for f in "WUBRG" if f in s)


def check_brawl(name, main, side, db):
    """Brawl (Arena HistoricBrawl): 1 Kommandeur in side + 99 Karten, Singleton ausser Standardlaendern,
    Identitaet <= Kommandeur. Identitaet und "legendaer" kommen aus der Arena-DB (kartendb 0.6.0); fehlen sie,
    gilt die Naeherung ident() und der Kommandeur-Test prueft nur "Kreatur oder Planeswalker".
    "A-X" und "X" zaehlen gleich."""
    err, kd = [], db["karten"]
    n = sum(main.values()) + sum(side.values())
    if n != 100:
        err.append(f"{name}: {n} Karten statt genau 100 (mit Kommandeur)")
    if sum(side.values()) != 1:
        err.append(f"{name}: genau 1 Kommandeur noetig (Block Commander), gefunden {sum(side.values())}")
    zaehl = {}
    for teil in (main, side):
        for c, v in teil.items():
            zaehl[c.removeprefix("A-")] = zaehl.get(c.removeprefix("A-"), 0) + v
    for c in sorted(set(main) | set(side)):
        if papierregeln.ist_basic(c):
            continue
        grenze = max_kopien(c, db, 1)
        if grenze is not None and zaehl[c.removeprefix("A-")] > grenze:
            err.append(f"{name}: {c} mehrfach (Singleton)" if grenze == 1 else f"{name}: {c} mehr als {grenze} Kopien")
        if c not in kd:
            err.append(f"{name}: {c} nicht legal im Format")
    kmd = next(iter(side), None)
    if kmd in kd:
        typ = kd[kmd].get("typ", "")
        if "Cre" not in typ and "Planes" not in typ:
            err.append(f"{name}: {kmd} ist keine Kreatur oder kein Planeswalker (Kommandeur)")
        elif kd[kmd].get("legendaer") is False:
            err.append(f"{name}: {kmd} ist nicht legendaer (Kommandeur)")
        erlaubt = ident(kmd, kd[kmd])
        for c in sorted(main):
            if c in kd and not ident(c, kd[c]) <= erlaubt:
                err.append(f"{name}: {c} passt nicht zur Farbidentitaet des Kommandeurs")
    return err


def check(name, main, side, db):
    if (db or {}).get("format") == "Brawl":
        return check_brawl(name, main, side, db)
    err = []
    if sum(main.values()) < 60:
        err.append(f"{name}: Hauptdeck {sum(main.values())} statt mindestens 60")
    if sum(side.values()) > 15:
        err.append(f"{name}: Sideboard {sum(side.values())} > 15")
    for c in sorted(set(main) | set(side)):
        if papierregeln.ist_basic(c):
            continue
        grenze = max_kopien(c, db)
        if grenze is not None and main.get(c, 0) + side.get(c, 0) > grenze:
            err.append(f"{name}: {c} mehr als {grenze} Kopien")
        if db is not None and c not in db["karten"]:
            err.append(f"{name}: {c} nicht legal im Format")
    return err


def owned(card, by, db):
    if db and card in db["karten"]:
        return db["karten"][card].get("besitz", 0)
    return sum(c["count"] for c in by.get(card, []))


def craft_need(decks, by):
    """decks: [(fmt, main, side)] -> ({rarity: n}, {name: (rarity, missing)}); need = max over decks"""
    need = {}
    for fmt, main, side in decks:
        for c in set(main) | set(side):
            if not papierregeln.ist_basic(c):
                n0, f0 = need.get(c, (0, fmt))  # eine Zaehlung je Kartenname ueber alle Formate
                need[c] = (max(n0, main.get(c, 0) + side.get(c, 0)), f0)
    tot, miss = {r: 0 for r in RAR}, {}
    for c, (n, fmt) in need.items():
        db = kartendb(fmt)
        info = db["karten"].get(c) if db else None
        if beliebig(c, db):  # Arena: 4 Kopien gelten als beliebig viele
            n = min(n, 4)
        m = n - owned(c, by, db)
        if m > 0:
            rar = info["seltenheit"] if info else None
            if rar == "land":  # Nichtbasisland (z. B. Gate): Common-Wildcard
                rar = "common"
            miss[c] = (rar, m)
            if rar in tot:
                tot[rar] += m
    return tot, miss


def arena_lines(d, by, db, suf):
    out = []
    for card, need in d.items():
        left = need
        alle4 = beliebig(card, db) and sum(c["count"] for c in by.get(card, [])) >= 4
        for c in sorted(by.get(card, []), key=lambda c: -c["count"]):
            n = left if papierregeln.ist_basic(card) or alle4 else min(left, c["count"])
            if n > 0:
                out.append(f"{n} {card} ({c['set'].upper()}) {c['collector_number']}")
                left -= n
            if left <= 0:
                break
        if left > 0:
            k = (db or {}).get("karten", {}).get(card)
            if k and k.get("set"):
                out.append(f"{left} {card} ({k['set'].upper()}) {k['nr']}")
            elif card in suf:
                out.append(f"{left} {card} ({suf[card][0]}) {suf[card][1]}")
            else:
                out.append(f"{left} {card}")
    merged = {}
    for l in out:  # gleiche Karte+Druck zusammenfassen
        n, rest = l.split(" ", 1)
        merged[rest] = merged.get(rest, 0) + int(n)
    return [f"{n} {rest}" for rest, n in merged.items()]


def log(msg):
    os.makedirs(P("logs"), exist_ok=True)
    with open(P("logs", "deckbau.log"), "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} v{VERSION} {msg}\n")


def over(tot):
    """-> (Budgetfehler, wildcards). Fehlt oder ist kaputt wildcards.json: Hinweis und None, Budget nicht geprueft."""
    try:
        w = _json(P("wildcards.json"))
        return [f"Budget {r}: {tot[r]} > {w[r]}" for r in RAR if tot[r] > w[r]], w
    except (OSError, ValueError, KeyError, TypeError):
        return ["Budget: wildcards.json fehlt oder ist kaputt, nicht geprueft"], None


def alle():
    import decknamen  # erst hier: decknamen importiert deckbau

    namen = [os.path.basename(f)[:-4] for f in sorted(glob.glob(P("decks", "*.txt")))]
    fremd = [n for n in namen if decknamen.ist_fremd(n)]  # Arena-Vorlagen anderer Spieler: keine eigenen Decks
    if fremd:
        print(f"Uebersprungen: {len(fremd)} Decks anderer Spieler (Player_/Precon_)")
    decks = [(n,) + parse(P("decks", n + ".txt")) for n in namen if n not in fremd]
    for fmt in sorted({d[1] for d in decks}):
        if kartendb(fmt) is None:
            print(f"FEHLER: out\\karten_{fmt}.json fehlt (kartendb.py ausfuehren)")
            return 2
    try:
        by = collection()
    except (OSError, ValueError, KeyError, TypeError):  # Sammlung fehlt oder kaputt: Daten fehlen, Exit 2
        print("FEHLER: out\\mtga_collection.json fehlt oder ist kaputt (Sammlung lesen)")
        return 2
    errs = []
    for n, fmt, main, side, _ in decks:
        errs += check(n, main, side, kartendb(fmt))
    tot, _ = craft_need([(f, m, s) for _, f, m, s, _ in decks], by)
    oe, w = over(tot)
    errs += oe
    if w is None:  # wildcards.json fehlt oder kaputt: Budget ungeprueft, Daten fehlen (Exit 2)
        print("Zu craften:", ", ".join(f"{r} {tot[r]}" for r in RAR))
    else:
        print("Zu craften:", ", ".join(f"{r} {tot[r]}/{w[r]}" for r in RAR))
    for n, fmt, main, side, _ in decks:
        t, _ = craft_need([(fmt, main, side)], by)
        print(f"  {n}: " + ", ".join(f"{r} {t[r]}" for r in RAR))
    for e in errs:
        print("FEHLER:", e)
    log(f"--alle decks={len(decks)} fremd={len(fremd)} craft={tot} fehler={len(errs)}")
    return 2 if w is None else (1 if errs else 0)


def einzel(name):
    fmt, main, side, suf = parse(P("decks", name + ".txt"))
    db = kartendb(fmt)
    rc, errs = 0, []
    try:
        by = collection()
    except (OSError, ValueError, KeyError, TypeError):  # Sammlung fehlt oder kaputt: Besitz nicht pruefbar, Exit 2
        print("FEHLER: out\\mtga_collection.json fehlt oder ist kaputt, Besitz nicht geprueft (Sammlung lesen)")
        by, rc = {}, 2
    if db is None:
        print(f"FEHLER: out\\karten_{fmt}.json fehlt, nur Besitz-Pruefung (kartendb.py ausfuehren)")
        rc = 2
    else:
        errs = check(name, main, side, db)
    if fmt == "Brawl":  # Arena-Import: Commander, Leerzeile, Deck
        out = ["Commander"] + arena_lines(side, by, db, suf) + ["", "Deck"] + arena_lines(main, by, db, suf)
    else:
        out = ["Deck"] + arena_lines(main, by, db, suf)
    if side and fmt != "Brawl":
        out += ["", "Sideboard"] + arena_lines(side, by, db, suf)
    path = P("out", f"deck_{name}.arena.txt")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.replace(tmp, path)
    print(f"{sum(main.values())}+{sum(side.values())} cards -> {path}")
    tot, miss = craft_need([(fmt, main, side)], by)
    for c, (r, m) in miss.items():
        print(f"MISSING: {c}: {m} ({r or '?'})")
    budget = []
    if db:
        print("Zu craften:", ", ".join(f"{r} {tot[r]}" for r in RAR))
        budget, w = over(tot)
        if w is None:  # wildcards.json fehlt oder kaputt: Daten fehlen, Exit 2
            rc = 2
    for e in errs + budget:
        print("FEHLER:", e)
    log(f"{name} {fmt} craft={tot} fehler={len(errs) + len(budget)}")
    # 1 = Regelfehler (Anzahl, Kopien, Legalitaet), 2 = Daten fehlen, 3 = nur Wildcard-Budget ueberschritten
    return rc or (1 if errs else 3 if budget else 0)


if __name__ == "__main__":
    sys.exit(alle() if sys.argv[1:] == ["--alle"] else einzel(sys.argv[1]))
