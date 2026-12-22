"""Test v1.2.1 der Routen ueber HTTP (Server auf freiem Port, Host-Kopf wie im Betrieb). Schreibt nichts.
Start: python -I _test\test_routen.py
"""

import http.client
import io
import json
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402
import budget  # noqa: E402
import ergebnisse  # noqa: E402
import routen  # noqa: E402
import sync as sammlungsliste  # noqa: E402  Backend-Umbau: Sammlungsliste aus sammlungsliste.py

# Ein echtes Arena-Deck fuer die Routen, die ein vorhandenes Deck brauchen (Decks kommen jetzt aus Arena, Namen wechseln)
# nur Arena: Papier-Pruefungen erwarten 400 fuer ein Deck, das es im Papier-Modus nicht gibt
_PAPIER = {p.stem for p in (Path(app.HERE) / "decks" / "papier").glob("*.txt")}
DECK = next((p.stem for p in sorted((Path(app.HERE) / "decks").glob("*.txt")) if p.stem not in _PAPIER), "Kein-Deck")
HOST = f"127.0.0.1:{app.PORT}"
ORIGIN = f"http://{HOST}"


class Routen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = app.Srv(("127.0.0.1", 0), app.H)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def req(self, methode, pfad, body=None, host=HOST, origin=ORIGIN):
        pfad = pfad.replace("@DECK", DECK)
        if isinstance(body, dict) and body.get("deck") == "@DECK":
            body = {**body, "deck": DECK}
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host}
        if origin:
            h["Origin"] = origin
        data = json.dumps(body) if body is not None else None
        c.putrequest(methode, pfad, skip_host=True)
        for k, v in {**h, "Content-Length": str(len(data or ""))}.items():
            c.putheader(k, v)
        c.endheaders(data.encode() if data else None)
        r = c.getresponse()
        raw = r.read().decode("utf-8")
        c.close()
        return r.status, raw

    def test_get_ok(self):
        for p in ("/api/status", "/api/sammlung", "/api/ergebnisse", "/api/preise", "/api/archetypen", "/api/matches",
                  "/api/sets", "/api/meta?modus=papier", "/api/rotation", "/api/siegquote?deck=@DECK",
                  "/api/verlauf?deck=@DECK",
                  "/api/verlauf/diff?deck=@DECK&v=20260101-000000"):  # fmt: skip
            code, raw = self.req("GET", p)
            self.assertEqual(code, 200, p)
            json.loads(raw)

    def test_warteschlange(self):
        """Seite laedt ~20 Dateien gleichzeitig: Standard-Warteschlange 5 weist unter Windows ab (1.16.0)."""
        self.assertGreaterEqual(app.Srv.request_queue_size, 32)

    def test_archetypen(self):
        ids = [a["id"] for a in json.loads(self.req("GET", "/api/archetypen")[1])]
        self.assertIn("Standard-Meta-Dimir-Tempo", ids)
        self.assertEqual(ids[-1], "?")
        self.assertIn("farben:UB", ids)

    def test_get_ungueltig(self):
        for p in ("/api/siegquote?deck=../app", "/api/siegquote", "/api/verlauf?deck=Nicht-Da", "/api/meta?modus=x",
                  "/api/rotation?modus=X", "/api/verlauf/diff?deck=@DECK&v=1",
                  "/api/verlauf/diff?deck=@DECK&v=20260101-000000&gegen=x"):  # fmt: skip
            self.assertEqual(self.req("GET", p)[0], 400, p)
        self.assertEqual(self.req("GET", "/api/nix")[0], 404)

    def test_ui_route(self):
        for p in ("/ui/../x.js", "/ui/X.JS", "/ui/x.py", "/ui/a/b.js", "/ui/nicht-da.js"):
            self.assertEqual(self.req("GET", p)[0], 404, p)

    def test_post_ungueltig(self):
        for p, b in (("/api/match", {"deck": "../x", "erg": "S"}), ("/api/match", {"deck": "@DECK", "erg": "X"}),
                     ("/api/match", {"deck": "@DECK", "erg": "S", "gegner": "../x"}),
                     ("/api/match/zuordnen", {"m": "zz", "deck": None}),
                     ("/api/match/zuordnen", {"m": "0123456789abcdef", "deck": "../x"}),
                     ("/api/papier", {"budget_eur": -5}), ("/api/papier", {"budget_eur": "100"}),
                     ("/api/analyse", {"text": "4 Island", "modus": "x"}), ("/api/analyse", {})):  # fmt: skip
            self.assertEqual(self.req("POST", p, b)[0], 400, (p, b))

    def test_deck_name_und_menge_400(self):
        """Name als null, Zahl, Liste oder fremde Schrift und Anzahl mit 5000 Stellen: 400, nichts geschrieben."""
        ordner = [Path(app.HERE) / "decks", Path(app.HERE) / "decks" / "papier"]

        def stand():
            return [sorted(p.name for p in o.glob("*")) for o in ordner]

        vorher = stand()
        for modus in ("arena", "papier"):
            for name in (None, 5, ["x"], "Колода"):
                code, raw = self.req("POST", "/api/deck", {"modus": modus, "name": name, "format": "Standard", "text": "4 Opt"})
                self.assertEqual(code, 400, (modus, name, raw[:80]))
            code, raw = self.req("POST", "/api/deck", {"modus": modus, "name": "Gross", "format": "Standard", "text": "9" * 5000 + " Island\n4 Opt"})
            self.assertEqual(code, 400, (modus, raw[:80]))
        self.assertEqual(stand(), vorher)

    def test_gegner_kein_500(self):
        """gegner als Liste oder Objekt: 400 statt 500 und kein 'CRASH route' im Log (vorher TypeError)."""
        with self.assertNoLogs(app.log, level="ERROR"):
            for b in ({"deck": "@DECK", "erg": "S", "gegner": ["x"]}, {"deck": "@DECK", "erg": "S", "gegner": {"a": 1}}):
                self.assertEqual(self.req("POST", "/api/match", b)[0], 400, b)
            code, _ = self.req("POST", "/api/match/zuordnen", {"m": "0123456789abcdef", "deck": None, "gegner": ["x"]})
            self.assertEqual(code, 400)

    def test_speichern_waehrend_sync_409(self):
        """Laeuft ein Sync (A.lock belegt), antworten Speichern/Wildcards sofort mit 409 statt minutenlang zu warten."""
        alt = routen.WARTEN
        routen.WARTEN = 0.05
        app.lock.acquire()
        try:
            self.assertEqual(routen.p_deck({"modus": "arena", "name": "x", "format": "Standard", "text": "4 Opt"})[0], 409)
            self.assertEqual(routen.p_wildcards({"common": 1})[0], 409)
            self.assertEqual(routen.p_kopieren({"deck": DECK})[0], 409)
        finally:
            app.lock.release()
            routen.WARTEN = alt

    def test_einlesen_fehler_und_remis(self):
        import matches
        import routen

        alt = matches.einlesen_lokal
        try:
            matches.einlesen_lokal = lambda: {"neu": 0, "zugeordnet": 0, "offen": 0, "fehler": "OSError"}
            code, d = routen.p_einlesen({})
            self.assertFalse(d["ok"])
            self.assertEqual(d["fehler"], "OSError")
            matches.einlesen_lokal = lambda: {"neu": 1, "zugeordnet": 1, "offen": 0, "remis": 2}
            d = routen.p_einlesen({})[1]
            self.assertTrue(d["ok"])
            self.assertEqual(d["remis"], 2)
        finally:
            matches.einlesen_lokal = alt

    def test_analyse_papier(self):
        """budget.analyse wird ersetzt, damit kein Kartenlisten-Fixture noetig ist: 200 mit dem Ergebnis."""
        alt = budget.analyse
        budget.analyse = lambda *a, **k: {"gesamt": 4.0, "zeilen": []}
        try:
            code, raw = self.req("POST", "/api/analyse", {"text": "4 Island", "modus": "papier", "budget_eur": 50})
        finally:
            budget.analyse = alt
        self.assertEqual(code, 200, raw[:80])
        self.assertEqual(json.loads(raw), {"gesamt": 4.0, "zeilen": []})
        self.assertEqual(
            self.req("POST", "/api/analyse", {"text": "4 Island", "modus": "papier", "budget_eur": True})[0], 400
        )

    def test_modus_und_neue_routen(self):
        for p in ("/api/ergebnisse?modus=papier", "/api/siegquote?deck=@DECK&modus=arena",
                  "/api/papier/sammlung"):  # fmt: skip
            code, raw = self.req("GET", p)
            self.assertEqual(code, 200, p)
            json.loads(raw)
        s = json.loads(self.req("GET", "/api/papier/sammlung")[1])
        self.assertEqual(sorted(s), ["karten", "ohne_preis", "stand", "wert_eur"])
        for p in ("/api/ergebnisse?modus=xyz", "/api/siegquote?deck=@DECK&modus=papier",
                  "/api/verlauf?deck=@DECK&modus=papier", "/api/verlauf?deck=@DECK&modus=xyz",):  # fmt: skip
            self.assertEqual(self.req("GET", p)[0], 400, p)
        for p, b in (("/api/deck", {"modus": "xyz", "name": "x", "format": "Modern", "text": "4 Opt"}),
                     ("/api/deck", {"modus": "papier", "name": "x", "format": "Legacy", "text": "4 Opt"}),
                     ("/api/deck/kopieren", {"deck": "../x"}), ("/api/deck/kopieren", {}),
                     ("/api/match", {"deck": "@DECK", "erg": "S", "modus": "xyz"}),
                     ("/api/match", {"deck": "@DECK", "erg": "S", "modus": "papier"}),
                     ("/api/analyse", {"text": "4 Island", "modus": "papier", "format": "Legacy"}),
                     ("/api/papier/sammlung", {}), ("/api/papier/sammlung", {"plus": {"Opt": 1000}}),
                     ("/api/papier/sammlung", {"plus": {"Nicht-Da-xyz": 1}})):  # fmt: skip
            self.assertEqual(self.req("POST", p, b)[0], 400, (p, b))

    def test_bild_und_druck(self):
        uid = "12345678-1234-1234-1234-123456789abc"
        self.assertEqual(self.req("GET", f"/bild/{uid}.jpg")[0], 404)  # gueltig, Datei fehlt
        for p in (
            f"/bild/{uid.upper()}.jpg",
            f"/bild/../{uid}.jpg",
            f"/bild/{uid}.png",
            "/bild/x.jpg",
            f"/bild/{uid}.JPG",
        ):
            self.assertEqual(self.req("GET", p)[0], 404, p)
        import tempfile

        import routen

        alt = routen.HIER
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as tmp:  # Wegwerf-Ordner statt echter out/bilder
            bild = Path(tmp) / "out" / "bilder" / f"{uid}.jpg"
            bild.parent.mkdir(parents=True)
            bild.write_bytes(bytes([255, 216, 255]))
            routen.HIER = Path(tmp)
            try:
                c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
                c.request("GET", f"/bild/{uid}.jpg", headers={"Host": HOST})
                r = c.getresponse()
                r.read()
                c.close()
                self.assertEqual((r.status, r.getheader("Content-Type")), (200, "image/jpeg"))
                self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
                self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))
            finally:
                routen.HIER = alt

    def test_sets_cache(self):
        import sets

        a = sets.liste_cache()
        self.assertIs(a, sets.liste_cache())

    def test_transport(self):
        self.assertEqual(self.req("GET", "/api/status", host="evil.com")[0], 403)
        self.assertEqual(self.req("POST", "/api/papier", {}, origin=None)[0], 403)
        self.assertEqual(self.req("POST", "/api/papier", {}, origin="http://evil.com")[0], 403)
        self.assertEqual(self.req("POST", "/api/nix", {})[0], 404)

    def test_transport_post_host_origin(self):
        """POST prueft Host und Origin: localhost ist erlaubt, null und leerer Host nicht."""
        self.assertEqual(self.req("POST", "/api/papier", {}, host="evil.com")[0], 403)
        self.assertEqual(self.req("POST", "/api/papier", {}, host="")[0], 403)
        self.assertEqual(self.req("POST", "/api/papier", {}, origin="null")[0], 403)
        lokal = f"localhost:{app.PORT}"
        self.assertEqual(self.req("POST", "/api/nix", {}, host=lokal, origin=f"http://{lokal}")[0], 404)

    def test_body_grenze(self):
        """_body liest bis 64 KB; groessere Koerper zaehlen als {}, ohne sie zu lesen."""
        roh = b'{"text":"x"}'

        def lesen(n):
            return app.H._body(types.SimpleNamespace(headers={"Content-Length": str(n)}, rfile=io.BytesIO(roh)))

        self.assertEqual(lesen(len(roh)), {"text": "x"})
        self.assertEqual(lesen(65537), {})


class KaputteDatei(unittest.TestCase):
    """Kaputte JSON-Datei: 503 mit Meldung DE+EN, leeres Ergebnis wird nicht zwischengespeichert."""

    def test_sammlung_kaputt(self):
        (Path(app.HERE) / "_test" / "kaputt").mkdir(exist_ok=True)
        alt = app.HERE, dict(sammlungsliste._samml)
        with tempfile.TemporaryDirectory(dir=Path(app.HERE) / "_test" / "kaputt") as tmp:
            (Path(tmp) / "out").mkdir()
            sam = Path(tmp) / "out" / "mtga_collection.json"
            sam.write_text("{kaputt", encoding="utf-8")
            app.HERE = tmp
            sammlungsliste._samml.update(key=None, data=None)
            try:
                code, body = routen.g_sammlung({})
                self.assertEqual(code, 503)
                self.assertTrue(body["fehler"]["de"] and body["fehler"]["en"])
                self.assertIsNone(sammlungsliste._samml["data"])  # nichts zwischengespeichert
                self.assertFalse(app.wildcards_aus_sammlung()[1])
                sam.write_text(json.dumps({"cards": [{"name": "Opt", "count": 2}]}), encoding="utf-8")
                code, body = routen.g_sammlung({})
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(body)[0]["name"], "Opt")
            finally:
                app.HERE = alt[0]
                sammlungsliste._samml.update(alt[1])

    def test_sammlung_nach_rotation(self):
        """B3: Karte, die schon in der Sammlung steht, bleibt aenderbar, auch ohne Preis/papierdb; Fremdes nicht."""
        ps, ges = routen.papiersammlung, []
        alt = ps.lesen, ps.setzen
        ps.lesen = lambda: {"stand": None, "karten": {"Nur In Sammlung Xyz": 2}}
        ps.setzen = lambda neu: ges.append(neu)  # nichts schreiben
        try:
            self.assertEqual(routen.p_psammlung({"setzen": {"Nur In Sammlung Xyz": 1}})[0], 200)
            self.assertEqual(routen.p_psammlung({"setzen": {"Nicht-Da-xyz": 1}})[0], 400)
        finally:
            ps.lesen, ps.setzen = alt
        self.assertEqual(ges, [{"Nur In Sammlung Xyz": 1}])

    def test_offen_kaputt_503(self):
        """Kaputte ergebnisse_offen.json: 503 mit Meldung, nichts ueberschreiben."""
        alt = routen.matches.offen, routen.matches.zuordnen

        def kaputt(*a):
            raise ValueError("kaputt")

        routen.matches.offen = routen.matches.zuordnen = kaputt
        try:
            self.assertEqual(routen.g_matches({})[0], 503)
            code, j = routen.p_zuordnen({"m": "a" * 16, "deck": None, "gegner": None})
            self.assertEqual(code, 503)
            self.assertIn("ergebnisse.json", j["fehler"]["de"])
        finally:
            routen.matches.offen, routen.matches.zuordnen = alt

    def test_match_geloescht_durchgereicht(self):
        alt = ergebnisse.match_aendern
        ergebnisse.match_aendern = lambda d: ([["2026-12-01", "S"]], False)
        try:
            code, body = routen.p_match({"deck": "x", "erg": "weg"})
        finally:
            ergebnisse.match_aendern = alt
        self.assertEqual((code, body["geloescht"], len(body["bilanz"])), (200, False, 1))


if __name__ == "__main__":
    unittest.main()
