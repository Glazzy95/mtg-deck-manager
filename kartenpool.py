"""kartenpool 1.0.1: Kartenbrowser-Suche fuer den Editor (Arena offline, Papier lokal, Papier online auf Klick).
DE: suchen(modus, fmt, f, seite, online=False) -> {"karten", "gesamt", "seite", "quelle", "unvollstaendig", "meldung"?}.
    Arena: out\\karten_<Fmt>.json (vollstaendig). Papier lokal: papier_standard + papier_karten + Sammlung, nur lesen.
    Online nur Papier und nur mit online=True: ueber preise._http (nur api.scryfall.com), <= 2 Seiten, Cache
    out\\scryfall_suche.json (7 Tage, <= 300 Anfragen). Suchtext nur nach SUCH_RE; weder Suchtext noch Treffer im Log.
EN: Card-browser search; Arena complete offline, paper local, paper online only on explicit call (Scryfall, cached).
Test: python -I _test\\test_kartenpool.py
"""

import hashlib
import logging
import re
import time
import urllib.error
import urllib.parse

import budget
import deckbau
import papierdb
import papierregeln
import papiersammlung
import preise

VERSION = "1.0.1"
log = logging.getLogger("app.kartenpool")
SEITE = 60
SUCH_RE = re.compile(r"^[\w ,.:&'/-]{0,40}$")  # ":" und "&" stehen in Kartennamen; _abfrage setzt jedes Wort in "..."
TYPEN = {
    "Land": "land",
    "Cre": "creature",
    "Plane": "planeswalker",
    "Inst": "instant",
    "Sorc": "sorcery",
    "Ench": "enchantment",
    "Art": "artifact",
}
SELTEN = ("common", "uncommon", "rare", "mythic")
FARBEN = "WUBRGC"
CACHE_MAX, CACHE_TAGE, SEITEN_ONLINE = 300, 7, 2
ZAHL = {"seven": 7, "nine": 9}
_M_ONLINE = {"de": "Scryfall nicht erreichbar.", "en": "Scryfall unreachable."}
_M_LEER = {"de": "Keine Treffer bei Scryfall.", "en": "No matches on Scryfall."}
_M_UNVOLL = {
    "de": "Bestand unvollständig, ggf. bei Scryfall suchen.",
    "en": "Local data incomplete, try Scryfall.",
}


def _jetzt() -> float:
    return time.time()


def max_arena(name: str, e: dict, fmt: str = "") -> int | str:
    """Kopien-Grenze einer Arena-Karte: Basic/'any number' -> 'x', 'up to seven/nine' -> 7/9, sonst 4 (Brawl: 1)."""
    if papierregeln.ist_basic(name) or "any number of cards named" in (e.get("text") or ""):
        return "x"
    m = re.search(r"up to (seven|nine) cards named", e.get("text") or "")
    return ZAHL[m.group(1)] if m else 1 if fmt == "Brawl" else 4


# ---------- Quellen -> einheitliche Zeilen ----------
def _zeile(
    name: str,
    kosten: str,
    mw: int,
    typ: str,
    farbe: str,
    ident: str,
    selten,
    mx,
    eur,
    legal: bool,
) -> dict:
    return {
        "name": name,
        "kosten": kosten or "",
        "mw": mw,
        "typ": typ or "",
        "farbe": farbe or "",
        "ident": ident or farbe or "",
        "selten": selten,
        "max": mx,
        "eur": eur,
        "besitz": 0,
        "legal": legal,
    }


def _arena(fmt: str):
    db = deckbau.kartendb(fmt)
    if not db:
        return None
    return [
        _zeile(
            n,
            e.get("kosten"),
            budget.manawert(e.get("kosten")),
            e.get("typ"),
            e.get("farbe"),
            (e["ident"] if "ident" in e else deckbau.ident_text(n, e)) if fmt == "Brawl" else None,  # Brawl: Identitaet
            e.get("seltenheit"),
            max_arena(n, e, fmt),
            None,
            True,
        )
        | {"besitz": e.get("besitz", 0)}
        for n, e in db["karten"].items()
    ]


def _papier_lokal(fmt: str) -> list:
    lg = fmt.lower()
    pool: dict = {}  # Vorderseite -> (Name, Daten); papier_karten ueberschreibt papier_standard
    for quelle in (preise.standard()["karten"], papierdb.lesen()["karten"]):
        for n, e in quelle.items():
            k = n.split(" // ")[0]
            if k not in pool or " // " in n:
                pool[k] = (n, e)
    preis = preise.lesen()["karten"]
    for n, e in preis.items():  # nur Namen ohne eigene Daten (Sammlung, Decks)
        pool.setdefault(n.split(" // ")[0], (n, e))
    sam = papiersammlung.vorn(papiersammlung.lesen()["karten"])
    out = []
    for n, e in pool.values():
        if not (e.get("legal") or {}).get(lg):
            continue
        mx = papierregeln.grenze(fmt, n, e)
        z = _zeile(
            n,
            e.get("kosten"),
            int(e.get("mw") or 0),
            e.get("typ"),
            e.get("farbe"),
            e.get("ident"),
            e.get("selten") or e.get("seltenheit"),
            "x" if mx >= 999 else mx,
            (preis.get(n) or {}).get("eur", e.get("eur")),
            True,
        )
        z["besitz"] = papiersammlung.anzahl(sam, n)
        out.append(z)
    return out


# ---------- Filter ----------
def _farbset(z: dict, fmt: str, modus: str) -> set:
    return set(z["ident"] if fmt == "Brawl" or (modus == "papier" and fmt == "Commander") else z["farbe"])


def _ok(z: dict, f: dict, fmt: str, modus: str) -> bool:
    q = (f.get("q") or "").strip().lower()
    if q and q not in z["name"].lower():
        return False
    sel = set(f.get("farben") or "") & set(FARBEN)
    if sel:
        have, want = _farbset(z, fmt, modus), sel - {"C"}
        if want:
            if not (have == want if f.get("modus") == "genau" else want <= have):
                return False
        elif have:  # nur "C" gewaehlt: farblos
            return False
    if f.get("typ") and f["typ"] not in (z["typ"] or ""):
        return False
    mw = f.get("mw")
    if (
        isinstance(mw, int)
        and not isinstance(mw, bool)
        and 0 <= mw <= 7
        and not (z["mw"] >= 7 if mw == 7 else z["mw"] == mw)
    ):
        return False
    if f.get("selten") and z["selten"] != f["selten"]:
        return False
    return not (f.get("besitz") and z["besitz"] <= 0)


def _sortieren(zeilen: list, sort: str) -> list:
    if sort == "mw":
        return sorted(zeilen, key=lambda z: (z["mw"], z["name"].lower()))
    return sorted(zeilen, key=lambda z: z["name"].lower())


# ---------- Scryfall online ----------
def _abfrage(fmt: str, f: dict) -> str:
    """Scryfall-Suchtext aus validierten Filtern; q wurde vorher gegen SUCH_RE geprueft."""
    t = [f"legal:{fmt.lower()}", "game:paper"]
    sel = "".join(c for c in FARBEN if c in (f.get("farben") or ""))
    echte = sel.replace("C", "")
    feld = "id" if fmt == "Commander" else "c"
    if echte:
        t.append(f"{feld}{'=' if f.get('modus') == 'genau' else '>='}{echte}")
    elif sel:
        t.append(f"{feld}=c")
    if f.get("typ") in TYPEN:
        t.append("t:" + TYPEN[f["typ"]])
    mw = f.get("mw")
    if isinstance(mw, int) and not isinstance(mw, bool) and 0 <= mw <= 7:
        t.append("mv>=7" if mw == 7 else f"mv={mw}")
    if f.get("selten") in SELTEN:
        t.append("r:" + f["selten"])
    t += [f'"{w.lstrip("-")}"' for w in (f.get("q") or "").split() if w.lstrip("-")]
    return " ".join(t)


def _cache_lesen() -> dict:
    d = preise._lesen_json(preise._pfad("out") / "scryfall_suche.json", {})
    e = d.get("eintraege")
    return e if isinstance(e, dict) else {}


def _cache_schreiben(e: dict) -> None:
    grenze = _jetzt() - CACHE_TAGE * 86400
    e = {k: v for k, v in e.items() if isinstance(v, dict) and v.get("t", 0) >= grenze}
    for k in sorted(e, key=lambda k: e[k]["t"])[: max(0, len(e) - CACHE_MAX)]:
        del e[k]
    preise._schreiben(preise._pfad("out") / "scryfall_suche.json", {"eintraege": e})


def _holen(fmt: str, f: dict, sort: str) -> list:
    """Karten (ohne besitz) aus Cache oder Scryfall; wirft OSError/ValueError bei Netzfehlern."""
    q = _abfrage(fmt, f)
    key = hashlib.sha256(f"{q}|{sort}".encode()).hexdigest()
    cache = _cache_lesen()
    if key in cache and cache[key].get("t", 0) >= _jetzt() - CACHE_TAGE * 86400:
        return cache[key]["karten"]
    url = "/cards/search?" + urllib.parse.urlencode(
        {"q": q, "unique": "cards", "order": "cmc" if sort == "mw" else "name"}
    )
    karten: list = []
    for _ in range(SEITEN_ONLINE):
        try:
            j = preise._http(url)
        except urllib.error.HTTPError as e:
            if e.code == 404:  # Scryfall: keine Treffer
                e.close()
                break
            raise
        for c in j.get("data") or []:
            pd = papierdb.baue(c)
            mx = pd["max"]
            karten.append(
                _zeile(
                    c.get("name", ""),
                    pd["kosten"],
                    pd["mw"],
                    pd["typ"],
                    pd["farbe"],
                    pd["ident"],
                    pd["selten"],
                    mx,
                    pd["eur"],
                    pd["legal"].get(fmt.lower(), False),
                )
            )
        url = j.get("next_page") if j.get("has_more") else None
        if not url:
            break
    cache[key] = {"t": _jetzt(), "karten": karten}
    _cache_schreiben(cache)
    return karten


def _online(fmt: str, f: dict, sort: str) -> tuple:
    """-> (zeilen, meldung|None); Netzfehler werden zur Meldung, nie zur Ausnahme."""
    try:
        z = _holen(fmt, f, sort)
    except (OSError, ValueError) as e:
        log.warning("kartenpool online: %s", type(e).__name__)
        return [], _M_ONLINE
    log.info("kartenpool online treffer=%d", len(z))
    sam = papiersammlung.vorn(papiersammlung.lesen()["karten"])
    return [dict(k, besitz=papiersammlung.anzahl(sam, k["name"])) for k in z], (None if z else _M_LEER)


def suchen(modus: str, fmt: str, f: dict, seite: int = 1, online: bool = False) -> dict:
    f = f if isinstance(f, dict) else {}
    seite = seite if isinstance(seite, int) and not isinstance(seite, bool) and seite >= 1 else 1
    sort = "mw" if f.get("sort") == "mw" else "name"
    erlaubt = papierregeln.FORMATE if modus == "papier" else budget.FORMATE
    leer = {
        "karten": [],
        "gesamt": 0,
        "seite": seite,
        "quelle": "arena" if modus == "arena" else "papier-lokal",
        "unvollstaendig": False,
    }
    if modus not in ("arena", "papier") or fmt not in erlaubt:
        return leer | {
            "meldung": {
                "de": "Ungültiger Modus oder Format.",
                "en": "Invalid mode or format.",
            }
        }
    if not SUCH_RE.match(f.get("q") or ""):
        return leer | {"meldung": {"de": "Ungültiger Suchtext.", "en": "Invalid search text."}}
    meldung = None
    if modus == "arena":
        zeilen, unvoll, quelle = _arena(fmt), False, "arena"
        if zeilen is None:
            return leer | {"meldung": {"de": "Kartendatei fehlt.", "en": "Card file missing."}}
    elif online:
        (zeilen, meldung), unvoll, quelle = _online(fmt, f, sort), False, "scryfall"
        zeilen = [z for z in zeilen if z["besitz"] > 0] if f.get("besitz") else zeilen
    else:
        zeilen, unvoll, quelle = _papier_lokal(fmt), fmt != "Standard", "papier-lokal"
        meldung = _M_UNVOLL if unvoll else None
    if quelle != "scryfall":
        zeilen = [z for z in zeilen if _ok(z, f, fmt, modus)]
    zeilen = _sortieren(zeilen, sort)
    out = {
        "karten": zeilen[(seite - 1) * SEITE : seite * SEITE],
        "gesamt": len(zeilen),
        "seite": seite,
        "quelle": quelle,
        "unvollstaendig": unvoll,
    }
    return out | ({"meldung": meldung} if meldung else {})
