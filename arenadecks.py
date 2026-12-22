"""arenadecks 1.3.0: Decks aus Arena holen / Get decks from Arena (nur stdlib plus Projektmodule).
DE: Liest aus dem letzten "<== StartHook"-Block im Player.log (ohne Block: Player-prev.log) nur die Schluessel
    DeckSummaries und DecksInternal, sonst nichts (kein Inventar, keine Wildcards). Arenas vorgefertigte Decks
    (Block DeckGetAllPreconDecksV3) werden nie gelesen. Karten-IDs (GrpId) loest die lokale Arena-Kartendatenbank auf.
    Die interne Deck-ID verlaesst dieses Modul nie: Auswahlschluessel ist sha256(id)[:12]. Im Log nur Anzahlen,
    nie Decknamen, Kartenlisten oder IDs. importieren() erwartet, dass der Aufrufer A.lock haelt (routen_arenadecks).
EN: Reads only DeckSummaries and DecksInternal from the last StartHook block of the Arena log (fallback Player-prev.log),
    resolves card ids with the local card database and writes the chosen decks as decks\\<id>.txt. Precon decks are
    never read. The internal deck id never leaves this module; the selection key is sha256(id)[:12]. Logs hold counts only.
"""

import datetime
import hashlib
import json
import logging
import math
import os
import re
import sqlite3

import atomar
import decknamen
import deckloeschen
import ergebnisse
import mtga_export
import papierdecks

VERSION = "1.3.0"  # 1.3.0: Brawl (HistoricBrawl); 1.2.0: Datei-ID ohne Format; 1.1.0: Feld "fremd"
log = logging.getLogger("arenadecks")
MARKE = "<== StartHook"
FORMATE = ("Standard", "Alchemy", "Explorer", "Historic", "Timeless", "Brawl")  # = app.FORMATE (Test prueft das)
TAGE = 90  # vorausgewaehlt: in den letzten 90 Tagen gespielt oder geaendert
MIN_KARTEN = 40
KEY_RE = re.compile(r"[0-9a-f]{12}")
ID_MAX = 60
LOG_DIR = None  # None = mtga_export.ARENA_LOG_DIR; Tests lenken auf einen Temp-Ordner unter _test
ZONEN = ("MainDeck", "Sideboard", "CommandZone", "Companions")
SET_RE = re.compile(r"[A-Z0-9]+")
TEXTE = {
    "kein_block": (
        "Kein Deck-Block im Arena-Log. In Arena 'Detailed Logs' anschalten, Arena neu starten, dann erneut.",
        "No deck block in the Arena log. Turn on 'Detailed Logs' in Arena, restart Arena, then try again.",
    ),
    "keine_db": (
        "Arena-Kartendatenbank nicht gefunden. Ist Arena auf diesem PC installiert?",
        "Arena card database not found. Is Arena installed on this PC?",
    ),
}
GRUND = {
    "existiert": ("Ein Deck mit diesem Namen gibt es schon, nicht überschrieben.", "A deck with this name already exists, not overwritten."),
    "leer": ("Keine bekannte Karte im Hauptdeck.", "No known card in the main deck."),
    "fehlt": ("Nicht mehr im Arena-Log.", "No longer in the Arena log."),
}


class Fehler(Exception):
    """Klare Meldung DE+EN ohne Logdaten (art: kein_block | keine_db)."""

    def __init__(self, art: str):
        super().__init__(art)
        self.art = art

    def meldung(self) -> dict:
        de, en = TEXTE[self.art]
        return {"de": de, "en": en}


def _grund(art: str) -> dict:
    de, en = GRUND[art]
    return {"de": de, "en": en}


# ---------- Arena-Log ----------
def _logs() -> list:
    d = LOG_DIR or mtga_export.ARENA_LOG_DIR
    return [os.path.join(d, "Player.log"), os.path.join(d, "Player-prev.log")]


def _naechste_marke(text: str, ab: int) -> int:
    """Beginn des naechsten Log-Blocks ("<==" oder "==>") nach ab; sonst Textende."""
    treffer = [i for i in (text.find("<==", ab), text.find("==>", ab)) if i >= 0]
    return min(treffer) if treffer else len(text)


def _block(text: str):
    """Letzter StartHook-Block mit DeckSummaries (Liste) und DecksInternal (dict) -> (summaries, decks) oder None.
    Das JSON muss vor der naechsten Marke beginnen: ein fremder Block (z. B. Precon) wird nie gelesen."""
    dec = json.JSONDecoder()
    i = len(text)
    while (i := text.rfind(MARKE, 0, i)) >= 0:
        j = text.find("{", i)
        if j < 0 or j > _naechste_marke(text, i + len(MARKE)):
            continue
        try:
            obj, _ = dec.raw_decode(text, j)
        except (ValueError, RecursionError):
            continue
        if not isinstance(obj, dict):
            continue
        s, d = obj.get("DeckSummaries"), obj.get("DecksInternal")
        if isinstance(s, list) and isinstance(d, dict):
            return s, d  # Rest des Blocks (Inventar usw.) wird verworfen
    return None


def lesen():
    """-> (DeckSummaries, DecksInternal) aus Player.log, sonst Player-prev.log; Fehler("kein_block")."""
    for p in _logs():
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                b = _block(f.read())
        except OSError:
            continue
        if b:
            return b
    raise Fehler("kein_block")


# ---------- Kartendatenbank ----------
_db: dict = {}


def karten_db() -> dict:
    """{grpId: (name, set, nr, token)} der lokalen Arena-Installation; Fehler("keine_db")."""
    p = mtga_export.db_pfad()
    if not p:
        raise Fehler("keine_db")
    try:
        m = os.path.getmtime(p)
    except OSError:
        m = None
    if _db.get("k") != (p, m):
        try:
            _db["d"] = mtga_export.load_db(p)
        except (sqlite3.Error, OSError) as e:
            raise Fehler("keine_db") from e
        _db["k"] = (p, m)
    return _db["d"]


# ---------- Hilfen ----------
def _int(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, str) and x.isdigit() and len(x) <= 12:
        return int(x)
    return None


def _zone(z) -> dict:
    """[{cardId, quantity}] (auch alte flache Liste [id, n, id, n]) -> {grpId: n}."""
    out: dict = {}
    if not isinstance(z, list):
        return out
    if z and all(_int(x) is not None for x in z):
        paare = zip(z[::2], z[1::2], strict=False)
    else:
        paare = ((x.get("cardId"), x.get("quantity")) for x in z if isinstance(x, dict))
    for g, n in paare:
        g, n = _int(g), _int(n)
        if g is not None and n is not None and 0 < n <= 250:
            out[g] = out.get(g, 0) + n
    return out


def _datum(v):
    """LastPlayed/LastUpdated -> date oder None (ISO, M/T/JJJJ, .NET-Ticks, Unix-Sekunden oder -Millisekunden)."""
    n = None
    if isinstance(v, str):
        s = v.strip().strip('"').strip()  # Arena schreibt den Wert als JSON-Text mit Anfuehrungszeichen
        if m := re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
            j, mo, t = map(int, m.groups())
        elif m := re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s):
            mo, t, j = map(int, m.groups())
        elif s.isdecimal() and len(s) <= 19:  # laenger: kein Zeitstempel; int() waere bei sehr langen Zahlen ein Fehler
            n = int(s)
        else:
            return None
        if n is None:
            try:
                return datetime.date(j, mo, t)
            except ValueError:
                return None
    elif isinstance(v, float) and not math.isfinite(v):  # JSON Infinity / NaN: kein Datum
        return None
    elif isinstance(v, int | float) and not isinstance(v, bool):
        n = int(v)
    if n is None:
        return None
    try:
        if n > 10**16:  # .NET-Ticks (100 ns seit 0001-01-01)
            return (datetime.datetime(1, 1, 1) + datetime.timedelta(microseconds=n // 10)).date()
        if n > 10**11:
            return datetime.datetime.fromtimestamp(n / 1000, datetime.UTC).date()
        if n > 10**8:
            return datetime.datetime.fromtimestamp(n, datetime.UTC).date()
    except (ValueError, OverflowError, OSError):
        return None
    return None


def _format(v) -> str:
    """Arena-Format; die sechs App-Formate in ihrer Schreibweise, sonst der Arena-Name (nur A-Z, 0-9).
    "Traditional<Format>" ist dasselbe Format als Best-of-3 und zaehlt als <Format>."""
    s = re.sub(r"[^A-Za-z0-9]", "", str(v or ""))[:30]
    # Arena-"Brawl" ist Standard-Brawl (60 Karten), unser Brawl ist Arena-"HistoricBrawl" (100 Karten)
    if s.casefold() in ("brawl", "traditionalbrawl"):
        return "StandardBrawl"
    if s.casefold() == "historicbrawl":
        return "Brawl"
    for kandidat in (s, s[len("traditional") :] if s.casefold().startswith("traditional") else None):
        f = next((f for f in FORMATE if kandidat and f.casefold() == kandidat.casefold()), None)
        if f:
            return f
    return s or "Arena"


def _text(v, laenge: int) -> str:
    """Eine Zeile Text ohne Steuerzeichen."""
    s = "".join(c if c.isprintable() else " " for c in str(v or ""))
    return " ".join(s.split())[:laenge]


def _deckname(v) -> str:
    s = str(v or "")
    if s.startswith("?=?Loc/"):  # Arena-Startdecks tragen einen Lokalisierungsschluessel als Namen
        s = s.rsplit("/", 1)[-1]
    return _text(s, 80) or "Deck"


def _kartenname(k) -> str:
    return _text(k[0], 150) if isinstance(k, tuple | list) and k and k[0] else ""


def _id(name: str, vergeben: set, belegt=frozenset(), vorhanden=frozenset()) -> str:
    """<Slug> ohne Format (1.2.0), nur Zeichen aus ergebnisse.DECK_RE, hoechstens 60.
    Kollision im selben Import (vergeben) oder mit einem vorhandenen Deck anderen Formats (belegt): -2, -3 ..."""
    basis = (papierdecks.deck_id(name) or "Deck")[:ID_MAX].rstrip("-_") or "Deck"
    # bis 1.22.1 wurde "Pokémon" zu "Pok-mon": liegt so ein Deck schon da, bleibt es dabei (Ergebnisse, Notizen)
    frueher = re.sub(r"[^A-Za-z0-9_-]+", "-", name.translate(decknamen.UML)).strip("-_")[:ID_MAX].rstrip("-_")
    if frueher.casefold() in vorhanden:
        basis = frueher
    did, n = basis, 1
    while did.casefold() in vergeben or did.casefold() in belegt or not ergebnisse.DECK_RE.fullmatch(did):
        n += 1  # Windows: Gross/klein gleich
        suf = f"-{n}"
        did = basis[: ID_MAX - len(suf)].rstrip("-_") + suf
    vergeben.add(did.casefold())
    return did


def _format_datei(p) -> str:
    """Format aus der Kopfzeile "# Format: X" einer Deckdatei; fehlt oder unlesbar = ""."""
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            for zeile in f:
                if m := re.match(r"\s*#\s*Format:\s*(\S+)", zeile):
                    return m.group(1)
                if zeile.strip() and not zeile.lstrip().startswith("#"):
                    return ""
    except OSError:
        pass
    return ""


def _schluessel(did: str) -> str:
    return hashlib.sha256(did.encode("utf-8")).hexdigest()[:12]


def _ordner():
    return ergebnisse._ordner("arena")  # Tests lenken ergebnisse.HERE um


def _alte() -> list:
    """Bisherige Arena-Decks: decks\\*.txt, keine Unterordner, kein Papier."""
    o = _ordner()
    if not o.is_dir():
        return []
    return sorted(p for p in o.glob("*.txt") if p.is_file() and ergebnisse.DECK_RE.fullmatch(p.stem))


def alte_anzahl() -> int:
    return len(_alte())


# ---------- Liste ----------
def _decks(heute=None, ohne_alte: bool = False) -> list:
    """Interne Liste (mit Zonen); Fehler zuerst, bevor irgendetwas veraendert wird."""
    summaries, inhalte = lesen()
    db = karten_db()
    heute = heute or datetime.date.today()
    out, gesehen = [], set()
    for s in summaries:
        if not isinstance(s, dict):
            continue
        did = s.get("DeckIdInternal")
        inhalt = inhalte.get(did) if isinstance(did, str) else None
        if not isinstance(inhalt, dict):
            continue
        key = _schluessel(did)
        if key in gesehen:
            continue
        gesehen.add(key)
        attr = {a.get("name"): a.get("value") for a in (s.get("Attributes") or []) if isinstance(a, dict)}
        fmt = _format(attr.get("Format"))
        daten = [x for x in (_datum(attr.get("LastPlayed")), _datum(attr.get("LastUpdated"))) if x]
        zuletzt = max(daten) if daten else None
        zonen = {z: _zone(inhalt.get(z)) for z in ZONEN}
        ids = set().union(*zonen.values())
        karten = sum(zonen["MainDeck"].values())
        unterstuetzt = fmt in FORMATE
        frisch = zuletzt is not None and (heute - zuletzt).days <= TAGE
        out.append(
            {
                "key": key,
                "name": _deckname(s.get("Name")),
                "format": fmt,
                "zuletzt": zuletzt.isoformat() if zuletzt else "",
                "karten": karten,
                "side": sum(zonen["Sideboard"].values()),
                "unbekannt": sum(1 for g in ids if not _kartenname(db.get(g))),
                "unterstuetzt": unterstuetzt,
                "fremd": decknamen.ist_fremd(_deckname(s.get("Name"))),  # Rohname "?=?Loc/.../Player_X"
                "vorausgewaehlt": unterstuetzt and frisch and karten >= MIN_KARTEN,
                "_zonen": zonen,
                "_tag": zuletzt.toordinal() if zuletzt else 0,
            }
        )
    out.sort(key=lambda d: (not d["vorausgewaehlt"], -d["_tag"], d["name"].casefold()))
    vergeben: set = set()
    o = _ordner()
    # gleicher Name, anderes Format: eigenes Deck (-2); alte Decks gehen vorher in den Papierkorb: nichts belegt
    formate = {} if ohne_alte else {p.stem.casefold(): _format_datei(p) for p in _alte()}
    for d in out:
        belegt = {k for k, f in formate.items() if f.casefold() != d["format"].casefold()}
        d["vorschlag_id"] = _id(d["name"], vergeben, belegt, formate.keys() - belegt)
        d["existiert"] = (o / f"{d['vorschlag_id']}.txt").exists()
    return out


def _oeffentlich(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def liste(heute=None) -> list:
    """Je Deck: key, name, format, zuletzt, karten, side, unbekannt, unterstuetzt, vorausgewaehlt, vorschlag_id, existiert."""
    decks = _decks(heute)
    log.info(
        "arena decks gefunden=%d vorausgewaehlt=%d existiert=%d",
        len(decks),
        sum(d["vorausgewaehlt"] for d in decks),
        sum(d["existiert"] for d in decks),
    )
    return [_oeffentlich(d) for d in decks]


# ---------- Deckdatei ----------
def _benannt(zone: dict, db: dict) -> list:
    """{grpId: n} -> [[n, name, set, nr]] in Arena-Reihenfolge; Karten ohne Namen fallen weg."""
    out = []
    for g, n in zone.items():
        k = db.get(g)
        name = _kartenname(k)
        if name:
            out.append([n, name, str(k[1] or "").upper(), _text(k[2], 12)])
    return out


def _zeile(n: int, name: str, s: str, nr: str) -> str:
    return f"{n} {name} ({s}) {nr}" if SET_RE.fullmatch(s) and nr and " " not in nr else f"{n} {name}"


def deck_text(d: dict, db: dict, datum: str) -> str | None:
    """Deckdatei wie die bestehenden (deckbau.parse liest sie): Kopf, Commander/Companion, Deck, Sideboard.
    Der Begleiter steht in Arena auch im Sideboard: dort einmal abgezogen, sonst zaehlt er doppelt."""
    z = d["_zonen"]
    main = _benannt(z["MainDeck"], db)
    if not main:
        return None
    cmd, comp = _benannt(z["CommandZone"], db), _benannt(z["Companions"], db)
    if d["format"] == "Brawl":  # kein Begleiter, Kommandeur nicht doppelt
        comp = []
        weg = {name for _, name, _, _ in cmd}
        main = [[n - 1 if name in weg else n, name, s, nr] for n, name, s, nr in main if n - 1 > 0 or name not in weg]
    abzug: dict = {}
    for n, name, _, _ in comp:
        abzug[name] = abzug.get(name, 0) + n
    side = []
    for n, name, s, nr in _benannt(z["Sideboard"], db):
        weg = min(n, abzug.get(name, 0))
        abzug[name] = abzug.get(name, 0) - weg
        if n - weg > 0:
            side.append([n - weg, name, s, nr])
    zeilen = [f"# Format: {d['format']}", f"# Aus Arena geholt am {datum}"]
    if cmd:
        zeilen += ["Commander", *(_zeile(*k) for k in cmd), ""]
    if comp:
        zeilen += ["Companion", *(_zeile(*k) for k in comp), ""]
    zeilen += ["Deck", *(_zeile(*k) for k in main)]
    if side and d["format"] != "Brawl":  # Brawl: kein Sideboard (verfaelschte die Kommandozone)
        zeilen += ["", "Sideboard", *(_zeile(*k) for k in side)]
    return "\n".join(zeilen) + "\n"


def importieren(keys, alte_in_papierkorb: bool = False, heute=None) -> dict:
    """Gewaehlte Decks schreiben. Mit alte_in_papierkorb vorher alle bisherigen Arena-Decks in den Papierkorb
    (deckloeschen, nie loeschen). Ohne: vorhandene Datei gleicher ID bleibt, das Deck wird uebersprungen.
    -> {ok, geholt:[{id,name,unbekannt}], uebersprungen:[{name,grund}], verschoben, unbekannt}"""
    decks = _decks(heute, ohne_alte=alte_in_papierkorb)  # Fehler (kein Block, keine DB) bevor etwas verschoben wird
    db = karten_db()
    wahl = set(keys)
    gewaehlt = [d for d in decks if d["key"] in wahl]
    fehlt = len(wahl - {d["key"] for d in decks})
    verschoben = 0
    if alte_in_papierkorb:
        for p in _alte():
            verschoben += bool(deckloeschen.loeschen("arena", p.stem).get("ok"))
    o = _ordner()
    o.mkdir(parents=True, exist_ok=True)
    datum = (heute or datetime.date.today()).isoformat()
    geholt, ueber = [], []
    for d in gewaehlt:
        ziel = o / f"{d['vorschlag_id']}.txt"
        if ziel.exists():
            ueber.append({"name": d["name"], "grund": _grund("existiert")})
            continue
        text = deck_text(d, db, datum)
        if text is None:
            ueber.append({"name": d["name"], "grund": _grund("leer")})
            continue
        atomar.schreiben(ziel, text)
        geholt.append({"id": d["vorschlag_id"], "name": d["name"], "unbekannt": d["unbekannt"]})
    ueber += [{"name": "", "grund": _grund("fehlt")} for _ in range(fehlt)]
    unbekannt = sum(g["unbekannt"] for g in geholt)
    log.info(
        "arena decks import gewaehlt=%d geholt=%d uebersprungen=%d verschoben=%d unbekannt=%d",
        len(wahl),
        len(geholt),
        len(ueber),
        verschoben,
        unbekannt,
    )
    return {"ok": True, "geholt": geholt, "uebersprungen": ueber, "verschoben": verschoben, "unbekannt": unbekannt}
