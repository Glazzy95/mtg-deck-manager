/* kartenbrowser.js 1.0.0: Kartenbrowser im Deck-Editor (Filter, Seiten, Klick +1, Rechtsklick -1, Online-Suche bei Scryfall).
   Card browser in the deck editor (filters, pages, click +1, right-click -1, online search at Scryfall).
   Nutzt nur window.DM und window.DMEditor (GET /api/karten/suche). Kartennamen nur per textContent (DM.h). */
(function () {
  "use strict";
  const E = window.DMEditor,
    DM = window.DM;
  if (!E || !DM) return;
  const h = DM.h;
  const SUCHE = /^[\p{L}\p{N}_ ,.'/-]{0,40}$/u;
  const FARBEN = ["W", "U", "B", "R", "G", "C"];
  const RAR = ["common", "uncommon", "rare", "mythic"];
  const S = {
    de: {
      q: "Karte suchen",
      farben: "Farben",
      enth: "enthält",
      genau: "genau",
      typ: "Typ",
      alle: "Alle",
      mw: "Manawert",
      selt: "Seltenheit",
      bes: "Nur Besitz",
      sort: "Sortierung",
      name: "Name",
      prev: "Zurück",
      next: "Weiter",
      plus: "Eine Kopie mehr",
      minus: "Eine Kopie weniger",
      lade: "Lädt …",
      n: (g, s, p) => `${g} Karten · Seite ${s}/${p}`,
      leer: "Keine Karten gefunden.",
      err: "Suche fehlgeschlagen.",
      bad: "Suchtext ungültig (Buchstaben, Ziffern, Leerzeichen, , . ' / -).",
      unv: "Bestand unvollständig: nur lokal bekannte Karten.",
      onl: "Bei Scryfall suchen",
      onlL: "Sucht …",
      ohne: "nicht legal",
      bes2: (b, m) => `${b}/${m} im Besitz`,
      imDeck: "im Deck",
      max: (m, n) => `Höchstens ${m} Kopien: ${n}`,
      nicht: (n) => `Nicht im Hauptdeck: ${n}`,
      typen: ["Kreatur", "Spontanzauber", "Hexerei", "Artefakt", "Verzauberung", "Land", "Planeswalker", "Schlacht"],
      sel: ["Common", "Uncommon", "Rare", "Mythic"],
      fn: { W: "Weiß", U: "Blau", B: "Schwarz", R: "Rot", G: "Grün", C: "Farblos" },
    },
    en: {
      q: "Search cards",
      farben: "Colours",
      enth: "includes",
      genau: "exactly",
      typ: "Type",
      alle: "All",
      mw: "Mana value",
      selt: "Rarity",
      bes: "Owned only",
      sort: "Sort",
      name: "Name",
      prev: "Previous",
      next: "Next",
      plus: "One more copy",
      minus: "One copy less",
      lade: "Loading …",
      n: (g, s, p) => `${g} cards · page ${s}/${p}`,
      leer: "No cards found.",
      err: "Search failed.",
      bad: "Invalid search text (letters, digits, spaces, , . ' / -).",
      unv: "Collection incomplete: only locally known cards.",
      onl: "Search at Scryfall",
      onlL: "Searching …",
      ohne: "not legal",
      bes2: (b, m) => `${b}/${m} owned`,
      imDeck: "in deck",
      max: (m, n) => `Limit ${m} copies: ${n}`,
      nicht: (n) => `Not in main deck: ${n}`,
      typen: ["Creature", "Instant", "Sorcery", "Artifact", "Enchantment", "Land", "Planeswalker", "Battle"],
      sel: ["Common", "Uncommon", "Rare", "Mythic"],
      fn: { W: "White", U: "Blue", B: "Black", R: "Red", G: "Green", C: "Colourless" },
    },
  };
  const TYPEN = ["Creature", "Instant", "Sorcery", "Artifact", "Enchantment", "Land", "Planeswalker", "Battle"];
  const s = () => S[DM.lang()] || S.en;
  const CSS = `
.kb-bar{position:sticky;top:0;z-index:1;display:grid;gap:8px;padding:8px;background:var(--surface);border-bottom:1px solid var(--line)}
.kb-r{display:flex;gap:8px;flex-wrap:wrap;align-items:center;min-width:0}
.kb-bar .fld,.kb-bar select{font-size:14px;padding:6px 10px;min-width:0;border-radius:8px;background:var(--raised)}
.kb-bar .fld{flex:1 1 140px}.kb-bar select{flex:0 1 auto;width:auto}
.kb-bar label{display:flex;gap:6px;align-items:center;font-size:14px;color:var(--text2)}
.kb-c{width:32px;height:32px;padding:0;border:1px solid var(--line);border-radius:8px;background:none;color:var(--text2);font:500 13px/1 var(--d);cursor:pointer}
.kb-c[aria-pressed=true]{background:var(--accent-bg);border-color:var(--accent);color:var(--text)}
.kb-st{flex:1 1 120px;min-width:0;height:20px;font:400 13px/20px var(--d);color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
.kb-hint{height:20px;font-size:13px;line-height:20px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.kb-list{min-height:208px}.kb-list[aria-busy=true]{opacity:.5}
.kb-e{padding:16px 8px;font-size:14px;color:var(--text2)}
.kb-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;align-items:center;height:52px;padding:0 8px;border-bottom:1px solid var(--line)}
.kb-m{display:grid;gap:2px;min-width:0;padding:4px;border:0;border-radius:6px;background:none;color:var(--text);font:inherit;text-align:left;cursor:pointer}
.kb-m:hover{background:var(--raised)}
.kb-l1{display:flex;gap:8px;justify-content:space-between;min-width:0;font:500 14px/20px var(--d)}
.kb-l1 b{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.kb-l1 span{flex:none;color:var(--muted);font-weight:400}
.kb-l2{display:flex;gap:8px;align-items:center;min-width:0;font:400 12px/16px var(--d);color:var(--text2);white-space:nowrap;overflow:hidden;font-variant-numeric:tabular-nums}
.kb-l2 .x{color:var(--R)}
.kb-a{display:flex;gap:4px;align-items:center}
.kb-n{min-width:24px;text-align:center;font:500 14px/20px var(--d);font-variant-numeric:tabular-nums}
.kb-b{width:32px;height:32px;padding:0;border:1px solid var(--line);border-radius:8px;background:none;color:var(--text2);font:500 16px/1 var(--d);cursor:pointer}
.kb-b:hover,.kb-c:hover{background:var(--raised);color:var(--text)}`;
  const st = {
    q: "",
    farben: new Set(),
    fm: "enthalten",
    typ: "",
    mw: "",
    selten: "",
    besitz: false,
    sort: "name",
    seite: 1,
    online: false,
  };
  let offen = false,
    seq = 0,
    timer = 0,
    R = null,
    busy = false,
    bad = false,
    fehler = "";
  let el = {},
    rows = [];

  // Deckliste lesen/aendern: window.DMDeckliste liegt in deckstand.js (wird spaeter geladen, daher erst beim Aufruf nachschlagen)
  const scan = (text) => window.DMDeckliste.scan(text);
  const aendern = (text, name, d) => window.DMDeckliste.aendern(text, name, d);
  const aend = (k, d) => {
    const t = s(),
      r = scan(E.text()),
      key = k.name.toLowerCase(),
      tot = (r.main[key] || 0) + (r.side[key] || 0);
    if (d > 0) {
      const mx = k.max === "x" ? Infinity : Number(k.max) || 4;
      if (tot >= mx) return E.hinweis(t.max(mx, k.name));
    }
    const neu = aendern(E.text(), k.name, d);
    if (neu == null) return E.hinweis(t.nicht(k.name));
    E.hinweis("");
    E.setText(neu);
  };

  // ---- Oberflaeche ----
  const markieren = () => {
    const r = scan(E.text());
    rows.forEach(([k, n]) => (n.textContent = r.main[k.name.toLowerCase()] || 0 || ""));
  };
  const status = () => {
    if (!el.st) return;
    const t = s(),
      pages = R ? Math.max(1, Math.ceil(R.gesamt / 60)) : 1;
    const msg = bad
      ? t.bad
      : busy
        ? t.lade
        : fehler || (R ? t.n(R.gesamt, R.seite, pages) + (R.meldung ? " · " + DM.t(R.meldung) : "") : "");
    el.st.textContent = msg;
    el.st.title = msg;
    el.prev.disabled = busy || !R || R.seite <= 1;
    el.next.disabled = busy || !R || R.seite >= pages;
    const unv = E.modus() === "papier" && E.fmt() !== "Standard";
    el.onl.hidden = !unv;
    el.onl.disabled = busy;
    el.hint.textContent = unv ? t.unv : "";
  };
  const zeichne = () => {
    const t = s(),
      papier = E.modus() === "papier";
    rows = [];
    el.list.setAttribute("aria-busy", busy ? "true" : "false");
    if (!R || !R.karten.length) {
      el.list.replaceChildren(h("div", { class: "kb-e" }, R && !busy ? t.leer : ""));
      return;
    }
    el.list.replaceChildren(
      ...R.karten.map((k) => {
        const n = h("span", { class: "kb-n" }),
          mx = k.max === "x" ? "∞" : k.max;
        rows.push([k, n]);
        const kost = String(k.kosten || "")
          .replace(/\}\{/g, " ")
          .replace(/[{}]/g, "");
        const l2 = [
          RAR.includes(k.selten) ? DM.rar(k.selten) : null,
          h("span", null, k.typ || ""),
          h("span", null, t.bes2(k.besitz || 0, mx)),
        ];
        if (papier && k.eur != null) l2.push(h("span", null, DM.zahl(k.eur) + " EUR"));
        if (k.legal === false) l2.push(h("span", { class: "x" }, t.ohne));
        const row = h(
          "div",
          { class: "kb-row", "data-karte": k.name },
          h(
            "button",
            { type: "button", class: "kb-m", onclick: () => aend(k, 1) },
            h("span", { class: "kb-l1" }, h("b", null, k.name), h("span", null, kost)),
            h("span", { class: "kb-l2" }, ...l2),
          ),
          h(
            "span",
            { class: "kb-a" },
            h(
              "button",
              {
                type: "button",
                class: "kb-b",
                "data-aktion": "minus",
                "aria-label": t.minus,
                onclick: () => aend(k, -1),
              },
              "−",
            ),
            n,
            h(
              "button",
              { type: "button", class: "kb-b", "data-aktion": "plus", "aria-label": t.plus, onclick: () => aend(k, 1) },
              "+",
            ),
          ),
        );
        row.addEventListener("contextmenu", (e) => {
          e.preventDefault();
          aend(k, -1);
        });
        return row;
      }),
    );
    markieren();
  };
  const suchen = async (online) => {
    clearTimeout(timer);
    if (!offen) return;
    if (!SUCHE.test(st.q)) {
      bad = true;
      return status();
    }
    bad = false;
    const n = ++seq,
      p = new URLSearchParams({
        modus: E.modus(),
        fmt: E.fmt(),
        q: st.q,
        farben: FARBEN.filter((c) => st.farben.has(c)).join(""),
        fm: st.fm,
        typ: st.typ,
        mw: st.mw,
        selten: st.selten,
        besitz: st.besitz ? "1" : "0",
        sort: st.sort,
        seite: String(st.seite),
      });
    if (online) p.set("online", "1");
    st.online = !!online;
    busy = true;
    fehler = "";
    zeichne();
    status();
    let j;
    try {
      j = await DM.api.get("/api/karten/suche?" + p);
    } catch {
      j = null;
    }
    if (n !== seq || !offen) return;
    busy = false;
    if (!j || j.fehler || !Array.isArray(j.karten)) {
      fehler = j && j.fehler ? DM.t(j.fehler) : s().err;
      R = null;
    } else R = j;
    zeichne();
    status();
  };
  const plan = (sofort) => {
    st.seite = 1;
    clearTimeout(timer);
    timer = setTimeout(() => suchen(false), sofort ? 0 : 300);
  };
  const sel = (opts, wert, fn, label) =>
    h(
      "select",
      { "aria-label": label, onchange: (e) => fn(e.target.value) },
      ...opts.map(([v, tx]) => h("option", { value: v, selected: v === wert }, tx)),
    );
  const bau = () => {
    const t = s(),
      slot = E.slot("browse");
    if (!slot) return;
    const q = h("input", {
      class: "fld",
      type: "search",
      maxlength: "40",
      autocomplete: "off",
      placeholder: t.q,
      "aria-label": t.q,
      value: st.q,
    });
    q.addEventListener("input", () => {
      st.q = q.value;
      plan();
    });
    const farben = FARBEN.map((c) =>
      h(
        "button",
        {
          type: "button",
          class: "kb-c",
          "aria-pressed": st.farben.has(c) ? "true" : "false",
          "aria-label": t.fn[c],
          title: t.fn[c],
          "data-farbe": c,
          onclick: (e) => {
            st.farben.has(c) ? st.farben.delete(c) : st.farben.add(c);
            e.currentTarget.setAttribute("aria-pressed", st.farben.has(c) ? "true" : "false");
            plan();
          },
        },
        c,
      ),
    );
    const ch = h("input", {
      type: "checkbox",
      checked: st.besitz,
      onchange: (e) => ((st.besitz = e.target.checked), plan()),
    });
    el = {
      st: h("span", { class: "kb-st", role: "status" }),
      prev: h(
        "button",
        {
          type: "button",
          class: "lang",
          "data-aktion": "zurueck",
          onclick: () => ((st.seite = Math.max(1, st.seite - 1)), suchen(st.online)),
        },
        "‹ " + t.prev,
      ),
      next: h(
        "button",
        { type: "button", class: "lang", "data-aktion": "weiter", onclick: () => ((st.seite += 1), suchen(st.online)) },
        t.next + " ›",
      ),
      onl: h(
        "button",
        {
          type: "button",
          class: "lang",
          "data-aktion": "online",
          hidden: true,
          onclick: () => ((st.seite = 1), suchen(true)),
        },
        t.onl,
      ),
      hint: h("div", { class: "kb-hint" }),
      list: h("div", { class: "kb-list" }),
    };
    slot.replaceChildren(
      h(
        "div",
        { class: "kb-bar" },
        h(
          "div",
          { class: "kb-r" },
          q,
          sel(
            [
              ["name", t.name],
              ["mw", t.mw],
            ],
            st.sort,
            (v) => ((st.sort = v), plan()),
            t.sort,
          ),
        ),
        h(
          "div",
          { class: "kb-r" },
          ...farben,
          sel(
            [
              ["enthalten", t.enth],
              ["genau", t.genau],
            ],
            st.fm,
            (v) => ((st.fm = v), plan()),
            t.farben,
          ),
        ),
        h(
          "div",
          { class: "kb-r" },
          sel(
            [["", t.typ + ": " + t.alle], ...TYPEN.map((v, i) => [v, t.typen[i]])],
            st.typ,
            (v) => ((st.typ = v), plan()),
            t.typ,
          ),
          sel(
            [["", t.mw + ": " + t.alle], ...[0, 1, 2, 3, 4, 5, 6].map((v) => [String(v), String(v)]), ["7", "7+"]],
            st.mw,
            (v) => ((st.mw = v), plan()),
            t.mw,
          ),
          sel(
            [["", t.selt + ": " + t.alle], ...RAR.map((v, i) => [v, t.sel[i]])],
            st.selten,
            (v) => ((st.selten = v), plan()),
            t.selt,
          ),
          h("label", null, ch, t.bes),
        ),
        h("div", { class: "kb-r" }, el.prev, el.next, el.st, el.onl),
        el.hint,
      ),
      el.list,
    );
    zeichne();
    status();
  };
  const stil = document.createElement("style");
  stil.textContent = CSS;
  document.head.append(stil);
  const leeren = () => {
    clearTimeout(timer);
    seq++;
    R = null;
    busy = false;
    bad = false;
    fehler = "";
    rows = [];
    el = {};
    const sl = E.slot("browse");
    if (sl) sl.replaceChildren();
  };
  E.on("open", () => {
    offen = true;
    Object.assign(st, {
      q: "",
      fm: "enthalten",
      typ: "",
      mw: "",
      selten: "",
      besitz: false,
      sort: "name",
      seite: 1,
      online: false,
    });
    st.farben.clear();
    leeren();
    bau();
    suchen(false);
  });
  E.on("close", () => {
    offen = false;
    leeren();
  });
  E.on("fmt", () => {
    if (!offen) return;
    st.online = false;
    plan(true);
  });
  E.on("text", markieren);
  DM.on("lang", () => {
    if (!offen) return;
    bau();
  });
})();
