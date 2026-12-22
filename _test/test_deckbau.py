import importlib.util
import json, os, shutil, subprocess, sys, tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.makedirs(os.path.join(SRC, "_test", "sb"), exist_ok=True)
_tmp = tempfile.TemporaryDirectory(dir=os.path.join(SRC, "_test", "sb"))
T = _tmp.name
for d in ("out", "decks", "logs"):
    os.makedirs(os.path.join(T, d))
shutil.copy(os.path.join(SRC, "deckbau.py"), T)
shutil.copy(os.path.join(SRC, "papierregeln.py"), T)
shutil.copy(os.path.join(SRC, "decknamen.py"), T)  # --alle: ist_fremd
w = lambda p, s: open(os.path.join(T, p), "w", encoding="utf-8").write(s)
w("wildcards.json", '{"common":20,"uncommon":5,"rare":5,"mythic":5}')
w(
    "out/mtga_collection.json",
    json.dumps({"cards": [{"count": 2, "name": "Opt", "set": "fdn", "collector_number": "512"}]}),
)
k = lambda s: {"seltenheit": s, "set": "xyz", "nr": "7", "besitz": 0}
w(
    "out/karten_Standard.json",
    json.dumps(
        {
            "format": "Standard",
            "karten": {
                "Opt": dict(k("common"), besitz=2),
                "Bolt": k("common"),
                "Crab": k("common"),
                "Forest": k("land"),
            },
        }
    ),
)
rc = lambda *a: subprocess.run(
    [sys.executable, "-I", os.path.join(T, "deckbau.py"), *a], capture_output=True, text=True, cwd=T
)
ok = lambda c, m: print(("OK   " if c else "FAIL ") + m) or (c or sys.exit(1))

# Suffix, Sideboard, Basisland, 60 Karten
w(
    "decks/a.txt",
    "# Format: Standard\nDeck\n4 Opt (FDN) 512\n4 Bolt (FDN) 1\n52 Forest (FIN) 300\n\nSideboard\n2 Crab\n",
)
r = rc("a")
out = open(os.path.join(T, "out/deck_a.arena.txt")).read()
ok(r.returncode == 0, "einzel exit 0: " + r.stdout)
ok("Sideboard" in out and out.index("Crab") > out.index("Sideboard") > out.index("Bolt"), "Sideboard getrennt")
ok("Opt (FDN) 512" in out and "2 Bolt (XYZ) 7" not in out and "4 Bolt (XYZ) 7" in out, "Suffix/Craft-Set")
ok("Forest" in out and "MISSING: Opt: 2" in r.stdout, "Basisland frei, Opt fehlen 2")
# Ueberbudget (common 1) -> Exit 1; --alle
w("wildcards.json", '{"common":1,"uncommon":5,"rare":5,"mythic":5}')
r = rc("--alle")
ok(r.returncode == 1 and "Budget common" in r.stdout, "Ueberbudget exit 1: " + r.stdout)
# Decks anderer Spieler (Arena-Vorlagen) prueft --alle nicht: illegale Karten dort sind kein Fehler
w("wildcards.json", '{"common":20,"uncommon":5,"rare":5,"mythic":5}')
w("decks/Player_X.txt", "# Format: Standard\n4 Fatal Push\n56 Forest\n")
w("decks/Precon_TLA_Y.txt", "# Format: Standard\n4 Nope\n")
r = rc("--alle")
ok(r.returncode == 0 and "Uebersprungen: 2" in r.stdout and "Fatal Push" not in r.stdout, "--alle ohne fremde Decks: " + r.stdout)
os.remove(os.path.join(T, "decks/Player_X.txt"))
os.remove(os.path.join(T, "decks/Precon_TLA_Y.txt"))
w("wildcards.json", '{"common":1,"uncommon":5,"rare":5,"mythic":5}')
r = rc("a")
ok(r.returncode == 3, "einzel nur Budget ueberschritten exit 3: " + r.stdout)
w("decks/k.txt", "# Format: Standard\n4 Opt\n55 Forest\n")
r = rc("k")
ok(r.returncode == 1, "einzel 59 Karten exit 1 (Regelfehler)")
# illegale Karte
w("decks/b.txt", "4 Opt\n4 Nope\n52 Forest\n")
r = rc("b")
ok(r.returncode == 1 and "Nope nicht legal" in r.stdout, "illegale Karte")
# fehlende JSON -> Exit 2
w("decks/c.txt", "# Format: Historic\n60 Forest\n")
r = rc("c")
ok(r.returncode == 2, "fehlende Daten exit 2")
# F6: mehr als 60 ok, Snow-Covered/Wastes frei, "any number" ohne 4er-Limit
w(
    "out/karten_Standard.json",
    json.dumps(
        {
            "format": "Standard",
            "karten": {
                "Opt": dict(k("common"), besitz=2),
                "Bolt": k("common"),
                "Crab": k("common"),
                "Forest": k("land"),
                "Rats": dict(k("common"), text="A deck can have any number of cards named CARDNAME."),
            },
        }
    ),
)
H = "# Format: Standard" + chr(10)
deck = lambda n, s: w(f"decks/{n}.txt", H + s)
deck("m", "4 Opt" + chr(10) + "57 Forest" + chr(10))
r = rc("m")
ok("Hauptdeck" not in r.stdout, "61 Karten ok: " + r.stdout)
deck("s", "4 Opt" + chr(10) + "20 Snow-Covered Forest" + chr(10) + "20 Wastes" + chr(10) + "16 Forest" + chr(10))
r = rc("s")
ok("mehr als 4" not in r.stdout, "Snow-Covered/Wastes frei: " + r.stdout)
deck("v", "20 Rats" + chr(10) + "40 Forest" + chr(10))
r = rc("v")
ok("mehr als 4" not in r.stdout, "any number: " + r.stdout)
ok("MISSING: Rats: 4 " in r.stdout, "any number: 0 besessen -> nur 4 fehlen: " + r.stdout)
w(
    "out/karten_Standard.json",
    json.dumps(
        {
            "format": "Standard",
            "karten": {
                "Rats": dict(
                    k("common"), besitz=4, set="rtr", nr="9", text="A deck can have any number of cards named CARDNAME."
                ),
                "Forest": k("land"),
            },
        }
    ),
)
r = rc("v")
out = open(os.path.join(T, "out/deck_v.arena.txt")).read()
ok(
    "MISSING" not in r.stdout and "20 Rats (RTR) 9" in out,
    "any number: 4 besessen reichen, Export 20: " + r.stdout + out,
)
deck("q", "8 Opt" + chr(10) + "52 Forest" + chr(10))
r = rc("q")
ok("Opt mehr als 4" in r.stdout, "8 Opt Fehler")
# A18: Foil-Marke, "4x", Doppelkarte, Komma im Namen
sp = importlib.util.spec_from_file_location("deckbau_t", os.path.join(T, "deckbau.py"))
db = importlib.util.module_from_spec(sp)
sys.path.insert(0, T)
sp.loader.exec_module(db)
_, mn, _, su = db.parse_lines(["1 Sol Ring (CMM) 400 *F*", "4x Opt", "1 Fire // Ice", "1 Jace, the Mind Sculptor (A25) 65", "2 Opt (FDN) 512 *E*"])
ok(mn == {"Sol Ring": 1, "Opt": 6, "Fire // Ice": 1, "Jace, the Mind Sculptor": 1}, "A18 Parser: " + str(mn))
_, m2, _, _ = db.parse_lines(["4X Opt", "1 Sol Ring *F*", "1 Sol Ring *E*"])
ok(m2 == {"Opt": 4, "Sol Ring": 2}, "Parser 4X, *F* ohne Set: " + str(m2))
ok(su["Sol Ring"] == ("CMM", "400") and su["Opt"] == ("FDN", "512"), "A18 Suffix: " + str(su))
# F-7-1: Anzahl mit mehr als 6 Stellen: Zeile uebergangen, kein ValueError (int() ab 4301 Ziffern)
_, m3, _, _ = db.parse_lines(["9" * 5000 + " Island", "4 Opt", "12345678 Opt"])
ok(m3 == {"Opt": 4} and db.menge_zu_gross(["9" * 5000 + " Island"]) and not db.menge_zu_gross(["4 Opt", "123456 Opt"]), "grosse Menge: " + str(m3))
# A2: Cache folgt der Aenderung der Kartendatei (mtime); injizierte Testdaten bleiben
p = os.path.join(T, "out", "karten_Standard.json")
db.P = lambda *a: os.path.join(T, *a)
a1 = db.kartendb("Standard")
w("out/karten_Standard.json", json.dumps({"format": "Standard", "karten": {"Neu": k("rare")}}))
os.utime(p, (os.path.getmtime(p) + 5, os.path.getmtime(p) + 5))
ok("Neu" in db.kartendb("Standard")["karten"] and "Opt" not in db.kartendb("Standard")["karten"], "A2 mtime laedt neu")
db._cache["Standard"] = {"karten": {"Syn": {}}}  # wie budget._syn
ok("Syn" in db.kartendb("Standard")["karten"], "A2 eingespielte Daten bleiben")
db._cache.clear()  # Wettlauf: Cache leer zwischen Pruefung und Zugriff -> kein KeyError, Datei wird neu gelesen
ok("Neu" in db.kartendb("Standard")["karten"], "A2 nach clear wieder von Datei")
db._cache.clear()
ok("Neu" in db.kartendb("Standard")["karten"], "A2 nach clear wieder von Datei")
# Brawl: Commander-Block -> side, 100 Karten, Singleton, Identitaet, Export "Commander, Deck"
def kb(**kw):
    return dict(k("common"), **kw)


w(
    "out/karten_Brawl.json",
    json.dumps(
        {
            "format": "Brawl",
            "karten": {
                "Boss": kb(typ="Cre", farbe="UR", kosten="3UR"),
                "Opt": kb(typ="Inst", farbe="U", kosten="U"),
                "Mal": kb(typ="Inst", farbe="B", kosten="B"),
                "Stein": kb(typ="Art", kosten="2"),
                "Wurf": kb(typ="Inst", farbe="", kosten="1", text="Add {G}."),
                "Island": k("land"),
            },
        }
    ),
)
w("wildcards.json", '{"common":20,"uncommon":5,"rare":5,"mythic":5}')
BR = "# Format: Brawl" + chr(10)
w("decks/br.txt", BR + "Commander\n1 Boss\n\nDeck\n1 Opt\n1 Stein\n97 Island\n")
r = rc("br")
out = open(os.path.join(T, "out/deck_br.arena.txt")).read()
ok(r.returncode == 0 and "FEHLER" not in r.stdout, "Brawl ok: " + r.stdout)
ok(out.startswith("Commander\n1 Boss") and "\n\nDeck\n" in out and "Sideboard" not in out, "Brawl-Export: " + out)
for name, text, wort in (
    ("b1", "Commander\n1 Boss\n\nDeck\n1 Opt\n96 Island\n", "98 Karten statt genau 100"),
    ("b2", "Deck\n1 Boss\n1 Opt\n98 Island\n", "genau 1 Kommandeur"),
    ("b3", "Commander\n1 Boss\n\nDeck\n2 Opt\n97 Island\n", "Opt mehrfach"),
    ("b4", "Commander\n1 Boss\n\nDeck\n1 Mal\n98 Island\n", "Mal passt nicht"),
    ("b5", "Commander\n1 Boss\n\nDeck\n1 Wurf\n98 Island\n", "Wurf passt nicht"),
    ("b6", "Commander\n1 Stein\n\nDeck\n1 Opt\n98 Island\n", "Stein ist keine Kreatur"),
):
    w(f"decks/{name}.txt", BR + text)
    r = rc(name)
    ok(r.returncode == 1 and wort in r.stdout, f"Brawl {name}: " + r.stdout)
# Identitaet: Hybrid/Phyrexian in Arena-Schreibweise bleibt, Erinnerungstext faellt weg, "ident" aus der DB gewinnt
ident = db.ident
hy = {"text": "{o9o(G/P)}: Draw. {o(2/U)o(2/U)}: Scry 1.", "farbe": "", "kosten": ""}
ok(ident("X", hy) == {"G", "U"}, "Hybrid/Phyrexian")
er = {"text": "Flying (It can't be blocked by {T}: Add {W}.)", "farbe": "", "kosten": "1(B/R)"}
ok(ident("X", er) == {"B", "R"}, "Erinnerungstext")
ok(ident("X", {"text": "", "ident": "WU", "farbe": "R", "kosten": "R"}) == {"W", "U"}, "ident aus DB")
ok(ident("Snow-Covered Island", {}) == {"U"}, "Basisland")
# Brawl: A-Name und Original zaehlen gemeinsam, "up to seven" ist frei, nicht legendaer = Fehler, kein Begleiter
bk = {
    "format": "Brawl",
    "karten": {
        "Boss": dict(kb(typ="Cre", farbe="U", ident="U"), legendaer=False),
        "Opt": kb(typ="Inst", ident="U"),
        "A-Opt": kb(typ="Inst", ident="U"),
        "Hare": kb(typ="Cre", ident="", text="A deck can have up to seven cards named CARDNAME."),
        "Island": k("land"),
    },
}
de = lambda fehler: [x["de"] for x in fehler]
e = de(db.check_brawl({"Opt": 1, "A-Opt": 1, "Hare": 7, "Island": 90}, {"Boss": 1}, bk))
ok(sum("mehrfach" in x for x in e) == 1, "A-Opt und Opt: ein Fehler, nicht zwei: " + str(e))
ok(any("Opt mehrfach" in x for x in e) and not any("Hare" in x for x in e), "A-Opt, up to seven: " + str(e))
ok(any("nicht legendaer" in x for x in e), "Kommandeur nicht legendaer: " + str(e))
e = de(db.check_brawl({"Hare": 8, "Island": 91}, {"Boss": 1}, bk))
ok(any("Hare mehr als 7" in x for x in e), "up to seven: 8 Kopien zu viel: " + str(e))
e = de(db.check({"Hare": 7, "Island": 53}, {}, {"karten": {"Hare": bk["karten"]["Hare"], "Island": k("land")}}))
ok(not any("Hare" in x for x in e), "up to seven: 7 Kopien ok: " + str(e))
e = de(db.check({"Hare": 8, "Island": 52}, {}, {"karten": {"Hare": bk["karten"]["Hare"], "Island": k("land")}}))
ok(any("Hare mehr als 7" in x for x in e), "up to seven: 8 Kopien Fehler (Standard): " + str(e))
# Audit 16: "A-X" und "X" sowie "X // Y" und "X" sind dieselbe Karte, auch ueber Haupt- und Nebendeck
e = db.check({"Opt": 3, "A-Opt": 1, "Fire // Ice": 3, "Island": 53}, {"Opt": 1, "Fire": 1}, None)
ok(e == [{"de": "A-Opt mehr als 4 Kopien", "en": "A-Opt more than 4 copies"}], "gleiche Karte zusammen gezaehlt: " + str(e))
# Audit 16: Arena nennt den Begleiter im Block Companion und noch einmal im Sideboard: eine Karte
_, m, s, _ = db.parse_lines(["Companion", "1 Lurrus", "", "Deck", "60 Island", "", "Sideboard", "1 Lurrus", "2 Opt"])
ok((m, s) == ({"Island": 60}, {"Lurrus": 1, "Opt": 2}), "Begleiter einmal gezaehlt: " + str((m, s)))
_, m, s, _ = db.parse_lines(["Companion", "1 Lurrus", "", "Deck", "60 Island"])
ok(s == {"Lurrus": 1}, "Begleiter nur im Block: im Sideboard: " + str(s))
zeilen = ["# Format: Brawl", "Commander", "1 Boss", "", "Companion", "1 Lurrus", "", "Deck", "99 Island"]
_, m, s, _ = db.parse_lines(zeilen)
_, m2, s2, _ = db.parse_lines(zeilen[1:], "Brawl")  # ohne Kopfzeile: Format von aussen
ok((m2, s2) == ({"Island": 99}, {"Boss": 1}), "Begleiter bei Brawl ohne Kopfzeile verworfen: " + str((m2, s2)))
ok((m, s) == ({"Island": 99}, {"Boss": 1}), "Begleiter bei Brawl nicht in der Kommandozone: " + str((m, s)))
# F-3-1: fehlende oder kaputte wildcards.json / Sammlung -> Exit 2 mit Meldung, kein Traceback (1 = Regelfehler)
dw, dc = os.path.join(T, "wildcards.json"), os.path.join(T, "out", "mtga_collection.json")
os.remove(os.path.join(T, "decks", "c.txt"))  # Historic ohne karten_Historic.json bricht --alle vorher mit Exit 2 ab
w("decks/x.txt", H + "4 Neu" + chr(10) + "56 Forest" + chr(10))
os.remove(dw)
r = rc("x")
ok(r.returncode == 2 and "wildcards.json" in r.stdout and "Traceback" not in r.stderr, "F-3-1 wildcards.json fehlt, einzel exit 2: " + r.stdout + r.stderr)
w("decks/y.txt", H + "4 Nope" + chr(10) + "56 Forest" + chr(10))
r = rc("y")
ok(r.returncode == 1 and "Nope not legal in this format" in r.stdout, "Regelfehler schlaegt fehlende Wildcards, zweisprachig: " + r.stdout)
os.remove(os.path.join(T, "decks", "y.txt"))
r = rc("--alle")
ok(r.returncode == 2 and "wildcards.json" in r.stdout and "Traceback" not in r.stderr, "F-3-1 wildcards.json fehlt, --alle exit 2: " + r.stdout + r.stderr)
w("wildcards.json", "{kaputt")
r = rc("x")
ok(r.returncode == 2 and "Traceback" not in r.stderr, "F-3-1 wildcards.json kaputt, exit 2: " + r.stdout + r.stderr)
w("wildcards.json", '{"common":20,"uncommon":5,"rare":5,"mythic":5}')
os.remove(dc)
r = rc("x")
ok(r.returncode == 2 and "mtga_collection" in r.stdout and "Traceback" not in r.stderr, "F-3-1 Sammlung fehlt, einzel exit 2: " + r.stdout + r.stderr)
r = rc("--alle")
ok(r.returncode == 2 and "mtga_collection" in r.stdout and "Traceback" not in r.stderr, "F-3-1 Sammlung fehlt, --alle exit 2: " + r.stdout + r.stderr)
print("alle Tests ok")
_tmp.cleanup()
