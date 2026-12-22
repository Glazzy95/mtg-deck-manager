"""MTG Deck-Manager als Programm: eigenes Fenster (Edge --app) mit den Bereichen
Deckbuilding, Wildcards eintragen und Karten auslesen.
DE: Lokaler Dienst nur auf 127.0.0.1:47846. Endet, wenn das Fenster 5 Minuten lang kein Lebenszeichen schickt.
    Hier: Server, Start, Deck und Wildcards speichern, Selbsttest. Sync (Sammlung, Matches, Neubau) liegt in sync.py,
    die Routen in routen.py; beide bekommen dieses Modul per bind().
EN: Local service on 127.0.0.1:47846 only. Exits when the window sends no heartbeat for 5 minutes.
Start: pythonw app.py | --ohne-fenster (nur Server, offenes Fenster bleibt)
       | python -I app.py --version | --selbsttest
"""

import glob
import hashlib
import http.server
import json
import logging
import logging.handlers
import os
import re
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse

VERSION = "1.24.0"  # 1.24.0: Speicher-Scan in Bloecken, Offline-Sperrzeit fuer Deckbilder, Regelfehler und Meldungen DE+EN, gleiche Karte in zwei Schreibweisen einmal gezaehlt, Matches nach den Kartenlisten, Notizfeld bleibt offen. 1.23.0: Korrekturen von FredApps (GitHub-PRs 17 bis 24: Brawl-Zuordnung, Editor/Notizen, Scryfall-Abbruch, Log-Einlesen, Sync). 1.22.1: Fehler aus dem Audit (Datenverlust, Editor, Sammlung auslesen). 1.22.0: Deckbilder von Scryfall mit Kuenstlername. 1.21.0: Forge ohne eigene Skripte (Deckordner aus Forge-Profil oder APPDATA, Java 17+ aus JAVA_HOME/PATH). 1.20.0: Format Brawl (100 Karten, Kommandeur, Forge-.dck mit [Commander]). 1.19.0: Forge-Integration (Nach Forge als .dck, KI-Testspiele gegen Meta-Decks per forge sim). 1.18.0: Naechste beste Wildcard (Planen), Starthand-Simulation (1000 Haende), Papier-Einkaufsliste, Mehr-Menue am Handy, ruhige Preise, Farbband statt Standardbild. 1.17.0: Fable-Pruefung: Deck-Vergleich (null, gemischte Formate), Papier-Farben/Legalitaet bei fehlenden Daten, Matches einzeln aendern/loeschen, Handy-Kopf, Stale-Warnung, Fusszeile je Modus, tests.ps1 baut nicht mehr in spielweise.html. 1.16.0: Frontend schlank (Aktionsleiste, Unterreiter, Planen-Menue), Backend schlank (sync.py), Warteschlange 64. 1.15.0: Spielweise per Claude-Agent (Knopf). 1.14.0: Legal machen, Deck-IDs ohne Format. 1.13.1: Audit-Fixes (Explorer allowedTitleIds, leere Decks, Sync-Sperre, Papierkorb). 1.13.0: Decks anderer Spieler (Arena-Vorlagen) ein-/ausblenden. 1.12.0: Decks aus Arena holen. 1.11.0: Neues Deck in zwei Schritten, Deck loeschen mit Papierkorb. 1.10.0: Sync von mehreren PCs (pcs.json), Arena-Installation je PC per Registry/Steam. 1.9.3: Deck erzeugen, Frontend-Mix. 1.9.2: Mana-Rechner, Auswertung, Deck-Vergleich; Alchemy-Filter. 1.9.1: auf go holt die Quelle "go" die Sammlung lokal statt per ssh; Edge-Suche auch unter EdgeCore
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 47846
# Bilder/Konfiguration aus assets\ (assets.js); nur einfache Namen, keine "..", feste Dateitypen
ASSET = re.compile(r"/assets/(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_-]+\.(jpg|jpeg|png|webp|svg|js)", re.IGNORECASE)
TYPEN = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "svg": "image/svg+xml",
    "js": "text/javascript; charset=utf-8",
}
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
ORIGINS = {f"http://{h}" for h in HOSTS}
FORMATE = ["Standard", "Alchemy", "Explorer", "Historic", "Timeless", "Brawl"]
RAR = ("common", "uncommon", "rare", "mythic")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EDGE_CORE = r"C:\Program Files (x86)\Microsoft\EdgeCore"  # go: msedge.exe liegt nur in EdgeCore\<Version>\
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: keine Konsolen beim Ausfuehren der Schritte
IDLE = 300  # Sekunden ohne Lebenszeichen; Edge drosselt Timer verborgener Fenster auf ~1/min

os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
log = logging.getLogger("app")
log.setLevel(logging.INFO)
_h = logging.handlers.RotatingFileHandler(
    os.path.join(HERE, "logs", "app.log"), maxBytes=200_000, backupCount=2, encoding="utf-8"
)
_h.setFormatter(logging.Formatter(f"%(asctime)s v{VERSION} %(levelname)s %(message)s"))
logging.getLogger().addHandler(_h)  # Root: auch meta, rotplan, sets, verlauf, matches landen in app.log
logging.getLogger().setLevel(logging.INFO)
sys.excepthook = lambda t, v, tb: log.error("CRASH %s", "".join(traceback.format_exception(t, v, tb)))
threading.excepthook = lambda a: log.error(
    "CRASH thread %s", "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback))
)

state = {"ping": time.time(), "busy": False}
lock = threading.Lock()  # Neubau, Deck und Wildcards schreiben
sys.path.insert(0, HERE)  # -I laesst den Skriptordner weg
import atomar  # noqa: E402
import deckbau  # noqa: E402
import ergebnisse  # noqa: E402
import logpos  # noqa: E402
import papierdecks  # noqa: E402
import routen  # noqa: E402
import routen_deck  # noqa: E402
import sync  # noqa: E402
import verlauf  # noqa: E402

# Ueber app erreichbar wie vor dem Umbau (routen.A, Tests); sync holt run, auf_go und HERE zur Laufzeit von hier.
from sync import (  # noqa: E402, F401
    DatenKaputt,
    auf_go,
    bauen,
    json_lesen,
    matches_holen,
    sammlung,
    sammlung_liste,
    wildcards_aus_sammlung,
)

PY = [sys.executable.replace("pythonw.exe", "python.exe"), "-I"]


def run(cmd, timeout=600):
    """Ein Schritt; liefert (rc, Ausgabe). Ausgabe geht in die Oberflaeche, ins Log nur der Exit-Code."""
    try:
        p = subprocess.run(  # noqa: S603 - feste Argumente, keine Nutzereingabe
            cmd,
            cwd=HERE,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        log.info("schritt %s timeout", " ".join(cmd[:4]))
        return 124, f"Zeitlimit {timeout} s überschritten. / Time limit of {timeout} s exceeded."
    log.info("schritt %s rc=%s", " ".join(cmd[:4]), p.returncode)
    return p.returncode, (p.stdout + p.stderr).strip()


def edge_pfad():
    """msedge.exe: fester Pfad, sonst neueste Version unter EdgeCore; None, wenn nichts da ist."""
    if os.path.isfile(EDGE):
        return EDGE
    treffer = sorted(
        glob.glob(os.path.join(EDGE_CORE, "*", "msedge.exe")),
        key=lambda p: [int(x) for x in re.findall(r"\d+", p.split(os.sep)[-2])],
    )
    return treffer[-1] if treffer else None


def fern_dateien():
    """Dateien, die sync.sammlung auf einen anderen PC kopiert. Steht hier, weil _test\\test_matches.py die Liste
    aus app.py liest und damit den Import auf go probt."""
    return [
        os.path.join(HERE, f)
        for f in ("mtga_export.py", "memscan.py", "anchors.json", "matches.py", "logpos.py", "papierregeln.py")
        if os.path.exists(os.path.join(HERE, f))  # anchors.json ist optional
    ]


def wildcards_speichern(daten):
    """Prueft und schreibt wildcards.json; liefert Fehlertext oder None."""
    if not isinstance(daten, dict):
        return {"de": "Ungültige Daten.", "en": "Invalid data."}
    neu = {}
    for r in RAR:
        v = daten.get(r)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 9999:
            return {"de": f"{r}: ganze Zahl von 0 bis 9999 erwartet.", "en": f"{r}: whole number from 0 to 9999 expected."}
        neu[r] = v
    neu["stand"] = time.strftime("%Y-%m-%d")
    atomar.schreiben(os.path.join(HERE, "wildcards.json"), json.dumps(neu) + "\n")
    log.info("wildcards gespeichert")
    return None


def wc_text(w):
    return f"{w['common']} C, {w['uncommon']} U, {w['rare']} R, {w['mythic']} M"


def wildcards_aus_log():
    """Dieser PC: liest die vier Zahlen direkt aus dem lokalen Player.log."""
    import mtga_export

    p = os.path.join(mtga_export.ARENA_LOG_DIR, "Player.log")
    if not os.path.exists(p):
        return {"de": "Arena-Log auf diesem PC nicht gefunden.", "en": "Arena log not found on this PC."}, None
    with open(p, encoding="utf-8", errors="replace") as f:
        w = mtga_export.find_wildcards(f.read())
    if not w:
        return {
            "de": "Keine Wildcards im Arena-Log. Arena starten und einmal den Reiter Decks öffnen.",
            "en": "No wildcards in the Arena log. Start Arena and open the Decks tab once.",
        }, None
    return wildcards_speichern(w), w


deck_id = papierdecks.deck_id  # eine Regel fuer Arena und Papier


def deck_stand(daten, did):
    ordner = papierdecks.ORDNER if daten.get("modus") == "papier" else os.path.join(HERE, "decks")
    return papierdecks.stand(os.path.join(ordner, f"{did}.txt"))


def deck_speichern(daten):
    """Schreibt decks/<id>.txt (Papier: decks/papier/) aus dem Editor; liefert (ok, teile, id)."""
    if daten.get("modus") == "papier":
        ok, teile, did = papierdecks.speichern(daten)
        if not did:
            return ok, teile, did
        ok2, t2 = bauen("", nur_seite=True)
        return ok and ok2, teile + [list(x) for x in t2], did
    did = deck_id(daten.get("name", ""))
    fmt, roh = daten.get("format"), daten.get("text", "")
    if not did and papierdecks.name_schrift(daten.get("name")):
        return False, [["Deck", False, papierdecks.NAME_SCHRIFT]], None
    if not did or fmt not in FORMATE or not isinstance(roh, str) or not roh.strip():
        return False, [["Deck", False, papierdecks.UNVOLLSTAENDIG]], None
    if deckbau.menge_zu_gross(roh.splitlines()):
        return False, [["Deck", False, deckbau.MENGE_ZU_GROSS]], None
    if not deckbau.parse_lines(roh.splitlines())[1]:  # nur "Deck" ohne Karten machte jeden Sync rot
        return False, [["Deck", False, "Keine Karten im Deck. / No cards in the deck."]], None
    ziel = os.path.join(HERE, "decks", did + ".txt")
    if daten.get("stand") and daten["stand"] != papierdecks.stand(ziel):  # anderes Fenster war schneller
        return False, [["Deck", False, papierdecks.VERALTET]], None
    if os.path.exists(ziel) and daten.get("ueberschreiben") is not True:  # "Neu" mit vorhandenem Namen
        return False, [["Deck", False, papierdecks.gibt_es(did)]], None
    verlauf.sichern(did)  # alte Fassung merken, bevor sie ueberschrieben wird
    zeilen = [z for z in roh.splitlines() if not re.match(r"\s*#\s*Format:", z, re.I)]
    atomar.schreiben(ziel, f"# Format: {fmt}\n" + "\n".join(zeilen).strip() + "\n")
    log.info("deck gespeichert %s", did)
    rc, out = run(PY + ["deckbau.py", did])
    # 0 = ok, 3 = nur Wildcards reichen nicht (gespeichert, Seite zeigt Bedarf); 1/2 = Regelfehler/Daten fehlen
    fehler = [z.removeprefix("FEHLER: ").split("\t", 1) for z in out.splitlines() if z.startswith("FEHLER")]
    text = {"de": "\n".join(f[0] for f in fehler), "en": "\n".join(f[-1] for f in fehler)}  # deckbau._melden: "de<Tab>en"
    teile = [["Deck", rc in (0, 3), text if fehler else (out.splitlines()[-1] if out else did)]]
    ok, t2 = bauen("", nur_seite=True)
    return rc in (0, 3) and ok, teile + [list(t) for t in t2], did


routen.bind(sys.modules[__name__])
sync.bind(sys.modules[__name__])


class Srv(http.server.ThreadingHTTPServer):
    allow_reuse_address = False  # Windows: sonst bindet ein zweiter Start denselben Port
    # Standard 5: Die Seite laedt ~20 Skripte und APIs gleichzeitig; eine volle Warteschlange weist unter Windows ab,
    # der Browser wiederholt erst nach Sekunden (Seitenaufbau 24-30 s, ERR_CONNECTION_REFUSED in den Klicktests).
    request_queue_size = 64

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], ConnectionError | BrokenPipeError):  # Browser hat die Verbindung geschlossen
            return
        log.error("CRASH handler %s", traceback.format_exc())


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):  # kein Zugriffslog: Pfade koennen Decknamen enthalten
        return

    def _send(self, code, body, ctype="application/json; charset=utf-8", asset=False):
        b = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        if asset:  # ausgetauschte SVGs duerfen nie Skript ausfuehren
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _host_ok(self):
        # Schutz gegen DNS-Rebinding: nur eigener Host
        return self.headers.get("Host", "") in HOSTS

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, '{"fehler":"host"}')
        state["ping"] = time.time()
        pfad, _, qs = self.path.partition("?")
        if pfad in ("/", "/index.html"):
            p = os.path.join(HERE, "spielweise.html")
            if not os.path.exists(p):
                befehl = "python -I seite_bauen.py"
                text = f"Seite fehlt: im Projektordner '{befehl}' ausführen. / Page missing: run '{befehl}' in the project folder."
                return self._send(503, text, "text/plain; charset=utf-8")
            with open(p, "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        s = routen.statisch(pfad)  # /bild/<uuid>.jpg
        if s:
            return self._send(s[0], s[1], s[2], asset=s[3])
        m = ASSET.fullmatch(pfad)
        if m or routen.UI.fullmatch(pfad):  # /ui/<name>.js: nur Kleinbuchstaben, nur .js, nur aus ui/
            p = os.path.join(HERE, *pfad.lstrip("/").split("/"))
            if not os.path.isfile(p):
                return self._send(404, "fehlt", "text/plain; charset=utf-8")
            with open(p, "rb") as f:
                return self._send(200, f.read(), TYPEN[m.group(1).lower()] if m else TYPEN["js"], asset=True)
        q = {}
        for k, v in urllib.parse.parse_qsl(qs):
            q.setdefault(k, v)
        return self._route(routen.GET.get(pfad), q)

    def _route(self, fn, arg):
        if fn is None:
            return self._send(404, '{"fehler":"nicht gefunden"}')
        try:
            code, body = fn(arg)
        except Exception:
            log.error("CRASH route %s", traceback.format_exc())
            return self._send(500, '{"fehler":"intern"}')
        return self._send(code, body if isinstance(body, str) else json.dumps(body, ensure_ascii=False))

    def _body(self):
        """JSON-Koerper, hoechstens 64 KB; ungueltig oder zu gross -> {}."""
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 <= n <= 65536:
                return {}
            d = json.loads(self.rfile.read(n) or b"null")
        except (ValueError, RecursionError):
            return {}
        return d if isinstance(d, dict) else {}

    def do_POST(self):
        daten = self._body()  # auch vor einer Ablehnung lesen: sonst bricht Windows die Verbindung ab, bevor sie ankommt
        # Edge schickt Origin bei POST immer; ohne Origin (curl, andere Prozesse) ablehnen
        if not self._host_ok() or self.headers.get("Origin") not in ORIGINS:
            return self._send(403, '{"fehler":"herkunft"}')
        state["ping"] = time.time()
        pfad = self.path.partition("?")[0]
        fn = routen.gesperrt(pfad) or routen.POST.get(pfad)
        return self._route(fn, daten if fn else None)


def waechter(srv):
    while time.time() - state["ping"] < IDLE or state["busy"]:
        time.sleep(5)
    log.info("ende: kein Lebenszeichen vom Fenster")
    srv.shutdown()


def umbenennen_reparieren():
    """Abgebrochenes Umbenennen beim Start zurueckrollen und die Seite neu bauen; verhindert den Start nie."""
    try:
        if not routen_deck.umbenennen_offen():
            return
        import umbenennen  # noqa: PLC0415

        r = umbenennen.reparieren()
        if not r["ok"]:
            log.warning("umbenennen: Journal bleibt offen (%s), python -I umbenennen.py --reparieren", r["fehler"])
            return
        log.info("umbenennen beim Start repariert schritte=%d", r["schritte"])
        bauen("", nur_seite=True)
    except Exception:
        log.error("CRASH umbenennen reparieren %s", traceback.format_exc())


def seite_veraltet() -> bool:
    """True, wenn die Seite fehlt oder aus einer anderen Vorlage stammt (erster Start, git pull): ui\\*.js kommt
    immer frisch von der Platte und passt dann nicht zu ihr. Die Kennung schreibt seite_bauen.py ans Seitenende."""
    try:
        with open(os.path.join(HERE, "spielweise.template.html"), "rb") as f:
            kennung = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.join(HERE, "spielweise.html"), "rb") as f:
            return kennung.encode() not in f.read()[-200:]
    except OSError:
        return True


def main():
    try:
        srv = Srv(("127.0.0.1", PORT), H)
    except OSError:
        log.info("laeuft schon, %s", "nichts zu tun" if "--ohne-fenster" in sys.argv else "oeffne nur Fenster")
        srv = None
    if srv:  # Port gebunden: kein zweiter Prozess repariert gleichzeitig
        umbenennen_reparieren()
        if seite_veraltet():
            run(PY + ["seite_bauen.py"])
    prof = os.path.join(HERE, "out", "edge-profil")
    edge = edge_pfad()
    if edge is None and "--ohne-fenster" not in sys.argv:
        log.warning("edge nicht gefunden, nur Server")
    if "--ohne-fenster" not in sys.argv and edge:  # ohne: nur Server neu starten, offenes Fenster bleibt
        subprocess.Popen(  # noqa: S603 - feste Argumente
            [
                edge,
                f"--user-data-dir={prof}",
                "--no-first-run",
                f"--app=http://127.0.0.1:{PORT}/",
                "--window-size=1100,1000",
            ]
        )
    if srv is None:
        return
    log.info("start port=%s", PORT)
    threading.Thread(target=logpos.waechter, daemon=True).start()
    threading.Thread(target=waechter, args=(srv,), daemon=True).start()
    srv.serve_forever()
    log.info("ende")


def _doppelt_bindbar() -> bool:
    """Zweiter Server auf demselben Port muss scheitern (SO_EXCLUSIVEADDRUSE)."""
    a = Srv(("127.0.0.1", 0), H)
    try:
        Srv(("127.0.0.1", a.server_address[1]), H).server_close()
    except OSError:
        return False  # erwartet: Port exklusiv belegt
    finally:
        a.server_close()
    return True


PFLICHT_GET = (
    "/api/status /api/sammlung /api/ergebnisse /api/preise /api/archetypen /api/matches /api/siegquote /api/meta "
    "/api/verlauf /api/verlauf/diff /api/rotation /api/sets /api/papier/sammlung"
).split()
PFLICHT_POST = (
    "/api/analyse /api/deck /api/wildcards /api/wildcards/log /api/match /api/match/zuordnen /api/matches/einlesen "
    "/api/papier /api/preise/aktualisieren /api/bauen /api/bauen/neo /api/bauen/go /api/deck/kopieren /api/deck/legal "
    "/api/deck/spielweise /api/papier/sammlung"
).split()


def _selbsttest_routen():
    """Routen-Tabelle vollstaendig, Validierung lehnt Ungueltiges ab (ohne Server, ohne Schreiben)."""
    rt = routen
    for pfad in PFLICHT_GET:
        assert pfad in rt.GET, pfad  # noqa: S101
    for pfad in PFLICHT_POST:
        assert pfad in rt.POST, pfad  # noqa: S101
    for bad in ({}, {"modus": "xx", "deck": "x"}, {"modus": "arena", "deck": "../app"}, {"modus": "arena", "deck": 5}):
        assert rt.p_spielweise(bad)[0] == 400, bad  # noqa: S101
    for bad in (
        {},
        {"text": 5, "modus": "arena"},
        {"text": " ", "modus": "arena"},
        {"text": "4 Opt", "modus": "xx"},
        {"text": "4 Opt", "modus": "papier"},
        {"text": "4 Opt", "modus": "arena", "format": "Legacy"},
        {"text": "x" * (rt.TEXT_MAX + 1), "modus": "arena"},
        {"text": "nur Text", "modus": "arena"},
    ):
        assert rt.p_legal(bad)[0] == 400, bad  # noqa: S101
    bad = ("../app", "", "a b", "x" * 61, "-x", "Nicht-Da")
    assert not any(ergebnisse.deck_ok(b) for b in bad) and not ergebnisse.deck_ok(None)  # noqa: S101
    rt.deckloeschen.selbsttest()
    rt.routen_arenadecks.selbsttest()
    for gut in ("/ui/papier.js", "/ui/statistik-2.js"):
        assert rt.UI.fullmatch(gut), gut  # noqa: S101
    for boese in ("/ui/../x.js", "/ui/X.JS", "/ui/x.JS", "/ui/a/b.js", "/ui/x.py", "/ui/.js", "/ui/x.js\n"):
        assert not rt.UI.fullmatch(boese), boese  # noqa: S101
    uid = "12345678-1234-1234-1234-123456789abc"
    for gut in (f"/bild/{uid}.jpg", f"/bild/{uid}-b.jpg", f"/bild/{uid}-art.webp"):
        assert rt.BILD.fullmatch(gut), gut  # noqa: S101
    schlecht = (f"/bild/{uid.upper()}.jpg", f"/bild/../{uid}.jpg", f"/bild/{uid}.png", f"/bild/{uid}.jpg\n")
    for boese in (*schlecht, f"/bild/{uid}-c.jpg", f"/bild/{uid}.webp", "/bild/x.jpg", f"/bild/a/{uid}.jpg", f"/bild/{uid}.JPG"):
        assert not rt.BILD.fullmatch(boese), boese  # noqa: S101
    assert rt.statisch("/nix") is None  # noqa: S101


def _selbsttest_eingaben():
    """GET/POST der Routen mit ungueltigen Eingaben geben 400."""
    rt = routen
    assert rt.g_siegquote({"deck": "../app"})[0] == 400 and rt.g_verlauf({})[0] == 400  # noqa: S101
    assert rt.g_meta({"modus": "x"})[0] == 400 and rt.g_rotation({"modus": "X"})[0] == 400  # noqa: S101
    assert rt.g_diff({"deck": "../app", "v": "20260101-000000"})[0] == 400  # noqa: S101
    assert rt.p_zuordnen({"m": "XYZ", "deck": None})[0] == 400  # noqa: S101
    assert rt.p_zuordnen({"m": "0123456789abcdef", "deck": "../x"})[0] == 400  # noqa: S101
    assert rt.p_papier({"budget_eur": -1})[0] == 400 and rt.p_papier({"budget_eur": True})[0] == 400  # noqa: S101
    assert rt.p_analyse({"text": "4 Island", "modus": "xx"})[0] == 400  # noqa: S101
    assert rt.p_match({"deck": "x", "erg": "S", "gegner": "../x"})[0] == 400  # noqa: S101
    assert rt.p_bauen_pc({"pc": "../x"})[0] == 400 and rt.p_bauen_pc({"pc": 5})[0] == 400  # noqa: S101
    ids = {a["id"] for a in rt.meta.archetypen()}
    assert "?" in ids and "farben:UB" in ids and "farben:BU" not in ids  # noqa: S101
    assert rt.g_ergebnisse({"modus": "xyz"})[0] == 400  # noqa: S101
    assert rt.g_siegquote({"deck": "x", "modus": "xyz"})[0] == 400  # noqa: S101
    assert rt.g_verlauf({"deck": "../app", "modus": "papier"})[0] == 400  # noqa: S101
    assert rt.p_deck({"modus": "xyz"})[0] == 400  # noqa: S101
    assert rt.p_match({"deck": "x", "erg": "S", "modus": "xyz"})[0] == 400  # noqa: S101
    assert rt.p_analyse({"text": "4 Island", "modus": "papier", "format": "Legacy"})[0] == 400  # noqa: S101
    assert rt.p_kopieren({"deck": "../app"})[0] == 400  # noqa: S101
    zu_viel = {f"c{i}": 1 for i in range(501)}
    for bad in ({}, {"setzen": {}}, {"setzen": {"A": 1}, "plus": {"A": 1}}, {"setzen": zu_viel}, {"plus": {"A": True}}):
        assert rt.p_psammlung(bad)[0] == 400, bad  # noqa: S101
    for name in ("", "x" * 151, "A\nB", "Unbekannt-Karte-xyz"):  # Steuerzeichen, Laenge, nicht bekannt
        assert rt.p_psammlung({"plus": {name: 1}})[0] == 400, name  # noqa: S101
    assert rt.p_psammlung({"setzen": {"Opt": 1000}})[0] == 400  # noqa: S101


def selbsttest():
    assert "127.0.0.1:47846" in HOSTS and "evil.com" not in HOSTS  # noqa: S101
    assert wildcards_speichern({"common": -1, "uncommon": 0, "rare": 0, "mythic": 0})  # noqa: S101
    assert wildcards_speichern({"common": True, "uncommon": 0, "rare": 0, "mythic": 0})  # noqa: S101
    assert wildcards_speichern("x")  # noqa: S101
    assert not _doppelt_bindbar(), "Doppelbindung moeglich"  # noqa: S101
    assert deck_id("Mein Deck: Über/..\\x") == "Mein-Deck-Ueber-x"  # noqa: S101 - kein Pfad im Dateinamen
    assert deck_id("../..") == "" and deck_id("Izzet-Tempo") == "Izzet-Tempo"  # noqa: S101
    papierdecks.selbsttest()
    ergebnisse.selbsttest()
    assert ergebnisse.match_eintragen({"deck": "../app", "erg": "S"}) is None  # noqa: S101
    assert ergebnisse.match_eintragen({"deck": "Izzet-Tempo", "erg": "X"}) is None  # noqa: S101
    _selbsttest_routen()
    _selbsttest_eingaben()
    routen_deck.selbsttest()
    for gut in ("/assets/assets.js", "/assets/decks/Izzet-Tempo.jpg", "/assets/mana/W.svg"):
        assert ASSET.fullmatch(gut), gut  # noqa: S101
    for boese in ("/assets/../app.py", "/assets/a/b/c.jpg", "/assets/x.py", "/assets/%2e%2e/x.js", "/assets/.js"):
        assert not ASSET.fullmatch(boese), boese  # noqa: S101
    assert ASSET.fullmatch("/assets/IMG_1.JPG") and not ASSET.fullmatch("/assets/x.js\n")  # noqa: S101
    print("selbsttest ok", VERSION)


if __name__ == "__main__":
    if "--version" in sys.argv:
        print(VERSION)
    elif "--selbsttest" in sys.argv:
        selbsttest()
    else:
        main()
