"""test_papiersammlung 1.0.0: papiersammlung.py und meta fehlt_eur mit umgelenkten Pfaden (Temp unter _test). Start: python -I _test\test_papiersammlung.py"""

import json
import shutil
import sys
import unittest
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import meta  # noqa: E402
import papierregeln  # noqa: E402
import papiersammlung as ps  # noqa: E402
import preise  # noqa: E402

TMP = HERE / "papiersammlung"
PREISE = {"stand": "2026-12-03", "karten": {"Opt": {"eur": 0.5}, "Bolt": {"eur": 2.0}}}


class T(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP, ignore_errors=True)
        (TMP / "out").mkdir(parents=True)
        (TMP / "out" / "preise.json").write_text(json.dumps(PREISE), encoding="utf-8")
        self.alt = (ps.DATEI, preise.ROOT)
        ps.DATEI, preise.ROOT = TMP / "papier_sammlung.json", TMP

    def tearDown(self):
        ps.DATEI, preise.ROOT = self.alt
        shutil.rmtree(TMP, ignore_errors=True)

    def test_leer(self):
        self.assertEqual(ps.lesen(), {"stand": None, "karten": {}})
        self.assertEqual(ps.wert(), {"wert_eur": 0.0, "ohne_preis": 0})

    def test_setzen_plus_entfernen(self):
        r = ps.setzen({"Opt": 3, "Bolt": 1})
        self.assertEqual(r["karten"], {"Bolt": 1, "Opt": 3})
        self.assertEqual(r["stand"], date.today().isoformat())
        self.assertEqual(ps.plus({"Opt": 2, "Neu": 1})["karten"]["Opt"], 5)
        self.assertEqual(ps.plus({"Opt": 5000})["karten"]["Opt"], 999)
        self.assertNotIn("Bolt", ps.setzen({"Bolt": 0})["karten"])
        self.assertNotIn("Neu", ps.setzen({"Neu": 0})["karten"])
        self.assertFalse(list(TMP.glob("*.tmp")))

    def test_wert(self):
        ps.setzen({"Opt": 4, "Bolt": 2, "Ohne": 1})
        self.assertEqual(ps.wert(), {"wert_eur": 6.0, "ohne_preis": 1})

    def test_kaputte_datei(self):
        ps.DATEI.write_text("{kaputt", encoding="utf-8")
        self.assertEqual(ps.lesen()["karten"], {})
        ps.DATEI.write_text(json.dumps({"karten": {"A": "x", "B": True, "C": 2, "D": 0}}), encoding="utf-8")
        self.assertEqual(ps.lesen()["karten"], {"C": 2})

    def test_unlesbar_wird_nicht_ueberschrieben(self):
        ps.DATEI.write_text("{kaputt", encoding="utf-8")
        for f in (ps.setzen, ps.plus):
            with self.assertRaises(ps.Unlesbar):
                f({"Opt": 1})
        self.assertEqual(ps.DATEI.read_text(encoding="utf-8"), "{kaputt")
        self.assertEqual(set(ps.Unlesbar.meldung), {"de", "en"})

    def test_lesefehler_loescht_die_sammlung_nicht(self):
        ps.setzen({"Opt": 3})
        echt, aufrufe = ps._roh, []

        def nur_einmal():  # zweites Lesen scheitert: frueher wurde daraus eine leere Sammlung gespeichert
            aufrufe.append(1)
            if len(aufrufe) > 1:
                raise PermissionError("belegt")
            return echt()

        for f, bolt in ((ps.setzen, 1), (ps.plus, 2)):
            aufrufe.clear()
            ps._roh = nur_einmal
            try:
                f({"Bolt": 1})
            finally:
                ps._roh = echt
            self.assertEqual(ps.lesen()["karten"], {"Bolt": bolt, "Opt": 3})

    def test_meta_fehlt_eur(self):
        d = TMP / "d.txt"
        d.write_text("Deck\n4 Bolt\n2 Opt\n10 Forest\n", encoding="utf-8")
        a = {"id": "d", "name": "d"}
        r = meta._eine(a, d, {}, PREISE, set(), {"Bolt": 3, "Forest": 0})
        self.assertEqual((r["eur"], r["fehlt_eur"]), (9.0, 3.0))
        self.assertIsNone(meta._eine(a, d, {}, PREISE, set())["fehlt_eur"])
        self.assertTrue(papierregeln.ist_basic("Forest"))

    def test_anzahl_vorderseite(self):
        b = {"Delver of Secrets": 1, "Delver of Secrets // Insectile Aberration": 2, "Opt": 3}
        for name in ("Delver of Secrets", "Delver of Secrets // Insectile Aberration"):
            self.assertEqual(ps.anzahl(b, name), 3)  # beide Schreibweisen zaehlen zusammen
            self.assertEqual(ps.anzahl(ps.vorn(b), name), 3)
        self.assertEqual((ps.anzahl(b, "Opt"), ps.anzahl(b, "Fehlt")), (3, 0))

    def test_einkauf(self):
        d = TMP / "decks"
        d.mkdir()
        (d / "a.txt").write_text("Deck\n4 Bolt\n2 Opt\n10 Forest\n3 Teuer\n", encoding="utf-8")
        (d / "b.txt").write_text("Deck\n2 Bolt\n4 Opt\n1 Ohne\n", encoding="utf-8")
        alt = ps.DECKS
        ps.DECKS = d
        try:
            ps.setzen({"Opt": 1})
            r = ps.einkauf(None, None)
            # Bedarf = Maximum, nicht Summe: Bolt 4, Opt 4-1=3; Basisland entfaellt; Preis fehlt -> Ende
            self.assertEqual(
                [(z["name"], z["n"]) for z in r["zeilen"]], [("Opt", 3), ("Bolt", 4), ("Ohne", 1), ("Teuer", 3)]
            )
            self.assertEqual((r["summe"], r["ohne_preis"], r["verfuegbar"]), (9.5, 2, ["a", "b"]))
            self.assertEqual([z["name"] for z in ps.einkauf(["b"], None)["zeilen"]], ["Opt", "Bolt", "Ohne"])
            r = ps.einkauf(None, 5)  # Opt 1.5, dann Bolt 8.0 passt nicht mehr: Schnitt
            self.assertEqual(([z["name"] for z in r["zeilen"]], r["summe"], r["abgeschnitten"]), (["Opt"], 1.5, 3))
            self.assertEqual(ps.g_einkauf({"decks": "../x"})[0], 400)
            self.assertEqual(ps.g_einkauf({"budget": "nan"})[0], 400)
            self.assertEqual(ps.g_einkauf({"budget": "-1"})[0], 400)
            self.assertEqual(ps.g_einkauf({"decks": "a", "budget": "10"})[0], 200)
        finally:
            ps.DECKS = alt

    def test_einkauf_a_alias(self):
        """'A-X' im Deck zaehlt wie 'X' im Besitz (wie deckbau); der Preis kommt trotzdem."""
        d = TMP / "decks"
        d.mkdir()
        (d / "a.txt").write_text("Deck\n4 A-Opt\n", encoding="utf-8")
        alt = ps.DECKS
        ps.DECKS = d
        try:
            ps.setzen({"Opt": 4})
            self.assertEqual(ps.einkauf(None, None)["zeilen"], [])
            ps.setzen({"Opt": 1})
            r = ps.einkauf(None, None)
            self.assertEqual([(z["name"], z["n"], z["eur"]) for z in r["zeilen"]], [("Opt", 3, 0.5)])
            # Audit 16: "Fire // Ice" und "Fire" sind eine Karte, angezeigt wird der volle Name
            (d / "a.txt").write_text("Deck\n2 Fire\n\nSideboard\n1 Fire // Ice\n", encoding="utf-8")
            self.assertEqual([(z["name"], z["n"]) for z in ps.einkauf(None, None)["zeilen"]], [("Fire // Ice", 3)])
        finally:
            ps.DECKS = alt

    def test_fremde_werte_bleiben_erhalten(self):
        """Eintraege ohne ganze Zahl (Handbearbeitung) bleiben beim Schreiben stehen, zaehlen aber nicht."""
        ps.DATEI.write_text(json.dumps({"karten": {"Island": "4", "Swamp": 1}}), encoding="utf-8")
        ps.plus({"Forest": 1})
        roh = json.loads(ps.DATEI.read_text(encoding="utf-8"))["karten"]
        self.assertEqual(roh, {"Island": "4", "Forest": 1, "Swamp": 1})
        self.assertEqual(ps.lesen()["karten"], {"Forest": 1, "Swamp": 1})
        ps.setzen({"Island": 0})  # explizite 0 entfernt auch den Handeintrag
        self.assertNotIn("Island", json.loads(ps.DATEI.read_text(encoding="utf-8"))["karten"])


if __name__ == "__main__":
    unittest.main()
