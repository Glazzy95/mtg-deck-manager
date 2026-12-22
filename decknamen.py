"""decknamen 2.2.1: Decknamen nach festem Schema (englisch) und die zugehoerige Datei-ID.
Anzeige / display:  [B<n>|P<n> - ]<Farbname>[ <Thema>] - <Strategie>[ - Budget][ (<n>)]
                    z. B. "B4 - Izzet Spellementals - Tempo", "Mono-Blue Counterspells - Control"
Datei-ID / file id: [B<n>-|P<n>-]<Farbname>[-<Thema>]-<Strategie>[-Budget][-<n>]   (Leerzeichen im Thema -> "-")
                    z. B. "B4-Izzet-Spellementals-Tempo", "P3-Izzet-Tempo", "Mono-Blue-Counterspells-Control"
    Das Format steht nicht im Namen (ab 2.2.0): es steht in der Deckdatei ("# Format: X") und kann sich aendern.
    bauen() braucht das Format trotzdem: es prueft es und waehlt den Stufen-Buchstaben (B1-B5 nur bei Commander,
    P1-P5 sonst). Gibt es eine ID schon (gleiches Deck in zwei Formaten), haengt eindeutig() "-2", "-3" ... an.
    Eindeutig zerlegbar: Stufe, Farbname, Strategie und Budget stammen aus festen Listen und stehen an festen
    Stellen (Stufe vorn, Farbname danach, Nummer ganz hinten, Budget davor, Strategie davor); das Thema ist der Rest.
    zerlegen() versteht auch alte IDs mit Format vorn ("Standard-P3-Izzet-Tempo", Bestand, Alias, alte Ergebnisse):
    das Format wird erkannt und abgeschnitten, nie als Farbe oder Thema gelesen.
DE: Farbnamen, Deckfarben aus der Liste, Name/ID bauen, IDs zerlegen (auch alte, deutsche), Vorschlag je Deck. Liest nur.
EN: Colour names, deck colours, build name/ID, split IDs (also old ones with format prefix or German words),
    suggestion per deck. Since 2.2.0 the format is not part of the file id; the deck file holds it. Read-only.
Aufruf / usage: python -I decknamen.py   (Selbsttest)
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deckbau  # noqa: E402

VERSION = "2.2.1"  # 2.2.1: Brawl wie Commander; 2.2.0: Datei-ID ohne Format
HERE = Path(__file__).resolve().parent  # Tests lenken das um
# Decks anderer Spieler: Arena vergibt fuer mitgelieferte Decks feste Namen "Player_<Profi>" und "Precon_<Story/Start>".
# Gilt fuer den Arena-Namen und fuer die Datei-ID, alt "<Format>-Player_..." wie neu "Player_..." (nach Umbenennen: eigenes Deck).
FREMD_RE = re.compile(r"(?:[A-Za-z]+-)?(?:Player|Precon)_")


def ist_fremd(name_oder_id) -> bool:
    """True fuer Arena-Vorlagen anderer Spieler (Player_/Precon_); nur zum Ausblenden, nie zum Loeschen."""
    return isinstance(name_oder_id, str) and bool(FREMD_RE.match(name_oder_id))
WUBRG = "WUBRG"
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}")
ZIFFERN_RE = re.compile(r"\d(?:[ ./+,_'&()#-]*\d){4,}")  # wie ergebnisse: keine Ziffernfolge >= 5 (Telefonnummern)
FORMATE = ("Standard", "Alchemy", "Explorer", "Historic", "Timeless", "Pioneer", "Modern", "Commander", "Brawl")
STRATEGIEN = ["Aggro", "Tempo", "Midrange", "Control", "Combo", "Ramp"]
THEMA_MAX = 30
UML = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})
# lateinische Buchstaben, die NFKD nicht zerlegt (Æther) / Latin letters without a decomposition
LATEIN = str.maketrans({"æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L"})

STUFEN = {
    "B": {
        1: {"de": "Exhibition: Thema vor Stärke, sehr gemütlich.", "en": "Exhibition: theme over power, very casual."},
        2: {"de": "Core: wie ein aktuelles Precon.", "en": "Core: like a modern precon."},
        3: {"de": "Upgraded: verbessert, bis 3 Game Changers.", "en": "Upgraded: improved, up to 3 Game Changers."},
        4: {"de": "Optimized: stark und schnell, ohne Grenzen.", "en": "Optimized: strong and fast, no limits."},
        5: {"de": "cEDH: Turnier-Commander, maximal optimiert.", "en": "cEDH: competitive Commander, fully optimised."},
    },
    "P": {
        1: {"de": "Casual: Spaßdeck, ohne Anspruch.", "en": "Casual: fun deck, no ambitions."},
        2: {
            "de": "Einsteiger: fertige Liste oder Budget, wenige Rares.",
            "en": "Starter: ready-made or budget list, few rares.",
        },
        3: {"de": "Solide: verbessert, aber kein Meta-Deck.", "en": "Solid: improved, but not a meta deck."},
        4: {"de": "Meta: konkurrenzfähig, Tier 2.", "en": "Meta: competitive, tier 2."},
        5: {"de": "Top-Meta: Tier 1, Ranglisten-Spitze.", "en": "Top meta: tier 1, top of the ladder."},
    },
}

FARBNAMEN: dict[str, str] = {
    "": "Colorless",
    "W": "Mono-White",
    "U": "Mono-Blue",
    "B": "Mono-Black",
    "R": "Mono-Red",
    "G": "Mono-Green",
    "WU": "Azorius",
    "UB": "Dimir",
    "BR": "Rakdos",
    "RG": "Gruul",
    "WG": "Selesnya",
    "WB": "Orzhov",
    "UR": "Izzet",
    "BG": "Golgari",
    "WR": "Boros",
    "UG": "Simic",
    "WUG": "Bant",
    "WUB": "Esper",
    "UBR": "Grixis",
    "BRG": "Jund",
    "WRG": "Naya",
    "WBG": "Abzan",
    "WUR": "Jeskai",
    "UBG": "Sultai",
    "WBR": "Mardu",
    "URG": "Temur",
    "WUBR": "4-Color",
    "WUBG": "4-Color",
    "WURG": "4-Color",
    "WBRG": "4-Color",
    "UBRG": "4-Color",
    "WUBRG": "5-Color",
}
# einfache Farbwoerter (deutsch fuer alte IDs, A5) und Einwort-Namen (Gilden, Shards, Wedges, Colorless)
WORT = {
    "weiss": "W",
    "weiß": "W",
    "white": "W",
    "blau": "U",
    "blue": "U",
    "schwarz": "B",
    "black": "B",
    "rot": "R",
    "red": "R",
    "gruen": "G",
    "grün": "G",
    "green": "G",
    "farblos": "",
}
NAME1 = {n.lower(): k for k, n in FARBNAMEN.items() if "-" not in n}

# Alte Beispiel-IDs: Thema, Strategie, Budget; Farben kommen aus der Liste (A2)
VORSCHLAG = {
    "Standard-Blau-Gegenzauber": ("Counterspells", "Control", False),
    "Standard-Schwarz-Wrath-Kontrolle": ("Wrath", "Control", False),
    "Standard-Rot-Brenner": ("Burn", "Aggro", False),
    "Standard-Mono-Rot-Aggro-Budget": ("", "Aggro", True),
    "Standard-Golgari-Lifegain": ("Lifegain", "Midrange", False),
    "Standard-Orzhov-Handzerstoerung": ("Discard", "Midrange", False),
    "Standard-Gruul-Delirium-Budget": ("Delirium", "Midrange", True),
    "Standard-Izzet-Prowess": ("Prowess", "Tempo", False),
    "Izzet-Tempo": ("", "Tempo", False),
}


def _sortiert(x) -> str:
    s = "".join(x) if isinstance(x, (list, tuple, set)) else str(x or "")
    return "".join(c for c in WUBRG if c in s.upper())


def farbname(farben) -> str:
    """Farben (z. B. "RU", ["U","R"]) -> englischer Name ("Izzet"); fremde Zeichen zaehlen nicht."""
    return FARBNAMEN[_sortiert(farben)]


def farben(fmt: str, main: dict, side: dict, karten: dict) -> str:
    """A2: Vereinigung der Farben der Nichtland-Karten im Hauptdeck; Commander: Identitaet des Kommandeurs (side)."""
    cmd = fmt in ("Commander", "Brawl")  # Brawl: ident aus kartendb 0.6.0, sonst farbe
    out: set[str] = set()
    for c in side if cmd else main:
        k = karten.get(c) if isinstance(karten.get(c), dict) else {}
        if not cmd and "Land" in str(k.get("typ") or ""):
            continue
        out |= set(_sortiert((k.get("ident") if cmd else None) or k.get("farbe")))
    return _sortiert(out)


def _farbname_von(wert) -> str:
    """Farbangabe als Buchstaben ("UR", "c") oder Farbname ("Izzet", "4-Color") -> Farbname; "" = ungueltig."""
    if not isinstance(wert, str):
        return ""
    for n in FARBNAMEN.values():
        if wert.lower() == n.lower():
            return n
    return FARBNAMEN[_sortiert(wert)] if re.fullmatch(r"[WUBRGCwubrgc]{0,6}", wert) else ""


def latein(text) -> str:
    """Umlaute wie bisher (ä -> ae), dann Akzente weg (é -> e). NFC zuerst: NFD-Eingaben geben dieselbe ID."""
    t = unicodedata.normalize("NFC", str(text or "")).translate(UML).translate(LATEIN)
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _bereinigen(text: str) -> str:
    """A3: Leerzeichen -> '-', Umlaute umschreiben, Akzente weg, nur A-Z, 0-9 und '-'."""
    t = re.sub(r"[\s_]+", "-", latein(text))
    return re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9-]", "", t)).strip("-")


def _stufe(fmt: str, stufe) -> tuple[str, str | None]:
    """-> (Kennung wie "B4"/"P3" oder "", Fehlerschluessel oder None). Buchstabe ergibt sich aus dem Format."""
    if stufe in (None, ""):
        return "", None
    soll = "B" if fmt == "Commander" else "P"
    m = re.fullmatch(r"([BPbp]?)([1-5])", str(stufe)) if not isinstance(stufe, bool) else None
    if not m:
        return "", "stufe"
    if m.group(1) and m.group(1).upper() != soll:
        return "", "stufe_format"
    return f"{soll}{m.group(2)}", None


FEHLER = {
    "format": ("Unbekanntes Format.", "Unknown format."),
    "farben": ("Ungültige Farben.", "Invalid colours."),
    "thema": (
        "Thema ungültig (höchstens 30 Zeichen, kein @, keine langen Zahlen).",
        "Invalid theme (at most 30 characters, no @, no long numbers).",
    ),
    "strategie": ("Strategie fehlt oder unbekannt.", "Strategy missing or unknown."),
    "stufe": ("Stufe muss 1 bis 5 sein.", "Level must be 1 to 5."),
    "stufe_format": (
        "B-Stufe nur bei Commander, P-Stufe nur bei anderen Formaten.",
        "B level only for Commander, P level only for other formats.",
    ),
    "lang": ("Name zu lang (höchstens 60 Zeichen).", "Name too long (at most 60 characters)."),
    "ungueltig": ("Ungültiger Name.", "Invalid name."),
    "schrift": (
        "Thema: bitte nur lateinische Buchstaben (kein Kyrillisch, Japanisch usw.).",
        "Theme: Latin letters only (no Cyrillic, Japanese etc.).",
    ),
}


def _anzeige(stufe: str, fname: str, thema: str, strategie: str, budget: bool) -> str:
    kopf = " ".join(t for t in (fname, thema.replace("-", " ")) if t)
    return " - ".join(t for t in (stufe, kopf, strategie, "Budget" if budget else "") if t)


def bauen(fmt: str, farben, thema: str, strategie: str, budget: bool, stufe=None) -> dict:
    """-> {"name","id","ok","fehler":[{de,en}]}; farben als Buchstaben oder Farbname, stufe 1-5 (oder "B4"/"P3")."""
    f = []
    if fmt not in FORMATE:
        f.append("format")
    fname = _farbname_von(farben)
    if not fname:
        f.append("farben")
    roh = thema if isinstance(thema, str) else ""
    th = _bereinigen(roh)
    if not isinstance(thema, (str, type(None))) or "@" in roh or ZIFFERN_RE.search(roh) or len(th) > THEMA_MAX:
        f.append("thema")
    if any(ord(c) > 127 and c.isalnum() for c in latein(roh)):  # fielen sonst still weg; Satzzeichen (–, ’) duerfen
        f.append("schrift")
    strat = next((s for s in STRATEGIEN if isinstance(strategie, str) and s.lower() == strategie.lower()), "")
    if not strat:
        f.append("strategie")
    st, sf = _stufe(str(fmt), stufe)
    if sf:
        f.append(sf)
    did = "-".join(t for t in (st, fname, th, strat, "Budget" if budget else "") if t)  # ohne Format (2.2.0)
    if len(did) > 60:
        f.append("lang")
    elif not f and not ID_RE.fullmatch(did):
        f.append("ungueltig")
    fehler = [{"de": FEHLER[k][0], "en": FEHLER[k][1]} for k in f]
    return {"name": _anzeige(st, fname, th, strat, bool(budget)), "id": did, "ok": not fehler, "fehler": fehler}


def _farbe_vorn(tok: list[str]) -> tuple[str, set, int]:
    """Farbname am Anfang -> (Farbname, Farben, verbrauchte Teile); ("", set(), 0) wenn keiner."""
    t = [x.lower() for x in tok[:2]] + ["", ""]
    if t[0] == "mono" and t[1] in WORT:
        return FARBNAMEN[WORT[t[1]]], set(WORT[t[1]]), 2
    if t[0] in ("4", "5") and t[1] == "color":
        return f"{t[0]}-Color", set(WUBRG if t[0] == "5" else ""), 2
    if t[0] in NAME1:
        return FARBNAMEN[NAME1[t[0]]], set(NAME1[t[0]]), 1
    n, gef = 0, set()
    while n < len(tok) and tok[n].lower() in WORT:  # alte IDs: "Weiss-Gruen" = mehrere einfache Farbwoerter
        gef |= set(WORT[tok[n].lower()])
        n += 1
    return (FARBNAMEN[_sortiert(gef)], gef, n) if n else ("", set(), 0)


def _farbe_irgendwo(tok: list[str]) -> tuple[str, set, list[str]]:
    """Alte IDs (A5): Farbwoerter irgendwo, auch "Mono-Rot" -> (Farbname, Farben, Rest)."""
    rest, gef, i = [], set(), 0
    while i < len(tok):
        t, n = tok[i].lower(), tok[i + 1].lower() if i + 1 < len(tok) else ""
        if t == "mono" and n in WORT:
            t, i = n, i + 1
        if t in WORT or t in NAME1:
            gef |= set(WORT.get(t, NAME1.get(t, "")))
        else:
            rest.append(tok[i])
        i += 1
    return (FARBNAMEN[_sortiert(gef)] if len(rest) < len(tok) else ""), gef, rest


def ohne_format(did: str) -> tuple[str, str]:
    """Alte ID "<Format>-<Rest>" -> (Format, Rest); ohne Format vorn (oder ohne Rest): ("", did)."""
    kopf, _, rest = str(did or "").partition("-")
    fmt = next((f for f in FORMATE if f.lower() == kopf.lower()), "")
    return (fmt, rest) if fmt and rest else ("", str(did or ""))


def eindeutig(did: str, belegt) -> str:
    """did, sonst did-2, did-3 ... (hoechstens 60 Zeichen), das nicht in belegt liegt (IDs klein, casefold)."""
    neu, n = did, 1
    while neu.casefold() in belegt:
        n += 1
        suf = f"-{n}"
        neu = did[: 60 - len(suf)].rstrip("-_") + suf
    return neu


def zerlegen(alt_id: str) -> dict:
    """ID -> {"format","farben_alt","thema","strategie","budget","stufe","stufe_art","nr","farbname"}.
    format: nur bei alten IDs mit Format vorn, sonst ""; farben_alt: WUBRG-Buchstaben oder None (nicht erkannt
    oder 4-Color); stufe: 1-5 oder None, stufe_art "B"/"P"; nr: angehaengte Nummer (eindeutig, 2-99) oder None."""
    tok = [t for t in re.split(r"[-_]", str(alt_id or "")) if t]
    fmt = next((f for f in FORMATE if tok and f.lower() == tok[0].lower()), "")
    if fmt:
        tok.pop(0)  # Format vorn (alte ID): abschneiden, nie Farbe oder Thema
    stufe = art = None
    m = re.fullmatch(r"([BP])([1-5])", tok[0]) if tok else None
    if m and (not fmt or m.group(1) == ("B" if fmt == "Commander" else "P")):  # alte ID: Buchstabe passt zum Format
        art, stufe = m.group(1), int(m.group(2))
        tok.pop(0)
    nr = int(tok.pop()) if len(tok) > 1 and re.fullmatch(r"[2-9]|[1-9]\d", tok[-1]) else None
    budget = bool(tok) and tok[-1].lower() == "budget"
    if budget:
        tok.pop()
    strat = next((s for s in STRATEGIEN if tok and s.lower() == tok[-1].lower()), "")
    if strat:
        tok.pop()
    fname, gef, n = _farbe_vorn(tok)
    rest = tok[n:]
    if not fname:
        fname, gef, rest = _farbe_irgendwo(tok)
    f_alt = None if not fname or fname == "4-Color" else _sortiert(gef)
    return {
        "format": fmt,
        "farben_alt": f_alt,
        "thema": "-".join(rest),
        "strategie": strat,
        "budget": budget,
        "stufe": stufe,
        "stufe_art": art,
        "nr": nr,
        "farbname": fname,
    }


def anzeige(did: str) -> str:
    """Anzeigename aus der ID (alt mit oder neu ohne Format); ohne Farbname oder Strategie: ID mit Leerzeichen."""
    z = zerlegen(did)
    if z["farbname"] and z["strategie"] and len(z["thema"]) <= THEMA_MAX:
        st = f"{z['stufe_art']}{z['stufe']}" if z["stufe"] else ""
        nr = f" ({z['nr']})" if z["nr"] else ""
        return _anzeige(st, z["farbname"], z["thema"], z["strategie"], z["budget"]) + nr
    return str(did).replace("-", " ").replace("_", " ")


def mit_nr(r: dict, nr) -> dict:
    """Ergebnis von bauen() mit Nummer: ID "-<nr>", Name " (<nr>)"; ohne nr unveraendert."""
    if not nr or not r.get("id"):
        return r
    suf = f"-{nr}"
    return r | {"id": r["id"][: 60 - len(suf)].rstrip("-_") + suf, "name": f"{r['name']} ({nr})"}


_cache: dict = {}


def _karten(modus: str, fmt: str) -> dict:
    """Kartendaten (nur lesen): Arena out\\karten_<fmt>.json, Papier out\\papier_karten.json; fehlt = {}."""
    p = HERE / "out" / ("papier_karten.json" if modus == "papier" else f"karten_{fmt}.json")
    try:
        key = (str(p), p.stat().st_mtime)
        if _cache.get(str(p), (None,))[0] != key:
            d = json.loads(p.read_text(encoding="utf-8")).get("karten", {})
            _cache[str(p)] = (key, d if isinstance(d, dict) else {})
        return _cache[str(p)][1]
    except (OSError, ValueError, AttributeError):
        return {}


def vorschlag(modus: str, did: str) -> dict:
    """Namensvorschlag fuer ein vorhandenes Deck: Farben aus der Liste (A2), Thema/Strategie aus Tabelle oder alter ID."""
    ordner = {"arena": HERE / "decks", "papier": HERE / "decks" / "papier"}.get(modus)
    p = ordner / f"{did}.txt" if ordner and isinstance(did, str) and ID_RE.fullmatch(did) else None
    if p is None or not p.is_file():
        fehler = [{"de": "Deck nicht gefunden.", "en": "Deck not found."}]
        return {"alt": did, "name": "", "id": "", "ok": False, "fehler": fehler}
    fmt, main, side, _ = deckbau.parse(str(p))
    karten = _karten(modus, fmt)
    z = zerlegen(did)
    f = farben(fmt, main, side, karten)
    if not any(c in karten for c in (side if fmt in ("Commander", "Brawl") else main)) and z["farben_alt"] is not None:
        f = z["farben_alt"]  # keine Kartendaten: Farben aus dem alten Namen
    thema, strat, budget = z["thema"], z["strategie"], z["budget"]
    if modus == "arena" and did in VORSCHLAG:
        thema, strat, budget = VORSCHLAG[did]
    r = mit_nr(bauen(fmt, f, thema, strat, budget, z["stufe"]), z["nr"])  # Nummer (gleicher Name zweimal) bleibt
    kopf = {"alt": did, "format": fmt, "farben": f, "farbname": FARBNAMEN[f], "farben_alt": z["farben_alt"]}
    return kopf | {"thema": _bereinigen(thema), "strategie": strat, "budget": budget, "stufe": z["stufe"], **r}


def selbsttest() -> None:
    assert len(FARBNAMEN) == 32 and farbname("RU") == "Izzet" and farbname(["G", "W", "U"]) == "Bant"  # noqa: S101
    r = bauen("Commander", "UR", "Spellementals", "Tempo", False, 4)
    assert r["name"] == "B4 - Izzet Spellementals - Tempo" and zerlegen(r["id"])["stufe"] == 4  # noqa: S101
    assert r["id"] == "B4-Izzet-Spellementals-Tempo" and anzeige("Commander-" + r["id"]) == r["name"]  # noqa: S101
    assert eindeutig("P3-Izzet-Tempo", {"p3-izzet-tempo"}) == "P3-Izzet-Tempo-2"  # noqa: S101
    assert ohne_format("Explorer-Player_DrewB") == ("Explorer", "Player_DrewB")  # noqa: S101
    assert bauen("Standard", "U", "Counterspells", "Control", False)["name"] == "Mono-Blue Counterspells - Control"  # noqa: S101
    assert not bauen("Standard", "R", "x", "Tempo", False, "B3")["ok"]  # noqa: S101
    assert not bauen("Legacy", "R", "x", "Tempo", False)["ok"] and not bauen("Standard", "R", "x", "", False)["ok"]  # noqa: S101


if __name__ == "__main__":
    selbsttest()
    print("selbsttest ok", VERSION)
