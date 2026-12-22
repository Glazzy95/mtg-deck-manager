"""Test v1.0.0: app.deck_speichern (neu, Namenskonflikt, Ueberschreiben mit Verlauf) + kartendb.formats-Rueckfall + atomares Schreiben.
Alles in einem Temp-Ordner unter _test/speichern. Start: python -I _test/test_speichern.py
"""

import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

T = Path(__file__).resolve().parent / "speichern"
sys.path.insert(0, str(T.parent.parent))
import app  # noqa: E402
import kartendb  # noqa: E402
import verlauf  # noqa: E402

logging.getLogger().removeHandler(app._h)  # Test schreibt nicht in das echte app.log
app._h.close()


class Speichern(unittest.TestCase):
    def setUp(self):
        T.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=T)
        self.w = Path(self.tmp.name)
        (self.w / "decks").mkdir()
        self.alt = (app.HERE, verlauf.BASIS, app.run, app.bauen)
        app.HERE, verlauf.BASIS = str(self.w), self.w / "decks"
        app.run = lambda cmd, timeout=600: (0, "ok")
        app.bauen = lambda quelle, nur_seite=False: (True, [])

    def tearDown(self):
        app.HERE, verlauf.BASIS, app.run, app.bauen = self.alt
        self.tmp.cleanup()

    def test_leeres_deck_abgelehnt(self):
        for text in ("Deck\n", "# Format: Standard\nDeck\n\nSideboard\n2 Opt\n", "nur Text"):
            ok, teile, did = app.deck_speichern({"name": "Leer", "format": "Standard", "text": text})
            self.assertFalse(ok, text)
            self.assertIsNone(did)
            self.assertIn("Keine Karten", teile[0][2])
        self.assertFalse((self.w / "decks" / "Leer.txt").exists())

    def test_name_und_menge(self):
        """Name null, Zahl, Liste oder fremde Schrift, Anzahl mit 5000 Stellen: abgelehnt, keine Datei."""
        for name in (None, 5, ["x"], "Колода"):
            ok, teile, did = app.deck_speichern({"name": name, "format": "Standard", "text": "4 Opt\n"})
            self.assertEqual((ok, did), (False, None), name)
        self.assertEqual(teile[0][2], app.papierdecks.NAME_SCHRIFT)
        self.assertEqual(list((self.w / "decks").iterdir()), [])
        ok, teile, did = app.deck_speichern({"name": "Gross", "format": "Standard", "text": "9" * 5000 + " Island\n4 Opt\n"})
        self.assertEqual((ok, did, teile[0][2]), (False, None, app.deckbau.MENGE_ZU_GROSS))
        self.assertEqual(list((self.w / "decks").iterdir()), [])

    def test_seite_veraltet(self):
        """Nach einem Update baut der Start die Seite neu: neue ui\\*.js mit alter Seite waeren kaputt."""
        self.assertTrue(app.seite_veraltet())  # beide fehlen
        vorlage, seite = self.w / "spielweise.template.html", self.w / "spielweise.html"
        vorlage.write_bytes(b"neu")
        seite.write_bytes(b"alte Seite ohne Kennung")
        self.assertTrue(app.seite_veraltet())
        seite.write_bytes(b"Seite<!-- " + app.hashlib.sha256(b"neu").hexdigest().encode() + b" -->\n")
        self.assertFalse(app.seite_veraltet())
        vorlage.write_bytes(b"neuer")
        self.assertTrue(app.seite_veraltet())

    def test_regelfehler_je_sprache(self):
        """Die CLI schreibt "FEHLER: de<Tab>en"; die Oberflaeche bekommt beide Sprachen getrennt, auch bei " / " im Namen."""
        app.run = lambda cmd, timeout=600: (1, "FEHLER: X / Y nicht legal\tX / Y not legal\nFEHLER: Budget rare: 5 > 1")
        _, teile, did = app.deck_speichern({"name": "Regel", "format": "Standard", "text": "4 Opt\n"})
        self.assertTrue(did)
        self.assertEqual(
            teile[0][1:], [False, {"de": "X / Y nicht legal\nBudget rare: 5 > 1", "en": "X / Y not legal\nBudget rare: 5 > 1"}]
        )

    def test_sync_reihenfolge_und_fehlende_daten(self):
        """#10: Exit 2 (Wildcards, Sammlung oder Kartenliste fehlt) ist kein Deckfehler. Matches erst nach kartendb."""
        for did in ("Gut", "Ohne", "Kaputt"):
            (self.w / "decks" / f"{did}.txt").write_text("4 Opt\n", encoding="utf-8")
        rc, folge = {"Gut": 3, "Ohne": 2, "Kaputt": 1}, []

        def run(cmd, timeout=600):
            folge.append(cmd[-1] if "deckbau.py" in cmd else next(x for x in cmd if x.endswith(".py")))
            return rc.get(cmd[-1], 0), ""

        app.run = run
        with (
            mock.patch.object(app.sync, "sammlung", lambda _q: (True, "ok")),
            mock.patch.object(app.sync, "wildcards_aus_sammlung", lambda: ("Wildcards", True, "")),
            mock.patch.object(app.sync, "matches_holen", lambda _q: folge.append("matches") or ("Matches", True, "")),
        ):
            ok, teile = app.sync.bauen("neo")
            self.assertEqual(folge, ["kartendb.py", "matches", "Gut", "Kaputt", "Ohne", "seite_bauen.py"])
            self.assertFalse(ok)
            text = next(t for t in teile if t[0] == "Decks")[2]
            self.assertTrue(text["de"].endswith("Fehler: Kaputt"), text)
            self.assertIn("1 of them incompletely", text["en"])
            rc["Kaputt"] = 0
            self.assertTrue(app.sync.bauen("")[0])

    def test_speichern_konflikt_ueberschreiben(self):
        d = {"name": "Testdeck", "format": "Standard", "text": "4 Opt\n"}
        ok, _, did = app.deck_speichern(d)
        self.assertTrue(ok and did)
        datei = self.w / "decks" / f"{did}.txt"
        self.assertEqual(datei.read_text(encoding="utf-8"), "# Format: Standard\n4 Opt\n")
        ok, teile, did2 = app.deck_speichern({**d, "text": "4 Bolt\n"})  # gleicher Name ohne ueberschreiben
        self.assertFalse(ok)
        self.assertIsNone(did2)
        self.assertIn("gibt es schon", teile[0][2]["de"])
        self.assertIn("already exists", teile[0][2]["en"])
        self.assertIn("Opt", datei.read_text(encoding="utf-8"))
        ok, _, _ = app.deck_speichern({**d, "text": "4 Bolt\n", "ueberschreiben": True})
        self.assertTrue(ok)
        self.assertIn("Bolt", datei.read_text(encoding="utf-8"))
        alt = list((self.w / "decks" / "verlauf" / did).glob("*.txt"))
        self.assertEqual(len(alt), 1)
        self.assertIn("Opt", alt[0].read_text(encoding="utf-8"))
        self.assertFalse(list((self.w / "decks").glob("*.tmp")))  # atomar: kein Rest

    def test_gesperrte_datei_speichert_trotzdem(self):
        """F-1-1: kurz gesperrte Deckdatei (Windows) -> Speichern gelingt, kein .tmp-Rest."""
        echt, n = os.replace, [0]

        def gesperrt(a, b):
            if str(b).endswith(".txt") and n[0] == 0:
                n[0] += 1
                raise PermissionError("gesperrt")
            return echt(a, b)

        with mock.patch("os.replace", gesperrt):
            ok, _, did = app.deck_speichern({"name": "Gesperrt", "format": "Standard", "text": "4 Opt\n"})
        self.assertEqual((ok, did, n[0]), (True, "Gesperrt", 1))
        self.assertEqual((self.w / "decks" / "Gesperrt.txt").read_text(encoding="utf-8"), "# Format: Standard\n4 Opt\n")
        self.assertFalse(list((self.w / "decks").glob("*.tmp")))

    def test_stand_zweites_fenster(self):
        d = {"name": "Testdeck", "format": "Standard", "text": "4 Opt\n"}
        did = app.deck_speichern(d)[2]
        datei = self.w / "decks" / f"{did}.txt"
        neu = {**d, "text": "4 Bolt\n", "ueberschreiben": True}
        ok, teile, did2 = app.deck_speichern({**neu, "stand": "2000-01-01T00:00:00"})
        self.assertEqual((ok, did2), (False, None))
        self.assertIn("anderen Fenster", teile[0][2]["de"])
        self.assertIn("Opt", datei.read_text(encoding="utf-8"))
        self.assertEqual(app.deck_speichern({**neu, "stand": app.deck_stand(d, did)})[2], did)
        datei.unlink()  # anderswo geloescht
        self.assertIsNone(app.deck_speichern({**neu, "stand": "2000-01-01T00:00:00"})[2])
        self.assertFalse(datei.exists())

    def test_json_lesen_kaputt(self):
        (self.w / "x.json").write_text("{kaputt", encoding="utf-8")
        with self.assertRaises(app.DatenKaputt) as ctx:
            app.json_lesen("x.json", {"leer": 1})
        self.assertEqual(ctx.exception.name, "x.json")
        self.assertEqual(app.json_lesen("fehlt.json", {"leer": 1}), {"leer": 1})
        (self.w / "y.json").write_text('{"a": 2}', encoding="utf-8")
        self.assertEqual(app.json_lesen("y.json", {}), {"a": 2})


class Formate(unittest.TestCase):
    def setUp(self):
        T.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=T)
        self.w = Path(self.tmp.name)
        self.alt = (kartendb.LOG, kartendb.LOG_PREV)
        kartendb.LOG, kartendb.LOG_PREV = str(self.w / "Player.log"), str(self.w / "Player-prev.log")

    def tearDown(self):
        kartendb.LOG, kartendb.LOG_PREV = self.alt
        self.tmp.cleanup()

    def test_prev_rueckfall_und_meldung(self):
        block = {"Formats": [{"name": "Standard", "legalSets": ["FDN"], "bannedTitleIds": [7]}]}
        (self.w / "Player.log").write_text("nichts hier\n", encoding="utf-8")
        with self.assertRaises(SystemExit) as r:
            kartendb.formats()
        self.assertIn(" / ", str(r.exception))  # DE / EN, kein Traceback
        (self.w / "Player-prev.log").write_text("<== GetFormats(1)\n" + json.dumps(block), encoding="utf-8")
        fm, quelle = kartendb.formats()
        self.assertEqual(fm["Standard"], ({"FDN"}, {7}, set()))  # 3. Feld: allowedTitleIds (kartendb 0.4.0)
        self.assertTrue(quelle.endswith("Player-prev.log"))


if __name__ == "__main__":
    unittest.main()
