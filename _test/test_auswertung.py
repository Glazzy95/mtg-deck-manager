"""Test v1.0.0 der Auswertung (auswertung.py, routen_auswertung.py): Gruppen, Zaehlung, Randfaelle. Schreibt nichts.
Start: python -I _test\test_auswertung.py
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import auswertung as a  # noqa: E402
import decknamen  # noqa: E402
import auswertung as routen_auswertung  # noqa: E402  Backend-Umbau: Route aus routen_auswertung.py

DATEN = {
    "Standard-P3-Izzet-Prowess-Tempo": [["2026-11-30", "S"], ["2026-12-01", "S"], ["2026-12-02", "N"]],
    "Standard-P2-Mono-Red-Aggro-Budget": [["2026-12-02", "N"]],
    "Commander-B3-Simic-Ramp": [["2026-12-03", "S", {"g": "farben:WU", "q": "log", "ev": "Ladder"}]],
    "Alte-Id": [["2027-01-01", "S"]],
    "leer": [],
    "kaputt": "kein-liste",
    "komisch": [["2026-12-04", "X"], ["2026-12-04"], "x", None],
}


class Auswertung(unittest.TestCase):
    def setUp(self):
        self.r = a.gruppieren(DATEN, decknamen.zerlegen)

    def test_gesamt(self):
        self.assertEqual(self.r["gesamt"], [4, 6])

    def test_stufe_mit_commander_bracket(self):
        s = {x["k"]: (x["s"], x["n"]) for x in self.r["stufe"]}
        self.assertEqual(s["P3"], (2, 3))
        self.assertEqual(s["P2"], (0, 1))
        self.assertEqual(s["B3"], (1, 1))
        self.assertEqual(s[a.OHNE], (1, 1))
        o = next(x for x in self.r["stufe"] if x["k"] == a.OHNE)
        self.assertEqual(o["name"], {"de": "ohne Stufe", "en": "no tier"})
        self.assertNotIn("name", next(x for x in self.r["stufe"] if x["k"] == "P3"))

    def test_strategie_und_farbe(self):
        st = {x["k"]: x["n"] for x in self.r["strategie"]}
        self.assertEqual(st["Tempo"], 3)
        fb = {x["k"]: x["n"] for x in self.r["farbe"]}
        self.assertEqual(fb["Izzet"], 3)

    def test_monat_sortiert(self):
        keys = [x["k"] for x in self.r["monat"]]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(keys, ["2026-11", "2026-12", "2027-01"])

    def test_quote_ungerundet(self):
        """Nur die Anzeige rundet: 0,3346 darf nicht erst 0,335 und dann 34 % werden."""
        p3 = next(x for x in self.r["stufe"] if x["k"] == "P3")
        self.assertEqual(p3["quote"], 2 / 3)

    def test_freitext_nicht_im_ergebnis(self):
        text = str(self.r)
        self.assertNotIn("Ladder", text)
        self.assertNotIn("farben:WU", text)

    def test_leer(self):
        r = a.gruppieren({}, decknamen.zerlegen)
        self.assertEqual(r["gesamt"], [0, 0])
        self.assertEqual(r["stufe"], [])

    def test_sortierung_nach_spielen(self):
        n = [x["n"] for x in self.r["strategie"]]
        self.assertEqual(n, sorted(n, reverse=True))

    def test_route(self):
        self.assertEqual(routen_auswertung.g_auswertung({"modus": "x"})[0], 400)
        self.assertEqual(routen_auswertung.g_auswertung({"modus": "../x"})[0], 400)
        code, out = routen_auswertung.g_auswertung({"modus": "arena"})
        self.assertEqual(code, 200)
        self.assertIn("gesamt", out)

    def test_selbsttests(self):
        a.selbsttest()
        routen_auswertung.selbsttest()


if __name__ == "__main__":
    unittest.main()
