"""Test v2.1.0: decknamen.py (32 Farben, Schema mit Stufe/Thema/Strategie, eindeutiges Zerlegen, Tabelle der 9 Arena-Decks).
2.1.0: Schema ohne Format (Datei-ID ohne Format vorn, alte IDs mit Format zerlegen, Nummer -2 bei Kollision).
Start: python -I _test/test_decknamen.py   (schreibt nur in ein Temp-Unterverzeichnis von _test/umbenennen)
"""

import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path

T = Path(__file__).resolve().parent / "umbenennen"
sys.path.insert(0, str(T.parent.parent))
import decknamen as dn  # noqa: E402
import ergebnisse  # noqa: E402

# Alte Beispiel-IDs -> (neue Datei-ID, Anzeige); Farben aus dem alten Namen
# Schema ohne Format: die neuen IDs tragen kein "Standard-" mehr
TABELLE = {
    "Standard-Blau-Gegenzauber": ("Mono-Blue-Counterspells-Control", "Mono-Blue Counterspells - Control"),
    "Standard-Schwarz-Wrath-Kontrolle": ("Mono-Black-Wrath-Control", "Mono-Black Wrath - Control"),
    "Standard-Rot-Brenner": ("Mono-Red-Burn-Aggro", "Mono-Red Burn - Aggro"),
    "Standard-Mono-Rot-Aggro-Budget": ("Mono-Red-Aggro-Budget", "Mono-Red - Aggro - Budget"),
    "Standard-Golgari-Lifegain": ("Golgari-Lifegain-Midrange", "Golgari Lifegain - Midrange"),
    "Standard-Orzhov-Handzerstoerung": ("Orzhov-Discard-Midrange", "Orzhov Discard - Midrange"),
    "Standard-Gruul-Delirium-Budget": ("Gruul-Delirium-Midrange-Budget", "Gruul Delirium - Midrange - Budget"),
    "Standard-Izzet-Prowess": ("Izzet-Prowess-Tempo", "Izzet Prowess - Tempo"),
    "Izzet-Tempo": ("Izzet-Tempo", "Izzet - Tempo"),
}
ALLE = ["".join(c) for n in range(6) for c in itertools.combinations("WUBRG", n)]


class Farben(unittest.TestCase):
    def test_32_kombinationen(self):
        self.assertEqual(len(ALLE), 32)
        self.assertEqual(sorted(dn.FARBNAMEN), sorted(ALLE))
        for f in ALLE:
            name = dn.farbname(f)
            self.assertEqual(dn.farbname(f[::-1].lower()), name)  # Reihenfolge und Gross/Klein egal
            r = dn.bauen("Standard", f, "Test", "Tempo", False)
            self.assertTrue(r["ok"], f)
            self.assertEqual(r["id"], f"{name}-Test-Tempo")  # Schema ohne Format
            self.assertEqual(r["name"], f"{name} Test - Tempo")
            self.assertEqual(dn.bauen("Standard", name, "Test", "Tempo", False)["id"], r["id"])  # Farbname geht auch
            z = dn.zerlegen(r["id"])
            self.assertEqual(z["farbname"], name)
            self.assertEqual(z["farben_alt"], None if len(f) == 4 else f)  # welche vier, sagt der Name nicht
        self.assertEqual([k for k, v in dn.FARBNAMEN.items() if v == "4-Color"], [f for f in ALLE if len(f) == 4])
        self.assertEqual(len({dn.farbname(f) for f in ALLE}), 28)  # 32 minus 4 doppelte 4-Color
        for f, n in (("", "Colorless"), ("C", "Colorless"), ("R", "Mono-Red"), ("WUG", "Bant"), ("WUBRG", "5-Color")):
            self.assertEqual(dn.farbname(f), n)

    def test_farben_aus_liste(self):
        """Format wie editorstand: {name: {typ, farbe, ident, ...}} nur fuer Deckkarten; Arena ident == farbe."""
        karten = {
            "Shock": {"farbe": "R", "ident": "R", "typ": "Inst", "mw": 1},
            "Opt": {"farbe": "U", "ident": "U", "typ": "Inst"},
            "Steam Vents": {"farbe": "UR", "ident": "UR", "typ": "Land"},
            "Ornithopter": {"farbe": "", "ident": "", "typ": "Art/Cre"},
            "Kommandeur": {"farbe": "G", "ident": "WG", "typ": "Cre"},
        }
        self.assertEqual(dn.farben("Standard", {"Shock": 4, "Steam Vents": 4}, {"Opt": 2}, karten), "R")
        self.assertEqual(dn.farben("Standard", {"Shock": 4, "Opt": 4, "Unbekannt": 1}, {}, karten), "UR")
        self.assertEqual(dn.farben("Standard", {"Ornithopter": 4}, {}, karten), "")
        self.assertEqual(dn.farben("Commander", {"Shock": 1}, {"Kommandeur": 1}, karten), "WG")


class Schema(unittest.TestCase):
    def test_beispiele(self):
        r = dn.bauen("Commander", "UR", "Spellementals", "Tempo", False, 4)
        self.assertEqual(  # Schema ohne Format
            (r["name"], r["id"]), ("B4 - Izzet Spellementals - Tempo", "B4-Izzet-Spellementals-Tempo")
        )
        r = dn.bauen("Standard", "U", "Counterspells", "Control", False)
        self.assertEqual(r["name"], "Mono-Blue Counterspells - Control")
        r = dn.bauen("Standard", "UR", "Prowess", "tempo", False, 3)  # Strategie ohne Gross/Klein
        self.assertEqual((r["name"], r["id"]), ("P3 - Izzet Prowess - Tempo", "P3-Izzet-Prowess-Tempo"))  # ohne Format
        self.assertEqual(dn.bauen("Standard", "R", "", "Aggro", True)["name"], "Mono-Red - Aggro - Budget")
        self.assertEqual(
            dn.bauen("Standard", "R", "Burn", "Aggro", False, "P2")["id"], "P2-Mono-Red-Burn-Aggro"  # Schema ohne Format
        )

    def test_stufen_texte(self):
        self.assertEqual(set(dn.STUFEN), {"B", "P"})
        for b in dn.STUFEN.values():
            self.assertEqual(sorted(b), [1, 2, 3, 4, 5])
            self.assertTrue(all(set(x) == {"de", "en"} and x["de"] and x["en"] for x in b.values()))
        self.assertEqual(dn.STRATEGIEN, ["Aggro", "Tempo", "Midrange", "Control", "Combo", "Ramp"])

    def test_zerlegen_eindeutig(self):
        """Rundlauf bauen -> zerlegen fuer alle Formate, Farben, Stufen, Budget und heikle Themen."""
        themen = ("", "Burn", "Red-Deck-Wins", "Tempo", "Budget", "Mono-Blue", "B4", "P3", "Control-Aggro", "4-Color")
        n = 0
        for fmt in dn.FORMATE:
            for f, thema, strat, budget, stufe in itertools.product(
                ("R", "UR", "WUBR", "WUBRG", ""), themen, dn.STRATEGIEN, (False, True), (None, 1, 5)
            ):
                r = dn.bauen(fmt, f, thema, strat, budget, stufe)
                if not r["ok"]:
                    self.assertTrue(len(r["id"]) > 60, r)
                    continue
                n += 1
                self.assertTrue(ergebnisse.DECK_RE.fullmatch(r["id"]), r["id"])
                # Schema ohne Format: die ID traegt kein Format mehr (""); alte ID mit Format vorn zerlegt gleich
                erwartet = ("", dn.farbname(f), thema, strat, budget, stufe)
                for did, fm in ((r["id"], ""), (f"{fmt}-{r['id']}", fmt)):
                    z = dn.zerlegen(did)
                    self.assertEqual(
                        (z["format"], z["farbname"], z["thema"], z["strategie"], z["budget"], z["stufe"]),
                        (fm, *erwartet[1:]),
                        did,
                    )
                    self.assertEqual(dn.anzeige(did), r["name"], did)
        self.assertGreater(n, 10000)

    def test_fehler(self):
        for args in (
            ("Legacy", "R", "x", "Tempo", False),
            ("Standard", "XY", "x", "Tempo", False),
            ("Standard", None, "x", "Tempo", False),
            ("Standard", "R", "x", "", False),
            ("Standard", "R", "x", "Fun", False),
            ("Standard", "R", "x" * 31, "Tempo", False),
            ("Standard", "R", "a@b", "Tempo", False),
            ("Standard", "R", "Tel 0151 2345678", "Tempo", False),
            ("Standard", "R", "x", "Tempo", False, 6),
            ("Standard", "R", "x", "Tempo", False, True),
            ("Standard", "R", "x", "Tempo", False, "B3"),  # B nur Commander
            ("Commander", "R", "x", "Tempo", False, "P3"),  # P nicht bei Commander
            # Schema ohne Format: "ueber 60 Zeichen" geht nicht mehr (laengste ID genau 60, Test unten)
        ):
            r = dn.bauen(*args)
            self.assertFalse(r["ok"], args)
            self.assertTrue(r["fehler"] and all(set(x) == {"de", "en"} for x in r["fehler"]), args)
        self.assertIn("Commander", dn.bauen("Standard", "R", "x", "Tempo", False, "B3")["fehler"][0]["de"])
        r = dn.bauen("Standard", "R", "Schnelle Brenner  Ü/ß!", "Aggro", False)
        self.assertEqual(r["id"], "Mono-Red-Schnelle-Brenner-Uess-Aggro")  # Schema ohne Format
        r = dn.bauen("Commander", "W", "x" * 30, "Midrange", True, 4)  # laengste moegliche ID
        self.assertEqual((r["ok"], len(r["id"])), (True, 60))

    def test_vorschlagstabelle_9_decks(self):
        ids = set()
        for alt, (neu, name) in TABELLE.items():
            z = dn.zerlegen(alt)
            thema, strat, budget = dn.VORSCHLAG[alt]
            r = dn.bauen(z["format"] or "Standard", z["farben_alt"], thema, strat, budget)
            self.assertEqual((r["ok"], r["id"], r["name"]), (True, neu, name), alt)
            self.assertTrue(neu != alt or alt == "Izzet-Tempo")  # Schema ohne Format: Izzet-Tempo passt schon
            ids.add(neu.lower())
        self.assertEqual(len(ids), 9)  # keine Kollision untereinander
        self.assertEqual(set(dn.VORSCHLAG), set(TABELLE))

    def test_alte_ids(self):
        z = dn.zerlegen("Standard-Mono-Rot-Aggro-Budget")
        self.assertEqual(
            (z["format"], z["farben_alt"], z["thema"], z["strategie"], z["budget"]),
            ("Standard", "R", "", "Aggro", True),
        )
        self.assertEqual(dn.zerlegen("Pioneer-Weiss-Gruen-Tokens")["farben_alt"], "WG")
        self.assertEqual(dn.zerlegen("Standard-Meta-Mono-Rot")["farbname"], "Mono-Red")
        b4 = dn.zerlegen("Standard-B4-Dimir-Midrange")  # altes Archiv: B4 bei Standard ist keine Stufe
        self.assertEqual((b4["stufe"], b4["farbname"], b4["thema"], b4["strategie"]), (None, "Dimir", "B4", "Midrange"))
        self.assertEqual(dn.anzeige("Standard-Rot-Brenner"), "Standard Rot Brenner")  # ohne Strategie: wie bisher
        self.assertEqual(dn.anzeige("Izzet-Tempo"), "Izzet - Tempo")
        self.assertEqual(dn.anzeige("Mein_Deck-x"), "Mein Deck x")


class OhneFormat(unittest.TestCase):
    """Schema ohne Format (decknamen 2.2.0): bauen, zerlegen alt und neu, Nummer bei Kollision, Format abschneiden."""

    def test_bauen_ohne_format(self):
        for fmt in dn.FORMATE:
            r = dn.bauen(fmt, "UR", "Tempo Crabs", "Tempo", False, 3)
            st = "B3" if fmt == "Commander" else "P3"
            self.assertEqual((r["ok"], r["id"]), (True, f"{st}-Izzet-Tempo-Crabs-Tempo"), fmt)
            self.assertFalse(any(f in r["id"] for f in dn.FORMATE), r["id"])
        self.assertFalse(dn.bauen("Legacy", "UR", "", "Tempo", False)["ok"])  # Format wird weiter geprueft

    def test_zerlegen_alt_und_neu(self):
        alt, neu = dn.zerlegen("Standard-P3-Izzet-Tempo"), dn.zerlegen("P3-Izzet-Tempo")
        for z, fmt in ((alt, "Standard"), (neu, "")):
            self.assertEqual(
                (z["format"], z["stufe"], z["stufe_art"], z["farbname"], z["thema"], z["strategie"], z["nr"]),
                (fmt, 3, "P", "Izzet", "", "Tempo", None),
            )
        c = dn.zerlegen("B4-Izzet-Spellementals-Tempo")  # ohne Format: B-Stufe aus dem Buchstaben
        self.assertEqual((c["format"], c["stufe"], c["stufe_art"], c["thema"]), ("", 4, "B", "Spellementals"))
        self.assertEqual(dn.anzeige("B4-Izzet-Spellementals-Tempo"), "B4 - Izzet Spellementals - Tempo")
        for fmt in ("Explorer", "Historic", "Timeless", "Alchemy", "Pioneer", "Modern"):  # Format nie als Farbe/Thema
            z = dn.zerlegen(f"{fmt}-Mono-Blue-Counterspells-Control")
            self.assertEqual((z["format"], z["farbname"], z["thema"]), (fmt, "Mono-Blue", "Counterspells"), fmt)
        self.assertEqual(dn.zerlegen("Explorer-Player_DrewB")["thema"], "Player-DrewB")

    def test_nummer_und_eindeutig(self):
        self.assertEqual(dn.eindeutig("P3-Izzet-Tempo", set()), "P3-Izzet-Tempo")
        self.assertEqual(dn.eindeutig("P3-Izzet-Tempo", {"p3-izzet-tempo"}), "P3-Izzet-Tempo-2")
        self.assertEqual(dn.eindeutig("P3-Izzet-Tempo", {"p3-izzet-tempo", "p3-izzet-tempo-2"}), "P3-Izzet-Tempo-3")
        lang = "x" * 60
        self.assertEqual(dn.eindeutig(lang, {lang}), "x" * 58 + "-2")
        z = dn.zerlegen("P3-Izzet-Tempo-2")
        self.assertEqual((z["nr"], z["strategie"], z["stufe"]), (2, "Tempo", 3))
        self.assertEqual(dn.anzeige("P3-Izzet-Tempo-2"), "P3 - Izzet - Tempo (2)")
        self.assertEqual(dn.anzeige("Player_DrewB-2"), "Player DrewB 2")  # ohne Strategie: wie bisher
        r = dn.mit_nr(dn.bauen("Standard", "UR", "", "Tempo", False, 3), 2)
        self.assertEqual((r["id"], r["name"]), ("P3-Izzet-Tempo-2", "P3 - Izzet - Tempo (2)"))

    def test_ohne_format(self):
        self.assertEqual(dn.ohne_format("Explorer-Player_DrewB"), ("Explorer", "Player_DrewB"))
        self.assertEqual(dn.ohne_format("standard-P3-Izzet-Tempo"), ("Standard", "P3-Izzet-Tempo"))
        for did in ("P3-Izzet-Tempo", "Player_DrewB", "Standard", "Standard-", "Gladiator-Deck", "Izzet-Tempo"):
            self.assertEqual(dn.ohne_format(did), ("", did), did)


class Schrift(unittest.TestCase):
    """F-3-2/F-7-6: NFD und NFC geben dieselbe ID, Akzente werden Buchstaben, fremde Schrift wird gemeldet."""

    def test_nfd_wie_nfc(self):
        a = dn.bauen("Standard", "U", "B\u00f6se", "Control", False)
        b = dn.bauen("Standard", "U", "Bo\u0308se", "Control", False)
        self.assertEqual((a["ok"], a["id"]), (True, "Mono-Blue-Boese-Control"))
        self.assertEqual(b["id"], a["id"])

    def test_akzente(self):
        r = dn.bauen("Standard", "U", "Pokémon", "Tempo", False)
        self.assertEqual((r["ok"], r["id"], r["name"]), (True, "Mono-Blue-Pokemon-Tempo", "Mono-Blue Pokemon - Tempo"))

    def test_fremde_schrift(self):
        r = dn.bauen("Standard", "U", "Колода", "Tempo", False)
        self.assertEqual((r["ok"], r["fehler"][0]["de"]), (False, dn.FEHLER["schrift"][0]))

    def test_satzzeichen_erlaubt(self):
        r = dn.bauen("Standard", "U", "Kaya’s Ghosts", "Tempo", False)
        self.assertEqual((r["ok"], r["id"]), (True, "Mono-Blue-Kayas-Ghosts-Tempo"))

    def test_aether(self):
        r = dn.bauen("Standard", "U", "Æther", "Tempo", False)
        self.assertEqual((r["ok"], r["id"]), (True, "Mono-Blue-Aether-Tempo"))


class Vorschlag(unittest.TestCase):
    def setUp(self):
        T.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=T)
        w = Path(self.tmp.name)
        (w / "decks" / "papier").mkdir(parents=True)
        (w / "out").mkdir()
        karten = {"Shock": {"farbe": "R", "typ": "Inst"}, "Opt": {"farbe": "U", "typ": "Inst"}}
        (w / "out" / "karten_Standard.json").write_text(json.dumps({"karten": karten}), encoding="utf-8")
        deck = "# Format: Standard\nDeck\n4 Shock\n4 Opt\n20 Mountain\n"
        (w / "decks" / "Standard-Rot-Brenner.txt").write_text(deck, encoding="utf-8")
        (w / "decks" / "Historic-Rot-Brenner-Aggro.txt").write_text("# Format: Historic\n4 Shock\n", encoding="utf-8")
        (w / "decks" / "papier" / "Modern-Rot-Burn.txt").write_text("# Format: Modern\n4 Shock\n", encoding="utf-8")
        self.alt, dn.HERE = dn.HERE, w

    def tearDown(self):
        dn.HERE = self.alt
        self.tmp.cleanup()

    def test_vorschlag(self):
        v = dn.vorschlag("arena", "Standard-Rot-Brenner")  # Tabelle + Farben aus den Karten (A2): rot UND blau
        self.assertEqual(
            (v["id"], v["name"], v["farben"], v["ok"]), ("Izzet-Burn-Aggro", "Izzet Burn - Aggro", "UR", True)
        )  # Schema ohne Format
        self.assertEqual((v["thema"], v["strategie"], v["stufe"]), ("Burn", "Aggro", None))
        h = dn.vorschlag("arena", "Historic-Rot-Brenner-Aggro")  # keine Kartendaten: Farben aus dem Namen
        self.assertEqual((h["id"], h["format"]), ("Mono-Red-Brenner-Aggro", "Historic"))  # Schema ohne Format
        p = dn.vorschlag("papier", "Modern-Rot-Burn")  # ohne Strategie: Vorschlag nicht ok, Nutzer waehlt
        self.assertEqual((p["ok"], p["thema"], p["strategie"]), (False, "Burn", ""))
        for modus, did in (("arena", "../app"), ("arena", "Fehlt"), ("xyz", "Standard-Rot-Brenner"), ("arena", None)):
            self.assertFalse(dn.vorschlag(modus, did)["ok"], did)


if __name__ == "__main__":
    unittest.main()
