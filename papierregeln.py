"""papierregeln 1.0.2: Regelpruefung der Papier-Formate Standard, Pioneer, Modern, Commander.
DE: pruefen(fmt, main, side, karten) -> (fehler [{de,en}], info {kommandeur, ident}); karten = papierdb.lesen()["karten"].
    Unbekannte Karten (ohne Daten) gelten nicht als Fehler; die Aufrufer melden sie als Hinweis.
EN: Rule check for the four paper formats; unknown cards are no error, callers report them as a hint.
"""

VERSION = "1.0.2"
FORMATE = ("Standard", "Pioneer", "Modern", "Commander")
BASIC = {"Forest", "Island", "Mountain", "Plains", "Swamp", "Wastes"}
MAX_MELDUNGEN = 20
FARBREIHE = "WUBRG"


def ist_basic(name: str) -> bool:
    return name in BASIC or (name.startswith("Snow-Covered ") and name[13:] in BASIC)


def grenze(fmt: str, name: str, karte: dict | None) -> int:
    """Hoechstzahl Kopien einer Karte im Format (999 = beliebig)."""
    if ist_basic(name):
        return 999
    mx = (karte or {}).get("max")
    if mx == "x":
        return 999
    if fmt == "Commander":  # Singleton; nur echte Ausnahmen (ueber 4) gelten
        return mx if isinstance(mx, int) and mx > 4 else 1
    return mx if isinstance(mx, int) and mx > 0 else 4


def _m(de: str, en: str) -> dict:
    return {"de": de, "en": en}


def _ident(karten: dict, namen) -> str:
    s = {f for n in namen for f in karten.get(n, {}).get("ident", "")}
    return "".join(f for f in FARBREIHE if f in s)


def _vorn(name: str) -> str:
    return name.split(" // ")[0]


def _partner_ok(na: str, a: dict, nb: str, b: dict) -> bool:
    """Gueltiges Paar: Partner/Partner, Friends forever, Background, Doctor + Companion, 'Partner with' nur gegenseitig."""
    pa, pb = a.get("partner"), b.get("partner")
    if (pa, pb) in {
        ("partner", "partner"),
        ("freunde", "freunde"),
        ("wahl_bg", "background"),
        ("background", "wahl_bg"),
        ("doctor", "timelord"),
        ("timelord", "doctor"),
    }:
        return True
    if isinstance(pa, str) and pa.startswith("gruppe:") and pa == pb:
        return True
    return (
        isinstance(pa, str)
        and isinstance(pb, str)
        and pa.startswith("mit:")
        and pb.startswith("mit:")
        and pa[4:] == _vorn(nb)
        and pb[4:] == _vorn(na)
    )


def _kmd_pruefen(side: dict, karten: dict, fehler: list) -> None:
    namen = sorted(side)
    if not 1 <= sum(side.values()) <= 2 or any(n > 1 for n in side.values()):
        fehler.append(_m("Kommandozone: 1 bis 2 verschiedene Karten.", "Command zone: 1 to 2 different cards."))
        return
    for n in namen:
        k = karten.get(n)
        if k and "kmd" in k and not (k.get("kmd") or k.get("partner") == "background"):  # Background: nur im Paar
            fehler.append(_m(f"{n} kann nicht Commander sein.", f"{n} cannot be your commander."))
    ks = [karten.get(n) for n in namen]
    if len(ks) == 1 and (ks[0] or {}).get("partner") == "background":
        fehler.append(
            _m(f"{namen[0]} geht nur mit Choose a Background.", f"{namen[0]} needs a Choose a Background partner.")
        )
    if len(ks) == 2 and all(ks) and all("kmd" in k for k in ks) and not _partner_ok(namen[0], ks[0], namen[1], ks[1]):
        fehler.append(
            _m(
                f"{namen[0]} und {namen[1]} passen nicht als Paar (Partner, Partner with, Background, Doctor oder Friends forever).",
                f"{namen[0]} and {namen[1]} are not a valid pair (Partner, Partner with, Background, Doctor or Friends forever).",
            )
        )


def pruefen(fmt: str, main: dict, side: dict, karten: dict) -> tuple[list, dict]:
    """-> (fehler [{"de","en"}], info {"kommandeur": [name], "ident": "WUBRG-Buchstaben"})."""
    fehler: list = []
    cmd = fmt == "Commander"
    info = {"kommandeur": sorted(side) if cmd else [], "ident": ""}
    if fmt not in FORMATE:
        return [_m(f"Format {fmt} unbekannt.", f"Unknown format {fmt}.")], info
    alle = {c: main.get(c, 0) + side.get(c, 0) for c in set(main) | set(side)}
    nm, ns = sum(main.values()), sum(side.values())
    kmd_bekannt = False
    if cmd:
        if nm + ns != 100:
            fehler.append(
                _m(
                    f"Deck hat {nm + ns} Karten, es müssen genau 100 sein (mit Commander).",
                    f"Deck has {nm + ns} cards, it must be exactly 100 (including commander).",
                )
            )
        _kmd_pruefen(side, karten, fehler)
        kmd_bekannt = bool(side) and all(c in karten for c in side)
        if kmd_bekannt:
            info["ident"] = _ident(karten, side)
    else:
        if nm < 60:
            fehler.append(_m(f"Main hat {nm} Karten, mindestens 60.", f"Main has {nm} cards, at least 60."))
        if ns > 15:
            fehler.append(_m(f"Sideboard hat {ns} Karten, höchstens 15.", f"Sideboard has {ns} cards, at most 15."))
    key = fmt.lower()
    gleich = lambda c: _vorn(c.removeprefix("A-"))  # noqa: E731 - "A-X", "X" und "X // Y" sind eine Karte
    zaehl: dict = {}
    for c, n in alle.items():
        zaehl[gleich(c)] = zaehl.get(gleich(c), 0) + n
    gemeldet = set()
    for c in sorted(alle):
        k, n = karten.get(c), zaehl[gleich(c)]
        if not k:  # unbekannt (ohne Daten): kein Fehler, auch nicht bei der Kopiezahl
            continue
        g = grenze(fmt, c, k)
        if n > g and gleich(c) not in gemeldet:
            gemeldet.add(gleich(c))
            de = f"{c}: {n} Kopien, höchstens {g}." if not cmd or g > 1 else f"{c}: nur 1 Kopie erlaubt (Singleton)."
            fehler.append(
                _m(de, f"{c}: {n} copies, at most {g}." if not cmd or g > 1 else f"{c}: only 1 copy (singleton).")
            )
        if k.get("papier") is False:
            fehler.append(_m(f"{c} gibt es nicht als Papierkarte.", f"{c} does not exist as a paper card."))
        elif (k.get("legal") or {}).get(key) is False:
            fehler.append(_m(f"{c} ist in {fmt} nicht legal.", f"{c} is not legal in {fmt}."))
        if cmd and kmd_bekannt:
            if not set(k.get("ident", "")) <= set(info["ident"]):
                fehler.append(
                    _m(f"{c} passt nicht zur Commander-Identität.", f"{c} is outside the commander's colour identity.")
                )
    if len(fehler) > MAX_MELDUNGEN:
        rest = len(fehler) - MAX_MELDUNGEN
        fehler = fehler[:MAX_MELDUNGEN] + [_m(f"… und {rest} weitere.", f"… and {rest} more.")]
    return fehler, info
