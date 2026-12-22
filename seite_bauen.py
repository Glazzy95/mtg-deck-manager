"""Builds spielweise.html (deck play guide, DE+EN, deck selector). v0.16.3 (Statistik aus manarechner)
DE: Liest out\\deck_*.arena.txt, setzt Texte aus DECKS ein, schreibt spielweise.html.
    0.16.0: decks\\spielweise\\<id>.json (spielweise.py) ersetzt die Texte; DATA-Feld sw = {stand, veraltet}.
    0.16.1: out\\ ist nicht im Repo. Fehlt out\\deck_<id>.arena.txt, erzeugt deckbau.einzel ihn; geht das nicht,
            fehlt das Deck mit Hinweis auf der Seite, statt dass der Bau abbricht.
    0.16.2: Kurve/Pips/Starthand aus manarechner (statistik.py ist darin aufgegangen).
EN: Reads out\\deck_*.arena.txt, injects the texts from DECKS, writes spielweise.html.
Usage: python -I seite_bauen.py   (add new decks to DECKS)
"""
import contextlib, datetime, hashlib, io, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "0.16.3"  # 0.16.3: Brawl; 0.16.2: Statistik aus manarechner; 0.16.1: fehlende deck-Datei

DECKS = [
    {
        "id": "Standard-Golgari-Lifegain-Midrange",
        "pips": ["B", "G"],
        "name": {"de": "Golgari Lebensgewinn", "en": "Golgari lifegain"},
        "format": {"de": "Standard", "en": "Standard"},
        "archetype": {"de": "Midrange, günstige Kreaturen", "en": "Midrange, cheap creatures"},
        "idea": {
            "de": "Günstige Kreaturen gewinnen Leben und wachsen daran. Entfernungszauber räumen die Blocker des Gegners ab, dann drückst du mit Fliegern durch.",
            "en": "Cheap creatures gain life and grow from it. Removal clears the opponent's blockers, then fliers finish the game."},
        "plan": [
            {"t": {"de": "Runde 2", "en": "Turn 2"},
             "d": {"de": "Bogwater Lumaret, Teacher's Pest oder Mindful Biomancer. Lumaret gibt 1 Leben, sobald eine Kreatur von dir ins Spiel kommt.",
                   "en": "Bogwater Lumaret, Teacher's Pest or Mindful Biomancer. Lumaret gains you 1 life whenever a creature enters under your control."}},
            {"t": {"de": "Runde 3", "en": "Turn 3"},
             "d": {"de": "Pest Mascot wächst mit jedem Lebensgewinn. Comforting Counsel (neu) sammelt Marken, sobald du Leben gewinnst. Ulna Alley Shopkeep bekommt +2/+0, wenn du in dem Zug Leben gewonnen hast.",
                   "en": "Pest Mascot grows with every life gain. Comforting Counsel (new) collects counters whenever you gain life. Ulna Alley Shopkeep gets +2/+0 if you gained life this turn."}},
            {"t": {"de": "Runde 4 bis 5", "en": "Turns 4 to 5"},
             "d": {"de": "Entferne mit Last Gasp oder Bilbo's Deadly Slice, was dich bremst. Sneering Shadewriter fliegt und entzieht 2 Leben.",
                   "en": "Remove what slows you with Last Gasp or Bilbo's Deadly Slice. Sneering Shadewriter flies and drains 2 life."}},
            {"t": {"de": "Spät", "en": "Late game"},
             "d": {"de": "Vier Vampire Nighthawk halten den Boden und gewinnen Leben beim Treffen. Aclazotz, Deepest Betrayal und Exdeath, Void Warlock (beide neu) sind die großen Abschlüsse. Foolish Fate nach Lebensgewinn kostet den Gegner 3 Leben extra.",
                   "en": "Four Vampire Nighthawk hold the ground and gain life on hit. Aclazotz, Deepest Betrayal and Exdeath, Void Warlock (both new) are the big finishers. Foolish Fate after a life gain costs the opponent 3 extra life."}},
        ],
        "keys": [
            ["Bogwater Lumaret", {"de": "Lebensgewinn-Motor, 2 Mana", "en": "Life-gain engine, 2 mana"}],
            ["Pest Mascot", {"de": "Wird mit jedem Lebensgewinn größer", "en": "Grows with every life gain"}],
            ["Sneering Shadewriter", {"de": "Flieger, Abfluss 2 Leben beim Einsetzen", "en": "Flier, drains 2 on entering"}],
            ["Bilbo's Deadly Slice", {"de": "Zerstört jede Kreatur", "en": "Destroys any creature"}],
            ["Last Gasp", {"de": "Billig, -3/-3 jederzeit", "en": "Cheap, -3/-3 at any time"}],
            ["Comforting Counsel", {"de": "Neu: Verzauberung, wächst mit Lebensgewinn", "en": "New: enchantment that grows with life gain"}],
            ["Aclazotz, Deepest Betrayal", {"de": "Neu: großer Abschluss", "en": "New: big finisher from the wildcard upgrade"}],
        ],
        "mull": {"de": "Behalte 2 bis 4 Länder mit mindestens einer Kreatur für Runde 2. Ohne schwarze Quelle zuerst die grünen Kreaturen spielen.",
                 "en": "Keep 2 to 4 lands with at least one turn-2 creature. Without a black source, lead with the green creatures."},
        "weak": {"de": "Schwach gegen große Kreaturen und viele Flieger. Die BB-Zauber brauchen genug Sumpf.",
                 "en": "Weak to big creatures and many fliers. The BB spells need enough Swamps."},
        "tips": {"de": ["Tapped-Länder in Runden legen, in denen du nichts anderes spielst.", "Entfernung für die gefährlichste Kreatur sparen, nicht für die erste.", "Upgrade mit Wildcards 2026-11-23, Alt-Versionen in decks\\alt."],
                 "en": ["Play tapped lands on turns where you have nothing else to cast.", "Save removal for the most dangerous creature, not the first one.", "Upgrade with wildcards 2026-11-23, old versions in decks\\alt."]},
    },
    {
        "id": "Standard-Izzet-Tempo",
        "pips": ["U", "R"],
        "name": {"de": "Izzet Tempo", "en": "Izzet tempo"},
        "format": {"de": "Standard (Ranked)", "en": "Standard (ranked)"},
        "archetype": {"de": "Tempo mit Zaubern, Gegenzauber und Brenner", "en": "Spells tempo with counters and burn"},
        "idea": {
            "de": "Du spielst billige Zauber, schaust Karten durch und hältst Gegenzauber und Brenner bereit. Der Friedhof voller Zauber macht die großen Kreaturen billig.",
            "en": "You cast cheap spells, dig through the deck and hold counters and burn. A graveyard full of spells makes the big creatures cheap."},
        "plan": [
            {"t": {"de": "Runde 1 bis 2", "en": "Turns 1 to 2"},
             "d": {"de": "Opt findet Länder und Zauber, Spectral Sailor (Flash, Flieger) kommt am Ende des gegnerischen Zugs. Lass Mana offen für Shock, Burst Lightning oder Spell Pierce.",
                   "en": "Opt finds lands and spells, Spectral Sailor (flash, flier) arrives at the end of the opponent's turn. Leave mana open for Shock, Burst Lightning or Spell Pierce."}},
            {"t": {"de": "Runde 3 bis 4", "en": "Turns 3 to 4"},
             "d": {"de": "Colorstorm Stallion (3/3, Eile) greift an und wird mit jedem Zauber stärker. Traumatic Critique brennt X Schaden und zieht Karten.",
                   "en": "Colorstorm Stallion (3/3, haste) attacks and gets stronger with each spell. Traumatic Critique deals X damage and draws cards."}},
            {"t": {"de": "Mitte", "en": "Midgame"},
             "d": {"de": "Zaubere am Zug des Gegners: Refute (kontert und filtert eine Karte), Prismari Charm, Burst Lightning oder Shock. Into the Flood Maw wirft für U eine Kreatur zurück auf die Hand. Dein Friedhof füllt sich mit Zaubern.",
                   "en": "Cast on the opponent's turn: Refute (counters and loots), Prismari Charm, Burst Lightning or Shock. Into the Flood Maw bounces a creature for U. Your graveyard fills with spells."}},
            {"t": {"de": "Spät", "en": "Late game"},
             "d": {"de": "Eddymurk Crab (Flash) und Tolarian Terror werden billig, sobald Zauber im Friedhof liegen. Crab tappt zwei Kreaturen. Mit Crab im Spiel kostet Sunderflock nur noch UU und schickt alle Nicht-Elementale zurück auf die Hand.",
                   "en": "Eddymurk Crab (flash) and Tolarian Terror get cheap once spells are in the graveyard. Crab taps two creatures. With Crab in play, Sunderflock costs only UU and bounces all non-Elementals."}},
        ],
        "keys": [
            ["Eddymurk Crab", {"de": "Flash, wird mit Zaubern im Friedhof billig", "en": "Flash, gets cheaper with spells in the graveyard"}],
            ["Colorstorm Stallion", {"de": "Eile, Ward 1, wächst mit Zaubern", "en": "Haste, ward 1, grows with spells"}],
            ["Sunderflock", {"de": "Schickt Nicht-Elementale zurück auf die Hand", "en": "Bounces all non-Elementals"}],
            ["Traumatic Critique", {"de": "X Schaden und Karten ziehen", "en": "X damage and card draw"}],
            ["Burst Lightning", {"de": "2 Schaden, mit Kicker 4", "en": "2 damage, 4 with kicker"}],
            ["Refute", {"de": "1UU, kontert jeden Zauber, filtert eine Karte", "en": "1UU, counters any spell, loots"}],
            ["Tolarian Terror", {"de": "Große Kreatur, wird mit Zaubern im Friedhof billig", "en": "Big creature, gets cheap with spells in the graveyard"}],
        ],
        "mull": {"de": "Behalte 3 bis 4 Länder mit mindestens einem Zug- oder Suchzauber (Opt). Zwei blaue Quellen sind wichtig.",
                 "en": "Keep 3 to 4 lands with at least one cantrip or dig spell (Opt). Two blue sources matter."},
        "weak": {"de": "Schwach gegen schnelle Aggro-Decks und Karten, die du nicht kontern kannst. Der Plan braucht Zauber im Friedhof.",
                 "en": "Weak to fast aggro and cards you cannot counter. The plan needs spells in the graveyard."},
        "tips": {"de": ["Gegenzauber nicht zu früh zeigen: Mana offenlassen reicht oft als Drohung.", "Sideboard: Annul gegen Artefakte und Verzauberungen, Fire Magic gegen viele kleine Kreaturen.", "v3 (2026-12-03): Standard-Fassung, alle Karten in deinem Besitz. Historic-Fassung in decks\\historic."],
                 "en": ["Do not show counters too early: open mana is often enough as a threat.", "Sideboard: Annul against artifacts and enchantments, Fire Magic against many small creatures.", "v3 (2026-12-03): Standard version, you own every card. Historic version in decks\\historic."]},
    },
    {
        "id": "Historic-Izzet-Wizards",
        "pips": ["U", "R"],
        "name": {"de": "Izzet Wizards (Meta)", "en": "Izzet Wizards (meta)"},
        "format": {"de": "Historic Bo1, Begleiter Jegantha", "en": "Historic Bo1, companion Jegantha"},
        "archetype": {"de": "Aggro mit Zaubern und Wizards", "en": "Spells aggro with Wizards"},
        "idea": {
            "de": "Meta-Liste (Tier 1 im Bo1 Historic laut MTG Arena Zone, 01.12.2026). Billige Wizards greifen früh an, jeder Zauber macht Schaden oder pumpt sie.",
            "en": "Meta list (tier 1 in Bo1 Historic per MTG Arena Zone, 2026-12-01). Cheap Wizards attack early, every spell deals damage or pumps them."},
        "plan": [
            {"t": {"de": "Runde 1 bis 2", "en": "Turns 1 to 2"},
             "d": {"de": "Soul-Scar Mage oder Symmetry Sage in Runde 1, Dreadhorde Arcanist in Runde 2. Consider füllt den Friedhof für Arcanist.",
                   "en": "Soul-Scar Mage or Symmetry Sage on turn 1, Dreadhorde Arcanist on turn 2. Consider fills the graveyard for Arcanist."}},
            {"t": {"de": "Mitte", "en": "Midgame"},
             "d": {"de": "Balmor pumpt alle Angreifer bei jedem Zauber. Wizard's Lightning kostet nur R, wenn ein Wizard liegt. Reckless Charge kommt per Flashback zurück.",
                   "en": "Balmor pumps all attackers on each spell. Wizard's Lightning costs only R with a Wizard in play. Reckless Charge returns with flashback."}},
            {"t": {"de": "Spät", "en": "Late game"},
             "d": {"de": "Den of the Bugbear (Land, greift als Kreatur an) und Jegantha (5/5) sind späte Angreifer. Halte Spell Pierce für die Antwort des Gegners.",
                   "en": "Den of the Bugbear (a land that attacks as a creature) and Jegantha (5/5) are late attackers. Keep Spell Pierce for the opponent's answer."}},
        ],
        "keys": [
            ["Dreadhorde Arcanist", {"de": "Spielt beim Angriff einen Zauber aus dem Friedhof", "en": "Casts a spell from the graveyard on attack"}],
            ["Balmor, Battlemage Captain", {"de": "Pumpt alle Angreifer bei jedem Zauber", "en": "Pumps all attackers on each spell"}],
            ["Wizard's Lightning", {"de": "3 Schaden für R mit Wizard", "en": "3 damage for R with a Wizard"}],
        ],
        "mull": {"de": "Behalte 2 bis 3 Länder mit mindestens einer Kreatur für Runde 1 oder 2.",
                 "en": "Keep 2 to 3 lands with at least one creature for turn 1 or 2."},
        "weak": {"de": "Schwach gegen Flächenschaden und Lebenspunkte-Gewinn. Teuer: 25 Rares zu craften.",
                 "en": "Weak to sweepers and lifegain. Expensive: 25 rares to craft."},
        "tips": {"de": ["Jegantha nach dem Import in Arena als Begleiter setzen.", "Nicht selbst getestet; Liste von Untapped über MTG Arena Zone."],
                 "en": ["Set Jegantha as companion in Arena after the import.", "Not tested by us; list from Untapped via MTG Arena Zone."]},
    },
    {
        "id": "Standard-Izzet-Prowess-Tempo",
        "pips": ["U", "R"],
        "name": {"de": "Izzet Prowess", "en": "Izzet prowess"},
        "format": {"de": "Standard (Ranked)", "en": "Standard (ranked)"},
        "archetype": {"de": "Aggro mit Zaubern", "en": "Spells aggro"},
        "idea": {
            "de": "Standard-Ersatz für Izzet Wizards. Billige Kreaturen werden mit jedem Zauber stärker, Brenner räumen den Weg frei. Fast nur Karten aus deiner Sammlung.",
            "en": "Standard replacement for Izzet Wizards. Cheap creatures grow with every spell, burn clears the way. Almost only cards from your collection."},
        "plan": [
            {"t": {"de": "Runde 2", "en": "Turn 2"},
             "d": {"de": "Heartfire Immolator, Tomik, Molten-Core Maestro oder Balmor. Mit Tomik macht jeder Brenner 1 Schaden mehr.",
                   "en": "Heartfire Immolator, Tomik, Molten-Core Maestro or Balmor. With Tomik every burn spell deals 1 more damage."}},
            {"t": {"de": "Runde 3", "en": "Turn 3"},
             "d": {"de": "Colorstorm Stallion (3/3, Eile) greift sofort an. Jeder Zauber gibt +1/+1, Balmor gibt allen +1/+0 und Trampeln.",
                   "en": "Colorstorm Stallion (3/3, haste) attacks at once. Every spell gives +1/+1, Balmor gives everyone +1/+0 and trample."}},
            {"t": {"de": "Abschluss", "en": "Finish"},
             "d": {"de": "Brenner erst auf Blocker, zum Schluss ins Gesicht. Heartfire Immolator kann sich opfern und so viel Schaden machen, wie er Stärke hat.",
                   "en": "Burn blockers first, the face at the end. Heartfire Immolator can sacrifice itself to deal damage equal to its power."}},
        ],
        "keys": [
            ["Balmor, Battlemage Captain", {"de": "+1/+0 und Trampeln für alle bei jedem Zauber", "en": "+1/+0 and trample for all on each spell"}],
            ["Colorstorm Stallion", {"de": "Eile, Ward 1, wächst mit Zaubern", "en": "Haste, ward 1, grows with spells"}],
            ["Tomik, Izzet Sparkmage", {"de": "+1 Schaden für jeden Brenner", "en": "+1 damage for every burn spell"}],
        ],
        "mull": {"de": "Behalte 2 bis 3 Länder mit zwei Kreaturen für Runde 2 oder 3.",
                 "en": "Keep 2 to 3 lands with two creatures for turn 2 or 3."},
        "weak": {"de": "Schwach gegen Flächenschaden und große Blocker. Keine starken Rares, eher Spaß in Ranked als Spitze.",
                 "en": "Weak to sweepers and big blockers. No strong rares, more fun than top tier in ranked."},
        "tips": {"de": ["Kostet nur 2 C und 5 U.", "Tomik ist auch im Mono-Rot-Deck: einmal craften, zweimal nutzen."],
                 "en": ["Costs only 2 C and 5 U.", "Tomik is also in the mono-red deck: craft once, use twice."]},
    },
    {
        "id": "Standard-Gruul-Delirium-Midrange-Budget",
        "pips": ["R", "G"],
        "name": {"de": "Gruul Delirium Budget", "en": "Gruul delirium budget"},
        "format": {"de": "Standard (Ranked)", "en": "Standard (ranked)"},
        "archetype": {"de": "Aggro mit Friedhof", "en": "Graveyard aggro"},
        "idea": {
            "de": "Standard-Ersatz für Gruul Woodlands, nach der Meta-Liste Gruul Delirium (Oktober 2026) ohne Rare-Länder. Vier Kartentypen im Friedhof (Delirium) machen deine Kreaturen groß.",
            "en": "Standard replacement for Gruul Woodlands, based on the Gruul Delirium meta list (October 2026) without rare lands. Four card types in your graveyard (delirium) make your creatures big."},
        "plan": [
            {"t": {"de": "Runde 1 bis 2", "en": "Turns 1 to 2"},
             "d": {"de": "Patchwork Beastie (3/3 für G, braucht Delirium zum Angreifen), Tarmogoyf, Fear of Missing Out oder Inti. Beastie und FOMO werfen Karten in den Friedhof.",
                   "en": "Patchwork Beastie (3/3 for G, needs delirium to attack), Tarmogoyf, Fear of Missing Out or Inti. Beastie and FOMO put cards into the graveyard."}},
            {"t": {"de": "Delirium", "en": "Delirium"},
             "d": {"de": "Ziel: Kreatur, Artefakt, Verzauberung, Spontanzauber, Hexerei oder Land im Friedhof, mindestens vier Typen. Dann bekommt Wickerfolk +1/+1 und Trampeln, Violent Urge gibt Doppelschlag.",
                   "en": "Goal: creature, artifact, enchantment, instant, sorcery or land in the graveyard, at least four types. Then Wickerfolk gets +1/+1 and trample, Violent Urge gives double strike."}},
            {"t": {"de": "Abschluss", "en": "Finish"},
             "d": {"de": "Break Out holt eine billige Kreatur mit Eile direkt ins Spiel. Overprotect und Snakeskin Veil schützen den größten Angreifer.",
                   "en": "Break Out puts a cheap creature into play with haste. Overprotect and Snakeskin Veil protect your biggest attacker."}},
        ],
        "keys": [
            ["Tarmogoyf", {"de": "Stärke = Kartentypen in allen Friedhöfen", "en": "Power = card types in all graveyards"}],
            ["Fear of Missing Out", {"de": "Filtert eine Karte, mit Delirium ein zweiter Kampf", "en": "Loots, with delirium an extra combat"}],
            ["Wildfire Wickerfolk", {"de": "Eile, mit Delirium 4/3 Trampeln", "en": "Haste, with delirium 4/3 trample"}],
            ["Violent Urge", {"de": "Mit Delirium Doppelschlag für R", "en": "Double strike for R with delirium"}],
        ],
        "mull": {"de": "Behalte 2 bis 3 Länder mit zwei Kreaturen für Runde 1 oder 2.",
                 "en": "Keep 2 to 3 lands with two creatures for turn 1 or 2."},
        "weak": {"de": "Schwach gegen Friedhof-Hass und Flieger. Die Basics machen die Farben manchmal knapp.",
                 "en": "Weak to graveyard hate and fliers. The basics sometimes make colors tight."},
        "tips": {"de": ["Kostet 17 U, 7 R, 4 M.", "Später zuerst Thornspire Verge und Stomping Ground nachrüsten."],
                 "en": ["Costs 17 U, 7 R, 4 M.", "Upgrade Thornspire Verge and Stomping Ground first later."]},
    },
    {
        "id": "Standard-Mono-Red-Aggro-Budget",
        "pips": ["R"],
        "name": {"de": "Mono-Rot Aggro Budget (Ranked)", "en": "Mono-Red aggro budget (ranked)"},
        "format": {"de": "Standard (Ranked)", "en": "Standard (ranked)"},
        "archetype": {"de": "Aggro mit Brennern", "en": "Aggro with burn"},
        "idea": {
            "de": "Die Meta-Liste Mono-Red Aggro (Oktober 2026) ohne Nova Hellkite und Soulstone Sanctuary. Schnelle Kreaturen mit Eile, Brenner räumen Blocker weg und beenden das Spiel.",
            "en": "The Mono-Red Aggro meta list (October 2026) without Nova Hellkite and Soulstone Sanctuary. Fast creatures with haste, burn clears blockers and ends the game."},
        "plan": [
            {"t": {"de": "Runde 1", "en": "Turn 1"},
             "d": {"de": "Fanatical Firebrand (Eile) oder Hired Claw. Hired Claw macht beim Angriff 1 Schaden und wächst für 1R, wenn der Gegner Leben verloren hat.",
                   "en": "Fanatical Firebrand (haste) or Hired Claw. Hired Claw deals 1 damage on attack and grows for 1R if the opponent lost life."}},
            {"t": {"de": "Runde 2 bis 3", "en": "Turns 2 to 3"},
             "d": {"de": "Emberheart Challenger (Eile, Prowess) oder Tomik: Mit Tomik macht jeder Brenner 1 Schaden mehr. Stingcaster Mage gibt einem Brenner im Friedhof Flashback.",
                   "en": "Emberheart Challenger (haste, prowess) or Tomik: with Tomik every burn spell deals 1 more damage. Stingcaster Mage gives a burn spell in the graveyard flashback."}},
            {"t": {"de": "Abschluss", "en": "Finish"},
             "d": {"de": "Chandra macht jede Runde 2 Schaden oder 4 an einer Kreatur. Zum Schluss gehen Lightning Strike und Burst Lightning ins Gesicht.",
                   "en": "Chandra deals 2 damage each turn or 4 to a creature. At the end Lightning Strike and Burst Lightning go to the face."}},
        ],
        "keys": [
            ["Emberheart Challenger", {"de": "Eile, Prowess, Karte vom Stapel bei Ziel", "en": "Haste, prowess, card from library when targeted"}],
            ["Tomik, Izzet Sparkmage", {"de": "+1 Schaden für jeden Brenner", "en": "+1 damage for every burn spell"}],
            ["Stingcaster Mage", {"de": "Eile, gibt einem Zauber im Friedhof Flashback", "en": "Haste, gives a graveyard spell flashback"}],
            ["Chandra, Torch of Defiance", {"de": "2 Schaden je Runde oder 4 an Kreatur", "en": "2 damage per turn or 4 to a creature"}],
        ],
        "mull": {"de": "Behalte 2 bis 3 Länder mit zwei Kreaturen für Runde 1 oder 2.",
                 "en": "Keep 2 to 3 lands with two creatures for turn 1 or 2."},
        "weak": {"de": "Schwach gegen Lebensgewinn und Flächenschaden. Ohne Nova Hellkite fehlt ein später Flieger.",
                 "en": "Weak to lifegain and sweepers. Without Nova Hellkite a late flier is missing."},
        "tips": {"de": ["Kostet 6 C, 5 U, 8 R, 5 M: alle Rare-Wildcards, die Hälfte der Mythics.", "Später zuerst Nova Hellkite nachrüsten, dann Soulstone Sanctuary.", "Sideboard nur für Bo3. Nicht gespielt; abgeleitet aus der Meta-Liste."],
                 "en": ["Costs 6 C, 5 U, 8 R, 5 M: all rare wildcards, half of the mythics.", "Upgrade Nova Hellkite first later, then Soulstone Sanctuary.", "Sideboard for Bo3 only. Not played; derived from the meta list."]},
    },
    {
        "id": "Historic-Izzet-Wizards-Budget",
        "pips": ["U", "R"],
        "name": {"de": "Izzet Wizards Budget", "en": "Izzet Wizards budget"},
        "format": {"de": "Historic Bo1", "en": "Historic Bo1"},
        "archetype": {"de": "Aggro mit Zaubern und Wizards", "en": "Spells aggro with Wizards"},
        "idea": {
            "de": "Die Meta-Liste Izzet Wizards ohne teure Länder und ohne Flame of Anor. Der Kern bleibt: billige Wizards, jeder Zauber pumpt sie, Dreadhorde Arcanist spielt Zauber aus dem Friedhof nochmal.",
            "en": "The Izzet Wizards meta list without expensive lands and without Flame of Anor. The core stays: cheap Wizards, every spell pumps them, Dreadhorde Arcanist recasts spells from the graveyard."},
        "plan": [
            {"t": {"de": "Runde 1", "en": "Turn 1"},
             "d": {"de": "Soul-Scar Mage (Prowess) oder Symmetry Sage (Flieger). Mit einem Wizard kostet Wizard's Lightning nur R.",
                   "en": "Soul-Scar Mage (prowess) or Symmetry Sage (flier). With a Wizard, Wizard's Lightning costs only R."}},
            {"t": {"de": "Runde 2 bis 3", "en": "Turns 2 to 3"},
             "d": {"de": "Dreadhorde Arcanist greift an und spielt einen Zauber aus dem Friedhof umsonst, dessen Kosten höchstens seiner Stärke entsprechen. Symmetry Sage setzt seine Stärke auf 3, dann gehen auch Wizard's Lightning und Prismari Charm.",
                   "en": "Dreadhorde Arcanist attacks and casts a spell from the graveyard for free if its mana value is at most his power. Symmetry Sage sets his power to 3, then Wizard's Lightning and Prismari Charm work too."}},
            {"t": {"de": "Abschluss", "en": "Finish"},
             "d": {"de": "Balmor gibt bei jedem Zauber allen Kreaturen +1/+0 und Trampeln. Reckless Charge (+3/+0, Eile) kommt per Flashback zurück. Brenner gehen zum Schluss ins Gesicht.",
                   "en": "Balmor gives all your creatures +1/+0 and trample on each spell. Reckless Charge (+3/+0, haste) returns with flashback. Burn goes to the face at the end."}},
        ],
        "keys": [
            ["Dreadhorde Arcanist", {"de": "Spielt beim Angriff einen Zauber aus dem Friedhof", "en": "Casts a spell from the graveyard on attack"}],
            ["A-Symmetry Sage", {"de": "Setzt die Grundstärke einer Kreatur auf 3", "en": "Sets a creature's base power to 3"}],
            ["Balmor, Battlemage Captain", {"de": "+1/+0 und Trampeln für alle bei jedem Zauber", "en": "+1/+0 and trample for all on each spell"}],
            ["Wizard's Lightning", {"de": "3 Schaden für R mit Wizard", "en": "3 damage for R with a Wizard"}],
            ["Shove Aside", {"de": "3 Schaden für R, mit Flash wenn du nicht beginnst", "en": "3 damage for R, flash if you are not on the play"}],
        ],
        "mull": {"de": "Behalte 2 bis 3 Länder mit einem Wizard für Runde 1 oder Arcanist.",
                 "en": "Keep 2 to 3 lands with a turn-1 Wizard or Arcanist."},
        "weak": {"de": "Schwach gegen Flächenschaden und viel Lebensgewinn. Die Tapped-Länder bremsen etwas gegenüber dem Original.",
                 "en": "Weak to sweepers and lots of lifegain. The tapped lands slow it a bit compared to the original."},
        "tips": {"de": ["Kostet alle 8 Rare-Wildcards (4 Arcanist, 4 Soul-Scar Mage).", "Später zuerst Flame of Anor und Fiery Islet nachrüsten.", "Nicht gespielt; abgeleitet aus der Meta-Liste."],
                 "en": ["Uses all 8 rare wildcards (4 Arcanist, 4 Soul-Scar Mage).", "Upgrade Flame of Anor and Fiery Islet first later.", "Not played; derived from the meta list."]},
    },
    {
        "id": "Historic-B4-Gruul-Woodlands",
        "pips": ["R", "G"],
        "name": {"de": "Gruul Woodlands Kombo (Meta)", "en": "Gruul Woodlands combo (meta)"},
        "format": {"de": "Historic Bo1", "en": "Historic Bo1"},
        "archetype": {"de": "Friedhof-Kombo", "en": "Graveyard combo"},
        "idea": {
            "de": "Meta-Liste (Tier 1 im Bo1 Historic laut MTG Arena Zone, 02.12.2026). Du wirfst Omniscience und God-Pharaoh's Gift in den Friedhof. Shifting Woodland wird mit Delirium zur Kopie davon, dann spielst du Eldrazi und Atraxa umsonst.",
            "en": "Meta list (tier 1 in Bo1 Historic per MTG Arena Zone, 2026-12-02). You put Omniscience and God-Pharaoh's Gift into the graveyard. With delirium Shifting Woodland becomes a copy of one, then you cast Eldrazi and Atraxa for free."},
        "plan": [
            {"t": {"de": "Runde 1 bis 3", "en": "Turns 1 to 3"},
             "d": {"de": "Faithless Looting, Malevolent Rumble, Satyr Wayfinder und Cathartic Pyre füllen den Friedhof. Ziel: vier Kartentypen dort (Delirium) und Omniscience oder Gift im Friedhof.",
                   "en": "Faithless Looting, Malevolent Rumble, Satyr Wayfinder and Cathartic Pyre fill the graveyard. Goal: four card types there (delirium) and Omniscience or Gift in the graveyard."}},
            {"t": {"de": "Kombo", "en": "Combo"},
             "d": {"de": "Für 2GG wird Shifting Woodland bis Zugende zu Omniscience: Du spielst Ulamog, Emrakul oder Atraxa aus der Hand ohne Kosten. Alternativ wird es zu God-Pharaoh's Gift und holt eine Kreatur aus dem Friedhof als 4/4 mit Eile.",
                   "en": "For 2GG Shifting Woodland becomes Omniscience until end of turn: cast Ulamog, Emrakul or Atraxa from your hand for free. Or it becomes God-Pharaoh's Gift and returns a creature from the graveyard as a 4/4 with haste."}},
            {"t": {"de": "Schutz", "en": "Protection"},
             "d": {"de": "Traverse the Ulvenwald holt mit Delirium eine Kreatur oder Shifting Woodland. Vampires' Vengeance räumt kleine Kreaturen ab.",
                   "en": "With delirium Traverse the Ulvenwald fetches a creature or Shifting Woodland. Vampires' Vengeance clears small creatures."}},
        ],
        "keys": [
            ["Shifting Woodland", {"de": "Wird mit Delirium zur Kopie einer Karte im Friedhof", "en": "With delirium becomes a copy of a card in the graveyard"}],
            ["Omniscience", {"de": "Zauber aus der Hand ohne Manakosten", "en": "Cast spells from hand without paying mana"}],
            ["God-Pharaoh's Gift", {"de": "Holt Kreaturen aus dem Friedhof als 4/4 mit Eile", "en": "Returns creatures from the graveyard as 4/4 with haste"}],
            ["Malevolent Rumble", {"de": "Füllt den Friedhof und findet eine bleibende Karte", "en": "Fills the graveyard and finds a permanent"}],
        ],
        "mull": {"de": "Behalte Hände mit Shifting Woodland oder Traverse und mindestens einem Friedhof-Füller.",
                 "en": "Keep hands with Shifting Woodland or Traverse and at least one graveyard filler."},
        "weak": {"de": "Schwach gegen Friedhof-Hass (Soul-Guide Lantern, Ghost Vacuum) und schnelle Aggro-Decks. Sehr teuer: 22 Rares, 12 Mythics.",
                 "en": "Weak to graveyard hate (Soul-Guide Lantern, Ghost Vacuum) and fast aggro. Very expensive: 22 rares, 12 mythics."},
        "tips": {"de": ["Liste aus der Zusammenfassung der Seite, Kartenzahl und Legalität geprüft, nicht gespielt."],
                 "en": ["List from the page summary; card count and legality checked, not played."]},
    },
]

import sys
sys.path.insert(0, HERE)
from decks_neu import EXTRA
import deckbau
import decknamen  # noqa: E402 - Bestand: Importe nach sys.path.insert
import papierregeln
import spielweise
DECKS += EXTRA
try:
    import manarechner as statistik  # Kurve, Pips, Starthand je Deck (deck_stats); fehlt das Modul, bleibt stats leer
except ImportError:
    statistik = None

UI = {
    "de": {"title": "Deck-Spielweise", "sub": "Wähle ein Deck und lies, wie du es spielst.", "deck": "Deck", "idea": "Grundidee", "plan": "Spielplan",
           "keys": "Schlüsselkarten", "mull": "Startblatt", "weak": "Schwächen", "tips": "Tipps", "list": "Deckliste", "imp": "Import-Code",
           "copy": "Code kopieren", "copied": "Kopiert", "imphint": "In Arena: Decks, Import, einfügen.", "fmt": "Format", "arch": "Spielart", "lang": "English",
           "craft": "Wildcards", "ready": "jetzt baubar", "missing": "Fehlende Karten", "cards": "Karten",
           "cardshint": "Karte antippen oder überfahren für den Regeltext.", "coll": "Sammlung vom", "old": "Sammlung vom {d}, seit {n} Tagen nicht gelesen.",
           "have": "vorhanden", "short": "reicht nicht", "rar": {"common": "C", "uncommon": "U", "rare": "R", "mythic": "M"},
           "modi": "Legal in", "modinames": {"S": "Standard", "A": "Alchemy", "E": "Explorer", "H": "Historic", "T": "Timeless", "P": "Pioneer", "M": "Modern", "C": "Commander", "B": "Brawl"},
           "br": "Bracket", "brnames": {"1": "Spaß", "2": "Solide", "3": "Stark", "4": "Meta"},
           "brscale": ["1 Spaß: Thema vor Stärke, gewinnt selten.", "2 Solide: funktioniert, Budget, Rangliste bis etwa Gold.",
                       "3 Stark: klare Synergie, gute Antworten, Platin bis Diamant.", "4 Meta: Tier-Liste, optimiert, Mythic-tauglich."],
           "brnote": "Geschätzt, nicht gespielt. Nach Vorbild der Commander-Brackets.",
           "salz": {"counter": "viele Gegenzauber", "combo": "Kombo", "discard": "Handzerstörung", "wrath": "Massenvernichtung"}, "salzlbl": "Fies"},
    "en": {"title": "Deck play guide", "sub": "Pick a deck and read how to play it.", "deck": "Deck", "idea": "Core idea", "plan": "Game plan",
           "keys": "Key cards", "mull": "Opening hand", "weak": "Weaknesses", "tips": "Tips", "list": "Decklist", "imp": "Import code",
           "copy": "Copy code", "copied": "Copied", "imphint": "In Arena: Decks, Import, paste.", "fmt": "Format", "arch": "Style", "lang": "Deutsch",
           "craft": "Wildcards", "ready": "buildable now", "missing": "Missing cards", "cards": "Cards",
           "cardshint": "Tap or hover a card for its rules text.", "coll": "Collection from", "old": "Collection from {d}, not read for {n} days.",
           "have": "available", "short": "not enough", "rar": {"common": "C", "uncommon": "U", "rare": "R", "mythic": "M"},
           "modi": "Legal in", "modinames": {"S": "Standard", "A": "Alchemy", "E": "Explorer", "H": "Historic", "T": "Timeless", "P": "Pioneer", "M": "Modern", "C": "Commander", "B": "Brawl"},
           "br": "Bracket", "brnames": {"1": "Fun", "2": "Solid", "3": "Strong", "4": "Meta"},
           "brscale": ["1 Fun: theme over power, rarely wins.", "2 Solid: works, budget, ladder up to about Gold.",
                       "3 Strong: clear synergy, good answers, Platinum to Diamond.", "4 Meta: tier list, optimized, ready for Mythic."],
           "brnote": "Estimated, not played. Modelled on the Commander brackets.",
           "salz": {"counter": "many counterspells", "combo": "combo", "discard": "hand disruption", "wrath": "board wipes"}, "salzlbl": "Salty"},
}


def ersteinrichtung():
    """Frischer Klon: leere Sammlung und null Wildcards / fresh clone: empty collection, zero wildcards."""
    leer = {"wildcards.json": {"common": 0, "uncommon": 0, "rare": 0, "mythic": 0, "stand": ""},
            os.path.join("out", "mtga_collection.json"): {"cards": []}}
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    for name, inhalt in leer.items():
        with contextlib.suppress(FileExistsError), open(os.path.join(HERE, name), "x", encoding="utf-8") as f:
            json.dump(inhalt, f)


ersteinrichtung()
BY = deckbau.collection()
# Buchstabe je Arena-Modus; Legalität aus out\karten_<Format>.json (kartendb.py)
MODI = [("S", "Standard"), ("A", "Alchemy"), ("E", "Explorer"), ("H", "Historic"), ("T", "Timeless")]

# Bracket 1-4 nach Vorbild der Commander-Brackets; geschätzt, keins der Decks ist gespielt.
# salz = Elemente, die Gegner oft als unfair empfinden (wie "Game Changers" in Commander).
BRACKETS = {
    "Historic-Izzet-Wizards": (4, "Meta-Liste, Tier 1 im Bo1 Historic (MTG Arena Zone, 01.12.2026).", "Meta list, tier 1 in Bo1 Historic (MTG Arena Zone, 2026-12-01).", []),
    "Historic-B4-Gruul-Woodlands": (4, "Meta-Liste, Tier 1 im Bo1 Historic (MTG Arena Zone, 02.12.2026).", "Meta list, tier 1 in Bo1 Historic (MTG Arena Zone, 2026-12-02).", ["combo"]),
    "Standard-Izzet-Prowess-Tempo": (2, "Funktioniert, aber ohne starke Rares; eher Spaß als Spitze.", "Works, but without strong rares; more fun than top tier.", []),
    "Standard-Gruul-Delirium-Midrange-Budget": (3, "Meta-Kern von Gruul Delirium mit Tarmogoyf, aber ohne gute Länder.", "Gruul Delirium meta core with Tarmogoyf, but without good lands.", []),
    "Standard-Mono-Red-Aggro-Budget": (3, "Meta-Kern von Mono-Red Aggro, ohne Nova Hellkite und gute Länder; nah an B4.", "Mono-Red Aggro meta core, without Nova Hellkite and good lands; close to B4.", []),
    "Historic-Izzet-Wizards-Budget": (3, "Meta-Kern, aber schwächere Länder und ohne Flame of Anor; nah an B4.", "Meta core, but weaker lands and no Flame of Anor; close to B4.", []),
    "Standard-Izzet-Tempo": (3, "Klare Synergie (Crab + Sunderflock), effiziente Antworten, aber eigene Liste, kein Meta.", "Clear synergy (Crab + Sunderflock), efficient answers, but a homebrew, not meta.", ["counter"]),
    "P3-Izzet-Painter-Grindstone-Combo": (
        3,
        "Kombo mit Kommandeur Iron Man und vielen Suchern, aber Singleton: nur ein Servant, ein Grindstone.",
        "Combo with Iron Man as commander and many tutors, but singleton: one Servant, one Grindstone.",
        ["combo", "counter"],
    ),
    "Timeless-Grindstone-Servant": (3, "Zwei-Karten-Kombo gewinnt aus dem Nichts, sonst schwach gegen schnelle Timeless-Decks.", "Two-card combo wins out of nowhere, otherwise weak to fast Timeless decks.", ["combo", "counter"]),
    "Standard-Golgari-Lifegain-Midrange": (2, "Funktioniert und hat Synergie, aber Gildentore statt guter Länder.", "Works and has synergy, but guild gates instead of good lands.", []),
    "Standard-Mono-Red-Burn-Aggro": (2, "Viel Schaden, aber wenige Kreaturen und 22 Gebirge.", "Lots of damage, but few creatures and 22 Mountains.", []),
    "Standard-Orzhov-Discard-Midrange": (2, "Budget-Liste; nimmt dem Gegner die Hand, gewinnt langsam.", "Budget list; strips the opponent's hand, wins slowly.", ["discard"]),
    "Standard-Mono-Black-Wrath-Control": (2, "Viel Entfernung, wenige Gewinnbedingungen.", "Lots of removal, few win conditions.", ["wrath"]),
    "Standard-Mono-Blue-Counterspells-Control": (2, "Kontert viel, hat aber kaum Druck.", "Counters a lot but has little pressure.", ["counter"]),
}


def lies(*teile, leer=None):
    p = os.path.join(HERE, *teile)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else leer


ROT = lies("rotation.json", leer={"sets": [], "wann": {"de": "", "en": ""}})
ERG = lies("ergebnisse.json", leer={})  # Match-Ergebnisse aus dem Programm: {deck_id: [[datum, "S"|"N"], ...]}


def alias():
    """decks\\namen.json {"arena": {alte ID: neue ID}} aus umbenennen.py; fehlt oder kaputt = leer."""
    try:
        a = (lies("decks", "namen.json", leer={}) or {}).get("arena")
    except (ValueError, AttributeError):
        return {}
    return {k: v for k, v in a.items() if isinstance(v, str)} if isinstance(a, dict) else {}


ALIAS = alias()
for d in DECKS:  # Texte stehen unter der alten ID im Code; nach Umbenennen neue ID und Schema-Name (A4)
    if ALIAS.get(d["id"], d["id"]) != d["id"]:
        d["orig"], d["id"] = d["id"], ALIAS[d["id"]]
        d["name"] = {"de": decknamen.anzeige(d["id"]), "en": decknamen.anzeige(d["id"])}


def eigenes(deck_id):
    """Deck aus dem Editor ohne Spielweise-Texte: nur Name, Format und Farben."""
    fmt, main, side, _ = deckbau.parse(os.path.join(HERE, "decks", deck_id + ".txt"))
    db = (deckbau.kartendb(fmt) or {}).get("karten", {})
    brawl = fmt == "Brawl"  # Pips: Farbidentitaet inkl. Kommandeur (side)
    namen = (*main, *(side if brawl else ()))
    farben = set()
    for c in namen:
        k = db.get(c, {})
        farben |= set(deckbau.ident_text(c, k) if brawl and k else k.get("farbe", ""))
    leer = {"de": "", "en": ""}
    return {"id": deck_id, "eigen": True, "pips": [f for f in "WUBRG" if f in farben],
            "name": {"de": decknamen.anzeige(deck_id), "en": decknamen.anzeige(deck_id)},
            "format": {"de": fmt, "en": fmt}, "archetype": {"de": "Eigenes Deck", "en": "Own deck"},
            "idea": leer, "plan": [], "keys": [], "mull": leer, "weak": leer, "tips": {"de": [], "en": []}}


def export_da(did):
    """out\\ ist nicht im Repo: fehlt der Arena-Export, ihn wie deckbau.py <id> erzeugen. False = Deck ueberspringen."""
    p = os.path.join(HERE, "out", f"deck_{did}.arena.txt")
    if os.path.exists(p):
        return True
    grund = "kein Export"
    try:
        with contextlib.redirect_stdout(io.StringIO()):  # Pruefausgabe von deckbau gehoert nicht in den Seitenbau
            deckbau.einzel(did)  # schreibt den Export vor der Budget-Pruefung
    except (OSError, ValueError, KeyError) as e:
        grund = type(e).__name__
    if os.path.exists(p):
        return True
    print(f"HINWEIS: {did}: Arena-Export fehlt und laesst sich nicht erzeugen ({grund}), Deck ausgelassen")
    return False


def load(d):
    p = os.path.join(HERE, "out", f"deck_{d['id']}.arena.txt")
    d["modus"] = "arena"
    d["code"] = open(p, encoding="utf-8", errors="replace").read().strip()
    q = os.path.join(HERE, "decks", d["id"] + ".txt")
    d["quelle"] = deckbau.text_lesen(q)  # fuer den Editor
    d["geaendert"] = datetime.datetime.fromtimestamp(os.path.getmtime(q)).isoformat(timespec="seconds")
    fmt, main, side, _ = deckbau.parse(q)
    d["fmt"] = fmt
    d["cmd"] = fmt == "Brawl"  # Kommandozone = side (wie bei Papier-Commander)
    db = (deckbau.kartendb(fmt) or {}).get("karten", {})
    tot, miss = deckbau.craft_need([(fmt, main, side)], BY)
    d["need"] = tot
    d["miss"] = [[c, r or "?", m] for c, (r, m) in sorted(miss.items())]
    # Regeltext aus der Arena-DB, nicht aus Modellwissen
    # 4. Element: Seltenheit (common|uncommon|rare|mythic|land|""), fuer Starthand-Rauten
    d["cards"] = [[n, c, {k: db.get(c, {}).get(k, "") for k in ("kosten", "typ", "pt", "text")}, db.get(c, {}).get("seltenheit", "")]
                  for part in (main, side) for c, n in part.items()]
    d["nmain"] = len(main)
    karten = [c for part in (main, side) for c in part if not papierregeln.ist_basic(c)]
    d["modi"] = "".join(b for b, f in MODI if (db_f := deckbau.kartendb(f)) and all(c in db_f["karten"] for c in karten))
    if fmt == "Brawl" and all(c in db for c in karten):  # B nur fuer Brawl-Decks (ein 60er waere dort nicht spielbar)
        d["modi"] += "B"
    b = BRACKETS.get(d.get("orig", d["id"]))  # Brackets stehen unter der alten ID
    d["bracket"] = {"n": b[0], "why": {"de": b[1], "en": b[2]}, "salz": b[3]} if b else None
    # Rotation: Karte rotiert, wenn alle Standard-legalen Drucke aus rotierenden Sets stammen
    std = (deckbau.kartendb("Standard") or {}).get("karten", {})
    rot = {s.upper() for s in ROT["sets"]}
    d["rotiert"] = sorted(c for c in set(karten) if "S" in d["modi"] and std.get(c, {}).get("sets")
                          and {s.upper() for s in std[c]["sets"]} <= rot)
    d["bilanz"] = ERG.get(d["id"], [])
    d["fremd"] = decknamen.ist_fremd(d["id"])  # Deck eines anderen Spielers (Arena-Vorlage): Seite kann es ausblenden
    d["stats"] = statistik.deck_stats(fmt, main, side, db) if statistik and db else {}  # ohne Kartendaten keine Nullen
    # von Claude erzeugte Spielweise (per Knopf): ersetzt die Texte, auch handgeschriebene; sw = {stand, veraltet}
    spielweise.anwenden(d, os.path.join(HERE, "decks", spielweise.ORDNER, d["id"] + ".json"), main, side)
    return d


def craft_plan(data, wild):
    """Fehlende Karten ueber alle Decks: zuerst die, die mehrere Decks brauchen."""
    karten = {}
    for d in data:
        for c, r, m in d["miss"]:
            k = karten.setdefault(c, {"name": c, "r": r, "n": 0, "decks": [], "rot": False})
            k["n"] = max(k["n"], m)
            k["decks"].append(d["id"])
            k["rot"] = k["rot"] or c in d["rotiert"]
    rang = {"mythic": 0, "rare": 1, "uncommon": 2, "common": 3}
    liste = sorted(karten.values(), key=lambda k: (-len(k["decks"]), rang.get(k["r"], 4), k["name"]))
    decks = [{"id": d["id"], "name": d["name"], "need": d["need"],
              "unklar": any(r == "?" for _, r, _ in d["miss"]),  # Kartendaten fehlen: Bedarf unbekannt
              "ok": all(r != "?" for _, r, _ in d["miss"]) and all(d["need"].get(r, 0) <= wild.get(r, 0) for r in deckbau.RAR)}
             for d in data]
    return {"karten": liste, "decks": sorted(decks, key=lambda x: (not x["ok"], sum(x["need"].values())))}


with open(os.path.join(HERE, "spielweise.template.html"), "rb") as f:
    VORLAGE = f.read()
TEMPLATE = VORLAGE.decode("utf-8").replace("\r\n", "\n")
# nur Decks mit Datei in decks\ (Historic-/Timeless-Fassungen liegen in decks\historic)
ids = {d["id"] for d in DECKS}
eigene = [eigenes(f[:-4]) for f in sorted(os.listdir(os.path.join(HERE, "decks"))) if f.endswith(".txt") and f[:-4] not in ids]
data = [load(d) for d in DECKS + eigene if os.path.exists(os.path.join(HERE, "decks", d["id"] + ".txt")) and export_da(d["id"])]
coll = json.load(open(os.path.join(HERE, "out", "mtga_collection.json"), encoding="utf-8"))
wild = json.load(open(os.path.join(HERE, "wildcards.json"), encoding="utf-8"))
info = {"coll": coll.get("exported", "")[:10], "wild": wild, "today": datetime.date.today().isoformat(),
        "rotwann": ROT["wann"], "plan": craft_plan(data, wild),
        "plan_eigen": craft_plan([d for d in data if not d["fremd"]], wild)}  # Plan ohne Decks anderer Spieler
def js(x):
    # "<" als <: kein </script> oder <!-- aus Deck- oder Kartennamen im Skript
    return json.dumps(x, ensure_ascii=False).replace("<", "\\u003c")


def papier_decks():
    import papierseite  # Papier-Decks aus decks\papier; leer, solange es keine gibt

    return papierseite.decks()


papier = papier_decks()
BLOECKE = {"DATA": js(data), "PAPIER": js(papier), "UI": js(UI), "INFO": js(info)}
# ein Durchgang: Platzhalter-Text in einer Deckdatei wird nicht erneut ersetzt
page = re.sub(r"/\*(DATA|PAPIER|UI|INFO)\*/(?:\[\]|\{\})", lambda m: BLOECKE[m.group(1)], TEMPLATE.replace("{{VERSION}}", VERSION))
ziel = os.environ.get("SEITE_ZIEL") or os.path.join(HERE, "spielweise.html")  # Tests bauen in _test\_bau, nicht ins getrackte File
os.makedirs(os.path.dirname(os.path.abspath(ziel)), exist_ok=True)
with open(ziel + ".tmp", "w", encoding="utf-8") as f:
    f.write(page + f"<!-- {hashlib.sha256(VORLAGE).hexdigest()} -->\n")  # app.seite_veraltet erkennt daran die Vorlage
os.replace(ziel + ".tmp", ziel)
print("spielweise.html written,", len(data), "decks,", len(papier), "paper decks")
