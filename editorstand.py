"""editorstand 1.0.1: Live-Uebersicht des Editor-Textes (Zahlen, Kurve, Besitz/Fehlt, Farben, Grenzen).
DE: stand(modus, fmt, text) -> {"main","side","anzahl","ziel","kurve":[8],"besitz","fehlt","fehlt_eur"?,"farben","farbname",
    "zeilen":{name:{"n","max","ueber"}},"unbekannt":[...]}. Parsen nur ueber deckbau.parse_lines (eine Quelle).
    "anzahl" = Karten fuer das Ziel (Commander: Hauptdeck + Kommandeur). Nur lesen, kein Netz, kein Log von Kartenlisten.
EN: Live summary of the editor text; parsing via deckbau only. Test: python -I _test\\test_editorstand.py
"""

import budget
import deckbau
import kartenpool
import papierdb
import papierregeln
import papiersammlung
import preise

VERSION = "1.0.1"
MAX_ZEICHEN = 200000  # Editor-Text: Schutz vor Riesen-Eingaben


def _info_arena(fmt: str):
    db = deckbau.kartendb(fmt)
    karten = (db or {}).get("karten") or {}

    def get(n: str):
        e = karten.get(n)
        if not e:
            return None
        ident = e.get("farbe") or ""
        if fmt == "Brawl":  # Identitaet aus kartendb 0.6.0, sonst genaehert
            ident = e["ident"] if "ident" in e else deckbau.ident_text(n, e)
        return {
            "typ": e.get("typ") or "",
            "farbe": e.get("farbe") or "",
            "ident": ident,
            "mw": budget.manawert(e.get("kosten")),
            "max": kartenpool.max_arena(n, e, fmt),
            "eur": None,
            "besitz": e.get("besitz", 0),
        }

    return get


def _info_papier(fmt: str):
    dbk, kand = papierdb.lesen()["karten"], preise.standard()["karten"]
    preis = preise.lesen()["karten"]
    sam = papiersammlung.vorn(papiersammlung.lesen()["karten"])

    def get(n: str):
        e = papierdb.karte(n, dbk) or kand.get(n) or kand.get(n.split(" // ")[0])
        if not e:
            return None
        mx = papierregeln.grenze(fmt, n, e)
        eur = (preis.get(n) or {}).get("eur", e.get("eur"))
        return {
            "typ": e.get("typ") or "",
            "farbe": e.get("farbe") or "",
            "ident": e.get("ident") or "",
            "mw": int(e.get("mw") or 0),
            "max": "x" if mx >= 999 else mx,
            "eur": eur,
            "besitz": papiersammlung.anzahl(sam, n),
        }

    return get


def stand(modus: str, fmt: str, text: str) -> dict:
    papier = modus == "papier"
    text = text if isinstance(text, str) else ""
    _, main, side, _ = deckbau.parse_lines(text[:MAX_ZEICHEN].splitlines(), fmt)
    get = (_info_papier if papier else _info_arena)(fmt)
    commander = fmt == "Brawl" or (papier and fmt == "Commander")  # 100 Karten, Singleton, side = Kommandozone
    kurve, besitz, fehlt, eur, zeilen, unbekannt, karten = (
        [0] * 8,
        0,
        0,
        0.0,
        {},
        [],
        {},
    )
    zahl = deckbau.kopien(main, side)  # "A-X", "X" und "X // Y" zusammen, wie die Deckpruefung
    for n in sorted(set(main) | set(side)):
        k = get(n)
        gesamt = main.get(n, 0) + side.get(n, 0)
        basic = papierregeln.ist_basic(n)
        if k is None and not basic:
            unbekannt.append(n)
        if k is not None:
            karten[n] = k
        mx = k["max"] if k else ("x" if basic else (1 if commander else 4))
        zeilen[n] = {"n": gesamt, "max": mx, "ueber": mx != "x" and zahl[deckbau.gleich(n)] > mx}
        if k and "Land" not in k["typ"] and main.get(n):
            kurve[min(k["mw"], 7)] += main[n]
        hab = gesamt if basic else min(gesamt, (k or {}).get("besitz", 0))
        besitz, fehlt = besitz + hab, fehlt + gesamt - hab
        if papier and k and k["eur"] is not None:
            eur += (gesamt - hab) * k["eur"]
    sm, ss = sum(main.values()), sum(side.values())
    try:
        import decknamen

        farben = decknamen.farben(fmt, main, side, karten)
        farbname = decknamen.farbname(farben)
    except ImportError:  # P1-A noch nicht da: Uebersicht ohne Farben
        farben = farbname = ""
    out = {
        "main": sm,
        "side": ss,
        "anzahl": sm + ss if commander else sm,
        "ziel": 100 if commander else 60,
        "kurve": kurve,
        "besitz": besitz,
        "fehlt": fehlt,
        "farben": farben,
        "farbname": farbname,
        "zeilen": zeilen,
        "unbekannt": unbekannt,
    }
    return out | ({"fehlt_eur": round(eur, 2)} if papier else {})
