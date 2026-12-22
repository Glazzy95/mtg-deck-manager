/* Statistik und Starthand / Statistics and opening hand v1.0.0
   DE: Manakurve, Farbband, Länder-Wahrscheinlichkeit (Zahlen aus statistik.py) und Starthand-Test mit London-Mulligan.
   EN: mana curve, colour band, land odds (numbers from statistik.py) and an opening-hand test with London mulligan. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const h = DM.h;
  const TX = {
    de: {
      kurve: "Manakurve",
      laender: "Länder",
      p3: "3 Länder bis Zug 3",
      play: "Anziehen",
      draw: "Ziehen",
      p27: "Mindestens 2 Länder in der Starthand",
      hand: "Starthand-Test",
      neu: "Neue Hand",
      mull: "Mulligan",
      zieh: "Karte ziehen",
      mc: "Mulligans",
      bot: function (n) {
        return n === 1
          ? "Wähle 1 Karte, die unten ins Deck geht."
          : "Wähle " + n + " Karten, die unten ins Deck gehen.";
      },
      lib: "Im Deck",
      land: "Länder in der Hand",
      mana: "Mana",
      kmd: "Kommandeur in der Kommandozone",
      deckn: "Bibliothek",
      sim: "1000 Hände simulieren",
      key: "Schlüsselkarte bis Zug",
      keinKey: "Keine Schlüsselkarte",
      keep: "Keep ohne Mulligan",
      mullAvg: "Ø Mulligans",
      screw: "Land-Screw (unter 3 Länder bis Zug 4)",
      flood: "Flood (über 5 Länder bis Zug 4)",
      regel: "Regel: 2 bis 5 Länder in den 7 Karten = behalten, sonst Mulligan (London), mit 5 Karten immer behalten. Nicht für Commander.",
      simErr: "Simulation nicht möglich.",
    },
    en: {
      kurve: "Mana curve",
      laender: "Lands",
      p3: "3 lands by turn 3",
      play: "On the play",
      draw: "On the draw",
      p27: "At least 2 lands in the opening hand",
      hand: "Opening-hand test",
      neu: "New hand",
      mull: "Mulligan",
      zieh: "Draw a card",
      mc: "Mulligans",
      bot: function (n) {
        return n === 1 ? "Pick 1 card to put on the bottom." : "Pick " + n + " cards to put on the bottom.";
      },
      lib: "In library",
      land: "Lands in hand",
      mana: "Mana",
      kmd: "Commander in the command zone",
      deckn: "Library",
      sim: "Simulate 1000 hands",
      key: "Key card by turn",
      keinKey: "No key card",
      keep: "Keep without mulligan",
      mullAvg: "Avg mulligans",
      screw: "Land screw (under 3 lands by turn 4)",
      flood: "Flood (over 5 lands by turn 4)",
      regel: "Rule: 2 to 5 lands in the 7 cards = keep, else mulligan (London), always keep at 5 cards. Not for Commander.",
      simErr: "Simulation not possible.",
    },
  };
  const FARBEN = ["W", "U", "B", "R", "G"];
  const pct = function (p) {
    return Math.round(p * 100) + " %";
  };

  document.head.append(
    h(
      "style",
      null,
      ".st-band{display:flex;height:8px;border-radius:2px;overflow:hidden;background:var(--raised);margin:12px 0}" +
        ".st-band>i{display:block;min-width:2px}" +
        ".st-band>.c-W{background:var(--W)}.st-band>.c-U{background:var(--U)}.st-band>.c-B{background:var(--B)}" +
        ".st-band>.c-R{background:var(--R)}.st-band>.c-G{background:var(--G)}" +
        ".st-hand{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;margin:12px 0;padding:0;list-style:none}" +
        ".st-hand button{display:flex;gap:8px;align-items:center;width:100%;min-height:40px;padding:6px 10px;text-align:left;" +
        "border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text);font:500 14px/20px var(--d);cursor:default}" +
        ".st-hand button.st-pick{cursor:pointer;border-color:var(--accent)}" +
        ".st-hand button span:last-child{min-width:0;overflow:hidden;text-overflow:ellipsis}" +
        ".st-nums{display:flex;flex-wrap:wrap;gap:4px 24px;margin:0;font:400 14px/20px var(--d);font-variant-numeric:tabular-nums}" +
        ".st-nums b{font-weight:500;color:var(--text)}",
    ),
  );

  // Fisher-Yates mit crypto.getRandomValues (Rejection Sampling, kein Modulo-Bias)
  function zufall(n) {
    const buf = new Uint32Array(1),
      grenze = Math.floor(4294967296 / n) * n;
    do crypto.getRandomValues(buf);
    while (buf[0] >= grenze);
    return buf[0] % n;
  }
  function mischen(a) {
    for (let i = a.length - 1; i > 0; i--) {
      const j = zufall(i + 1),
        t = a[i];
      a[i] = a[j];
      a[j] = t;
    }
    return a;
  }

  function kurve(d, s, l) {
    const max = Math.max(1, Math.max.apply(null, s.kurve)),
      pips = FARBEN.map(function (f) {
        return [f, s.pips[f] || 0];
      }).filter(function (x) {
        return x[1] > 0;
      });
    return h(
      "div",
      null,
      h("h2", null, l.kurve),
      h(
        "ul",
        { class: "bars", "aria-label": l.kurve },
        s.kurve.map(function (n, i) {
          return h(
            "li",
            null,
            h("span", null, l.mana + " " + i + (i === 6 ? "+" : "")),
            h("span", { class: "bar" }, h("i", { style: "--w:" + Math.round((100 * n) / max) })),
            h("span", { class: "v" }, n),
          );
        }),
      ),
      pips.length
        ? h(
            "div",
            { class: "st-band", role: "img", "aria-label": pips.map((x) => x[0] + " " + x[1]).join(", ") },
            pips.map(function (x) {
              return h("i", { class: "c-" + x[0], style: "flex:" + x[1] });
            }),
          )
        : null,
      h(
        "p",
        { class: "st-nums" },
        h("span", null, l.laender + " ", h("b", null, s.laender)),
        pips.map(function (x) {
          return h("span", null, x[0] + " ", h("b", null, x[1]));
        }),
      ),
      h(
        "p",
        { class: "st-nums" },
        h(
          "span",
          null,
          l.p3 + ": ",
          h("b", null, pct(s.p3.play)),
          " (" + l.play + ") / ",
          h("b", null, pct(s.p3.draw)),
          " (" + l.draw + ")",
        ),
      ),
      h("p", { class: "st-nums" }, h("span", null, l.p27 + ": ", h("b", null, pct(s.p2_7)))),
    );
  }

  // Commander: Karten nach nmain sind die Kommandozone, nie in Bibliothek oder Starthand
  function kommandeur(d, l) {
    const n = d.cards.slice(d.nmain).map((c) => c[1]);
    return h(
      "p",
      { class: "hint" },
      l.kmd + (n.length ? ": " + n.join(", ") : "") + " · " + l.deckn + " " + karten(d).length,
    );
  }
  function karten(d) {
    return d.cards.slice(0, d.nmain).reduce((a, c) => a.concat(new Array(c[0]).fill(c[1])), []);
  }

  function starthand(d, l) {
    const rar = {};
    (d.miss || []).forEach(function (m) {
      rar[m[0]] = m[1];
    });
    const pool = [];
    d.cards.slice(0, d.nmain).forEach(function (c) {
      const land = /Land/.test((c[2] && c[2].typ) || "");
      for (let i = 0; i < c[0]; i++) pool.push({ name: c[1], land: land, r: land ? "land" : c[3] || rar[c[1]] });
    });
    if (pool.length < 7) return null;
    let lib, hand, mull, pending;
    const box = h("div");
    const neu = function (m) {
      lib = mischen(pool.slice());
      hand = lib.splice(0, 7);
      mull = m;
      pending = Math.min(m, 7);
      zeichne();
    };
    const knopf = function (text, fn, aus) {
      return h("button", { type: "button", class: "lang", disabled: aus || null, onclick: fn }, text);
    };
    function zeichne() {
      const lands = hand.filter((c) => c.land).length;
      box.replaceChildren.apply(
        box,
        [
          h(
            "ul",
            { class: "st-hand", "aria-label": l.hand },
            hand.map(function (c, i) {
              const pick = pending > 0;
              return h(
                "li",
                null,
                h(
                  "button",
                  {
                    type: "button",
                    class: pick ? "st-pick" : null,
                    disabled: pick ? null : true,
                    onclick: function () {
                      lib.push(hand.splice(i, 1)[0]);
                      pending--;
                      zeichne();
                    },
                  },
                  DM.gem(c.r || "x"),
                  h("span", null, c.name),
                ),
              );
            }),
          ),
          pending > 0 ? h("p", { class: "hint", role: "status" }, l.bot(pending)) : null,
          h(
            "p",
            { class: "st-nums" },
            h("span", null, l.land + " ", h("b", null, lands)),
            h("span", null, l.mc + " ", h("b", null, mull)),
            h("span", null, l.lib + " ", h("b", null, lib.length)),
          ),
          h(
            "div",
            { class: "tools" },
            knopf(l.neu, () => neu(0)),
            knopf(l.mull, () => neu(mull + 1), mull >= 6),
            knopf(
              l.zieh,
              function () {
                if (lib.length) hand.push(lib.shift());
                zeichne();
              },
              pending > 0 || !lib.length,
            ),
          ),
        ].filter(Boolean),
      );
    }
    neu(0);
    return h(
      "div",
      { class: "st-hw" },
      h("h2", null, l.hand),
      d.cmd ? kommandeur(d, l) : null,
      box,
      d.cmd ? null : serie(pool, l),
    );
  }

  // 1000 Hände simulieren (nicht für Commander, dort 100 Karten und anderer Mulligan) / simulate 1000 hands (not for Commander)
  function serie(pool, l) {
    const lands = pool.filter((c) => c.land).length,
      namen = [...new Set(pool.filter((c) => !c.land).map((c) => c.name))],
      wahl = h("select", { "aria-label": l.key }, h("option", { value: "" }, l.keinKey), namen.map((n) => h("option", { value: n }, n))),
      out = h("div", { role: "status" });
    const lauf = async function () {
      const k = wahl.value ? pool.filter((c) => c.name === wahl.value).length : 0;
      let j;
      try {
        j = await DM.api.get("/api/starthand-sim?karten=" + pool.length + "&laender=" + lands + "&schluessel=" + k + "&haende=1000");
      } catch {
        j = null;
      }
      if (!j || j.fehler || !j.screw) {
        out.replaceChildren(h("p", { class: "hint" }, j && j.fehler ? DM.t(j.fehler) : l.simErr));
        return;
      }
      const zeile = (t, a) =>
        h("p", { class: "st-nums" }, h("span", null, t + ": "), h("b", null, pct(a[0])), " (" + l.play + ") / ", h("b", null, pct(a[1])), " (" + l.draw + ")");
      // replaceChildren schreibt null als Text: leere Schluessel-Zeilen vorher herausfiltern
      out.replaceChildren(
        ...[
          h("p", { class: "st-nums" }, h("span", null, l.keep + " ", h("b", null, pct(j.keep))), h("span", null, l.mullAvg + " ", h("b", null, DM.zahl(j.mulligans)))),
          zeile(l.screw, j.screw),
          zeile(l.flood, j.flood),
          j.schluessel ? zeile(l.key + " 3", j.schluessel.zug3) : null,
          j.schluessel ? zeile(l.key + " 4", j.schluessel.zug4) : null,
          h("p", { class: "hint" }, l.regel),
        ].filter(Boolean),
      );
    };
    return h(
      "div",
      { style: "margin-top:16px" },
      h("div", { class: "tools" }, h("button", { type: "button", class: "lang", onclick: lauf }, l.sim), wahl),
      out,
    );
  }

  DM.deckSlot("statistik", {
    order: 40,
    render: function (d, el) {
      const s = d.stats,
        l = TX[DM.lang()];
      if (!s || !s.kurve) return;
      const hand = starthand(d, l);
      el.append(
        h(
          "div",
          { class: "card" },
          kurve(d, s, l),
          hand ? h("hr", { style: "border:0;border-top:1px solid var(--line);margin:20px 0" }) : null,
          hand,
        ),
      );
    },
  });
})();
