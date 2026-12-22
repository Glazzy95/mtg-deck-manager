"""ergebnisse 1.3.1: Match-Ergebnisse je Deck (ergebnisse.json, Papier: ergebnisse_papier.json) mit EINEM Lock; Siegquote je Gegner.
DE: Format {deck_id: [[datum, "S"|"N"(, {"g","q","m","sp","gt","ev"})], ...]}; das 3. Element ist optional.
    Papier-Eintraege tragen zusaetzlich sp (Spielstand), gt (Gegner frei) und ev (Event frei): streng geprueft, nie geloggt.
EN: One lock guards every read/write of both result files (hand entries and the log import).
"""

import json
import re
import threading
import time
from pathlib import Path

import atomar
import meta

VERSION = "1.3.2"
HERE = Path(__file__).resolve().parent
DATEI = HERE / "ergebnisse.json"
PAPIER = HERE / "ergebnisse_papier.json"
OFFEN = HERE / "ergebnisse_offen.json"  # {"offen":[...],"gesehen":[m...]}, siehe matches.py
LOCK = threading.Lock()
DECK_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}")
SP_RE = re.compile(r"\d{1,2}-\d{1,2}")
FREI_RE = re.compile(r"[\w ,.'&/+()#-]+")  # kein @, keine Steuerzeichen
ZIFFERN_RE = re.compile(r"\d(?:[ ./+,_'&()#-]*\d){4,}")  # >=5 Ziffern, auch ueber Trenner hinweg (Telefonnummern)
FREI_MAX = 40


def _ordner(modus: str) -> Path | None:
    d = HERE / "decks"  # Tests lenken HERE/DATEI/PAPIER um
    return d if modus == "arena" else d / "papier" if modus == "papier" else None


def deck_ok(did: object, modus: str = "arena") -> bool:
    """Gueltige deck_id UND Deckdatei im Ordner des Modus vorhanden (kein Pfad moeglich)."""
    o = _ordner(modus)
    return o is not None and isinstance(did, str) and bool(DECK_RE.fullmatch(did)) and (o / f"{did}.txt").is_file()


def frei_ok(wert: object) -> bool:
    """Freitext fuer gt/ev: <=40 Zeichen, nur Woerter und einfache Zeichen, kein @, keine Ziffernfolge >=5."""
    return (
        isinstance(wert, str)
        and 0 < len(wert) <= FREI_MAX
        and bool(FREI_RE.fullmatch(wert))
        and not ZIFFERN_RE.search(wert)
    )


def _datei(modus: str) -> Path:
    return PAPIER if modus == "papier" else DATEI


def lesen_roh(modus: str = "arena") -> dict:
    """Ohne Lock; nur innerhalb von LOCK verwenden."""
    p = _datei(modus)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def schreiben_roh(daten: dict, modus: str = "arena") -> None:
    atomar.schreiben(_datei(modus), json.dumps(daten, ensure_ascii=False, indent=1))


def offen_lesen_roh() -> dict:
    """Ohne Lock; nur innerhalb von LOCK. Kaputte Datei: ValueError (Aufrufer melden, nie ueberschreiben)."""
    d = json.loads(OFFEN.read_text(encoding="utf-8")) if OFFEN.exists() else {}
    if not isinstance(d, dict):  # gueltiges JSON ohne Objekt (z. B. [] oder null): wie kaputt, nie leer ueberschreiben
        raise ValueError("ergebnisse_offen.json ist kein JSON-Objekt")
    return d


def offen_schreiben_roh(daten: dict) -> None:
    atomar.schreiben(OFFEN, json.dumps(daten, ensure_ascii=False, indent=1))


def lesen(modus: str = "arena") -> dict:
    with LOCK:
        return lesen_roh(modus)


def _papier_felder(daten: dict) -> dict | None:
    """sp/gt/ev aus der Anfrage; None bei ungueltigem Wert (leer/fehlend = weglassen)."""
    out = {}
    sp = daten.get("sp")
    if sp not in (None, ""):
        if not isinstance(sp, str) or not SP_RE.fullmatch(sp):
            return None
        out["sp"] = sp
    for k in ("gt", "ev"):
        v = daten.get(k)
        if v in (None, ""):
            continue
        if not frei_ok(v):
            return None
        out[k] = v
    return out


def match_eintragen(daten: dict) -> list | None:
    """Wie match_aendern, aber nur die Bilanz (Liste) oder None."""
    r = match_aendern(daten)
    return None if r is None else r[0]


def match_aendern(daten: dict) -> tuple[list, bool] | None:
    """(Bilanz, geloescht) oder None bei ungueltiger Anfrage. geloescht ist nur bei erg "weg" True, wenn ein Handeintrag wich.
    Ergebnis S/N anhaengen (optional mit Gegner-Archetyp) oder 'weg' = letztes loeschen. modus aus daten (Standard arena).
    Mit idx + datum trifft 'weg' genau diesen Handeintrag; 'aendern' (idx, datum, neu = S/N, optional ziel = anderes Deck)
    aendert ihn. Passt das Datum nicht zum Index (Liste hat sich verschoben) oder ist es ein Log-Eintrag: None."""
    did, erg, gegner = daten.get("deck"), daten.get("erg"), daten.get("gegner")
    modus = daten.get("modus", "arena")
    if modus not in ("arena", "papier") or not deck_ok(did, modus) or erg not in ("S", "N", "weg", "aendern"):
        return None
    if gegner is not None and gegner not in {a["id"] for a in meta.archetypen()}:
        return None
    gezielt = erg == "aendern" or (erg == "weg" and "idx" in daten)
    ziel = daten.get("ziel") or did
    if erg == "aendern" and (daten.get("neu") not in ("S", "N") or not deck_ok(ziel, modus)):
        return None
    extra = {}
    if modus == "papier" and erg not in ("weg", "aendern"):
        extra = _papier_felder(daten)
        if extra is None:
            return None
    geloescht = False
    with LOCK:
        alle = lesen_roh(modus)
        liste = alle.setdefault(did, [])
        if gezielt:
            i, datum = daten.get("idx"), daten.get("datum")
            x = liste[i] if type(i) is int and 0 <= i < len(liste) else None
            # alt (bisheriges S/N) schuetzt vor Verwechslung bei mehreren Spielen am selben Tag
            if (
                x is None
                or x[0] != datum
                or ("alt" in daten and x[1] != daten["alt"])
                or (len(x) > 2 and x[2].get("q") == "log")
            ):
                return None  # kein Schreiben: Schluessel passt nicht mehr
            if erg == "aendern":
                x[1] = daten["neu"]
            if erg == "weg" or ziel != did:
                liste.pop(i)
            if erg == "aendern" and ziel != did:
                ziell = alle.setdefault(ziel, [])
                # chronologisch einsortieren (Datum ISO, daher String-Vergleich)
                ziell.insert(next((k for k in range(len(ziell), 0, -1) if ziell[k - 1][0] <= x[0]), 0), x)
            geloescht = erg == "weg"
        elif erg == "weg":
            # nur Handeintraege loeschen: Log-Eintraege (q=="log") bleiben
            i = next(
                (k for k in range(len(liste) - 1, -1, -1) if not (len(liste[k]) > 2 and liste[k][2].get("q") == "log")),
                None,
            )
            if i is not None:
                liste.pop(i)
                geloescht = True
        else:
            eintrag = [time.strftime("%Y-%m-%d"), erg]
            if gegner or extra:
                eintrag.append({**({"g": gegner} if gegner else {}), "q": "hand", **extra})
            liste.append(eintrag)
        schreiben_roh(alle, modus)
        return liste, geloescht


def siegquote(did: str, modus: str = "arena") -> dict:
    """{"deck","gesamt":[s,n],"je_gegner":[{"g","name","s","n","quote"}]}; n = Spiele (S+N). Freitext-Gegner als "t:<text>"."""
    namen = {a["id"]: a["name"] for a in meta.archetypen()}
    zaehl: dict[str, list[int]] = {}
    gesamt = [0, 0]
    for x in lesen(modus).get(did, []):
        s = 1 if x[1] == "S" else 0
        gesamt[0] += s
        gesamt[1] += 1
        info = x[2] if len(x) > 2 and isinstance(x[2], dict) else {}
        g = info.get("g") or (f"t:{info['gt']}" if info.get("gt") else None)
        if g:
            z = zaehl.setdefault(g, [0, 0])
            z[0] += s
            z[1] += 1
    je = [
        {
            "g": g,
            "name": namen.get(g, g.removeprefix("t:")),
            "s": s,
            "n": n,
            "quote": round(s / n, 3),
        }
        for g, (s, n) in sorted(zaehl.items(), key=lambda kv: -kv[1][1])
    ]
    return {"deck": did, "gesamt": gesamt, "je_gegner": je}


def selbsttest() -> None:
    """Validierung ohne Dateien."""
    assert frei_ok("Friday Night Magic") and frei_ok("Team A+B (2)")  # noqa: S101
    for boese in (
        "a@b.de",
        "x" * 41,
        "12345",
        "0151 234 5678",
        "+49 151 2345 678",
        "1-2-3-4-5",
        "Tel 0123456789",
        "",
        "a\nb",
        "x;y",
        "<b>",
        None,
        5,
    ):
        assert not frei_ok(boese), boese  # noqa: S101
    assert frei_ok("x" * 40) and frei_ok("Top 1234")  # noqa: S101
    assert _papier_felder({"sp": "2-1", "gt": "Rot", "ev": "FNM"}) == {  # noqa: S101
        "sp": "2-1",
        "gt": "Rot",
        "ev": "FNM",
    }
    for boese in (
        {"sp": "2:1"},
        {"sp": "123-1"},
        {"sp": 5},
        {"ev": "a@b"},
        {"gt": "x" * 41},
        {"ev": "12345"},
    ):
        assert _papier_felder(boese) is None, boese  # noqa: S101
    assert not deck_ok("x", "xyz") and not deck_ok("../app", "papier")  # noqa: S101
    assert match_eintragen({"deck": "Nicht-Da", "erg": "S", "modus": "xyz"}) is None  # noqa: S101
