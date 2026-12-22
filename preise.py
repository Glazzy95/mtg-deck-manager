"""preise 1.1.2: Papierpreise (Scryfall prices.eur, Cardmarket-Trend) und Budget fuer den Deck-Manager.
DE: Holt je Kartenname den billigsten Druck (EUR) nach out\\preise.json und die Tauschkandidaten (Standard)
    nach out\\papier_standard.json. Deckkarten ausserhalb Standard laufen ueber /cards/collection.
    Netz nur api.scryfall.com, nur Kartennamen. Den Lock haelt routen.py. Test: python -I _test\\test_preise.py
EN: Fetches the cheapest print per card name (EUR) into out\\preise.json and swap candidates (Standard) into
    out\\papier_standard.json. Deck cards outside Standard use /cards/collection. Only card names leave the PC.
"""

import http.client
import json
import logging
import math
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I laesst den Skriptordner weg
import atomar  # noqa: E402
import deckbau  # noqa: E402
import papierregeln  # noqa: E402

VERSION = "1.1.3"
API = "https://api.scryfall.com"
UA = "MTGDeckManager/1.22.0"
PAUSE = 0.1  # Scryfall: mindestens 100 ms zwischen Anfragen
PAUSE_SUCHE = 0.5  # /cards/search und /cards/collection: sonst 429
TIMEOUT = 20
ROOT = Path(__file__).resolve().parent
QUELLE = "Scryfall prices.eur (Cardmarket)"
BUDGET_STD = 100
log = logging.getLogger("app.preise")
_last = 0.0
_tlock = threading.Lock()  # Mindestabstand gilt auch bei parallelen Aufrufen


def _gleicher_host(url: str) -> bool:
    """True nur bei gleichem Schema, Host und Port wie API und ohne user:pass in der URL."""
    a, u = urllib.parse.urlsplit(API), urllib.parse.urlsplit(url)
    try:
        return (
            (u.scheme, u.hostname, u.port) == (a.scheme, a.hostname, a.port)
            and u.username is None
            and u.password is None
        )
    except ValueError:  # kaputter Port
        return False


class _NurApi(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: PLR0913
        if not _gleicher_host(newurl):
            raise urllib.error.URLError("Weiterleitung auf fremden Host abgelehnt")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_NurApi)


def _http(pfad: str, daten: dict | None = None) -> dict:
    """GET (oder POST mit JSON) an Scryfall; 100 ms Abstand, bei 429 Retry-After abwarten."""
    global _last
    url = pfad if pfad.startswith("http") else API + pfad
    if not _gleicher_host(url):
        raise ValueError("fremde Adresse")
    kopf = {"User-Agent": UA, "Accept": "application/json"}
    if daten is not None:
        kopf["Content-Type"] = "application/json"
    pause = PAUSE_SUCHE if "/cards/search" in url or "/cards/collection" in url else PAUSE
    for versuch in range(4):
        with _tlock:
            time.sleep(max(0.0, _last + pause - time.monotonic()))
            _last = time.monotonic()
        req = urllib.request.Request(url, json.dumps(daten).encode() if daten is not None else None, kopf)  # noqa: S310
        try:
            with _opener.open(req, timeout=TIMEOUT) as r:  # noqa: S310
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 or versuch == 3:
                raise
            e.close()
            try:
                warte = float(e.headers.get("Retry-After") or 1)
            except ValueError:
                warte = 1.0
            if not math.isfinite(warte):  # nan/inf: wie fehlend
                warte = 1.0
            warte = min(max(warte, 0.0), 60.0)  # negativ oder zu gross: nie time.sleep(<0)
            log.warning("scryfall 429, warte %.1f s", warte)
            time.sleep(warte)
        except http.client.HTTPException as e:  # abgebrochene Antwort (IncompleteRead) wie offline
            raise OSError("Antwort unvollstaendig") from e
    raise OSError("unerreichbar")


def _pfad(name: str) -> Path:
    return ROOT / name


def _lesen_json(p: Path, std: dict) -> dict:
    try:
        return json.loads(atomar.lesen(p))
    except (OSError, ValueError):
        return std


def _lesen_strikt(p: Path) -> dict:
    """Cache vor dem Schreiben lesen: gesperrte Datei -> OSError (nichts ueberschreiben); fehlt oder kaputt -> leer,
    denn der Inhalt laesst sich neu holen."""
    try:
        d = json.loads(atomar.lesen(p))
    except (FileNotFoundError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _schreiben(p: Path, obj: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    atomar.schreiben(p, json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def _budget() -> float:
    b = _lesen_json(_pfad("papier.json"), {}).get("budget_eur", BUDGET_STD)
    return b if isinstance(b, int | float) and not isinstance(b, bool) else BUDGET_STD


def lesen() -> dict:
    """preise.json + "budget_eur"; fehlende Namen kommen aus papier_karten.json; ohne Cache {"stand": None, "karten": {}}."""
    import papierdb  # spaet: papierdb importiert preise

    d = _lesen_json(_pfad("out") / "preise.json", {})
    if not isinstance(d.get("karten"), dict):
        d = {"stand": None, "karten": {}}
    karten = dict(d["karten"])
    for n, c in papierdb.lesen()["karten"].items():
        if n not in karten:
            karten[n] = {
                "eur": c.get("eur"),
                "set": c.get("set"),
                "nr": c.get("nr"),
                "legal": c.get("legal") or {},
                "hinweis": None if c.get("eur") is not None else "kein Preis",
            }
    return {**d, "karten": karten, "budget_eur": _budget()}


def standard() -> dict:
    """papier_standard.json: Tauschkandidaten {"stand", "karten": {name: {...}}}."""
    d = _lesen_json(_pfad("out") / "papier_standard.json", {})
    return d if isinstance(d.get("karten"), dict) else {"stand": None, "karten": {}}


def budget_setzen(eur: float) -> None:
    """Schreibt papier.json {"budget_eur", "stand"}; eur ist schon auf 0..100000 geprueft."""
    eur = int(eur) if float(eur).is_integer() else round(float(eur), 2)
    _schreiben(_pfad("papier.json"), {"budget_eur": eur, "stand": date.today().isoformat()})
    log.info("papier budget gesetzt")


# ---------- Scryfall-Karten ----------
def _eur(c: dict) -> float | None:
    try:
        return float(c["prices"]["eur"])
    except (KeyError, TypeError, ValueError):
        return None


def _arena(c: dict) -> str:
    """Arena nennt Doppelseiten (Verwandlung, Abenteuer) nur mit der Vorderseite; Split/Raum behalten beides."""
    n = c.get("name", "")
    return n.split(" // ")[0] if " // " in n and c.get("layout") not in ("split", "room") else n


def _front(c: dict) -> dict:
    f = c.get("card_faces")
    return f[0] if f else c


def _farbe(c: dict) -> str:
    col = c.get("colors")
    if col is None:
        col = _front(c).get("colors", [])
    return "".join(x for x in "WUBRG" if x in col)


def _typ(c: dict) -> str:
    t = (_front(c).get("type_line") or c.get("type_line") or "").split(" // ")[0]
    for roh, kurz in (
        ("Land", "Land"),
        ("Creature", "Cre"),
        ("Planeswalker", "Plane"),
        ("Instant", "Inst"),
        ("Sorcery", "Sorc"),
        ("Enchantment", "Ench"),
        ("Artifact", "Art"),
    ):
        if roh in t:
            return kurz
    return ""


FORMATE = ("standard", "pioneer", "modern", "commander")


def _legal(c: dict) -> dict:
    lg = c.get("legalities") or {}
    return {f: lg.get(f) == "legal" for f in FORMATE}


def _eintrag(eur: float | None, c: dict, hinweis: str | None = None) -> dict:
    return {
        "eur": eur,
        "set": c.get("set"),
        "nr": c.get("collector_number"),
        "legal": _legal(c),
        "hinweis": "kein Preis" if eur is None else hinweis,
    }


def _merken(best: dict, c: dict) -> None:
    """Billigsten Druck je Arena-Name behalten (Drucke ohne eur zaehlen nur, wenn es nichts anderes gibt)."""
    n, e = _arena(c), _eur(c)
    alt = best.get(n)
    if alt is None or (e is not None and (alt[0] is None or e < alt[0])):
        best[n] = (e, c)


def _standard_holen() -> dict:
    """Alle Standard-Drucke seitenweise -> {Arena-Name: (eur|None, Karte)}."""
    best: dict = {}
    url = "/cards/search?" + urllib.parse.urlencode(
        {"q": "legal:standard game:paper", "unique": "prints", "order": "name"}
    )
    while url:
        j = _http(url)
        for c in j.get("data", []):
            _merken(best, c)
        url = j.get("next_page") if j.get("has_more") else None
    return best


def _suchname(name: str) -> str:
    """Arena-Schreibweise -> Scryfall-Name: 'A-Name' (Alchemy-Rebalance), 'A /// B' (Split)."""
    n = name.removeprefix("A-")
    return n.replace(" /// ", " // ")


def _sammlung_holen(namen: list[str]) -> dict:
    """Namen ausserhalb Standard -> {Name: (eur|None, Karte)} ueber /cards/collection (75er Pakete)."""
    out: dict = {}
    for i in range(0, len(namen), 75):
        paket = namen[i : i + 75]
        ids = [{"name": _suchname(n)} for n in paket]
        j = _http("/cards/collection", {"identifiers": ids})
        nach = {}
        for c in j.get("data", []):
            nach[c.get("name", "").lower()] = c
            nach.setdefault(_arena(c).lower(), c)
        for n in paket:
            c = nach.get(_suchname(n).lower())
            if c:
                out[n] = (_eur(c), c)
    return out


def _deckkarten(root: Path, nur_papier: bool = False) -> set[str]:
    """Kartennamen aller Decks (decks, decks\\meta, decks\\historic)."""
    namen: set[str] = set()
    d = root / "decks"
    dateien = [*d.glob("*.txt"), *(d / "meta").glob("*.txt"), *(d / "historic").glob("*.txt")]
    for p in [*([] if nur_papier else dateien), *(d / "papier").glob("*.txt")]:
        try:
            _, main, side, _ = deckbau.parse(str(p))
        except (OSError, ValueError):
            continue
        namen |= set(main) | set(side)
    return namen


def _sammlungskarten() -> set[str]:
    """Kartennamen der Papier-Sammlung; unlesbar -> leer (Preise duerfen daran nie scheitern)."""
    import papiersammlung  # spaet, wie papierdb

    try:
        return set(papiersammlung.lesen()["karten"])
    except Exception as e:  # noqa: BLE001
        log.warning("sammlung fuer preise: %s", type(e).__name__)
        return set()


def _kandidat(eur: float, c: dict) -> dict:
    import papierdb  # spaet: papierdb importiert preise

    pd = papierdb.baue(c)
    return {
        "kosten": pd["kosten"],
        "max": pd["max"],
        "eur": eur,
        "mw": int(c.get("cmc") or 0),
        "typ": _typ(c),
        "farbe": _farbe(c),
        "ident": "".join(x for x in "WUBRG" if x in (c.get("color_identity") or [])),
        "legal": _legal(c),
        "seltenheit": c.get("rarity"),
        "set": c.get("set"),
        "nr": c.get("collector_number"),
    }


def aktualisieren() -> dict:
    """{"ok", "teile": [["Preise", ok, {de, en}]], "stand"}; haelt keinen Lock (den hat routen)."""
    heute = date.today().isoformat()
    try:
        std = _standard_holen()
        namen = _deckkarten(ROOT) | _sammlungskarten()  # einmal; Sammlung bleibt nach Rotation bepreist
        fehlt = sorted(n for n in namen if n not in std and n.split(" // ")[0] not in std)
        extra = _sammlung_holen(fehlt) if fehlt else {}
    except (OSError, ValueError) as e:  # URLError/HTTPError sind OSError; Text nie loggen (kann URL enthalten)
        log.error("preise abgebrochen: %s", type(e).__name__)
        msg = {"de": "Scryfall nicht erreichbar, alte Preise bleiben.", "en": "Scryfall unreachable, old prices kept."}
        return {"ok": False, "teile": [["Preise", False, msg]], "stand": lesen().get("stand")}
    karten: dict = {}
    kand: dict = {}
    for n, (e, c) in std.items():
        karten[n] = _eintrag(e, c)
        full = c.get("name", n)
        if full != n:
            karten.setdefault(full, _eintrag(e, c))
        t = _typ(c)
        if (
            e is not None and t and (t != "Land" or papierregeln.ist_basic(n))
        ):  # Basisland: Ersatz fuer teure Nichtbasislaender
            kand[n] = _kandidat(e, c)
    for n in namen:
        if n in karten:
            continue
        if n.split(" // ")[0] in karten:  # Moxfield schreibt beide Seiten, Arena nur die Vorderseite
            karten[n] = {**karten[n.split(" // ")[0]], "hinweis": karten[n.split(" // ")[0]]["hinweis"] or "Arena-Name"}
        elif n in extra:
            e, c = extra[n]
            karten[n] = _eintrag(e, c, "Arena-Name" if _suchname(n) != n else None)
        else:
            karten[n] = {"eur": None, "set": None, "nr": None, "legal": dict.fromkeys(FORMATE, False)}
            karten[n]["hinweis"] = "kein Preis"
    _schreiben(_pfad("out") / "preise.json", {"stand": heute, "quelle": QUELLE, "karten": karten})
    _schreiben(_pfad("out") / "papier_standard.json", {"stand": heute, "karten": kand})
    try:  # Papier-Kartendaten (Bilder, Regeln) fuer die Papier-Decks; darf Preise nie kippen
        import papierdb

        papierdb.nachladen(sorted(_deckkarten(ROOT, nur_papier=True)), erneuern=True)
    except Exception as e:  # noqa: BLE001
        log.warning("papierdb nachladen: %s", type(e).__name__)
    ohne = sum(1 for v in karten.values() if v["eur"] is None)
    log.info("preise ok karten=%d standard=%d ohne_preis=%d", len(karten), len(std), ohne)
    msg = {
        "de": f"{len(karten)} Karten, {ohne} ohne Preis. Stand {heute}.",
        "en": f"{len(karten)} cards, {ohne} without a price. As of {heute}.",
    }
    return {"ok": True, "teile": [["Preise", True, msg]], "stand": heute}
