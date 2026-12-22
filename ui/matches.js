/* Matches / Spiele v1.1.0
   DE: Ergebnis-Karte mit Gegnerwahl, Siegquote je Gegner, Reiter "Matches" (Eingang aus dem Arena-Log, Quote je Archetyp), Sync-Eintrag.
   EN: result card with opponent choice, win rate by opponent, "Matches" tab (inbox from the Arena log, rate by archetype), sync item. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const h = DM.h;
  const TX = {
    de: {
      erg: "Ergebnisse",
      bil: "Bilanz",
      sieg: "Sieg",
      nied: "Niederlage",
      weg: "Letztes löschen",
      weg1: "Löschen",
      aend: "Ändern",
      speich: "Speichern",
      abbr: "Abbrechen",
      liste: "Einträge ändern oder löschen",
      verschoben: "Der Eintrag hat sich verschoben oder ist nicht änderbar. Liste neu geladen.",
      offline: "Server nicht erreichbar, nichts gespeichert.",
      gel: { de: "Gelöscht", en: "Deleted" },
      verwo: { de: "Verworfen", en: "Discarded" },
      nurLog: "Automatisch erkannte Matches lassen sich hier nicht löschen.",
      keine: "Noch keine Ergebnisse. Trag nach jedem Match ein, ob du gewonnen hast.",
      geg: "Gegner",
      gegAus: "Gegner unbekannt",
      quote: "Siegquote je Gegner",
      eingang: "Eingang aus Arena",
      eingangLeer: "Keine offenen Matches.",
      hinweis:
        "Arena überschreibt die Logdatei bei jedem Start. Hol neue Matches vor dem nächsten Start der Arena, sonst gehen sie verloren.",
      holen: "Matches aus Arena holen",
      holenHint: "Liest Spiele aus der Arena-Logdatei",
      deck: "Deck",
      deckWahl: "Deck wählen",
      zu: "Zuordnen",
      verw: "Verwerfen",
      karten: "Gesehene Gegnerkarten",
      ahn: "Ähnlichkeit",
      alle: "Quote je Archetyp, alle Decks",
      alleLeer: "Noch keine Spiele mit Archetyp.",
      unbek: "Unbekannt",
      fehl: "Fehler beim Einlesen.",
      ladeFehler: "Matches konnten nicht geladen werden.",
      neu: "neu",
      zug: "zugeordnet",
      off: "offen",
      fn: { S: "Sieg", N: "Niederlage" },
    },
    en: {
      erg: "Results",
      bil: "Record",
      sieg: "Win",
      nied: "Loss",
      weg: "Remove last",
      weg1: "Delete",
      aend: "Edit",
      speich: "Save",
      abbr: "Cancel",
      liste: "Edit or delete entries",
      verschoben: "The entry moved or cannot be changed. List reloaded.",
      offline: "Server not reachable, nothing saved.",
      gel: { de: "Gelöscht", en: "Deleted" },
      verwo: { de: "Verworfen", en: "Discarded" },
      nurLog: "Matches read from the log cannot be deleted here.",
      keine: "No results yet. After each match, enter whether you won.",
      geg: "Opponent",
      gegAus: "Opponent unknown",
      quote: "Win rate by opponent",
      eingang: "Inbox from Arena",
      eingangLeer: "No open matches.",
      hinweis:
        "Arena overwrites the log file on every start. Get new matches before you start Arena again, or they are lost.",
      holen: "Get matches from Arena",
      holenHint: "Reads games from the Arena log file",
      deck: "Deck",
      deckWahl: "Choose deck",
      zu: "Assign",
      verw: "Discard",
      karten: "Opponent cards seen",
      ahn: "Similarity",
      alle: "Win rate by archetype, all decks",
      alleLeer: "No games with an archetype yet.",
      unbek: "Unknown",
      fehl: "Import failed.",
      ladeFehler: "Could not load matches.",
      neu: "new",
      zug: "assigned",
      off: "open",
      fn: { S: "Win", N: "Loss" },
    },
  };

  document.head.append(
    h(
      "style",
      null,
      "#v-matches .mt-row{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;padding:10px 0;border-top:1px solid var(--line,rgba(128,128,128,.25))}" +
        "#v-matches .mt-row:first-of-type{border-top:0}#v-matches .mt-info{flex:1 1 220px;min-width:0;font-variant-numeric:tabular-nums}" +
        "#v-matches .mt-info small{display:block;overflow-wrap:anywhere}#v-matches select{max-width:100%}" +
        ".mt-geg{display:inline-flex;gap:6px;align-items:center;font-size:.9em}.mt-geg select{max-width:200px}" +
        ".mt-q .bars{margin:0}",
    ),
  );

  const G = window.DMGegner;
  if (!G) return;
  const { archetypen, namen, gegnerSelect, quoteListe } = G;
  let lastG = "";
  // Bilanz je Deck frisch holen (nach Zuordnen/Einlesen aendert sich /api/ergebnisse)
  const bilanzen = async function () {
    try {
      const e = await DM.api.get("/api/ergebnisse");
      DM.deckListe("arena").forEach(function (d) {
        d.bilanz = e[d.id] || [];
      });
      DM.refresh();
    } catch {
      /* offline: alte Bilanz bleibt */
    }
  };
  let zaehl = 0; // nur der letzte Render zeichnet
  let nurLogFuer = null; // Deck, bei dem "Letztes löschen" nur Log-Einträge traf (Hinweis überlebt das Neuzeichnen)
  const U = function () {
    return window.DMUndo; // fehlt es, wird wie früher sofort gesendet
  };
  const vorher = function () {
    return U() ? U().flush() : Promise.resolve();
  };

  function bilanz(b) {
    const s = b.filter(function (x) {
      return x[1] === "S";
    }).length;
    return b.length ? s + "–" + (b.length - s) + " (" + Math.round((100 * s) / b.length) + " %)" : "–";
  }

  let listeOffen = false; // Eintragsliste bleibt beim Neuzeichnen offen
  function offen(det, ...kinder) {
    det.open = listeOffen;
    det.addEventListener("toggle", function () {
      listeOffen = det.open;
    });
    det.append(...kinder);
    return det;
  }

  function ergebnisKarte(d, el) {
    if (!DM.APP) return; // ohne Programm kein Eintragen
    const l = TX[DM.lang()],
      b = d.bilanz || [];
    const sel = h("span", { class: "mt-geg" }, h("span", { class: "hint" }, l.geg));
    archetypen().then(function (arch) {
      if (!sel.isConnected) return;
      sel.append(
        gegnerSelect(arch, lastG, l, function (e) {
          lastG = e.target.value;
        }),
      );
    });
    const hinw = h("p", { class: "hint", role: "status" }, nurLogFuer === d.id ? l.nurLog : "");
    const weg = function () {
      const alt = d.bilanz || [];
      const i = alt.findLastIndex((x) => !(x[2] && x[2].q === "log")); // wie der Server: nur Handeinträge
      if (i < 0) {
        nurLogFuer = d.id;
        return DM.refresh();
      }
      d.bilanz = alt.filter((_, k) => k !== i);
      DM.refresh();
      U().spaeter(
        l.gel,
        async function (ka) {
          const j = await U().post("/api/match", { deck: d.id, erg: "weg" }, ka);
          if (j.ok && j.geloescht !== false) d.bilanz = j.bilanz;
          else {
            d.bilanz = alt;
            if (j.ok) nurLogFuer = d.id;
          }
          if (!ka) DM.refresh();
        },
        function () {
          d.bilanz = alt;
          DM.refresh();
        },
      );
    };
    const knopf = function (erg, text) {
      return h(
        "button",
        {
          type: "button",
          class: "lang",
          "data-erg": erg,
          onclick: async function (ev) {
            nurLogFuer = null;
            if (erg === "weg" && U()) return weg();
            const gruppe = ev.currentTarget.parentNode.querySelectorAll("button");
            gruppe.forEach(function (b) {
              b.disabled = true;
            });
            try {
              await vorher();
              const body = { deck: d.id, erg: erg };
              if (erg !== "weg") body.gegner = lastG || null;
              const j = await DM.api.post("/api/match", body);
              if (j.ok && erg === "weg" && j.geloescht === false) hinw.textContent = l.nurLog;
              else if (j.ok) {
                d.bilanz = j.bilanz;
                DM.refresh();
              }
            } catch {
              /* offline: nichts tun */
            }
            gruppe.forEach(function (b) {
              b.disabled = false;
            });
          },
        },
        text,
      );
    };
    // Einzelne Einträge ändern/löschen; Schlüssel = Index + Datum, damit ein verschobener Index kein falsches Match trifft
    const gescheitert = async function () {
      hinw.textContent = l.verschoben;
      await bilanzen();
    };
    const zeile = function (x, idx) {
      const hand = !(x[2] && x[2].q === "log");
      const r = h("li", { class: "mt-eintrag" }, h("span", null, x[0] + " · " + l.fn[x[1]] + (hand ? "" : " (log)")));
      if (!hand || !U()) return r;
      const edit = function () {
        const es = h("select", { "aria-label": l.erg }, h("option", { value: "S" }, l.sieg), h("option", { value: "N" }, l.nied));
        es.value = x[1];
        const ds = h("select", { "aria-label": l.deck });
        DM.deckNamen("arena").forEach(function (o) {
          ds.append(h("option", { value: o.id }, o.name || o.id));
        });
        ds.value = d.id;
        r.replaceChildren(
          es,
          ds,
          h(
            "button",
            {
              type: "button",
              class: "lang",
              "data-aktion": "speichern",
              onclick: async function (ev) {
                const b = ev.currentTarget;
                b.disabled = true;
                try {
                  await vorher();
                  const j = await DM.api.post("/api/match", {
                    deck: d.id,
                    erg: "aendern",
                    idx: idx,
                    datum: x[0],
                    alt: x[1],
                    neu: es.value,
                    ziel: ds.value,
                  });
                  if (!j.ok) return await gescheitert();
                  await bilanzen();
                } catch {
                  b.disabled = false;
                  hinw.textContent = l.offline;
                }
              },
            },
            l.speich,
          ),
          h("button", { type: "button", class: "lang", onclick: DM.refresh }, l.abbr),
        );
      };
      const loesch = function () {
        const alt = d.bilanz || [];
        d.bilanz = alt.filter(function (_, k) {
          return k !== idx;
        });
        DM.refresh();
        U().spaeter(
          l.gel,
          async function (ka) {
            const j = await U().post("/api/match", { deck: d.id, erg: "weg", idx: idx, datum: x[0], alt: x[1] }, ka);
            if (j.ok) d.bilanz = j.bilanz;
            else {
              d.bilanz = alt;
              await gescheitert();
            }
            if (!ka) DM.refresh();
          },
          function () {
            d.bilanz = alt;
            DM.refresh();
          },
        );
      };
      const bez = x[0] + " · " + l.fn[x[1]];
      r.append(
        h(
          "button",
          { type: "button", class: "lang", "data-aktion": "aendern", onclick: edit, "aria-label": l.aend + ": " + bez },
          l.aend,
        ),
        h(
          "button",
          { type: "button", class: "lang", "data-aktion": "loeschen", onclick: loesch, "aria-label": l.weg1 + ": " + bez },
          l.weg1,
        ),
      );
      return r;
    };
    el.append(
      h(
        "div",
        { class: "card" },
        h("h2", null, l.erg),
        b.length
          ? [
              h("p", null, l.bil + " " + bilanz(b)),
              h(
                "p",
                { class: "erg", "aria-label": l.erg },
                b.slice(-30).map(function (x) {
                  return h("span", { class: x[1] }, x[1]);
                }),
              ),
            ]
          : h("p", { class: "hint" }, l.keine),
        h(
          "div",
          { class: "tools" },
          sel,
          knopf("S", l.sieg),
          knopf("N", l.nied),
          b.length ? knopf("weg", l.weg) : null,
        ),
        hinw,
        b.length
          ? offen(
              h("details", { class: "mt-liste" }),
              h("summary", null, l.liste),
              h(
                "ul",
                { class: "mt-eintraege" },
                b
                  .map(function (x, i) {
                    return [x, i];
                  })
                  .slice(-30)
                  .reverse()
                  .map(function (p) {
                    return zeile(p[0], p[1]);
                  }),
              ),
            )
          : null,
      ),
    );
  }

  function quoteSlot(d, el) {
    if (!DM.APP) return;
    const l = TX[DM.lang()];
    DM.api.get("/api/siegquote?deck=" + encodeURIComponent(d.id)).then(
      function (j) {
        if (!el.isConnected || !j.je_gegner || !j.je_gegner.length) return;
        el.append(
          h(
            "div",
            { class: "card mt-q" },
            h("h2", null, l.quote),
            quoteListe(
              j.je_gegner.map(function (g) {
                return { name: DM.t(g.name), s: g.s, n: g.n };
              }),
            ),
          ),
        );
      },
      function () {
        /* offline: Karte bleibt leer */
      },
    );
  }

  function offenZeile(o, arch, decks, l, neu) {
    const lang = DM.lang();
    const gs = gegnerSelect(arch, o.g_vorschlag, l, null);
    const ds = h("select", { "aria-label": l.deck }, h("option", { value: "" }, l.deckWahl));
    decks.forEach(function (id) {
      ds.append(h("option", { value: id }, id));
    });
    ds.value = o.deck_vorschlag || "";
    const senden = function (deck) {
      return async function (ev) {
        const zeile = ev.currentTarget.parentNode;
        if (deck() === null && U()) {
          const body = { m: o.m, deck: null, gegner: gs.value || null };
          zeile.style.display = "none";
          U().spaeter(
            l.verwo,
            async function (ka) {
              await U().post("/api/match/zuordnen", body, ka);
              if (!ka) {
                await bilanzen();
                neu();
              }
            },
            function () {
              zeile.style.display = "";
            },
          );
          return;
        }
        ev.currentTarget.parentNode.querySelectorAll("button").forEach(function (b) {
          b.disabled = true;
        });
        try {
          await vorher();
          await DM.api.post("/api/match/zuordnen", { m: o.m, deck: deck(), gegner: gs.value || null });
          await bilanzen();
        } catch {
          /* offline */
        }
        neu();
      };
    };
    const kart = (o.g_karten || []).slice(0, 8).join(", ") + ((o.g_karten || []).length > 8 ? " …" : "");
    return h(
      "div",
      { class: "mt-row", "data-m": o.m },
      h(
        "div",
        { class: "mt-info" },
        h("strong", null, o.datum + " · " + (TX[lang].fn[o.erg] || o.erg) + " " + (o.sp || "")),
        h(
          "small",
          { class: "hint" },
          [o.ev, l.ahn + " " + Math.round(100 * (o.aehnlich || 0)) + " %"].filter(Boolean).join(" · "),
        ),
        kart ? h("small", { class: "hint" }, l.karten + ": " + kart) : null,
      ),
      h("span", { class: "mt-geg" }, gs),
      h("span", { class: "mt-geg" }, ds),
      h(
        "button",
        {
          type: "button",
          class: "lang",
          "data-aktion": "zuordnen",
          onclick: function (ev) {
            if (ds.value) {
              senden(function () {
                return ds.value;
              })(ev);
            }
          },
        },
        l.zu,
      ),
      h(
        "button",
        {
          type: "button",
          class: "lang",
          "data-aktion": "verwerfen",
          onclick: senden(function () {
            return null;
          }),
        },
        l.verw,
      ),
    );
  }

  function archetypQuote(erg, nm, l) {
    const z = {};
    Object.keys(erg).forEach(function (did) {
      erg[did].forEach(function (x) {
        const g = (x[2] && x[2].g) || "?";
        const e = z[g] || (z[g] = { s: 0, n: 0 });
        e.n += 1;
        if (x[1] === "S") e.s += 1;
      });
    });
    return Object.keys(z)
      .map(function (g) {
        return { name: nm[g] || (g === "?" ? l.unbek : g), s: z[g].s, n: z[g].n };
      })
      .sort(function (a, b) {
        return b.n - a.n;
      });
  }

  let viewEl = null; // offener Matches-Reiter, damit "Matches aus Arena holen" ihn neu zeichnet
  function matchesView(el, fehl) {
    const l = TX[DM.lang()];
    const mein = ++zaehl;
    viewEl = el;
    el.replaceChildren();
    if (!DM.APP) {
      el.append(h("div", { class: "card" }, h("h2", null, "Matches"), h("p", { class: "hint" }, l.eingangLeer)));
      return;
    }
    const neu = function (f) {
      matchesView(el, f);
    };
    Promise.all([DM.api.get("/api/matches"), DM.api.get("/api/ergebnisse"), archetypen()]).then(
      function (r) {
        if (mein !== zaehl || !el.isConnected) return;
        const bad = r.find((x) => x && x._http >= 400);
        if (bad) {
          el.append(
            h("div", { class: "card" }, h("p", { class: "bad", role: "alert" }, DM.t(bad.fehler) || l.ladeFehler)),
          );
          return;
        }
        const off = (r[0] && r[0].offen) || [],
          erg = r[1] || {},
          arch = r[2] || [];
        const decks = Object.keys(erg);
        const cur = DM.deck && DM.deck();
        if (cur && decks.indexOf(cur.id) < 0) decks.push(cur.id);
        if (DM.decks) {
          DM.decks().forEach(function (x) {
            if (decks.indexOf(x) < 0) decks.push(x);
          });
        }
        off.forEach(function (o) {
          if (o.deck_vorschlag && decks.indexOf(o.deck_vorschlag) < 0) decks.push(o.deck_vorschlag);
        });
        decks.sort();
        const hol = h(
          "button",
          {
            type: "button",
            class: "lang",
            "data-aktion": "holen",
            onclick: async function () {
              hol.disabled = true;
              let f;
              try {
                await vorher();
                const j = await DM.api.post("/api/matches/einlesen", {});
                f = !j.ok;
                await bilanzen();
              } catch {
                f = true;
              }
              neu(f);
            },
          },
          l.holen,
        );
        const q = archetypQuote(erg, namen(arch), l);
        el.append(
          h(
            "div",
            { class: "card" },
            h("h2", null, l.eingang),
            h("p", { class: "hint" }, l.hinweis),
            h("div", { class: "tools" }, hol),
            fehl ? h("p", { class: "bad", role: "alert" }, l.fehl) : null,
            off.length
              ? off.map(function (o) {
                  return offenZeile(o, arch, decks, l, neu);
                })
              : h("p", { class: "hint" }, l.eingangLeer),
          ),
          h(
            "div",
            { class: "card mt-q" },
            h("h2", null, l.alle),
            q.length ? quoteListe(q) : h("p", { class: "hint" }, l.alleLeer),
          ),
        );
      },
      function () {
        if (mein !== zaehl || !el.isConnected) return;
        el.append(h("div", { class: "card" }, h("p", { class: "hint" }, l.fehl)));
      },
    );
  }

  DM.deckSlot("ergebnis", { nur: "arena", order: 10, render: ergebnisKarte });
  DM.deckSlot("siegquote", { nur: "arena", order: 11, render: quoteSlot });
  DM.view("matches", { tab: { de: "Matches", en: "Matches" }, nur: "arena", order: 20, render: matchesView });
  DM.syncItem("matches", {
    icon: "sync",
    order: 40,
    label: { de: "Matches aus Arena holen", en: "Get matches from Arena" },
    hint: { de: TX.de.holenHint, en: TX.en.holenHint },
    nur: "arena",
    run: async function () {
      await vorher();
      const j = await DM.api.post("/api/matches/einlesen", {});
      const l = TX[DM.lang()];
      if (!j.ok) throw new Error(l.fehl);
      await bilanzen();
      if (viewEl && viewEl.isConnected) matchesView(viewEl);
      const t = j.neu + " " + l.neu + ", " + j.zugeordnet + " " + l.zug + ", " + j.offen + " " + l.off;
      return { de: t, en: t };
    },
  });
})();
