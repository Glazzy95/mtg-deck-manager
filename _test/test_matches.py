"""Test v1.0.0: matches.py + ergebnisse.py mit erfundenem Log (_test/matches/fake-player*.log). Schreibt nur in ein Temp-Unterverzeichnis.
Start: python -I _test/test_matches.py
"""

import hashlib
import json
import logging
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

T = Path(__file__).resolve().parent / "matches"
sys.path.insert(0, str(T.parent.parent))
import ergebnisse  # noqa: E402
import logpos  # noqa: E402
import matches  # noqa: E402
import meta  # noqa: E402

NAMEN = {g: f"Rot Karte {g - 1000:02d}" for g in range(1001, 1016)}
NAMEN |= {2001: "Blau Karte 1", 2002: "Blau Karte 2", 2003: "Blau Karte 3", 2004: "Blau Karte 4"}
NAMEN |= {2101: "Gruen Karte", 2102: "Blau-Gruen Karte", 2103: "Gruen Karte 2"}
NAMEN |= {g: f"Fremd {g}" for g in range(3001, 3016)} | {9999: "Privat", 9998: "Marke"}
FARBE = {"Gruen Karte": "G", "Blau-Gruen Karte": "U", "Gruen Karte 2": "G"} | {
    n: "U" for n in NAMEN.values() if "Blau Karte" in n
}
GEHEIM = ("TESTNAME_XYZ", "TESTUSERID_123", "TESTGEGNER_ABC", "TESTUSERID_999")


def _deckdatei(fmt: str, karten: dict) -> str:
    return f"# Format: {fmt}\nDeck\n" + "".join(f"{n} {k}\n" for k, n in karten.items())


def _match(m: str, eigen: dict) -> dict:
    """Die Felder eines Matches, die matches._verarbeiten braucht."""
    return {
        "m": m,
        "zeit": "2026-12-02T10:00:00",
        "ev": "Brawl",
        "bo": 1,
        "erg": "S",
        "sp": "1-0",
        "eigen": eigen,
        "g_karten": [],
        "g_farben": "",
    }


class Sammler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.zeilen = []

    def emit(self, record):
        self.zeilen.append(record.getMessage())


class Matches(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=T)
        w = Path(self.tmp.name)
        (w / "decks" / "meta").mkdir(parents=True)
        (w / "out").mkdir()
        (w / "log").mkdir()
        shutil.copy(T / "fake-player.log", w / "log" / "Player.log")
        shutil.copy(T / "fake-player-prev.log", w / "log" / "Player-prev.log")
        rot = "# Format: Standard\nDeck\n" + "".join(f"4 Rot Karte {i:02d}\n" for i in range(1, 16))
        (w / "decks" / "Fake-Rot.txt").write_text(rot, encoding="utf-8")
        mt = "# Format: Standard\n# Meta: Fake Blau, Quelle (01.01.2026)\nDeck\n" + "".join(
            f"4 Blau Karte {i}\n" for i in range(1, 11)
        )
        (w / "decks" / "meta" / "Fake-Meta-Blau.txt").write_text(mt, encoding="utf-8")
        karten = {n: {"farbe": f} for n, f in FARBE.items()}
        (w / "out" / "karten_Standard.json").write_text(json.dumps({"karten": karten}), encoding="utf-8")
        self.alt = (
            matches.HERE,
            matches.LOGDIR,
            matches._grp_namen,
            ergebnisse.HERE,
            ergebnisse.DATEI,
            ergebnisse.OFFEN,
            meta.HERE,
        )
        matches.HERE = ergebnisse.HERE = meta.HERE = w
        matches.LOGDIR = w / "log"
        matches._grp_namen = lambda: NAMEN
        ergebnisse.DATEI, ergebnisse.OFFEN = w / "ergebnisse.json", w / "ergebnisse_offen.json"
        matches._cache.clear()
        matches._cache.update(key=None, data=None)
        meta._cache.update(key=None, data=None)
        self.w = w
        self.sammler = Sammler()
        logging.getLogger().addHandler(self.sammler)
        logging.getLogger().setLevel(logging.INFO)

    def tearDown(self):
        logging.getLogger().removeHandler(self.sammler)
        (
            matches.HERE,
            matches.LOGDIR,
            matches._grp_namen,
            ergebnisse.HERE,
            ergebnisse.DATEI,
            ergebnisse.OFFEN,
            meta.HERE,
        ) = self.alt
        self.tmp.cleanup()

    def test_parser(self):
        liste = matches.lesen()
        self.assertEqual([x["erg"] for x in liste].count("R"), 1)
        self.assertEqual(len(liste), 5)  # Bo3, Sieg, Niederlage, Remis, Fremd; Limited + unvollstaendig fehlen
        by = {x["sp"] + x["erg"] + str(x["bo"]): x for x in liste}
        bo3 = by["2-1S3"]
        self.assertEqual(bo3["eigen"]["Rot Karte 01"], 4)
        self.assertEqual(sum(bo3["eigen"].values()), 48)
        self.assertEqual(by["1-0S1"]["g_karten"], ["Blau Karte 1", "Blau Karte 2", "Blau Karte 3", "Blau Karte 4"])
        n = next(x for x in liste if x["erg"] == "N" and x["g_karten"])
        self.assertEqual(n["g_karten"], ["Blau-Gruen Karte", "Gruen Karte", "Gruen Karte 2"])
        self.assertTrue(all(len(x["m"]) == 16 for x in liste))
        self.assertNotIn("Privat", json.dumps(liste))  # nicht oeffentliche Objekte ignoriert
        self.assertNotIn("Marke", json.dumps(liste))  # Token ignoriert

    def test_einlesen_und_dedupe(self):
        r = matches.einlesen_lokal()
        self.assertEqual((r["neu"], r["zugeordnet"], r["offen"], r["remis"]), (4, 2, 2, 1))
        self.assertNotIn("fehler", r)
        roh = ergebnisse.lesen()
        self.assertEqual(list(roh), ["Fake-Rot"])
        self.assertEqual([x[1] for x in roh["Fake-Rot"]], ["S", "N"])
        e1, e2 = roh["Fake-Rot"][0][2], roh["Fake-Rot"][1][2]
        self.assertEqual((e1["g"], e1["q"], e1["sp"]), ("Fake-Meta-Blau", "log", "1-0"))
        self.assertEqual(e2["g"], "farben:UG")
        self.assertEqual(roh["Fake-Rot"][0][0], "2026-12-01")
        off = {x["erg"] + x["sp"]: x for x in matches.offen()["offen"]}
        b = off["S2-1"]
        self.assertEqual((b["deck_vorschlag"], b["aehnlich"], b["g_vorschlag"]), ("Fake-Rot", 0.8, "Fake-Meta-Blau"))
        f = off["N0-1"]
        self.assertIsNone(f["deck_vorschlag"])
        self.assertEqual(f["g_vorschlag"], "?")
        r2 = matches.einlesen_lokal()
        self.assertEqual((r2["neu"], r2["zugeordnet"], r2["remis"], r2["offen"]), (0, 0, 0, 2))
        self.assertEqual(len(ergebnisse.lesen()["Fake-Rot"]), 2)

    def test_zuordnen(self):
        matches.einlesen_lokal()
        o = {x["erg"] + x["sp"]: x["m"] for x in matches.offen()["offen"]}
        self.assertFalse(matches.zuordnen("0" * 16, "Fake-Rot", None))
        self.assertFalse(matches.zuordnen(o["S2-1"], "../app", None))
        self.assertTrue(matches.zuordnen(o["S2-1"], "Fake-Rot", "farben:UG"))
        self.assertTrue(matches.zuordnen(o["N0-1"], None, None))  # verwerfen
        self.assertEqual(matches.offen()["offen"], [])
        liste = ergebnisse.lesen()["Fake-Rot"]
        self.assertEqual(liste[-1][2]["g"], "farben:UG")
        self.assertEqual(ergebnisse.siegquote("Fake-Rot")["gesamt"], [2, 3])
        self.assertEqual(matches.einlesen_lokal()["neu"], 0)  # verworfenes kommt nicht wieder

    def test_brawl_100_karten_nicht_auto(self):
        """Brawl (100 Karten): 51 gemeinsame Karten sind 51 %, kein Auto-Zuordnen zum Geschwisterdeck."""
        gespielt = {f"Brawl Karte {i:02d}": 1 for i in range(100)}  # gespieltes Deck liegt nicht in decks/
        geteilt = {f"Brawl Karte {i:02d}": 1 for i in range(51)}
        fremd = {f"Brawl Fremd {i:02d}": 1 for i in range(49)}
        (self.w / "decks" / "Brawl-X.txt").write_text(_deckdatei("Brawl", geteilt | fremd), encoding="utf-8")
        r = matches._verarbeiten([_match("d" * 16, gespielt)])
        self.assertEqual((r["neu"], r["zugeordnet"], r["offen"]), (1, 0, 1))
        o = matches.offen()["offen"][0]
        self.assertEqual((o["aehnlich"], o["deck_vorschlag"]), (0.51, None))

    def test_60_karten_unveraendert(self):
        """60er-Deck mit 51 gemeinsamen Karten sind 85 %: wie bisher zugeordnet."""
        gespielt = {f"Kurz Karte {i:02d}": 1 for i in range(60)}
        geteilt = {f"Kurz Karte {i:02d}": 1 for i in range(51)}
        fremd = {f"Kurz Fremd {i:02d}": 1 for i in range(9)}
        (self.w / "decks" / "Kurz-X.txt").write_text(_deckdatei("Standard", geteilt | fremd), encoding="utf-8")
        r = matches._verarbeiten([_match("e" * 16, gespielt)])
        self.assertEqual((r["neu"], r["zugeordnet"], r["offen"]), (1, 1, 0))
        self.assertEqual(list(ergebnisse.lesen()), ["Kurz-X"])

    def test_roh_und_datei(self):
        sys.argv, alt = ["matches.py", "--roh"], sys.argv
        try:
            self.assertEqual(matches.main(), 0)
        finally:
            sys.argv = alt
        roh = self.w / "out" / "matches_roh.json"
        self.assertEqual(len(json.loads(roh.read_text(encoding="utf-8"))), 5)
        kopie = roh.read_text(encoding="utf-8")
        r = matches.einlesen_datei(str(roh))
        self.assertEqual((r["neu"], r["zugeordnet"], r["offen"]), (4, 2, 2))
        self.assertFalse(roh.exists())  # Rohdatei (Deck) nach dem Einlesen entfernt
        roh.write_text(kopie, encoding="utf-8")
        self.assertEqual(matches.einlesen_datei(str(roh))["neu"], 0)
        bad = matches.einlesen_datei(str(self.w / "gibtsnicht.json"))
        self.assertEqual((bad["neu"], bad["fehler"]), (0, "FileNotFoundError"))
        (self.w / "kaputt.json").write_text('[{"m":"zz","erg":"S"},1,"x"]', encoding="utf-8")
        self.assertEqual(matches.einlesen_datei(str(self.w / "kaputt.json"))["neu"], 0)

    def test_roh_manipuliert(self):
        t = "TESTNAME_XYZ"
        roh = self.w / "out" / "matches_roh.json"
        gut = {"m": "a" * 16, "zeit": "2026-12-01T10:00:00", "ev": "Ranked", "bo": 1, "erg": "S", "sp": "1-0"}
        schlecht = dict(
            gut, m="b" * 16, ev=t + " x", sp=t, eigen={t: 4, "Rot Karte 01": 99}, g_karten=[t, "Blau Karte 1"]
        )
        ohne_zeit = dict(gut, m="c" * 16, zeit=t, eigen={}, g_karten=[])
        gut["eigen"], gut["g_karten"] = {t: 4}, [t]
        roh.write_text(json.dumps([gut, schlecht, ohne_zeit]), encoding="utf-8")
        r = matches.einlesen_datei(str(roh))
        self.assertEqual(r["neu"], 2)  # ohne_zeit verworfen
        for f in self.w.rglob("*.json"):
            self.assertNotIn(t, f.read_text(encoding="utf-8"), f.name)
        s = [x for x in matches.offen()["offen"] if x["m"] == "b" * 16][0]
        self.assertEqual((s["ev"], s["sp"], s["g_karten"]), ("", "", ["Blau Karte 1"]))

    def test_zugeordnet_steht_nicht_mehr_offen(self):
        """F-2-4: Match steht schon im Deck und noch offen (Absturz dazwischen): nie doppelt zaehlen."""
        m = "d" * 16
        eintrag = {"m": m, "datum": "2026-12-01", "erg": "S", "sp": "1-0", "ev": "", "g_vorschlag": "?"}
        log_eintrag = ["2026-12-01", "S", {"g": "farben:UG", "q": "log", "m": m}]
        ergebnisse.DATEI.write_text(json.dumps({"Fake-Rot": [log_eintrag]}), encoding="utf-8")
        ergebnisse.OFFEN.write_text(json.dumps({"offen": [eintrag], "gesehen": [m]}), encoding="utf-8")
        self.assertNotIn(m, [x["m"] for x in matches.offen()["offen"]])
        self.assertFalse(matches.zuordnen(m, "Fake-Rot", None))
        matches.einlesen_lokal()
        self.assertNotIn(m, [x["m"] for x in ergebnisse.offen_lesen_roh()["offen"]])
        self.assertEqual(sum(1 for x in ergebnisse.lesen()["Fake-Rot"] if x[2].get("m") == m), 1)

    def test_fifo(self):
        gesehen = [f"{i:016x}" for i in range(2100)]
        with ergebnisse.LOCK:
            ergebnisse.offen_schreiben_roh({"offen": [], "gesehen": gesehen})
        matches.einlesen_lokal()
        g = ergebnisse.offen_lesen_roh()["gesehen"]
        self.assertEqual(len(g), 2000)
        self.assertEqual(g[:2], gesehen[len(gesehen) + 5 - 2000 :][:2])  # aelteste fallen weg
        self.assertNotIn(gesehen[0], g)

    def test_zeit_ampm(self):
        zeile = "[UnityCrossThreadLogger]{}/3/2026 {} "
        pos, w = logpos.zeiten(
            zeile.format(12, "3:05:09 PM") + zeile.format(12, "12:00:01 AM") + zeile.format(12, "11:00:00 AM")
        )
        self.assertEqual([x[:19] for x in w], ["2026-12-03T15:05:09", "2026-12-03T00:00:01", "2026-12-03T11:00:00"])
        pos, w = logpos.zeiten(zeile.format(12, "12:30:00 PM") + zeile.format(12, "12:30:00 AM"))
        self.assertEqual(
            [x[:19] for x in w], ["2026-12-03T12:30:00", "2026-12-03T00:30:00"]
        )  # 12 PM = 12 Uhr, 12 AM = 0 Uhr
        pos, w = logpos.zeiten("[UnityCrossThreadLogger]03.12.2026 13:05:09 x")  # de ohne AM/PM
        self.assertEqual(w, ["2026-12-03T13:05:09"])

    def test_zeit_tag_vorn(self):
        """en-GB schreibt Tag/Monat: eine Zahl ueber 12 vorn entscheidet fuer das ganze Log."""
        zeile = "[UnityCrossThreadLogger]{}/12/2026 13:05:09 x "
        self.assertEqual(logpos.zeiten(zeile.format("03") + zeile.format(22))[1], ["2026-12-03T13:05:09", "2026-12-22T13:05:09"])
        self.assertEqual(logpos.zeiten(zeile.format("03"))[1], ["2026-03-12T13:05:09"])  # nicht erkennbar: Monat/Tag

    def test_offen_kappung(self):
        voll = [{"m": f"{i:016x}", "datum": "2026-12-01", "erg": "S"} for i in range(250)]
        with ergebnisse.LOCK:
            ergebnisse.offen_schreiben_roh({"offen": voll, "gesehen": []})
        matches.einlesen_lokal()
        o = ergebnisse.offen_lesen_roh()["offen"]
        self.assertEqual(len(o), 200)
        self.assertEqual(o[0]["m"], voll[52]["m"])  # 2 neue offene, die 52 aeltesten fallen weg

    def test_nur_bei_matchende_neu_parsen(self):
        zaehl, echt = [0], matches.parse_text

        def zaehler(text, namen):
            zaehl[0] += 1
            return echt(text, namen)

        matches.parse_text = zaehler
        try:
            log = self.w / "log" / "Player.log"
            matches.lesen()
            erst = zaehl[0]
            self.assertGreaterEqual(erst, 1)
            with log.open("a", encoding="utf-8") as f:
                f.write("[UnityCrossThreadLogger]irgendeine Zeile ohne Ende\n")
            vorher = matches.lesen()
            self.assertEqual(zaehl[0], erst)  # nichts neu geparst
            with log.open("a", encoding="utf-8") as f:
                f.write("MatchCompleted\n")
            nachher = matches.lesen()
            self.assertEqual(zaehl[0], erst + 1)  # Matchende im neuen Teil
            self.assertEqual(vorher, nachher)
            log.write_text("[UnityCrossThreadLogger]neues Log\n", encoding="utf-8")  # kleiner = neues Log
            self.assertLess(len(matches.lesen()), len(vorher))  # nur noch die Matches der prev-Datei
            self.assertEqual(zaehl[0], erst + 1)  # ohne Ende: kein Parsen, Alt-Matches der Datei weg
        finally:
            matches.parse_text = echt

    def test_offen_kaputt_meldet_fehler(self):
        """A19: kaputte Offen-Datei -> fehler, nichts geschrieben."""
        kaputt = "{kaputt"
        ergebnisse.OFFEN.write_text(kaputt, encoding="utf-8")
        r = matches.einlesen_lokal()
        self.assertEqual(r.get("fehler"), "JSONDecodeError")
        self.assertEqual(ergebnisse.OFFEN.read_text(encoding="utf-8"), kaputt)
        self.assertFalse(ergebnisse.DATEI.exists())

    def test_offen_kein_objekt_meldet_fehler(self):
        """Gueltiges JSON ohne Objekt (z. B. [] oder null von Hand): fehler, Datei bleibt, nichts geschrieben."""
        for kein in ("[]", "null"):
            ergebnisse.OFFEN.write_text(kein, encoding="utf-8")
            r = matches.einlesen_lokal()
            self.assertEqual(r.get("fehler"), "ValueError")
            self.assertEqual(ergebnisse.OFFEN.read_text(encoding="utf-8"), kein)
        self.assertFalse(ergebnisse.DATEI.exists())

    def test_tiefe_verschachtelung_stoppt_nicht(self):
        """Eine Zeile mit zu tiefer Verschachtelung (RecursionError) wird uebersprungen; Matches danach bleiben erhalten."""
        log = self.w / "log" / "Player.log"
        voll = log.read_text(encoding="utf-8")
        log.write_text('{"x":' + "[" * 5000 + "]" * 5000 + "}\n" + voll, encoding="utf-8")
        r = matches.einlesen_lokal()
        self.assertNotIn("fehler", r)
        self.assertEqual((r["neu"], r["zugeordnet"], r["offen"], r["remis"]), (4, 2, 2, 1))

    def test_halbe_matchzeile(self):
        """F14: Matchende in zwei Schreibvorgaengen (Teil 2 laenger als der Rand) wird gefunden."""
        log = self.w / "log" / "Player.log"
        voll = log.read_text(encoding="utf-8")
        i = voll.index('"resultList"', voll.index('"finalMatchResult": {"matchId": "FAKE-MATCH-SIEG"'))
        (self.w / "log" / "Player-prev.log").unlink()  # nur Player.log zaehlt
        log.write_text(voll[:i], encoding="utf-8")
        mid = hashlib.sha256(b"FAKE-MATCH-SIEG").hexdigest()[:16]
        self.assertNotIn(mid, [x["m"] for x in matches.lesen()])
        with log.open("a", encoding="utf-8") as f:
            f.write(voll[i : i + 10])  # Rand ueberschritten: mehr als logpos.RAND Byte neu
        matches.lesen()
        with log.open("a", encoding="utf-8") as f:
            f.write(voll[i + 10 :])
        self.assertIn(mid, [x["m"] for x in matches.lesen()])

    def test_logpos_rand_und_rotation(self):
        log = self.w / "log" / "Player.log"
        log.write_bytes(b"x" * 100 + b"MatchCompleted")
        ende = 100 + 5  # Position mitten im Marker: nur die Ueberlappung findet ihn
        self.assertTrue(logpos.neuer_teil(log, ende)[0])
        self.assertEqual(logpos.neuer_teil(log, 114)[1], 114)  # keine ganze Zeile neu: Position bleibt
        log.write_bytes(b"a\nbb\nccc")
        self.assertEqual(logpos.neuer_teil(log, 0)[1], 5)  # Ende der letzten ganzen Zeile
        # rotiert: anderer Anfang, groesser als die alte Position, Matchende nur vor der alten Position
        zaehl, echt = [0], matches.parse_text
        matches.parse_text = lambda t, n: (zaehl.__setitem__(0, zaehl[0] + 1), echt(t, n))[1]
        try:
            matches.lesen()
            erst = zaehl[0]
            log.write_text("[UnityCrossThreadLogger]neu\nMatchCompleted\n" + "y" * 40000, encoding="utf-8")
            matches.lesen()
            self.assertEqual(zaehl[0], erst + 1)
        finally:
            matches.parse_text = echt

    def test_datenschutz(self):
        matches.einlesen_lokal()
        sys.argv, alt = ["matches.py", "--roh"], sys.argv
        try:
            matches.main()
        finally:
            sys.argv = alt
        text = "\n".join(self.sammler.zeilen)
        for p in self.w.rglob("*"):
            if p.is_file() and p.parent.name != "log":  # log = erfundenes Eingabelog
                text += p.read_text(encoding="utf-8", errors="replace")
        self.assertTrue(self.sammler.zeilen)
        for g in GEHEIM:
            self.assertNotIn(g, text)
        self.assertNotIn("FAKE-MATCH", text)  # matchId nur gehasht

    def test_go_kopie_importiert(self):
        """Nur die Dateien, die app.py nach go kopiert, im leeren Ordner: matches.py muss mit -I importieren."""
        import re
        import subprocess

        quelle = T.parent.parent
        liste = re.search(r'for f in \(([^)]*"matches\.py"[^)]*)\)', (quelle / "app.py").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory(dir=T) as d:
            for f in re.findall(r'"([^"]+)"', liste.group(1)):
                if f != "anchors.json":  # Nutzerdatei, nicht im Repo
                    shutil.copy(quelle / f, d)
            # run_name != __main__: nur Import, liest kein Log
            code = f"import runpy; runpy.run_path(r'{Path(d) / 'matches.py'}', run_name='probe')"
            r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)  # noqa: S603
        self.assertEqual(r.returncode, 0, r.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
