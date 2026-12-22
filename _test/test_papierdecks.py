"""v1.0.0 Test papierdecks.py in Wegwerf-Ordnern (Speichern, Kopieren, Regelfehler, Verlauf): python -I _test\test_papierdecks.py"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER.parent))
import papierdecks as pd  # noqa: E402
import papierregeln  # noqa: E402
import verlauf  # noqa: E402

ALT = papierregeln.pruefen


class PD(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (HIER / "papierdecks").mkdir(exist_ok=True)
        cls.tmp = tempfile.TemporaryDirectory(dir=HIER / "papierdecks")
        t = Path(cls.tmp.name)
        pd.ARENA, pd.ORDNER = t, t / "papier"
        verlauf.BASIS = t

    @classmethod
    def tearDownClass(cls):
        papierregeln.pruefen = ALT
        cls.tmp.cleanup()

    def test_speichern(self):
        ok, teile, did = pd.speichern(
            {"name": "Mein Deck", "format": "Commander", "text": "Commander\n1 Atraxa\n\nDeck\n4 Opt"}
        )
        self.assertEqual((ok, did), (True, "Mein-Deck"))
        txt = (pd.ORDNER / "Mein-Deck.txt").read_text(encoding="utf-8")
        self.assertTrue(txt.startswith("# Format: Commander\n") and "Commander\n1 Atraxa" in txt)
        self.assertTrue((pd.ORDNER / "Mein-Deck.txt").is_file())
        self.assertEqual(
            pd.speichern({"name": "Mein Deck", "format": "Commander", "text": "4 Opt"})[2], None
        )  # existiert
        ok, _, did = pd.speichern({"name": "Mein Deck", "format": "Modern", "text": "4 Bolt", "ueberschreiben": True})
        self.assertTrue(ok)
        self.assertEqual(len(verlauf.liste("Mein-Deck", "papier")["versionen"]), 1)  # alte Fassung gesichert

    def test_stand_zweites_fenster(self):
        d = {"name": "Fenster", "format": "Modern", "text": "4 Opt", "ueberschreiben": True}
        pd.speichern(d)
        datei = pd.ORDNER / "Fenster.txt"
        ok, teile, did = pd.speichern({**d, "text": "4 Bolt", "stand": "2000-01-01T00:00:00"})
        self.assertEqual((ok, did), (False, None))
        self.assertIn("another window", teile[0][2]["en"])
        self.assertIn("Opt", datei.read_text(encoding="utf-8"))
        self.assertEqual(pd.speichern({**d, "text": "4 Bolt", "stand": pd.stand(datei)})[2], "Fenster")

    def test_regelfehler_als_zeile(self):
        papierregeln.pruefen = lambda *a: ([{"de": "zu wenig", "en": "too few"}], {})
        ok, teile, did = pd.speichern({"name": "Fehl", "format": "Modern", "text": "4 Opt"})
        self.assertTrue(ok and did)
        self.assertEqual(teile[1][2]["en"], "✗ too few")
        self.assertTrue((pd.ORDNER / "Fehl.txt").exists())
        papierregeln.pruefen = ALT

    def test_geraetenamen(self):
        """Windows-Geraetenamen sind keine Deck-IDs."""
        for n in ("CON", "nul", "Com1", "LPT9", "aux", "PRN"):
            self.assertEqual(pd.deck_id(n), "", n)
        self.assertEqual(pd.deck_id("Console"), "Console")
        self.assertEqual(pd.deck_id("COM10"), "COM10")
        self.assertIs(pd.papierregeln.FORMATE, papierregeln.FORMATE)

    def test_ungueltig(self):
        for d in ({"name": "x", "format": "Legacy", "text": "4 Opt"}, {"name": "../..", "format": "Modern", "text": "4 Opt"},
                  {"name": "x", "format": "Modern", "text": "  "}, {"name": "x", "format": "Modern", "text": 5}):  # fmt: skip
            self.assertIsNone(pd.speichern(d)[2], d)
        self.assertEqual(pd.kopieren("../app")[0], 404)

    def test_kopieren(self):
        for n, f in (("k1", "Standard"), ("k2", "Explorer"), ("k3", "Historic")):
            (pd.ARENA / f"{n}.txt").write_text(f"# Format: {f}\n4 Opt\n", encoding="utf-8")
        for n, f in (("k1", "Standard"), ("k2", "Pioneer"), ("k3", "Modern")):
            code, r = pd.kopieren(n)
            self.assertEqual((code, r["ok"]), (200, True))
            self.assertTrue((pd.ORDNER / f"{n}.txt").read_text(encoding="utf-8").startswith(f"# Format: {f}\n"))
        (pd.ARENA / "ansi.txt").write_bytes("# Format: Standard\r\n4 Jötun Grunt\r\n".encode("cp1252"))
        self.assertEqual(pd.kopieren("ansi")[0], 200)  # Windows-1252: Umlaut bleibt, kein Ersatzzeichen
        self.assertIn("4 Jötun Grunt", (pd.ORDNER / "ansi.txt").read_text(encoding="utf-8"))
        c, r = pd.kopieren("k1")
        self.assertEqual((c, r["id"]), (409, "k1"))
        self.assertEqual(pd.kopieren("nichtda")[0], 404)

    def test_name_und_menge(self):
        """Name als None, Zahl, Liste oder fremde Schrift, Anzahl mit 5000 Stellen: nie eine Datei."""
        for n in (None, 5, ["x"]):
            self.assertEqual(pd.deck_id(n), "", n)
            self.assertIsNone(pd.speichern({"name": n, "format": "Modern", "text": "4 Opt"})[2], n)
        self.assertFalse((pd.ORDNER / "None.txt").exists() or (pd.ORDNER / "5.txt").exists())
        ok, teile, did = pd.speichern({"name": "Колода", "format": "Modern", "text": "4 Opt"})
        self.assertEqual((ok, did, teile[0][2]), (False, None, pd.NAME_SCHRIFT))
        self.assertEqual(pd.deck_id("Колода"), "")
        self.assertEqual((pd.deck_id("Pokémon"), pd.deck_id("Bo\u0308se"), pd.deck_id("Böse")), ("Pokemon", "Boese", "Boese"))
        gross = "9" * 5000 + " Island\n4 Opt"
        self.assertEqual(pd.deckbau.parse_lines(gross.splitlines())[1], {"Opt": 4})  # kein ValueError mehr
        ok, teile, did = pd.speichern({"name": "Gross", "format": "Modern", "text": gross})
        self.assertEqual((ok, did, teile[0][2]), (False, None, pd.deckbau.MENGE_ZU_GROSS))
        self.assertFalse((pd.ORDNER / "Gross.txt").exists())

    def test_gesperrte_datei_speichert_trotzdem(self):
        """F-1-1: Zieldatei kurz gesperrt (Windows) -> Papier-Deck wird trotzdem geschrieben, kein .tmp-Rest."""
        echt, n = os.replace, [0]

        def gesperrt(a, b):
            if str(b).endswith(".txt") and n[0] == 0:
                n[0] += 1
                raise PermissionError("gesperrt")
            return echt(a, b)

        with mock.patch("os.replace", gesperrt):
            ok, _, did = pd.speichern({"name": "Gesperrt Papier", "format": "Modern", "text": "4 Opt"})
        self.assertEqual((ok, did, n[0]), (True, "Gesperrt-Papier", 1))
        self.assertTrue((pd.ORDNER / "Gesperrt-Papier.txt").read_text(encoding="utf-8").startswith("# Format: Modern\n"))
        self.assertEqual(list(pd.ORDNER.glob("*.tmp")), [])

    def test_selbsttest(self):
        pd.selbsttest()


if __name__ == "__main__":
    unittest.main()
