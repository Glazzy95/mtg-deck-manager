"""test_memscan 1.0.0: Suche der Sammlung in erfundenem Speicher, ohne Arena. Start: python -I _test\\test_memscan.py"""

import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import memscan  # noqa: E402

BEKANNT = set(range(1000, 7000))
ANKER = [(str(i), 3, {i}) for i in (1010, 1020, 1030)]


def liste(n, doppelt=0):
    """n Karten mit je 3 Kopien als (id, anzahl); doppelt = so viele Karten stehen zweimal da."""
    ids = [*range(1000, 1000 + n), *range(1000, 1000 + doppelt)]
    return b"".join(struct.pack("<II", i, 3) for i in ids)


class T(unittest.TestCase):
    def suche(self, speicher):
        with (
            mock.patch.object(memscan, "find_pid", os.getpid),
            mock.patch.object(memscan, "_regions", lambda _h: [(0, len(speicher))]),
            mock.patch.object(memscan, "_read", lambda *_a: speicher),
        ):
            return memscan.scan(ANKER, BEKANNT)

    def test_groesse_schlaegt_bruchstueck(self):
        luecke = bytes(200_000)
        for erst, dann in ((liste(250), liste(5000, 1)), (liste(5000, 1), liste(250))):
            self.assertEqual(len(self.suche(luecke + erst + luecke + dann + luecke)), 5000)

    def test_kleine_liste_verdeckt_nichts(self):
        self.assertEqual(len(self.suche(bytes(20_000) + liste(40) + bytes(200_000) + liste(5000))), 5000)

    def test_wiederholte_kleine_liste(self):
        """Viele Anker-Treffer in einem unbrauchbaren Bereich: er wird einmal gelesen, nicht je Treffer."""
        with mock.patch.object(memscan, "_extract", wraps=memscan._extract) as lesen:
            self.assertEqual(len(self.suche(bytes(20_000) + liste(40) * 50 + bytes(200_000) + liste(5000))), 5000)
        self.assertLess(lesen.call_count, 10)

    def test_leer(self):
        self.assertIsNone(self.suche(bytes(100_000)))

    def test_speicherfehler_ueberspringt_bereich(self):
        """MemoryError beim Lesen eines grossen Bereichs: er wird uebersprungen, die Suche laeuft in den anderen weiter."""
        speicher = bytes(200_000) + liste(5000) + bytes(200_000)

        def lesen(_h, addr, _size):
            if addr == 0:
                raise MemoryError
            return speicher

        with (
            mock.patch.object(memscan, "find_pid", os.getpid),
            mock.patch.object(memscan, "_regions", lambda _h: [(0, 3 << 30), (1 << 32, len(speicher))]),
            mock.patch.object(memscan, "_read", lesen),
        ):
            self.assertEqual(len(memscan.scan(ANKER, BEKANNT)), 5000)

    def test_arena_zu(self):
        """tasklist meldet auf deutschem Windows "ausgeführt" in OEM-Kodierung: kein Absturz, sondern None."""
        echt = subprocess.run
        text = "sys.stdout.buffer.write(b'INFORMATION: ausgef\\x81hrt')"
        with mock.patch.object(
            memscan.subprocess, "run", lambda _c, **k: echt([sys.executable, "-c", "import sys;" + text], check=False, **k)
        ):
            self.assertIsNone(memscan.find_pid())

    def test_arena_gefunden(self):
        """Positiv: tasklist-Zeile mit PID wird gefunden, auch nach einer Meldung mit fremdem OEM-Byte."""
        echt = subprocess.run
        roh = b'INFORMATION: ausgef\x81hrt\r\n"MTGA.exe","12345","Konsole","1","500.000 K"\r\n'
        code = f"import sys; sys.stdout.buffer.write({roh!r})"
        with mock.patch.object(
            memscan.subprocess, "run", lambda _c, **k: echt([sys.executable, "-c", code], check=False, **k)
        ):
            self.assertEqual(memscan.find_pid(), 12345)


if __name__ == "__main__":
    unittest.main()
