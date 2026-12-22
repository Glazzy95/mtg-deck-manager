/* Papier: Preise, Budget, Einkauf / Paper: prices, budget, shopping v1.1.4
   DE: Preise in EUR (Cardmarket-Trend über Scryfall), Deckpreis (fehlt/gesamt), Einkauf nur fehlender Karten, Budget, Editor.
   EN: prices in EUR (Cardmarket trend via Scryfall): deck price (missing/total), shopping list of missing cards, budget, editor. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const h = DM.h;
  const TX = window.DMPapierTX;
  if (!TX) return;
  const tx = () => TX[DM.lang()];
  const BASIC = /^(Snow-Covered )?(Plains|Island|Swamp|Mountain|Forest|Wastes)$/;
  let cache = null; // /api/preise
  let cacheSig = "";
  let samm = { karten: {}, wert_eur: 0, ohne_preis: 0 }; // /api/papier/sammlung
  let laeuft = false;
  let autoVersucht = false; // einmal je Sitzung
  let planEl = null;
  document.head.append(
    h(
      "style",
      null,
      ".pap-stk{color:var(--muted)}.pap-ueber{color:var(--R)}.pap-ok{color:var(--G)}" +
        ".pap-in{font:inherit;font-size:16px;color:var(--text);background:var(--raised);border:1px solid var(--line);border-radius:8px;padding:8px 12px;width:9em;font-variant-numeric:tabular-nums}" +
        ".pap-row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:8px 0}" +
        ".pap-sub{margin:16px 0 8px;font-size:14px;color:var(--muted);font-weight:500}" +
        ".pslot[data-slot=einkauf] .tbl{table-layout:fixed}" +
        "@media(max-width:640px){.pslot[data-slot=einkauf] :is(th,td,col):nth-child(3){display:none}}" +
        ".pap-k{padding:4px 10px;font-size:14px;white-space:nowrap}.pap-sm{font-size:13px;color:var(--muted)}",
    ),
  );

  const heute = () => new Date().toLocaleDateString("sv-SE"); // lokales Datum YYYY-MM-DD
  const zahl = DM.zahl;
  const eur = (x) => h("span", { class: "eur" }, zahl(x));
  const preisVon = (name) => {
    const k = cache && cache.karten ? cache.karten[name] : null;
    return k && typeof k.eur === "number" ? k.eur : null;
  };
  const budgetEur = () => (cache && typeof cache.budget_eur === "number" ? cache.budget_eur : 100);
  const stand = () => (cache && cache.stand) || null;
  const quelle = () => (stand() ? tx().quelle + " " + stand() + "." : tx().keine);
  const papierDecks = () => DM.deckListe("papier").filter((d) => d && Array.isArray(d.cards));
  const zaehlen = (d) => {
    const je = {};
    d.cards.forEach((c) => (je[c[1]] = (je[c[1]] || 0) + c[0]));
    return je;
  };
  // Besitz je Vorderseite zusammengefasst (wie papiersammlung.vorn)
  const vorn = (n) => n.split(" // ")[0];
  let bvFuer = null,
    bv = {};
  const besitz = (name) => {
    if (bvFuer !== samm.karten) {
      bvFuer = samm.karten;
      bv = {};
      Object.entries(bvFuer).forEach(([k, n]) => (bv[vorn(k)] = (bv[vorn(k)] || 0) + n));
    }
    return bv[vorn(name)] || 0;
  };
  const fehltN = (name, n) => (BASIC.test(name) ? 0 : Math.max(0, n - besitz(name)));
  const summen = (d) => {
    let gesamt = 0,
      fehlt = 0,
      ohne = 0;
    Object.entries(zaehlen(d)).forEach(([name, n]) => {
      const e = preisVon(name);
      if (e === null) ohne += 1;
      else {
        gesamt += n * e;
        fehlt += fehltN(name, n) * e;
      }
    });
    return { gesamt, fehlt, ohne };
  };

  // voll: Deckseite neu zeichnen. Ohne voll nur bei neuen Preisdaten (nicht nur neuem Datum) und nicht mitten im Lauf,
  // sonst verlieren Eingaben bei jedem Poll ihren Stand.
  let gezCache,
    ansicht = "",
    offen = false;
  DM.on("view", (v) => {
    ansicht = v;
    if (v !== "deck" || !offen) return;
    offen = false;
    DM.refresh();
  });
  function neuZeichnen(voll) {
    if (DM.modus() !== "papier") return;
    if (voll || (!laeuft && cache !== gezCache)) {
      gezCache = cache;
      if (ansicht && ansicht !== "deck") offen = true; // verdeckte Deckseite erst beim Zurueckkehren zeichnen
      else
      try {
        DM.refresh();
      } catch {
        /* Seite noch nicht gestartet */
      }
    }
    if (planEl && planEl.isConnected) einkauf(planEl);
  }
  async function laden() {
    if (!DM.APP || DM.modus() !== "papier") return; // 830 KB: nur im Papier-Modus
    try {
      const neu = await DM.api.get("/api/preise");
      const sig = JSON.stringify(neu);
      if (sig !== cacheSig) {
        cacheSig = sig; // gleicher Inhalt: Objekt bleibt, Poll zeichnet nichts neu
        cache = neu;
      }
      document.dispatchEvent(new CustomEvent("dm-preise", { detail: cache }));
    } catch {
      /* offline: ohne Preise weiter */
    }
    try {
      const s = await DM.api.get("/api/papier/sammlung");
      if (s && s.karten) samm = s;
    } catch {
      /* ohne Sammlung: alles fehlt */
    }
  }
  // Fremdlauf (409): Status "laeuft" bleibt, alle 20 s /api/status fragen (max. 30 Mal)
  let poll = null;
  function nachfassen(n) {
    clearTimeout(poll);
    poll = setTimeout(async () => {
      let fertig = true;
      try {
        fertig = !(await DM.api.get("/api/status")).preise;
      } catch {
        /* Server weg: nicht ewig warten */
      }
      if (fertig || n <= 1) {
        laeuft = false;
        await laden();
      } else nachfassen(n - 1);
      neuZeichnen();
    }, 20000);
  }
  async function pruefen(alt) {
    await laden();
    if (stand() !== alt) laeuft = false; // neuer Stand: Lauf ist fertig
    neuZeichnen();
  }
  async function aktualisieren() {
    if (laeuft) return tx().laeuft; // Hinweis, Status bleibt
    laeuft = true;
    let fremd = false;
    neuZeichnen();
    try {
      const j = await DM.api.post("/api/preise/aktualisieren", {});
      if (j._http === 409) {
        fremd = true; // laeuft schon: Hinweis, Status bleibt, spaeter erneut pruefen
        nachfassen(30);
        return tx().laeuft;
      }
      const msg = j.teile && j.teile[0] ? j.teile[0][2] : "";
      if (!j.ok) throw new Error(DM.t(msg) || "error");
      await laden();
      return msg;
    } finally {
      if (!fremd) laeuft = false;
      neuZeichnen();
    }
  }
  function auto() {
    if (!DM.APP || autoVersucht || DM.modus() !== "papier" || !cache || cache.stand === heute()) return;
    autoVersucht = true;
    aktualisieren().catch(() => {
      /* alte Preise bleiben; manuell im Sync-Menü erneut */
    });
  }
  document.addEventListener("dm-sammlung", (e) => {
    if (e.detail && e.detail.karten) samm = e.detail;
    neuZeichnen(true);
  });

  const metaPreis = (id, order, label, feld) =>
    DM.metaSlot(id, {
      nur: "papier",
      order,
      render: (d) => {
        const b = h("b", null, label());
        if (!stand()) return h("div", null, b, h("span", { class: "v" }, "–"));
        const s = summen(d);
        const wert = h(
          "span",
          { class: "v" + (feld === "fehlt" && s.fehlt > budgetEur() ? " pap-ueber" : "") },
          eur(s[feld]),
        );
        if (feld === "gesamt" && s.ohne)
          wert.append(h("span", { class: "pap-stk", title: s.ohne + " " + tx().ohne }, " +" + s.ohne + " ?"));
        return h("div", null, b, wert);
      },
    });
  metaPreis("preis-fehlt", 60, () => tx().pfehlt, "fehlt");
  metaPreis("preis", 61, () => tx().pgesamt, "gesamt");
  DM.kartenZusatz((name) => {
    if (DM.modus() !== "papier" || !stand()) return null;
    const e = preisVon(name);
    return e === null ? h("span", { class: "pap-stk" }, "–") : h("span", { class: "eur pap-stk" }, zahl(e));
  });

  function einkaufsliste() {
    const need = {};
    papierDecks().forEach((d) => {
      Object.entries(zaehlen(d)).forEach(([n, k]) => (need[n] = Math.max(need[n] || 0, k)));
    });
    return Object.keys(need)
      .map((n) => ({ name: n, n: fehltN(n, need[n]), e: preisVon(n) }))
      .filter((x) => x.n > 0)
      .map((x) => ({ ...x, sum: x.e === null ? 0 : x.e * x.n }))
      .sort((a, b) => b.sum - a.sum || (a.name < b.name ? -1 : 1));
  }
  const tabelle = (kopf, zeilen, breiten) =>
    h(
      "div",
      { class: "tblw" },
      h(
        "table",
        { class: "tbl" },
        breiten
          ? h(
              "colgroup",
              null,
              breiten.map((w) => h("col", { style: w ? "width:" + w : "" })),
            )
          : null,
        h(
          "thead",
          null,
          h(
            "tr",
            null,
            kopf.map((k, i) => h("th", { class: i ? "num" : "" }, k)),
          ),
        ),
        h("tbody", null, zeilen),
      ),
    );
  const zelle = (inhalt) => h("td", { class: "num" }, inhalt);
  const tr = (...c) => h("tr", null, c);
  async function gekauft(x, btn) {
    btn.disabled = true;
    try {
      const j = await DM.api.post("/api/papier/sammlung", { plus: { [x.name]: x.n } });
      if (!j || !j.ok) throw new Error("nein");
      document.dispatchEvent(new CustomEvent("dm-sammlung", { detail: j }));
    } catch {
      btn.disabled = false;
      btn.textContent = tx().kaufFehler;
    }
  }
  let entwurf = null; // getipptes Budget überlebt Neuzeichnen und Sprachwechsel
  function budgetZeile() {
    const l = tx();
    const eing = h("input", {
      class: "pap-in",
      type: "number",
      min: "0",
      max: "100000",
      step: "1",
      inputmode: "decimal",
      value: entwurf === null ? String(budgetEur()) : entwurf,
      "aria-label": l.budget,
    });
    eing.oninput = () => (entwurf = eing.value);
    const st = h("span", { class: "hint", role: "status" });
    const sp = h(
      "button",
      {
        type: "button",
        class: "lang",
        onclick: async () => {
          const v = Number(eing.value);
          if (eing.value.trim() === "" || !Number.isFinite(v) || v < 0 || v > 100000) {
            st.textContent = l.budgetFehler;
            return;
          }
          try {
            const j = await DM.api.post("/api/papier", { budget_eur: v });
            if (!j.ok) throw new Error("nein");
            if (cache) cache.budget_eur = v;
            st.textContent = l.gespeichert;
            entwurf = null;
            neuZeichnen(true);
          } catch {
            st.textContent = l.netz;
          }
        },
      },
      l.speichern,
    );
    return h("div", { class: "pap-row" }, h("label", null, l.budget + " "), eing, sp, st);
  }
  function einkauf(el) {
    const l = tx();
    el.replaceChildren();
    if (!DM.APP) return;
    el.append(budgetZeile(), h("p", { class: "hint" }, laeuft ? l.laeuft : quelle()));
    if (!stand()) return;
    const bud = budgetEur();
    const dz = papierDecks().map((d) => {
      const s = summen(d);
      const ueber = s.fehlt > bud;
      return tr(
        h("td", null, DM.t(d.name)),
        zelle(eur(s.fehlt)),
        zelle(eur(s.gesamt)),
        h("td", { class: "num " + (ueber ? "pap-ueber" : "pap-ok") }, ueber ? l.ueber : l.drin),
      );
    });
    el.append(
      h("div", { class: "pap-sub" }, l.decks),
      tabelle([l.deck, l.fehlt, l.gesamt, l.status], dz, [null, "5.5em", "5.5em", "7em"]),
    );
    const liste = einkaufsliste();
    const summe = liste.reduce((a, x) => a + x.sum, 0);
    const zz = liste.map((x) =>
      tr(
        h("td", null, x.name),
        zelle(x.n),
        zelle(x.e === null ? "–" : eur(x.e)),
        zelle(x.e === null ? "–" : eur(x.sum)),
        zelle(
          h(
            "button",
            {
              type: "button",
              class: "lang pap-k",
              "aria-label": l.kauf + ": " + x.name,
              onclick: (ev) => gekauft(x, ev.currentTarget),
            },
            l.kauf,
          ),
        ),
      ),
    );
    el.append(h("div", { class: "pap-sub" }, l.liste), h("p", { class: "hint" }, l.listeHint));
    if (!liste.length) el.append(h("p", { class: "okt" }, l.leer));
    else {
      zz.push(
        tr(h("td", null, h("b", null, l.summe)), zelle(""), zelle(""), zelle(h("b", null, eur(summe))), zelle("")),
      );
      el.append(tabelle([l.karte, l.anz, l.stk, l.summe, ""], zz, [null, "4em", "5.5em", "5.5em", "6em"]));
    }
    el.append(h("p", { class: "hint" }, l.wert + ": ", eur(samm.wert_eur || 0)));
  }
  DM.planSlot("einkauf", {
    titel: { de: "Einkauf", en: "Shopping" },
    order: 30,
    nur: "papier",
    render: (el) => {
      planEl = el;
      einkauf(el);
    },
  });

  DM.syncItem("preise", {
    icon: "sync",
    nur: "papier",
    order: 60,
    label: { de: "Preise aktualisieren", en: "Update prices" },
    hint: { de: "Cardmarket-Trend über Scryfall", en: "Cardmarket trend via Scryfall" },
    run: () => aktualisieren(),
  });

  const typName = (t) =>
    (tx()
      .typ.split(",")
      .map((x) => x.split(":"))
      .find((x) => x[0] === (t === "Planes" ? "Plane" : t)) || [0, t])[1];
  const kt = (kosten, typ) => [kosten, typName(typ)].filter(Boolean).join(" · ");
  const liste = (cls, arr) =>
    h(
      "ul",
      { class: cls },
      arr.map((x) => h("li", null, DM.t(x))),
    );
  DM.editorHook({
    nur: "papier",
    body: (b) => {
      b.budget_eur = budgetEur();
      return b;
    },
    render: (a, el) => {
      if (a.modus !== "papier" || typeof a.summe_eur !== "number") return false;
      const l = tx();
      const hinw = h("p", { class: "hint pap-tausch" }, DM.t(a.hinweis_tausch));
      const k = [
        h("h2", null, l.ergebnis),
        h("p", null, a.format + " · " + a.anzahl[0] + " + " + a.anzahl[1] + " " + l.karten),
      ];
      if (a.format === "Commander" && a.kommandeur && a.kommandeur.length) {
        k.push(h("p", null, l.kmd + ": " + a.kommandeur.join(", ") + (a.ident ? " · " + l.ident + " " + a.ident : "")));
      }
      k.push(a.fehler.length ? liste("bad", a.fehler) : h("p", { class: "okt" }, l.legal));
      if (a.hinweise && a.hinweise.length) k.push(liste("tips", a.hinweise));
      const fehlt = typeof a.fehlt_eur === "number" ? a.fehlt_eur : a.summe_eur;
      k.push(
        h(
          "p",
          { class: a.ueber ? "pap-ueber" : "pap-ok" },
          h("b", null, l.fehlt + " "),
          eur(fehlt),
          " " + l.von + " " + l.status.toLowerCase() + " ",
          eur(a.budget_eur),
          " · " + (a.ueber ? l.ueber : l.drin),
          h("span", { class: "pap-sm" }, " · " + l.gesamt + " "),
          eur(a.summe_eur),
        ),
      );
      if (a.meldung) k.push(h("p", { class: "hint" }, DM.t(a.meldung)));
      if (a.getauscht.length) {
        k.push(
          h("div", { class: "pap-sub" }, l.getauscht),
          hinw.cloneNode(true),
          h(
            "ul",
            { class: "keys" },
            a.getauscht.map((g) =>
              h(
                "li",
                null,
                h("strong", null, g[2] + "× " + g[1]),
                h(
                  "span",
                  null,
                  [l.statt + " " + g[0], kt(g[4], g[5])].filter(Boolean).join(" · ") + " · " + l.spart + " ",
                  eur(g[3]),
                ),
              ),
            ),
          ),
        );
      }
      if (a.teuer.length) {
        const zz = a.teuer.map((t) =>
          tr(
            h("td", null, t[0]),
            zelle(t[4] === undefined ? t[1] : t[4]),
            zelle(eur(t[2])),
            h(
              "td",
              null,
              t[3].length
                ? t[3]
                    .map((x) => x[0] + " (" + [zahl(x[1]), kt(x[2], x[3])].filter(Boolean).join(", ") + ")")
                    .join("; ")
                : l.kein,
            ),
          ),
        );
        k.push(
          h("div", { class: "pap-sub" }, l.teuer),
          hinw.cloneNode(true),
          tabelle([l.karte, l.anz, l.stk, l.guenstiger], zz),
        );
      }
      if (a.ohne_preis.length) k.push(h("p", { class: "hint" }, l.ohne + ": " + a.ohne_preis.join(", ")));
      el.replaceChildren(h("div", { class: "card" }, k));
      return true;
    },
  });
  const start = () =>
    (cache ? Promise.resolve() : laden()).then(() => {
      neuZeichnen(true);
      auto();
    });
  // Zurueck im Papier-Modus: Preise neu holen, wenn waehrend Arena ein Lauf war oder der Cache nicht von heute ist
  DM.on("modus", (m) => {
    if (m !== "papier") return;
    if (cache && !laeuft && cache.stand === heute()) return start();
    const alt = stand();
    pruefen(alt).then(start);
  });
  DM.on("lang", () => {
    if (planEl && planEl.isConnected) einkauf(planEl);
  });
  start();
})();
