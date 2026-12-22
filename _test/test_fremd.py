"""Test v1.1.0 (Schema ohne Format) Decks anderer Spieler ausblenden: decknamen.ist_fremd und der Filter in der Seite (nur Anzeige, keine Daten).
Start: python -I _test\test_fremd.py
"""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

NODE = shutil.which("node")
HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import decknamen  # noqa: E402


class Fremd(unittest.TestCase):
    def test_erkennung(self):
        for name in ("Player_DrewB", "Precon_TLA_StoryDeck_Book1", "Standard-Player_X", "Explorer-Precon_Y-Z"):
            self.assertTrue(decknamen.ist_fremd(name), name)
        for name in ("Standard-P3-Izzet-Tempo", "Mein Player_Deck", "Playerless", "Standard-No-deck", "", None, 5):
            self.assertFalse(decknamen.ist_fremd(name), name)

    def test_ohne_format_praefix(self):
        """Schema ohne Format: IDs nach der Migration (Player_X, Player_X-2, Precon_...) bleiben fremd, eigene nicht."""
        for did in ("Player_DrewB", "Player_DrewB-2", "Precon_TLA_StoryDeck_Book1", "Precon_TLA_StoryDeck_Book1-2"):
            self.assertTrue(decknamen.ist_fremd(did), did)
            self.assertTrue(decknamen.ist_fremd(decknamen.ohne_format("Explorer-" + did)[1]), did)
        for did in ("P3-Izzet-Tempo", "B4-Izzet-Wizards-B4", "No-deck", "Izzet-Spellementals-Self"):
            self.assertFalse(decknamen.ist_fremd(did), did)

    def filtern(self, wahl, decks):
        """Fuehrt den Filter aus der Seite mit node aus; -> gezeigte Decks, alle fremden IDs, Plan, Wahl nach dem Umschalten."""
        t = (HERE / "spielweise.template.html").read_text(encoding="utf-8")
        a, b = t.index("const FREMD_IDS="), t.index("// aktuelles Deck je Modus")
        js = (
            f"const DATA={json.dumps(decks)},INFO={{plan:'alle',plan_eigen:'eigene'}},speicher={json.dumps(wahl)};"
            "const localStorage={getItem:k=>k in speicher?speicher[k]:null,setItem:(k,v)=>{speicher[k]=v}};"
            "let neu=0;const location={reload:()=>{neu++}};" + t[a:b] + "\nconst da=DATA.map(d=>d.id);fremdUm();"
            "console.log(JSON.stringify([da,FREMD_IDS,INFO.plan,speicher['dm-fremd'],neu]))"
        )
        r = subprocess.run([NODE, "-"], input=js, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    @unittest.skipUnless(NODE, "node fehlt")
    def test_filter_verhalten(self):
        """Verhalten statt Quelltext: fremde Decks weg oder da, Plan passend, Schalter kehrt die Wahl um und laedt neu."""
        decks = [{"id": "A"}, {"id": "Player_X", "fremd": True}, {"id": "B", "fremd": False}]
        for wahl in ({}, {"dm-fremd": "0"}):
            self.assertEqual(self.filtern(wahl, decks), [["A", "B"], ["Player_X"], "eigene", "1", 1])
        self.assertEqual(
            self.filtern({"dm-fremd": "1"}, decks), [["A", "Player_X", "B"], ["Player_X"], "alle", "0", 1]
        )
        self.assertEqual(self.filtern({}, [{"id": "A"}])[:3], [["A"], [], "alle"])  # keine fremden Decks

    def test_seite_liefert_kennzeichen(self):
        """Seitenbau liefert, was der Filter braucht."""
        self.assertIn('id="fremd"', (HERE / "spielweise.template.html").read_text(encoding="utf-8"))
        s = (HERE / "seite_bauen.py").read_text(encoding="utf-8")
        self.assertIn('d["fremd"] = decknamen.ist_fremd(d["id"])', s)
        self.assertIn('"plan_eigen"', s)

    def test_dialog_schalter_laedt_neu(self):
        """Import-Dialog: der Schalter wirkt erst nach dem Neuladen (Deckliste und Namen lesen ihn beim Laden)."""
        s = (HERE / "ui" / "sync.js").read_text(encoding="utf-8")
        self.assertIn("fremdNeu = true", s)
        self.assertIn("if (ergebnis || fremdNeu)", s)


if __name__ == "__main__":
    unittest.main()
