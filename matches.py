"""matches 1.2.3:Matches aus der Arena-Player.log -> Siegquote je Deck und Gegner-Archetyp.
DE: Whitelist-Parser (raw_decode). Aus reservedPlayers nur systemSeatId/teamId, nie Namen oder userId.
    matchId nur als sha256[:16]. Logausgaben nur Anzahlen. Aufruf auf go: py64/python.exe -I matches.py --roh
EN: Whitelist parser; no player names, no userId, no raw log lines anywhere (in code, logs or JSON).
"""

import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # go startet mit -I: Skriptordner fehlt im Pfad
import logpos  # noqa: E402
import mtga_export  # noqa: E402  (Kartendatenbank der lokalen Installation)
import papierregeln  # noqa: E402

VERSION = "1.2.3"
HERE = Path(__file__).resolve().parent
LOGDIR = Path(os.environ.get("USERPROFILE", "")) / "AppData" / "LocalLow" / "Wizards Of The Coast" / "MTGA"
log = logging.getLogger("matches")
M_RE = re.compile(r"[0-9a-f]{16}")
EV_RE = re.compile(r"[A-Za-z0-9_]{1,60}")
SP_RE = re.compile(r"\d{1,2}-\d{1,2}")
LIMITED = ("draft", "sealed", "cube", "jump")
FARBEN = "WUBRG"
GESEHEN_MAX = 2000
AUTO, VORSCHLAG = 0.85, 0.6
_cache: dict = {"key": None, "data": None}


# ---------- Parser ----------


def _int(x) -> int | None:
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _neu() -> dict:
    return {"ev": "", "sf": "", "seats": {}, "seat": None, "deck": None, "obj": set(), "res": None, "zeit": ""}


def _raum(ctx: dict, info: dict) -> None:
    """Whitelist aus gameRoomInfo: Format, Sitz->Team, Ergebnisliste. Sonst nichts."""
    cfg = info.get("gameRoomConfig") or {}
    ev = cfg.get("eventId")
    res = cfg.get("reservedPlayers") or []
    if not ev and res and isinstance(res[0], dict):
        ev = res[0].get("eventId")
    if isinstance(ev, str) and EV_RE.fullmatch(ev):
        ctx["ev"] = ev
    sf = cfg.get("superFormat")
    if isinstance(sf, str):
        ctx["sf"] = sf
    for p in res:
        if isinstance(p, dict) and _int(p.get("systemSeatId")) is not None and _int(p.get("teamId")) is not None:
            ctx["seats"][p["systemSeatId"]] = p["teamId"]
    fin = info.get("finalMatchResult")
    if isinstance(fin, dict) and isinstance(fin.get("resultList"), list):
        ctx["res"] = [
            {"scope": r.get("scope"), "result": r.get("result"), "team": _int(r.get("winningTeamId"))}
            for r in fin["resultList"]
            if isinstance(r, dict)
        ]


def _gre(ctx: dict, ev: dict) -> None:
    for msg in ev.get("greToClientMessages") or []:
        if not isinstance(msg, dict):
            continue
        if msg.get("type") == "GREMessageType_ConnectResp":
            ids = msg.get("systemSeatIds") or []
            if ctx["seat"] is None and ids and _int(ids[0]) is not None:
                ctx["seat"] = ids[0]
            karten = ((msg.get("connectResp") or {}).get("deckMessage") or {}).get("deckCards")
            if ctx["deck"] is None and isinstance(karten, list):  # Bo3: Deck aus Spiel 1
                ctx["deck"] = [g for g in karten if _int(g) is not None]
        for o in (msg.get("gameStateMessage") or {}).get("gameObjects") or []:
            if (
                isinstance(o, dict)
                and o.get("visibility") == "Visibility_Public"
                and o.get("type") == "GameObjectType_Card"
                and _int(o.get("grpId")) is not None
                and _int(o.get("ownerSeatId")) is not None
            ):
                ctx["obj"].add((o["ownerSeatId"], o["grpId"]))


def _fertig(mid: str, ctx: dict, namen: dict) -> dict | None:
    """Aus dem gesammelten Kontext ein Match bauen; None = ignorieren (Limited, unvollstaendig)."""
    if ctx["sf"]:
        if ctx["sf"] != "SuperFormat_Constructed":
            return None
    elif any(w in ctx["ev"].lower() for w in LIMITED):
        return None
    res, team = ctx["res"], ctx["seats"].get(ctx["seat"])
    mres = next((r for r in res or [] if r["scope"] == "MatchScope_Match"), None)
    if mres is None or team is None:
        return None
    spiele = [r for r in res if r["scope"] == "MatchScope_Game"]
    if mres["team"] is None or "Draw" in str(mres["result"]):
        erg = "R"
    else:
        erg = "S" if mres["team"] == team else "N"
    w = sum(1 for r in spiele if r["team"] == team)
    n = sum(1 for r in spiele if r["team"] is not None and r["team"] != team)
    eigen: dict[str, int] = {}
    for g in ctx["deck"] or []:
        if g in namen:
            eigen[namen[g]] = eigen.get(namen[g], 0) + 1
    gegner = sorted({namen[g] for o, g in ctx["obj"] if o != ctx["seat"] and g in namen})
    return {
        "m": hashlib.sha256(mid.encode("utf-8")).hexdigest()[:16],
        "zeit": ctx["zeit"],
        "ev": ctx["ev"],
        "bo": 3 if len(spiele) > 1 or "traditional" in ctx["ev"].lower() else 1,
        "erg": erg,
        "sp": f"{w}-{n}",
        "eigen": eigen,
        "g_karten": gegner,
        "g_farben": _farben_von(gegner),
    }


def parse_text(text: str, namen: dict) -> list:
    """Alle abgeschlossenen Constructed-Matches eines Logtexts (aeltestes zuerst)."""
    ms: dict[str, dict] = {}
    akt = None
    for zeit, obj in logpos.objekte(text):
        if not isinstance(obj, dict):
            continue
        info = (obj.get("matchGameRoomStateChangedEvent") or {}).get("gameRoomInfo")
        if isinstance(info, dict):
            mid = (info.get("gameRoomConfig") or {}).get("matchId")
            if isinstance(mid, str) and mid:
                ctx = ms.setdefault(mid, _neu())
                _raum(ctx, info)
                st = str(info.get("stateType"))
                akt = None if st.endswith("MatchCompleted") else mid
                if st.endswith("MatchCompleted") or not ctx["zeit"]:
                    ctx["zeit"] = zeit
        elif akt in ms and isinstance(obj.get("greToClientEvent"), dict):
            _gre(ms[akt], obj["greToClientEvent"])
    fertig = [x for x in (_fertig(mid, c, namen) for mid, c in ms.items()) if x]
    return sorted(fertig, key=lambda x: x["zeit"])


# ---------- Karten, Farben, Archetypen ----------


def _grp_namen() -> dict:
    """{grpId: englischer Kartenname} aus der Arena-Kartendatenbank (nur lesen); {} wenn nicht da."""
    db = mtga_export.db_pfad()
    if not db:
        return {}
    dbs = [db]
    key = (db, os.path.getmtime(db))
    if _cache.get("db_key") == key:
        return _cache["db"]
    con = sqlite3.connect("file:" + dbs[-1].replace("\\", "/") + "?mode=ro", uri=True)
    try:
        loc = dict(con.execute("select LocId,Loc from Localizations_enUS order by Formatted desc"))
        namen = {g: loc.get(t, "") for g, t in con.execute("select GrpId,TitleId from Cards")}
    finally:
        con.close()
    _cache.update(db_key=key, db=namen)
    return namen


def _farbtab() -> dict:
    dateien = sorted((HERE / "out").glob("karten_*.json"))
    key = tuple((str(p), p.stat().st_mtime) for p in dateien)
    if _cache.get("tab_key") == key:
        return _cache["tab"]
    tab: dict[str, str] = {}
    for p in dateien:
        try:
            for n, v in json.loads(p.read_text(encoding="utf-8")).get("karten", {}).items():
                tab.setdefault(n, v.get("farbe", ""))
        except (OSError, ValueError):
            continue
    _cache.update(tab_key=key, tab=tab)
    return tab


def _farben_von(namen: list, tab: dict | None = None) -> str:
    """Die (bis zu) zwei haeufigsten Farben der Nicht-Land-Karten, WUBRG-Reihenfolge."""
    tab = _farbtab() if tab is None else tab
    zaehl = {c: 0 for c in FARBEN}
    for n in namen:
        for c in tab.get(n, ""):
            if c in zaehl:
                zaehl[c] += 1
    top = sorted((c for c in FARBEN if zaehl[c]), key=lambda c: -zaehl[c])[:2]
    return "".join(c for c in FARBEN if c in top)


def _liste(pfad: Path) -> dict:
    import deckbau

    return deckbau.parse(str(pfad))[1]


def _decks() -> dict:
    return {p.stem: _liste(p) for p in sorted((HERE / "decks").glob("*.txt"))}


def _meta_karten() -> dict:
    return {p.stem: set(_liste(p)) for p in sorted((HERE / "decks" / "meta").glob("*.txt"))}


def _deck_wahl(eigen: dict, decks: dict) -> tuple[str | None, float]:
    """Beste Ueberlappung SUMME min(n)/max(60, Groesse des gespielten Decks) gegen decks\\*.txt."""
    nenner = max(60, sum(eigen.values()))  # Brawl hat 100 Karten, 60er-Decks bleiben bei 60
    best, score = None, 0.0
    for did, main in decks.items():
        s = sum(min(n, eigen.get(k, 0)) for k, n in main.items()) / nenner
        if s > score:
            best, score = did, s
    return best, round(score, 3)


def _gegner(karten: list, farben: str, metas: dict) -> str:
    """Archetyp-Id: >=3 Treffer und >=0,6 Anteil der Nicht-Basics in einer Meta-Liste, sonst farben:XY oder ?."""
    nb = {k for k in karten if not papierregeln.ist_basic(k)}
    best, bkey = None, (0.0, 0)
    for aid, liste in metas.items():
        treffer = len(nb & liste)
        key = (treffer / len(nb) if nb else 0.0, treffer)
        if treffer >= 3 and key[0] >= VORSCHLAG and key > bkey:
            best, bkey = aid, key
    if best:
        return best
    # shortcut: nur Zwei-Farben-Paare existieren als Id; mono und farblos bleiben "?", bei Bedarf Ids erweitern
    return f"farben:{farben}" if len(farben) == 2 else "?"


# ---------- Einlesen und Zuordnen ----------


def _log_pfade() -> list:
    return [p for p in (LOGDIR / "Player-prev.log", LOGDIR / "Player.log") if p.is_file()]


def _datei(p: Path, sig: tuple, alt: dict | None, namen: dict) -> dict:
    """Matches einer Logdatei; nur bei Matchende im neuen Teil (oder neuer/rotierter Datei) wird voll geparst."""
    kenn = logpos.kennung(p)
    gleich = logpos.gleiche_datei(alt, kenn, sig[1])
    hat, pos = logpos.neuer_teil(p, alt["pos"] if gleich else 0)
    if alt is not None and not hat:  # nur Position/Zeit merken; rotiert = Alt-Matches der Datei weg
        return {"sig": sig, "pos": pos, "kenn": kenn, "m": alt["m"] if gleich else []}
    data = p.read_bytes()
    ms = parse_text(data.decode("utf-8", errors="replace"), namen)
    return {"sig": sig, "pos": data.rfind(b"\n") + 1, "kenn": kenn, "m": ms}


def lesen() -> list:
    """Alle erkannten Matches: [{"m","zeit","ev","bo","erg","sp","eigen","g_karten","g_farben"}]."""
    pfade = _log_pfade()
    key = tuple((str(p), p.stat().st_mtime, p.stat().st_size) for p in pfade)
    if key == _cache["key"] and _cache["data"] is not None:
        return _cache["data"]
    namen, alle = _grp_namen(), {}
    pro = _cache.setdefault("pro", {})  # je Datei: Zeit+Groesse, Position, Kennung, Matches
    for p, k in zip(pfade, key, strict=True):
        alt = pro.get(k[0])
        if alt is None or alt["sig"] != k[1:]:
            pro[k[0]] = _datei(p, k[1:], alt, namen)
        for x in pro[k[0]]["m"]:
            alle[x["m"]] = x
    daten = sorted(alle.values(), key=lambda x: x["zeit"])
    _cache.update(key=key, data=daten)
    return daten


def _eintrag(datum: str, erg: str, g: str, m: str, sp: str, ev: str) -> list:
    extra = {"g": g, "q": "log", "m": m}
    if SP_RE.fullmatch(sp):
        extra["sp"] = sp
    if EV_RE.fullmatch(ev):
        extra["ev"] = ev
    return [datum, erg, extra]


def _zugeordnet(alle: dict) -> set:
    """Match-Ids (m), die schon als Log-Eintrag in einem Deck stehen."""
    return {x[2]["m"] for v in alle.values() for x in v if len(x) > 2 and isinstance(x[2], dict) and "m" in x[2]}


def _offen_ohne_zugeordnete(daten: dict, alle: dict) -> list:
    """Offene Matches ohne die, die schon in einem Deck stehen (Absturz zwischen den zwei Schreibvorgaengen)."""
    schon = _zugeordnet(alle)
    return [x for x in daten.get("offen", []) if x.get("m") not in schon]


def _verarbeiten(liste: list) -> dict:
    import ergebnisse

    neu = zugeordnet = remis = 0
    with ergebnisse.LOCK:
        decks, metas = _decks(), _meta_karten()  # im Lock: Umbenennen kann Deckdateien gerade verschieben
        off = ergebnisse.offen_lesen_roh()
        alle = ergebnisse.lesen_roh()
        off["offen"] = _offen_ohne_zugeordnete(off, alle)
        gesehen = list(off.get("gesehen", []))
        bekannt = set(gesehen) | _zugeordnet(alle)
        for x in liste:
            if x["m"] in bekannt:
                continue
            bekannt.add(x["m"])
            gesehen.append(x["m"])
            if x["erg"] == "R":  # Remis zaehlen, nicht speichern
                remis += 1
                continue
            neu += 1
            did, score = _deck_wahl(x["eigen"], decks)
            g = _gegner(x["g_karten"], x["g_farben"], metas)
            datum = x["zeit"][:10] or time.strftime("%Y-%m-%d")
            if did and score >= AUTO:
                alle.setdefault(did, []).append(_eintrag(datum, x["erg"], g, x["m"], x["sp"], x["ev"]))
                zugeordnet += 1
            else:
                off.setdefault("offen", []).append(
                    {
                        "m": x["m"],
                        "datum": datum,
                        "erg": x["erg"],
                        "sp": x["sp"],
                        "ev": x["ev"],
                        "deck_vorschlag": did if did and score >= VORSCHLAG else None,
                        "aehnlich": score,
                        "g_vorschlag": g,
                        "g_karten": x["g_karten"][:40],
                        "g_farben": x["g_farben"],
                    }
                )
        off["offen"] = off.setdefault("offen", [])[-200:]
        off["gesehen"] = gesehen[-GESEHEN_MAX:]
        if neu or remis:
            ergebnisse.schreiben_roh(alle)
            ergebnisse.offen_schreiben_roh(off)
        n_offen = len(off["offen"])
    log.info("matches erkannt=%d neu=%d zugeordnet=%d remis=%d offen=%d", len(liste), neu, zugeordnet, remis, n_offen)
    return {"neu": neu, "zugeordnet": zugeordnet, "offen": n_offen, "remis": remis}


def _fehler(e: Exception) -> dict:
    log.error("matches einlesen %s", type(e).__name__)  # nie den Text der Ausnahme (koennte Logdaten enthalten)
    return {"neu": 0, "zugeordnet": 0, "offen": 0, "fehler": type(e).__name__}


def einlesen_lokal() -> dict:
    """Player.log (+ Player-prev.log) auf diesem Rechner einlesen -> {"neu","zugeordnet","offen"}."""
    try:
        return _verarbeiten(lesen())
    except Exception as e:  # noqa: BLE001 - app.bauen() darf nicht scheitern
        return _fehler(e)


def _roh_ok(x: object) -> bool:
    return (
        isinstance(x, dict)
        and isinstance(x.get("m"), str)
        and bool(M_RE.fullmatch(x["m"]))
        and x.get("erg") in ("S", "N", "R")
        and isinstance(x.get("eigen"), dict)
        and isinstance(x.get("g_karten"), list)
    )


ZEIT_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")


def _roh_eintrag(x: dict, bekannt: set) -> dict | None:
    """Eine Zeile der Rohdatei streng pruefen; None = verwerfen. Unbekannte Kartennamen fliegen raus."""
    zeit = x.get("zeit")
    if not isinstance(zeit, str) or not ZEIT_RE.fullmatch(zeit):
        return None
    ev, sp = x.get("ev", ""), x.get("sp", "")
    eigen = {
        k: v
        for k, v in x["eigen"].items()
        if isinstance(k, str) and k in bekannt and isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 60
    }
    g = [k for k in x["g_karten"][:200] if isinstance(k, str) and k in bekannt]
    return {
        "m": x["m"],
        "zeit": zeit,
        "ev": ev if isinstance(ev, str) and EV_RE.fullmatch(ev) else "",
        "bo": 3 if x.get("bo") == 3 else 1,
        "erg": x["erg"],
        "sp": sp if isinstance(sp, str) and SP_RE.fullmatch(sp) else "",
        "eigen": eigen,
        "g_karten": g,
        "g_farben": _farben_von(g),
    }


def einlesen_datei(pfad: str) -> dict:
    """out/matches_roh.json von go einlesen; gleiche Antwort wie einlesen_lokal. Die Rohdatei (enthaelt das Deck) wird danach geloescht."""
    try:
        p = Path(pfad)
        roh = json.loads(p.read_text(encoding="utf-8"))
        bekannt = set(_farbtab()) | set(_grp_namen().values())
        bekannt.discard("")
        liste = [e for x in roh if isinstance(roh, list) and _roh_ok(x) and (e := _roh_eintrag(x, bekannt))]
        r = _verarbeiten(liste)
        p.unlink(missing_ok=True)
        return r
    except Exception as e:  # noqa: BLE001
        return _fehler(e)


def offen() -> dict:
    """ergebnisse_offen.json -> {"offen": [...], "stand"}."""
    import ergebnisse

    with ergebnisse.LOCK:
        daten = ergebnisse.offen_lesen_roh()
        alle = ergebnisse.lesen_roh()
    p = ergebnisse.OFFEN
    stand = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime)) if p.exists() else None
    return {"offen": _offen_ohne_zugeordnete(daten, alle), "stand": stand}


def zuordnen(m: str, deck: str | None, gegner: str | None) -> bool:
    """Offenes Match einem Deck zuordnen (deck None = verwerfen); False wenn m unbekannt."""
    import ergebnisse
    import meta

    if deck is not None and not ergebnisse.deck_ok(deck):
        return False
    ids = {a["id"] for a in meta.archetypen()}
    with ergebnisse.LOCK:
        off = ergebnisse.offen_lesen_roh()
        e = next((x for x in off.get("offen", []) if x.get("m") == m), None)
        if e is None:
            return False
        off["offen"] = [x for x in off["offen"] if x is not e]
        if deck is not None:
            g = gegner if gegner in ids else e.get("g_vorschlag") or "?"
            alle = ergebnisse.lesen_roh()
            if m in _zugeordnet(alle):  # schon in einem Deck (Absturz davor): nicht noch einmal zaehlen
                return False
            alle.setdefault(deck, []).append(_eintrag(e["datum"], e["erg"], g, m, e.get("sp", ""), e.get("ev", "")))
            ergebnisse.schreiben_roh(alle)
        ergebnisse.offen_schreiben_roh(off)
    log.info("matches zugeordnet=%s", deck is not None)
    return True


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    (HERE / "logs").mkdir(exist_ok=True)
    fh = logging.FileHandler(HERE / "logs" / "matches.log", encoding="utf-8")
    logging.getLogger().addHandler(fh)
    try:
        if "--roh" in sys.argv:
            ziel = HERE / "out" / "matches_roh.json"
            ziel.parent.mkdir(exist_ok=True)
            daten = lesen()  # nur Kartennamen und gehashte Match-Ids, keine Spielernamen oder userId
            ziel.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")
            log.info("matches roh=%d", len(daten))
    finally:
        logging.getLogger().removeHandler(fh)
        fh.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
