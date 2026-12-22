/* Papier-Sammlung / Paper collection v1.1.0
   DE: Reiter psamml: eigene Papier-Karten suchen, mit +/- pflegen, Wert der Sammlung, Einkaufsliste ueber mehrere Decks
       (/api/papier/einkauf). Daten: /api/papier/sammlung, Namen aus /api/preise.
   EN: Tab psamml: search and keep your own paper cards with +/-, collection value, shopping list across decks. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM) return;
  const h = DM.h;
  const TX = {
    de: {
      titel: "Papier-Sammlung",
      hint: "Deine eigenen Papier-Karten. Sie senken, was im Einkauf noch fehlt.",
      wert: "Wert der Sammlung",
      ohne: "Karten ohne Preis",
      anz: "Karten",
      ex: "Exemplare",
      ekTitel: "Einkaufsliste über mehrere Decks",
      ekHint:
        "Je Karte zählt der höchste Bedarf der gewählten Decks minus deine Exemplare. Annahme: ein Exemplar liegt in mehreren Decks, nichts wird aufsummiert. Preise aus dem Preis-Cache, günstigste zuerst.",
      ekDecks: "Decks",
      ekBudget: "Budget in €",
      ekBudgetHint: "Leer = ohne Grenze. Karten ohne Preis entfallen dann.",
      ekKein: "Kein Papier-Deck vorhanden.",
      ekLeer: "Nichts zu kaufen.",
      ekKarte: "Karte",
      ekMenge: "Anzahl",
      ekStueck: "Stück",
      ekSumme: "Summe",
      ekAb: "Zeilen wegen Budget nicht enthalten.",
      ekOhne: "Zeilen ohne Preis.",
      ekKopie: "Als Text kopieren",
      ekKopiert: "Kopiert.",
      ekNicht: "Kopieren nicht möglich.",
      ekFehler: "Liste nicht geladen.",
      suche: "Karte suchen",
      sucheHint: "Mindestens zwei Buchstaben.",
      keine: "Keine Karte gefunden.",
      leer: "Noch keine Karten. Suche oben eine Karte und füge sie hinzu.",
      keinPreise: "Keine Kartennamen: im Sync-Menü „Preise aktualisieren“ wählen.",
      plus: "Hinzufügen",
      mehr: "Eine mehr",
      weniger: "Eine weniger",
      weitere: (n) => n + " weitere anzeigen",
      eigene: "Deine Karten",
      menge: "Anzahl",
      fehler: "Nicht gespeichert.",
      offline: "Nur im Programm verfügbar.",
    },
    en: {
      titel: "Paper collection",
      hint: "Your own paper cards. They reduce what is still missing in the shopping list.",
      wert: "Collection value",
      ohne: "cards without a price",
      anz: "cards",
      ex: "copies",
      ekTitel: "Shopping list across several decks",
      ekHint:
        "Per card, the highest need among the chosen decks minus your copies counts. Assumption: one copy can sit in several decks, nothing is added up. Prices from the price cache, cheapest first.",
      ekDecks: "Decks",
      ekBudget: "Budget in €",
      ekBudgetHint: "Empty = no limit. Cards without a price are left out then.",
      ekKein: "No paper deck yet.",
      ekLeer: "Nothing to buy.",
      ekKarte: "Card",
      ekMenge: "Count",
      ekStueck: "Each",
      ekSumme: "Total",
      ekAb: "lines left out because of the budget.",
      ekOhne: "lines without a price.",
      ekKopie: "Copy as text",
      ekKopiert: "Copied.",
      ekNicht: "Copying not possible.",
      ekFehler: "List not loaded.",
      suche: "Search card",
      sucheHint: "At least two letters.",
      keine: "No card found.",
      leer: "No cards yet. Search for a card above and add it.",
      keinPreise: "No card names: choose “Update prices” in the sync menu.",
      plus: "Add",
      mehr: "One more",
      weniger: "One less",
      weitere: (n) => "Show " + n + " more",
      eigene: "Your cards",
      menge: "Count",
      fehler: "Not saved.",
      offline: "Only available in the program.",
    },
  };
  const tx = () => TX[DM.lang()];
  let preise = null; // {name: {eur}}
  let samm = { karten: {}, wert_eur: 0, ohne_preis: 0 };
  let sammSeq = 0; // Zähler für /api/papier/sammlung: ältere Antworten verwerfen / counter: drop older replies
  let wurzel = null;
  let suche = "";
  let zeilen = 200; // so viele eigene Karten zeichnen: Tausende Zeilen bremsen jeden Klick
  let fehler = false;
  let busy = false;
  let fokus = null; // [name, art] nach dem Neuzeichnen

  document.head.append(
    h(
      "style",
      null,
      ".psm-row{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin:8px 0}" +
        ".psm-in{font:inherit;font-size:16px;color:var(--text);background:var(--raised);border:1px solid var(--line);border-radius:8px;padding:8px 12px;width:100%;max-width:28em}" +
        ".psm-list{list-style:none;margin:8px 0 0;padding:0}" +
        ".psm-list li{display:flex;gap:12px;align-items:center;justify-content:space-between;padding:8px 0;border-top:1px solid var(--line)}" +
        ".psm-list li:first-child{border-top:0}.psm-n{overflow-wrap:anywhere;min-width:0;flex:1}" +
        ".psm-p{color:var(--muted);font:400 14px/20px var(--d);font-variant-numeric:tabular-nums;white-space:nowrap}" +
        ".psm-b{display:inline-grid;place-items:center;width:36px;height:36px;padding:0;font:600 18px/1 var(--d)}" +
        ".psm-c{display:inline-flex;gap:8px;align-items:center;flex:none}" +
        ".psm-t{border-collapse:collapse;width:100%;margin:8px 0}.psm-t th,.psm-t td{text-align:left;padding:6px 10px 6px 0;border-top:1px solid var(--line);font-variant-numeric:tabular-nums}" +
        ".psm-m{min-width:3ch;text-align:center;font:500 16px/20px var(--d);font-variant-numeric:tabular-nums}",
    ),
  );

  const zahl = (x) =>
    x.toLocaleString(DM.lang() === "de" ? "de-DE" : "en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const eur = (x) => zahl(x) + " €";
  const preis = (n) => {
    const k = preise && preise[n];
    return k && typeof k.eur === "number" ? k.eur : null;
  };
  const anzahl = () => Object.values(samm.karten).reduce((a, b) => a + b, 0);

  async function laden() {
    if (!DM.APP) return;
    const mein = ++sammSeq;
    try {
      const s = await DM.api.get("/api/papier/sammlung");
      if (s && s.karten && mein === sammSeq) samm = s;
    } catch {
      /* ohne Sammlung: leer */
    }
  }
  // "+" meldet plus, "-" setzt den letzten Serverwert minus eins; bis zur Antwort sind alle Knoepfe aus
  async function setze(name, delta, art) {
    if (busy) return;
    busy = true;
    wurzel.querySelectorAll("button").forEach((b) => (b.disabled = true));
    try {
      const body =
        delta > 0 ? { plus: { [name]: 1 } } : { setzen: { [name]: Math.max(0, (samm.karten[name] || 0) + delta) } };
      const j = await DM.api.post("/api/papier/sammlung", body);
      if (!j || !j.ok) throw new Error("nein");
      fehler = false;
      fokus = [name, art];
      busy = false;
      document.dispatchEvent(new CustomEvent("dm-sammlung", { detail: j }));
    } catch {
      fehler = true;
      busy = false;
      zeichnen();
    }
  }
  const knopf = (name, art, text, label, delta) =>
    h(
      "button",
      {
        type: "button",
        class: "lang psm-b",
        "data-k": name,
        "data-a": art,
        "aria-label": label + ": " + name,
        title: label,
        onclick: () => setze(name, delta, art),
      },
      text,
    );
  const zeile = (name, ctl) =>
    h(
      "li",
      null,
      h("span", { class: "psm-n" }, name),
      preis(name) === null ? null : h("span", { class: "psm-p" }, eur(preis(name))),
      ctl,
    );

  function treffer(q) {
    const s = q.toLowerCase();
    const namen = Object.keys(preise || {}).filter((n) => n.toLowerCase().includes(s));
    return namen
      .sort((a, b) => a.toLowerCase().indexOf(s) - b.toLowerCase().indexOf(s) || (a < b ? -1 : 1))
      .slice(0, 12);
  }
  // ---- Einkaufsliste ueber mehrere Decks (nur lesen, kein Netz, kein Upload) ----
  let ek = null; // Antwort von /api/papier/einkauf
  let ekSel = null; // null = alle Decks, sonst Set der Deck-IDs
  let ekBudget = "";
  let ekFehler = false;
  let ekMeldung = "";
  let ekSeq = 0; // nur die letzte Anfrage zeichnet: Antworten können in anderer Reihenfolge kommen / only the last request draws
  const ekCtl = h("div");
  const ekErg = h("div", { "aria-live": "polite" });
  let ekDecksStand = "";

  async function ekLaden() {
    if (!DM.APP) return;
    const mein = ++ekSeq;
    const q = [];
    if (ekSel) q.push("decks=" + [...ekSel].map(encodeURIComponent).join(","));
    const b = ekBudget.trim().replace(",", ".");
    if (b) q.push("budget=" + encodeURIComponent(b));
    try {
      if (ekSel && !ekSel.size) {
        ek = { verfuegbar: ek ? ek.verfuegbar : [], zeilen: [], summe: 0, ohne_preis: 0, abgeschnitten: 0 };
      } else {
        const j = await DM.api.get("/api/papier/einkauf" + (q.length ? "?" + q.join("&") : ""));
        if (mein !== ekSeq) return; // veraltete Antwort / stale reply
        if (!j || !j.zeilen) throw j && j.fehler ? DM.t(j.fehler) : new Error("nein");
        ek = j;
      }
      ekFehler = false;
    } catch (f) {
      if (mein !== ekSeq) return;
      ekFehler = typeof f === "string" ? f : true; // Servertext (z. B. Budget ungueltig) statt Sammelmeldung
    }
    ekMeldung = "";
    ekCtlZ();
    ekErgZ();
  }
  function ekCtlZ() {
    const l = tx();
    const ids = ek ? ek.verfuegbar : [];
    const stand = ids.join(",") + "|" + DM.lang();
    if (stand === ekDecksStand) return; // gleiche Decks: Fokus nicht verlieren
    ekDecksStand = stand;
    ekCtl.replaceChildren(
      ids.length
        ? h(
            "div",
            { class: "psm-row", role: "group", "aria-label": l.ekDecks },
            ids.map((id) =>
              h(
                "label",
                { class: "psm-c" },
                h("input", {
                  type: "checkbox",
                  checked: !ekSel || ekSel.has(id),
                  onchange: (e) => {
                    ekSel = ekSel || new Set(ids);
                    if (e.target.checked) ekSel.add(id);
                    else ekSel.delete(id);
                    if (ekSel.size === ids.length) ekSel = null;
                    ekLaden();
                  },
                }),
                (DM.deckNamen("papier").find((o) => o.id === id) || {}).name || id,
              ),
            ),
          )
        : h("p", { class: "hint" }, l.ekKein),
      h(
        "div",
        { class: "psm-row" },
        h("label", { for: "psm-budget" }, l.ekBudget),
        h("input", {
          id: "psm-budget",
          class: "psm-in",
          style: "max-width:9em",
          type: "text",
          inputmode: "decimal",
          value: ekBudget,
          "aria-describedby": "psm-budget-h",
          onchange: (e) => {
            ekBudget = e.target.value;
            ekLaden();
          },
        }),
        h("span", { class: "hint", id: "psm-budget-h" }, l.ekBudgetHint),
      ),
    );
  }
  function ekText() {
    return ek.zeilen.map((z) => z.n + " " + z.name).join("\n");
  }
  async function ekKopieren() {
    try {
      await navigator.clipboard.writeText(ekText());
      ekMeldung = tx().ekKopiert;
    } catch {
      ekMeldung = tx().ekNicht;
    }
    ekErgZ();
  }
  function ekErgZ() {
    const l = tx();
    ekErg.replaceChildren();
    if (ekFehler) return ekErg.append(h("p", { class: "bad", role: "status" }, typeof ekFehler === "string" ? ekFehler : l.ekFehler));
    if (!ek) return;
    if (!ek.zeilen.length) ekErg.append(h("p", { class: "hint" }, l.ekLeer));
    else {
      ekErg.append(
        h(
          "table",
          { class: "psm-t" },
          h("tr", null, ...[l.ekMenge, l.ekKarte, l.ekStueck, l.ekSumme].map((t) => h("th", { scope: "col" }, t))),
          ek.zeilen.map((z) =>
            h(
              "tr",
              null,
              h("td", null, String(z.n)),
              h("td", { class: "psm-n" }, z.name),
              h("td", null, z.eur === null ? "–" : eur(z.eur)),
              h("td", null, z.summe === null ? "–" : eur(z.summe)),
            ),
          ),
        ),
        h("p", null, h("b", null, l.ekSumme + ": "), h("span", { class: "eur" }, zahl(ek.summe))),
        h(
          "div",
          { class: "psm-row" },
          h("button", { type: "button", class: "lang", onclick: ekKopieren }, l.ekKopie),
          h("span", { class: "hint", role: "status" }, ekMeldung),
        ),
      );
    }
    if (ek.abgeschnitten) ekErg.append(h("p", { class: "hint" }, ek.abgeschnitten + " " + l.ekAb));
    if (ek.ohne_preis && !ek.abgeschnitten) ekErg.append(h("p", { class: "hint" }, ek.ohne_preis + " " + l.ekOhne));
  }

  function zeichnen() {
    const el = wurzel;
    if (!el || !el.isConnected) return;
    const l = tx();
    el.replaceChildren();
    const card = h("div", { class: "card" }, h("h2", null, l.titel), h("p", { class: "hint" }, l.hint));
    el.append(card);
    if (!DM.APP) return card.append(h("p", { class: "hint" }, l.offline));
    card.append(
      h(
        "p",
        null,
        h("b", null, l.wert + ": "),
        h("span", { class: "eur" }, zahl(samm.wert_eur || 0)),
        h(
          "span",
          { class: "hint" },
          " · " +
            l.anz +
            ": " +
            Object.keys(samm.karten).length +
            " · " +
            l.ex +
            ": " +
            anzahl() +
            (samm.ohne_preis ? " · " + samm.ohne_preis + " " + l.ohne : ""),
        ),
      ),
    );
    const eing = h("input", {
      class: "psm-in",
      type: "search",
      value: suche,
      placeholder: l.suche,
      "aria-label": l.suche,
      autocomplete: "off",
    });
    const erg = h("div", { "aria-live": "polite" });
    const fuell = () => {
      erg.replaceChildren();
      if (suche.trim().length < 2) return erg.append(h("p", { class: "hint" }, l.sucheHint));
      if (!preise || !Object.keys(preise).length) return erg.append(h("p", { class: "hint" }, l.keinPreise));
      const t = treffer(suche.trim());
      if (!t.length) return erg.append(h("p", { class: "hint" }, l.keine));
      erg.append(
        h(
          "ul",
          { class: "psm-list" },
          t.map((n) => zeile(n, knopf(n, "add", "+", l.plus, 1))),
        ),
      );
    };
    eing.addEventListener("input", () => {
      suche = eing.value;
      fuell();
    });
    fuell();
    card.append(h("div", { class: "psm-row" }, eing), erg);
    const eigene = Object.keys(samm.karten).sort((a, b) => (a < b ? -1 : 1));
    el.append(
      h(
        "div",
        { class: "card" },
        h("h2", null, l.eigene),
        fehler ? h("p", { class: "bad", role: "status" }, l.fehler) : null,
        eigene.length
          ? h(
              "ul",
              { class: "psm-list" },
              eigene.slice(0, zeilen).map((n) =>
                zeile(
                  n,
                  h(
                    "span",
                    { class: "psm-c" },
                    knopf(n, "min", "−", l.weniger, -1),
                    h("span", { class: "psm-m", "aria-label": l.menge }, String(samm.karten[n])),
                    knopf(n, "pl", "+", l.mehr, 1),
                  ),
                ),
              ),
            )
          : h("p", { class: "hint" }, l.leer),
        eigene.length > zeilen
          ? h(
              "button",
              {
                type: "button",
                class: "lang",
                onclick: () => {
                  zeilen += 200;
                  zeichnen();
                },
              },
              l.weitere(Math.min(200, eigene.length - zeilen)),
            )
          : null,
      ),
    );
    ekDecksStand = ""; // el.replaceChildren hat die Bedienelemente gebaut
    ekCtlZ();
    ekErgZ();
    el.append(h("div", { class: "card" }, h("h2", null, l.ekTitel), h("p", { class: "hint" }, l.ekHint), ekCtl, ekErg));
    if (fokus) {
      const b = [...el.querySelectorAll("button[data-k]")].find(
        (x) => x.dataset.k === fokus[0] && x.dataset.a === fokus[1],
      );
      fokus = null;
      if (b) b.focus({ preventScroll: true });
    }
  }
  // Preise kommen von papier.js (einmal geladen, nur im Papier-Modus)
  document.addEventListener("dm-preise", (e) => {
    const neu = e.detail && e.detail.karten ? e.detail.karten : {};
    if (neu === preise) return; // gleicher Preisstand: Eingaben behalten Fokus / same prices: keep input focus
    preise = neu;
    zeichnen();
  });
  document.addEventListener("dm-sammlung", (e) => {
    sammSeq++; // eine laufende Abfrage ist älter als dieser Stand / a pending fetch is older than this state
    if (e.detail && e.detail.karten) samm = e.detail;
    zeichnen();
    ekLaden(); // Besitz hat sich geaendert
  });

  DM.view("psamml", {
    tab: { de: "Sammlung", en: "Collection" },
    nur: "papier",
    order: 40,
    render: (el) => {
      wurzel = el;
      zeichnen();
      laden().then(zeichnen);
      ekLaden();
    },
  });
  DM.on("lang", zeichnen);
})();
