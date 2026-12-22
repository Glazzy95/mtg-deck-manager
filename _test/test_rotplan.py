"""Test rotplan v1.1.0: Status ok/geschwaecht/kaputt mit Fake-Datenbank, Abgleich mit seite_bauen-Regel.
Start: python -I _test\test_rotplan.py
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import deckbau  # noqa: E402
import papierregeln  # noqa: E402
import rotplan  # noqa: E402


def k(sets, rar="common", farbe="R", kosten="1R", besitz=0):
    return {"sets": sets, "seltenheit": rar, "farbe": farbe, "kosten": kosten, "typ": "Cre", "besitz": besitz}


DB = {
    "Alt A": k(["WOE"]),
    "Alt B": k(["OTJ", "WOE"]),
    "Neu Eigen": k(["TRK"], besitz=4),
    "Neu Kauf": k(["TRK"], rar="rare"),
    "Neu Mix": k(["OTJ", "TRK"]),  # auch in nicht rotierendem Set -> rotiert nicht
}
ROT = {"sets": ["woe", "OTJ"], "wann": {"de": "x", "en": "x"}}


class Rot(unittest.TestCase):
    def lauf(self, deckzeilen, modus="arena", db=None):
        (HERE / "rotplan").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=HERE / "rotplan") as tmp:
            ordner = Path(tmp)
            (ordner / "t.txt").write_text("\n".join(deckzeilen), encoding="utf-8")
            r = rotplan.rotation(modus, ordner=ordner, rot=ROT, db=db or DB)
        return r["decks"][0]

    def test_status(self):
        self.assertEqual(self.lauf(["4 Neu Eigen"])["status"], "ok")
        d = self.lauf(["1 Neu Eigen", "2 Alt A"])
        self.assertEqual(d["status"], "geschwaecht")
        self.assertEqual(d["rotierend"], [["Alt A", 2]])
        self.assertEqual(d["ersatz"][0][1][0], ["Neu Eigen", "own"])
        self.assertIn(["Neu Kauf", "rare"], d["ersatz"][0][1])  # craftbar nach eigenen

    def test_kaputt_viele_kopien(self):
        self.assertEqual(self.lauf(["4 Alt A", "4 Alt B"])["status"], "geschwaecht")  # 8 Kopien
        self.assertEqual(self.lauf(["4 Alt A", "4 Alt B", "1 Alt A"])["status"], "kaputt")  # 9 Kopien

    def test_kaputt_ohne_ersatz(self):
        db = {"Alt A": k(["WOE"], kosten="6RR")}
        self.assertEqual(self.lauf(["1 Alt A"], db=db)["status"], "kaputt")

    def test_mix_rotiert_nicht(self):
        self.assertEqual(self.lauf(["4 Neu Mix"])["rotierend"], [])

    def test_papier_ordner_cache_modus(self):
        """Papier liest decks/papier, nur Standard; unbekannte Karten rotieren nicht, geben Hinweis; Cache je Modus."""
        (HERE / "rotplan").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=HERE / "rotplan") as tmp:
            o = Path(tmp)
            (o / "s.txt").write_text("# Format: Standard\n2 Alt A\n1 Unbekannt X\n", encoding="utf-8")
            (o / "m.txt").write_text("# Format: Modern\n2 Alt A\n", encoding="utf-8")
            r = rotplan.rotation("papier", ordner=o, rot=ROT, db=DB)
            self.assertEqual([d["id"] for d in r["decks"]], ["s"])  # Modern-Deck fehlt
            d = r["decks"][0]
            self.assertEqual(d["rotierend"], [["Alt A", 2]])
            self.assertIn("1", d["hinweis"]["de"])
            leer = Path(tmp) / "leer"
            leer.mkdir()
            self.assertEqual(rotplan.rotation("papier", ordner=leer, rot=ROT, db=DB)["decks"], [])
        a = rotplan.rotation("arena")
        p1 = rotplan.rotation("papier")  # echter Ordner decks/papier, ggf. leer
        self.assertIs(rotplan.rotation("arena"), a)  # Cache Arena bleibt trotz Papier-Aufruf
        self.assertIsNot(a, p1)
        self.assertEqual(set(rotplan._cache), {"arena", "papier"})

    def test_papier_nichtbasisland_ersatz(self):
        """B8: rotierendes Nichtbasisland ohne papier_standard-Eintrag bekommt ein Basisland, Deck nicht kaputt."""
        db = {
            **DB,
            "Alt Land": {**k(["WOE"], farbe="", kosten=""), "typ": "Land"},
            "Mountain": {**k(["TRK"]), "typ": "Land"},
        }
        alt = rotplan.preise.standard
        try:
            rotplan.preise.standard = lambda: {
                "karten": {"Mountain": {"typ": "Land", "mw": 0, "farbe": "", "eur": 0.0}}
            }
            d = self.lauf(["# Format: Standard", "1 Alt Land", "3 Neu Kauf"], modus="papier", db=db)
        finally:
            rotplan.preise.standard = alt
        self.assertEqual(d["rotierend"], [["Alt Land", 1]])
        self.assertEqual(d["status"], "geschwaecht")
        self.assertEqual(d["ersatz"][0][1][0][0], "Mountain")

    def test_arena_format_und_unbekannt(self):
        """F-3-3: Arena-Historic-Deck fehlt in der Liste; Standard-Deck mit unbekannter Karte bleibt, mit Hinweis."""
        (HERE / "rotplan").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=HERE / "rotplan") as tmp:
            o = Path(tmp)
            (o / "h.txt").write_text("# Format: Historic\n1 Alt A\n", encoding="utf-8")
            (o / "s.txt").write_text("# Format: Standard\n2 Alt A\n1 Unbekannt X\n", encoding="utf-8")
            r = rotplan.rotation("arena", ordner=o, rot=ROT, db=DB)
        self.assertEqual([d["id"] for d in r["decks"]], ["s"])
        d = r["decks"][0]
        self.assertEqual(d["rotierend"], [["Alt A", 2]])
        self.assertIn("1", d["hinweis"]["de"])

    def test_wie_seite_bauen(self):
        """Echte Decks: gleiche Regel wie d['rotiert'] (alle Standard-Drucke in rotierenden Sets)."""
        rot = json.loads((HERE.parent / "rotation.json").read_text(encoding="utf-8"))
        rs = {s.upper() for s in rot["sets"]}
        std = deckbau.kartendb("Standard")["karten"]
        r = rotplan.rotation("arena")
        self.assertEqual(r["sets"], sorted(rs))
        self.assertTrue(r["decks"])
        for d in r["decks"]:
            _f, main, side, _ = deckbau.parse(str(HERE.parent / "decks" / (d["id"] + ".txt")))
            karten = [c for t in (main, side) for c in t if not papierregeln.ist_basic(c)]
            erwartet = sorted(
                c for c in set(karten) if std.get(c, {}).get("sets") and {s.upper() for s in std[c]["sets"]} <= rs
            )
            self.assertEqual([c for c, _ in d["rotierend"]], erwartet, d["id"])
            self.assertIn(d["status"], ("ok", "geschwaecht", "kaputt"))


if __name__ == "__main__":
    unittest.main()
