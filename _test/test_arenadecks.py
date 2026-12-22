"""Test v1.1.0 (Schema ohne Format, -2 bei gleichem Namen in anderem Format) Decks aus Arena holen (arenadecks.py, routen_arenadecks.py). Nur erfundene Logs und eine erfundene
Kartendatenbank in Temp-Ordnern unter _test; das echte Player.log wird nie gelesen.
Start: python -I _test\\test_arenadecks.py
"""

import datetime
import json
import os
import shutil
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402  (bindet routen.A; wird unten durch ein Fake ersetzt)
import arenadecks  # noqa: E402
import deckbau  # noqa: E402
import deckloeschen  # noqa: E402
import ergebnisse  # noqa: E402
import mtga_export  # noqa: E402
import routen  # noqa: E402
import routen_arenadecks as ra  # noqa: E402
import deckloeschen as rl  # noqa: E402  Backend-Umbau: Routen aus routen_loeschen.py
import umbenennen  # noqa: E402

HEUTE = datetime.date(2026, 12, 4)
DB = {
    1: ("Opt", "xln", "65", False),
    2: ("Island", "fdn", "1", False),
    3: ("Lurrus of the Dream-Den", "iko", "226", False),
    4: ("Sol Ring", "cmm", "1", False),
    5: ("Bonecrusher Giant // Stomp", "eld", "115", False),
    6: ("Llanowar Elves", "fdn", "227", False),
}
ALT = "# Format: Standard\nDeck\n4 Opt\n"


def tag(vor: int) -> str:
    return (HEUTE - datetime.timedelta(days=vor)).isoformat() + "T12:00:00.000Z"


def summary(did, name, fmt="Standard", gespielt=5, geaendert=200):
    attr = [{"name": "Format", "value": fmt}, {"name": "IsFavorite", "value": "false"}, {"name": "Version", "value": "4"}]
    if gespielt is not None:
        attr.append({"name": "LastPlayed", "value": tag(gespielt) if isinstance(gespielt, int) else gespielt})
    if geaendert is not None:
        attr.append({"name": "LastUpdated", "value": tag(geaendert) if isinstance(geaendert, int) else geaendert})
    return {"DeckIdInternal": did, "Name": name, "Attributes": attr, "DeckTileId": 1, "DeckArtId": 2, "PreferredCosmetics": {}}


def inhalt(main, side=(), cmd=(), comp=()):
    z = lambda xs: [{"cardId": g, "quantity": n} for g, n in xs]  # noqa: E731
    return {"MainDeck": z(main), "Sideboard": z(side), "CommandZone": z(cmd), "Companions": z(comp)}


MAIN60 = [(1, 4), (2, 56)]


def hook(decks: dict, namen: dict | None = None, extra: dict | None = None) -> str:
    """decks: {id: inhalt}; namen: {id: summary}. Mit Inventar daneben, wie im echten Block."""
    s = [namen[i] if namen and i in namen else summary(i, f"Deck {i.upper()}") for i in decks]
    obj = {"InventoryInfo": {"Gems": 123, "WildCardRares": 9}, "DeckSummaries": s, "DecksInternal": decks, **(extra or {})}
    return f"[UnityCrossThreadLogger]<== StartHook(aaaa-1111)\n{json.dumps(obj)}\n"


PRECON = (
    "[UnityCrossThreadLogger]<== DeckGetAllPreconDecksV3(bbbb-2222)\n"
    + json.dumps({"DeckSummaries": [summary("precon-1", "Precon Deck")], "DecksInternal": {"precon-1": inhalt(MAIN60)}})
    + "\n"
)


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir=Path(__file__).resolve().parent))
        (self.tmp / "decks" / "papier").mkdir(parents=True)
        (self.tmp / "arena").mkdir()
        (self.tmp / "db.mtga").write_text("x", encoding="utf-8")
        self.alt = (
            ergebnisse.HERE,
            ergebnisse.DATEI,
            ergebnisse.PAPIER,
            umbenennen.HERE,
            routen.A,
            arenadecks.LOG_DIR,
            mtga_export.db_pfad,
            mtga_export.load_db,
        )
        ergebnisse.HERE = umbenennen.HERE = self.tmp
        ergebnisse.DATEI, ergebnisse.PAPIER = self.tmp / "ergebnisse.json", self.tmp / "ergebnisse_papier.json"
        arenadecks.LOG_DIR = str(self.tmp / "arena")
        arenadecks._db.clear()
        self.db_da = True
        mtga_export.db_pfad = lambda: str(self.tmp / "db.mtga") if self.db_da else None
        mtga_export.load_db = lambda p: dict(DB)
        self.calls, self.baut = [], []
        routen.A = types.SimpleNamespace(
            lock=threading.Lock(),
            PY=["py"],
            state={"busy": False},
            run=lambda c: self.calls.append(c) or (0, ""),
            bauen=lambda q, nur_seite=False: self.baut.append(nur_seite) or (True, [("Seite", True, "ok")]),
        )

    def tearDown(self):
        (
            ergebnisse.HERE,
            ergebnisse.DATEI,
            ergebnisse.PAPIER,
            umbenennen.HERE,
            routen.A,
            arenadecks.LOG_DIR,
            mtga_export.db_pfad,
            mtga_export.load_db,
        ) = self.alt
        arenadecks._db.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def log(self, text, datei="Player.log"):
        (self.tmp / "arena" / datei).write_text("Start\n" + text + "[UnityCrossThreadLogger]==> Ende {}\n", encoding="utf-8")

    def decks(self):
        return self.tmp / "decks"

    def namen(self):
        return [d["name"] for d in arenadecks.liste(HEUTE)]


class Lesen(Basis):
    def test_letzter_starthook_precon_ignoriert(self):
        alt = hook({"d-alt": inhalt(MAIN60)})
        neu = hook({"d-1": inhalt(MAIN60), "d-2": inhalt(MAIN60)})
        self.log(alt + "mitte\n" + neu + PRECON)
        self.assertEqual(sorted(self.namen()), ["Deck D-1", "Deck D-2"])  # nur der letzte Block, kein Precon
        r = arenadecks.liste(HEUTE)
        felder = {"key", "name", "format", "zuletzt", "karten", "side", "unbekannt", "unterstuetzt", "fremd", "vorausgewaehlt", "vorschlag_id", "existiert"}
        for d in r:
            self.assertEqual(set(d), felder)
            self.assertRegex(d["key"], r"^[0-9a-f]{12}$")
        roh = json.dumps(r)
        for verboten in ("d-1", "d-2", "DeckIdInternal", "Gems", "WildCard", "Precon"):
            self.assertNotIn(verboten, roh)  # interne ID und Inventar verlassen das Modul nie

    def test_starthook_ohne_json_nimmt_nie_den_precon_block(self):
        # letzter StartHook ohne eigenes JSON, direkt danach der Precon-Block: frueherer gueltiger Block gilt
        self.log(hook({"d-1": inhalt(MAIN60)}) + "[UnityCrossThreadLogger]<== StartHook(cccc)\n" + PRECON)
        self.assertEqual(self.namen(), ["Deck D-1"])
        self.log("[UnityCrossThreadLogger]<== StartHook(cccc)\n" + PRECON)
        with self.assertRaises(arenadecks.Fehler) as f:
            arenadecks.liste(HEUTE)
        self.assertEqual(f.exception.art, "kein_block")

    def test_fallback_player_prev(self):
        self.log("nur Text, kein Block\n" + PRECON)
        self.log(hook({"d-prev": inhalt(MAIN60)}), "Player-prev.log")
        self.assertEqual(self.namen(), ["Deck D-PREV"])
        (self.tmp / "arena" / "Player.log").unlink()
        self.assertEqual(self.namen(), ["Deck D-PREV"])  # Player.log fehlt ganz
        self.log(hook({"d-neu": inhalt(MAIN60)}))
        self.assertEqual(self.namen(), ["Deck D-NEU"])  # Block in Player.log hat Vorrang

    def test_kaputter_letzter_block_frueherer_gilt(self):
        self.log(hook({"d-1": inhalt(MAIN60)}) + "[UnityCrossThreadLogger]<== StartHook(x)\n{\"DeckSummaries\": [\n")
        self.assertEqual(self.namen(), ["Deck D-1"])

    def test_fremd_markiert(self):
        """Arena-Vorlagen anderer Spieler (Player_/Precon_) werden markiert, eigene nicht; Liste bleibt vollstaendig."""
        namen = {
            "d-1": summary("d-1", "Player_TestA"),
            "d-2": summary("d-2", "?=?Loc/Decks/Precon/Precon_Story_Book1"),  # so steht es im echten Log
            "d-3": summary("d-3", "Mein Izzet"),
        }
        self.log(hook({k: inhalt(MAIN60) for k in namen}, namen))
        r = {d["name"]: d["fremd"] for d in arenadecks.liste(HEUTE)}
        self.assertEqual(r, {"Player_TestA": True, "Precon_Story_Book1": True, "Mein Izzet": False})

    def test_nur_decks_mit_inhalt_und_flache_liste(self):
        s = [summary("d-1", "Mit"), summary("d-2", "Ohne Inhalt"), "kaputt", summary(5, "Zahl-ID")]
        obj = {"DeckSummaries": s, "DecksInternal": {"d-1": {"MainDeck": [1, 4, 2, 56], "Sideboard": [1, 2]}}}
        self.log("<== StartHook(x)\n" + json.dumps(obj) + "\n")
        r = arenadecks.liste(HEUTE)
        self.assertEqual([(d["name"], d["karten"], d["side"]) for d in r], [("Mit", 60, 2)])

    def test_loc_name_und_steuerzeichen(self):
        n = {"a": summary("a", "?=?Loc/Decks/Precon/Precon_July_B"), "b": summary("b", "Zeile\nzwei\tTab")}
        self.log(hook({"a": inhalt(MAIN60), "b": inhalt(MAIN60)}, n))
        self.assertEqual(sorted(self.namen()), ["Precon_July_B", "Zeile zwei Tab"])

    def test_kaputtes_datum_bricht_liste_nicht(self):
        """Ueberlange Ziffernfolge, JSON-Infinity, NaN und hochgestellte Ziffer als Datum: kein Datum, andere Decks bleiben."""
        for v in ("9" * 5000, "\u00b2", float("inf"), float("-inf"), float("nan")):
            self.assertIsNone(arenadecks._datum(v), repr(v)[:20])
        n = {"x": summary("x", "Kaputt", gespielt="9" * 5000, geaendert=float("inf")), "y": summary("y", "Gut")}
        self.log(hook({"x": inhalt(MAIN60), "y": inhalt(MAIN60)}, n))
        r = {d["name"]: d for d in arenadecks.liste(HEUTE)}
        self.assertEqual(set(r), {"Kaputt", "Gut"})
        self.assertEqual(r["Kaputt"]["zuletzt"], "")
        self.assertEqual(r["Gut"]["zuletzt"], (HEUTE - datetime.timedelta(days=5)).isoformat())


class Vorauswahl(Basis):
    def test_regel_format_90_tage_40_karten(self):
        faelle = {
            "std": (summary("std", "A", gespielt=10), MAIN60, True),
            "alt": (summary("alt", "B", gespielt=91, geaendert=100), MAIN60, False),
            "geaendert": (summary("geaendert", "C", gespielt=200, geaendert=90), MAIN60, True),
            "k39": (summary("k39", "D"), [(2, 39)], False),
            "k40": (summary("k40", "E"), [(2, 40)], True),
            "brawl": (summary("brawl", "F", fmt="Gladiator"), [(2, 99)], False),
            "klein": (summary("klein", "G", fmt="historic"), MAIN60, True),
            "ohne": (summary("ohne", "H", gespielt=None, geaendert=None), MAIN60, False),
            "us": (summary("us", "I", gespielt="11/30/2026 3:00:00 PM", geaendert=None), MAIN60, True),
            "ticks": (summary("ticks", "J", gespielt=str(639000000000000000), geaendert=None), MAIN60, False),
            "leer": (summary("leer", "K", fmt=""), MAIN60, False),
            "quote": (summary("quote", "L", gespielt='"' + tag(3)[:19] + '.1234567+01:00"', geaendert=None), MAIN60, True),
            "trad": (summary("trad", "M", fmt="TraditionalExplorer"), MAIN60, True),
            "glad": (summary("glad", "N", fmt="Gladiator"), MAIN60, False),
        }
        decks = {i: inhalt(m) for i, (_, m, _) in faelle.items()}
        self.log(hook(decks, {i: s for i, (s, _, _) in faelle.items()}))
        r = {d["name"]: d for d in arenadecks.liste(HEUTE)}
        for i, (s, _, soll) in faelle.items():
            self.assertEqual(r[s["Name"]]["vorausgewaehlt"], soll, i)
        self.assertEqual((r["F"]["format"], r["F"]["unterstuetzt"]), ("Gladiator", False))  # nicht gewaehlt
        self.assertEqual((r["G"]["format"], r["G"]["unterstuetzt"]), ("Historic", True))
        self.assertEqual(r["I"]["zuletzt"], "2026-11-30")
        self.assertEqual(r["C"]["zuletzt"], (HEUTE - datetime.timedelta(days=90)).isoformat())  # neueres Datum zaehlt
        self.assertEqual(r["J"]["zuletzt"], "2025-11-29")  # .NET-Ticks
        self.assertEqual(r["K"]["format"], "Arena")
        self.assertEqual(r["L"]["zuletzt"], (HEUTE - datetime.timedelta(days=3)).isoformat())  # Wert in Anfuehrungszeichen
        self.assertEqual((r["M"]["format"], r["M"]["vorschlag_id"]), ("Explorer", "M"))  # Bo3 = gleiches Format; Schema ohne Format
        self.assertEqual((r["N"]["format"], r["N"]["unterstuetzt"]), ("Gladiator", False))
        self.assertEqual(r["H"]["zuletzt"], "")
        self.assertEqual(arenadecks.FORMATE, tuple(app.FORMATE))
        # Arena-"Brawl" = Standard-Brawl (60 Karten, nicht unterstuetzt), "HistoricBrawl" = unser Brawl (100 Karten)
        self.assertEqual(
            [arenadecks._format(x) for x in ("HistoricBrawl", "Brawl", "Historic")],
            ["Brawl", "StandardBrawl", "Historic"],
        )
        reihe = [d["vorausgewaehlt"] for d in arenadecks.liste(HEUTE)]
        self.assertEqual(reihe, sorted(reihe, reverse=True))  # vorausgewaehlte zuerst


class Slug(Basis):
    def test_slug_kollision_laenge(self):
        lang = "Sehr langer Deckname " * 3  # 63 Zeichen: ID wird gekuerzt, die Namen bleiben verschieden
        n = {
            "a": summary("a", "Mono Green!"),
            "b": summary("b", "Mono Green?"),
            "c": summary("c", "mono green"),
            "d": summary("d", "Grün & Weiß"),
            "e": summary("e", "★★★"),
            "f": summary("f", lang),
            "g": summary("g", lang + "x"),
            "h": summary("h", "Brawl Deck", fmt="Gladiator"),
        }
        self.log(hook({i: inhalt(MAIN60) for i in n}, n))
        ids = {d["name"]: d["vorschlag_id"] for d in arenadecks.liste(HEUTE)}
        drei = sorted(v.casefold() for v in (ids["Mono Green!"], ids["Mono Green?"], ids["mono green"]))
        # Schema ohne Format: IDs ohne "Standard-"/"Brawl-" vorn
        self.assertEqual(drei, ["mono-green", "mono-green-2", "mono-green-3"])  # Windows: gross/klein gleich
        self.assertEqual(ids["Grün & Weiß"], "Gruen-Weiss")
        self.assertEqual(ids["★★★"], "Deck")
        self.assertEqual(ids["Brawl Deck"], "Brawl-Deck")
        lange = [v for k, v in ids.items() if k.startswith("Sehr")]
        self.assertEqual(len(set(lange)), 2)
        for v in ids.values():
            self.assertTrue(ergebnisse.DECK_RE.fullmatch(v), v)
            self.assertLessEqual(len(v), 60)
        self.assertTrue(any(v.endswith("-2") for v in lange))


class Deckdatei(Basis):
    def holen(self, keys=None, alte=False):
        keys = keys or [d["key"] for d in arenadecks.liste(HEUTE)]
        return arenadecks.importieren(keys, alte, HEUTE)

    def test_format_und_parse(self):
        n = {"s": summary("s", "Lurrus Deck"), "b": summary("b", "Mein Brawl", fmt="Gladiator")}
        decks = {
            "s": inhalt([(1, 4), (5, 2), (2, 54), (999, 1)], side=[(3, 1), (1, 2)], comp=[(3, 1)]),
            "b": inhalt([(6, 1), (2, 98)], cmd=[(4, 1)]),
        }
        self.log(hook(decks, n))
        r = self.holen()
        self.assertEqual({g["id"] for g in r["geholt"]}, {"Lurrus-Deck", "Mein-Brawl"})  # Schema ohne Format
        self.assertEqual(r["unbekannt"], 1)  # Karte 999 hat keinen Namen
        text = (self.decks() / "Lurrus-Deck.txt").read_text(encoding="utf-8")
        zeilen = text.splitlines()
        self.assertEqual(zeilen[:2], ["# Format: Standard", "# Aus Arena geholt am 2026-12-04"])
        self.assertIn("Companion\n1 Lurrus of the Dream-Den (IKO) 226\n\nDeck\n4 Opt (XLN) 65\n", text)
        self.assertIn("2 Bonecrusher Giant // Stomp (ELD) 115", zeilen)
        fmt, main, side, suf = deckbau.parse(self.decks() / "Lurrus-Deck.txt")  # Schema ohne Format
        self.assertEqual((fmt, main), ("Standard", {"Opt": 4, "Bonecrusher Giant // Stomp": 2, "Island": 54}))
        self.assertEqual(side, {"Lurrus of the Dream-Den": 1, "Opt": 2})  # Begleiter zaehlt einmal
        self.assertEqual(suf["Opt"], ("XLN", "65"))
        fmt, main, side, _ = deckbau.parse(self.decks() / "Mein-Brawl.txt")  # Schema ohne Format
        self.assertEqual((fmt, sum(main.values()), side), ("Gladiator", 99, {"Sol Ring": 1}))  # Commander-Abschnitt
        self.assertTrue((self.decks() / "Mein-Brawl.txt").read_text(encoding="utf-8").startswith("# Format: Gladiator\n# Aus Arena geholt am 2026-12-04\nCommander\n1 Sol Ring (CMM) 1\n\nDeck\n"))
        self.assertEqual(list(self.decks().glob("*.tmp")), [])  # atomar, kein Rest

    def test_gesperrte_datei_speichert_trotzdem(self):
        """F-1-1: Zieldatei kurz gesperrt (Windows) -> Deck wird trotzdem geschrieben, kein .tmp-Rest."""
        self.log(hook({"s": inhalt([(1, 4), (5, 2), (2, 54)])}, {"s": summary("s", "Gesperrt Deck")}))
        echt, n = os.replace, [0]

        def gesperrt(a, b):
            if str(b).endswith(".txt") and n[0] == 0:
                n[0] += 1
                raise PermissionError("gesperrt")
            return echt(a, b)

        with mock.patch("os.replace", gesperrt):
            r = self.holen()
        self.assertEqual((n[0], [g["id"] for g in r["geholt"]]), (1, ["Gesperrt-Deck"]))
        self.assertEqual(list(self.decks().glob("*.tmp")), [])

    def test_historicbrawl_wird_brawl(self):
        """Arena-HistoricBrawl -> Format Brawl; Kommandeur nur in der Kommandozone, kein Begleiter, kein Sideboard."""
        n = {"h": summary("h", "Kommandeur Test", fmt="HistoricBrawl")}
        decks = {"h": inhalt([(6, 1), (4, 1), (2, 97)], side=[(1, 1)], cmd=[(4, 1)], comp=[(3, 1)])}
        self.log(hook(decks, n))
        self.assertEqual(arenadecks.liste(HEUTE)[0]["format"], "Brawl")
        self.assertTrue(arenadecks.liste(HEUTE)[0]["unterstuetzt"])
        self.holen()
        fmt, main, side, _ = deckbau.parse(self.decks() / "Kommandeur-Test.txt")
        self.assertEqual((fmt, sum(main.values()), side), ("Brawl", 98, {"Sol Ring": 1}))  # ohne doppelten Kommandeur
        self.assertNotIn("Sol Ring", main)
        text = (self.decks() / "Kommandeur-Test.txt").read_text(encoding="utf-8")
        self.assertNotIn("Companion", text)
        self.assertNotIn("Sideboard", text)

    def test_nur_unbekannte_karten_uebersprungen(self):
        self.log(hook({"x": inhalt([(999, 60)])}, {"x": summary("x", "Unbekannt")}))
        r = self.holen()
        self.assertEqual((r["geholt"], r["uebersprungen"][0]["name"]), ([], "Unbekannt"))
        self.assertEqual(list(self.decks().glob("*.txt")), [])

    def test_kein_ueberschreiben_ohne_option(self):
        self.log(hook({"a": inhalt(MAIN60), "b": inhalt(MAIN60)}, {"a": summary("a", "Mono Green"), "b": summary("b", "Neu")}))
        (self.decks() / "Mono-Green.txt").write_text(ALT, encoding="utf-8")  # Schema ohne Format
        r = {d["name"]: d for d in arenadecks.liste(HEUTE)}
        self.assertTrue(r["Mono Green"]["existiert"])
        self.assertFalse(r["Neu"]["existiert"])
        erg = self.holen()
        self.assertEqual([g["id"] for g in erg["geholt"]], ["Neu"])  # Schema ohne Format
        self.assertEqual(len(erg["uebersprungen"]), 1)
        self.assertEqual(erg["uebersprungen"][0]["name"], "Mono Green")
        self.assertEqual(set(erg["uebersprungen"][0]["grund"]), {"de", "en"})
        self.assertEqual((self.decks() / "Mono-Green.txt").read_text(encoding="utf-8"), ALT)  # unveraendert
        self.assertEqual(erg["verschoben"], 0)
        self.assertFalse((self.decks() / "papierkorb").exists())

    def test_alte_in_papierkorb_wiederherstellbar(self):
        self.log(hook({"a": inhalt(MAIN60)}, {"a": summary("a", "Mono Green")}))
        for i in ("Mono-Green", "Alt-Zwei"):  # Schema ohne Format
            (self.decks() / f"{i}.txt").write_text(ALT.replace("Standard", "Historic"), encoding="utf-8")
        (self.decks() / "papier" / "Papier-Deck.txt").write_text(ALT, encoding="utf-8")
        (self.decks() / "meta").mkdir()
        (self.decks() / "meta" / "Meta-Deck.txt").write_text(ALT, encoding="utf-8")
        alt = ALT.replace("Standard", "Historic")  # anderes Format: Liste schlaegt -2 vor, Import nach Papierkorb nicht
        self.assertEqual(arenadecks.liste(HEUTE)[0]["vorschlag_id"], "Mono-Green-2")
        code, r = ra.p_import({"keys": [arenadecks.liste(HEUTE)[0]["key"]], "alte_in_papierkorb": True})
        self.assertEqual((code, r["verschoben"], [g["id"] for g in r["geholt"]]), (200, 2, ["Mono-Green"]))
        self.assertEqual(sorted(e["id"] for e in deckloeschen.liste("arena")), ["Alt-Zwei", "Mono-Green"])
        self.assertTrue((self.decks() / "papier" / "Papier-Deck.txt").is_file())  # Papier bleibt
        self.assertTrue((self.decks() / "meta" / "Meta-Deck.txt").is_file())  # Unterordner bleiben
        self.assertIn("# Aus Arena geholt am", (self.decks() / "Mono-Green.txt").read_text(encoding="utf-8"))
        self.assertEqual((self.decks() / "papierkorb" / "Mono-Green.txt").read_text(encoding="utf-8"), alt)
        # wiederherstellen: anderes Deck geht, gleiche ID meldet Kollision und ueberschreibt nichts
        self.assertEqual(rl.p_wiederherstellen({"modus": "arena", "eintrag": "Alt-Zwei"})[0], 200)
        self.assertEqual((self.decks() / "Alt-Zwei.txt").read_text(encoding="utf-8"), alt)
        self.assertEqual(rl.p_wiederherstellen({"modus": "arena", "eintrag": "Mono-Green"})[0], 409)
        self.assertIn("# Aus Arena geholt am", (self.decks() / "Mono-Green.txt").read_text(encoding="utf-8"))

    def test_akzent_alte_id_bleibt(self):
        """"Pokémon" wird Pokemon; liegt das Deck noch unter der frueheren ID Pok-mon, bleibt es dabei."""
        self.log(hook({"a": inhalt(MAIN60)}, {"a": summary("a", "Pokémon")}))
        d = arenadecks.liste(HEUTE)[0]
        self.assertEqual((d["vorschlag_id"], d["existiert"]), ("Pokemon", False))
        (self.decks() / "Pok-mon.txt").write_text(f"# Format: {d['format']}\nDeck\n4 Opt\n", encoding="utf-8")
        d = arenadecks.liste(HEUTE)[0]
        self.assertEqual((d["vorschlag_id"], d["existiert"]), ("Pok-mon", True))

    def test_gleicher_name_anderes_format(self):
        """Schema ohne Format: gleicher Arena-Name in zwei Formaten -> zweites Deck -2; gleiches Format = existiert."""
        n = {"a": summary("a", "Izzet Tempo"), "b": summary("b", "Izzet Tempo", fmt="Historic")}
        self.log(hook({"a": inhalt(MAIN60), "b": inhalt(MAIN60)}, n))
        ids = sorted((d["format"], d["vorschlag_id"]) for d in arenadecks.liste(HEUTE))
        self.assertEqual(sorted(i for _, i in ids), ["Izzet-Tempo", "Izzet-Tempo-2"])  # im selben Import
        (self.decks() / "Izzet-Tempo.txt").write_text(ALT.replace("Standard", "Historic"), encoding="utf-8")
        r = {d["format"]: d for d in arenadecks.liste(HEUTE)}
        self.assertEqual((r["Historic"]["vorschlag_id"], r["Historic"]["existiert"]), ("Izzet-Tempo", True))
        self.assertEqual((r["Standard"]["vorschlag_id"], r["Standard"]["existiert"]), ("Izzet-Tempo-2", False))
        erg = self.holen()
        self.assertEqual([g["id"] for g in erg["geholt"]], ["Izzet-Tempo-2"])
        self.assertEqual(deckbau.parse(self.decks() / "Izzet-Tempo-2.txt")[0], "Standard")


class Routen(Basis):
    def test_ungueltige_keys_400(self):
        (self.decks() / "Standard-Alt.txt").write_text(ALT, encoding="utf-8")
        self.log(hook({"a": inhalt(MAIN60)}))
        for boese in (None, [], "abc", ["ABCDEF012345"], ["abcdef01234"], ["abcdef0123456"], ["../../x"], [12], [None], ["abcdef012345 "], ["a" * 12] * 201):
            code, r = ra.p_import({"keys": boese, "alte_in_papierkorb": True})
            self.assertEqual(code, 400, boese)
            self.assertEqual(set(r["fehler"]), {"de", "en"})
        for boese in ("ja", 1, None, "true"):
            self.assertEqual(ra.p_import({"keys": ["a" * 12], "alte_in_papierkorb": boese})[0], 400, boese)
        self.assertTrue((self.decks() / "Standard-Alt.txt").is_file())  # nichts verschoben
        self.assertEqual((self.calls, self.baut), ([], []))
        ra.selbsttest()

    def test_fehlender_block_und_db_klare_meldung(self):
        (self.decks() / "Standard-Alt.txt").write_text(ALT, encoding="utf-8")
        code, r = ra.g_decks({})  # gar kein Log
        self.assertEqual((code, r["art"]), (503, "kein_block"))
        self.assertIn("Detailed Logs", r["fehler"]["de"])
        self.assertIn("Detailed Logs", r["fehler"]["en"])
        self.log(PRECON)  # nur Precon-Block: kein Deck-Block
        self.assertEqual(ra.g_decks({})[1]["art"], "kein_block")
        code, r = ra.p_import({"keys": ["a" * 12], "alte_in_papierkorb": True})
        self.assertEqual((code, r["art"]), (503, "kein_block"))
        self.assertTrue((self.decks() / "Standard-Alt.txt").is_file())  # Fehler zuerst: nichts verschoben
        self.log(hook({"a": inhalt(MAIN60)}))
        self.db_da = False
        code, r = ra.g_decks({})
        self.assertEqual((code, r["art"]), (503, "keine_db"))
        self.assertEqual(set(r["fehler"]), {"de", "en"})
        self.assertIn("Kartendatenbank", r["fehler"]["de"])
        code, r = ra.p_import({"keys": ["a" * 12], "alte_in_papierkorb": True})
        self.assertEqual((code, r["art"]), (503, "keine_db"))
        self.assertTrue((self.decks() / "Standard-Alt.txt").is_file())
        self.assertFalse(routen.A.lock.locked())

    def test_liste_route_und_nachbau(self):
        (self.decks() / "Standard-Alt.txt").write_text(ALT, encoding="utf-8")
        self.log(hook({"a": inhalt(MAIN60), "b": inhalt(MAIN60)}, {"a": summary("a", "Eins"), "b": summary("b", "Zwei")}))
        code, r = ra.g_decks({})
        self.assertEqual((code, len(r["decks"]), r["alte"]), (200, 2, 1))
        keys = [d["key"] for d in r["decks"]]
        code, r = ra.p_import({"keys": keys})
        self.assertEqual((code, len(r["geholt"])), (200, 2))
        self.assertEqual(sorted(self.calls), [["py", "deckbau.py", "Eins"], ["py", "deckbau.py", "Zwei"]])  # ohne Format
        self.assertEqual(self.baut, [True])  # Seite neu gebaut wie nach dem Speichern
        self.assertFalse(routen.A.state["busy"])
        unbekannt = ra.p_import({"keys": ["f" * 12]})[1]  # Schluessel nicht (mehr) im Log
        self.assertEqual((unbekannt["geholt"], len(unbekannt["uebersprungen"])), ([], 1))

    def test_gesperrt_409(self):
        self.log(hook({"a": inhalt(MAIN60)}))
        k = [arenadecks.liste(HEUTE)[0]["key"]]
        routen.A.lock.acquire()
        self.assertEqual(ra.p_import({"keys": k})[0], 409)
        routen.A.lock.release()
        (self.tmp / "out").mkdir()
        (self.tmp / "out" / "umbenennen.journal.json").write_text("{}", encoding="utf-8")
        self.assertEqual(ra.p_import({"keys": k})[0], 409)
        self.assertEqual(list(self.decks().glob("*.txt")), [])

    def test_keine_namen_im_log(self):
        n = {"geheim-id-1": summary("geheim-id-1", "Geheimer Deckname"), "geheim-id-2": summary("geheim-id-2", "Brawl Geheim", fmt="Gladiator")}
        self.log(hook({i: inhalt(MAIN60, side=[(3, 1)]) for i in n}, n))
        (self.decks() / "Standard-Geheimer-Deckname.txt").write_text(ALT, encoding="utf-8")
        with self.assertLogs(level="DEBUG") as cm:
            _, r = ra.g_decks({})
            ra.p_import({"keys": [d["key"] for d in r["decks"]], "alte_in_papierkorb": False})
            ra.p_import({"keys": [d["key"] for d in r["decks"]], "alte_in_papierkorb": True})
        text = "\n".join(cm.output)
        self.assertIn("gefunden=2", text)
        self.assertIn("geholt=", text)
        for verboten in ("Geheim", "geheim-id", "Opt", "Island", "Lurrus", "Standard-", "Brawl-", r["decks"][0]["key"]):
            self.assertNotIn(verboten, text)

    def test_tabellen_in_routen(self):
        for p, f in {**ra.GET, **ra.POST}.items():
            self.assertIn(f, (routen.GET.get(p), routen.POST.get(p)))
        self.assertIn("/api/arena/decks", routen.GET)
        self.assertIn("/api/arena/decks/import", routen.POST)


if __name__ == "__main__":
    unittest.main()
