"""test_papierregeln 1.0.0: Regeln der Papier-Formate mit Fake-Kartendaten (kein Netz). Start: python -I _test\test_papierregeln.py"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import papierregeln as pr  # noqa: E402


def k(ident="", legal=True, **kw):
    f = {"standard": legal, "pioneer": legal, "modern": legal, "commander": legal}
    return {"ident": ident, "legal": f, "papier": True, "kmd": False, "partner": None, "max": 4, **kw}


KARTEN = {
    "Opt": k("U"),
    "Bolt": k("R"),
    "Banned": k("", legal=False),
    "Digital": k("", papier=False),
    "Swamp": k(max="x"),
    "Rats": k("B", max="x"),
    "Dwarves": k("R", max=7),
    "Atraxa": k("WUBG", kmd=True),
    "Tymna": k("WB", kmd=True, partner="partner"),
    "Thrasios": k("GU", kmd=True, partner="partner"),
    "Wilson": k("G", kmd=True, partner="wahl_bg"),
    "Hold": k("R", partner="background"),
    "Pir": k("G", kmd=True, partner="mit:Toothy"),
    "Toothy": k("U", kmd=True, partner="mit:Pir"),
    "Doc": k("U", kmd=True, partner="timelord"),
    "Companion": k("W", kmd=True, partner="doctor"),
    "Solo": k("W", kmd=True),
    "Rot": k("R", kmd=True),
    "Wortlos": k("", kmd=False),
}


def deck(fmt, n_main, **extra):
    return fmt, {"Opt": n_main, **extra}


def texte(f):
    return " | ".join(x["de"] for x in f)


class Regeln(unittest.TestCase):
    def test_standard_gueltig(self):
        for fmt in ("Standard", "Pioneer", "Modern"):
            f, i = pr.pruefen(fmt, {"Opt": 4, "Swamp": 56}, {"Bolt": 4}, KARTEN)
            self.assertEqual((f, i), ([], {"kommandeur": [], "ident": ""}), fmt)

    def test_standard_ungueltig(self):
        f, _ = pr.pruefen("Modern", {"Opt": 3, "Bolt": 2, "Banned": 1, "Digital": 1, "Swamp": 50}, {"Opt": 2}, KARTEN)
        t = texte(f)
        self.assertIn("Opt: 5 Kopien", t)  # Main + Side
        self.assertIn("Banned ist in Modern nicht legal", t)
        self.assertIn("Digital gibt es nicht als Papierkarte", t)
        self.assertIn("Main hat 57", t)
        f, _ = pr.pruefen("Standard", {"Swamp": 60}, {"Swamp": 16}, KARTEN)
        self.assertIn("Sideboard hat 16", texte(f))
        self.assertTrue(all(x["de"] and x["en"] for x in f))

    def test_max_x_und_sieben(self):
        f, _ = pr.pruefen("Standard", {"Rats": 40, "Dwarves": 7, "Swamp": 13}, {}, KARTEN)
        self.assertEqual(f, [])
        f, _ = pr.pruefen("Standard", {"Rats": 40, "Dwarves": 8, "Swamp": 12}, {}, KARTEN)
        self.assertEqual(texte(f), "Dwarves: 8 Kopien, höchstens 7.")

    def test_unbekannt_kein_fehler(self):
        f, _ = pr.pruefen("Standard", {"Nix": 4, "Swamp": 56}, {}, KARTEN)
        self.assertEqual(f, [])

    def test_unbekannt_auch_bei_vielen_kopien(self):
        """Karte ohne Daten (z. B. offline): keine Kopiezahl-Meldung, auch nicht in Commander."""
        f, _ = pr.pruefen("Standard", {"Relentless Rats": 10, "Swamp": 50}, {}, KARTEN)
        self.assertEqual(f, [])
        f, _ = self.cmd(["Rot"], {"Nix": 2})
        self.assertEqual(f, [])
        f, _ = pr.pruefen("Standard", {"Opt": 5, "Swamp": 55}, {}, KARTEN)
        self.assertEqual(texte(f), "Opt: 5 Kopien, höchstens 4.")  # bekannte Karte bleibt begrenzt

    def cmd(self, kmd, main_extra=None, rest=None):
        main = {"Swamp": 99 - sum((main_extra or {}).values()) - (len(kmd) - 1)} | (main_extra or {})
        return pr.pruefen("Commander", main, dict.fromkeys(kmd, 1), KARTEN)

    def test_commander_gueltig(self):
        f, i = self.cmd(["Atraxa"], {"Opt": 1})
        self.assertEqual(f, [])
        self.assertEqual(i, {"kommandeur": ["Atraxa"], "ident": "WUBG"})

    def test_partner_paar(self):
        f, i = self.cmd(["Tymna", "Thrasios"])
        self.assertEqual((f, i["ident"]), ([], "WUBG"))
        f, _ = self.cmd(["Tymna", "Atraxa"])
        self.assertIn("passen nicht als Paar", texte(f))

    def test_partner_with_und_doctor(self):
        self.assertEqual(self.cmd(["Pir", "Toothy"])[0], [])
        self.assertIn("passen nicht als Paar", texte(self.cmd(["Pir", "Thrasios"])[0]))
        self.assertIn("passen nicht als Paar", texte(self.cmd(["Tymna", "Toothy"])[0]))
        self.assertEqual(self.cmd(["Doc", "Companion"])[0], [])
        self.assertIn("passen nicht als Paar", texte(self.cmd(["Doc", "Tymna"])[0]))

    def test_background(self):
        f, i = self.cmd(["Wilson", "Hold"])
        self.assertEqual((f, i["ident"]), ([], "RG"))
        f, _ = self.cmd(["Hold", "Solo"])
        self.assertIn("passen nicht als Paar", texte(f))
        f, _ = self.cmd(["Hold"])  # Background allein
        self.assertIn("geht nur mit Choose a Background", texte(f))

    def test_falsche_identitaet(self):
        f, _ = self.cmd(["Atraxa"], {"Bolt": 1})
        self.assertEqual(texte(f), "Bolt passt nicht zur Commander-Identität.")

    def test_doppelkarte_singleton(self):
        f, _ = self.cmd(["Atraxa"], {"Opt": 2})
        self.assertEqual(texte(f), "Opt: nur 1 Kopie erlaubt (Singleton).")
        f, _ = pr.pruefen(
            "Commander", {"Swamp": 90, "Rats": 8}, {"Solo": 1, "Atraxa": 1}, KARTEN | {"Atraxa": KARTEN["Atraxa"]}
        )
        self.assertNotIn("Rats", texte(f))  # max x darf mehrfach

    def test_gleiche_karte_zwei_schreibweisen(self):
        """Audit 16: "A-Opt" und "Opt" sowie "Fire // Ice" und "Fire" sind je eine Karte und geben einen Fehler."""
        karten = KARTEN | {"A-Opt": k("U"), "Fire // Ice": k("R"), "Fire": k("R")}
        f, _ = pr.pruefen("Modern", {"Swamp": 53, "Opt": 3, "A-Opt": 1, "Fire // Ice": 3}, {"Opt": 1, "Fire": 1}, karten)
        self.assertEqual(texte(f), "A-Opt: 5 Kopien, höchstens 4.")

    def test_ohne_kmd_feld_wie_unbekannt(self):
        """B9: Eintrag ohne Feld kmd (z. B. aus mit_kand) ist kein Fehler, Paarpruefung entfaellt."""
        nur = {"Opt": {"ident": "U"}, "Tymna": KARTEN["Tymna"]}
        f, _ = pr.pruefen("Commander", {"Swamp": 98}, {"Opt": 1}, nur)
        self.assertFalse([x for x in f if "Commander sein" in x["en"]], f)
        f, _ = pr.pruefen("Commander", {"Swamp": 97}, {"Opt": 1, "Tymna": 1}, nur)
        self.assertFalse([x for x in f if "valid pair" in x["en"]], f)

    def test_commander_sieben_zwerge(self):
        f, _ = self.cmd(["Rot"], {"Dwarves": 7})
        self.assertEqual(f, [])  # Ausnahme gilt
        f, _ = self.cmd(["Rot"], {"Dwarves": 8})
        self.assertEqual(texte(f), "Dwarves: 8 Kopien, höchstens 7.")

    def test_commander_anzahl_und_legal(self):
        f, _ = pr.pruefen("Commander", {"Swamp": 98}, {"Atraxa": 1}, KARTEN)
        self.assertIn("genau 100", texte(f))
        f, _ = pr.pruefen("Commander", {"Swamp": 99}, {}, KARTEN)
        self.assertIn("Kommandozone", texte(f))
        f, _ = self.cmd(["Wortlos"])
        self.assertIn("Wortlos kann nicht Commander sein", texte(f))
        f, _ = self.cmd(["Atraxa"], {"Banned": 1})
        self.assertIn("Banned ist in Commander nicht legal", texte(f))

    def test_meldungen_gekappt(self):
        main = {f"K{i}": 5 for i in range(30)}
        f, _ = pr.pruefen("Standard", main, {}, dict.fromkeys(main, KARTEN["Opt"]))
        self.assertEqual(len(f), 21)
        self.assertTrue(f[-1]["de"].startswith("… und"))

    def test_format_unbekannt(self):
        self.assertEqual(len(pr.pruefen("Legacy", {}, {}, {})[0]), 1)


if __name__ == "__main__":
    unittest.main()
