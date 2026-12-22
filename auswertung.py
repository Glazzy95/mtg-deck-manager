"""Auswertung v1.1.0: Siegquote je Stufe, Strategie, Farbe und Monat aus ergebnisse.json (nur lesen) und ihre Route.
DE: Die Gruppen kommen aus dem Deck-Namen (decknamen.zerlegen). Alte IDs ohne Stufe oder Strategie landen in "?".
    GET /api/auswertung?modus=arena|papier. 1.1.0: Route aus routen_auswertung.py hier.
EN: Win rate by tier, strategy, colour name and month, read-only. Groups come from the deck id.
Keine Freitextfelder (gt, ev, g) werden gelesen oder ausgegeben; es zaehlen nur Datum und S/N. Nichts wird geloggt.
Aufruf / usage: python -I auswertung.py  (Selbsttest)  |  import auswertung; auswertung.auswerten("arena")
"""

import re

VERSION = "1.1.0"  # 1.1.0: Route aus routen_auswertung.py; 1.0.1: Stufen-Buchstabe aus der ID (Schema ohne Format)
DATUM = re.compile(r"(\d{4}-\d{2})-\d{2}")
OHNE = "?"
MODI = ("arena", "papier")


KEIN = {  # Anzeigename fuer die Gruppe "?" je Gruppierung (Frontend nutzt "name", sonst "k")
    "stufe": {"de": "ohne Stufe", "en": "no tier"},
    "strategie": {"de": "ohne Strategie", "en": "no strategy"},
    "farbe": {"de": "ohne Farbe", "en": "no colour"},
}


def _zeile(schluessel: str, s: int, n: int, gruppe: str = "") -> dict:
    z = {"k": schluessel, "s": s, "n": n, "quote": s / n if n else 0.0}  # Runden erst in der Anzeige
    if schluessel == OHNE and gruppe in KEIN:
        z["name"] = KEIN[gruppe]
    return z


def _sortiert(d: dict[str, list[int]], numerisch: bool = False, gruppe: str = "") -> list[dict]:
    """Nach Anzahl der Spiele absteigend, bei Gleichstand nach Schluessel (stabil und pruefbar)."""
    if numerisch:
        return [_zeile(k, *v, gruppe) for k, v in sorted(d.items())]
    return [_zeile(k, *v, gruppe) for k, v in sorted(d.items(), key=lambda kv: (-kv[1][1], kv[0]))]


def _zaehle(d: dict[str, list[int]], schluessel: str, sieg: int) -> None:
    z = d.setdefault(schluessel, [0, 0])
    z[0] += sieg
    z[1] += 1


def gruppieren(ergebnisse: dict, zerleger) -> dict:
    """ergebnisse: {deck_id: [[datum, "S"|"N", {...}], ...]}; zerleger(id) -> dict wie decknamen.zerlegen.
    Gibt Gesamtbilanz und die Gruppen stufe, strategie, farbe, monat zurueck. Eintraege ohne S/N fallen weg."""
    gesamt = [0, 0]
    stufe: dict[str, list[int]] = {}
    strat: dict[str, list[int]] = {}
    farbe: dict[str, list[int]] = {}
    monat: dict[str, list[int]] = {}
    for did, liste in ergebnisse.items():
        if not isinstance(liste, list):
            continue
        z = zerleger(did)
        if z.get("stufe"):
            kopf = z.get("stufe_art") or ("B" if z.get("format") == "Commander" else "P")  # ID ohne Format: Buchstabe
            st = f"{kopf}{z['stufe']}"
        else:
            st = OHNE
        sg = z.get("strategie") or OHNE
        fb = z.get("farbname") or OHNE
        for x in liste:
            if not isinstance(x, list) or len(x) < 2 or x[1] not in ("S", "N"):
                continue
            sieg = 1 if x[1] == "S" else 0
            gesamt[0] += sieg
            gesamt[1] += 1
            _zaehle(stufe, st, sieg)
            _zaehle(strat, sg, sieg)
            _zaehle(farbe, fb, sieg)
            m = DATUM.match(x[0]) if isinstance(x[0], str) else None
            if m:
                _zaehle(monat, m.group(1), sieg)
    return {
        "version": VERSION,
        "gesamt": gesamt,
        "stufe": _sortiert(stufe, numerisch=True, gruppe="stufe"),
        "strategie": _sortiert(strat, gruppe="strategie"),
        "farbe": _sortiert(farbe, gruppe="farbe"),
        "monat": _sortiert(monat, numerisch=True),
    }


def auswerten(modus: str = "arena") -> dict:
    """Liest ergebnisse.json (Arena) bzw. ergebnisse_papier.json und gruppiert. Schreibt nichts."""
    import decknamen  # noqa: PLC0415 - erst bei Bedarf, haelt den Import leicht
    import ergebnisse  # noqa: PLC0415

    return gruppieren(ergebnisse.lesen(modus), decknamen.zerlegen)


def g_auswertung(q):
    modus = q.get("modus", "arena")
    if modus not in MODI:
        return 400, {"fehler": {"de": "Modus ungültig.", "en": "Invalid mode."}}
    return 200, auswerten(modus)


GET = {"/api/auswertung": g_auswertung}
POST: dict = {}


def selbsttest() -> None:
    def z(did):
        return {"stufe": 3, "strategie": "Tempo", "farbname": "Izzet", "format": "Standard"} if did == "a" else {}

    r = gruppieren(
        {"a": [["2026-12-01", "S"], ["2026-12-02", "N"], ["x", "S"]], "b": [["2027-01-05", "S"]], "c": []}, z
    )
    assert r["gesamt"] == [3, 4]  # noqa: S101
    assert {x["k"] for x in r["stufe"]} == {"P3", OHNE}  # noqa: S101
    assert g_auswertung({"modus": "x"})[0] == 400  # noqa: S101


if __name__ == "__main__":
    selbsttest()
    print("auswertung ok", VERSION)
