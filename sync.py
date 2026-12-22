"""sync 1.0.1: Sammlung und Matches je PC holen, Kartenlisten, Decks und Seite bauen, Sammlungsliste fuer /api/sammlung.
DE: Aus app.py und sammlungsliste.py ausgelagert. run, auf_go, HERE, PY und FORMATE holt das Modul zur Laufzeit ueber
    das app-Modul (bind), damit Tests app.run, app.auf_go und app.HERE weiter ersetzen koennen.
    Kaputte JSON-Datei -> DatenKaputt (nur der Dateiname, nie Inhalt); die Liste wird dann nicht zwischengespeichert.
EN: Fetches collection and matches per PC and rebuilds card lists, decks and page. Runtime names come from app.
Aufruf / usage: import app; ok, teile = app.bauen("go")   (app.py bindet dieses Modul und reicht die Namen weiter)
"""

import json
import logging
import os

import matches
import pcs

VERSION = "1.0.1"
log = logging.getLogger("app")
A = None  # app-Modul, von app.py per bind() gesetzt
SSH_OPT = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]  # nie an einer Abfrage haengen
SAMMLUNG = ("json", "txt", "csv")
FORMATE_KURZ = "SAEHTB"  # Buchstabe je Format in der Reihenfolge von app.FORMATE
_samml = {"key": None, "data": None}


def bind(app) -> None:
    global A
    A = app


def auf_go() -> bool:
    """True, wenn die App selbst auf go laeuft (Rechnername go): dann kein ssh/scp.
    1.10.0: ein vorhandenes GO_DIR zaehlt nicht mehr, sonst hielte sich jeder PC mit dem Ordner fuer go."""
    return os.environ.get("COMPUTERNAME", "").lower() == "go"


def pc_wahl(quelle: str) -> tuple:
    """quelle -> (pc-Eintrag oder None, lokal?). "neo" = dieser PC; go nutzt app.auf_go() (Tests ersetzen es)."""
    if quelle == "neo":
        return None, True
    pc = pcs.finden(quelle)
    if pc is None:
        return None, False
    return pc, A.auf_go() if pc["name"] == "go" else pcs.ist_lokal(pc)


def _ssh_befehl(pc: dict, skript: str) -> str:
    return f"cd /d {pc['ordner']} && {pc['python']} -I {skript}"  # Werte von pcs geprueft, ohne Leerzeichen


def _sammlung_gueltig(p: str) -> bool:
    """Gelieferte mtga_collection.json: Objekt mit Liste "cards" aus Eintraegen mit name (Text) und count (ganze Zahl)."""
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and isinstance(d.get("cards"), list) and all(
        isinstance(c, dict) and isinstance(c.get("name"), str) and type(c.get("count")) is int for c in d["cards"]
    )


def sammlung(quelle: str) -> tuple:
    """Sammlung vom PC quelle holen; jeder PC liest mit seiner eigenen Arena-Installation. Neuester Sync gewinnt."""
    pc, lokal = pc_wahl(quelle)
    if lokal:  # Arena-Log und Kartendatenbank liegen auf diesem PC
        rc, out = A.run(A.PY + ["mtga_export.py"], 300)
        if rc == 0:
            pcs.vermerken(A.HERE, os.environ.get("COMPUTERNAME", "").lower() or "lokal")
        return rc == 0, out
    if pc is None:
        return False, "Unbekannter PC. In pcs.json eintragen. / Unknown PC. Add it to pcs.json."
    host, scp_ordner = pc["host"], pc["ordner"].replace("\\", "/")
    rc, out = A.run(["scp", "-q", *SSH_OPT, *A.fern_dateien(), f"{host}:{scp_ordner}/"], 120)
    if rc:
        return False, f"Kopieren nach {pc['name']} fehlgeschlagen / Copying to {pc['name']} failed:\n" + out
    rc, out = A.run(["ssh", *SSH_OPT, host, _ssh_befehl(pc, "mtga_export.py")], 300)
    if rc:
        return False, out
    src = [f"{host}:{scp_ordner}/out/mtga_collection.{e}" for e in SAMMLUNG]
    tmp = os.path.join(A.HERE, "out", "von-" + pc["name"])  # erst ganz holen, dann ersetzen: kein halber Satz
    os.makedirs(tmp, exist_ok=True)
    rc2, out2 = A.run(["scp", "-q", *SSH_OPT, *src, tmp], 120)
    if rc2 == 0:
        if not _sammlung_gueltig(os.path.join(tmp, "mtga_collection.json")):
            return False, (
                f"Sammlung von {pc['name']} unlesbar oder falsches Format, alte Sammlung bleibt. / "
                f"Collection from {pc['name']} unreadable or wrong format, old collection kept."
            )
        fehler = pcs.ersetzen(
            os.path.join(A.HERE, "out"), [os.path.join(tmp, f"mtga_collection.{e}") for e in SAMMLUNG]
        )
        if fehler:
            return False, fehler
        pcs.anker_zurueck(A.HERE, tmp, A.run, SSH_OPT, scp_ordner, host)
        pcs.vermerken(A.HERE, pc["name"])
    return rc2 == 0, out + ("\n" + out2 if out2 else "")


def _hinweis(de: str, en: str) -> tuple:
    return "Matches", True, {"de": de, "en": en}


def _m_fehler(typ: str) -> tuple:
    return _hinweis(f"Hinweis: Matches einlesen fehlgeschlagen ({typ}).", f"Note: reading matches failed ({typ}).")


def _roh_holen(quelle: str, pc: dict | None, lokal: bool) -> str | tuple | None:
    """Pfad der Rohdatei (go lokal oder anderer PC per ssh/scp), None = Log dieses PCs lesen, tuple = Hinweis."""
    roh = os.path.join(A.HERE, "out", "matches_roh.json")
    if quelle == "go" and lokal:  # lokal auf go: Rohdatei selbst erzeugen, kein ssh/scp
        rc, _ = A.run(A.PY + ["matches.py", "--roh"], 300)
        if rc or not os.path.exists(roh):
            return _hinweis(
                "Hinweis: Matches lokal auf go einlesen fehlgeschlagen.", "Note: reading matches locally on go failed."
            )
        return roh
    if pc is None or lokal:
        return None
    rc, _ = A.run(["ssh", *SSH_OPT, pc["host"], _ssh_befehl(pc, "matches.py --roh")], 300)
    scp_ordner = pc["ordner"].replace("\\", "/")
    rc2, _ = A.run(["scp", "-q", *SSH_OPT, f"{pc['host']}:{scp_ordner}/out/matches_roh.json", roh], 120)
    if rc or rc2:
        return _hinweis(
            f"Hinweis: Matches von {pc['name']} holen fehlgeschlagen.",
            f"Note: fetching matches from {pc['name']} failed.",
        )
    return roh


def matches_holen(quelle: str) -> tuple:
    """Matches aus der Player.log (lokal oder je PC per Rohdatei) einlesen; doppelte faellt matches per Match-Hash raus.
    Geloggt werden nur Anzahlen/Fehlertyp."""
    pc, lokal = pc_wahl(quelle)
    try:
        roh = _roh_holen(quelle, pc, lokal)
        if isinstance(roh, tuple):
            return roh
        r = matches.einlesen_lokal() if roh is None else matches.einlesen_datei(roh)
    except Exception as e:  # nie den Neubau kippen; kein Text der Ausnahme (koennte Logdaten enthalten)
        log.error("matches einlesen %s", type(e).__name__)
        return _m_fehler(type(e).__name__)
    if r.get("fehler"):  # matches.py faengt selbst ab und meldet nur den Fehlertyp
        return _m_fehler(r["fehler"])
    log.info("matches neu=%s zugeordnet=%s offen=%s", r.get("neu"), r.get("zugeordnet"), r.get("offen"))
    neu, zu, offen, remis = r.get("neu"), r.get("zugeordnet"), r.get("offen"), r.get("remis", 0)
    return _hinweis(
        f"{neu} neu, {zu} zugeordnet, {offen} offen, {remis} Remis",
        f"{neu} new, {zu} assigned, {offen} open, {remis} draws",
    )


def bauen(quelle: str, nur_seite: bool = False) -> tuple:
    """Sammlung (falls quelle), Wildcards und Matches holen, dann Kartenlisten, Decks und Seite bauen -> (ok, teile)."""
    teile, geholt = [], False
    if quelle:
        teile.append(("Sammlung", *sammlung(quelle)))
        geholt = teile[-1][1]
        if geholt:
            teile.append(wildcards_aus_sammlung())
    if not nur_seite:
        rc, out = A.run(A.PY + ["kartendb.py", *A.FORMATE])
        teile.append(("Kartenlisten", rc == 0, out))
    if geholt:  # erst nach den Kartenlisten: Gegnerfarben und -decks kommen aus ihnen
        teile.append(matches_holen(quelle))
    if not nur_seite:
        teile.append(_decks_pruefen())
    rc, out = A.run(A.PY + ["seite_bauen.py"])
    teile.append(("Seite", rc == 0, out))
    return all(t[1] for t in teile), teile


def _decks_pruefen() -> tuple:
    """deckbau.py je Deck: 1 = Regelfehler, 2 = Daten fehlen (nur Hinweis, das Deck kann in Ordnung sein), 3 = Budget."""
    decks = sorted(f[:-4] for f in os.listdir(os.path.join(A.HERE, "decks")) if f.endswith(".txt"))
    rc = {d: A.run(A.PY + ["deckbau.py", d])[0] for d in decks}
    kaputt = ", ".join(d for d in decks if rc[d] not in (0, 2, 3))
    ohne = sum(1 for d in decks if rc[d] == 2)
    de, en = f"{len(decks)} Decks geprüft", f"{len(decks)} decks checked"
    if ohne:
        de += f", {ohne} davon unvollständig: Wildcards, Sammlung oder Kartenliste fehlt"
        en += f", {ohne} of them incompletely: wildcards, collection or card list missing"
    if kaputt:
        de, en = f"{de}, Fehler: {kaputt}", f"{en}, errors: {kaputt}"
    return "Decks", not kaputt, {"de": de, "en": en}


class DatenKaputt(Exception):
    """Eine JSON-Datei ist nicht lesbar; .name = Dateiname (nie Inhalt)."""

    def __init__(self, name):
        super().__init__(name)
        self.name = name


def json_lesen(name: str, leer):
    """Datei unter app.HERE. Fehlt sie: leer. Kaputt: DatenKaputt, damit nirgends ein leeres Ergebnis haengen bleibt."""
    p = os.path.join(A.HERE, name)
    if not os.path.exists(p):
        return leer
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except ValueError as e:
        log.warning("json kaputt: %s", name)
        raise DatenKaputt(name) from e


def wildcards_aus_sammlung() -> tuple:
    """Wildcards, die mtga_export.py aus dem Arena-Log mitgeliefert hat (neo oder go)."""
    try:
        w = json_lesen(os.path.join("out", "mtga_collection.json"), {}).get("wildcards")
    except DatenKaputt:
        kaputt = {
            "de": "Sammlungsdatei beschädigt, bitte neu auslesen.",
            "en": "Collection file damaged, please read it again.",
        }
        return "Wildcards", False, kaputt
    if not w:
        hand = {
            "de": "Nicht im Arena-Log gefunden, bitte von Hand eintragen.",
            "en": "Not found in the Arena log, please enter them by hand.",
        }
        return "Wildcards", True, hand
    fehler = A.wildcards_speichern(w)
    ok = {"de": "Aus dem Arena-Log übernommen: " + A.wc_text(w), "en": "Taken from the Arena log: " + A.wc_text(w)}
    return "Wildcards", not fehler, fehler or ok


def sammlung_liste() -> str:
    """Eigene Karten mit Daten aus den Kartenlisten als JSON-Text; zwischengespeichert, bis sich eine Datei aendert."""
    formate = A.FORMATE
    pfade = [os.path.join(A.HERE, "out", "mtga_collection.json"), os.path.join(A.HERE, "rotation.json")]
    pfade += [os.path.join(A.HERE, "out", f"karten_{f}.json") for f in formate]
    key = tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in pfade)
    if key == _samml["key"]:
        return _samml["data"]
    own = {}
    for c in json_lesen(os.path.join("out", "mtga_collection.json"), {"cards": []})["cards"]:
        own[c["name"]] = own.get(c["name"], 0) + c["count"]
    rot = {s.upper() for s in json_lesen("rotation.json", {"sets": []})["sets"]}
    info, modi = {}, {c: "" for c in own}
    for buchstabe, f in zip(FORMATE_KURZ, formate, strict=True):
        kdb = json_lesen(os.path.join("out", f"karten_{f}.json"), {"karten": {}})["karten"]
        for c in own:
            k = kdb.get(c)
            if k:
                modi[c] += buchstabe
                info.setdefault(c, k)
                if f == "Standard":
                    info[c] = {**k, "rot": bool(k.get("sets")) and {s.upper() for s in k["sets"]} <= rot}
    liste = []
    for c, n in sorted(own.items()):
        k = info.get(c, {})
        liste.append(
            {
                "name": c,
                "n": n,
                "r": k.get("seltenheit", "?"),
                "f": k.get("farbe", ""),
                "t": k.get("typ", ""),
                "k": k.get("kosten", ""),
                "x": k.get("text", ""),
                "m": modi[c],
                "rot": bool(k.get("rot")),
            }
        )
    _samml.update(key=key, data=json.dumps(liste, ensure_ascii=False))
    return _samml["data"]
