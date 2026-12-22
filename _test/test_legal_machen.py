"""test_legal_machen 1.0.0: legal.py und POST /api/deck/legal mit Fake-Kartenlisten im Temp-Ordner. Schreibt nichts
ausserhalb des Temp-Ordners. Start: python -I _test\\test_legal_machen.py
EN: legal.py and POST /api/deck/legal against fake card lists in a temp folder; writes nothing outside it."""

import builtins
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER.parent))
import app  # noqa: E402
import deckbau  # noqa: E402
import legal  # noqa: E402
import routen  # noqa: E402


def k(selten, kosten, typ, farbe, besitz=0, text=""):
    return {"seltenheit": selten, "set": "xyz", "nr": "1", "besitz": besitz, "kosten": kosten, "typ": typ,
            "pt": "", "text": text, "farbe": farbe, "sets": ["XYZ"]}  # fmt: skip


BASIS = {c: k("land", "", "Land", "", 99) for c in ("Island", "Mountain", "Forest", "Plains", "Swamp")}
STANDARD = {
    **BASIS,
    "Shock": k("uncommon", "R", "Inst", "R", besitz=4),  # im Besitz: kommt vor den Commons
    "Bolt Neu": k("common", "R", "Inst", "R"),
    "Spark": k("common", "R", "Inst", "R"),
    "Fireball Neu": k("common", "3R", "Sorc", "R"),
    "Opt": k("common", "U", "Inst", "U", besitz=4),
    "Goblin": k("rare", "R", "Cre", "R", besitz=2),
    "Bear": k("common", "1G", "Cre", "G", besitz=4),
    "Dual Neu": k("rare", "", "Land", "", text="Dual Neu enters tapped. | {T}: Add {U} or {R}."),
    "Gate": k("common", "", "Land", "", text="{T}: Add {G} or {W}. | {2oB}: Draw a card."),
}
# Kartendaten der nicht legalen Karten stehen nur in einer groesseren Liste (wie Timeless)
TIMELESS = {
    **STANDARD,
    "Bolt Alt": k("common", "R", "Inst", "R"),
    "Canal Alt": k("rare", "", "Land", "", text="{T}: Add {U} or {R}."),
    "Grove Alt": k("rare", "", "Land", "", text="{T}: Add {G} or {B}."),
    "Weird Alt": k("rare", "2U", "Ench", "U"),
}
DECK = (
    "# Aus Arena geholt\nDeck\n4 Bolt Alt (OLD) 1\n4 Opt (XYZ) 7\n4 Canal Alt\n4 Weird Alt\n20 Island\n24 Mountain\n"
    "\nSideboard\n2 Bolt Alt\n"
)
HOST = f"127.0.0.1:{app.PORT}"


def schreiben(ordner, std, tl):
    for fmt, karten in (("Standard", std), ("Timeless", tl)):
        with open(os.path.join(ordner, "out", f"karten_{fmt}.json"), "w", encoding="utf-8") as f:
            json.dump({"format": fmt, "karten": karten}, f)
    deckbau._cache.clear()
    deckbau._stand.clear()


def zaehlen(text):
    _, m, s, _ = deckbau.parse_lines(text.splitlines())
    return m, s


def bild(pfad):
    """Dateien mit Groesse und mtime: zeigt jede Schreibaktion."""
    return sorted((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in Path(pfad).rglob("*") if p.is_file())


class LegalMachen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(dir=HIER)
        os.makedirs(os.path.join(cls.tmp, "out"))
        cls.alt_here = deckbau.HERE
        deckbau.HERE = cls.tmp  # deckbau.P und kartendb lesen dann nur aus dem Temp-Ordner
        schreiben(cls.tmp, STANDARD, TIMELESS)
        cls.srv = app.Srv(("127.0.0.1", 0), app.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        deckbau.HERE = cls.alt_here
        deckbau._cache.clear()
        deckbau._stand.clear()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def post(self, body):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        data = json.dumps(body).encode()
        c.putrequest("POST", "/api/deck/legal", skip_host=True)
        for kk, v in {"Host": HOST, "Origin": f"http://{HOST}", "Content-Type": "application/json",
                      "Content-Length": str(len(data))}.items():  # fmt: skip
            c.putheader(kk, v)
        c.endheaders(data)
        r = c.getresponse()
        j = json.loads(r.read().decode("utf-8"))
        c.close()
        return r.status, j

    def test_wird_legal_kartenzahl_bleibt(self):
        r = legal.legal_machen(DECK, "Standard")
        m, s = zaehlen(r["text"])
        self.assertTrue(r["ok"], r)
        self.assertEqual((sum(m.values()), sum(s.values())), (60, 2))
        self.assertEqual(r["anzahl"], r["vorher"])
        self.assertFalse(deckbau.check(m, s, deckbau.kartendb("Standard")), r["text"])
        self.assertTrue(r["text"].startswith("# Aus Arena geholt\nDeck\n"), r["text"])
        self.assertIn("4 Opt (XYZ) 7", r["text"])  # unveraenderte Karte behaelt ihren Druck

    def test_besitz_zuerst(self):
        r = legal.legal_machen(DECK, "Standard")
        self.assertIn(["Bolt Alt", "Shock", 4], r["getauscht"])  # Uncommon im Besitz vor Common ohne Besitz
        # Sideboard: Shock ist voll (4), dann geringste Seltenheit, bei Gleichstand der Name
        self.assertIn(["Bolt Alt", "Bolt Neu", 2], r["getauscht"])

    def test_hoechstens_vier(self):
        roh = "Deck\n3 Shock\n4 Bolt Alt\n53 Mountain\n\nSideboard\n4 Bolt Alt\n"
        r = legal.legal_machen(roh, "Standard")
        m, s = zaehlen(r["text"])
        alle = {c: m.get(c, 0) + s.get(c, 0) for c in set(m) | set(s)}
        self.assertTrue(all(n <= 4 for c, n in alle.items() if c != "Mountain"), alle)
        self.assertEqual(alle["Shock"], 4)
        self.assertEqual((sum(m.values()), sum(s.values())), (60, 4))
        self.assertTrue(r["ok"], r)

    def test_brawl(self):
        """Brawl: Singleton, Ersatz nur in der Identitaet des Kommandeurs, Kommandozone bleibt, Export mit Commander."""
        pool = {
            **BASIS,
            "Boss": dict(k("rare", "3UR", "Cre", "UR"), ident="UR", legendaer=True),
            "Shock": dict(STANDARD["Shock"], ident="R"),
            "Bolt Neu": dict(STANDARD["Bolt Neu"], ident="R"),
            "Bear": dict(STANDARD["Bear"], ident="G"),
            "Opt": dict(STANDARD["Opt"], ident="U"),
        }
        with open(os.path.join(self.tmp, "out", "karten_Brawl.json"), "w", encoding="utf-8") as f:
            json.dump({"format": "Brawl", "karten": pool}, f)
        roh = "# Format: Brawl\nCommander\n1 Boss\n\nDeck\n1 Bolt Alt\n1 Weird Alt\n1 Opt\n96 Island\n"
        r = legal.legal_machen(roh, "Brawl")
        m, s = zaehlen(r["text"])
        self.assertEqual(s, {"Boss": 1})
        self.assertTrue(r["text"].startswith("# Format: Brawl\nCommander\n1 Boss\n\nDeck\n"), r["text"])
        self.assertNotIn("Bear", m)  # Gruen ist ausserhalb der Identitaet
        self.assertTrue(all(n == 1 for c, n in m.items() if c != "Island"), m)  # Singleton
        self.assertEqual(sum(m.values()) + 1, 100)
        # Dopplung bleibt ein Fehler und darf nicht ok ergeben
        r2 = legal.legal_machen("# Format: Brawl\nCommander\n1 Boss\n\nDeck\n2 Opt\n97 Island\n", "Brawl")
        self.assertFalse(r2["ok"], r2)
        self.assertTrue(any("Singleton" in e["de"] for e in r2["fehler"]), r2)

    def test_land_wird_land(self):
        r = legal.legal_machen(DECK, "Standard")
        self.assertIn(["Canal Alt", "Dual Neu", 4], r["getauscht"])
        # kein legales Land der Deckfarben (Gate macht W): Basislaender nach Farbanteil
        roh = "Deck\n4 Bear\n4 Grove Alt\n52 Forest\n"
        r2 = legal.legal_machen(roh, "Standard")
        self.assertEqual(r2["getauscht"], [["Grove Alt", "Forest", 4]])
        self.assertEqual(zaehlen(r2["text"])[0]["Forest"], 56)

    def test_ohne_ersatz_entfernt_und_aufgefuellt(self):
        r = legal.legal_machen(DECK, "Standard")
        self.assertEqual(r["entfernt"], [["Weird Alt", 4]])
        self.assertEqual(r["aufgefuellt"], 4)
        m, _ = zaehlen(r["text"])
        self.assertNotIn("Weird Alt", m)
        self.assertEqual(m["Island"] + m["Mountain"], 48)  # 44 + 4 nach Farbanteil
        # unbekannte Karte ohne Kartendaten: ebenso
        r2 = legal.legal_machen("Deck\n4 Gibts Nicht\n4 Shock\n52 Mountain\n", "Standard")
        self.assertEqual((r2["entfernt"], r2["aufgefuellt"]), ([["Gibts Nicht", 4]], 4))
        self.assertEqual(zaehlen(r2["text"])[0]["Mountain"], 56)

    def test_schon_legal(self):
        roh = "Deck\n4 Shock\n56 Mountain\n"
        r = legal.legal_machen(roh, "Standard")
        self.assertEqual((r["text"], r["getauscht"], r["entfernt"], r["ok"], r["geaendert"]), (roh, [], [], True, False))

    def test_deterministisch(self):
        a = legal.legal_machen(DECK, "Standard")
        self.assertEqual(json.dumps(a), json.dumps(legal.legal_machen(DECK, "Standard")))
        try:  # andere Reihenfolge in der Kartenliste: gleiches Ergebnis
            schreiben(self.tmp, dict(reversed(STANDARD.items())), dict(reversed(TIMELESS.items())))
            self.assertEqual(json.dumps(a), json.dumps(legal.legal_machen(DECK, "Standard")))
        finally:
            schreiben(self.tmp, STANDARD, TIMELESS)

    def test_ungueltig_400(self):
        for bad in (
            {"modus": "arena"},
            {"modus": "arena", "text": 5},
            {"modus": "arena", "text": ""},
            {"modus": "xx", "text": DECK},
            {"modus": "papier", "text": DECK},
            {"modus": "arena", "text": DECK, "format": "Legacy"},
            {"modus": "arena", "text": DECK, "format": 3},
            {"modus": "arena", "text": "x" * 20001},
            {"modus": "arena", "text": "keine Karten hier"},
        ):
            code, j = self.post(bad)
            self.assertEqual(code, 400, bad)
            self.assertIn("en", j["fehler"])
        self.assertEqual(routen.p_legal({"modus": "papier", "text": "4 Opt"})[0], 400)
        self.assertEqual(routen.p_legal({"modus": "arena", "text": "4 Opt", "format": "Alchemy"})[0], 503)  # Liste fehlt

    def test_route_ok_speichert_nichts(self):
        vorher = bild(self.tmp), bild(HIER.parent / "decks")
        echt_open = builtins.open

        def nur_lesen(datei, mode="r", *a, **kw):
            if any(x in mode for x in "wax+"):
                raise AssertionError(f"Schreibzugriff: {datei}")
            return echt_open(datei, mode, *a, **kw)

        with mock.patch("builtins.open", nur_lesen):
            r = legal.legal_machen(DECK, "Standard")
        code, j = self.post({"modus": "arena", "text": DECK, "format": "Standard"})
        self.assertEqual(code, 200, j)
        self.assertEqual(j["text"], r["text"])
        self.assertTrue(j["ok"])
        self.assertEqual(sorted(j), sorted(["format", "text", "getauscht", "entfernt", "aufgefuellt", "anzahl",
                                            "vorher", "fehler", "ok", "geaendert"]))  # fmt: skip
        self.assertEqual((bild(self.tmp), bild(HIER.parent / "decks")), vorher)


if __name__ == "__main__":
    unittest.main(verbosity=2)
