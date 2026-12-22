"""routen 1.7.0: Routen-Tabellen des Deck-Managers: GET[pfad] = fn(q) -> (code, dict|str), POST[pfad] = fn(body).
DE: Host/Origin-Pruefung, 64-KB-Grenze und Asset-Route bleiben in app.py. Validierung hier, Logik in den Modulen.
    Fachmodule mit eigenen Routen (GET/POST-Tabellen) werden unten eingesammelt: routen_deck, manarechner, auswertung,
    deckvergleich, deckloeschen, routen_arenadecks, budget, papiersammlung,
    forge, deckbild. Der Selbsttest der Routen steht in app.py (selbsttest).
EN: Route tables; app.py keeps the transport checks. bind() hands over the app module (no circular import).
Aufruf / usage: import routen; routen.bind(app); code, body = routen.GET["/api/status"]({})
"""

import os
import re
import threading
import time
import traceback
from pathlib import Path

import auswertung
import budget
import deckbau
import deckbild
import deckloeschen
import deckvergleich
import ergebnisse
import forge
import legal
import manarechner
import matches
import meta
import papierdb
import papierdecks
import papierregeln
import papiersammlung
import pcs
import preise
import rotplan
import routen_arenadecks
import routen_deck
import sets
import spielweise
import sync
import verlauf

VERSION = "1.7.0"  # 1.7.0: Backend-Umbau, Fachmodul-Routen eingesammelt; 1.6.0: Spielweise; 1.5.4: Legal machen
HIER = Path(__file__).resolve().parent
A = None  # app-Modul, von app.py per bind() gesetzt
UI = re.compile(r"/ui/[a-z0-9-]+\.js")  # Frontend-Skripte aus ui/: kein IGNORECASE, nur .js
V_RE = re.compile(r"\d{8}-\d{6}")
M_RE = re.compile(r"[0-9a-f]{16}")
MODI = ("arena", "papier")
PAPIERFORMATE = tuple(papierregeln.FORMATE)
BILD = re.compile(r"/bild/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?:(?:-b)?\.jpg|-art\.webp))")
_plock = threading.Lock()  # Preis-Aktualisierung: nur ein Lauf
_swlock = threading.Lock()  # Spielweise erzeugen: nur ein Claude-Aufruf zur selben Zeit


def bind(app) -> None:
    global A
    A = app


def _fehler(code: int, de: str, en: str) -> tuple:
    return code, {"fehler": {"de": de, "en": en}}


def _modus(wert) -> str | None:
    wert = "arena" if wert is None else wert
    return wert if wert in MODI else None


def _deck(q: dict, modus: str = "arena") -> str | None:
    d = q.get("deck")
    return d if ergebnisse.deck_ok(d, modus) else None


def _name_ok(n) -> bool:
    """Kartenname: 1-150 Zeichen, keine Steuerzeichen."""
    return isinstance(n, str) and 0 < len(n) <= 150 and n.isprintable()


def _bekannt(n: str, pk: dict, db: dict, sk: dict | None = None) -> bool:
    return n in pk or n in (sk or {}) or papierdb.karte(n, db) is not None  # sk: schon in der Sammlung (nach Rotation)


def statisch(pfad: str):
    """/bild/<uuid>.jpg: (code, bytes, ctype, asset) oder None, wenn der Pfad nicht passt."""
    fehlt = (404, b"fehlt", "text/plain", False)
    m = BILD.fullmatch(pfad)
    if m:
        p = HIER / "out" / "bilder" / m.group(1)
        typ = "image/webp" if p.suffix == ".webp" else "image/jpeg"
        return (200, p.read_bytes(), typ, True) if p.is_file() else fehlt
    return None


def _gegner_ok(g) -> bool:
    return g is None or (isinstance(g, str) and g in {a["id"] for a in meta.archetypen()})


# ---------- GET ----------
def g_pcs(q):
    """PCs fuer das Sync-Menue (ohne Host und Ordner) und welcher PC zuletzt die Sammlung geliefert hat."""
    return 200, {
        "pcs": [{"name": p["name"], "label": p["label"], "lokal": sync.pc_wahl(p["name"])[1]} for p in pcs.liste()],
        "stand": pcs.stand(A.HERE),
    }


def p_bauen_pc(d):
    """POST {"pc": name}: Sammlung von einem PC aus pcs.json holen und neu bauen."""
    name = d.get("pc") if isinstance(d, dict) else None
    if not isinstance(name, str) or pcs.finden(name) is None:
        return 400, {"ok": False, "teile": [["PC", False, {"de": "Unbekannter PC.", "en": "Unknown PC."}]]}
    return _bauen(name)


def g_status(q):
    return 200, {
        "version": A.VERSION,
        "busy": A.state["busy"],
        "preise": _plock.locked(),
        "umbenennen_offen": routen_deck.umbenennen_offen(),
    }


def g_sammlung(q):
    try:
        return 200, A.sammlung_liste()  # schon als JSON-Text
    except A.DatenKaputt as e:
        return _fehler(503, f"Datei beschädigt: {e.name}. Neu auslesen.", f"File damaged: {e.name}. Read it again.")


def g_ergebnisse(q):
    modus = _modus(q.get("modus"))
    return (200, ergebnisse.lesen(modus)) if modus else _fehler(400, "Modus ungültig.", "Invalid mode.")


def g_preise(q):
    return 200, preise.lesen()


def g_archetypen(q):
    return 200, meta.archetypen()


def g_matches(q):
    try:
        return 200, matches.offen()
    except ValueError:  # kaputte Datei: melden, nichts ueberschreiben
        return _fehler(
            503,
            "Ergebnisdatei beschädigt (ergebnisse.json oder ergebnisse_offen.json).",
            "Results file damaged (ergebnisse.json or ergebnisse_offen.json).",
        )


DECK_MODUS = ("Deck oder Modus ungültig.", "Invalid deck or mode.")


def g_siegquote(q):
    modus = _modus(q.get("modus"))
    did = modus and _deck(q, modus)
    return (200, ergebnisse.siegquote(did, modus)) if did else _fehler(400, *DECK_MODUS)


def g_meta(q):
    modus = _modus(q.get("modus"))
    return (200, meta.abgleich(modus)) if modus else _fehler(400, "Modus ungültig.", "Invalid mode.")


def g_verlauf(q):
    modus = _modus(q.get("modus"))
    did = modus and _deck(q, modus)
    return (200, verlauf.liste(did, modus)) if did else _fehler(400, *DECK_MODUS)


def g_diff(q):
    modus = _modus(q.get("modus"))
    did, v, gegen = modus and _deck(q, modus), q.get("v", ""), q.get("gegen", "aktuell")
    if not did or not V_RE.fullmatch(v) or (gegen != "aktuell" and not V_RE.fullmatch(gegen)):
        return _fehler(400, "Deck, Modus oder Version ungültig.", "Invalid deck, mode or version.")
    return 200, verlauf.diff(did, v, None if gegen == "aktuell" else gegen, modus)


def g_rotation(q):
    modus = _modus(q.get("modus"))
    return (200, rotplan.rotation(modus)) if modus else _fehler(400, "Modus ungültig.", "Invalid mode.")


def g_sets(q):
    return 200, sets.liste_cache()


def g_psammlung(q):
    return 200, {**papiersammlung.lesen(), **papiersammlung.wert()}


GET = {
    "/api/papier/sammlung": g_psammlung,
    "/api/status": g_status,
    "/api/pcs": g_pcs,
    "/api/sammlung": g_sammlung,
    "/api/ergebnisse": g_ergebnisse,
    "/api/preise": g_preise,
    "/api/archetypen": g_archetypen,
    "/api/matches": g_matches,
    "/api/siegquote": g_siegquote,
    "/api/meta": g_meta,
    "/api/verlauf": g_verlauf,
    "/api/verlauf/diff": g_diff,
    "/api/rotation": g_rotation,
    "/api/sets": g_sets,
}


# ---------- POST ----------
def _fehler_liste(code: int, de: str, en: str) -> tuple:
    return code, {"fehler": [{"de": de, "en": en}]}


def p_analyse(d):  # nur lesen, kein Lock noetig
    if not isinstance(d.get("text"), str):
        return _fehler_liste(400, "Keine Liste.", "No list.")
    modus, eur = _modus(d.get("modus")), d.get("budget_eur")
    if not modus or (
        eur is not None and (isinstance(eur, bool) or not isinstance(eur, int | float) or not 0 <= eur <= 100000)
    ):
        return _fehler_liste(400, "Modus oder Budget ungültig.", "Invalid mode or budget.")
    if modus == "papier" and d.get("format") is not None and d.get("format") not in PAPIERFORMATE:
        return _fehler_liste(400, "Papier-Format ungültig.", "Invalid paper format.")
    kw = {"budget": d.get("budget") is True}
    if modus == "papier":
        kw.update(modus="papier", budget_eur=eur)
    try:
        return 200, budget.analyse(d["text"], d.get("format"), **kw)
    except FileNotFoundError as e:
        A.log.error("analyse datei fehlt %s", os.path.basename(e.filename or ""))
        name = os.path.basename(e.filename or "")
        return _fehler_liste(
            503,
            f"{name} fehlt: im Sync-Menü die Sammlung lesen.",
            f"{name} missing: read the collection in the sync menu.",
        )
    except (OSError, ValueError):  # Kartenliste wird gerade neu geschrieben
        A.log.error("analyse %s", traceback.format_exc())
        return _fehler_liste(
            503,
            "Kartenlisten werden gerade neu gebaut, gleich noch einmal prüfen.",
            "Card lists are being rebuilt, check again shortly.",
        )


TEXT_MAX = 20000  # wie der Editor (ui\editor.js)


def p_legal(d):
    """POST {modus, text, format}: nicht legale Karten tauschen (legal.py); Vorschlag, speichert nichts, kein Lock."""
    text = d.get("text") if isinstance(d, dict) else None
    if not isinstance(text, str) or not text.strip() or len(text) > TEXT_MAX:
        return _fehler(400, "Keine oder zu lange Liste.", "No list or list too long.")
    modus = _modus(d.get("modus"))
    if modus is None:
        return _fehler(400, "Modus ungültig.", "Invalid mode.")
    if modus == "papier":
        return _fehler(
            400,
            "Legal machen gibt es nur für Arena-Decks. Bei Papier-Decks zeigt Prüfen die Regelfehler.",
            "Make legal is only available for Arena decks. For paper decks, Check shows the rule errors.",
        )
    fmt = d.get("format")
    if fmt is not None and fmt not in budget.FORMATE:
        return _fehler(400, "Format ungültig.", "Invalid format.")
    _, main, side, _ = deckbau.parse_lines(text.splitlines())
    if not main and not side:
        return _fehler(400, "Keine Karten in der Liste.", "No cards in the list.")
    try:
        r = legal.legal_machen(text, fmt)
    except (OSError, ValueError):  # Kartenliste wird gerade neu geschrieben
        A.log.error("legal %s", traceback.format_exc())
        r = None
    if r is None:
        return _fehler(
            503,
            "Kartenliste fehlt oder wird gerade neu gebaut. Im Reiter Karten auslesen 'Nur neu bauen' ausführen.",
            "Card list missing or being rebuilt. Run 'Rebuild only' on the Read cards tab.",
        )
    return 200, r


BELEGT = {
    "de": "Ein Sync läuft noch. Gleich noch einmal versuchen.",
    "en": "A sync is still running. Try again shortly.",
}
WARTEN = 2  # Sekunden: kurze Laeufe (Seite neu bauen) abwarten, einen langen Sync nicht


def p_deck(d):
    if _modus(d.get("modus")) is None:
        return 400, {"ok": False, "teile": [["Deck", False, {"de": "Modus ungültig.", "en": "Invalid mode."}]], "id": None}
    if not A.lock.acquire(timeout=WARTEN):  # nie minutenlang auf einen Sync warten
        return 409, {"ok": False, "teile": [["Deck", False, BELEGT]], "id": None}
    try:
        ok, teile, did = A.deck_speichern(d)
    finally:
        A.lock.release()
    return (200 if did else 400), {"ok": ok, "teile": teile, "id": did, "stand": did and A.deck_stand(d, did)}


def p_kopieren(d):
    """Arena-Deck als Papier-Deck kopieren; 409 wenn es das Papier-Deck schon gibt oder ein Sync laeuft."""
    did = d.get("deck")
    if not ergebnisse.deck_ok(did):
        return 400, {"ok": False, "id": None, "teile": [["Deck", False, {"de": "Deck ungültig.", "en": "Invalid deck."}]]}
    if not A.lock.acquire(timeout=WARTEN):
        return 409, {"ok": False, "id": None, "teile": [["Deck", False, BELEGT]]}
    try:
        code, r = papierdecks.kopieren(did)
        if code == 200:
            ok, teile = A.bauen("", nur_seite=True)
            r = {**r, "ok": ok, "teile": r["teile"] + [list(t) for t in teile]}
    finally:
        A.lock.release()
    return code, r


def p_spielweise(d):
    """POST {modus, deck}: Claude schreibt die Spielweise (spielweise.py). Nur auf Knopfdruck, ein Lauf zugleich (409).
    Waehrend des Claude-Aufrufs (bis 180 s) kein A.lock; nur Schreiben und Seitenbau kurz unter A.lock (WARTEN).
    Log: nur Modus, Dauer und Ergebnisart, nie Prompt, Antwort oder Kartenliste."""
    modus = _modus(d.get("modus")) if isinstance(d, dict) else None
    if modus is None:
        return _fehler(400, "Modus ungültig.", "Invalid mode.")
    did = _deck(d, modus)
    if not did:
        return _fehler(400, "Deck ungültig.", "Invalid deck.")
    if not _swlock.acquire(blocking=False):
        return _fehler(
            409,
            "Claude schreibt gerade schon eine Spielweise. Bitte warten.",
            "Claude is already writing a play guide. Please wait.",
        )
    t0, art = time.monotonic(), "fehler"
    try:
        try:
            felder, h = spielweise.erzeugen(did, modus)
        except spielweise.Fehler as e:
            art = e.art
            return _fehler(e.code, e.de, e.en)
        if not A.lock.acquire(timeout=WARTEN):
            art = "belegt"
            return _fehler(
                409,
                "Ein Sync läuft noch, die Spielweise wurde nicht gespeichert. Gleich noch einmal versuchen.",
                "A sync is still running, the play guide was not saved. Try again shortly.",
            )
        try:
            if not ergebnisse.deck_ok(did, modus):  # in der Zwischenzeit umbenannt oder geloescht
                art = "deck_weg"
                return _fehler(
                    409, "Das Deck gibt es nicht mehr. Nichts gespeichert.", "The deck is gone. Nothing saved."
                )
            stand = spielweise.speichern(did, modus, felder, h)
            seite, _ = A.bauen("", nur_seite=True)
        finally:
            A.lock.release()
        art = "ok"
        return 200, {"ok": True, "stand": stand, "dauer_s": round(time.monotonic() - t0, 1), "seite": seite,
                     "spielweise": felder}  # fmt: skip
    except Exception as e:  # noqa: BLE001 - nie mit Inhalt ins Log
        art = "crash_" + type(e).__name__
        return _fehler(500, "Unerwarteter Fehler, nichts gespeichert.", "Unexpected error, nothing saved.")
    finally:
        _swlock.release()
        A.log.info("spielweise modus=%s dauer_s=%.1f ergebnis=%s", modus, time.monotonic() - t0, art)


def p_wildcards(d, aus_log=False):
    if not A.lock.acquire(timeout=WARTEN):
        return 409, {"ok": False, "teile": [["Wildcards", False, BELEGT]]}
    try:
        fehler, w = A.wildcards_aus_log() if aus_log else (A.wildcards_speichern(d), d)
        if fehler:
            return 400, {"ok": False, "teile": [["Wildcards", False, fehler]]}
        ok, teile = A.bauen("", nur_seite=True)
    finally:
        A.lock.release()
    return 200, {"ok": ok, "teile": [["Wildcards", True, A.wc_text(w)], *teile]}


def p_wildcards_log(d):
    return p_wildcards(d, aus_log=True)


def p_match(d):
    if _modus(d.get("modus")) is None or ("gegner" in d and not _gegner_ok(d["gegner"])):
        return 400, {"ok": False, "bilanz": None}
    r = ergebnisse.match_aendern(d)
    if r is None:
        return 400, {"ok": False, "bilanz": None}
    return 200, {
        "ok": True,
        "bilanz": r[0],
        "geloescht": r[1],
    }  # geloescht false: nur Log-Eintraege da, nichts entfernt


def p_zuordnen(d):
    m, deck, gegner = d.get("m"), d.get("deck"), d.get("gegner")
    if not isinstance(m, str) or not M_RE.fullmatch(m) or not _gegner_ok(gegner):
        return _fehler(400, "Match ungültig.", "Invalid match.")
    if deck is not None and not ergebnisse.deck_ok(deck):
        return _fehler(400, "Deck ungültig.", "Invalid deck.")
    try:
        ok = matches.zuordnen(m, deck, gegner)
    except ValueError:  # auch aus ergebnisse.json (lesen_roh) oder meta.archetypen
        return _fehler(
            503,
            "Ergebnisdatei beschädigt (ergebnisse.json oder ergebnisse_offen.json).",
            "Results file damaged (ergebnisse.json or ergebnisse_offen.json).",
        )
    return (200 if ok else 404), {"ok": ok}


def p_einlesen(d):
    r = matches.einlesen_lokal()
    fehler = r.get("fehler")
    n = f"{r['neu']} neu, {r['zugeordnet']} zugeordnet, {r['offen']} offen, {r.get('remis', 0)} Remis"
    en = f"{r['neu']} new, {r['zugeordnet']} assigned, {r['offen']} open, {r.get('remis', 0)} draws"
    if fehler:
        n, en = f"Matches einlesen fehlgeschlagen ({fehler}).", f"Reading matches failed ({fehler})."
    return 200, {"ok": not fehler, **r, "teile": [["Matches", not fehler, {"de": n, "en": en}]]}


def p_papier(d):
    eur = d.get("budget_eur")
    if isinstance(eur, bool) or not isinstance(eur, int | float) or not 0 <= eur <= 100000:
        return _fehler(400, "Budget: Zahl von 0 bis 100000.", "Budget: number from 0 to 100000.")
    preise.budget_setzen(eur)
    return 200, {"ok": True}


def p_psammlung(d):
    """{"setzen":{name:n}} oder {"plus":{name:n}}: <=500 Eintraege, Name bekannt, n 0..999."""
    art = [k for k in ("setzen", "plus") if k in d]
    neu = d.get(art[0]) if len(art) == 1 else None
    if not isinstance(neu, dict) or not 0 < len(neu) <= 500:
        return _fehler(400, "Karten ungültig.", "Invalid cards.")
    pk = preise.lesen().get("karten", {})  # einmal je Anfrage
    db = papierdb.lesen()["karten"]
    sk = papiersammlung.lesen()["karten"]  # einmal je Anfrage
    for n, v in neu.items():
        anzahl_ok = isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 999
        if not _name_ok(n) or not anzahl_ok or not _bekannt(n, pk, db, sk):
            return _fehler(400, "Kartenname oder Anzahl ungültig.", "Invalid card name or count.")
    try:  # papiersammlung hat ein eigenes Lock
        papiersammlung.setzen(neu) if art[0] == "setzen" else papiersammlung.plus(neu)
    except papiersammlung.Unlesbar:
        return 500, {"fehler": papiersammlung.Unlesbar.meldung}
    return 200, {"ok": True, **papiersammlung.lesen(), **papiersammlung.wert()}


def p_preise_neu(d):
    if not _plock.acquire(blocking=False):
        return 409, {"ok": False, "teile": [["Preise", False, {"de": "Läuft schon.", "en": "Already running."}]]}
    try:
        return 200, preise.aktualisieren()
    finally:
        _plock.release()


LAEUFT = {"de": "Ein Lauf ist noch nicht fertig.", "en": "A run is still in progress."}
INTERN = {"de": "Unerwarteter Fehler, Details in logs\\app.log", "en": "Unexpected error, details in logs\\app.log"}


def _bauen(quelle):
    if not A.lock.acquire(blocking=False):
        return 409, {"ok": False, "teile": [["Läuft schon", False, LAEUFT]]}
    A.state["busy"] = True
    try:
        A.log.info("bauen quelle=%s", quelle or "keine")
        ok, teile = A.bauen(quelle)
    except Exception:
        A.log.error("CRASH bauen %s", traceback.format_exc())
        ok, teile = False, [["Fehler", False, INTERN]]
    finally:
        A.state["busy"] = False
        A.lock.release()
    return 200, {"ok": ok, "teile": teile}


POST = {
    "/api/analyse": p_analyse,
    "/api/deck": p_deck,
    "/api/deck/kopieren": p_kopieren,
    "/api/deck/legal": p_legal,
    "/api/deck/spielweise": p_spielweise,
    "/api/papier/sammlung": p_psammlung,
    "/api/wildcards": p_wildcards,
    "/api/wildcards/log": p_wildcards_log,
    "/api/match": p_match,
    "/api/match/zuordnen": p_zuordnen,
    "/api/matches/einlesen": p_einlesen,
    "/api/papier": p_papier,
    "/api/preise/aktualisieren": p_preise_neu,
    "/api/bauen": lambda d: _bauen(""),
    "/api/bauen/neo": lambda d: _bauen("neo"),
    "/api/bauen/go": lambda d: _bauen("go"),
    "/api/bauen/pc": p_bauen_pc,
}

# Routen der Fachmodule: Deck-Werkzeuge, Mana-Rechner, Auswertung, Deck-Vergleich, Papierkorb, Decks aus Arena
for _m in (
    routen_deck,
    manarechner,
    auswertung,
    deckvergleich,
    deckloeschen,
    routen_arenadecks,
    budget,
    papiersammlung,
    forge,
    deckbild,
):
    GET.update(_m.GET)
    POST.update(_m.POST)

# Diese Routen schreiben Decks oder Ergebnisse. Bei offenem Umbenennen-Journal wuerde der Rollback das Neue
# ueberschreiben. Umbenennen, Loeschen und Arena-Import pruefen das selbst.
SCHREIBT = {"/api/deck", "/api/deck/kopieren", "/api/deck/spielweise", "/api/notiz", "/api/match",
            "/api/match/zuordnen", "/api/matches/einlesen", "/api/bauen", "/api/bauen/neo", "/api/bauen/go",
            "/api/bauen/pc"}  # fmt: skip
GESPERRT = {
    "de": "Ein Umbenennen wurde abgebrochen. Programm neu starten (repariert das), bis dahin wird nichts gespeichert. Hilft das nicht: logs\\app.log nennt die Datei im Weg.",
    "en": "A rename was interrupted. Restart the program (this repairs it); until then nothing is saved. If that does not help, logs\\app.log names the blocking file.",
}


def gesperrt(pfad: str):
    """Ersatz-Route (409), wenn pfad schreiben wuerde und ein Journal offen ist; sonst None."""
    if pfad not in SCHREIBT or not routen_deck.umbenennen_offen():
        return None
    antwort = {"ok": False, "id": None, "bilanz": None, "fehler": GESPERRT, "teile": [["Deck", False, GESPERRT]]}
    return lambda _d: (409, antwort)
