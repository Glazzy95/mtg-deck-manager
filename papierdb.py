"""papierdb 1.0.1: Papier-Kartendaten out\\papier_karten.json (Scryfall /cards/collection).
DE: Holt nur fehlende Karten (75er Bloecke), schreibt atomar. Netzregeln und Host-Pruefung kommen von preise._http.
    Nur Kartennamen verlassen den PC. Offline: alles in "unbekannt", kein Absturz. Test: python -I _test\\test_papierdb.py
EN: Fetches only missing cards, atomic write; network rules reused from preise._http. Offline: all unknown.
"""

import logging
import re
import threading
import urllib.error
from datetime import date

import preise

VERSION = "1.0.1"
log = logging.getLogger("app.papierdb")
BLOCK = 75
TYPEN = (
    ("Art", "Artifact"),
    ("Cre", "Creature"),
    ("Ench", "Enchantment"),
    ("Inst", "Instant"),
    ("Land", "Land"),
    ("Planes", "Planeswalker"),
    ("Sorc", "Sorcery"),
)
ZAHL = {"seven": 7, "nine": 9}
_lock = threading.Lock()
_fehl: set = set()  # Namen, die Scryfall nicht kennt: je Prozess nicht erneut fragen
FEHL_MAX = 500
PV = 3  # Eintragsversion: 2 = Papier-Partnerregeln (F9), 3 = Partner—Gruppe


def _datei():
    return preise._pfad("out") / "papier_karten.json"


def lesen() -> dict:
    """{"stand", "karten": {name: {...}}}; ohne Datei leer."""
    d = preise._lesen_json(_datei(), {})
    if not isinstance(d.get("karten"), dict):
        return {"stand": None, "karten": {}}
    for e in d["karten"].values():  # alte Eintraege: partner aus dem Text nachrechnen
        if isinstance(e, dict) and e.get("v") != PV:
            e["partner"] = _partner(e.get("text") or "", e.get("typ_voll") or "", ())
            e["v"] = PV
    return d


def _vorn(name: str) -> str:
    return name.split(" // ")[0]


def karte(name: str, db: dict | None = None) -> dict | None:
    """Aus dem Cache; 'A // B' und 'A' finden dieselbe Karte. db = schon gelesenes lesen()["karten"] (spart Lesen)."""
    k = lesen()["karten"] if db is None else db
    return k.get(name) or k.get(_vorn(name))


def kosten(mana: str | None) -> str:
    """'{2}{R}{U/R}' -> '2R(U/R)' (Format wie kartendb.py/budget.manawert)."""
    return re.sub(r"\{([^}]*/[^}]*)\}", r"(\1)", mana or "").replace("{", "").replace("}", "")


def _typ(tl: str) -> str:
    return "/".join(k for k, roh in TYPEN if roh in tl)


def _faces(c: dict) -> list[dict]:
    return c.get("card_faces") or [c]


def _bild(f: dict) -> str | None:
    return (f.get("image_uris") or {}).get("large")


def _max(c: dict, text: str, tl: str) -> int | str:
    if "Basic Land" in tl or "A deck can have any number" in text:
        return "x"
    m = re.search(r"A deck can have up to (\w+) cards named", text)
    return ZAHL.get(m.group(1).lower(), 4) if m else 4


def _partner(text: str, tl: str, kw) -> str | None:
    """Partnerart: wahl_bg, background, freunde, mit:<Name>, doctor (Companion), timelord, partner."""
    kw = set(kw)
    if "Choose a Background" in kw or "Choose a Background" in text:
        return "wahl_bg"
    if "Background" in tl:
        return "background"
    if "Friends forever" in kw or "Friends forever" in text:
        return "freunde"
    if m := re.search(r"^Partner\s*[—-]\s*([^\n(]+)", text, re.M):  # Partner—Survivors: nur innerhalb der Gruppe
        return "gruppe:" + m.group(1).strip()
    if m := re.search(r"Partner with ([^\n(]+)", text):
        return "mit:" + m.group(1).strip()
    if "Doctor's companion" in kw or "Doctor's companion" in text:
        return "doctor"
    if "Time Lord Doctor" in tl:
        return "timelord"
    return "partner" if "Partner" in kw or re.search(r"^Partner\b(?!\s*with)", text, re.M) else None


def baue(c: dict) -> dict:
    """Scryfall-Karte -> papier_karten-Eintrag (Felder siehe Plan)."""
    fs = _faces(c)
    v = fs[0]
    tl = c.get("type_line") or v.get("type_line") or ""
    vtl = v.get("type_line") or tl
    text = "\n//\n".join(f.get("oracle_text") or "" for f in fs) if len(fs) > 1 else c.get("oracle_text") or ""
    mana = " // ".join(f.get("mana_cost") or "" for f in fs) if c.get("layout") == "split" else v.get("mana_cost") or ""
    lg = c.get("legalities") or {}
    pt = f"{v['power']}/{v['toughness']}" if v.get("power") is not None and v.get("toughness") is not None else ""
    return {
        "sid": c.get("id"),
        "bild": _bild(c) or _bild(v),
        "bild2": _bild(fs[1]) if len(fs) > 1 else None,
        "kosten": kosten(mana),
        "typ": _typ(vtl),
        "typ_voll": tl,
        "pt": pt,
        "text": text,
        "mw": int(c.get("cmc") or 0),
        "farbe": preise._farbe(c),
        "ident": "".join(x for x in "WUBRG" if x in (c.get("color_identity") or [])),
        "selten": c.get("rarity"),
        "legal": {f: lg.get(f) == "legal" for f in ("standard", "pioneer", "modern", "commander")},
        "papier": "paper" in (c.get("games") or []),
        "kmd": ("Legendary" in vtl and "Creature" in vtl) or "can be your commander" in text,
        "partner": _partner(text, vtl, c.get("keywords") or ()),
        "max": _max(c, text, tl),
        "eur": preise._eur(c),
        "set": c.get("set"),
        "nr": c.get("collector_number"),
        "v": PV,
    }


def _holen(paket: list[str]) -> list[dict]:
    j = preise._http(
        "/cards/collection",
        {"identifiers": [{"name": preise._suchname(n)} for n in paket]},
    )
    return j.get("data") or []


def mit_kand(karten: dict, namen, kand: dict) -> dict:
    """Karten + fuer fehlende Namen Regelfelder aus papier_standard (kand); Rest bleibt unbekannt (nie stumm legal)."""
    fb = {
        n: {k: kand[n][k] for k in ("ident", "legal", "max", "typ", "farbe") if k in kand[n]}
        for n in namen
        if n not in karten and n in kand
    }
    return {**karten, **fb}


def nachladen(namen, erneuern: bool = False) -> dict:
    """Holt nur fehlende Namen (erneuern: alle, Legalitaet aendert sich mit Rotation und Bann); {"neu": int, "unbekannt": [name]}. Offline: alles unbekannt."""
    with _lock:  # Lesen-Mischen-Schreiben ohne Verlust bei parallelen Aufrufen
        return _nachladen(namen, erneuern)


def _nachladen(namen, erneuern: bool) -> dict:
    preise._lesen_strikt(_datei())  # gesperrt: OSError, nichts holen, nichts ueberschreiben
    db = lesen()
    k = db["karten"]
    wunsch = {n.strip() for n in namen if isinstance(n, str) and 0 < len(n.strip()) <= 150}
    if not erneuern:
        wunsch -= set(k)
    fehlt = sorted(wunsch - _fehl)
    neu, unbekannt, offline = 0, sorted(wunsch & _fehl), False
    for i in range(0, len(fehlt), BLOCK):
        paket = fehlt[i : i + BLOCK]
        try:
            karten = _holen(paket)
        except (OSError, ValueError) as e:  # Text nie loggen (kann URL enthalten)
            log.warning("papierdb offline: %s", type(e).__name__)
            unbekannt += fehlt[i:]
            offline = isinstance(e, OSError) and not isinstance(e, urllib.error.HTTPError)  # HTTP-Antwort = online
            break
        nach: dict = {}
        for c in karten:
            nach.setdefault(c.get("name", "").lower(), c)
            nach.setdefault(_vorn(c.get("name", "")).lower(), c)
        for n in paket:
            c = nach.get(preise._suchname(n).lower())
            if not c:
                unbekannt.append(n)
                if len(_fehl) < FEHL_MAX:
                    _fehl.add(n)
                continue
            e = baue(c)
            for schluessel in {
                n,
                c["name"],
                _vorn(c["name"]),
            }:  # Anfrage-Name (z. B. A-...), voller Name, Vorderseite
                if erneuern:
                    k[schluessel] = e
                else:
                    k.setdefault(schluessel, e)
            neu += 1
    if neu:
        preise._schreiben(_datei(), {"stand": date.today().isoformat(), "karten": k})
    log.info("papierdb neu=%d unbekannt=%d", neu, len(unbekannt))
    return {"neu": neu, "unbekannt": unbekannt, **({"offline": True} if offline else {})}
