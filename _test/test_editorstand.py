"""test_editorstand 1.0.0: Test von editorstand.py mit Fixture-Daten im Temp-Ordner; decknamen als Stub. Start: python -I _test\\test_editorstand.py"""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import deckbau  # noqa: E402
import editorstand  # noqa: E402
import papiersammlung  # noqa: E402
import preise  # noqa: E402

AUFRUFE = []


def _farben(fmt, main, side, karten):
    AUFRUFE.append((fmt, dict(main), dict(side), sorted(karten)))
    return "".join(f for f in "WUBRG" if any(f in k["farbe"] for k in karten.values()))


STUB = types.SimpleNamespace(
    farben=_farben,
    farbname=lambda f: {"UR": "Izzet", "R": "Mono-Red", "": "Colorless"}.get(f, "?"),
)


def a(kosten, typ, farbe, besitz, text=""):
    return {
        "seltenheit": "common",
        "besitz": besitz,
        "kosten": kosten,
        "typ": typ,
        "farbe": farbe,
        "text": text,
    }


ARENA = {
    "Opt": a("U", "Inst", "U", 4),
    "Shock": a("R", "Inst", "R", 1),
    "Big": a("6RR", "Cre", "R", 0),
    "Mountain": a("", "Land", "", 99),
    "Rats": a("1B", "Cre", "B", 4, "A deck can have any number of cards named Rats."),
    "Seven": a("1R", "Cre", "R", 7, "A deck can have up to seven cards named Seven."),
}


def pk(typ, farbe, ident, mw, eur, legal=("standard", "commander"), mx=4):
    return {
        "kosten": "",
        "typ": typ,
        "mw": mw,
        "farbe": farbe,
        "ident": ident,
        "legal": {f: f in legal for f in ("standard", "pioneer", "modern", "commander")},
        "max": mx,
        "eur": eur,
    }


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        r = Path(self.tmp.name)
        (r / "out").mkdir()
        self.alt = (
            deckbau.HERE,
            preise.ROOT,
            papiersammlung.DATEI,
            sys.modules.get("decknamen"),
        )
        deckbau.HERE, preise.ROOT, papiersammlung.DATEI = str(r), r, r / "sam.json"
        sys.modules["decknamen"] = STUB
        deckbau._cache.clear()
        deckbau._stand.clear()
        AUFRUFE.clear()
        (r / "out" / "karten_Standard.json").write_text(json.dumps({"karten": ARENA}), encoding="utf-8")
        std = {
            "Opt": pk("Inst", "U", "U", 1, 0.2),
            "Bolt": pk("Inst", "R", "R", 1, 0.5),
            "Big": pk("Cre", "R", "R", 8, 3.0),
            "Plains": pk("Land", "", "W", 0, 0.1, mx="x"),
            "Kmd": pk("Cre", "UR", "UR", 3, 1.0),
        }
        (r / "out" / "papier_standard.json").write_text(json.dumps({"karten": std}), encoding="utf-8")
        papiersammlung.DATEI.write_text(
            json.dumps({"stand": "x", "karten": {"Opt": 1, "Bolt": 2}}),
            encoding="utf-8",
        )

    def tearDown(self):
        deckbau.HERE, preise.ROOT, papiersammlung.DATEI, dn = self.alt
        if dn is None:
            sys.modules.pop("decknamen", None)
        else:
            sys.modules["decknamen"] = dn
        deckbau._cache.clear()
        deckbau._stand.clear()
        self.tmp.cleanup()


class Arena(Basis):
    def test_zahlen_kurve_besitz(self):
        t = "4 Opt\n2 Shock\n1 Big\n24 Mountain\n\n3 Shock\n2 Unbekannt Karte\n"
        r = editorstand.stand("arena", "Standard", t)
        self.assertEqual((r["main"], r["side"], r["ziel"], r["anzahl"]), (31, 5, 60, 31))
        self.assertEqual(r["kurve"], [0, 4 + 2, 0, 0, 0, 0, 0, 1])  # Big mw 8 -> 7+; Land nicht
        self.assertEqual(r["unbekannt"], ["Unbekannt Karte"])
        # Opt 4/4, Shock 5 gesamt aber nur 1 da, Big 0/1, Mountain frei, Unbekannt 0/2
        self.assertEqual((r["besitz"], r["fehlt"]), (4 + 1 + 0 + 24, 4 + 1 + 2))
        self.assertNotIn("fehlt_eur", r)
        self.assertEqual(r["zeilen"]["Shock"], {"n": 5, "max": 4, "ueber": True})
        self.assertEqual(r["zeilen"]["Opt"]["ueber"], False)
        self.assertEqual(r["zeilen"]["Mountain"]["max"], "x")

    def test_brawl_100_singleton(self):
        """Brawl im Editor: Ziel 100 mit Kommandeur, Kopienlimit 1, Kommandeur zaehlt als Deckkarte statt Sideboard."""
        brawl = {"Opt": dict(a("U", "Inst", "U", 4), ident="U"), "Boss": dict(a("3U", "Cre", "U", 0), ident="U"),
                 "Island": a("", "Land", "", 99)}  # fmt: skip
        (Path(deckbau.HERE) / "out" / "karten_Brawl.json").write_text(json.dumps({"karten": brawl}), encoding="utf-8")
        r = editorstand.stand("arena", "Brawl", "Commander\n1 Boss\n\nDeck\n2 Opt\n97 Island\n")
        self.assertEqual((r["ziel"], r["anzahl"], r["main"], r["side"]), (100, 100, 99, 1))
        self.assertEqual(r["zeilen"]["Opt"], {"n": 2, "max": 1, "ueber": True})
        self.assertEqual(r["zeilen"]["Island"]["max"], "x")

    def test_grenzen(self):
        z = editorstand.stand("arena", "Standard", "30 Rats\n7 Seven\n8 Seven\n")["zeilen"]
        self.assertEqual(
            (
                z["Rats"]["ueber"],
                z["Seven"]["max"],
                z["Seven"]["n"],
                z["Seven"]["ueber"],
            ),
            (False, 7, 15, True),
        )

    def test_gleiche_karte_zwei_schreibweisen(self):
        z = editorstand.stand("arena", "Standard", "3 Opt\n3 A-Opt\n2 Shock\n2 Shock // Ice\n")["zeilen"]
        self.assertEqual([z[n]["ueber"] for n in ("Opt", "A-Opt", "Shock", "Shock // Ice")], [True, True, False, False])

    def test_farben_ueber_decknamen(self):
        r = editorstand.stand("arena", "Standard", "4 Opt\n4 Shock\n")
        self.assertEqual((r["farben"], r["farbname"]), ("UR", "Izzet"))
        fmt, main, side, namen = AUFRUFE[-1]
        self.assertEqual((fmt, main, namen), ("Standard", {"Opt": 4, "Shock": 4}, ["Opt", "Shock"]))

    def test_leer_und_ohne_decknamen(self):
        r = editorstand.stand("arena", "Standard", "")
        self.assertEqual((r["main"], r["kurve"], r["zeilen"]), (0, [0] * 8, {}))
        sys.modules["decknamen"] = None  # Import schlaegt fehl wie bei fehlender Datei
        self.assertEqual(editorstand.stand("arena", "Standard", "1 Opt")["farben"], "")
        self.assertEqual(editorstand.stand("arena", "Standard", None)["main"], 0)

    def test_kartendatei_fehlt(self):
        r = editorstand.stand("arena", "Historic", "2 Opt\n")
        self.assertEqual(r["unbekannt"], ["Opt"])


class Papier(Basis):
    def test_besitz_eur(self):
        t = "4 Opt\n3 Bolt\n1 Big\n10 Plains\n"
        r = editorstand.stand("papier", "Standard", t)
        # Opt: hat 1 -> fehlt 3 (0.6); Bolt hat 2 -> fehlt 1 (0.5); Big fehlt 1 (3.0); Plains frei
        self.assertEqual((r["besitz"], r["fehlt"], r["fehlt_eur"]), (1 + 2 + 10, 3 + 1 + 1, 4.1))
        self.assertEqual(r["kurve"][1], 7)
        self.assertEqual(r["kurve"][7], 1)
        self.assertEqual(r["zeilen"]["Opt"]["max"], 4)

    def test_commander(self):
        t = "Commander\n1 Kmd\n\nDeck\n1 Opt\n2 Bolt\n30 Plains\n"
        r = editorstand.stand("papier", "Commander", t)
        self.assertEqual((r["ziel"], r["main"], r["side"], r["anzahl"]), (100, 33, 1, 34))
        self.assertEqual(
            (
                r["zeilen"]["Bolt"]["max"],
                r["zeilen"]["Bolt"]["ueber"],
                r["zeilen"]["Plains"]["max"],
            ),
            (1, True, "x"),
        )
        self.assertEqual(r["zeilen"]["Opt"]["ueber"], False)

    def test_unbekannt_basic(self):
        r = editorstand.stand("papier", "Standard", "2 Swamp\n1 Nichts Bekanntes\n")
        self.assertEqual(r["unbekannt"], ["Nichts Bekanntes"])  # Basic zaehlt nie als unbekannt
        self.assertEqual(r["zeilen"]["Swamp"]["max"], "x")


if __name__ == "__main__":
    unittest.main()
