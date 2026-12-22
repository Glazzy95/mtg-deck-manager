"""Test sets.py v1.0.2: Fake-DB (Filter), DB-Cache, handgerechneter Erwartungswert, Sortierung. Aufruf: python -I _test\test_sets.py"""

import json
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import sets  # noqa: E402

(HERE / "sets").mkdir(exist_ok=True)
TMP = tempfile.TemporaryDirectory(dir=HERE / "sets")  # raeumt am Ende auf
T = Path(TMP.name)
db = T / "fake.sqlite"
c = sqlite3.connect(db)
c.execute("create table Localizations_enUS (LocId int, Formatted int, Loc text)")
c.execute(
    "create table Cards (GrpId int, TitleId int, ExpansionCode text, Rarity int, IsToken int, IsPrimaryCard int, "
    "IsRebalanced int, IsDigitalOnly int)"
)
# (Name, Set, Rarity, Token, Primary, Rebalanced, Digital)
karten = [
    ("C1", "AAA", 2, 0, 1, 0, 0),
    ("C2", "AAA", 2, 0, 1, 0, 0),
    ("U1", "AAA", 3, 0, 1, 0, 0),
    ("R1", "AAA", 4, 0, 1, 0, 0),
    ("R2", "AAA", 4, 0, 1, 0, 0),
    ("M1", "AAA", 5, 0, 1, 0, 0),
    ("Forest", "AAA", 1, 0, 1, 0, 0),
    ("Tok", "AAA", 2, 1, 1, 0, 0),
    ("Back", "AAA", 2, 0, 0, 0, 0),
    ("A-Bolt", "AAA", 4, 0, 1, 0, 0),
    ("Reb", "AAA", 4, 0, 1, 1, 0),
    ("Dig", "AAA", 4, 0, 1, 0, 1),
    ("C1", "BBB", 2, 0, 1, 0, 0),
    ("U9", "BBB", 3, 0, 1, 0, 0),
    ("R9", "BBB", 4, 0, 1, 0, 0),
    ("M9", "BBB", 5, 0, 1, 0, 0),
]
for i, (n, s, r, tk, pr, rb, dg) in enumerate(karten, 1):
    c.execute("insert into Localizations_enUS values (?,?,?)", (i, 0, n))
    c.execute("insert into Cards values (?,?,?,?,?,?,?,?)", (i, i, s, r, tk, pr, rb, dg))
c.commit()
c.close()
d = sets.lade_db(str(db))
assert sorted(d["AAA"]) == ["C1", "C2", "M1", "R1", "R2", "U1"], d["AAA"]
assert sorted(d["BBB"]) == ["C1", "M9", "R9", "U9"]
print("OK   Filter (Token, Rueckseite, A-, Rebalanced, Digital, Grundland raus)")

# 1.0.6: Datei-Cache der Arena-DB: gleiches Ergebnis, zweiter Aufruf ohne DB, neue mtime oder kaputter Cache -> neu
dbcache = T / "sets_db.json"
assert sets.lade_db_cache(str(db), dbcache) == d and dbcache.exists()
echt, zaehler = sets.lade_db, []
sets.lade_db = lambda p: zaehler.append(p) or echt(p)
assert sets.lade_db_cache(str(db), dbcache) == d and zaehler == [], "Cache-Treffer liest die DB nicht"
os.utime(db, (time.time() + 5,) * 2)
assert sets.lade_db_cache(str(db), dbcache) == d and len(zaehler) == 1, "neue mtime (Arena-Update): neu lesen"
dbcache.write_text("{kaputt", encoding="utf-8")
assert sets.lade_db_cache(str(db), dbcache) == d and len(zaehler) == 2, "kaputter Cache: neu lesen"
sets.lade_db = echt
print("OK   lade_db_cache (Treffer, Arena-Update, kaputter Cache)")

dd = T / "decks"
dd.mkdir()
(dd / "a.txt").write_text("4x Opt (ABC) 12\n3 Bolt\n\n1 Bolt\n2 Side Only\n", encoding="utf-8")
(dd / "b.txt").write_text("Deck\n2 Opt\n", encoding="utf-8")
assert sets.deck_bedarf(dd) == {"Opt": 4, "Bolt": 4, "Side Only": 2}, sets.deck_bedarf(
    dd
)  # B16: Main+Side, max je Deck
(dd / "c.txt").write_bytes(b"1 Caf\xe9 Nur\n")  # nicht UTF-8: kein Abbruch
assert sets.deck_bedarf(dd)["Opt"] == 4
print("OK   deck_bedarf (parse, Main+Side, max ueber Decks, Nicht-UTF-8)")

regeln = json.loads((HERE.parent / "pack_regeln.json").read_text(encoding="utf-8"))
regeln["mythic_rate"] = 0.2  # runde Zahl fuers Handrechnen
besitz = {"C1": 4, "C2": 3, "U1": 4, "R1": 4, "M1": 1, "C9": 4}
bedarf = {"R2": 2, "M1": 1, "R9": 2}  # M1: 1 besessen, 1 gebraucht -> nicht fehlend
rows = sets.rechnen(d, besitz, bedarf, regeln, {"AAA"}, {"AAA": "Alpha"})
a = next(x for x in rows if x["code"] == "AAA")
# AAA mit Duplikatschutz (Rare/Mythic): C 1/2 neu: 5*0.5 = 2.5; U 0/1: 0; Rare: R2 fehlt (neu>0) -> 0.8*1 = 0.8;
# Mythic: M1 hat 1 Kopie (neu>0) -> 0.2*1 = 0.2; Summe 3.5
assert a["ev_neu"] == 3.5, a["ev_neu"]
# Deck: nur R2 fehlt fuers Deck: Rare 0.8 * (brauch 1 / neu 1) = 0.8; Mythic M1: besitz 1 >= bedarf 1 -> 0
assert a["ev_deck"] == 0.8, a["ev_deck"]
assert a["r"]["common"] == {"gesamt": 2, "komplett": 1, "fehlend": 1, "anteil": 0.5}
assert a["r"]["rare"]["fehlend"] == 4 and a["r"]["mythic"]["fehlend"] == 3
assert a["name"] == "Alpha" and a["standard"] is True and a["wc"] == round(sum(regeln["wildcards_je_pack"].values()), 3)
print("OK   Erwartungswert handgerechnet mit Duplikatschutz (3.5 / 0.8), Fortschritt")
b = next(x for x in rows if x["code"] == "BBB")
# BBB: C 1/1 komplett, U 1 neu, R 1 neu, M 1 neu: 0 + 2 + 0.8 + 0.2 = 3.0; Deck: R9 -> 0.8
assert b["ev_neu"] == 3.0 and b["ev_deck"] == 0.8 and b["name"] == "BBB" and not b["standard"]
assert [x["code"] for x in rows] == ["AAA", "BBB"], "EV Deck gleich (0.8), dann EV neu absteigend (3.5 vor 3.0)"
print("OK   Sortierung nach EV, Codename als Fallback")

# setnamen: Cache frisch -> kein Netz; Code fehlt (Cache > 1 Tag) oder Cache > 30 Tage -> neu laden
calls = []
sets.preise._http = lambda pfad, *a: (
    calls.append(pfad) or {"data": [{"code": "aaa", "name": "Alpha"}, {"code": "ccc", "name": "Gamma"}]}
)
cache = T / "namen.json"
assert sets.setnamen(cache) == {"AAA": "Alpha", "CCC": "Gamma"} and calls == ["/sets"], "ohne Cache laden"
assert sets.setnamen(cache, codes=["AAA"]) == {"AAA": "Alpha", "CCC": "Gamma"} and len(calls) == 1, "frisch, kein Netz"
assert sets.setnamen(cache, codes=["ZZZ"]) and len(calls) == 1, "fehlender Code, Cache jung: kein Netz"
os.utime(cache, (time.time() - 2 * 86400,) * 2)
sets.setnamen(cache, codes=["ZZZ"])
assert len(calls) == 2, "fehlender Code, Cache > 1 Tag: neu laden"
os.utime(cache, (time.time() - 31 * 86400,) * 2)
sets.setnamen(cache)
assert len(calls) == 3, "Cache > 30 Tage: neu laden"


def kaputt(*a):
    raise OSError("weg")


sets.preise._http = kaputt
os.utime(cache, (time.time() - 31 * 86400,) * 2)
assert sets.setnamen(cache)["AAA"] == "Alpha", "Netz weg: alter Cache bleibt"
print("OK   setnamen Cache (30 Tage, fehlender Code, Netz weg)")
cache.write_text("{kaputt", encoding="utf-8")
assert sets.setnamen(cache) == {}, "kaputter Cache + Netz weg: leer statt Absturz"
sets.preise._http = lambda pfad, *a: {"data": [{"code": "aaa", "name": "Alpha"}]}
assert sets.setnamen(cache) == {"AAA": "Alpha"}, "kaputter Cache: neu laden"
assert json.loads(cache.read_text(encoding="utf-8")) == {"AAA": "Alpha"} and not cache.with_suffix(".json.tmp").exists()
print("OK   kaputter Cache")
# F-3-4: Rare-Slot, Titel A besessen 4 / Deck 5 (ueber dem Cap), Titel B neu: EV_deck ueberschreitet das Slotgewicht nicht
zr = sets.rechnen({"ZZZ": {"A": "rare", "B": "rare"}}, {"A": 4}, {"A": 5, "B": 1}, regeln, set(), {})
gew_rare = regeln["slots"]["rare"] * (1 - regeln["mythic_rate"])
assert zr[0]["ev_deck"] == round(gew_rare, 3), zr[0]["ev_deck"]
print("OK   EV Deck Rare: brauch nur ueber neue Titel")
TMP.cleanup()
print("alle Tests ok")
