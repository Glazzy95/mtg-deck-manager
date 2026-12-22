# MTG Deck Manager

Local deck manager for MTG Arena and paper Magic on Windows. [Deutsch weiter unten](#deutsch).

It runs on your own PC, opens in its own Edge window and listens on `127.0.0.1` only. The interface is available in English and German.

## Features

- **Collection:** reads your Arena collection and wildcards; exports JSON, text and Moxfield CSV.
- **Decks:** build, import, compare and rename decks; legality check, budget swaps, version history and notes.
- **Planning:** craft plan, rotation, mana calculator, opening-hand simulation and set overview.
- **Matches:** results from the Arena log or by hand, win rate per opponent archetype.
- **Paper:** separate decks and collection, prices in EUR through Scryfall, shopping list.
- **Forge:** export decks to [Forge](https://github.com/Card-Forge/forge) and run AI test games against meta decks.
- **Optional:** play guides written by the Claude Code CLI.

## Read this first

The collection export reads the memory of the running `MTGA.exe` process. It only reads and never changes the game. Third-party tools that access the game may still break the terms of Wizards of the Coast. **You use it at your own risk; your account could be affected.** The paper mode works without Arena.

## Requirements

- Windows 10 or 11 with Microsoft Edge
- 64-bit Python 3.12 or newer with `python` and `pythonw` in PATH, no extra packages
- MTG Arena for the Arena mode

## Start

1. Download or clone the repository.
2. Double-click `deck-manager.cmd`. The first start builds the page with one sample deck.
3. In Arena, open Options > Account, tick "Detailed Logs (Plugin Support)" and restart Arena.
4. Create `anchors.json` in the project folder with at least three cards you own and their exact counts, ideally rare ones. Use the English card names:

   ```json
   ["Card Name One:2", "Card Name Two:3", "Card Name Three:4"]
   ```

5. Open the Collection tab in Arena. In the Deck Manager, choose the sync menu > "Read collection on this PC".

The export updates the counts in `anchors.json` after each run. It needs a collection of at least 200 different cards.

## Data and network

- Your decks, collection, results and notes are stored in the project folder. `.gitignore` keeps them out of Git.
- The price refresh sends card names to `api.scryfall.com`: cards from your decks and paper collection that are not in the Standard list, and all cards of your paper decks. It sends no counts.
- Match import stores no player names or account IDs; match IDs are hashed.
- The program contacts `api.scryfall.com` for card data and prices, and `cards.scryfall.io` for deck images.
- The play guide button sends format, deck name and card list to Claude through your own Claude Code login.
- An optional `pcs.json` syncs from other PCs over SSH. The format is described in `pcs.py`. A sync copies `mtga_export.py`, `memscan.py`, `matches.py`, `logpos.py`, `papierregeln.py` and your `anchors.json` (card names with counts) to the other PC. The other PC sends back the collection and `anchors.json` with updated counts.

## Optional parts

- **Forge:** point the environment variable `MTG_FORGE_DIR` to your Forge desktop folder, then restart the Deck Manager:

  ```
  setx MTG_FORGE_DIR "C:\Games\Forge"
  ```

  "To Forge" saves the deck as `DM-<name>.dck` in Forge's deck folder; Standard, Commander and Brawl decks go to the matching subfolder. Restart Forge if the deck does not show up. The app reads your `forge.profile.properties` and otherwise uses `%APPDATA%\Forge\decks`. AI test games need Java 17 or newer in `JAVA_HOME` or PATH and work for 60-card decks; a `forge-sim.cmd` of your own in the Forge folder takes precedence. Tested with Forge 2.0.16.
- **Images:** the repository has no card art, logos or mana symbols. When you open a deck, the app loads one card illustration from Scryfall, names the artist next to it and keeps it in `out/bilder`. For this, Scryfall receives the names of cards it has no data for yet. Your own image in `assets/assets.js` replaces it.

## Tests

```
powershell -NoProfile -ExecutionPolicy Bypass -File tests.ps1
```

Some checks in `test_meta.py` and `test_rotplan.py` need card data from an Arena installation. They fail until you have read your collection once.

## Good to know

- Code comments and file names are mostly German.
- The deck lists in `decks/meta` name their source, MTG Arena Zone, and its date. They age quickly.
- Deck ratings and swap suggestions are heuristics.

---

## Deutsch

Lokaler Deck-Manager für MTG Arena und Papier-Magic unter Windows. Er läuft auf deinem PC, öffnet ein eigenes Edge-Fenster und lauscht nur auf `127.0.0.1`. Die Oberfläche gibt es auf Deutsch und Englisch.

### Funktionen

- **Sammlung:** liest deine Arena-Sammlung und Wildcards; Export als JSON, Text und Moxfield-CSV.
- **Decks:** bauen, importieren, vergleichen und umbenennen; Legalität, Budget-Tausch, Verlauf und Notizen.
- **Planen:** Craft-Plan, Rotation, Mana-Rechner, Starthand-Simulation und Set-Übersicht.
- **Matches:** Ergebnisse aus dem Arena-Log oder von Hand, Siegquote je Gegner-Archetyp.
- **Papier:** eigene Decks und Sammlung, Preise in EUR über Scryfall, Einkaufsliste.
- **Forge:** Decks nach [Forge](https://github.com/Card-Forge/forge) exportieren und KI-Testspiele gegen Meta-Decks laufen lassen.
- **Optional:** Spielanleitungen über die Claude Code CLI.

### Bitte zuerst lesen

Der Sammlungs-Export liest den Speicher des laufenden Prozesses `MTGA.exe`. Er liest nur und ändert nichts am Spiel. Fremde Werkzeuge, die auf das Spiel zugreifen, können trotzdem gegen die Bedingungen von Wizards of the Coast verstoßen. **Du nutzt ihn auf eigenes Risiko; dein Konto könnte betroffen sein.** Der Papier-Modus läuft ohne Arena.

### Voraussetzungen

- Windows 10 oder 11 mit Microsoft Edge
- Python 3.12 oder neuer (64 Bit), `python` und `pythonw` im PATH, keine weiteren Pakete
- MTG Arena für den Arena-Modus

### Start

1. Repository herunterladen oder klonen.
2. `deck-manager.cmd` doppelklicken. Der erste Start baut die Seite mit einem Beispieldeck.
3. In Arena unter Optionen > Konto „Detaillierte Logs (Plugin-Unterstützung)“ anhaken und Arena neu starten.
4. `anchors.json` im Projektordner anlegen: mindestens drei eigene Karten mit genauer Anzahl, am besten seltene, mit englischem Namen. Das Format steht oben im englischen Teil.
5. In Arena den Reiter Sammlung öffnen. Im Deck-Manager das Sync-Menü > „Sammlung von diesem PC lesen“ wählen.

Der Export aktualisiert die Anzahlen in `anchors.json` nach jedem Lauf. Er braucht eine Sammlung mit mindestens 200 verschiedenen Karten.

### Daten und Netz

- Decks, Sammlung, Ergebnisse und Notizen liegen im Projektordner. `.gitignore` hält sie aus Git heraus.
- Der Preisabruf schickt Kartennamen an `api.scryfall.com`: Karten aus deinen Decks und deiner Papier-Sammlung, die nicht in der Standard-Liste stehen, und alle Karten deiner Papier-Decks. Anzahlen schickt er nicht.
- Der Match-Import speichert keine Spielernamen oder Konto-IDs; Match-IDs werden gehasht.
- Das Programm fragt `api.scryfall.com` (Kartendaten, Preise) und `cards.scryfall.io` (Deckbilder) ab.
- Der Knopf für Spielanleitungen schickt Format, Deckname und Kartenliste über deinen eigenen Claude-Code-Zugang an Claude.
- Mit einer `pcs.json` holst du auf Wunsch Daten von anderen PCs per SSH. Das Format steht in `pcs.py`. Ein Sync kopiert `mtga_export.py`, `memscan.py`, `matches.py`, `logpos.py`, `papierregeln.py` und deine `anchors.json` (Kartennamen mit Anzahl) auf den anderen PC. Zurück kommen die Sammlung und `anchors.json` mit neuen Anzahlen.

### Optionale Teile

- **Forge:** Umgebungsvariable `MTG_FORGE_DIR` auf deinen Forge-Ordner setzen (Befehl siehe oben), dann den Deck-Manager neu starten. „Nach Forge“ speichert das Deck als `DM-<Name>.dck` im Deckordner von Forge; Standard-, Commander- und Brawl-Decks landen im passenden Unterordner. Starte Forge neu, falls das Deck nicht erscheint. Die App liest deine `forge.profile.properties` und nimmt sonst `%APPDATA%\Forge\decks`. KI-Testspiele brauchen Java 17 oder neuer in `JAVA_HOME` oder PATH und laufen mit 60-Karten-Decks; eine eigene `forge-sim.cmd` im Forge-Ordner hat Vorrang. Getestet mit Forge 2.0.16.
- **Bilder:** Das Repository enthält keine Kartenbilder, Logos oder Mana-Symbole. Öffnest du ein Deck, lädt die App eine Kartenillustration von Scryfall, nennt daneben den Künstler und speichert sie in `out/bilder`. Dafür erhält Scryfall die Namen der Karten, zu denen noch Daten fehlen. Ein eigenes Bild in `assets/assets.js` ersetzt sie.

### Tests

Aufruf siehe oben. Einzelne Prüfungen in `test_meta.py` und `test_rotplan.py` brauchen Kartendaten einer Arena-Installation. Sie schlagen fehl, bis du deine Sammlung einmal gelesen hast.

### Gut zu wissen

- Code-Kommentare und Dateinamen sind meist deutsch.
- Die Decklisten in `decks/meta` nennen ihre Quelle, MTG Arena Zone, und das Datum. Sie veralten schnell.
- Deck-Bewertungen und Tauschvorschläge sind Heuristiken.

---

## Credits and legal

- Collection export inspired by [NthPhantom10/MTGA-collection-exporter](https://github.com/NthPhantom10/MTGA-collection-exporter) (MIT), own code.
- Card data, prices and card illustrations: [Scryfall](https://scryfall.com). This project is not produced or endorsed by Scryfall.
- Rotation dates: Draftsim (as of 2026-06-27) and Wizards of the Coast. Pack odds: [Wizards of the Coast drop rates](https://magic.wizards.com/en/mtgarena/drop-rates).
- Code review and fixes in 1.23.0: [FredApps](https://github.com/FredApps).
- Interface design after Damir Sokolovsky (unslop, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
- Icons adapted from [Lucide](https://lucide.dev) and Feather; license text in [THIRD-PARTY.md](THIRD-PARTY.md).
- Code: Copyright (C) 2026 Glazzy95, [GPL-3.0-or-later](LICENSE). You may use, change and share it; if you distribute a changed version, its source must stay open under the same license. The license does not cover card names, card texts or other material of Wizards of the Coast.

MTG Deck Manager is unofficial Fan Content permitted under the [Fan Content Policy](https://company.wizards.com/en/legal/fancontentpolicy). Not approved/endorsed by Wizards. Portions of the materials used are property of Wizards of the Coast. ©Wizards of the Coast LLC.
