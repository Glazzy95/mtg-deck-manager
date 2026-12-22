"""Read-only memory scan of MTGA.exe for the collection block (Windows, ctypes only).
DE: Nur lesend (ReadProcessMemory). Sucht (Karten-ID, Anzahl)-Paare deiner Ankerkarten.
EN: Read-only (ReadProcessMemory). Looks for (card id, count) pairs of your anchor cards.
"""
import ctypes, ctypes.wintypes as wt, logging, re, struct, subprocess

log = logging.getLogger("memscan")
PROCESS_QUERY_INFORMATION, PROCESS_VM_READ = 0x0400, 0x0010
MEM_COMMIT, PAGE_NOACCESS, PAGE_GUARD = 0x1000, 0x01, 0x100
MAX_GAP, MIN_BLOCK, MAX_QTY = 24, 200, 1000
BLOCK = 64 * 1024 * 1024  # bytes read at once
OVERLAP = 4 * 1024 * 1024  # a collection on a block border is complete in one of the two blocks (it is below 1 MB)


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]


def find_pid():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq MTGA.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True, errors="replace").stdout  # Meldung mit Umlaut in OEM-Kodierung
    m = re.search(r'"MTGA.exe","(\d+)"', out)
    return int(m.group(1)) if m else None


def _regions(h):
    k = ctypes.windll.kernel32
    k.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
    addr, mbi = 0, MBI()
    while addr < 0x7FFFFFFFFFFF and k.VirtualQueryEx(h, addr, ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base, size = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == MEM_COMMIT and not (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD)) and mbi.Protect:
            yield base, size
        addr = base + size


def _blocks(regions):
    """Split big regions into overlapping blocks: no single buffer above BLOCK."""
    for base, size in regions:
        off = 0
        while size - off > BLOCK:
            yield base + off, BLOCK
            off += BLOCK - OVERLAP
        yield base + off, size - off


def _read(h, addr, size):
    buf, got = bytearray(size), ctypes.c_size_t(0)
    ctypes.windll.kernel32.ReadProcessMemory(
        h, ctypes.c_void_p(addr), (ctypes.c_char * size).from_buffer(buf), ctypes.c_size_t(size), ctypes.byref(got))
    return memoryview(buf)[:got.value]  # no second copy


def _extract(ints, hit_off, stride, known):
    """Walk outwards from a hit over (id, qty) pairs with the given stride (in 4-byte words); + byte range of the block."""
    n = len(ints)
    h = hit_off // 4
    blk, dupes, von, bis = {}, 0, h, h
    for step in (-stride, stride):
        i, miss = (h if step > 0 else h - stride), 0
        while 0 <= i and i + 1 < n:
            k, v = ints[i], ints[i + 1]
            if k in known and 1 <= v <= MAX_QTY:
                if k in blk:
                    dupes += 1
                else:
                    blk[k] = v
                miss, von, bis = 0, min(von, i), max(bis, i)
            else:
                miss += 1
                if miss > MAX_GAP:
                    break
            i += step
    return blk, dupes, von * 4, bis * 4


def scan(anchors, known):
    """anchors: list of (name, qty, set_of_ids). Returns {grpId: count} or None."""
    pid = find_pid()
    if not pid:
        raise RuntimeError("MTGA.exe not running")
    h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not h:
        raise PermissionError("OpenProcess failed (run as administrator?)")
    pats = {}
    for ai, (_, qty, ids) in enumerate(anchors):
        for gid in ids:
            pats[struct.pack("<II", gid, qty)] = ai
    rx = re.compile(b"|".join(re.escape(p) for p in pats), re.S)
    best, best_score = None, (-1, 0)
    try:
        for base, size in _blocks(_regions(h)):
            if size < 4096 * 4:
                continue
            try:
                data = _read(h, base, size)
            except MemoryError:  # grosser Bereich ohne Speicher: ueberspringen, die Suche laeuft weiter
                log.info("region skipped: MemoryError size=%d", size)
                continue
            ints = memoryview(data)[: len(data) // 4 * 4].cast("I")  # einmal je Bereich, ohne Kopie
            # Ende der schon gelesenen Listen. Treffer kommen aufsteigend und jede Liste enthaelt ihren Treffer:
            # ein Treffer bis hierhin liegt also in einer gelesenen Liste.
            gelesen = -1
            for m in rx.finditer(data):
                off = m.start()
                if off % 4 or off <= gelesen:
                    continue
                klein, gross = None, -1
                for stride in (2, 3, 4):
                    blk, dupes, _, b = _extract(ints, off, stride, known)
                    if len(blk) < MIN_BLOCK:
                        klein = b if klein is None else klein
                        continue
                    gross = max(gross, b)
                    hit = {pats[struct.pack("<II", k, v)] for k, v in blk.items()
                           if struct.pack("<II", k, v) in pats}
                    score = (len(hit), len(blk) - dupes)  # Groesse zaehlt: ein altes Bruchstueck ohne Dopplung schlug die Sammlung
                    log.info("candidate base=%#x stride=%d size=%d anchors=%d dupes=%d", base, stride, len(blk), len(hit), dupes)
                    if score > best_score:
                        best, best_score = blk, score
                gelesen = gross if gross >= 0 else klein  # nur kleine Listen: auch nicht fuer jeden Treffer neu lesen
    finally:
        ctypes.windll.kernel32.CloseHandle(h)
    if best is None or best_score[0] < min(len(anchors), 2):
        return None
    return best
