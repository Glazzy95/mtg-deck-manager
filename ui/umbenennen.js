/* Decks umbenennen / Rename decks v1.2.0 (1.1.0: Datei-ID ohne Format; 1.2.0: Fremd-Filter wie die Deckleiste, DM.fremd)
   DE: Reiter "Planen", Bereich Werkzeuge: Tabelle alt -> neu; Stufe, Strategie, Thema, Budget je Zeile per Klick; Trockenlauf, dann Umbenennen.
       Ausgeblendete Decks anderer Spieler (Schalter dm-fremd) fehlen auch hier; "Zeigen" schaltet wie in der Deckleiste um.
   EN: "Plan" tab, Tools: table old -> new; level, strategy, theme, budget per row by click; dry run, then rename.
       Hidden decks from other players are left out here too; "Show" switches like in the deck list.
   Einbindung / include: <script src="ui/umbenennen.js"></script> nach dem Template-Skript.
   Schema: [B<n>|P<n> - ]<Farbname>[ <Thema>] - <Strategie>[ - Budget]; Datei-ID siehe decknamen.py. Alles per DM.h (Text als Text). */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || !DM.APP) return;
  const h = DM.h;
  const STRATEGIEN = ["Aggro", "Tempo", "Midrange", "Control", "Combo", "Ramp"]; // wie decknamen.py
  const S = (de, en) => ({ de: de, en: en });
  const STUFEN = {
    B: [
      S("Exhibition: Thema vor Stärke, sehr gemütlich.", "Exhibition: theme over power, very casual."),
      S("Core: wie ein aktuelles Precon.", "Core: like a modern precon."),
      S("Upgraded: verbessert, bis 3 Game Changers.", "Upgraded: improved, up to 3 Game Changers."),
      S("Optimized: stark und schnell, ohne Grenzen.", "Optimized: strong and fast, no limits."),
      S("cEDH: Turnier-Commander, maximal optimiert.", "cEDH: competitive Commander, fully optimised."),
    ],
    P: [
      S("Casual: Spaßdeck, ohne Anspruch.", "Casual: fun deck, no ambitions."),
      S("Einsteiger: fertige Liste oder Budget, wenige Rares.", "Starter: ready-made or budget list, few rares."),
      S("Solide: verbessert, aber kein Meta-Deck.", "Solid: improved, but not a meta deck."),
      S("Meta: konkurrenzfähig, Tier 2.", "Meta: competitive, tier 2."),
      S("Top-Meta: Tier 1, Ranglisten-Spitze.", "Top meta: tier 1, top of the ladder."),
    ],
  };
  const TX = {
    de: {
      titel: "Deck-Namen",
      hint: "Stufe, Strategie und Thema per Klick setzen. Die neue Datei-ID entsteht aus Stufe, Farben, Thema und Strategie, ohne Format.",
      sel: "Zeile wählen",
      alt: "Deck",
      stufe: "Stufe",
      strat: "Strategie",
      thema: "Thema",
      bud: "Budget",
      neu: "Neuer Name",
      keine: "–",
      keineT: "Keine Stufe",
      belegt: "Name ist schon vergeben.",
      doppelt: "Zwei Decks bekommen denselben Namen.",
      ungueltig: "Name ungültig.",
      netz: "Server nicht erreichbar.",
      leer: "Keine Decks gefunden.",
      trocken: "Trockenlauf",
      umb: "Umbenennen",
      wahl: (n) => n + " ausgewählt",
      busy: "Läuft ...",
      steps: (n) => n + " Schritte geplant, noch nichts geändert.",
      stepsH: "Zuerst den Trockenlauf ausführen, dann Umbenennen.",
      frage: (n) => n + " Deck(s) wirklich umbenennen? Vorher entsteht eine Sicherung.",
      fertig: (n) => n + " Deck(s) umbenannt.",
      sich: "Sicherung: ",
      seite: "Die Seite wurde nicht neu gebaut. Im Sync-Menü „Nur neu bauen“ wählen.",
      konflikt: "Gesperrt oder Konflikt (409): ",
      fehler: "Fehlgeschlagen: ",
      datei: "Datei",
      ordner: "Ordner",
      schl: "Eintrag",
      b: "B",
      fremd: (n) => n + (n === 1 ? " Deck anderer Spieler ausgeblendet." : " Decks anderer Spieler ausgeblendet."),
      zeigen: "Zeigen",
      stratH: "Bei einigen Decks fehlt die Strategie: bitte per Klick wählen.",
      unsicher: (n) => "Farben unsicher: " + n + (n === 1 ? " Karte" : " Karten") + " ohne Daten, nicht vorgewählt.",
    },
    en: {
      titel: "Deck names",
      hint: "Set level, strategy and theme by click. The new file ID is built from level, colours, theme and strategy, without the format.",
      sel: "Select row",
      alt: "Deck",
      stufe: "Level",
      strat: "Strategy",
      thema: "Theme",
      bud: "Budget",
      neu: "New name",
      keine: "–",
      keineT: "No level",
      belegt: "Name is already taken.",
      doppelt: "Two decks get the same name.",
      ungueltig: "Invalid name.",
      netz: "Server not reachable.",
      leer: "No decks found.",
      trocken: "Dry run",
      umb: "Rename",
      wahl: (n) => n + " selected",
      busy: "Working ...",
      steps: (n) => n + " steps planned, nothing changed yet.",
      stepsH: "Run the dry run first, then rename.",
      frage: (n) => "Really rename " + n + " deck(s)? A backup is made first.",
      fertig: (n) => n + " deck(s) renamed.",
      sich: "Backup: ",
      seite: "The page was not rebuilt. Choose “Rebuild only” in the sync menu.",
      konflikt: "Locked or conflict (409): ",
      fehler: "Failed: ",
      datei: "File",
      ordner: "Folder",
      schl: "Entry",
      fremd: (n) => n + (n === 1 ? " deck from other players hidden." : " decks from other players hidden."),
      zeigen: "Show",
      stratH: "Some decks have no strategy: please pick one by click.",
      unsicher: (n) => "Colours uncertain: " + n + (n === 1 ? " card" : " cards") + " without data, not preselected.",
    },
  };
  const css = document.createElement("style");
  css.textContent =
    ".ub-t{min-width:960px}.ub-t td{vertical-align:top}.ub-t .seg{flex-wrap:wrap}.ub-t .seg>button{min-width:36px;padding:4px 10px}" +
    ".ub-t input[type=text]{width:12ch}.ub-m{font:400 13px/20px var(--m);overflow-wrap:anywhere}.ub-n{min-width:260px;min-height:44px}" +
    "p.ub-bad,.ub-bad .ub-e{color:var(--R)}.ub-t tr.ub-aus td{opacity:.6}" + // Rot nur für Konflikte, nicht für Namen

    ".ub-f{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:16px;min-height:44px}.ub-f>span:last-child{margin-left:auto}" +
    ".ub-o{max-height:200px;overflow:auto}.ub-o:not(:empty){margin-top:8px}.ub-o ul{margin:8px 0 0;padding-left:20px}";
  document.head.append(css);

  const meldung = (j, def) => {
    const f = j && j.fehler;
    if (Array.isArray(f) && f.length) return f.map((x) => DM.t(x)).join(" ");
    return (f && DM.t(f)) || def;
  };
  // Fehlerliste aus decknamen.bauen(): nur der Strategie-Fehler (Text aus FEHLER["strategie"])
  const nurStrat = (f) => Array.isArray(f) && f.length === 1 && /^Strategy missing/.test((f[0] && f[0].en) || "");

  DM.planSlot("namen", {
    titel: { de: "Deck-Namen", en: "Deck names" },
    order: 90,
    render: async function (el) {
      const l = TX[DM.lang()],
        modus = DM.modus();
      let j;
      try {
        j = await DM.api.get("/api/decks/umbenennen?modus=" + encodeURIComponent(modus));
      } catch {
        return; // offline: leer lassen / offline: stay empty
      }
      if (!el.isConnected) return;
      // Fremd-Filter wie in der Deckleiste: ausgeblendete Decks anderer Spieler stehen auch hier nicht (1.2.0)
      const fr = typeof DM.fremd === "function" ? DM.fremd() : { zeigen: true, ids: [] };
      const weg = modus === "arena" && !fr.zeigen ? new Set(fr.ids) : new Set();
      const alle = j && j._http < 400 && Array.isArray(j.paare) ? j.paare : [];
      const paare = alle.filter((p) => !weg.has(p.alt));
      const versteckt = alle.length - paare.length;
      if (versteckt)
        el.append(
          h(
            "p",
            { class: "hint ub-fremd" },
            l.fremd(versteckt) + " ",
            h("button", { type: "button", class: "lang", onclick: fr.umschalten }, l.zeigen),
          ),
        );
      if (!paare.length) {
        el.append(h("p", { class: "hint" }, l.leer));
        return;
      }
      const rows = paare.map((p) => ({
        alt: p.alt,
        format: p.format,
        stufe: Number.isInteger(p.stufe) ? p.stufe : null,
        strategie: p.strategie || "",
        thema: String(p.thema || "").replace(/-/g, " "),
        budget: !!p.budget,
        farben: typeof p.farben === "string" ? p.farben : "",
        neu: p.neu || p.alt,
        name: p.name || "",
        ok: p.ok !== false,
        frei: !p.kollision,
        fehler: p.ok === false ? meldung(p, l.ungueltig) : "",
        nurStrat: nurStrat(p.fehler),
        unsicher: Number(p.unsicher) || 0, // Farben aus unvollständigen Kartendaten: nie vorgewählt
        sel: p.ok !== false && !p.kollision && !!p.neu && p.neu !== p.alt && !p.unsicher,
        zaehl: 0,
        timer: 0,
      }));
      const wiederholt = () => {
        const z = {};
        rows.forEach((r) => {
          if (r.sel) z[r.neu.toLowerCase()] = (z[r.neu.toLowerCase()] || 0) + 1;
        });
        return z;
      };
      const gueltig = (r, z) => r.sel && r.ok && r.frei && r.neu !== r.alt && z[r.neu.toLowerCase()] === 1;
      const meineP = () => {
        const z = wiederholt();
        return rows.filter((r) => gueltig(r, z)).map((r) => ({ modus: modus, alt: r.alt, neu: r.neu }));
      };
      const sig = (p) => JSON.stringify(p);
      let trockenSig = null,
        beschaeftigt = false;
      const bTrocken = h("button", { type: "button", class: "lang", onclick: trocken }, l.trocken);
      const bUmb = h("button", { type: "button", class: "lang", onclick: umbenennen }, l.umb);
      const anzahl = h("span", { class: "hint" });
      const stratH = h("p", { class: "hint", hidden: true }, l.stratH);
      // einmal über der Tabelle statt je Zeile, aber nur wenn die Strategie der einzige Fehler ist
      const stratFehlt = (r) => !r.ok && r.nurStrat;
      const out = h("div", { class: "ub-o", "aria-live": "polite" });
      const msg = (...kids) => out.replaceChildren(...kids);

      function pruefe() {
        const p = meineP();
        anzahl.textContent = l.wahl(p.length);
        bTrocken.disabled = beschaeftigt || !p.length;
        bUmb.disabled = beschaeftigt || !p.length || trockenSig !== sig(p);
        stratH.hidden = !rows.some(stratFehlt);
        rows.forEach((r) => r.upd());
      }
      async function vorschau(r) {
        const mein = ++r.zaehl;
        let a;
        try {
          a = await DM.api.post("/api/deckname", {
            modus: modus,
            format: r.format,
            farben: r.farben,
            thema: r.thema,
            strategie: r.strategie,
            budget: r.budget,
            stufe: r.stufe || undefined,
            alt: r.alt,
          });
        } catch {
          if (mein === r.zaehl) {
            r.ok = false;
            r.nurStrat = false;
            r.fehler = l.netz;
            pruefe();
          }
          return;
        }
        if (mein !== r.zaehl) return;
        if (a._http >= 400) {
          r.ok = false;
          r.frei = false;
          r.nurStrat = false;
          r.fehler = meldung(a, l.ungueltig);
        } else {
          r.ok = !!a.ok;
          r.frei = !!a.frei;
          r.neu = a.id || r.alt;
          r.name = a.name || "";
          r.nurStrat = !a.ok && nurStrat(a.fehler);
          r.fehler = a.ok ? (a.frei ? "" : l.belegt) : meldung({ fehler: a.fehler }, l.ungueltig);
        }
        pruefe();
      }
      function aendere(r, feld, wert) {
        r[feld] = wert;
        r.sel = true;
        r.ok = false; // bis die Antwort da ist, nicht ausfuehrbar / not runnable until the answer arrives
        clearTimeout(r.timer);
        r.timer = setTimeout(() => vorschau(r), feld === "thema" ? 300 : 0);
        pruefe();
      }
      function chips(r, liste, feld, kopf) {
        const bs = liste.map((o) =>
          h(
            "button",
            {
              type: "button",
              title: o.titel || null,
              onclick: () => aendere(r, feld, o.wert),
              "data-wert": String(o.wert === null ? "" : o.wert),
            },
            o.label,
          ),
        );
        const seg = h("div", { class: "seg", role: "group", "aria-label": kopf }, bs);
        const upd = () =>
          bs.forEach((b, i) => b.setAttribute("aria-pressed", r[feld] === liste[i].wert ? "true" : "false"));
        return { seg: seg, upd: upd };
      }
      function zeile(r) {
        const bst = r.format === "Commander" ? "B" : "P";
        const st = chips(
          r,
          [{ wert: null, label: l.keine, titel: l.keineT }].concat(
            STUFEN[bst].map((t, i) => ({ wert: i + 1, label: bst + (i + 1), titel: DM.t(t) })),
          ),
          "stufe",
          l.stufe,
        );
        const sg = chips(
          r,
          STRATEGIEN.map((s) => ({ wert: s, label: s })),
          "strategie",
          l.strat,
        );
        const cb = h("input", {
          type: "checkbox",
          "aria-label": l.sel + " " + r.alt,
          onchange: (e) => {
            r.sel = e.target.checked;
            pruefe();
          },
        });
        const th = h("input", {
          type: "text",
          class: "fld",
          maxlength: 30,
          "aria-label": l.thema + " " + r.alt,
          value: r.thema,
          oninput: (e) => aendere(r, "thema", e.target.value),
        });
        const bd = h("input", {
          type: "checkbox",
          "aria-label": l.bud + " " + r.alt,
          onchange: (e) => aendere(r, "budget", e.target.checked),
        });
        bd.checked = r.budget;
        const idT = h("div", { class: "ub-m" });
        const nmT = h("div", { class: "hint" });
        const fT = h("div", { class: "hint ub-e" });
        const tr = h(
          "tr",
          { "data-alt": r.alt },
          h("td", null, cb),
          h("td", { class: "ub-m" }, r.alt),
          h("td", null, st.seg),
          h("td", null, sg.seg),
          h("td", null, th),
          h("td", null, bd),
          h("td", { class: "ub-n" }, idT, nmT, fT),
        );
        r.upd = function () {
          st.upd();
          sg.upd();
          const z = wiederholt(),
            dop = r.sel && z[r.neu.toLowerCase()] > 1,
            sf = stratFehlt(r),
            bad = !sf && !r.ok && r.fehler !== "" ? true : !r.frei || dop;
          cb.checked = r.sel;
          idT.textContent = r.neu === r.alt ? r.alt : r.alt + " → " + r.neu;
          nmT.textContent = r.name;
          fT.textContent = dop ? l.doppelt : sf ? "" : r.fehler || (r.unsicher ? l.unsicher(r.unsicher) : "");
          fT.classList.toggle("ub-e", bad);
          tr.classList.toggle("ub-bad", bad);
          tr.classList.toggle("ub-aus", !r.sel);
          tr.dataset.kollision = bad ? "1" : "0";
        };
        return tr;
      }
      const tb = h("tbody", null, rows.map(zeile));
      const kopf = h(
        "tr",
        null,
        [" ", l.alt, l.stufe, l.strat, l.thema, l.bud, l.neu].map((t) => h("th", { scope: "col" }, t)),
      );

      async function senden(trockenLauf, p) {
        let r;
        try {
          r = await DM.api.post("/api/decks/umbenennen", { paare: p, trocken: trockenLauf });
        } catch {
          return { _fehler: l.netz };
        }
        return r;
      }
      async function trocken() {
        const p = meineP();
        if (!p.length) return;
        beschaeftigt = true;
        trockenSig = null;
        msg(l.busy);
        pruefe();
        const r = await senden(true, p);
        beschaeftigt = false;
        const f = r._fehler || (r._http >= 400 || (r.fehler && r.fehler.length) ? meldung(r, l.ungueltig) : "");
        if (f) {
          msg(h("p", { class: "ub-bad" }, f));
        } else {
          trockenSig = sig(p);
          const sch = Array.isArray(r.schritte) ? r.schritte : [];
          msg(
            h("p", { class: "hint" }, l.steps(sch.length)),
            h(
              "ul",
              { class: "ub-m" },
              sch.map((s) =>
                h(
                  "li",
                  null,
                  s.art === "schluessel"
                    ? l.schl + ": " + (s.was || "") + " " + s.alt + " → " + s.neu
                    : (s.art === "ordner" ? l.ordner : l.datei) + ": " + s.von + " → " + s.nach,
                ),
              ),
            ),
          );
        }
        pruefe();
      }
      async function umbenennen() {
        const p = meineP();
        if (!p.length || trockenSig !== sig(p)) return;
        if (!window.confirm(l.frage(p.length))) return;
        beschaeftigt = true;
        msg(l.busy);
        pruefe();
        const r = await senden(false, p);
        beschaeftigt = false;
        trockenSig = null;
        if (r._fehler) {
          msg(h("p", { class: "ub-bad" }, l.fehler + r._fehler));
        } else if (r._http === 409) {
          msg(h("p", { class: "ub-bad" }, l.konflikt + meldung(r, "")));
        } else if (r._http >= 400 || (!r.ok && !Object.keys(r.umbenannt || {}).length)) {
          msg(h("p", { class: "ub-bad" }, l.fehler + meldung(r, l.ungueltig)));
        } else {
          const u = r.umbenannt || {},
            key = modus === "papier" ? "deckP" : "deck";
          try {
            const v = localStorage.getItem(key);
            if (v && u[v]) localStorage.setItem(key, u[v]);
          } catch {
            /* Speicher gesperrt: ignorieren / storage blocked: ignore */
          }
          msg(
            h("p", { class: "hint" }, l.fertig(Object.keys(u).length || p.length)),
            h("p", { class: "ub-m" }, l.sich + (r.sicherung || "")),
            r.ok ? null : h("p", { class: "ub-bad" }, l.seite), // umbenannt, nur die Seite ist noch alt
          );
          if (r.ok) setTimeout(() => location.reload(), 1500);
        }
        pruefe();
      }

      el.append(
        h("p", { class: "hint" }, l.hint),
        stratH,
        h("div", { class: "tblw" }, h("table", { class: "tbl ub-t" }, h("thead", null, kopf), tb)),
        h("div", { class: "ub-f" }, bTrocken, bUmb, anzahl, h("span", { class: "hint" }, l.stepsH)),
        out,
      );
      pruefe();
    },
  });
})();
