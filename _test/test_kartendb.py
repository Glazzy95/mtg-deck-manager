"""Test v1.0.2 kartendb.besitz (A7), kartendb.zulaessig (Alchemy), mtga_export._anker_speichern (A6): Sammlung ohne "A-", Arena-DB mit. python -I _test\test_kartendb.py
Importiert kartendb nur als Modul (main() laeuft nicht), liest keine Player.log.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import kartendb  # noqa: E402
import mtga_export  # noqa: E402


class Zuordnung(unittest.TestCase):
    def test_brawl_ist_historicbrawl(self):
        """App-Format Brawl = Arena HistoricBrawl (100 Karten); Arena-"Brawl" ist Standard-Brawl (60)."""
        self.assertEqual(kartendb.ARENA_NAME, {"Brawl": "HistoricBrawl"})
        self.assertEqual(kartendb.ARENA_NAME.get("Standard", "Standard"), "Standard")


class LeseKarten(unittest.TestCase):
    """lese_karten mit In-Memory-SQLite: Spalten ColorIdentity/Supertypes nur, wenn pragma sie meldet."""

    BASIS = ("TitleId,ExpansionCode,CollectorNumber,Types,Colors,OldSchoolManaText,Rarity,AbilityIds,Power,Toughness,"
             "IsRebalanced,IsToken")  # fmt: skip

    def db(self, extra):
        import sqlite3  # noqa: PLC0415

        con = sqlite3.connect(":memory:")
        con.execute(f"create table Cards ({self.BASIS}{extra})")
        return con

    def test_mit_spalten(self):
        con = self.db(",ColorIdentity,Supertypes")
        con.execute("insert into Cards values (1,'X','1','2','4','','3','',1,1,0,0,'4,2','2')")
        con.execute("insert into Cards values (2,'X','2','2','4','','3','',1,1,0,1,'','')")  # Token fehlt
        zeilen, hat = kartendb.lese_karten(con)
        self.assertTrue(hat)
        self.assertEqual([z[-2:] for z in zeilen], [("4,2", "2")])

    def test_ohne_spalten(self):
        con = self.db("")
        con.execute("insert into Cards values (1,'X','1','2','4','','3','',1,1,0,0)")
        zeilen, hat = kartendb.lese_karten(con)
        self.assertFalse(hat)
        self.assertEqual([z[-2:] for z in zeilen], [("", "")])


class Ausgaben(unittest.TestCase):
    """F-8-3: alle Ausgaben als .tmp schreiben, dann ersetzen; eine belegte CSV laesst alle alten Dateien stehen."""

    ITEMS = [{"count": 1, "name": "Sol Ring", "set": "cmm", "collector_number": "1"}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.out = Path(self.tmp.name)
        for n in ("json", "txt", "csv"):
            (self.out / f"mtga_collection.{n}").write_text("alt", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_alles_neu(self):
        self.assertEqual(mtga_export.ausgaben_schreiben(str(self.out), self.ITEMS, 1, None), "")
        self.assertEqual(json.loads((self.out / "mtga_collection.json").read_text(encoding="utf-8"))["total"], 1)
        self.assertIn("1 Sol Ring (CMM) 1", (self.out / "mtga_collection.txt").read_text(encoding="utf-8"))
        self.assertTrue((self.out / "mtga_collection.csv").read_text(encoding="utf-8").startswith("Count,Name,Edition"))
        self.assertEqual(list(self.out.glob("*.tmp")), [])

    def test_belegte_csv_laesst_alte_dateien(self):
        (self.out / "mtga_collection.csv").unlink()
        (self.out / "mtga_collection.csv").mkdir()  # belegt: Ersetzen schlaegt fehl
        self.assertEqual(mtga_export.ausgaben_schreiben(str(self.out), self.ITEMS, 1, None), "mtga_collection.csv")
        self.assertEqual((self.out / "mtga_collection.json").read_text(encoding="utf-8"), "alt")
        self.assertEqual((self.out / "mtga_collection.txt").read_text(encoding="utf-8"), "alt")
        self.assertEqual(list(self.out.glob("*.tmp")), [])


class Besitz(unittest.TestCase):
    def test_a_praefix(self):
        own = {"Opt": 2, "Fire": 1, "A-Fire": 3}
        self.assertEqual(kartendb.besitz(own, "A-Opt"), 2)  # Liste mit A-, Sammlung ohne
        self.assertEqual(kartendb.besitz(own, "Opt"), 2)
        self.assertEqual(kartendb.besitz(own, "A-Fire"), 3)  # exakter Treffer zuerst
        self.assertEqual(kartendb.besitz(own, "Nope"), 0)

    def test_allowed_title_ids(self):
        """Explorer: Reprint aus einem Set ausserhalb legalSets ist legal, wenn der Titel in allowedTitleIds steht."""
        regel = ({"DMU"}, {9}, {5})
        self.assertTrue(kartendb.im_format("DMU", 1, regel))
        self.assertTrue(kartendb.im_format("KLR", 5, regel))  # z. B. Fatal Push nur als KLR-Druck auf Arena
        self.assertFalse(kartendb.im_format("KLR", 6, regel))
        self.assertFalse(kartendb.im_format("DMU", 9, regel))  # gebannt schlaegt alles
        self.assertFalse(kartendb.im_format(None, 1, regel))

    def test_rebalanced_filter(self):
        self.assertFalse(kartendb.zulaessig("Standard", 1))
        self.assertFalse(kartendb.zulaessig("Explorer", 1))
        self.assertTrue(kartendb.zulaessig("Historic", 1))
        self.assertTrue(kartendb.zulaessig("Standard", 0))

    def test_anker_speichern(self):
        """A6: anchors.json atomar, nur Name:Anzahl der gefundenen Ankerkarten."""
        alt = mtga_export.HERE
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as t:
            mtga_export.HERE = t
            try:
                mtga_export._anker_speichern([("Sol Ring", 1, {10, 11}), ("Opt", 3, {20})], {11: 4, 99: 1})
            finally:
                mtga_export.HERE = alt
            self.assertEqual(
                json.loads((Path(t) / "anchors.json").read_text(encoding="utf-8")), ["Sol Ring:4", "Opt:3"]
            )
            self.assertFalse((Path(t) / "anchors.json.tmp").exists())

    def _lauf(self, argv, anker_datei, fehler=False, fake_log=False, sperre=None):
        """mtga_export.main() mit gefaelschter DB und Speicher-Scan in einem Temp-Ordner; liest keine Player.log."""
        import types

        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as t:
            tp = Path(t)
            if sperre:  # belegte Ausgabedatei: ein Ordner gleichen Namens verhindert das Ersetzen
                (tp / "out" / sperre).mkdir(parents=True)
            (tp / "anchors.json").write_text(json.dumps(anker_datei), encoding="utf-8")
            fake = types.ModuleType("memscan")
            fake.scan = lambda anchors, ids: {1: 3}
            alt = {
                k: getattr(mtga_export, k)
                for k in ("HERE", "LOGDIR", "OUTDIR", "ARENA_LOG_DIR", "load_db", "_anker_speichern")
            }
            mtga_export.HERE, mtga_export.LOGDIR, mtga_export.OUTDIR = t, str(tp / "logs"), str(tp / "out")
            mtga_export.ARENA_LOG_DIR = str(tp / "keinlog")
            if fake_log:  # erfundenes Log im Temp-Ordner, nie das echte Player.log
                (tp / "keinlog").mkdir()
                (tp / "keinlog" / "Player.log").write_text(
                    'PlayerInventory.GetPlayerCardsV3 {"1": 2}', encoding="utf-8"
                )
            mtga_export.load_db = lambda p: {1: ("Sol Ring", "cmm", "1", False)}
            if fehler:

                def boese(*a):
                    raise OSError("voll")

                mtga_export._anker_speichern = boese
            sys.modules["memscan"] = fake
            (tp / "db.sqlite").write_text("x", encoding="utf-8")
            sys.argv = ["x", "--db", str(tp / "db.sqlite"), *argv]
            try:
                rc = mtga_export.main()
            finally:
                for k, v in alt.items():
                    setattr(mtga_export, k, v)
                del sys.modules["memscan"]
                logging_close()
            ank = (tp / "anchors.json").read_text(encoding="utf-8") if (tp / "anchors.json").exists() else None
            return rc, (tp / "out" / "mtga_collection.csv").exists(), ank

    def test_anker_std_nach_ausgabe(self):
        """Standard-Anker werden nach dem Schreiben der Ausgaben erneuert; OSError bricht den Export nicht ab."""
        rc, csv_da, ank = self._lauf([], ["Sol Ring:1"])
        self.assertEqual((rc, csv_da, json.loads(ank)), (0, True, ["Sol Ring:3"]))
        rc, csv_da, ank = self._lauf([], ["Sol Ring:1"], fehler=True)
        self.assertEqual((rc, csv_da, json.loads(ank)), (0, True, ["Sol Ring:1"]))

    def test_anker_kommandozeile_ueberschreibt_nicht(self):
        rc, csv_da, ank = self._lauf(["--anchor", "Sol Ring:2"], ["Sol Ring:1"])
        self.assertEqual((rc, csv_da, json.loads(ank)), (0, True, ["Sol Ring:1"]))

    def test_leere_ankerdatei_log_weg(self):
        """anchors.json mit [] oder null: Log-Weg, Export rc 0, Datei bleibt (kein UnboundLocalError)."""
        for leer in ([], None):
            rc, csv_da, ank = self._lauf([], leer, fake_log=True)
            self.assertEqual((rc, csv_da, json.loads(ank)), (0, True, leer))

    def test_gesperrt_rc_1_anker_bleibt(self):
        """F-8-3: belegte Ausgabedatei -> Exit 1, Standard-Anker wird nicht erneuert."""
        rc, _, ank = self._lauf([], ["Sol Ring:1"], sperre="mtga_collection.csv")
        self.assertEqual((rc, json.loads(ank)), (1, ["Sol Ring:1"]))


class Sammlungslog(unittest.TestCase):
    def test_kaputter_inventarblock(self):
        """Block mit null oder Infinity als Anzahl bricht die Suche nicht ab; der letzte gueltige Block gilt."""
        gut = 'PlayerInventory.GetPlayerCards {"payload":{"1":2}}\n'
        for kaputt in (
            'PlayerInventory.GetPlayerCards {"payload":{"1":null}}\n',
            'PlayerInventory.GetPlayerCards {"payload":{"1":Infinity}}\n',
        ):
            self.assertEqual(mtga_export.find_collection(gut + kaputt), {1: 2})
            self.assertEqual(mtga_export.find_collection(kaputt + gut), {1: 2})


def logging_close():
    import logging

    logging.shutdown()
    logging.getLogger().handlers.clear()


if __name__ == "__main__":
    unittest.main()
