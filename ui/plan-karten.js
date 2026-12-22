/* plan-karten.js 1.0.0: Plan-Bausteine rund um Karten / plan sections about cards.
   DE: Meta-Abgleich (Meta-Listen gegen Sammlung, Legalitaet, Rotation bzw. Preis), Rotations-Planer (Status je Deck, Ersatz)
       und Sets und Packs (Fortschritt je Seltenheit, Erwartungswert je Pack). Zusammengelegt aus meta.js 1.1.0, rotation.js 1.0.0, sets.js 1.0.0.
   EN: Meta match, rotation planner and sets and packs, merged from meta.js, rotation.js and sets.js. Each part is its own IIFE.
   Einbindung / include: <script src="ui/plan-karten.js"></script> nach dem Template-Skript (braucht window.DM). Alles per DM.h (textContent). */

/* ---------- Meta-Abgleich / Meta match ---------- */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const T = {
    deck: { de: "Deck", en: "Deck" },
    own: { de: "Besitz", en: "Owned" },
    need: { de: "Fehlt", en: "Missing" },
    price: { de: "Preis", en: "Price" },
    none: { de: "komplett", en: "complete" },
    unklar: { de: "Kartendaten fehlen", en: "card data missing" },
    illegal: { de: "nicht legal", en: "not legal" },
    rot: { de: "rotiert", en: "rotating" },
    empty: { de: "Keine Meta-Listen gefunden.", en: "No meta lists found." },
    err: { de: "Meta-Abgleich nicht erreichbar.", en: "Meta match not available." },
    file: { de: "Nur in der App verfügbar.", en: "Only available in the app." },
    open: { de: "Fehlende Karten anzeigen", en: "Show missing cards" },
    stand: { de: "Stand", en: "As of" },
    cards: { de: "Fehlende Karten", en: "Missing cards" },
    missing: { de: "fehlt", en: "missing" },
    noprice: { de: "kein Preis", en: "no price" },
  };
  const t = (k) => DM.t(T[k]);
  const RAR = ["common", "uncommon", "rare", "mythic"];

  document.head.append(
    DM.h(
      "style",
      {},
      ".pl-meta-name small{display:block;color:var(--muted);font-size:13px}" +
        ".pl-meta-tg{background:none;border:0;color:var(--text2);cursor:pointer;padding:2px 4px;line-height:0}" +
        ".pl-meta-tg svg{transition:transform .2s var(--ease)}" +
        ".pl-meta-tg[aria-expanded=true] svg{transform:rotate(180deg)}" +
        ".pl-meta-rars{display:flex;flex-wrap:wrap;gap:4px 12px}" +
        ".pl-meta-fehl td{padding-left:0}" +
        ".pl-meta-fehl ul{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:4px 18px}" +
        "@media (prefers-reduced-motion:reduce){.pl-meta-tg svg{transition:none}}",
    ),
  );

  function bedarf(d) {
    const n = { common: d.need.c, uncommon: d.need.u, rare: d.need.r, mythic: d.need.m };
    const f = RAR.filter((r) => n[r]);
    if (d.fehlend.some((x) => x[1] === "?")) return DM.h("span", { class: "hint" }, t("unklar"));
    if (!f.length) return DM.h("span", { class: "hint" }, t("none"));
    return DM.h(
      "span",
      { class: "pl-meta-rars" },
      f.map((r) => DM.rar(r, n[r])),
    );
  }

  function zeile(d, papier) {
    const sub = [];
    if (d.legal === false) sub.push(t("illegal"));
    if (d.rotiert.length) sub.push(d.rotiert.length + " " + t("rot"));
    const fehl = DM.h(
      "tr",
      { class: "pl-meta-fehl", hidden: "" },
      DM.h(
        "td",
        { colspan: "4" },
        DM.h("p", { class: "hint" }, t("cards")),
        DM.h(
          "ul",
          {},
          d.fehlend.map((f) => DM.h("li", {}, f[2] + "× " + f[0] + " ", DM.rar(f[1]))),
        ),
      ),
    );
    const tg = DM.h(
      "button",
      {
        class: "pl-meta-tg",
        type: "button",
        "aria-expanded": "false",
        "aria-label": DM.t(T.open) + ": " + DM.t(d.name),
        onclick: () => {
          const auf = fehl.hidden;
          fehl.hidden = !auf;
          tg.setAttribute("aria-expanded", String(auf));
        },
      },
      DM.ico("chev"),
    );
    const wert = papier
      ? d.eur == null
        ? DM.h("span", { class: "hint" }, t("noprice"))
        : DM.h(
            "span",
            { class: "eur" },
            DM.zahl(d.eur),
            d.fehlt_eur != null && d.fehlt_eur !== d.eur
              ? DM.h("small", { class: "hint" }, " · " + t("missing") + " " + DM.zahl(d.fehlt_eur))
              : "",
          )
      : bedarf(d);
    return [
      DM.h(
        "tr",
        {},
        DM.h(
          "td",
          { class: "pl-meta-name" },
          DM.t(d.name),
          DM.h("small", {}, [d.quelle].concat(sub).filter(Boolean).join(" · ")),
        ),
        DM.h("td", { class: "num" }, Math.round(d.besitz_anteil * 100) + " %"),
        DM.h("td", {}, wert),
        DM.h("td", {}, d.fehlend.length ? tg : ""),
      ),
      fehl,
    ];
  }

  DM.planSlot("meta", {
    titel: { de: "Meta-Abgleich", en: "Meta match" },
    order: 10,
    render: function (el) {
      if (!DM.APP) return el.append(DM.h("p", { class: "hint" }, t("file")));
      const papier = DM.modus() === "papier";
      DM.api.get("/api/meta?modus=" + DM.modus()).then(
        (r) => {
          if (!r || !Array.isArray(r.decks) || !r.decks.length)
            return el.append(DM.h("p", { class: "hint" }, t("empty")));
          el.append(
            DM.h(
              "div",
              { class: "tblw" },
              DM.h(
                "table",
                { class: "tbl" },
                DM.h(
                  "thead",
                  {},
                  DM.h(
                    "tr",
                    {},
                    DM.h("th", {}, t("deck")),
                    DM.h("th", { class: "num" }, t("own")),
                    DM.h("th", {}, papier ? t("price") : t("need")),
                    DM.h("th", {}),
                  ),
                ),
                DM.h(
                  "tbody",
                  {},
                  (papier && r.decks.some((d) => d.fehlt_eur != null)
                    ? r.decks.slice().sort((a, b) => (a.fehlt_eur ?? 1e9) - (b.fehlt_eur ?? 1e9))
                    : r.decks
                  ).map((d) => zeile(d, papier)),
                ),
              ),
            ),
            r.stand ? DM.h("p", { class: "hint" }, t("stand") + ": " + r.stand) : "",
          );
        },
        () => el.append(DM.h("p", { class: "hint" }, t("err"))),
      );
    },
  });
})();

/* ---------- Rotations-Planer / Rotation planner ---------- */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const T = {
    when: { de: "Rotation", en: "Rotation" },
    sets: { de: "Rotierende Sets", en: "Rotating sets" },
    ok: { de: "Bleibt spielbar", en: "Stays playable" },
    geschwaecht: { de: "Geschwächt", en: "Weakened" },
    kaputt: { de: "Kaputt", en: "Broken" },
    none: { de: "Keine rotierenden Karten.", en: "No rotating cards." },
    noRep: { de: "kein Ersatz", en: "no replacement" },
    own: { de: "eigene", en: "owned" },
    empty: { de: "Keine Standard-Decks gefunden.", en: "No Standard decks found." },
    emptyP: {
      de: "Keine Papier-Decks im Format Standard. Die Rotation gilt nur dafür.",
      en: "No paper decks in the Standard format. Rotation applies to those only.",
    },
    err: { de: "Rotation nicht erreichbar.", en: "Rotation not available." },
    file: { de: "Nur in der App verfügbar.", en: "Only available in the app." },
  };
  const t = (k) => DM.t(T[k]);
  const RAR = ["common", "uncommon", "rare", "mythic"];

  document.head.append(
    DM.h(
      "style",
      {},
      ".pl-rot-d{border-top:1px solid var(--line);padding:8px 0}" +
        ".pl-rot-d>summary{display:flex;gap:12px;align-items:baseline;cursor:pointer;flex-wrap:wrap}" +
        ".pl-rot-st{font:500 13px/20px var(--d);white-space:nowrap}" +
        ".pl-rot-st.ok{color:var(--text2)}.pl-rot-st.geschwaecht{color:var(--text)}.pl-rot-st.kaputt{color:var(--text);text-decoration:underline}" +
        ".pl-rot-l{list-style:none;margin:8px 0 0;padding:0}" +
        ".pl-rot-l li{padding:4px 0;display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline}" +
        ".pl-rot-l .hint{flex-basis:100%}",
    ),
  );

  function info(i) {
    if (typeof i === "number") return DM.h("span", { class: "eur" }, DM.zahl(i));
    return RAR.includes(i) ? DM.rar(i) : DM.h("span", { class: "hint" }, i === "own" ? t("own") : String(i));
  }

  function deck(d) {
    const kopf = DM.h(
      "summary",
      {},
      DM.h("b", {}, DM.t(d.name)),
      DM.h("span", { class: "pl-rot-st " + d.status }, t(d.status)),
    );
    const el = DM.h("details", { class: "pl-rot-d" }, kopf);
    if (d.hinweis) el.append(DM.h("p", { class: "hint" }, DM.t(d.hinweis)));
    if (!d.rotierend.length) return (el.append(DM.h("p", { class: "hint" }, t("none"))), el);
    el.append(
      DM.h(
        "ul",
        { class: "pl-rot-l" },
        d.ersatz.map(([alt, ers], i) =>
          DM.h(
            "li",
            {},
            d.rotierend[i][1] + "× " + alt,
            ers.length
              ? DM.h(
                  "span",
                  { class: "hint" },
                  "→ ",
                  ers.map(([n, inf], k) => DM.h("span", {}, k ? ", " : "", n + " ", info(inf))),
                )
              : DM.h("span", { class: "hint" }, t("noRep")),
          ),
        ),
      ),
    );
    return el;
  }

  DM.planSlot("rotation", {
    titel: { de: "Rotation", en: "Rotation" },
    order: 20,
    render: function (el) {
      if (!DM.APP) return el.append(DM.h("p", { class: "hint" }, t("file")));
      DM.api.get("/api/rotation?modus=" + DM.modus()).then(
        (r) => {
          if (!r || !Array.isArray(r.decks)) return el.append(DM.h("p", { class: "hint" }, t("err")));
          el.append(
            DM.h("p", {}, DM.h("b", {}, t("when") + ": "), DM.t(r.wann)), // rotation.json nennt "vermutlich" selbst, wenn unbestätigt
            DM.h("p", { class: "hint" }, t("sets") + ": " + (r.sets || []).join(", ")),
          );
          el.append(
            ...(r.decks.length
              ? r.decks.map(deck)
              : [DM.h("p", { class: "hint" }, t(DM.modus() === "papier" ? "emptyP" : "empty"))]),
          );
        },
        () => el.append(DM.h("p", { class: "hint" }, t("err"))),
      );
    },
  });
})();

/* ---------- Sets und Packs / Sets and packs ---------- */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const T = {
    best: { de: "Bestes Pack für deine Decks", en: "Best pack for your decks" },
    none: { de: "Kein Set bringt gerade Karten für deine Decks.", en: "No set currently yields cards for your decks." },
    set: { de: "Set", en: "Set" },
    prog: { de: "Fortschritt (komplett mit 4 Kopien)", en: "Progress (complete at 4 copies)" },
    evNew: { de: "Neu je Pack", en: "New per pack" },
    evDeck: { de: "Fürs Deck", en: "For decks" },
    wc: { de: "Wildcards", en: "Wildcards" },
    wcNote: { de: "je Pack, bei allen Sets gleich", en: "per pack, same for every set" },
    std: { de: "Standard", en: "Standard" },
    all: { de: "Alle Sets", en: "All sets" },
    miss: { de: "fehlende Kopien", en: "missing copies" },
    est: { de: "Schätzung", en: "Estimate" },
    src: { de: "Quelle", en: "Source" },
    chk: { de: "geprüft", en: "checked" },
    empty: { de: "Keine Sets gefunden (Arena-Datenbank fehlt?).", en: "No sets found (Arena database missing?)." },
    err: { de: "Sets nicht erreichbar.", en: "Sets not available." },
    file: { de: "Nur in der App verfügbar.", en: "Only available in the app." },
  };
  const t = (k) => DM.t(T[k]);
  const RAR = ["common", "uncommon", "rare", "mythic"];
  let alle = false;

  document.head.append(
    DM.h(
      "style",
      {},
      ".pl-sets-best{margin:0 0 8px;font:500 16px/24px var(--d)}" +
        ".pl-sets-bars{display:flex;gap:6px;min-width:160px}" +
        ".pl-sets-b{flex:1;height:8px;border-radius:2px;background:var(--raised);overflow:hidden}" +
        ".pl-sets-b>i{display:block;height:100%;border-radius:2px;width:calc(var(--w,0)*1%)}" +
        ".pl-sets-b>i.g-common{background:var(--rc)}.pl-sets-b>i.g-uncommon{background:var(--ru)}" +
        ".pl-sets-b>i.g-rare{background:var(--rr)}.pl-sets-b>i.g-mythic{background:var(--rm)}" +
        ".pl-sets-kopf{height:auto;font:500 11px/16px var(--d)}.pl-sets-b-k{flex:1;text-align:center;color:var(--muted)}" +
        ".pl-sets-code{color:var(--muted);margin-left:8px;font-size:12px}" +
        ".pl-sets-seg{margin:0 0 12px}",
    ),
  );

  const f1 = (x) => DM.zahl(x, 1);

  function balken(r) {
    return DM.h(
      "div",
      { class: "pl-sets-bars" },
      RAR.map((k) => {
        const x = r[k];
        const i = DM.h("i", { class: "g-" + k });
        i.style.setProperty("--w", String(Math.round(x.anteil * 100)));
        return DM.h(
          "span",
          {
            class: "pl-sets-b",
            title: DM.t({ de: k, en: k }) + " " + x.komplett + "/" + x.gesamt + ", " + x.fehlend + " " + t("miss"),
          },
          i,
        );
      }),
    );
  }

  // Kopfzeile C U R M über den vier Balken (ausgeschrieben als title/aria-label) / header letters above the four bars
  const KOPF = [
    ["C", { de: "Common", en: "Common" }],
    ["U", { de: "Uncommon", en: "Uncommon" }],
    ["R", { de: "Rare", en: "Rare" }],
    ["M", { de: "Mythic", en: "Mythic" }],
  ];
  function kopfBalken() {
    return DM.h(
      "div",
      { class: "pl-sets-bars pl-sets-kopf" },
      KOPF.map(([b, n]) =>
        DM.h("span", { class: "pl-sets-b-k", title: DM.t(n), "aria-label": DM.t(n) }, b),
      ),
    );
  }

  function tabelle(rows) {
    return DM.h(
      "div",
      { class: "tblw" },
      DM.h(
        "table",
        { class: "tbl" },
        DM.h(
          "thead",
          {},
          DM.h(
            "tr",
            {},
            DM.h("th", {}, t("set")),
            DM.h("th", {}, t("prog"), kopfBalken()),
            DM.h("th", { class: "num" }, t("evNew")),
            DM.h("th", { class: "num" }, t("evDeck")),
          ),
        ),
        DM.h(
          "tbody",
          {},
          rows.map((s) =>
            DM.h(
              "tr",
              {},
              DM.h("td", {}, s.name, DM.h("span", { class: "pl-sets-code" }, s.code)),
              DM.h("td", {}, balken(s.r)),
              DM.h("td", { class: "num" }, f1(s.ev_neu)),
              DM.h("td", { class: "num" }, f1(s.ev_deck)),
            ),
          ),
        ),
      ),
    );
  }

  function zeichnen(el, d) {
    el.textContent = "";
    const std = d.sets.filter((s) => s.standard);
    const rows = alle || !std.length ? d.sets : std;
    const top = rows.length && rows[0].ev_deck > 0 ? rows[0] : null; // Backend sortiert nach EV fürs Deck
    const setze = (an) => {
      alle = an;
      zeichnen(el, d);
    };
    const knopf = (an, k) =>
      DM.h("button", { type: "button", "aria-pressed": String(alle === an), onclick: () => setze(an) }, t(k));
    el.append(
      DM.h("p", { class: "pl-sets-best" }, top ? t("best") + ": " + top.name : t("none")),
      DM.h("div", { class: "seg pl-sets-seg" }, knopf(false, "std"), knopf(true, "all")),
      tabelle(rows),
      DM.h(
        "p",
        { class: "hint" },
        t("wc") + " " + t("wcNote") + ": " + (rows[0] ? DM.zahl(rows[0].wc) : "–") + ". " + t("est") + ". " + t("src") + ": " + d.regeln.quelle + ", " + t("chk") + " " + d.regeln.geprueft + ".",
      ),
    );
  }

  DM.planSlot("sets", {
    titel: { de: "Sets und Packs", en: "Sets and packs" },
    order: 40,
    nur: "arena",
    render: function (el) {
      if (!DM.APP) return el.append(DM.h("p", { class: "hint" }, t("file")));
      DM.api.get("/api/sets").then(
        (d) =>
          d && Array.isArray(d.sets) && d.sets.length
            ? zeichnen(el, d)
            : el.append(DM.h("p", { class: "hint" }, t("empty"))),
        () => el.append(DM.h("p", { class: "hint" }, t("err"))),
      );
    },
  });
})();

/* ---------- Nächste beste Wildcard / Next best wildcard ---------- */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const T = {
    how: {
      de: "Punkte je Wildcard: jedes Deck, das die Karte braucht, zählt 1 (4, wenn es dort die letzte fehlende Karte ist), mal 0,75 bis 1,25 nach Siegquote des Decks; rotierende Karten zählen halb.",
      en: "Points per wildcard: each deck that needs the card counts 1 (4 if it is the deck's last missing card), times 0.75 to 1.25 by the deck's win rate; rotating cards count half.",
    },
    card: { de: "Karte", en: "Card" },
    pts: { de: "Punkte", en: "Points" },
    why: { de: "Wirkung", en: "Effect" },
    wc: { de: "Wildcards", en: "Wildcards" },
    done: { de: "macht fertig", en: "completes" },
    helps: { de: "hilft", en: "helps" },
    decks: { de: "Decks", en: "decks" },
    deck1: { de: "Deck", en: "deck" },
    rot: { de: "rotiert bald", en: "rotates soon" },
    yes: { de: "reichen", en: "enough" },
    no: { de: "reichen nicht", en: "not enough" },
    empty: { de: "Keine fehlenden Karten.", en: "No missing cards." },
    err: { de: "Rangliste nicht erreichbar.", en: "Ranking not available." },
    file: { de: "Nur in der App verfügbar.", en: "Only available in the app." },
  };
  const t = (k) => DM.t(T[k]);

  DM.planSlot("wildcard-rang", {
    titel: { de: "Nächste beste Wildcard", en: "Next best wildcard" },
    order: 45,
    nur: "arena",
    render: function (el) {
      if (!DM.APP) return el.append(DM.h("p", { class: "hint" }, t("file")));
      DM.api.get("/api/wildcard-rang").then(
        (r) => {
          if (r && r.fehler) return el.append(DM.h("p", { class: "hint" }, DM.t(r.fehler)));
          if (!r || !Array.isArray(r.liste) || !r.liste.length)
            return el.append(DM.h("p", { class: "hint" }, t("empty")));
          el.append(
            DM.h("p", { class: "hint" }, t("how")),
            DM.h(
              "div",
              { class: "tblw" },
              DM.h(
                "table",
                { class: "tbl" },
                DM.h(
                  "thead",
                  {},
                  DM.h(
                    "tr",
                    {},
                    DM.h("th", {}, t("card")),
                    DM.h("th", {}, t("why")),
                    DM.h("th", { class: "num" }, t("pts")),
                    DM.h("th", {}, t("wc")),
                  ),
                ),
                DM.h(
                  "tbody",
                  {},
                  r.liste.map((k) =>
                    DM.h(
                      "tr",
                      {},
                      DM.h("td", {}, k.m + "× " + k.karte + " ", DM.rar(k.rar), k.rot ? DM.h("small", { class: "hint" }, " · " + t("rot")) : ""),
                      DM.h(
                        "td",
                        {},
                        k.fertig.length
                          ? t("done") + ": " + k.fertig.join(", ") + (k.decks > k.fertig.length ? " (+" + (k.decks - k.fertig.length) + ")" : "")
                          : t("helps") + " " + k.decks + " " + t(k.decks === 1 ? "deck1" : "decks"),
                      ),
                      DM.h("td", { class: "num" }, DM.zahl(k.punkte)),
                      DM.h("td", {}, k.reicht ? t("yes") : t("no")),
                    ),
                  ),
                ),
              ),
            ),
          );
        },
        () => el.append(DM.h("p", { class: "hint" }, t("err"))),
      );
    },
  });
})();
