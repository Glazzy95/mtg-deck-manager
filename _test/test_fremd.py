"""Test v1.1.0 (Schema ohne Format) Decks anderer Spieler ausblenden: decknamen.ist_fremd und der Filter in der Seite (nur Anzeige, keine Daten).
Start: python -I _test\test_fremd.py
"""

import sys
import unittest
from pathlib import Path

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

    def test_seite_blendet_nur_aus(self):
        """Template filtert DATA nur in der Anzeige (localStorage dm-fremd) und nimmt dann den Plan ohne fremde Decks."""
        t = (HERE / "spielweise.template.html").read_text(encoding="utf-8")
        self.assertIn('localStorage.getItem("dm-fremd")==="1"', t)
        self.assertIn("DATA.filter(d=>!d.fremd)", t)
        self.assertIn("INFO.plan=INFO.plan_eigen", t)
        self.assertIn('id="fremd"', t)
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
