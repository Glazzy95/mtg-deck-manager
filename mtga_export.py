#!/usr/bin/env python3
"""MTGA Collection Export / MTGA-Sammlung exportieren  (v0.3.0: Kartendatenbank der lokalen Installation per Registry/Steam)

DE: Liest die Sammlung per Speicher-Scan des laufenden Arena-Prozesses (Arena muss laufen; Anker aus
    anchors.json) und loest Namen aus der lokalen Arena-Kartendatenbank auf. Ohne Anker: Player.log. Kein Netz, keine Schluessel.
EN: Reads the collection by memory scan of the running Arena process (Arena must run; anchors from
    anchors.json) and resolves names from the local Arena card database. Without anchors: Player.log. No network, no keys.
"""
import argparse, csv, functools, glob, json, logging, os, re, sqlite3, sys, datetime

VERSION = "0.3.1"
HERE = os.path.dirname(os.path.abspath(__file__))
LOGDIR = os.path.join(HERE, "logs")
OUTDIR = os.path.join(HERE, "out")
ARENA_LOG_DIR = os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "LocalLow", "Wizards Of The Coast", "MTGA")
DB_GLOBS = [  # Rueckfall, wenn Registry und Steam nichts liefern
    r"C:\Program Files (x86)\Steam\steamapps\common\MTGA\MTGA_Data\Downloads\Raw\Raw_CardDatabase*.mtga",
    r"C:\Program Files\Wizards of the Coast\MTGA\MTGA_Data\Downloads\Raw\Raw_CardDatabase*.mtga",
    r"C:\Program Files (x86)\Wizards of the Coast\MTGA\MTGA_Data\Downloads\Raw\Raw_CardDatabase*.mtga",
    r"C:\Program Files\Epic Games\*\MTGA_Data\Downloads\Raw\Raw_CardDatabase*.mtga",  # Ordnername egal
]
RAW = os.path.join("MTGA_Data", "Downloads", "Raw", "Raw_CardDatabase*.mtga")
UNINSTALL = (r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")


def steam_bibliotheken(steam):
    """Steam-Ordner plus alle Bibliotheken aus steamapps\\libraryfolders.vdf (nur die "path"-Zeilen)."""
    pfade = [steam]
    try:
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            pfade += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
    except OSError:
        pass
    return pfade


@functools.lru_cache(maxsize=1)  # Registry einmal je Prozess: /api/sets fragt bei jedem Aufruf
def _reg_ordner():
    """MTGA-Ordner dieses PCs: Uninstall-Eintrag "Magic: The Gathering Arena", dann Steam-Bibliotheken."""
    try:
        import winreg
    except ImportError:  # nicht Windows
        return ()
    ordner = []
    for wurzel in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for pfad in UNINSTALL:
            try:
                k = winreg.OpenKey(wurzel, pfad)
            except OSError:
                continue
            with k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as s:
                            if "Magic: The Gathering Arena" in str(winreg.QueryValueEx(s, "DisplayName")[0]):
                                ordner.append(str(winreg.QueryValueEx(s, "InstallLocation")[0]))
                    except OSError:
                        continue
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = str(winreg.QueryValueEx(k, "SteamPath")[0])
        ordner += [os.path.join(b, "steamapps", "common", "MTGA") for b in steam_bibliotheken(steam)]
    except OSError:
        pass
    return tuple(o for o in ordner if o)


def db_globs():
    """Suchmuster fuer die Kartendatenbank der lokal installierten Arena: Registry/Steam zuerst, dann DB_GLOBS."""
    muster, gesehen = [], set()
    for g in [os.path.join(glob.escape(o), RAW) for o in _reg_ordner()] + list(DB_GLOBS):
        if os.path.normcase(os.path.normpath(g)) not in gesehen:
            gesehen.add(os.path.normcase(os.path.normpath(g)))
            muster.append(g)
    return muster


def db_pfad():
    """Neueste Raw_CardDatabase der ersten Installation, die eine hat; None, wenn keine."""
    return next((p for g in db_globs() for p in sorted(glob.glob(g))[-1:]), None)
MSG = {
    "de": {
        "nolog": "Keine Arena-Logdatei gefunden: {p}",
        "nodetail": "Detaillierte Logs sind aus. In Arena: Optionen > Konto > 'Detaillierte Logs (Plugin-Unterstuetzung)' anhaken, Arena neu starten, den Reiter 'Sammlung' oeffnen, dann das Tool erneut starten.",
        "nodata": "Keine Sammlung im Log gefunden. Arena starten, Reiter 'Sammlung' oeffnen, Arena offen lassen und erneut ausfuehren.",
        "nodb": "Arena-Kartendatenbank nicht gefunden. Pfad mit --db angeben.",
        "badanchor": "Ankerkarte unbekannt oder falsch geschrieben: {s} (Format: --anchor \"Kartenname:Anzahl\", englischer Name).",
        "noproc": "Arena-Prozess nicht lesbar: {e}. Arena starten, Reiter Decks/Sammlung offen, ggf. als Administrator.",
        "noscan": "Keine Sammlung im Speicher gefunden. Reiter Sammlung oeffnen und andere, seltenere Ankerkarten waehlen.",
        "done": "Fertig: {n} verschiedene Karten, {t} Karten gesamt. Dateien in {d}",
        "unknown": "{n} unbekannte Karten-IDs (neues Set? Arena aktualisieren).",
        "ausgabe": "Datei nicht geschrieben, evtl. in einem anderen Programm offen: {d}",
    },
    "en": {
        "nolog": "No Arena log file found: {p}",
        "nodetail": "Detailed logs are off. In Arena: Options > Account > tick 'Detailed Logs (Plugin Support)', restart Arena, open the Collection tab, then run this tool again.",
        "nodata": "No collection found in the log. Start Arena, open the Collection tab, keep Arena open and run again.",
        "nodb": "Arena card database not found. Pass its path with --db.",
        "badanchor": "Anchor card unknown or misspelled: {s} (format: --anchor \"Card name:count\", English name).",
        "noproc": "Cannot read the Arena process: {e}. Start Arena, keep the Decks/Collection tab open, maybe run as administrator.",
        "noscan": "No collection found in memory. Open the Collection tab and pick other, rarer anchor cards.",
        "done": "Done: {n} distinct cards, {t} cards in total. Files in {d}",
        "unknown": "{n} unknown card IDs (new set? update Arena).",
        "ausgabe": "File not written, maybe open in another program: {d}",
    },
}


def find_collection(text):
    """Return the last {grpId: count} dict found in a log text."""
    last = None
    for m in re.finditer(r"PlayerInventory\.GetPlayerCards\w*", text):
        chunk = text[m.end(): m.end() + 400000]
        i = chunk.find("{")
        if i < 0:
            continue
        try:
            obj, _ = json.JSONDecoder().raw_decode(chunk[i:])
        except ValueError:
            continue
        pay = obj.get("payload", obj) if isinstance(obj, dict) else None
        if isinstance(pay, dict) and pay and all(str(k).isdigit() for k in pay):
            try:
                last = {int(k): int(v) for k, v in pay.items()}
            except (TypeError, ValueError, OverflowError):  # null, Text oder Infinity als Anzahl: Block uebergehen
                continue
    return last


WC = re.compile(r'"WildCard(Commons|UnCommons|Rares|Mythics)"\s*:\s*(\d+)')
WC_ART = {"Commons": "common", "UnCommons": "uncommon", "Rares": "rare", "Mythics": "mythic"}


def find_wildcards(text):
    """Last wildcard counts from the inventory block; only these four numbers are read.
    Arena laesst Felder mit Wert 0 weg (z. B. kein "WildCardRares"): fehlende Felder im Block zaehlen als 0."""
    bloecke, akt, ende = [], {}, -1
    for m in WC.finditer(text):
        art = WC_ART[m.group(1)]
        if art in akt or m.start() - ende > 300:  # Feld wiederholt oder weit weg: neuer Block
            if akt:
                bloecke.append(akt)
            akt = {}
        akt[art], ende = int(m.group(2)), m.end()
    if akt:
        bloecke.append(akt)
    return {k: bloecke[-1].get(k, 0) for k in WC_ART.values()} if bloecke else None


def load_db(path):
    con = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
    loc = {}
    for lid, fmt, t in con.execute("select LocId,Formatted,Loc from Localizations_enUS order by Formatted desc"):
        loc[lid] = t  # Formatted=0 wins (written last)
    cards = {}
    for g, title, code, num, tok in con.execute("select GrpId,TitleId,ExpansionCode,CollectorNumber,IsToken from Cards"):
        cards[g] = (loc.get(title, ""), (code or "").lower(), num, bool(tok))
    con.close()
    return cards


def _anker_speichern(anchors, coll):
    """anchors.json atomar mit den gefundenen Anzahlen neu schreiben (nur Kartenname:Anzahl)."""
    neu = []
    for nm, qty, ids in anchors:
        n = max((coll.get(g, 0) for g in ids), default=0)
        neu.append(f"{nm}:{n or qty}")
    p = os.path.join(HERE, "anchors.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(neu, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def ausgaben_schreiben(outdir, items, total, wild):
    """CSV, TXT und JSON zuerst als .tmp schreiben, dann ersetzen: CSV, TXT, zuletzt JSON (die App liest die JSON).
    -> "" oder der Dateiname, der nicht ersetzt werden konnte; dann sind alle .tmp-Reste weg."""
    namen = ("mtga_collection.csv", "mtga_collection.txt", "mtga_collection.json")
    tmp = {n: os.path.join(outdir, n + ".tmp") for n in namen}
    name = namen[0]
    try:
        with open(tmp[name], "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Count", "Name", "Edition", "Collector Number"])
            for r in items:
                w.writerow([r["count"], r["name"], r["set"], r["collector_number"]])
        name = namen[1]
        with open(tmp[name], "w", encoding="utf-8") as f:
            for r in items:
                f.write(f"{r['count']} {r['name']} ({r['set'].upper()}) {r['collector_number']}\n")
        name = namen[2]
        with open(tmp[name], "w", encoding="utf-8") as f:
            json.dump({"version": VERSION, "exported": datetime.datetime.now().isoformat(timespec="seconds"),
                       "total": total, "wildcards": wild, "cards": items}, f, ensure_ascii=False, indent=1)
        for name in namen:
            os.replace(tmp[name], os.path.join(outdir, name))
    except OSError:
        for p in tmp.values():
            try:
                os.remove(p)
            except OSError:
                pass  # schon ersetzt oder nie geschrieben
        return name
    return ""


def main():
    ap = argparse.ArgumentParser(description="MTGA collection export / Sammlung exportieren")
    ap.add_argument("--lang", choices=["de", "en"], default="de")
    ap.add_argument("--log", help="Player.log path / Pfad")
    ap.add_argument("--db", help="Raw_CardDatabase path / Pfad")
    ap.add_argument("--anchor", action="append", metavar="NAME:COUNT",
                    help='memory scan: card you own and its exact count, e.g. --anchor "Sol Ring:1" (3x) / Karte und genaue Anzahl')
    ap.add_argument("--keep-a-prefix", action="store_true", help="keep 'A-' rebalanced prefix")
    a = ap.parse_args()
    t = MSG[a.lang]
    os.makedirs(LOGDIR, exist_ok=True)
    os.makedirs(OUTDIR, exist_ok=True)
    logging.basicConfig(filename=os.path.join(LOGDIR, "mtga_export.log"), level=logging.INFO,
                        format="%(asctime)s %(message)s", encoding="utf-8")
    logging.info("start v%s", VERSION)

    dbp = a.db or db_pfad()
    if not dbp or not os.path.exists(dbp):
        print(t["nodb"])
        return 4
    cards = load_db(dbp)

    coll, std_anker = None, False
    if not a.anchor and not a.log and os.path.exists(os.path.join(HERE, "anchors.json")):
        with open(os.path.join(HERE, "anchors.json"), encoding="utf-8") as f:
            a.anchor = json.load(f)  # saved default anchors / gespeicherte Standard-Anker
        std_anker = bool(a.anchor)  # leere/null-Datei: Log-Weg, nichts speichern
    if a.anchor:
        # memory scan: --anchor "Card name:count" (at least 3, different cards, ideally rare)
        anchors = []
        for spec in a.anchor:
            nm, _, q = spec.rpartition(":")
            ids = {g for g, c in cards.items() if c[0].lower() == nm.strip().lower() and not c[3]}
            if not ids or not q.isdigit():
                print(t["badanchor"].format(s=spec))
                return 5
            anchors.append((nm.strip(), int(q), ids))
        sys.path.insert(0, HERE)  # -I mode drops the script dir
        import memscan
        try:
            coll = memscan.scan(anchors, set(cards))
        except (RuntimeError, PermissionError) as e:
            print(t["noproc"].format(e=e))
            logging.info("memscan error %s", e)
            return 6
        if not coll:
            print(t["noscan"])
            logging.info("memscan: nothing found")
            return 3
        logging.info("memscan: %d entries", len(coll))
    else:
        logs = [a.log] if a.log else [os.path.join(ARENA_LOG_DIR, "Player.log"), os.path.join(ARENA_LOG_DIR, "Player-prev.log")]
        logs = [p for p in logs if os.path.exists(p)]
        if not logs:
            print(t["nolog"].format(p=ARENA_LOG_DIR))
            return 2
        detailed_off = False
        for p in logs:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                txt = f.read()
            if p == logs[0]:
                detailed_off = "DETAILED LOGS: DISABLED" in txt  # only the current log counts
            coll = find_collection(txt)
            if coll:
                break
        if not coll:
            print(t["nodetail"] if detailed_off else t["nodata"])
            logging.info("no collection")
            return 3

    rows, unknown = {}, 0
    for gid, n in coll.items():
        c = cards.get(gid)
        if not c or not c[0]:
            unknown += 1
            continue
        name, code, num, tok = c
        if tok:
            continue
        if name.startswith("A-") and not a.keep_a_prefix:
            name = name[2:]
        k = (name, code, num)
        rows[k] = rows.get(k, 0) + n
    items = sorted(({"count": n, "name": k[0], "set": k[1], "collector_number": k[2]} for k, n in rows.items()),
                   key=lambda r: r["name"].lower())
    total = sum(r["count"] for r in items)
    wild = None
    lp = a.log or os.path.join(ARENA_LOG_DIR, "Player.log")
    if os.path.exists(lp):
        with open(lp, encoding="utf-8", errors="replace") as f:
            wild = find_wildcards(f.read())
    logging.info("wildcards %s", "gefunden" if wild else "nicht im Log")

    fehl = ausgaben_schreiben(OUTDIR, items, total, wild)
    if fehl:
        print(t["ausgabe"].format(d=fehl))
        logging.info("ausgabe nicht geschrieben: %s", fehl)
        return 1

    if std_anker:  # erst nach den Ausgaben; --anchor von der Kommandozeile ueberschreibt die Datei nie
        try:
            _anker_speichern(anchors, coll)
        except OSError as e:
            logging.info("anker nicht gespeichert: %s", type(e).__name__)
    print(t["done"].format(n=len(items), t=total, d=OUTDIR))
    if unknown:
        print(t["unknown"].format(n=unknown))
    logging.info("ok %d cards, %d total, %d unknown", len(items), total, unknown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
