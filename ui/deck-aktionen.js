/* deck-aktionen.js 1.0.1: Deck-Aktionen "Legal machen" und "Spielweise erzeugen" / deck actions "Make legal" and "Generate play guide".
   Zusammengelegt aus legal.js 1.0.0 und spielweise.js 1.0.0; beide Knoepfe stehen jetzt in der Aktionsleiste der Deckansicht (DM.aktion).
   DE: (1) Legal machen: in der Leiste nur, wenn das Format-Kuerzel in modi fehlt; im Editor neben "Pruefen", sobald die Pruefung
           nicht legale Karten meldet. Vorschlag von POST /api/deck/legal kommt per DMEditor.setText in den Editor, gespeichert wird erst mit "Speichern".
       (2) Spielweise erzeugen: Claude schreibt die Texte (POST /api/deck/spielweise), Status in der Zeile unter der Leiste.
   EN: (1) Make legal: in the bar only for decks with cards not legal in their format; in the editor after Check. Nothing saved until Save.
       (2) Generate play guide: Claude writes the texts; status below the bar; replacing texts asks first in a page-style dialog.
   Einbindung / include: <script src="ui/deck-aktionen.js"></script> nach dem Template-Skript (braucht window.DM, window.DMEditor).
   Fremdtext nur per textContent (DM.h). */

/* ---------- Legal machen / Make legal ---------- */
(function () {
  "use strict";
  const DM = window.DM,
    E = window.DMEditor;
  if (!DM || !E || !DM.APP) return;
  const h = DM.h,
    $ = (id) => document.getElementById(id);
  const KZ = {
    Standard: "S",
    Alchemy: "A",
    Explorer: "E",
    Historic: "H",
    Timeless: "T",
    Brawl: "B",
  };
  // Fehler {de,en} aus deckbau.check: Kennung ist das Ende des deutschen Textes (deckbau.NICHT_LEGAL)
  const illegal = (e) => !!e && String(e.de || "").endsWith("nicht legal im Format");
  const TX = {
    de: {
      knopf: "Legal machen",
      titel: "Nicht legal",
      tip: "Tauscht nicht legale Karten gegen legale, zuerst aus deiner Sammlung. Der Vorschlag kommt in den Editor; gespeichert wird erst mit Speichern.",
      lauf: "Baue um …",
      karten: (n) => n + (n === 1 ? " Karte" : " Karten"),
      getauscht: " getauscht",
      entfernt: (n) => n + " entfernt",
      auf: (n) => n + (n === 1 ? " Basisland" : " Basisländer") + " aufgefüllt",
      offen: "Noch nicht gespeichert.",
      schon: "Schon legal, nichts getauscht.",
      statt: "statt",
      kein: "kein Ersatz gefunden",
      aufL: "Basisländer aufgefüllt, damit die Kartenzahl bleibt",
      rest: "Noch nicht legal:",
      hinweis:
        "Vorschlag, Spielstärke nicht geprüft. Erst Speichern übernimmt ihn, die alte Fassung kommt in den Verlauf.",
      fehl: "Legal machen fehlgeschlagen.",
      geaendert: "Der Text im Editor hat sich während des Umbaus geändert. Vorschlag nicht übernommen, bitte erneut „Legal machen“ wählen.",
      liste: "Tauschliste",
    },
    en: {
      knopf: "Make legal",
      titel: "Not legal",
      tip: "Swaps cards that are not legal for legal ones, owned cards first. The suggestion goes into the editor; nothing is saved until Save.",
      lauf: "Rebuilding …",
      karten: (n) => n + (n === 1 ? " card" : " cards"),
      getauscht: " swapped",
      entfernt: (n) => n + " removed",
      auf: (n) => n + (n === 1 ? " basic land" : " basic lands") + " added",
      offen: "Not saved yet.",
      schon: "Already legal, nothing swapped.",
      statt: "instead of",
      kein: "no replacement found",
      aufL: "basic lands added to keep the card count",
      rest: "Still not legal:",
      hinweis: "Suggestion, playing strength not checked. Only Save applies it; the old version goes into the history.",
      fehl: "Make legal failed.",
      geaendert: "The editor text changed during the rebuild. Suggestion not applied; run “Make legal” again.",
      liste: "Swap list",
    },
  };
  const tx = () => TX[DM.lang()];
  const css = document.createElement("style");
  css.textContent =
    ".lg-b{min-height:44px;min-width:44px}" +
    ".lg-box{margin-top:8px}.lg-box h3{font:500 14px/20px var(--d);margin:0 0 4px;color:var(--text2)}" +
    ".lg-box .keys{margin-top:4px}";
  document.head.append(css);

  const nichtLegal = (d) => {
    const k = d && KZ[d.fmt];
    return !!k && Array.isArray(d.cards) && d.cards.length > 0 && !String(d.modi || "").includes(k);
  };

  // Editor: Knopf neben "Pruefen" und Kasten fuer die Tauschliste unter der Hinweiszeile
  const bE = h("button", { type: "button", class: "lang lg-b", id: "eLegal", hidden: true, onclick: () => umbauen() });
  const box = h("div", { class: "lg-box", id: "eLegalOut", hidden: true });
  $("eCheck").after(bE);
  $("eHw").after(box);
  const beschriften = () => {
    const l = tx();
    bE.textContent = l.knopf;
    bE.title = l.tip;
  };
  const leeren = () => {
    box.replaceChildren();
    box.hidden = true;
  };
  const kurz = (r) => {
    const l = tx(),
      g = new Set(r.getauscht.map((x) => x[0])).size,
      teile = [];
    if (g) teile.push(l.karten(g) + l.getauscht);
    if (r.entfernt.length) teile.push(l.entfernt(r.entfernt.length));
    if (r.aufgefuellt) teile.push(l.auf(r.aufgefuellt));
    return teile.join(", ") + ". " + l.offen;
  };
  const zeigen = (r) => {
    const l = tx(),
      zeile = (a, b) => h("li", null, h("strong", null, a), h("span", null, b));
    const li = [
      ...r.getauscht.map(([alt, neu, n]) => zeile(n + "× " + neu, l.statt + " " + alt)),
      ...r.entfernt.map(([c, n]) => zeile(n + "× " + c, l.kein)),
    ];
    if (r.aufgefuellt) li.push(zeile("+" + r.aufgefuellt, l.aufL));
    const kids = [h("h3", null, l.liste), h("ul", { class: "keys" }, li)];
    const rest = (r.fehler || []).filter(illegal).map((e) => DM.t(e));
    if (rest.length) kids.push(h("p", { class: "bad" }, l.rest + " " + rest.join("; ")));
    kids.push(h("p", { class: "hint" }, l.hinweis));
    box.replaceChildren(...kids);
    box.hidden = false;
  };
  let lauf = 0;
  async function umbauen() {
    const l = tx(),
      mein = ++lauf;
    leeren();
    bE.disabled = true;
    E.hinweis(l.lauf);
    const gesendet = E.text(); // Stand beim Absenden / text as sent
    let r = null;
    try {
      r = await DM.api.post("/api/deck/legal", { modus: E.modus(), text: gesendet, format: E.fmt() });
    } catch {
      r = null;
    }
    if (mein !== lauf) return;
    bE.disabled = false;
    if (!r || r._http >= 400 || typeof r.text !== "string" || !Array.isArray(r.getauscht)) {
      E.hinweis((r && r.fehler && DM.t(r.fehler)) || l.fehl);
      return;
    }
    // Text im Editor geändert: Vorschlag nicht übernehmen / editor text changed: suggestion not applied
    if (E.text() !== gesendet) {
      E.hinweis(l.geaendert);
      return;
    }
    if (!r.geaendert) {
      E.hinweis(l.schon);
      bE.hidden = true;
      return;
    }
    E.setText(r.text);
    E.hinweis(kurz(r));
    zeigen(r);
    bE.hidden = !!r.ok;
    const c = $("eCheck"); // neue Liste gleich pruefen (Legalitaet, Wildcard-Bedarf); speichert nichts
    if (c && !c.disabled) c.click();
  }
  DM.editorHook({
    nur: "arena",
    render: (a) => {
      const f = a && Array.isArray(a.fehler) ? a.fehler : [];
      bE.hidden = !f.some(illegal);
      return false; // Standard-Anzeige bleibt
    },
  });
  E.on("open", () => {
    lauf++;
    bE.hidden = true;
    bE.disabled = false;
    leeren();
  });
  E.on("close", () => {
    lauf++;
    bE.hidden = true;
    leeren();
  });
  DM.on("modus", () => {
    bE.hidden = true;
    leeren();
  });
  DM.on("lang", beschriften);
  beschriften();

  // Deckansicht: Knopf in der Aktionsleiste, nur wenn das Deck im eigenen Format nicht legal ist (Titel nennt das Format)
  DM.aktion("legal", {
    nur: "arena",
    order: 20,
    render: (d) => {
      if (!nichtLegal(d)) return null;
      const l = tx();
      return h(
        "button",
        {
          type: "button",
          class: "btn lg-b",
          id: "dLegal",
          title: l.titel + " (" + d.fmt + "). " + l.tip,
          onclick: () => {
            if (E.oeffnen(d)) umbauen();
          },
        },
        DM.ico("shield"),
        h("span", { class: "bl" }, l.knopf),
      );
    },
  });
})();

/* ---------- Spielweise erzeugen / Generate play guide (aus spielweise.js 1.0.0) ----------
   Nur auf Knopfdruck: POST /api/deck/spielweise {modus, deck}; Claude schreibt die Texte (30-90 s, kostet Kontingent).
   Ohne Texte: "Spielweise erzeugen" (Hauptknopf); veraltet: "Neu erzeugen" mit Hinweis; sonst leiser Knopf "Neu erzeugen".
   Vorhandene Texte ersetzt der Knopf erst nach einer Bestaetigung im Seitenstil (Dialog wie in loeschen.js, kein confirm()).
   Waehrend des Laufs ist der Knopf gesperrt und die Statuszeile unter der Leiste zeigt den Fortschritt. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || !DM.APP) return;
  const h = DM.h;
  const TX = {
    de: {
      erzeugen: "Spielweise erzeugen",
      erzeugenKurz: "Spielweise",
      neu: "Neu erzeugen",
      neuKurz: "Neu erzeugen",
      alt: "Spielweise passt nicht mehr zur Liste",
      tip: "Claude schreibt die Spielweise auf Deutsch und Englisch. An Claude gehen nur Format, Deckname und Kartenliste mit Kartentexten, keine Sammlung, keine Ergebnisse, keine Notizen. Dauert 30 bis 90 Sekunden und verbraucht Claude-Kontingent.",
      frageT: "Spielweise neu erzeugen?",
      frage:
        "Die vorhandenen Spielweise-Texte dieses Decks durch neue von Claude ersetzen? Das dauert bis zu 2 Minuten.",
      abbr: "Abbrechen",
      lauf: "Claude schreibt die Spielweise … (bis zu 2 Minuten)",
      anderer: "Claude schreibt gerade die Spielweise eines anderen Decks.",
      ok: (s) => "Spielweise gespeichert" + (s ? " (" + Math.round(s) + " s)." : "."),
      fehl: "Spielweise erzeugen fehlgeschlagen.",
    },
    en: {
      erzeugen: "Generate play guide",
      erzeugenKurz: "Play guide",
      neu: "Regenerate",
      neuKurz: "Regenerate",
      alt: "Play guide no longer matches the list",
      tip: "Claude writes the play guide in German and English. Claude only gets the format, deck name and card list with rules text: no collection, no results, no notes. Takes 30 to 90 seconds and uses Claude quota.",
      frageT: "Generate the play guide again?",
      frage: "Replace this deck's play guide texts with new ones from Claude? This takes up to 2 minutes.",
      abbr: "Cancel",
      lauf: "Claude is writing the play guide … (up to 2 minutes)",
      anderer: "Claude is writing the play guide of another deck.",
      ok: (s) => "Play guide saved" + (s ? " (" + Math.round(s) + " s)." : "."),
      fehl: "Generating the play guide failed.",
    },
  };
  const tx = () => TX[DM.lang()] || TX.en;
  const css = document.createElement("style");
  css.textContent =
    ".sw-b[disabled]{opacity:.6;cursor:progress}" +
    ".sw-leise{border-color:transparent;background:none;color:var(--text2)}" +
    ".sw-leise:hover{border-color:var(--line);color:var(--text)}" +
    ".sw-st{display:block;font-size:14px;line-height:20px;color:var(--text2)}" +
    ".sw-st:empty{display:none}" +
    ".sw-st.bad,.sw-alt{color:var(--R)}" +
    ".sw-d p{margin:0 0 16px}.sw-d .tools{justify-content:flex-end}.sw-d .tools button{min-height:44px}";
  document.head.append(css);

  const FELDER = ["archetype", "idea", "plan", "keys", "mull", "weak", "tips"];
  const zwei = (x) => !!x && typeof x.de === "string" && typeof x.en === "string";
  const gueltig = (s) =>
    !!s &&
    zwei(s.archetype) &&
    zwei(s.idea) &&
    Array.isArray(s.plan) &&
    Array.isArray(s.keys) &&
    zwei(s.mull) &&
    zwei(s.weak) &&
    !!s.tips &&
    Array.isArray(s.tips.de) &&
    Array.isArray(s.tips.en);
  const hatTexte = (d) => !!(d.idea && (d.idea.de || d.idea.en)) || (Array.isArray(d.plan) && d.plan.length > 0);
  const schluessel = (d) => d.modus + ":" + d.id;
  let lauf = null; // Schluessel des Decks, fuer das Claude gerade schreibt
  const meldung = {}; // Schluessel -> {ok, dauer} | {fehler}

  // Bestaetigung im Seitenstil (statt confirm): Abbrechen hat den Fokus, Esc schliesst
  const frageT = h("h2", { id: "sw-h" });
  const frageP = h("p");
  const abbr = h("button", { type: "button", class: "lang" });
  const los = h("button", { type: "button", class: "copy", "data-aktion": "spielweise-ok" });
  const frage = h(
    "dialog",
    { class: "dlg klein sw-d", "aria-labelledby": "sw-h" },
    h("div", { class: "dlg-k" }, frageT),
    h("div", { class: "dlg-b" }, frageP, h("div", { class: "tools" }, abbr, los)),
  );
  document.body.append(frage);
  let ziel = null;
  abbr.addEventListener("click", () => frage.close());
  los.addEventListener("click", () => {
    const d = ziel;
    frage.close();
    if (d) schreiben(d);
  });
  frage.addEventListener("close", () => {
    ziel = null;
  });

  function erzeugen(d) {
    if (lauf) return;
    if (!hatTexte(d)) return schreiben(d);
    const l = tx();
    frageT.textContent = l.frageT;
    frageP.textContent = l.frage;
    abbr.textContent = l.abbr;
    los.textContent = l.neu;
    ziel = d;
    frage.showModal();
    abbr.focus();
  }

  async function schreiben(d) {
    if (lauf) return;
    const k = schluessel(d);
    lauf = k;
    delete meldung[k];
    DM.refresh();
    let r = null;
    try {
      r = await DM.api.post("/api/deck/spielweise", { modus: d.modus, deck: d.id });
    } catch {
      r = null;
    }
    lauf = null;
    if (r && r._http < 400 && r.ok && gueltig(r.spielweise)) {
      FELDER.forEach((f) => (d[f] = r.spielweise[f]));
      d.sw = { stand: String(r.stand || ""), veraltet: false };
      d.eigen = false;
      meldung[k] = { ok: true, dauer: Number(r.dauer_s) || 0 };
    } else {
      meldung[k] = { fehler: (r && r.fehler) || null };
    }
    DM.refresh();
  }

  DM.aktion("spielweise", {
    order: 30,
    render: (d, zeile) => {
      if (!d || !Array.isArray(d.cards) || !d.cards.length) return null;
      const l = tx(),
        k = schluessel(d),
        laeuft = lauf === k,
        anderer = !!lauf && !laeuft,
        leer = !hatTexte(d),
        alt = !!(d.sw && d.sw.veraltet),
        m = meldung[k];
      let text = "";
      if (laeuft) text = l.lauf;
      else if (anderer) text = l.anderer;
      else if (m && m.ok) text = l.ok(m.dauer);
      else if (m) text = DM.t(m.fehler) || l.fehl;
      else if (alt) text = l.alt;
      const bad = !!m && !m.ok && !laeuft;
      if (zeile)
        zeile.append(
          h(
            "span",
            { class: "sw-st" + (bad ? " bad" : ""), id: "swStatus", role: "status", "aria-live": "polite" },
            text,
          ),
        );
      return h(
        "button",
        {
          type: "button",
          class: "btn sw-b" + (leer ? " copy prim" : alt ? "" : " sw-leise"),
          id: "dSpielweise",
          title: l.tip,
          "aria-label": leer ? l.erzeugen : l.neu,
          disabled: laeuft || anderer,
          "aria-describedby": "swStatus",
          onclick: () => erzeugen(d),
        },
        DM.ico("book"),
        h("span", { class: "bl" }, leer ? l.erzeugenKurz : l.neuKurz),
      );
    },
  });
})();
