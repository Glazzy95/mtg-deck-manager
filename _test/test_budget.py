"""test_budget 1.0.0: Papier-Analyse (Regeln, Sammlung, Tausch) mit Fake-Daten, kein Netz. Start: python -I _test\\test_budget.py"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import budget  # noqa: E402
import deckbau  # noqa: E402
import preise  # noqa: E402

LEG = {"standard": True, "pioneer": True, "modern": True, "commander": True}


def kk(eur, mw=2, typ="Cre", farbe="G", ident=None, legal=None, **kw):
    return {
        "eur": eur,
        "mw": mw,
        "typ": typ,
        "farbe": farbe,
        "ident": farbe if ident is None else ident,
        "legal": legal or dict(LEG),
        "kosten": "1G" if typ == "Cre" else "",
        **kw,
    }


KAND = {
    "X": kk(10.0),
    "Y": kk(0.5),
    "Z": kk(0.1, 3),
    "W": kk(0.2, 5),
    "Rot": kk(0.05, farbe="R"),
    "Alt": kk(0.05, legal=dict(LEG, pioneer=False)),
    "Forest": kk(0.05, 0, "Land"),
}
# papierdb: Standard-Karten plus Dual (Land, 8 EUR) und Commander
KARTEN = {c: {**v, "papier": True, "kmd": False, "partner": None, "max": 4} for c, v in KAND.items()}
KARTEN["Forest"]["max"] = "x"
KARTEN["Dual"] = {**kk(8.0, 0, "Land"), "papier": True, "kmd": False, "partner": None, "max": 4}
KARTEN["Boss"] = {**kk(5.0, 4, farbe="G"), "papier": True, "kmd": True, "partner": None, "max": 1}
PREISE = {c: {"eur": v["eur"]} for c, v in KARTEN.items()}
KAND["Wisdom"] = kk(0.5, farbe="U")  # nur in papier_standard, nicht in papierdb


def a(roh, fmt="Standard", besitz=None, budget_eur=30, tausch=True):
    return budget.analyse(
        roh,
        fmt,
        budget=tausch,
        modus="papier",
        budget_eur=budget_eur,
        neu_laden=False,
        karten=KARTEN,
        besitz=besitz or {},
    )


class Papier(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.alt = preise.lesen, preise.standard
        preise.lesen = lambda: {"stand": "t", "budget_eur": 100, "karten": PREISE}
        preise.standard = lambda: {"karten": KAND}

    @classmethod
    def tearDownClass(cls):
        preise.lesen, preise.standard = cls.alt

    ROH = "Deck\n4 X\n4 Dual\n52 Forest\n"

    def test_ohne_tausch(self):
        r = a(self.ROH, tausch=False, budget_eur=100)
        self.assertEqual(r["summe_eur"], 4 * 10 + 4 * 8 + 52 * 0.05)
        self.assertEqual(r["fehlt_eur"], 72.0)  # Forest = Basisland, gehoert immer
        self.assertFalse(r["ueber"])
        self.assertIsNone(r["text"])
        self.assertEqual((r["fehler"], r["kommandeur"], r["ident"]), ([], [], ""))
        self.assertIn("Spielstärke nicht geprüft", r["hinweis_tausch"]["de"])
        self.assertIn("playing strength", r["hinweis_tausch"]["en"])
        self.assertEqual(r["hinweise"], [])

    def test_tausch_nur_fehlende(self):
        r = a(self.ROH, besitz={"X": 2, "Dual": 4}, budget_eur=5)
        _, m, s, _ = deckbau.parse_lines(r["text"].splitlines())
        self.assertEqual(m["X"] if "X" in m else 0, 2)  # 2 besessene bleiben
        self.assertEqual(m["Dual"], 4)
        self.assertEqual(sum(m.values()), 60)
        self.assertLessEqual(r["fehlt_eur"], 5)
        self.assertFalse(r["ueber"])
        g = r["getauscht"][0]
        self.assertEqual(g[:3], ["X", "Alt", 2])  # Alt: guenstigste gleiche Klasse; Eintrag mit kosten/typ
        self.assertEqual(g[4:], ["1G", "Cre"])

    def test_ueber_und_meldung(self):
        r = a("Deck\n4 Dual\n56 Forest\n", budget_eur=1)
        self.assertTrue(r["ueber"] or r["fehlt_eur"] <= 1)
        r = a("Deck\n4 Dual\n56 Forest\n", besitz={"Dual": 1}, budget_eur=0.01, tausch=False)
        self.assertEqual(r["fehlt_eur"], 24.0)
        self.assertTrue(r["ueber"])

    def test_nichts_guenstigeres(self):
        r = a("Deck\n4 Z\n56 Forest\n", budget_eur=0.01)  # Z 0.1: nur Rot (andere Farbe)/Y teurer
        self.assertTrue(r["ueber"])
        self.assertIn("Budget not enough", r["meldung"]["en"])

    def test_eigene_karten_sind_gratis_ersatz(self):
        r = a("Deck\n4 X\n56 Forest\n", besitz={"Z": 4}, budget_eur=0)
        self.assertEqual(r["fehlt_eur"], 0.0)
        self.assertIn("Z", {g[1] for g in r["getauscht"]})  # besessene Karte kostet nichts
        self.assertEqual(r["fehlt_eur"], 0.0)

    def test_besitz_doppelseitig_zaehlt(self):
        r = a(self.ROH, tausch=False, besitz={"X // Rueck": 4, "Dual": 4}, budget_eur=100)
        self.assertEqual(r["fehlt_eur"], 0.0)  # Besitz unter "X // Rueck" deckt "X"

    def test_pioneer_filter_und_hinweis(self):
        r = a("Deck\n4 X\n56 Forest\n", "Pioneer", budget_eur=0.01)
        namen = {g[1] for g in r["getauscht"]}
        self.assertNotIn("Alt", namen)  # nicht pioneer-legal
        self.assertEqual(r["hinweise"][0]["de"], "Ersatz nur aus Standard-Karten.")
        self.assertEqual(r["format"], "Pioneer")

    def test_commander(self):
        roh = "Commander\n1 Boss\n\nDeck\n1 X\n1 Y\n1 Z\n96 Forest\n"
        r = a(roh, "Commander", budget_eur=0.01)
        self.assertEqual((r["kommandeur"], r["ident"], r["fehler"]), (["Boss"], "G", []))
        _, m, s, _ = deckbau.parse_lines(r["text"].splitlines())
        self.assertTrue(r["text"].startswith("Commander\n1 Boss\n\nDeck\n"))
        self.assertEqual(s, {"Boss": 1})
        for c, n in m.items():
            if c != "Forest":
                self.assertEqual(n, 1, c)  # Singleton im Tausch
        self.assertNotIn("Rot", m)  # falsche Identitaet
        self.assertEqual(sum(m.values()) + 1, 100)
        self.assertNotIn("Boss", {g[0] for g in r["getauscht"]})  # Kommandeur bleibt

    def test_commander_fehler(self):
        r = a("Commander\n1 Boss\n\nDeck\n2 X\n96 Forest\n", "Commander", tausch=False)
        self.assertTrue(any("Singleton" in f["de"] for f in r["fehler"]))
        self.assertTrue(all(set(f) == {"de", "en"} for f in r["fehler"]))

    def test_kand_ohne_papierdb_ist_nie_stumm_legal(self):
        r = a("Commander\n1 Boss\n\nDeck\n1 Wisdom\n98 Forest\n", "Commander", tausch=False)
        self.assertTrue(any("Identität" in f["de"] for f in r["fehler"]), r["fehler"])
        self.assertEqual(r["unbekannt"], [])
        r = a("Commander\n1 Boss\n\nDeck\n1 Nix\n98 Forest\n", "Commander", tausch=False)
        self.assertEqual(r["unbekannt"], ["Nix"])

    def test_unbekannt(self):
        r = a("Deck\n4 Nix\n56 Forest\n", tausch=False)
        self.assertEqual(r["unbekannt"], ["Nix"])
        self.assertIn("unbekannt", r["hinweise"][0]["de"])
        self.assertEqual(r["ohne_preis"], ["Nix"])

    def test_text_commander_funktion(self):
        self.assertEqual(budget.text({"A": 2}, {"B": 1}, True), "Commander\n1 B\n\nDeck\n2 A")
        self.assertEqual(budget.text({"A": 2}, {"B": 1}), "Deck\n2 A\n\nSideboard\n1 B")

    def test_arena_brawl(self):
        """Brawl: kein Budget-Text und kein Tausch, Ersatz nur in der Identitaet des Kommandeurs, je Karte 1 Kopie."""

        def e(selten, typ, farbe, ident, besitz=0, kosten="1"):
            return {"seltenheit": selten, "set": "x", "nr": "1", "besitz": besitz, "kosten": kosten, "typ": typ,
                    "farbe": farbe, "ident": ident, "text": "", "legendaer": True}  # fmt: skip

        karten = {
            "Boss": e("mythic", "Cre", "U", "U", kosten="3U"),
            "Neu": e("rare", "Inst", "U", "U"),
            "Alt": e("common", "Inst", "U", "U", besitz=4),
            "Rot": e("common", "Inst", "R", "R", besitz=4),
            "Island": e("land", "Land", "", "U", 99, ""),
        }
        alt = deckbau._cache.get("Brawl"), deckbau.collection
        deckbau._cache["Brawl"] = {"format": "Brawl", "karten": karten}
        deckbau.collection = lambda: {}
        try:
            w = {"common": 9, "uncommon": 9, "rare": 0, "mythic": 9}
            roh = "# Format: Brawl\nCommander\n1 Boss\n\nDeck\n1 Neu\n98 Island\n"
            r = budget.analyse(roh, "Brawl", w, budget=True)
        finally:
            deckbau._cache["Brawl"], deckbau.collection = alt
        self.assertEqual((r["format"], r["anzahl"], r["text"]), ("Brawl", [99, 1], None))
        self.assertEqual((r["getauscht"], r["fehler"]), ([], []))
        neu = next(m for m in r["miss"] if m[0] == "Neu")
        self.assertEqual(neu[3], [("Alt", 1)])  # Rot liegt ausserhalb der Identitaet; trotz Besitz 4 nur 1 Kopie

    def test_ersatz_zaehlt_beide_schreibweisen(self):
        """Mit 3 "A-Opt" im Deck ist nur noch ein "Opt" als Ersatz erlaubt."""
        db = {"Bolt": {"typ": "Inst", "kosten": "R"}}
        pool = [("Opt", 4, "Inst", 1, set(), 0)]
        self.assertEqual(budget.kandidaten("Bolt", {"Bolt": 4, "A-Opt": 3}, set("R"), db, pool), [("Opt", 1)])
        self.assertEqual(budget.kandidaten("Bolt", {"Bolt": 4, "A-Opt": 4}, set("R"), db, pool), [])

    def test_arena_unveraendert(self):
        w = budget._syn({"Y": 4})
        r = budget.analyse("Deck\n4 X\n56 Forest\n", "Standard", w, budget=True, neu_laden=False)
        self.assertEqual(set(r), {"format", "anzahl", "fehler", "need", "wild", "ueber", "miss", "getauscht", "text"})
        self.assertEqual(r["getauscht"], [["X", "Y", 4]])

    def test_wildcard_rang(self):
        decks = [
            {"id": "a", "name": "A", "miss": {"X": ("rare", 4)}, "s": 0, "n": 0},  # X ist die letzte fehlende Karte
            {"id": "b", "name": "B", "miss": {"X": ("rare", 2), "Y": ("common", 2)}, "s": 2, "n": 2},
            {"id": "c", "name": "C", "miss": {"R": ("uncommon", 1), "Q": ("common", 1), "N": (None, 1)}},
        ]
        wild = {"common": 2, "uncommon": 1, "rare": 3, "mythic": 0}
        r = budget.wildcard_rang(decks, wild, rot={"R"})
        self.assertEqual([k["karte"] for k in r], ["X", "Q", "Y", "R"])  # N ohne Seltenheit faellt weg
        self.assertEqual(
            [k["punkte"] for k in r], [1.28, 1.0, 0.56, 0.5]
        )  # (4*1,0+1*1,125)/4; Q 1/1; Y 1,125/2; R 1/1*0,5
        self.assertEqual([k["decks"] for k in r], [2, 1, 1, 1])
        self.assertEqual(r[0]["fertig"], ["A"])
        self.assertEqual([k["reicht"] for k in r], [False, True, False, True])  # X 4>3; Q 1 von 2; Y 2>1 Rest
        self.assertEqual(len(budget.wildcard_rang(decks, wild, top=2)), 2)


if __name__ == "__main__":
    unittest.main()
