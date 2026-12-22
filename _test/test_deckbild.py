"""test_deckbild 1.0.0: Kartenwahl, Cache und Schutz von deckbild.py ohne Netz (python -I _test\\test_deckbild.py)"""

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import deckbild  # noqa: E402

S1, S2, S3 = (f"{i}0000000-0000-0000-0000-000000000000" for i in (1, 2, 3))
KARTEN = {
    "Alpha": {"sid": S1, "typ": "Cre", "selten": "rare", "mw": 2},
    "Beta": {"sid": S2, "typ": "Inst", "selten": "common", "mw": 1},
    "Gamma": {"sid": S3, "typ": "Land", "selten": "mythic", "mw": 0},
}
WEBP = b"RIFF\0\0\0\0WEBPxx"


class T(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        deckbild._offline["bis"] = 0.0
        self.text = "Deck\n2 Alpha\n4 Beta\n4 Gamma\n20 Island\n"
        self.antwort = {
            "artist": "Ann Artist",
            "name": "Alpha",
            "image_uris": {"art": "https://cards.scryfall.io/a.webp"},
        }
        self.http = mock.Mock(side_effect=lambda _p: self.antwort)
        self.netz = mock.Mock(side_effect=lambda *_a, **_k: io.BytesIO(WEBP))
        for ziel, name, neu in (
            (deckbild, "BILDER", self.t / "out" / "bilder"),
            (deckbild.ergebnisse, "_ordner", lambda _m: self.t),
            (deckbild.ergebnisse, "deck_ok", lambda d, _m: d == "d"),
            (deckbild.papierdb, "lesen", lambda: {"karten": KARTEN}),
            (deckbild.papierdb, "nachladen", lambda _n: {}),
            (deckbild.preise, "_http", self.http),
            (deckbild._opener, "open", self.netz),
        ):
            p = mock.patch.object(ziel, name, neu)
            p.start()
            self.addCleanup(p.stop)

    def hole(self):
        (self.t / "d.txt").write_text(self.text, encoding="utf-8")
        return deckbild.g_deckbild({"deck": "d"})

    def test_wahl_und_cache(self):
        soll = {"bild": f"/bild/{S1}-art.webp", "karte": "Alpha", "kuenstler": "Ann Artist"}
        self.assertEqual(self.hole(), (200, soll))
        self.assertEqual(self.hole(), (200, soll))
        self.assertEqual((self.http.call_count, self.netz.call_count), (1, 1))  # zweiter Aufruf ohne Netz

    def test_kommandeur(self):
        self.text = "# Format: Brawl\nCommander\n1 Beta\n\nDeck\n1 Alpha\n"
        self.assertIn(S2, self.hole()[1]["bild"])

    def test_arena_neufassung(self):
        self.text = "Deck\n4 A-Alpha\n"
        self.assertEqual(self.hole()[1]["karte"], "Alpha")

    def test_kein_bild(self):
        self.antwort = {**self.antwort, "artist": ""}
        self.assertEqual(self.hole(), (200, deckbild.LEER))  # ohne Kuenstler kein Bild
        self.antwort = {"artist": "A", "image_uris": {"art": "https://cards.scryfall.io.evil.example/a.webp"}}
        self.assertEqual(self.hole(), (200, deckbild.LEER))
        self.netz.assert_not_called()
        self.netz.side_effect = deckbild.http.client.IncompleteRead(b"")
        self.antwort = {"artist": "A", "image_uris": {"art": "https://cards.scryfall.io/a.webp"}}
        self.assertEqual(self.hole(), (200, deckbild.LEER))  # Uebertragung abgebrochen
        deckbild._offline["bis"] = 0.0
        self.http.side_effect = OSError
        self.assertEqual(self.hole(), (200, deckbild.LEER))  # offline
        self.text = "Deck\n60 Island\n"
        self.assertEqual(self.hole(), (200, deckbild.LEER))
        self.assertEqual(deckbild.g_deckbild({"deck": "../x"})[0], 400)

    def test_offline_sperrzeit(self):
        """#11: nach einem Netzfehler probiert das naechste Deck nichts; nach der Sperrzeit wieder. 404 sperrt nicht."""
        self.http.side_effect = OSError
        self.assertEqual(self.hole(), (200, deckbild.LEER))
        self.text = "Deck\n4 Beta\n"
        self.assertEqual(self.hole(), (200, deckbild.LEER))
        self.assertEqual(self.http.call_count, 1)
        deckbild._offline["bis"] = 0.0
        self.http.side_effect = deckbild.urllib.error.HTTPError("u", 404, "weg", {}, None)
        self.hole()
        self.hole()
        self.assertEqual(self.http.call_count, 3)

    def test_offline_beim_nachladen(self):
        """Fehlende Kartendaten: papierdb meldet offline, das naechste Deck fragt nicht noch einmal."""
        nach = mock.Mock(return_value={"neu": 0, "unbekannt": ["Neu"], "offline": True})
        self.text = "Deck\n4 Neu\n"
        with mock.patch.object(deckbild.papierdb, "nachladen", nach):
            self.hole()
            self.hole()
        self.assertEqual(nach.call_count, 1)

    def test_kein_webp(self):
        self.netz.side_effect = lambda *_a, **_k: io.BytesIO(b"<html>")
        self.assertEqual(self.hole(), (200, deckbild.LEER))
        self.assertFalse((self.t / "out" / "bilder").exists())

    def test_gesperrte_deckbilder_nicht_ueberschreiben(self):
        """Gesperrte deckbilder.json: kein Scryfall-Aufruf, Datei bleibt. Kaputte Datei: neu aufbauen."""
        (self.t / "out").mkdir()
        liste = self.t / "out" / "deckbilder.json"
        liste.write_text("{kaputt", encoding="utf-8")
        with mock.patch.object(deckbild.preise.atomar, "lesen", side_effect=PermissionError):
            self.assertEqual(self.hole(), (200, deckbild.LEER))
        self.http.assert_not_called()
        self.assertEqual(liste.read_text(encoding="utf-8"), "{kaputt")
        self.assertEqual(self.hole()[1]["karte"], "Alpha")


if __name__ == "__main__":
    unittest.main()
