"""test_memscan 1.0.0: Suche der Sammlung in erfundenem Speicher, ohne Arena. Start: python -I _test\\test_memscan.py"""

import ctypes
import os
import struct
import subprocess
import sys
import time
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

    def test_viele_verstreute_treffer(self):
        """#8: 20000 einzelne Anker-Paare ausserhalb der Sammlung kosten Sekundenbruchteile, nicht Minuten."""
        einzeln = (struct.pack("<II", 1010, 3) + bytes(400)) * 20_000
        t = time.monotonic()
        self.assertEqual(len(self.suche(einzeln + liste(5000) + bytes(20_000))), 5000)
        self.assertLess(time.monotonic() - t, 20)

    def test_grosser_bereich_in_bloecken(self):
        """#8: kein Puffer ueber BLOCK; eine Sammlung auf der Blockgrenze wird ganz gefunden."""
        speicher = bytes(290_000) + liste(5000) + bytes(400_000)
        groessen = []

        def lesen(_h, addr, size):
            groessen.append(size)
            return speicher[addr : addr + size]

        with (
            mock.patch.object(memscan, "BLOCK", 300_000),
            mock.patch.object(memscan, "OVERLAP", 60_000),
            mock.patch.object(memscan, "find_pid", os.getpid),
            mock.patch.object(memscan, "_regions", lambda _h: [(0, len(speicher))]),
            mock.patch.object(memscan, "_read", lesen),
        ):
            self.assertEqual(len(memscan.scan(ANKER, BEKANNT)), 5000)
        self.assertLessEqual(max(groessen), 300_000)
        self.assertGreater(len(groessen), 1)

    def test_echtes_lesen(self):
        """_read holt Bytes aus dem eigenen Prozess (echter ReadProcessMemory-Aufruf)."""
        quelle = ctypes.create_string_buffer(liste(300))
        h = ctypes.windll.kernel32.OpenProcess(0x0410, False, os.getpid())
        try:
            self.assertEqual(bytes(memscan._read(h, ctypes.addressof(quelle), 2400)), liste(300))
            self.assertEqual(len(memscan._read(h, 0, 4096)), 0)  # nicht lesbar: leer
        finally:
            ctypes.windll.kernel32.CloseHandle(h)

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
