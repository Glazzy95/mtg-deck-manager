"""test_papierdb 1.0.0: Test von papierdb.py gegen einen lokalen Fake-Scryfall (kein Netz). Start: python -I _test\test_papierdb.py"""

import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE =Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import papierdb  # noqa: E402
import papierregeln  # noqa: E402
import preise  # noqa: E402

FIX = HERE / "papierdb"
KARTEN = json.loads((FIX / "karten.json").read_text(encoding="utf-8"))
LOGG = {"groessen": [], "namen": []}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):  # noqa: N802
        ids = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["identifiers"]
        LOGG["groessen"].append(len(ids))
        LOGG["namen"] += [i["name"] for i in ids]
        data, fehlt = [], []
        for i in ids:
            n = i["name"].lower()
            c = next((c for c in KARTEN if c["name"].lower() == n or c["name"].lower().startswith(n + " // ")), None)
            (data.append(c) if c else fehlt.append(i))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"object": "list", "not_found": fehlt, "data": data}).encode())


class Papierdb(unittest.TestCase):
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
        preise.ROOT, preise.API = Path(self.tmp.name), self.api
        LOGG.update(groessen=[], namen=[])

    def tearDown(self):
        self.tmp.cleanup()

    def alle(self):
        r = papierdb.nachladen([c["name"] for c in KARTEN])
        self.assertEqual(r, {"neu": len(KARTEN), "unbekannt": []})
        return papierdb.lesen()["karten"]

    def test_mana(self):
        self.assertEqual(papierdb.kosten("{2}{R}{U/R}"), "2R(U/R)")
        self.assertEqual(papierdb.kosten("{1}{G/P}{X}{C}"), "1(G/P)XC")
        self.assertEqual(papierdb.kosten(None), "")
        k = self.alle()
        h = k["Hybrid Test"]
        self.assertEqual(
            (h["kosten"], h["typ"], h["farbe"], h["ident"], h["mw"]), ("2R(U/R)(G/P)X", "Art/Cre", "UR", "URG", 5)
        )
        self.assertEqual(h["pt"], "2/3")
        self.assertIsNone(h["eur"])

    def test_felder(self):
        k = self.alle()
        a = k["Atraxa, Praetors' Voice"]
        self.assertEqual(a["sid"], KARTEN[0]["id"])
        self.assertEqual(
            (a["kosten"], a["typ"], a["pt"], a["ident"], a["farbe"]), ("GWUB", "Cre", "4/4", "WUBG", "WUBG")
        )
        self.assertEqual(a["typ_voll"], "Legendary Creature — Phyrexian Angel Horror")
        self.assertTrue(a["kmd"] and a["papier"])
        self.assertEqual(a["legal"], {"standard": False, "pioneer": False, "modern": True, "commander": True})
        self.assertEqual(
            (a["max"], a["partner"], a["selten"], a["set"], a["nr"], a["eur"]), (4, None, "mythic", "c16", "28", 12.5)
        )
        self.assertTrue(a["bild"].endswith("atraxa.jpg") and a["bild2"] is None)
        self.assertEqual(k["Sol Ring"]["typ"], "Art")
        self.assertFalse(k["Sol Ring"]["kmd"])
        self.assertEqual(k["Sol Ring"]["ident"], "")
        self.assertEqual(k["Forest"]["max"], "x")
        self.assertEqual(k["Forest"]["typ"], "Land")
        self.assertEqual(k["Relentless Rats"]["max"], "x")
        self.assertEqual((k["Seven Dwarves"]["max"], k["Nazgul"]["max"]), (7, 9))
        self.assertTrue(k["Kenrith, the Returned King"]["kmd"])
        self.assertEqual(k["Kenrith, the Returned King"]["ident"], "WUBRG")
        self.assertFalse(k["Nur Digital"]["papier"])

    def test_doppelseitig(self):
        k = self.alle()
        d = k["Delver of Secrets // Insectile Aberration"]
        self.assertEqual(k["Delver of Secrets"], d)  # Vorderseite und voller Name loesen auf
        self.assertEqual((d["kosten"], d["typ"], d["pt"]), ("U", "Cre", "1/1"))
        self.assertTrue(d["bild"].endswith("front/0/0/delver.jpg") and d["bild2"].endswith("back/0/0/delver.jpg"))
        self.assertEqual(papierdb.karte("Delver of Secrets"), d)
        self.assertEqual(papierdb.karte("Delver of Secrets // Insectile Aberration"), d)
        s = k["Fire // Ice"]
        self.assertEqual((s["kosten"], s["typ"], s["farbe"], s["ident"], s["mw"]), ("1R // 1U", "Inst", "UR", "UR", 4))
        self.assertIsNone(papierdb.karte("Gibt es nicht"))

    def test_kmd_partner(self):
        k = self.alle()
        self.assertTrue(k["Teferi Test"]["kmd"])
        self.assertEqual(k["Teferi Test"]["typ"], "Planes")
        self.assertEqual(k["Pako Test"]["partner"], "partner")
        self.assertEqual(k["Wahl Test"]["partner"], "wahl_bg")
        self.assertEqual(k["Hintergrund Test"]["partner"], "background")
        self.assertFalse(k["Hintergrund Test"]["kmd"])
        self.assertEqual(k["Freunde Test"]["partner"], "freunde")
        self.assertFalse(k["Relentless Rats"]["kmd"])

    def test_partner_arten(self):
        b = lambda text, tl="Legendary Creature", kw=(): papierdb.baue(  # noqa: E731
            {"name": "X", "type_line": tl, "oracle_text": text, "keywords": list(kw)}
        )["partner"]
        self.assertEqual(b("Partner with Toothy, Imaginative Friend\n(When this...)"), "mit:Toothy, Imaginative Friend")
        self.assertEqual(b("Partner (You can...)", kw=["Partner"]), "partner")
        self.assertEqual(b("Doctor's companion", kw=["Doctor's companion"]), "doctor")
        self.assertEqual(b("Flying", tl="Legendary Creature - Time Lord Doctor"), "timelord")
        self.assertIsNone(b("Flying"))
        gr = b("Partner—Survivors (You can have two...)", kw=["Partner—Survivors"])
        self.assertEqual(gr, "gruppe:Survivors")
        self.assertTrue(papierregeln._partner_ok("A", {"partner": gr}, "B", {"partner": gr}))
        self.assertFalse(papierregeln._partner_ok("A", {"partner": gr}, "B", {"partner": "partner"}))
        self.assertFalse(papierregeln._partner_ok("A", {"partner": gr}, "B", {"partner": "gruppe:Father & Son"}))

    def test_alter_cache_partner_nachgerechnet(self):
        alt = {"text": "Partner with Toothy", "typ_voll": "Legendary Creature", "partner": "partner"}
        preise._schreiben(papierdb._datei(), {"stand": "x", "karten": {"Pir": alt}})
        self.assertEqual(papierdb.lesen()["karten"]["Pir"]["partner"], "mit:Toothy")

    def test_fehlnamen_nur_einmal_fragen(self):
        papierdb._fehl.clear()
        self.assertEqual(papierdb.nachladen(["Gibt es nicht"])["unbekannt"], ["Gibt es nicht"])
        LOGG.update(groessen=[], namen=[])
        self.assertEqual(papierdb.nachladen(["Gibt es nicht"])["unbekannt"], ["Gibt es nicht"])
        self.assertEqual(LOGG["namen"], [])  # kein zweiter Netzaufruf
        papierdb._fehl.clear()

    def test_nur_fehlende_und_atomar(self):
        papierdb.nachladen(["Sol Ring"])
        self.assertEqual(LOGG["namen"], ["Sol Ring"])
        r = papierdb.nachladen(["Sol Ring", "Forest", "Es fehlt"])
        self.assertEqual(r, {"neu": 1, "unbekannt": ["Es fehlt"]})
        self.assertEqual(LOGG["namen"], ["Sol Ring", "Es fehlt", "Forest"])
        self.assertEqual(papierdb.nachladen(["Sol Ring"]), {"neu": 0, "unbekannt": []})
        self.assertEqual(len(LOGG["groessen"]), 2)  # dritter Aufruf ohne Netz
        self.assertEqual(list((Path(self.tmp.name) / "out").glob("*.tmp")), [])
        self.assertIsNotNone(papierdb.lesen()["stand"])

    def test_erneuern(self):
        """Preis-Lauf holt auch bekannte Karten neu: nach einem Bann gilt die alte Legalitaet nicht weiter."""
        papierdb.nachladen(["Sol Ring"])
        db = papierdb.lesen()
        soll = dict(db["karten"]["Sol Ring"]["legal"])
        db["karten"]["Sol Ring"]["legal"] = {"commander": "alt"}
        papierdb.preise._schreiben(papierdb._datei(), db)
        papierdb.nachladen(["Sol Ring"])
        self.assertEqual(papierdb.karte("Sol Ring")["legal"], {"commander": "alt"})
        papierdb.nachladen(["Sol Ring"], erneuern=True)
        self.assertEqual(papierdb.karte("Sol Ring")["legal"], soll)

    def test_arena_name_alias(self):
        """'A-Name' wird als Name gesucht, im Cache aber auch unter der Anfrage gefunden."""
        papierdb.nachladen(["A-Forest"])
        self.assertEqual(LOGG["namen"], ["Forest"])
        self.assertEqual(papierdb.karte("A-Forest")["sid"], KARTEN[9]["id"])

    def test_blocks(self):
        namen = [f"Karte {i:03d}" for i in range(80)]
        r = papierdb.nachladen(namen)
        self.assertEqual(LOGG["groessen"], [75, 5])
        self.assertEqual((r["neu"], len(r["unbekannt"])), (0, 80))
        self.assertFalse((Path(self.tmp.name) / "out" / "papier_karten.json").exists())

    def test_http_fehler_ist_nicht_offline(self):
        """HTTP 500 heisst: Netz da. deckbild sperrt dann nicht."""
        fehler = papierdb.urllib.error.HTTPError("u", 500, "x", {}, None)
        alt = papierdb._holen
        papierdb._holen = lambda _p: (_ for _ in ()).throw(fehler)
        try:
            self.assertNotIn("offline", papierdb.nachladen(["Sol Ring"]))
        finally:
            papierdb._holen = alt

    def test_offline(self):
        preise.API = "http://127.0.0.1:9"
        r = papierdb.nachladen(["Sol Ring", "Forest"])
        self.assertEqual(r, {"neu": 0, "unbekannt": ["Forest", "Sol Ring"], "offline": True})
        self.assertEqual(papierdb.lesen(), {"stand": None, "karten": {}})
        self.assertEqual(papierdb.nachladen([]), {"neu": 0, "unbekannt": []})

    def test_ungueltige_namen(self):
        r = papierdb.nachladen(["", "x" * 151, 5, None, "Sol Ring"])
        self.assertEqual(r["neu"], 1)
        self.assertEqual(LOGG["namen"], ["Sol Ring"])

    def test_gesperrter_cache_wird_nicht_ueberschrieben(self):
        """Gesperrte papier_karten.json: nichts holen und nichts schreiben. Kaputte Datei: neu aufbauen."""
        p = papierdb._datei()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("{kaputt", encoding="utf-8")
        with mock.patch.object(preise.atomar, "lesen", side_effect=PermissionError), self.assertRaises(OSError):
            papierdb.nachladen(["Sol Ring"])
        self.assertEqual(p.read_text(encoding="utf-8"), "{kaputt")
        self.assertEqual(LOGG["namen"], [])  # kein Netzaufruf
        self.assertEqual(papierdb.nachladen(["Sol Ring"])["neu"], 1)
        self.assertIn("Sol Ring", papierdb.lesen()["karten"])

    def test_preise_lesen_fuellt_auf(self):
        papierdb.nachladen(["Sol Ring"])
        (Path(self.tmp.name) / "out" / "preise.json").write_text(
            json.dumps(
                {"stand": "2026-12-03", "karten": {"Sol Ring": {"eur": 9.0, "set": "x", "nr": "1", "legal": {}}}}
            ),
            encoding="utf-8",
        )
        papierdb.nachladen(["Atraxa, Praetors' Voice", "Nur Digital"])
        k = preise.lesen()["karten"]
        self.assertEqual(k["Sol Ring"]["eur"], 9.0)  # preise.json hat Vorrang
        self.assertEqual(k["Atraxa, Praetors' Voice"]["eur"], 12.5)
        self.assertTrue(k["Atraxa, Praetors' Voice"]["legal"]["commander"])
        self.assertEqual(k["Nur Digital"]["hinweis"], "kein Preis")


if __name__ == "__main__":
    unittest.main()
