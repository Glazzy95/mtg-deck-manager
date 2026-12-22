"""Test v1.0.0 deck loeschen: Papierkorb (Arena + Papier), Zeitstempel, Wiederherstellen, Kollision, 400er, Ergebnisse bleiben, Listen/Vorlagen. Nur Temp unter _test.
Start: python -I _test\\test_deck_loeschen.py
"""

import json
import shutil
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402,F401  (bindet routen.A; wird unten durch ein Fake ersetzt)
import deckloeschen  # noqa: E402
import ergebnisse  # noqa: E402
import matches  # noqa: E402
import preise  # noqa: E402
import routen  # noqa: E402
import deckloeschen as rl  # noqa: E402  Backend-Umbau: Routen aus routen_loeschen.py
import sets  # noqa: E402
import umbenennen  # noqa: E402
import vorlagen  # noqa: E402

D = "Standard-Izzet-Tempo"
TEXT = "# Format: Standard\nDeck\n4 Opt\n"


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=Path(__file__).resolve().parent))
        for o in ("decks", "decks/papier"):
            (self.tmp / o).mkdir(parents=True, exist_ok=True)
            (self.tmp / o / f"{D}.txt").write_text(TEXT, encoding="utf-8")
        self.alt = ergebnisse.HERE, ergebnisse.DATEI, ergebnisse.PAPIER, umbenennen.HERE, routen.A
        ergebnisse.HERE = umbenennen.HERE = self.tmp
        ergebnisse.DATEI, ergebnisse.PAPIER = self.tmp / "ergebnisse.json", self.tmp / "ergebnisse_papier.json"
        self.calls, self.baut = [], []
        routen.A = types.SimpleNamespace(
            lock=threading.Lock(),
            PY=["py"],
            run=lambda c: self.calls.append(c) or (0, ""),
            bauen=lambda q, nur_seite=False: self.baut.append(nur_seite) or (True, [("Seite", True, "ok")]),
        )

    def tearDown(self):
        ergebnisse.HERE, ergebnisse.DATEI, ergebnisse.PAPIER, umbenennen.HERE, routen.A = self.alt
        shutil.rmtree(self.tmp, ignore_errors=True)

    def korb(self, modus):
        return self.tmp / "decks" / ("papierkorb" if modus == "arena" else "papier/papierkorb")

    def deck(self, modus):
        return self.tmp / "decks" / ("" if modus == "arena" else "papier") / f"{D}.txt"


class Loeschen(Basis):
    def test_verschiebt_beide_modi(self):
        for modus in ("arena", "papier"):
            code, r = rl.p_loeschen({"modus": modus, "deck": D})
            self.assertEqual((code, r["ok"], r["eintrag"]), (200, True, D), modus)
            self.assertFalse(self.deck(modus).exists())
            self.assertEqual((self.korb(modus) / f"{D}.txt").read_text(encoding="utf-8"), TEXT)  # Inhalt unveraendert
            self.assertFalse(ergebnisse.deck_ok(D, modus))
        self.assertEqual(self.baut, [True, True])  # Seite neu gebaut wie nach dem Speichern
        self.assertEqual(self.calls, [])  # Loeschen ruft deckbau nicht auf

    def test_listen_und_vorlagen_ignorieren_papierkorb(self):
        # ein Deck im Papierkorb ist weder Deck noch Vorlage: alle Listen lesen decks\*.txt ohne Unterordner
        rl.p_loeschen({"modus": "arena", "deck": D})
        rl.p_loeschen({"modus": "papier", "deck": D})
        self.assertEqual(list((self.tmp / "decks").glob("*.txt")), [])
        self.assertEqual(list((self.tmp / "decks" / "papier").glob("*.txt")), [])
        alt = vorlagen.HERE, vorlagen.editorstand
        vorlagen.HERE = self.tmp
        vorlagen.editorstand = type("E", (), {"stand": staticmethod(lambda m, f, t: {"farben": "", "besitz": 0, "fehlt": 0})})
        vorlagen._cache.clear()
        try:
            for modus in ("arena", "papier"):
                ids = [e["id"] for e in vorlagen.liste(modus, "Standard", "auto", None)["vorlagen"]]
                self.assertEqual([i for i in ids if D in i], [], modus)
            self.assertEqual(vorlagen._dateien("arena"), [])
        finally:
            vorlagen.HERE, vorlagen.editorstand = alt
            vorlagen._cache.clear()
        self.assertEqual(sets.deck_bedarf(self.tmp / "decks"), {})  # Kartenzaehlung / Wildcard-Bedarf
        self.assertEqual(preise._deckkarten(self.tmp), set())
        alt_h, matches.HERE = matches.HERE, self.tmp
        try:
            self.assertEqual(matches._decks(), {})
        finally:
            matches.HERE = alt_h

    def test_namenskollision_zeitstempel(self):
        rl.p_loeschen({"modus": "arena", "deck": D})
        self.deck("arena").write_text("# Format: Standard\nNeu\n", encoding="utf-8")  # gleicher Name wieder da
        code, r = rl.p_loeschen({"modus": "arena", "deck": D})
        self.assertEqual(code, 200)
        self.assertRegex(r["eintrag"], rf"{D}\.\d{{8}}-\d{{6}}(-\d+)?$")
        self.assertEqual(sorted(p.name for p in self.korb("arena").glob("*.txt")), sorted([f"{D}.txt", f"{r['eintrag']}.txt"]))
        self.assertIn("Deck\n4 Opt", (self.korb("arena") / f"{D}.txt").read_text(encoding="utf-8"))  # Altes nicht ueberschrieben
        self.assertEqual({e["id"] for e in deckloeschen.liste("arena")}, {D})
        self.assertEqual(len(deckloeschen.liste("arena")), 2)

    def test_liste_mit_falscher_kodierung(self):
        """Audit 12: eine Datei mit fremder Kodierung (ANSI) legt den Papierkorb nicht lahm."""
        o = deckloeschen.korb("arena")
        o.mkdir(parents=True, exist_ok=True)
        (o / "Ansi.txt").write_bytes("# Format: Standard\n1 Jötun Grunt\n".encode("cp1252"))
        self.assertEqual([(x["id"], x["format"]) for x in deckloeschen.liste("arena")], [("Ansi", "Standard")])

    def test_zuletzt_geloescht_zuerst(self):
        """Sortiert nach Loeschzeit, nicht nach dem alten Aenderungsdatum der Deckdatei."""
        import os

        alt = self.tmp / "decks" / "Uralt-Deck.txt"
        alt.write_text("# Format: Standard\nDeck\n4 Opt\n", encoding="utf-8")
        os.utime(alt, (1_000_000_000, 1_000_000_000))  # Datei von 2001
        rl.p_loeschen({"modus": "arena", "deck": D})
        rl.p_loeschen({"modus": "arena", "deck": "Uralt-Deck"})
        k = self.korb("arena")
        os.utime(k / f"{D}.txt", (1_700_000_000, 1_700_000_000))  # D frueher geloescht als Uralt-Deck
        self.assertEqual([e["id"] for e in deckloeschen.liste("arena")], ["Uralt-Deck", D])

    def test_ergebnisse_bleiben(self):
        daten = {D: [["2026-12-01", "S"], ["2026-12-02", "N", {"q": "hand"}]], "Anderes": [["2026-12-03", "S"]]}
        ergebnisse.DATEI.write_text(json.dumps(daten), encoding="utf-8")
        verlauf = self.tmp / "decks" / "verlauf" / D
        verlauf.mkdir(parents=True)
        (verlauf / "20261201-000000.txt").write_text("x", encoding="utf-8")
        notiz = self.tmp / "decks" / "notizen"
        notiz.mkdir()
        (notiz / f"{D}.md").write_text("Notiz", encoding="utf-8")
        vorher = ergebnisse.DATEI.read_bytes()
        rl.p_loeschen({"modus": "arena", "deck": D})
        self.assertEqual(ergebnisse.DATEI.read_bytes(), vorher)  # Datei unveraendert
        self.assertTrue((verlauf / "20261201-000000.txt").is_file() and (notiz / f"{D}.md").is_file())
        code, _ = rl.p_wiederherstellen({"modus": "arena", "eintrag": D})
        self.assertEqual(code, 200)
        self.assertEqual(ergebnisse.lesen("arena")[D][0], ["2026-12-01", "S"])  # Bilanz ist wieder da
        self.assertEqual(ergebnisse.DATEI.read_bytes(), vorher)

    def test_ungueltige_ids_400(self):
        for modus in ("arena", "papier"):
            for boese in ("../x", "..", "", None, 5, "a/b", "a\\b", "papierkorb/" + D, f"papierkorb\\{D}", "x" * 61, "Nicht-Da", D + ".txt"):
                code, r = rl.p_loeschen({"modus": modus, "deck": boese})
                self.assertEqual(code, 400, (modus, boese))
                self.assertEqual(set(r["fehler"]), {"de", "en"})
        for modus in ("x", None, "ARENA"):
            self.assertEqual(rl.p_loeschen({"modus": modus, "deck": D})[0], 400)
        self.assertTrue(self.deck("arena").is_file() and self.deck("papier").is_file())  # nichts passiert
        self.assertFalse(self.korb("arena").exists())

    def test_gesperrt(self):
        routen.A.lock.acquire()
        self.assertEqual(rl.p_loeschen({"modus": "arena", "deck": D})[0], 409)
        routen.A.lock.release()
        (self.tmp / "out").mkdir()
        (self.tmp / "out" / "umbenennen.journal.json").write_text("{}", encoding="utf-8")  # Umbenennen offen
        self.assertEqual(rl.p_loeschen({"modus": "arena", "deck": D})[0], 409)
        self.assertTrue(self.deck("arena").is_file())


class Wiederherstellen(Basis):
    def test_zurueck_und_deckbau_nur_arena(self):
        for modus in ("arena", "papier"):
            rl.p_loeschen({"modus": modus, "deck": D})
        self.calls.clear()
        code, r = rl.p_wiederherstellen({"modus": "arena", "eintrag": D})
        self.assertEqual((code, r["id"]), (200, D))
        self.assertEqual(self.calls, [["py", "deckbau.py", D]])
        self.assertEqual(rl.p_wiederherstellen({"modus": "papier", "eintrag": D})[0], 200)
        self.assertEqual(self.calls, [["py", "deckbau.py", D]])  # Papier: kein deckbau
        for modus in ("arena", "papier"):
            self.assertTrue(self.deck(modus).is_file() and ergebnisse.deck_ok(D, modus))
            self.assertEqual(deckloeschen.liste(modus), [])

    def test_kollision_ueberschreibt_nichts(self):
        rl.p_loeschen({"modus": "arena", "deck": D})
        self.deck("arena").write_text("# Format: Standard\nNeu\n", encoding="utf-8")
        code, r = rl.p_wiederherstellen({"modus": "arena", "eintrag": D})
        self.assertEqual(code, 409)
        self.assertEqual(set(r["fehler"]), {"de", "en"})
        self.assertIn("Neu", self.deck("arena").read_text(encoding="utf-8"))  # neues Deck bleibt
        self.assertTrue((self.korb("arena") / f"{D}.txt").is_file())  # Papierkorb-Datei bleibt

    def test_zeitstempel_eintrag_geht_auf_basis_id(self):
        rl.p_loeschen({"modus": "arena", "deck": D})
        self.deck("arena").write_text("# Format: Standard\nNeu\n", encoding="utf-8")
        e = rl.p_loeschen({"modus": "arena", "deck": D})[1]["eintrag"]
        code, r = rl.p_wiederherstellen({"modus": "arena", "eintrag": e})
        self.assertEqual((code, r["id"]), (200, D))
        self.assertIn("Neu", self.deck("arena").read_text(encoding="utf-8"))

    def test_ungueltig_400_fehlt_404(self):
        for boese in ("../x", "", None, "a/b", "papierkorb/" + D, "x" * 61, D + ".20261204", D + ".2026-12-04", "..\\x"):
            self.assertEqual(rl.p_wiederherstellen({"modus": "arena", "eintrag": boese})[0], 400, boese)
        self.assertEqual(rl.p_wiederherstellen({"modus": "x", "eintrag": D})[0], 400)
        self.assertEqual(rl.p_wiederherstellen({"modus": "arena", "eintrag": "Nicht-Da"})[0], 404)
        self.assertEqual(rl.p_wiederherstellen({"modus": "arena", "eintrag": D + ".20261204-101010"})[0], 404)

    def test_liste_route(self):
        self.assertEqual(rl.g_papierkorb({"modus": "arena"}), (200, {"eintraege": []}))
        rl.p_loeschen({"modus": "papier", "deck": D})
        code, r = rl.g_papierkorb({"modus": "papier"})
        e = r["eintraege"]
        self.assertEqual((code, len(e)), (200, 1))
        self.assertEqual({k: e[0][k] for k in ("eintrag", "id", "format")}, {"eintrag": D, "id": D, "format": "Standard"})
        self.assertRegex(e[0]["zeit"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")  # Loeschzeit (deckloeschen 1.1.0)
        self.assertEqual(rl.g_papierkorb({"modus": "x"})[0], 400)
        self.assertEqual(rl.g_papierkorb({})[1], {"eintraege": []})  # Standard arena
        (self.korb("papier") / "kaputt name.txt").write_text("x", encoding="utf-8")  # fremde Datei: nie gelistet
        self.assertEqual(len(rl.g_papierkorb({"modus": "papier"})[1]["eintraege"]), 1)

    def test_tabellen_in_routen(self):
        for p, f in {**rl.GET, **rl.POST}.items():
            self.assertIn(f, (routen.GET.get(p), routen.POST.get(p)))
        rl.selbsttest()


if __name__ == "__main__":
    unittest.main()
