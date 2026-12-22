"""sets 1.0.6: Sets und Packs (Fortschritt je Seltenheit, Erwartungswert je Pack).
DE: Arena-Kartendatenbank nur lesend (eigenes SQL, kein kartendb-Import), Sammlung aus out\\mtga_collection.json.
EN: Reads the Arena card DB read-only; EV per pack = expected new cards (all needed vs. needed by your decks).
Formel / formula (je Slot-Seltenheit mit Gewicht gew; slots: common 5, uncommon 2, rare 1 mit Mythic-Anteil):
  common/uncommon: ev_neu += gew*neu/n, ev_deck += gew*brauch/n   (n = Karten der Seltenheit)
  rare/mythic (Duplikatschutz, nie 4. Kopie): ev_neu += gew*(1 wenn neu>0 sonst 0),
                                              ev_deck += gew*(brauch/neu wenn neu>0 sonst 0)
  neu = Titel mit weniger als 4 Kopien, brauch = Titel, die ein Deck mehr verlangt als du besitzt.
"""

import json
import logging
import sqlite3
import sys
import time
from datetime import date
from pathlib import Path

VERSION = "1.0.6"  # 1.0.6: Arena-DB-Auszug in out\sets_db.json zwischengespeichert
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # -I laesst den Skriptordner weg
import deckbau  # noqa: E402
import mtga_export  # noqa: E402  (Kartendatenbank der lokalen Installation)
import preise  # noqa: E402

CACHE_TAGE = 30
RAR = {2: "common", 3: "uncommon", 4: "rare", 5: "mythic"}  # 1 = Grundland, raus
log = logging.getLogger("sets")


def lade_db(pfad: str) -> dict:
    """-> {set: {titel: seltenheit}}; ohne Rueckseiten, Rebalanced/A-, Digital-only, Token, Grundlaender."""
    con = sqlite3.connect("file:" + pfad.replace("\\", "/") + "?mode=ro", uri=True)
    try:
        loc = {
            i: t
            for i, _f, t in con.execute("select LocId,Formatted,Loc from Localizations_enUS order by Formatted desc")
        }
        q = (
            "select ExpansionCode,TitleId,Rarity from Cards where IsToken=0 and IsPrimaryCard=1 and IsRebalanced=0 "
            "and IsDigitalOnly=0 and Rarity between 2 and 5 order by GrpId"
        )
        out: dict = {}
        for code, tid, rar in con.execute(q):
            nm = loc.get(tid, "")
            if code and nm and not nm.startswith("A-"):
                out.setdefault(code.upper(), {}).setdefault(nm, RAR[rar])
        return out
    finally:
        con.close()


def lade_db_cache(pfad: str, cache: Path) -> dict:
    """lade_db mit Datei-Cache: die Arena-DB aendert sich nur mit Arena-Updates, lesen dauert unter Last 5-30 s.
    Schluessel = Pfad, Groesse, mtime; kaputter oder alter Cache wird neu gebaut."""
    st = Path(pfad).stat()
    key = [pfad, st.st_size, st.st_mtime]
    alt = preise._lesen_json(cache, {}) if cache.exists() else {}
    if isinstance(alt, dict) and alt.get("key") == key and isinstance(alt.get("db"), dict):
        return alt["db"]
    db = lade_db(pfad)
    try:
        preise._schreiben(cache, {"key": key, "db": db})
    except OSError as e:  # zwei Anfragen gleichzeitig oder Platte voll: Ergebnis gilt trotzdem, naechstes Mal neu
        log.warning("sets: Cache nicht geschrieben (%s)", type(e).__name__)
    return db


def sammlung() -> dict:
    """{name: kopien} aus out\\mtga_collection.json (wie deckbau.collection)."""
    p = HERE / "out" / "mtga_collection.json"
    if not p.exists():
        return {}
    by: dict = {}
    for c in json.loads(p.read_text(encoding="utf-8")).get("cards", []):
        by[c["name"]] = by.get(c["name"], 0) + c["count"]
    return by


def deck_bedarf(ordner: Path) -> dict:
    """{name: max. Kopien in einem Deck} aus decks\\*.txt (ohne Unterordner)."""
    need: dict = {}
    for f in sorted(ordner.glob("*.txt")):
        _, main, side, _ = deckbau.parse(str(f))
        for n in main.keys() | side.keys():
            need[n] = max(need.get(n, 0), main.get(n, 0) + side.get(n, 0))
    return need


def rechnen(db: dict, besitz: dict, bedarf: dict, regeln: dict, standard: set, namen: dict) -> list:
    """Je Set Fortschritt, EV_neu, EV_deck, Wildcards; sortiert nach EV (Deck, dann neu)."""
    cap = regeln["duplikatschutz"]["kopien"]
    sl = regeln["slots"]
    pm = regeln["mythic_rate"]
    wc = sum(regeln["wildcards_je_pack"].values())
    rows = []
    for code, titel in db.items():
        r, ev_neu, ev_deck = {}, 0.0, 0.0
        for rar in RAR.values():
            ts = [t for t, x in titel.items() if x == rar]
            if not ts:
                r[rar] = {"gesamt": 0, "komplett": 0, "fehlend": 0, "anteil": 0.0}
                continue
            komplett = sum(1 for t in ts if besitz.get(t, 0) >= cap)
            fehl = sum(cap - min(cap, besitz.get(t, 0)) for t in ts)
            neu = sum(1 for t in ts if besitz.get(t, 0) < cap)
            brauch = sum(1 for t in ts if besitz.get(t, 0) < bedarf.get(t, 0))
            r[rar] = {"gesamt": len(ts), "komplett": komplett, "fehlend": fehl, "anteil": komplett / len(ts)}
            # Wahrscheinlichkeit, dass ein Slot-Treffer dieser Seltenheit neu bzw. fuers Deck noetig ist
            gew = {
                "common": sl["common"],
                "uncommon": sl["uncommon"],
                "rare": sl["rare"] * (1 - pm),
                "mythic": sl["rare"] * pm,
            }[rar]
            if rar in ("rare", "mythic"):  # Duplikatschutz: Treffer ist immer ein fehlender Titel
                # brauch nur ueber neue Titel (besitz < cap), sonst waere brauch/neu > 1
                brauch_neu = sum(1 for t in ts if besitz.get(t, 0) < min(bedarf.get(t, 0), cap))
                ev_neu += gew * (1 if neu > 0 else 0)
                ev_deck += gew * (brauch_neu / neu if neu else 0)
            else:
                ev_neu += gew * neu / len(ts)
                ev_deck += gew * brauch / len(ts)
        rows.append(
            {
                "code": code,
                "name": namen.get(code, code),
                "standard": code in standard,
                "r": r,
                "ev_neu": round(ev_neu, 3),
                "ev_deck": round(ev_deck, 3),
                "wc": round(wc, 3),
            }
        )
    rows.sort(key=lambda x: (-x["ev_deck"], -x["ev_neu"], x["code"]))
    return rows


def setnamen(cache: Path, online: bool = True, codes=()) -> dict:
    """{CODE: Name} aus out\\sets_namen.json; neu von Scryfall /sets, wenn der Cache fehlt, aelter als 30 Tage ist
    oder ein Setcode fehlt (dann hoechstens einmal je Tag, sonst fragt jeder Aufruf fuer reine Arena-Sets)."""
    alt: dict = {}
    alter = None
    if cache.exists():
        alt = preise._lesen_json(cache, {})  # kaputter Cache gilt als leer
        alt = alt if isinstance(alt, dict) else {}
        alter = time.time() - cache.stat().st_mtime
        fehlt = any(c not in alt for c in codes) and alter > 86400
        if alt and alter <= CACHE_TAGE * 86400 and not fehlt:
            return alt
    if not online:
        return alt
    try:
        namen = {s["code"].upper(): s["name"] for s in preise._http("/sets")["data"]}
        preise._schreiben(cache, namen)
        log.info("sets: %d Setnamen gecacht", len(namen))
        return namen
    except Exception as e:  # Netz weg: alter Cache oder Codes statt Namen  # noqa: BLE001
        log.warning("sets: Scryfall /sets fehlgeschlagen (%s)", type(e).__name__)
        return alt


def standard_sets() -> set:
    p = HERE / "out" / "karten_Standard.json"
    if not p.exists():
        return set()
    return {s.upper() for v in json.loads(p.read_text(encoding="utf-8"))["karten"].values() for s in v.get("sets", [])}


def liste() -> dict:
    """{"stand","regeln":{"quelle","geprueft",...},"sets":[...],"bestes":code|None}."""
    regeln = json.loads((HERE / "pack_regeln.json").read_text(encoding="utf-8"))
    kopf = {
        "quelle": regeln["quelle"],
        "geprueft": regeln["geprueft"],
        "schaetzung": True,
        "mythic_rate": regeln["mythic_rate"],
        "wildcards_je_pack": regeln["wildcards_je_pack"],
    }
    pfade = [p for p in [mtga_export.db_pfad()] if p]
    if not pfade:
        log.warning("sets: Arena-Kartendatenbank nicht gefunden")
        return {"stand": None, "regeln": kopf, "sets": [], "bestes": None}
    db = lade_db_cache(pfade[-1], HERE / "out" / "sets_db.json")
    rows = rechnen(
        db,
        sammlung(),
        deck_bedarf(HERE / "decks"),
        regeln,
        standard_sets(),
        setnamen(HERE / "out" / "sets_namen.json", codes=list(db)),
    )
    log.info("sets: %d Sets berechnet", len(rows))
    best = next((x["code"] for x in rows if x["standard"] and x["ev_deck"] > 0), None)
    return {"stand": date.today().isoformat(), "regeln": kopf, "sets": rows, "bestes": best}


_cache: dict = {"key": None, "data": None}


def liste_cache() -> dict:
    """liste() zwischengespeichert, bis sich DB, Sammlung, Decks, Regeln oder Standard-Liste aendern (spart ~0,9 s)."""
    pfade = [*(p for p in [mtga_export.db_pfad()] if p), *map(str, HERE.glob("decks/*.txt"))]
    pfade += [str(HERE / "out" / n) for n in ("mtga_collection.json", "karten_Standard.json", "sets_namen.json")]
    pfade.append(str(HERE / "pack_regeln.json"))
    key = tuple((p, Path(p).stat().st_mtime if Path(p).exists() else 0) for p in sorted(pfade))
    if key != _cache["key"] or _cache["data"] is None:
        _cache.update(key=key, data=liste())
    return _cache["data"]
