/* deckstand.js 1.0.0: Live-Uebersicht im Deck-Editor (Anzahl, Manakurve, Besitz, Farben, Ueberschreitungen).
   Live overview in the deck editor (count, mana curve, ownership, colours, over-limit cards).
   Nutzt nur window.DM und window.DMEditor (POST /api/editor/stand). Kartennamen nur per textContent.
   Enthaelt auch den Decklisten-Parser window.DMDeckliste (fuer kartenbrowser.js). Meldet den Stand per window.DMDeckstand.letzter() und Ereignis "dm:deckstand" (detail = Antwort) an das Template. */
(function () {
  "use strict";
  const E = window.DMEditor,
    DM = window.DM;
  if (!E || !DM) return;
  const h = DM.h;
  const S = {
    de: {
      karten: "Karten",
      side: "Sideboard",
      kurve: "Manakurve",
      bes: "Besitz",
      fehlt: "Fehlt",
      farben: "Farben",
      ueber: "Über dem Limit",
      unb: "Ohne Kartendaten",
      err: "Übersicht nicht verfügbar.",
      ohne: "ohne Land",
    },
    en: {
      karten: "Cards",
      side: "Sideboard",
      kurve: "Mana curve",
      bes: "Owned",
      fehlt: "Missing",
      farben: "Colours",
      ueber: "Over limit",
      unb: "No card data",
      err: "Overview unavailable.",
      ohne: "without lands",
    },
  };
  const s = () => S[DM.lang()] || S.en;
  const CSS = `
.ds-top{display:flex;gap:16px;align-items:baseline;height:32px;font:400 14px/32px var(--d);color:var(--text2);font-variant-numeric:tabular-nums}
.ds-top b{font:500 20px/32px var(--d);color:var(--text)}.ds-top b.bad{color:var(--R)}
.ds-top .e{flex:1;min-width:0;text-align:right;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.ds-k{height:20px;margin:8px 0 4px;font:400 12px/20px var(--d);color:var(--muted)}
#eSum .bars{gap:2px}#eSum .bars>li{font-size:12px;line-height:16px;grid-template-columns:32px minmax(0,1fr) 32px}
.ds-l{height:20px;font:400 14px/20px var(--d);color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}`;
  let offen = false,
    seq = 0,
    timer = 0,
    letzter = null,
    el = {};

  const bau = () => {
    const slot = E.slot("sum"),
      t = s();
    if (!slot) return;
    const li = [0, 1, 2, 3, 4, 5, 6, 7].map((i) => {
      const f = h("i"),
        v = h("span", { class: "v" }, "0");
      return {
        li: h("li", null, h("span", null, i === 7 ? "7+" : String(i)), h("span", { class: "bar" }, f), v),
        f,
        v,
      };
    });
    el = {
      anz: h("b", null, "0/60"),
      side: h("span", null),
      err: h("span", { class: "e", role: "status" }),
      bars: li,
      bes: h("div", { class: "ds-l" }),
      far: h("div", { class: "ds-l" }),
      ueber: h("div", { class: "ds-l" }),
      unb: h("div", { class: "ds-l" }),
    };
    slot.replaceChildren(
      h("div", { class: "ds-top" }, el.anz, el.side, el.err),
      h("div", { class: "ds-k" }, t.kurve + " (" + t.ohne + ")"),
      h("ul", { class: "bars" }, ...li.map((x) => x.li)),
      el.bes,
      el.far,
      el.ueber,
      el.unb,
    );
    if (letzter) zeige(letzter);
  };
  const zeige = (j) => {
    if (!el.anz) return;
    const t = s(),
      max = Math.max(1, ...j.kurve);
    el.anz.textContent = j.anzahl + "/" + j.ziel;
    el.anz.classList.toggle("bad", j.anzahl > j.ziel);
    el.side.textContent = t.side + " " + j.side;
    el.err.textContent = "";
    j.kurve.forEach((n, i) => {
      el.bars[i].f.style.setProperty("--w", String(Math.round((100 * n) / max)));
      el.bars[i].v.textContent = String(n);
    });
    el.bes.textContent =
      t.bes +
      " " +
      j.besitz +
      " · " +
      t.fehlt +
      " " +
      j.fehlt +
      (j.fehlt_eur != null ? " · " + DM.zahl(j.fehlt_eur) + " EUR" : "");
    el.far.textContent = t.farben + ": " + (j.farbname || "–") + (j.farben ? " (" + j.farben + ")" : "");
    const ue = Object.entries(j.zeilen || {})
      .filter(([, z]) => z.ueber)
      .map(([n, z]) => n + " " + z.n + "/" + z.max);
    el.ueber.textContent = ue.length ? t.ueber + ": " + ue.join(", ") : "";
    el.ueber.title = el.ueber.textContent;
    el.unb.textContent = j.unbekannt && j.unbekannt.length ? t.unb + ": " + j.unbekannt.join(", ") : "";
    el.unb.title = el.unb.textContent;
  };
  const laden = async () => {
    if (!offen) return;
    const n = ++seq;
    let j;
    try {
      j = await DM.api.post("/api/editor/stand", { modus: E.modus(), format: E.fmt(), text: E.text() });
    } catch {
      j = null;
    }
    if (n !== seq || !offen) return;
    if (!j || j.fehler || !Array.isArray(j.kurve)) {
      if (el.err) el.err.textContent = j && j.fehler ? DM.t(j.fehler) : s().err;
      return;
    }
    letzter = j;
    zeige(j);
    document.dispatchEvent(new CustomEvent("dm:deckstand", { detail: j }));
  };
  const plan = (sofort) => {
    clearTimeout(timer);
    timer = setTimeout(laden, sofort ? 0 : 250);
  };
  const stil = document.createElement("style");
  stil.textContent = CSS;
  document.head.append(stil);
  E.on("open", () => {
    offen = true;
    letzter = null;
    bau();
    plan(true);
  });
  E.on("close", () => {
    offen = false;
    clearTimeout(timer);
    seq++;
    letzter = null;
    el = {};
    const sl = E.slot("sum");
    if (sl) sl.replaceChildren();
  });
  E.on("text", () => plan(false));
  E.on("fmt", () => plan(true));
  DM.on("lang", () => offen && bau());
  window.DMDeckstand = Object.freeze({ letzter: () => letzter });

  // ---- Deckliste lesen/aendern (Abschnitte wie deckbau.parse_lines); kartenbrowser.js nutzt das ----
  // gleiche Regex wie deckbau.LINE (Zeile "N Name" mit optionalem Set/Nummer)
  const LINE = /^\s*(\d+)[xX]?\s+(.+?)(?:\s+\(([A-Za-z0-9]+)\)\s+(\S+))?(?:\s+\*[A-Z]+\*)?\s*$/;
  const scan = (text) => {
    const lines = String(text).split("\n"),
      ent = [],
      main = {},
      side = {};
    let sec = "main",
      seen = false,
      lastMain = -1,
      deckHdr = -1;
    lines.forEach((raw, i) => {
      const z = raw.trim();
      if (z.startsWith("#")) return;
      if (!z) {
        if (seen && sec === "main") sec = "side";
        return;
      }
      const kopf = z.toLowerCase().replace(/:+$/, "");
      if (["deck", "sideboard", "companion", "commander"].includes(kopf)) {
        sec = kopf === "deck" ? "main" : "side";
        if (kopf === "deck") deckHdr = i;
        return;
      }
      const m = LINE.exec(raw.replace(/\r$/, ""));
      if (!m) return;
      const n = Number(m[1]),
        key = m[2].toLowerCase(),
        d = sec === "main" ? main : side;
      d[key] = (d[key] || 0) + n;
      ent.push({ i, sec, n, key });
      if (sec === "main") {
        lastMain = i;
        seen = true;
      }
    });
    return { lines, ent, main, side, lastMain, deckHdr };
  };
  const zaehle = (text) => {
    const r = scan(text),
      sum = (o) => Object.values(o).reduce((a, b) => a + b, 0);
    return { main: sum(r.main), side: sum(r.side) };
  };
  const setN = (line, n) => line.replace(/^(\s*)\d+/, (_, a) => a + n);
  // liefert neuen Text oder null (nichts zu tun)
  const aendern = (text, name, d) => {
    const r = scan(text),
      key = name.toLowerCase(),
      es = r.ent.filter((e) => e.sec === "main" && e.key === key);
    if (d > 0) {
      if (es.length) r.lines[es[0].i] = setN(r.lines[es[0].i], es[0].n + 1);
      else if (!String(text).trim()) return "1 " + name;
      else r.lines.splice(r.lastMain >= 0 ? r.lastMain + 1 : r.deckHdr >= 0 ? r.deckHdr + 1 : 0, 0, "1 " + name);
    } else {
      const e = es[es.length - 1];
      if (!e) return null;
      if (e.n > 1) r.lines[e.i] = setN(r.lines[e.i], e.n - 1);
      else r.lines.splice(e.i, 1);
    }
    return r.lines.join("\n");
  };
  window.DMDeckliste = Object.freeze({ scan, zaehle, aendern });
})();
