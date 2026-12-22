"""routen_deck 1.4.0:Routen fuer Kartenbrowser, Live-Uebersicht, Deckname, Vorlagen, Notizen und Umbenennen (GET/POST-Tabellen wie routen.py).
DE: Eingaben werden hier an der Grenze geprueft; die Logik liegt in kartenpool, editorstand, decknamen, vorlagen, umbenennen, notizen.
    Diese Module werden erst im Handler geladen (fehlt eines: 503). Umbenennen fuehrt nur mit "trocken": false aus.
    Im Log stehen nur Anzahlen, IDs und Fehlertypen, nie Suchtexte, Kartenlisten oder Notizen.
EN: Routes for card browser, live summary, deck name, notes and rename. Input is validated here; modules load lazily.
"""

import importlib
import logging
import re
import threading

import ergebnisse
import notizen
import papierdecks

VERSION = "1.4.0"  # 1.4.0: /api/deckname haengt bei belegter ID -2, -3 an (Schema ohne Format)
log = logging.getLogger("routen_deck")
MODI = ("arena", "papier")
SUCHE_RE = re.compile(r"[\w ,.:&'/-]{0,40}")  # wie kartenpool.SUCH_RE; kein @, keine Steuerzeichen, hoechstens 40 Zeichen
TYP_RE = re.compile(r"[A-Za-z]{1,20}")
THEMA_RE = re.compile(r"[\w ,.'&/-]{0,30}")  # kein @, keine Steuerzeichen
STRAT_RE = re.compile(r"[A-Za-z]{0,20}")  # Liste prueft decknamen.bauen (ok/fehler statt 400, fuer die Live-Vorschau)
SELTEN = ("common", "uncommon", "rare", "mythic")
VID_RE = re.compile(r"(eigen|papier|meta|archiv|vorlage):[A-Za-z0-9][A-Za-z0-9_-]{0,59}")
MAX_TEXT = 20000
MAX_PAARE = 50
_slock = threading.Lock()  # Online-Suche: nur ein Lauf


def _fehler(code: int, de: str, en: str) -> tuple:
    import routen  # noqa: PLC0415 - erst zur Laufzeit: routen importiert dieses Modul

    return routen._fehler(code, de, en)


def _app():
    import routen  # noqa: PLC0415

    return routen.A


def _mod(name: str):
    """Modul laden oder None (parallel entstehende Module)."""
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def _fehlt(name: str) -> tuple:
    return _fehler(503, f"Baustein {name} fehlt.", f"Module {name} is missing.")


def _fmt(modus: str, fmt) -> bool:
    import routen  # noqa: PLC0415

    return fmt in (_app().FORMATE if modus == "arena" else routen.PAPIERFORMATE)


def _farben(wert, erlaubt: str) -> str | None:
    """Teilmenge von erlaubt, jeder Buchstabe einmal; liefert WUBRG-Reihenfolge oder None."""
    if not isinstance(wert, str) or len(set(wert)) != len(wert) or any(c not in erlaubt for c in wert):
        return None
    return "".join(c for c in erlaubt if c in wert)


def umbenennen_offen() -> bool:
    """True, wenn ein Umbenennen-Journal liegt (fuer /api/status); fehlendes Modul = False."""
    m = _mod("umbenennen")
    return bool(m and m.offen())


# ---------- GET ----------
def _suche_filter(q: dict) -> dict | None:
    """Prueft die Filter; None bei jedem ungueltigen Wert."""
    f = {}
    if not SUCHE_RE.fullmatch(q.get("q", "")):
        return None
    f["q"] = q.get("q", "")
    farben = _farben(q.get("farben", ""), "WUBRGC")
    if farben is None or q.get("fm", "enthalten") not in ("genau", "enthalten"):
        return None
    f["farben"], f["modus"] = farben, q.get("fm", "enthalten")
    typ = q.get("typ", "")
    if typ and not TYP_RE.fullmatch(typ):
        return None
    f["typ"] = typ
    mw = q.get("mw", "")
    if mw not in ("", *map(str, range(8))):
        return None
    f["mw"] = int(mw) if mw else None
    if q.get("selten", "") not in ("", *SELTEN) or q.get("besitz", "0") not in ("0", "1"):
        return None
    f["selten"], f["besitz"] = q.get("selten", ""), q.get("besitz", "0") == "1"
    if q.get("sort", "name") not in ("name", "mw"):
        return None
    f["sort"] = q.get("sort", "name")
    return f


def g_suche(q):
    modus = q.get("modus", "arena")
    f = _suche_filter(q) if modus in MODI else None
    seite, online = q.get("seite", "1"), q.get("online", "0")
    if f is None or not _fmt(modus, q.get("fmt")) or not (seite.isdecimal() and int(seite) <= 1000):
        return _fehler(400, "Suchanfrage ungültig.", "Invalid search request.")
    if online not in ("0", "1") or (online == "1" and modus != "papier"):
        return _fehler(400, "Online-Suche nur für Papier.", "Online search is for paper only.")
    kp = _mod("kartenpool")
    if kp is None:
        return _fehlt("kartenpool")
    if online == "1":
        if not _slock.acquire(blocking=False):
            return _fehler(409, "Suche läuft schon.", "A search is already running.")
        try:
            return 200, kp.suchen(modus, q["fmt"], f, int(seite), online=True)
        finally:
            _slock.release()
    return 200, kp.suchen(modus, q["fmt"], f, int(seite))


def g_notiz(q):
    modus = q.get("modus", "arena")
    did = q.get("deck")
    if modus not in MODI or not ergebnisse.deck_ok(did, modus):
        return _fehler(400, "Deck oder Modus ungültig.", "Invalid deck or mode.")
    return 200, notizen.lesen(did, modus)


def g_vorlagen(q):
    """?modus&fmt&farben(auto|WUBRGC)&stufe(1-5|leer) -> {"vorlagen":[...],"meldung"?}."""
    modus, farben, stufe = q.get("modus", "arena"), q.get("farben", "auto"), q.get("stufe", "")
    if (
        modus not in MODI
        or not _fmt(modus, q.get("fmt"))
        or not (farben == "auto" or (farben != "" and _farben(farben, "WUBRGC") is not None))
        or stufe not in ("", "1", "2", "3", "4", "5")
    ):
        return _fehler(400, "Anfrage ungültig.", "Invalid request.")
    vl = _mod("vorlagen")
    if vl is None:
        return _fehlt("vorlagen")
    return 200, vl.liste(modus, q["fmt"], farben, int(stufe) if stufe else None)


def g_vorlage(q):
    """?modus&id -> {"text","name":{farben,thema,strategie,stufe,budget}}; ungueltige id: 400."""
    modus, vid = q.get("modus", "arena"), q.get("id", "")
    if modus not in MODI or not isinstance(vid, str) or not VID_RE.fullmatch(vid):
        return _fehler(400, "Vorlage ungültig.", "Invalid template.")
    vl = _mod("vorlagen")
    if vl is None:
        return _fehlt("vorlagen")
    try:
        return 200, vl.text(modus, vid)
    except ValueError:
        return _fehler(400, "Vorlage ungültig.", "Invalid template.")


def g_umbenennen(q):
    modus = q.get("modus")
    if modus not in MODI:
        return _fehler(400, "Modus ungültig.", "Invalid mode.")
    um = _mod("umbenennen")
    return (200, {"paare": um.vorschau(modus)}) if um else _fehlt("umbenennen")


# ---------- POST ----------
def p_stand(d):
    modus, fmt, text = d.get("modus"), d.get("format"), d.get("text")
    if modus not in MODI or not _fmt(modus, fmt) or not isinstance(text, str) or len(text) > MAX_TEXT:
        return _fehler(400, "Eingabe ungültig.", "Invalid input.")
    es = _mod("editorstand")
    return (200, es.stand(modus, fmt, text)) if es else _fehlt("editorstand")


def p_deckname(d):
    """{modus, format, farben?, thema, strategie, budget, stufe?, text?, alt?} -> Name, ID, frei, zerlegt."""
    modus, fmt, thema, alt, text = d.get("modus"), d.get("format"), d.get("thema", ""), d.get("alt"), d.get("text")
    farben, strat, stufe = d.get("farben"), d.get("strategie", ""), d.get("stufe")
    if (
        modus not in MODI
        or not _fmt(modus, fmt)
        or not isinstance(thema, str)
        or not THEMA_RE.fullmatch(thema)
        or ergebnisse.ZIFFERN_RE.search(thema)
        or not isinstance(strat, str)
        or not STRAT_RE.fullmatch(strat)
        or not (stufe is None or (type(stufe) is int and 1 <= stufe <= 5))
        or not isinstance(d.get("budget", False), bool)
        or (farben is not None and _farben(farben, "WUBRG") is None)
        or (text is not None and (not isinstance(text, str) or len(text) > MAX_TEXT))
        or (alt is not None and not ergebnisse.deck_ok(alt, modus))
    ):
        return _fehler(400, "Eingabe ungültig.", "Invalid input.")
    dn = _mod("decknamen")
    if dn is None:
        return _fehlt("decknamen")
    if farben is None:  # Vorschlag aus der Liste (eine Quelle: editorstand)
        es = _mod("editorstand")
        st = es.stand(modus, fmt, text) if es and text else {}
        farben = _farben(st.get("farben", ""), "WUBRG") or ""
    r = dn.bauen(fmt, _farben(farben, "WUBRG"), thema, strat, d.get("budget", False), stufe)
    did, ordner = r.get("id") or "", ergebnisse._ordner(modus)
    if r.get("ok") and did != alt and (ordner / f"{did}.txt").exists():  # ID ohne Format: gleiches Deck in 2 Formaten
        belegt = {p.stem.casefold() for p in ordner.glob("*.txt")} - {str(alt or "").casefold()}
        did = dn.eindeutig(did, belegt)
        r = {**r, "id": did, "name": dn.anzeige(did)}
    frei = bool(r.get("ok")) and (did == alt or not (ordner / f"{did}.txt").exists())
    out = {**r, "farben": farben, "farbname": dn.farbname(farben), "frei": frei}
    if alt:
        out["zerlegt"] = dn.zerlegen(alt)
    return 200, out


def p_erzeugen(d):
    """{modus:"arena", format, farben("auto"|WUBRG), stufe 1-5, strategie?, auswahl?("besitz"|"wildcards"|"egal")} -> Vorlage oder generierte Rohfassung (nichts wird gespeichert)."""
    farben, strat, wahl = d.get("farben", "auto"), d.get("strategie", ""), d.get("auswahl", "wildcards")
    if (
        wahl not in ("besitz", "wildcards", "egal")  # Standard: wildcards
        or d.get("modus", "arena") != "arena"
        or not _fmt("arena", d.get("format"))
        or not (farben == "auto" or (farben != "" and _farben(farben, "WUBRG") is not None))
        or type(d.get("stufe")) is not int
        or not 1 <= d["stufe"] <= 5
        or not isinstance(strat, str)
        or not STRAT_RE.fullmatch(strat)
    ):
        return _fehler(400, "Eingabe ungültig.", "Invalid input.")
    dg = _mod("deckgenerator")
    if dg is None:
        return _fehlt("deckgenerator")
    try:
        return 200, dg.erzeugen("arena", d["format"], farben, d["stufe"], strat, wahl)
    except ValueError as e:
        if e.args and e.args[0] == "pool":
            return _fehler(503, *dg.FEHLER["pool"])
        return _fehler(400, "Eingabe ungültig.", "Invalid input.")


def p_notiz(d):
    modus, did, text = d.get("modus", "arena"), d.get("deck"), d.get("text")
    if modus not in MODI or not ergebnisse.deck_ok(did, modus) or not isinstance(text, str):
        return _fehler(400, "Deck, Modus oder Text ungültig.", "Invalid deck, mode or text.")
    try:
        return 200, notizen.schreiben(did, modus, text)
    except ValueError as e:
        grund = e.args[0] if e.args else "text"
        if grund == "laenge":
            return _fehler(
                400, f"Notiz zu lang (höchstens {notizen.MAX} Zeichen).", f"Note too long (max {notizen.MAX})."
            )
        return _fehler(400, "Notiz enthält ungültige Zeichen.", "Note contains invalid characters.")


def _paar_ok(p) -> bool:
    if not isinstance(p, dict) or p.get("modus") not in MODI:
        return False
    alt, neu = p.get("alt"), p.get("neu")
    return (
        ergebnisse.deck_ok(alt, p["modus"])
        and isinstance(neu, str)
        and neu != alt
        and bool(ergebnisse.DECK_RE.fullmatch(neu))
        and papierdecks.deck_id(neu) == neu
    )


def p_umbenennen(d):
    paare, trocken = d.get("paare"), d.get("trocken", True)
    if not isinstance(trocken, bool) or not isinstance(paare, list) or not 0 < len(paare) <= MAX_PAARE:
        return _fehler(400, f"1 bis {MAX_PAARE} Paare nötig.", f"1 to {MAX_PAARE} pairs needed.")
    if not all(_paar_ok(p) for p in paare):
        return _fehler(400, "Paar ungültig.", "Invalid pair.")
    paare = [{"modus": p["modus"], "alt": p["alt"], "neu": p["neu"]} for p in paare]
    um = _mod("umbenennen")
    if um is None:
        return _fehlt("umbenennen")
    if trocken:  # ohne ausdrueckliches "trocken": false nie ausfuehren
        return 200, um.plan(paare)
    app = _app()
    if not app.lock.acquire(blocking=False):
        return _fehler(409, "Ein Lauf ist noch nicht fertig.", "A run is still in progress.")
    try:
        with ergebnisse.LOCK:
            plan = um.plan(paare)
            r = {"ok": False, "fehler": plan["fehler"]} if plan["fehler"] else um.ausfuehren(paare)
        log.info("umbenennen paare=%d ok=%s", len(paare), r.get("ok"))
        if plan["fehler"]:
            return 409, r
        if not r.get("ok"):
            return 500, r
        for p in paare:  # Papier-Decks haben kein deckbau.py
            if p["modus"] == "arena":
                app.run([*app.PY, "deckbau.py", p["neu"]])
        ok, teile = app.bauen("", nur_seite=True)
        return 200, {**r, "ok": ok, "teile": [list(t) for t in teile]}
    finally:
        app.lock.release()


GET = {
    "/api/karten/suche": g_suche,
    "/api/notiz": g_notiz,
    "/api/decks/umbenennen": g_umbenennen,
    "/api/vorlagen": g_vorlagen,
    "/api/vorlage": g_vorlage,
}
POST = {
    "/api/editor/stand": p_stand,
    "/api/deckname": p_deckname,
    "/api/deck/erzeugen": p_erzeugen,
    "/api/notiz": p_notiz,
    "/api/decks/umbenennen": p_umbenennen,
}


def selbsttest():
    """Validierung lehnt Boeses ab, ohne Module, Server oder Schreiben."""
    boese = ("../app", "..", "a/b", "a\\b", "", "CON", "nul", "COM1", "x" * 61, "-x", "a b", "a.b")
    for b in boese:
        assert not ergebnisse.deck_ok(b, "arena") and not ergebnisse.deck_ok(b, "papier"), b  # noqa: S101
    for b in ("../app", "CON", "a/b", "", "x" * 61):
        try:
            notizen.pfad(b, "arena")
        except ValueError:
            continue
        raise AssertionError(b)
    for modus in ("x", None, "ARENA"):
        assert g_notiz({"deck": "x", "modus": modus})[0] == 400, modus  # noqa: S101
    assert g_suche({"modus": "x", "fmt": "Standard"})[0] == 400  # noqa: S101
    assert g_suche({"modus": "arena", "fmt": "Nix"})[0] == 400  # noqa: S101
    for q in ("a@b", "x" * 41, "a\nb", "a;b"):
        assert _suche_filter({"q": q}) is None, q  # noqa: S101
    assert _suche_filter({"q": "Lightning Bolt"}) and _suche_filter({"q": "x" * 40})  # noqa: S101
    for k, v in (("farben", "WW"), ("farben", "X"), ("mw", "8"), ("selten", "x"), ("besitz", "2"), ("sort", "x")):
        assert _suche_filter({k: v}) is None, k  # noqa: S101
    for text in ("x" * (notizen.MAX + 1), "a\x00b", "a\x1bb"):
        try:
            notizen.schreiben("Izzet-Tempo", "arena", text)
        except ValueError:
            continue
        raise AssertionError("Notiz angenommen")
    assert p_stand({"modus": "arena", "format": "Standard", "text": 5})[0] == 400  # noqa: S101
    for boese in ({"thema": "a@b"}, {"thema": "x" * 31}, {"thema": "Tel 0123456"}, {"stufe": 6}, {"stufe": True}):
        assert p_deckname({"modus": "arena", "format": "Standard", "strategie": "Tempo", **boese})[0] == 400  # noqa: S101
    assert p_deckname({"modus": "arena", "format": "Standard", "strategie": "Tempo; x"})[0] == 400  # noqa: S101
    assert p_umbenennen({"paare": [{"modus": "arena", "alt": "a", "neu": "b"}] * 51})[0] == 400  # noqa: S101
    for q in ({"fmt": "Nix"}, {"fmt": "Standard", "farben": "WW"}, {"fmt": "Standard", "farben": ""}, {"stufe": "6"}):
        assert g_vorlagen({"modus": "arena", "fmt": "Standard", **q})[0] == 400, q  # noqa: S101
    for v in ("../x", "meta:", "x:y", "meta:../a", "meta:a/b", "meta:" + "a" * 61, "eigen:a b"):
        assert g_vorlage({"modus": "arena", "id": v})[0] == 400, v  # noqa: S101
    for boese in ({"modus": "papier"}, {"format": "Nix"}, {"farben": "WW"}, {"farben": "C"}, {"farben": ""}, {"stufe": 0}, {"stufe": "3"}, {"stufe": True}, {"strategie": "Aggro;"}, {"auswahl": "alles"}, {"auswahl": 1}):
        assert p_erzeugen({"modus": "arena", "format": "Standard", "stufe": 3} | boese)[0] == 400, boese  # noqa: S101
    assert p_umbenennen({"paare": [], "trocken": False})[0] == 400  # noqa: S101
    assert p_umbenennen({"paare": [{"modus": "arena", "alt": "../x", "neu": "b"}], "trocken": False})[0] == 400  # noqa: S101
    assert p_umbenennen({"paare": [{"modus": "arena", "alt": "a", "neu": "b"}], "trocken": "nein"})[0] == 400  # noqa: S101
