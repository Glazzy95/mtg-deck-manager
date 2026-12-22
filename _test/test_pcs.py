"""Test v1.0.0 Sync von mehreren PCs (1.10.0): pcs.json pruefen, Sync je PC mit eigenem Host/Ordner,
lokaler PC ohne ssh, Vermerk "neuester Sync gewinnt", Kartendatenbank der lokalen Installation.
Gefaelschtes run, Temp-Ordner, keine echte Registry noetig: python -I _test\test_pcs.py
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER.parent))
import app  # noqa: E402
import mtga_export  # noqa: E402
import pcs  # noqa: E402
import routen  # noqa: E402

LAPTOP = {"name": "laptop2", "host": "laptop2", "ordner": r"C:\MTG\export", "python": r"py\python.exe", "label": "Laptop 2"}


class Basis(unittest.TestCase):
    def setUp(self):
        (HIER / "pcs").mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=HIER / "pcs")
        self.t = Path(self.tmp.name)
        (self.t / "out").mkdir()
        self.alt = app.HERE, app.run, app.auf_go, pcs.HERE, os.environ.get("COMPUTERNAME")
        app.HERE = pcs.HERE = str(self.t)
        app.auf_go = lambda: False
        os.environ["COMPUTERNAME"] = "ZENTRALE"
        self.befehle = []

        def run(cmd, timeout=60):
            self.befehle.append(cmd)
            if cmd[0] == "scp" and Path(cmd[-1]).name.startswith("von-"):  # Sammlung holen
                for e in ("json", "txt", "csv"):
                    (Path(cmd[-1]) / f"mtga_collection.{e}").write_text(
                        '{"cards": []}' if e == "json" else "neu", encoding="utf-8"
                    )
            return 0, ""

        app.run = run

    def tearDown(self):
        app.HERE, app.run, app.auf_go, pcs.HERE, name = self.alt
        if name is None:
            os.environ.pop("COMPUTERNAME", None)
        else:
            os.environ["COMPUTERNAME"] = name
        self.tmp.cleanup()

    def liste(self, daten):
        (self.t / "pcs.json").write_text(json.dumps(daten), encoding="utf-8")


class Liste(Basis):
    def test_ohne_datei_leer(self):
        self.assertEqual(pcs.liste(), [])

    def test_gueltig_und_standardwerte(self):
        self.liste([LAPTOP, {"name": "pc3", "host": "pc3", "ordner": "D:\\mtga"}])
        l = pcs.liste()
        self.assertEqual([p["name"] for p in l], ["laptop2", "pc3"])
        self.assertEqual((l[1]["python"], l[1]["label"]), (r"py64\python.exe", "pc3"))

    def test_ungueltige_fallen_weg(self):
        boese = [
            {**LAPTOP, "ordner": r"C:\x && del *"},  # Befehl in der ssh-Zeile
            {**LAPTOP, "ordner": r"C:\mit leer"},  # Leerzeichen brechen scp/cd
            {**LAPTOP, "ordner": r"C:\a\..\b"},
            {**LAPTOP, "host": "-oProxyCommand=x"},  # ssh-Option statt Host
            {**LAPTOP, "python": "python.exe & x"},
            {**LAPTOP, "name": "../x"},
            {**LAPTOP, "name": "neo"},  # reserviert: dieser PC
            {**LAPTOP, "label": "<b>"},
            "kein dict",
        ]
        self.liste([*boese, LAPTOP, LAPTOP])  # doppelte: nur der erste
        self.assertEqual([p["name"] for p in pcs.liste()], ["laptop2"])

    def test_kaputte_datei(self):
        (self.t / "pcs.json").write_text("{kaputt", encoding="utf-8")
        self.assertEqual(pcs.liste(), [])


class Sync(Basis):
    def test_weiterer_pc_ueber_ssh_mit_eigenem_ordner(self):
        self.liste([LAPTOP])
        ok, _ = app.sammlung("laptop2")
        self.assertTrue(ok)
        self.assertEqual(self.befehle[0][-1], "laptop2:C:/MTG/export/")
        self.assertEqual(self.befehle[1][:1] + self.befehle[1][-2:], ["ssh", "laptop2", r"cd /d C:\MTG\export && py\python.exe -I mtga_export.py"])
        self.assertEqual(json.loads((self.t / "out" / "mtga_collection.json").read_text(encoding="utf-8")), {"cards": []})
        self.assertEqual(pcs.stand(str(self.t))["pc"], "laptop2")

    def test_neuester_sync_gewinnt(self):
        self.liste([LAPTOP, {**LAPTOP, "name": "pc3", "host": "pc3"}])
        app.sammlung("laptop2")
        app.sammlung("pc3")
        self.assertEqual(pcs.stand(str(self.t))["pc"], "pc3")

    def test_eigener_pc_lokal_ohne_ssh(self):
        self.liste([LAPTOP])
        os.environ["COMPUTERNAME"] = "LAPTOP2"
        ok, _ = app.sammlung("laptop2")
        self.assertTrue(ok)
        self.assertEqual(len(self.befehle), 1)
        self.assertTrue(self.befehle[0][-1].endswith("mtga_export.py"))
        self.assertEqual(pcs.stand(str(self.t))["pc"], "laptop2")

    def test_unbekannter_pc(self):
        ok, msg = app.sammlung("gibtsnicht")
        self.assertFalse(ok)
        self.assertIn("pcs.json", msg)
        self.assertEqual(self.befehle, [])

    def test_matches_vom_weiteren_pc(self):
        self.liste([LAPTOP])
        app.matches_holen("laptop2")
        self.assertEqual(self.befehle[0][0], "ssh")
        self.assertIn("matches.py --roh", self.befehle[0][-1])
        self.assertEqual(self.befehle[1][-2], "laptop2:C:/MTG/export/out/matches_roh.json")

    def test_routen(self):
        self.liste([LAPTOP])
        routen.bind(app)
        code, d = routen.g_pcs({})
        self.assertEqual(code, 200)
        self.assertEqual([p["name"] for p in d["pcs"]], ["laptop2"])
        self.assertNotIn("host", d["pcs"][0])  # Host und Ordner bleiben im Server
        self.assertEqual(routen.p_bauen_pc({"pc": "x;y"})[0], 400)


class Schutz(Basis):
    """F-8-4, F-7-5, F-1-1: Sicherungen bleiben, falsches Format wird abgelehnt."""

    def test_falsches_format_bleibt_alt(self):
        """F-7-5: Sammlung ohne Liste "cards" wird abgelehnt, die alte Datei bleibt, kein Vermerk."""
        self.liste([LAPTOP])
        alt = json.dumps({"cards": [{"name": "Alt", "count": 1}]})
        (self.t / "out" / "mtga_collection.json").write_text(alt, encoding="utf-8")

        def run(cmd, timeout=60):
            if cmd[0] == "scp" and Path(cmd[-1]).name.startswith("von-"):
                for e in ("json", "txt", "csv"):
                    inhalt = "[]" if e == "json" else "neu"
                    (Path(cmd[-1]) / f"mtga_collection.{e}").write_text(inhalt, encoding="utf-8")
            return 0, ""

        app.run = run
        ok, msg = app.sammlung("laptop2")
        self.assertFalse(ok)
        self.assertIn("laptop2", msg)
        self.assertEqual((self.t / "out" / "mtga_collection.json").read_text(encoding="utf-8"), alt)
        self.assertIsNone(pcs.stand(str(self.t)))

    def test_zweiter_fehllauf_nimmt_alt_nicht_weg(self):
        """F-8-4: Ruecknahme unvollstaendig -> .alt bleibt; der naechste Sync legt eine neue Sicherung an."""
        src, out = self.t / "src", self.t / "out"
        src.mkdir()
        (out / "mtga_collection.json").write_text("O1", encoding="utf-8")
        (out / "mtga_collection.csv").write_text("C1", encoding="utf-8")
        quellen = [str(src / "mtga_collection.json"), str(src / "mtga_collection.csv")]
        for name, inhalt in (("json", "N1"), ("csv", "C2")):
            (src / f"mtga_collection.{name}").write_text(inhalt, encoding="utf-8")
        echt, aufrufe = os.replace, []

        def gesperrt(a, b):
            aufrufe.append(b)
            if len(aufrufe) >= 2:  # zweite Datei und Ruecknahme der ersten schlagen fehl
                raise PermissionError("gesperrt")
            return echt(a, b)

        with mock.patch("os.replace", gesperrt):
            fehler = pcs.ersetzen(str(out), quellen)
        self.assertIn("csv", fehler)
        self.assertEqual((out / "mtga_collection.json").read_text(encoding="utf-8"), "N1")
        self.assertEqual((out / "mtga_collection.json.alt").read_text(encoding="utf-8"), "O1")
        for name, inhalt in (("json", "N2"), ("csv", "C3")):
            (src / f"mtga_collection.{name}").write_text(inhalt, encoding="utf-8")
        self.assertEqual(pcs.ersetzen(str(out), quellen), "")
        self.assertEqual((out / "mtga_collection.json").read_text(encoding="utf-8"), "N2")
        self.assertEqual(sorted(p.name for p in out.glob("*.alt*")), ["mtga_collection.json.alt"])
        self.assertEqual((out / "mtga_collection.json.alt").read_text(encoding="utf-8"), "O1")

    def test_vermerken_gesperrt(self):
        """F-1-1: sync_stand.json kurz gesperrt -> Vermerk wird trotzdem geschrieben, kein .tmp-Rest."""
        echt, n = os.replace, [0]

        def gesperrt(a, b):
            if str(b).endswith("sync_stand.json") and n[0] == 0:
                n[0] += 1
                raise PermissionError("gesperrt")
            return echt(a, b)

        with mock.patch("os.replace", gesperrt):
            pcs.vermerken(str(self.t), "laptop2")
        self.assertEqual((n[0], pcs.stand(str(self.t))["pc"]), (1, "laptop2"))
        self.assertEqual(list((self.t / "out").glob("*.tmp")), [])


class Installation(unittest.TestCase):
    def setUp(self):
        (HIER / "pcs").mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=HIER / "pcs")
        self.t = Path(self.tmp.name)
        self.alt = mtga_export._reg_ordner, mtga_export.DB_GLOBS

    def tearDown(self):
        mtga_export._reg_ordner, mtga_export.DB_GLOBS = self.alt
        self.tmp.cleanup()

    def test_registry_vor_festen_pfaden(self):
        inst = self.t / "Eigene (x86) [MTGA]"  # Klammern: glob muss maskieren
        raw = inst / "MTGA_Data" / "Downloads" / "Raw"
        raw.mkdir(parents=True)
        (raw / "Raw_CardDatabase_aaa.mtga").write_bytes(b"")
        (raw / "Raw_CardDatabase_bbb.mtga").write_bytes(b"")
        fest = self.t / "fest"
        fest.mkdir()
        (fest / "Raw_CardDatabase_zzz.mtga").write_bytes(b"")
        mtga_export._reg_ordner = lambda: (str(inst),)
        mtga_export.DB_GLOBS = [str(fest / "Raw_CardDatabase*.mtga")]
        self.assertEqual(Path(mtga_export.db_pfad()).name, "Raw_CardDatabase_bbb.mtga")
        mtga_export._reg_ordner = lambda: ()
        self.assertEqual(Path(mtga_export.db_pfad()).name, "Raw_CardDatabase_zzz.mtga")
        mtga_export.DB_GLOBS = []
        self.assertIsNone(mtga_export.db_pfad())

    def test_steam_bibliotheken(self):
        (self.t / "steamapps").mkdir()
        (self.t / "steamapps" / "libraryfolders.vdf").write_text(
            '"libraryfolders"\n{\n "0"\n {\n  "path"\t\t"D:\\\\SteamLibrary"\n }\n}\n', encoding="utf-8"
        )
        self.assertEqual(mtga_export.steam_bibliotheken(str(self.t)), [str(self.t), "D:\\SteamLibrary"])
        self.assertEqual(mtga_export.steam_bibliotheken(str(self.t / "fehlt")), [str(self.t / "fehlt")])


class Zurueckholen(Basis):
    """Fehlgeschlagenes Holen laesst Sammlung und Anker stehen; keine .alt-Reste."""

    def setUp(self):
        super().setUp()
        stub = app.run

        def run(cmd, timeout=60):
            if cmd[0] == "scp" and Path(cmd[-1]).name.startswith("von-"):  # Sammlung holen: schlaegt fehl
                self.befehle.append(cmd)
                return 1, "scp: Verbindung abgebrochen"
            return stub(cmd, timeout)

        app.run = run

    def test_fehlgeschlagenes_holen(self):
        (self.t / "out" / "mtga_collection.json").write_text("alt", encoding="utf-8")
        self.liste([LAPTOP])
        ok, _ = app.sammlung("laptop2")
        self.assertFalse(ok)
        self.assertEqual((self.t / "out" / "mtga_collection.json").read_text(encoding="utf-8"), "alt")
        self.assertIsNone(pcs.stand(str(self.t)))  # kein Vermerk ohne erfolgreichen Sync

    def test_ersetzen_nimmt_schon_ersetzte_zurueck(self):
        out, quelle = self.t / "out", self.t / "von"
        quelle.mkdir()
        (quelle / "mtga_collection.json").write_text("neu", encoding="utf-8")
        (out / "mtga_collection.json").write_text("alt", encoding="utf-8")
        quellen = [str(quelle / "mtga_collection.json"), str(quelle / "mtga_collection.txt")]
        fehler = pcs.ersetzen(str(out), quellen)
        self.assertIn("Alte Sammlung bleibt", fehler)
        self.assertEqual((out / "mtga_collection.json").read_text(encoding="utf-8"), "alt")
        self.assertEqual([p.name for p in out.iterdir()], ["mtga_collection.json"])

    def test_ersetzen_ohne_alte_datei(self):
        out, quelle = self.t / "out", self.t / "von"
        quelle.mkdir()
        (quelle / "mtga_collection.json").write_text("neu", encoding="utf-8")
        quellen = [str(quelle / "mtga_collection.json"), str(quelle / "mtga_collection.txt")]
        self.assertTrue(pcs.ersetzen(str(out), quellen))
        self.assertEqual(list(out.iterdir()), [])  # die neue Datei wurde wieder entfernt

    def test_anker_nur_mit_gueltiger_antwort(self):
        (self.t / "anchors.json").write_text('["Opt:2"]', encoding="utf-8")
        tmp = self.t / "von-laptop2"
        tmp.mkdir()

        def holen(rc, inhalt):
            def run(cmd, timeout=60):
                (tmp / "anchors.json").unlink(missing_ok=True)
                if inhalt is not None:
                    (tmp / "anchors.json").write_text(inhalt, encoding="utf-8")
                return rc, ""

            return run

        for rc, inhalt in ((1, '["Opt:3"]'), (0, '["ohne Anzahl"]'), (0, "[]"), (0, None)):
            pcs.anker_zurueck(str(self.t), str(tmp), holen(rc, inhalt), [], r"C:/MTG/export")
            self.assertEqual((self.t / "anchors.json").read_text(encoding="utf-8"), '["Opt:2"]', (rc, inhalt))
        pcs.anker_zurueck(str(self.t), str(tmp), holen(0, '["Opt:3"]'), [], r"C:/MTG/export")
        self.assertEqual((self.t / "anchors.json").read_text(encoding="utf-8"), '["Opt:3"]')  # Gegenprobe


if __name__ == "__main__":
    unittest.main()
