"""Read-only memory scan of MTGA.exe for the collection block (Windows, ctypes only).
DE: Nur lesend (ReadProcessMemory). Sucht (Karten-ID, Anzahl)-Paare deiner Ankerkarten.
EN: Read-only (ReadProcessMemory). Looks for (card id, count) pairs of your anchor cards.
"""
import ctypes, ctypes.wintypes as wt, logging, re, struct, subprocess

log = logging.getLogger("memscan")
PROCESS_QUERY_INFORMATION, PROCESS_VM_READ = 0x0400, 0x0010
MEM_COMMIT, PAGE_NOACCESS, PAGE_GUARD = 0x1000, 0x01, 0x100
MAX_GAP, MIN_BLOCK, MAX_QTY = 24, 200, 1000
WINDOW = 4 * 1024 * 1024  # bytes read around each hit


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


def _read(h, addr, size):
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t(0)
    ok = ctypes.windll.kernel32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
    return buf.raw[:got.value] if got.value else b""


def _extract(data, hit_off, stride, known):
    """Walk outwards from a hit over (id, qty) pairs with the given stride (in 4-byte words); + byte range of the block."""
    n = len(data) // 4
    ints = struct.unpack_from(f"<{n}I", data)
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
        for base, size in _regions(h):
            if size < 4096 * 4:
                continue
            try:
                data = _read(h, base, size)
            except MemoryError:  # grosser Bereich ohne Speicher: ueberspringen, die Suche laeuft weiter
                log.info("region skipped: MemoryError size=%d", size)
                continue
            fertig = []  # fertig: Bereiche schon gelesener Listen
            for m in rx.finditer(data):
                off = m.start()
                if off % 4:
                    continue
                if any(a <= off <= b for a, b in fertig):
                    continue
                lo = max(0, off - WINDOW // 2)
                lo -= lo % 4
                win = data[lo: off + WINDOW // 2]
                klein, anz = None, len(fertig)
                for stride in (2, 3, 4):
                    blk, dupes, a, b = _extract(win, off - lo, stride, known)
                    if len(blk) < MIN_BLOCK:
                        klein = klein or (lo + a, lo + b)
                        continue
                    fertig.append((lo + a, lo + b))
                    hit = {pats[struct.pack("<II", k, v)] for k, v in blk.items()
                           if struct.pack("<II", k, v) in pats}
                    score = (len(hit), len(blk) - dupes)  # Groesse zaehlt: ein altes Bruchstueck ohne Dopplung schlug die Sammlung
                    log.info("candidate base=%#x stride=%d size=%d anchors=%d dupes=%d", base, stride, len(blk), len(hit), dupes)
                    if score > best_score:
                        best, best_score = blk, score
                if len(fertig) == anz:  # nur kleine Listen: denselben Bereich nicht fuer jeden Treffer neu lesen
                    fertig.append(klein)
    finally:
        ctypes.windll.kernel32.CloseHandle(h)
    if best is None or best_score[0] < min(len(anchors), 2):
        return None
    return best
