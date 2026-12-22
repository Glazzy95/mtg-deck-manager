"""test_preise 1.0.0: Test von preise.py gegen einen lokalen Fake-Scryfall (kein Netz). Start: python -I _test\test_preise.py"""

import http.client
import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import papiersammlung  # noqa: E402
import preise  # noqa: E402

FIX = HERE / "preise"
LOGG = {"anfragen": [], "429": False, "boese": False}


class Abgebrochen(io.BytesIO):
    """Antwort, deren Uebertragung mitten im Body abbricht (Content-Length groesser als Inhalt)."""

    def read(self, *_a):
        raise http.client.IncompleteRead(b"x" * 10, 90)


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _senden(self, code, text, kopf=None):
        self.send_response(code)
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(text.encode())

    def _fix(self, name):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        return (FIX / name).read_text(encoding="utf-8").replace("@BASE@", base)

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/weiter"):
            return self._senden(302, "", {"Location": "http://127.0.0.2:9/x"})
        LOGG["anfragen"].append(
            (time.monotonic(), "GET", self.path, self.headers.get("User-Agent"), self.headers.get("Accept"))
        )
        if "page=2" in self.path:
            if LOGG["429"]:
                LOGG["429"] = False
                return self._senden(429, "{}", {"Retry-After": "0"})
            return self._senden(200, self._fix("suche2.json"))
        text = self._fix("suche1.json")
        if LOGG["boese"]:
            text = text.replace(f"http://127.0.0.1:{self.server.server_address[1]}", "http://example.invalid")
        self._senden(200, text)

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        LOGG["anfragen"].append((time.monotonic(), "POST", self.path, self.headers.get("User-Agent"), body))
        self._senden(200, self._fix("sammlung.json"))


class Preise(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.api = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=FIX)
        self.root = Path(self.tmp.name)
        (self.root / "decks" / "meta").mkdir(parents=True)
        (self.root / "decks" / "a.txt").write_text(
            "# Format: Standard\nDeck\n4 Opt\n4 Bolt\n4 Bonecrusher Giant\n2 Old Card\n2 A-Rebal\n2 Gone\n1 Delver\n41 Forest\n",
            encoding="utf-8",
        )
        (self.root / "decks" / "meta" / "m.txt").write_text("4 Fire // Ice\n", encoding="utf-8")
        preise.ROOT, preise.API = self.root, self.api
        self.alt_ps = papiersammlung.DATEI
        papiersammlung.DATEI = self.root / "papier_sammlung.json"  # nie die echte Sammlung
        LOGG.update(anfragen=[], boese=False)
        LOGG["429"] = False

    def tearDown(self):
        papiersammlung.DATEI = self.alt_ps
        self.tmp.cleanup()

    def test_schreiben_waehrend_gelesen_wird(self):
        """Windows: replace scheitert, solange jemand die Zieldatei offen hat -> wiederholen statt abbrechen."""
        with tempfile.TemporaryDirectory(dir=HERE) as d:
            p = Path(d) / "x.json"
            preise._schreiben(p, {"a": 1})
            leser = p.open(encoding="utf-8")
            zu = threading.Timer(0.15, leser.close)
            zu.start()
            try:
                preise._schreiben(p, {"a": 2})
            finally:
                zu.join()
                leser.close()
            echt, fehl = Path.read_text, [1]

            def einmal_belegt(pfad, *a, **k):
                if fehl:
                    fehl.pop()
                    raise PermissionError("belegt")
                return echt(pfad, *a, **k)

            Path.read_text = einmal_belegt
            try:
                self.assertEqual(preise._lesen_json(p, {}), {"a": 2})
            finally:
                Path.read_text = echt
            self.assertEqual([f.name for f in Path(d).iterdir()], ["x.json"])

    def test_aktualisieren(self):
        LOGG["429"] = True  # Seite 2 antwortet einmal mit 429
        r = preise.aktualisieren()
        self.assertTrue(r["ok"], r)
        d = json.loads((self.root / "out" / "preise.json").read_text(encoding="utf-8"))
        k = d["karten"]
        self.assertEqual(d["stand"], r["stand"])
        self.assertEqual(k["Opt"]["eur"], 0.10)  # billigster Druck, nicht der foil ohne Preis
        self.assertEqual((k["Opt"]["set"], k["Opt"]["nr"]), ("abc", "2"))
        self.assertTrue(k["Opt"]["legal"]["standard"] and k["Opt"]["legal"]["pioneer"])
        self.assertEqual(k["Bolt"]["hinweis"], "kein Preis")
        self.assertEqual(k["Bonecrusher Giant"]["eur"], 1.5)  # Arena-Name = Vorderseite
        self.assertEqual(k["Delver"]["eur"], 0.8)
        self.assertEqual(k["Fire // Ice"]["eur"], 2.0)
        self.assertEqual(
            (k["Old Card"]["eur"], k["Old Card"]["legal"]),
            (3.5, {"standard": False, "pioneer": True, "modern": False, "commander": False}),
        )
        self.assertEqual((k["A-Rebal"]["eur"], k["A-Rebal"]["hinweis"]), (0.7, "Arena-Name"))
        self.assertEqual((k["Gone"]["eur"], k["Gone"]["hinweis"]), (None, "kein Preis"))
        for n in ("Opt", "Bolt", "Bonecrusher Giant", "Old Card", "A-Rebal", "Gone", "Delver", "Forest", "Fire // Ice"):
            self.assertTrue(k[n]["eur"] is not None or k[n]["hinweis"], n)
        s = json.loads((self.root / "out" / "papier_standard.json").read_text(encoding="utf-8"))["karten"]
        self.assertEqual(
            s["Opt"],
            {
                "eur": 0.1,
                "mw": 1,
                "typ": "Inst",
                "farbe": "U",
                "ident": "U",
                "kosten": "U",
                "max": 4,
                "legal": {"standard": True, "pioneer": True, "modern": True, "commander": True},
                "seltenheit": "common",
                "set": "abc",
                "nr": "2",
            },
        )
        self.assertEqual(s["Delver"]["farbe"], "U")
        self.assertEqual(s["Delver"]["typ"], "Cre")
        self.assertEqual(s["Bonecrusher Giant"]["typ"], "Cre")
        self.assertEqual(s["Fire // Ice"]["farbe"], "UR")
        self.assertEqual((s["Forest"]["max"], s["Forest"]["kosten"]), ("x", ""))
        self.assertIn("Forest", s)
        self.assertNotIn("Gate Town", s)  # Nichtbasisland ist kein Kandidat
        self.assertNotIn("Bolt", s)  # ohne Preis
        self.assertNotIn("Old Card", s)  # nicht Standard

    def test_papier_decks(self):
        (self.root / "decks" / "papier").mkdir()
        (self.root / "decks" / "papier" / "p.txt").write_text(
            "# Format: Commander\nCommander\n1 Old Card\n\nDeck\n1 Opt\n", encoding="utf-8"
        )
        self.assertEqual(preise._deckkarten(self.root, nur_papier=True), {"Old Card", "Opt"})
        self.assertIn("Old Card", preise._deckkarten(self.root))
        self.assertTrue(preise.aktualisieren()["ok"])
        d = json.loads((self.root / "out" / "papier_karten.json").read_text(encoding="utf-8"))["karten"]
        self.assertEqual(d["Old Card"]["set"], "m19")  # Fake liefert nur Old Card/Rebal, Opt bleibt unbekannt
        self.assertNotIn("Opt", d)
        posts = [x[4] for x in LOGG["anfragen"] if x[1] == "POST"]
        self.assertEqual(sorted(i["name"] for i in posts[-1]["identifiers"]), ["Old Card", "Opt"])
        self.assertTrue(preise.lesen()["karten"]["Old Card"]["legal"]["pioneer"])

    def test_sammlung_nach_rotation(self):
        """B3: Karte nur in der Sammlung (in keinem Deck) wird weiter bepreist."""
        (self.root / "papier_sammlung.json").write_text('{"karten": {"Rebal": 2}}', encoding="utf-8")
        self.assertEqual(preise._sammlungskarten(), {"Rebal"})
        self.assertTrue(preise.aktualisieren()["ok"])
        self.assertEqual(preise.lesen()["karten"]["Rebal"]["eur"], 0.7)
        (self.root / "papier_sammlung.json").write_text("{kaputt", encoding="utf-8")
        self.assertEqual(preise._sammlungskarten(), set())  # unlesbar: leer, kein Abbruch

    def test_http_abstand_unter_lock(self):
        """B17: parallele Aufrufe halten den Mindestabstand."""
        LOGG["anfragen"] = []
        ts = [threading.Thread(target=preise._http, args=("/cards/collection", {"identifiers": []})) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z = sorted(x[0] for x in LOGG["anfragen"])
        self.assertEqual(len(z), 4)
        self.assertTrue(all(b - a >= preise.PAUSE_SUCHE * 0.9 for a, b in zip(z, z[1:], strict=False)), z)

    def test_anfragen(self):
        LOGG["429"] = True
        preise.aktualisieren()
        a = LOGG["anfragen"]
        self.assertTrue(all(x[3] == preise.UA for x in a))
        self.assertTrue(all(x[4] == "application/json" for x in a if x[1] == "GET"))
        self.assertEqual([x[1] for x in a].count("GET"), 3)  # Seite 1, Seite 2 (429), Seite 2 erneut
        zeiten = [x[0] for x in a]
        self.assertTrue(all(b - c >= 0.07 for c, b in zip(zeiten, zeiten[1:], strict=False)), "100 ms Abstand")
        post = [x[4] for x in a if x[1] == "POST"][0]
        self.assertEqual(sorted(post), ["identifiers"])
        self.assertTrue(all(list(i) == ["name"] for i in post["identifiers"]))  # nur Kartennamen
        self.assertEqual(sorted(i["name"] for i in post["identifiers"]), ["Gone", "Old Card", "Rebal"])

    def test_fremde_adresse_und_ausfall(self):
        (self.root / "out").mkdir()
        (self.root / "out" / "preise.json").write_text('{"stand":"2000-01-01","karten":{}}', encoding="utf-8")
        LOGG["boese"] = True  # next_page zeigt auf fremden Host
        r = preise.aktualisieren()
        self.assertFalse(r["ok"])
        self.assertEqual(r["stand"], "2000-01-01")  # alter Stand bleibt
        self.assertFalse((self.root / "out" / "papier_standard.json").exists())
        preise.API = "http://127.0.0.1:9"  # nichts hoert zu
        self.assertFalse(preise.aktualisieren()["ok"])

    def test_ssrf(self):
        for url in (
            "https://api.scryfall.com.evil.invalid/x",
            "https://api.scryfall.com@evil.invalid/x",
            "https://evil.invalid/x",
            self.api.replace("http:", "https:") + "/x",  # anderes Schema
            self.api.replace("//", "//u:p@") + "/x",  # user:pass
            self.api.replace(str(self.srv.server_address[1]), "1") + "/x",  # anderer Port
        ):
            with self.assertRaises(ValueError, msg=url):
                preise._http(url)
        self.assertEqual(preise._http("/cards/collection", {"identifiers": []})["object"], "list")

    def test_redirect_fremder_host(self):
        with self.assertRaises(OSError):
            preise._http("/weiter")
        self.assertEqual(LOGG["anfragen"], [])  # Ziel nie angefragt

    def test_abgebrochene_antwort_ist_offline(self):
        """Body kuerzer als Content-Length: OSError wie offline, kein Absturz, nichts geschrieben."""
        with mock.patch.object(preise, "_opener") as op:
            op.open.side_effect = lambda *_a, **_k: Abgebrochen()
            r = preise.aktualisieren()
        self.assertFalse(r["ok"])
        self.assertFalse((self.root / "out" / "preise.json").exists())
        self.assertFalse((self.root / "out" / "papier_standard.json").exists())

    def test_retry_after_unsinnig(self):
        """Retry-After -1 oder nan: kein ungueltiger time.sleep-Wert, der Abruf wird wiederholt."""
        for wert in ("-1", "nan"):
            fehler = urllib.error.HTTPError("u", 429, "Too Many", {"Retry-After": wert}, io.BytesIO(b"{}"))
            with mock.patch.object(preise, "_opener") as op, mock.patch.object(preise.time, "sleep") as sl:
                op.open.side_effect = [fehler, io.BytesIO(b'{"object":"list","data":[]}')]
                self.assertEqual(preise._http("/cards/collection", {"identifiers": []}), {"object": "list", "data": []})
            self.assertEqual(op.open.call_count, 2)
            self.assertTrue(all(c.args[0] >= 0 for c in sl.call_args_list), sl.call_args_list)

    def test_lesen_und_budget(self):
        self.assertEqual(preise.lesen(), {"stand": None, "karten": {}, "budget_eur": 100})
        preise.budget_setzen(75.5)
        preise.budget_setzen(60.0)
        j = json.loads((self.root / "papier.json").read_text(encoding="utf-8"))
        self.assertEqual(j["budget_eur"], 60)
        self.assertIn("stand", j)
        self.assertEqual(preise.lesen()["budget_eur"], 60)
        self.assertEqual(preise.standard(), {"stand": None, "karten": {}})


if __name__ == "__main__":
    unittest.main()
