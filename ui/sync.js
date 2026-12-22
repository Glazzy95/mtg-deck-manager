/* sync.js 1.0.1: Zusatz-Punkte im Sync-Menue / extra sync menu items. Zusammengelegt aus pcs.js 1.0.0 und arenadecks.js 1.1.0.
   DE: (1) weitere PCs aus pcs.json (GET /api/pcs, POST /api/bauen/pc); (2) "Decks aus Arena holen" mit Dialog.
   EN: (1) other PCs from pcs.json; (2) "Get decks from Arena" with a dialog. Each part is its own IIFE.
   Einbindung / include: <script src="ui/sync.js"></script> nach dem Template-Skript (braucht window.DM, nur im App-Modus).
   Text nur per DM.h/textContent. */

/* ---------- Weitere PCs / other PCs ---------- */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || !DM.APP) return;
  const T = {
    lesen: { de: "Sammlung von {pc} lesen (SSH)", en: "Read collection on {pc} (SSH)" },
    hint: { de: "PC {pc} über SSH, dort Arena offen", en: "PC {pc} over SSH, Arena open there" },
    zuletzt: { de: "zuletzt", en: "last" },
    ok: { de: "Sammlung von {pc} geholt.", en: "Collection fetched from {pc}." },
    fehler: { de: "Sync von {pc} fehlgeschlagen.", en: "Sync from {pc} failed." },
  };
  const mit = (o, pc) => ({ de: o.de.replace("{pc}", pc), en: o.en.replace("{pc}", pc) });
  const meldung = (j) =>
    (Array.isArray(j && j.teile) ? j.teile : [])
      .filter((x) => Array.isArray(x) && !x[1])
      .map((x) => (typeof x[2] === "string" ? x[2] : DM.t(x[2] || "")))
      .join(" ");

  DM.api
    .get("/api/pcs")
    .then((j) => {
      const stand = j && j.stand;
      (Array.isArray(j && j.pcs) ? j.pcs : [])
        .filter((p) => p && typeof p.name === "string" && !p.lokal)
        .forEach((p, i) => {
          const label = typeof p.label === "string" ? p.label : p.name;
          const hint = mit(T.hint, label);
          if (stand && stand.pc === p.name) {
            const z = String(stand.zeit).replace("T", " ").slice(0, 16);
            hint.de += " · " + T.zuletzt.de + " " + z;
            hint.en += " · " + T.zuletzt.en + " " + z;
          }
          DM.syncItem("pc-" + p.name, {
            icon: "laptop",
            nur: "arena",
            order: 10 + i,
            label: mit(T.lesen, label),
            hint,
            run: async () => {
              const r = await DM.api.post("/api/bauen/pc", { pc: p.name });
              if (!r || !r.ok) throw new Error(meldung(r) || DM.t(mit(T.fehler, label)));
              setTimeout(() => location.reload(), 1500);
              return mit(T.ok, label);
            },
          });
        });
    })
    .catch(() => {}); // ohne Server oder ohne pcs.json: Menue bleibt wie bisher
})();

/* ---------- Decks aus Arena holen / Get decks from Arena (v1.1.0, Schalter "Decks anderer Spieler zeigen") ----------
   DE: Punkt "Decks aus Arena holen" im Sync-Menü (nur Arena). Dialog im Seitenstil: Liste aus dem Arena-Log
       (GET /api/arena/decks) mit Auswahl, "Alle", "Keine", "Nur vorausgewählte", Option "Bisherige Decks in den
       Papierkorb" (nicht vorausgewählt), Knopf "x Decks holen" (POST /api/arena/decks/import). Danach Zusammenfassung
       (geholt, übersprungen mit Grund, verschoben) und "Seite neu laden". Nutzt nur window.DM (nur erweitern).
       Alles per DM.h (textContent), Decknamen nie als HTML. Ziele mindestens 44 px, Tastatur, sichtbarer Fokus.
   EN: "Get decks from Arena" in the sync menu (Arena only). Dialog with the deck list from the Arena log, selection
       buttons, optional "move previous decks to the trash", main button "Get x decks", then a summary and reload. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || !DM.APP || window.DMArenaDecks) return;
  const h = DM.h;
  const KEY = /^[0-9a-f]{12}$/;
  const TX = {
    de: {
      menu: "Decks aus Arena holen",
      menuHint: "Deckliste aus dem Arena-Log lesen und auswählen",
      titel: "Decks aus Arena holen",
      intro:
        "Die Liste kommt aus dem Arena-Log dieses PCs. Vorausgewählt sind Decks in Standard, Alchemy, Explorer, Historic, Timeless und Brawl mit mindestens 40 Karten, die du in den letzten 90 Tagen gespielt oder geändert hast.",
      laden: "Lese das Arena-Log …",
      gefunden: (n, v) => n + (n === 1 ? " Deck" : " Decks") + " gefunden, " + v + " vorausgewählt.",
      leer: "Im Arena-Log steht kein eigenes Deck.",
      alle: "Alle",
      keine: "Keine",
      vor: "Nur vorausgewählte",
      fremd: (n) => "Decks anderer Spieler zeigen (" + n + " Arena-Vorlagen)",
      gewaehlt: (n, m) => n + " von " + m + " gewählt",
      karten: (k, s) => k + " Karten" + (s ? " + " + s + " Sideboard" : ""),
      ohneDatum: "ohne Datum",
      existiert: "Gibt es schon, wird übersprungen",
      existiertKorb: "Gibt es schon, alte Fassung kommt in den Papierkorb",
      format: "Format wird nicht unterstützt",
      unbekannt: (n) => (n === 1 ? "1 Karte unbekannt" : n + " Karten unbekannt"),
      opt: "Bisherige Decks in den Papierkorb verschieben (wiederherstellbar)",
      betrifft: (n) =>
        n === 0
          ? "Es gibt keine bisherigen Arena-Decks."
          : (n === 1 ? "Betrifft 1 bisheriges Deck" : "Betrifft " + n + " bisherige Decks") +
            ". Wiederherstellen im Reiter Planen unter Papierkorb.",
      holen: (n) => (n === 1 ? "1 Deck holen" : n + " Decks holen"),
      abbr: "Abbrechen",
      zu: "Schließen",
      busy: (n) =>
        "Hole " + n + (n === 1 ? " Deck" : " Decks") + " und baue die Seite neu. Das kann einige Minuten dauern …",
      busyKnopf: "Läuft …",
      netz: "Server nicht erreichbar.",
      fehler: "Fehlgeschlagen: ",
      geholt: (n) => "Geholt: " + n + (n === 1 ? " Deck." : " Decks."),
      verschoben: (n) =>
        "In den Papierkorb verschoben: " +
        n +
        (n === 1 ? " Deck" : " Decks") +
        " (wiederherstellbar im Reiter Planen).",
      ueber: (n) => "Übersprungen: " + n + (n === 1 ? " Deck:" : " Decks:"),
      unbekanntSum: (n) =>
        n === 1
          ? "1 Karte fehlt in der Kartendatenbank und steht nicht in der Deckdatei."
          : n + " Karten fehlen in der Kartendatenbank und stehen nicht in den Deckdateien.",
      bauFehler: "Beim Neubau der Seite gab es Fehler. Ein Neubau im Sync-Menü zeigt die Details.",
      neu: "Seite neu laden",
      ohneName: "(Deck nicht mehr im Log)",
      nichts: "Keine Decks geholt.",
    },
    en: {
      menu: "Get decks from Arena",
      menuHint: "Read the deck list from the Arena log and choose",
      titel: "Get decks from Arena",
      intro:
        "The list comes from the Arena log on this PC. Preselected are Standard, Alchemy, Explorer, Historic, Timeless and Brawl decks with at least 40 cards that you played or changed in the last 90 days.",
      laden: "Reading the Arena log …",
      gefunden: (n, v) => n + (n === 1 ? " deck" : " decks") + " found, " + v + " preselected.",
      leer: "The Arena log holds no deck of your own.",
      alle: "All",
      keine: "None",
      vor: "Preselected only",
      fremd: (n) => "Show decks from other players (" + n + " Arena presets)",
      gewaehlt: (n, m) => n + " of " + m + " selected",
      karten: (k, s) => k + " cards" + (s ? " + " + s + " sideboard" : ""),
      ohneDatum: "no date",
      existiert: "Already exists, will be skipped",
      existiertKorb: "Already exists, old version goes to the trash",
      format: "Format not supported",
      unbekannt: (n) => (n === 1 ? "1 card unknown" : n + " cards unknown"),
      opt: "Move previous decks to the trash (restorable)",
      betrifft: (n) =>
        n === 0
          ? "There are no previous Arena decks."
          : (n === 1 ? "Affects 1 previous deck" : "Affects " + n + " previous decks") +
            ". Restore them in the Plan tab under Trash.",
      holen: (n) => (n === 1 ? "Get 1 deck" : "Get " + n + " decks"),
      abbr: "Cancel",
      zu: "Close",
      busy: (n) =>
        "Getting " + n + (n === 1 ? " deck" : " decks") + " and rebuilding the page. This may take a few minutes …",
      busyKnopf: "Working …",
      netz: "Server not reachable.",
      fehler: "Failed: ",
      geholt: (n) => "Fetched: " + n + (n === 1 ? " deck." : " decks."),
      verschoben: (n) => "Moved to the trash: " + n + (n === 1 ? " deck" : " decks") + " (restorable in the Plan tab).",
      ueber: (n) => "Skipped: " + n + (n === 1 ? " deck:" : " decks:"),
      unbekanntSum: (n) =>
        n === 1
          ? "1 card is missing from the card database and is not in the deck file."
          : n + " cards are missing from the card database and are not in the deck files.",
      bauFehler: "Rebuilding the page reported errors. Run a rebuild from the sync menu to see the details.",
      neu: "Reload page",
      ohneName: "(deck no longer in the log)",
      nichts: "No decks fetched.",
    },
  };
  const T = () => TX[DM.lang()] || TX.en;

  document.head.append(
    h(
      "style",
      null,
      ".ad-d .dlg-b{display:flex;flex-direction:column;gap:12px}.ad-d .dlg-b p{margin:0}.ad-d [hidden]{display:none!important}" +
        ".ad-bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center}" +
        ".ad-d button{min-height:44px;min-width:44px}" +
        ".ad-n{margin-left:auto;color:var(--text2);font-size:14px}" +
        ".ad-liste{border:1px solid var(--line);border-radius:10px;max-height:min(52vh,560px);overflow:auto}" +
        ".ad-z{display:grid;grid-template-columns:44px minmax(0,1fr) auto;align-items:center;gap:2px 12px;min-height:44px;padding:6px 12px 6px 0;cursor:pointer}" +
        ".ad-z+.ad-z{border-top:1px solid var(--line)}.ad-z:hover,.ad-z:focus-within{background:var(--raised)}" +
        ".ad-z input,.ad-opt input{width:20px;height:20px;margin:0 auto;accent-color:var(--accent);cursor:pointer}" +
        ".ad-nm{font-weight:500;overflow-wrap:anywhere}" +
        ".ad-mt{font:400 13px/20px var(--m);color:var(--text2);white-space:nowrap}" +
        ".ad-hw{grid-column:2/-1;display:flex;gap:6px;flex-wrap:wrap}.ad-hw:empty{display:none}" +
        ".ad-tag{font-size:12px;line-height:20px;padding:0 8px;border-radius:6px;background:var(--accent-bg);color:var(--accent)}" +
        ".ad-tag.grau{background:var(--raised);color:var(--text2);box-shadow:inset 0 0 0 1px var(--line)}" +
        ".ad-opt{display:grid;grid-template-columns:44px minmax(0,1fr);align-items:center;min-height:44px;cursor:pointer}" +
        ".ad-fuss{display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap}" +
        ".ad-pri{background:var(--accent);border-color:var(--accent);color:var(--on-accent,#fff)}" +
        ".ad-pri:hover{background:var(--accent);color:var(--on-accent,#fff);filter:brightness(1.08)}" +
        ".ad-pri:disabled{opacity:.5;filter:none;cursor:not-allowed}" +
        ".ad-erg{display:flex;flex-direction:column;gap:8px}.ad-erg ul{margin:0;padding-left:20px}.ad-erg li{overflow-wrap:anywhere}" +
        "@media (max-width:640px){.ad-z{grid-template-columns:44px minmax(0,1fr)}.ad-mt{grid-column:2;white-space:normal}" +
        ".ad-liste{max-height:none}.ad-n{margin-left:0;flex-basis:100%}.ad-bar button{flex:1 1 auto}.ad-fuss button{flex:1 1 auto}}",
    ),
  );

  // ---------- Dialog ----------
  const titel = h("h2", { id: "ad-h" });
  const zu = h("button", { type: "button", class: "dlg-x", "data-aktion": "arena-decks-zu" }, DM.ico("x"));
  const intro = h("p", { class: "hint" });
  const stat = h("p", { class: "stat", role: "status" });
  const bAlle = h("button", { type: "button", class: "lang", "data-aktion": "arena-decks-alle" });
  const bKeine = h("button", { type: "button", class: "lang", "data-aktion": "arena-decks-keine" });
  const bVor = h("button", { type: "button", class: "lang", "data-aktion": "arena-decks-vor" });
  const zahl = h("span", { class: "ad-n", "aria-live": "polite" });
  const bar = h("div", { class: "ad-bar" }, bAlle, bKeine, bVor, zahl);
  // Decks anderer Spieler (Arena-Vorlagen): nur ausblenden; gleicher Schalter wie in der Deckliste ("dm-fremd")
  const fremdIn = h("input", { type: "checkbox", "data-aktion": "arena-decks-fremd" });
  const fremdTxt = h("span");
  const fremdLbl = h("label", { class: "ad-opt" }, fremdIn, fremdTxt);
  const liste = h("div", { class: "ad-liste", role: "group", "aria-labelledby": "ad-h" });
  const optIn = h("input", { type: "checkbox", "data-aktion": "arena-decks-korb" });
  const optTxt = h("span");
  const opt = h("label", { class: "ad-opt" }, optIn, optTxt);
  const optInfo = h("p", { class: "hint", "aria-live": "polite" });
  const erg = h("div", { class: "ad-erg", role: "status" });
  const abbr = h("button", { type: "button", class: "lang", "data-aktion": "arena-decks-abbr" });
  const los = h("button", { type: "button", class: "lang ad-pri", "data-aktion": "arena-decks-holen" });
  const dlg = h(
    "dialog",
    { class: "dlg ad-d", "aria-labelledby": "ad-h" },
    h("div", { class: "dlg-k" }, titel, zu),
    h(
      "div",
      { class: "dlg-b" },
      intro,
      stat,
      bar,
      fremdLbl,
      liste,
      opt,
      optInfo,
      erg,
      h("div", { class: "ad-fuss" }, abbr, los),
    ),
  );
  document.body.append(dlg);

  let daten = null, // [{key,name,format,zuletzt,karten,side,unbekannt,unterstuetzt,vorausgewaehlt,existiert}]
    alte = 0,
    busy = false,
    ergebnis = null, // Antwort des Imports
    fertig = null; // resolve() fuer DM.syncItem.run
  const wahl = new Set();
  let fremdNeu = false; // Schalter "Decks anderer Spieler" geändert: Seite beim Schließen neu laden / reload on close

  const meldung = (j) => (j && j.fehler && DM.t(j.fehler)) || "HTTP " + ((j && j._http) || "?");
  const zeigen = (el, an) => {
    el.hidden = !an;
  };

  const tag = (text, grau) => h("span", { class: "ad-tag" + (grau ? " grau" : "") }, text);
  const zeile = (d) => {
    const t = T();
    const cb = h("input", { type: "checkbox", "data-key": d.key });
    cb.checked = wahl.has(d.key);
    cb.disabled = busy;
    cb.addEventListener("change", () => {
      if (cb.checked) wahl.add(d.key);
      else wahl.delete(d.key);
      zaehlen();
    });
    const hw = [];
    if (d.existiert) hw.push(tag(optIn.checked ? t.existiertKorb : t.existiert));
    if (!d.unterstuetzt) hw.push(tag(t.format, true));
    if (d.unbekannt > 0) hw.push(tag(t.unbekannt(d.unbekannt)));
    const meta = [d.format, d.zuletzt || t.ohneDatum, t.karten(d.karten, d.side)].join(" · ");
    return h(
      "label",
      { class: "ad-z" },
      cb,
      h("span", { class: "ad-nm" }, d.name),
      h("span", { class: "ad-mt" }, meta),
      h("span", { class: "ad-hw" }, hw),
    );
  };
  const sichtbar = () => (daten || []).filter((d) => fremdIn.checked || !d.fremd);
  const zeichnen = () => {
    if (!daten) return liste.replaceChildren();
    const oben = liste.scrollTop;
    liste.replaceChildren(...sichtbar().map(zeile));
    liste.scrollTop = oben;
  };
  const zaehlen = () => {
    const t = T(),
      n = wahl.size;
    zahl.textContent = daten ? t.gewaehlt(n, sichtbar().length) : "";
    los.textContent = ergebnis ? t.neu : busy ? t.busyKnopf : t.holen(n);
    los.disabled = !ergebnis && (busy || !n || !daten);
    optInfo.textContent = optIn.checked ? t.betrifft(alte) : "";
  };
  const ergebnisZeigen = () => {
    const t = T(),
      j = ergebnis,
      teile = [];
    const geholt = Array.isArray(j.geholt) ? j.geholt : [],
      ueber = Array.isArray(j.uebersprungen) ? j.uebersprungen : [];
    teile.push(h("p", null, t.geholt(geholt.length)));
    if (j.verschoben > 0) teile.push(h("p", null, t.verschoben(Number(j.verschoben))));
    if (ueber.length) {
      teile.push(h("p", null, t.ueber(ueber.length)));
      teile.push(
        h(
          "ul",
          null,
          ueber.map((u) =>
            h("li", null, (typeof u.name === "string" && u.name ? u.name : t.ohneName) + ": " + DM.t(u.grund || "")),
          ),
        ),
      );
    }
    if (j.unbekannt > 0) teile.push(h("p", { class: "hint" }, t.unbekanntSum(Number(j.unbekannt))));
    if (j.gebaut === false) teile.push(h("p", { class: "hint" }, t.bauFehler));
    erg.replaceChildren(...teile);
  };
  const beschriften = () => {
    const t = T();
    titel.textContent = t.titel;
    zu.title = t.zu;
    zu.setAttribute("aria-label", t.zu);
    intro.textContent = t.intro;
    bAlle.textContent = t.alle;
    bKeine.textContent = t.keine;
    bVor.textContent = t.vor;
    optTxt.textContent = t.opt;
    fremdTxt.textContent = t.fremd((daten || []).filter((d) => d.fremd).length);
    abbr.textContent = t.abbr;
    if (ergebnis) ergebnisZeigen();
    else if (daten) {
      if (!busy)
        stat.textContent = daten.length
          ? t.gefunden(daten.length, daten.filter((d) => d.vorausgewaehlt).length)
          : t.leer;
      zeichnen();
    }
    zaehlen();
  };
  const ansicht = () => {
    const liste_da = !!(daten && daten.length) && !ergebnis;
    [bar, liste, opt].forEach((el) => zeigen(el, liste_da));
    zeigen(fremdLbl, liste_da && daten.some((d) => d.fremd));
    zeigen(optInfo, liste_da && optIn.checked);
    zeigen(erg, !!ergebnis);
    zeigen(intro, !ergebnis);
    zeigen(abbr, !ergebnis);
    zeigen(los, !!ergebnis || liste_da);
  };
  const sperren = (an) => {
    busy = an;
    [bAlle, bKeine, bVor, abbr, zu, optIn, fremdIn].forEach((b) => (b.disabled = an));
    liste.querySelectorAll("input").forEach((i) => (i.disabled = an));
    zaehlen();
  };

  const laden = async () => {
    const t = T();
    stat.textContent = t.laden;
    let j;
    try {
      j = await DM.api.get("/api/arena/decks");
    } catch {
      stat.textContent = t.netz;
      return;
    }
    if (!j || !Array.isArray(j.decks)) {
      stat.textContent = (j && j.fehler && DM.t(j.fehler)) || t.fehler + meldung(j);
      return;
    }
    daten = j.decks.filter((d) => d && typeof d.key === "string" && KEY.test(d.key) && typeof d.name === "string");
    alte = Number(j.alte) || 0;
    daten.forEach((d) => d.vorausgewaehlt && (fremdIn.checked || !d.fremd) && wahl.add(d.key));
    beschriften();
    ansicht();
  };

  const oeffnen = () =>
    new Promise((res) => {
      fertig = res;
      daten = ergebnis = null;
      alte = 0;
      wahl.clear();
      optIn.checked = false;
      try {
        fremdIn.checked = localStorage.getItem("dm-fremd") === "1";
      } catch {
        fremdIn.checked = false;
      }
      erg.replaceChildren();
      sperren(false);
      beschriften();
      stat.textContent = T().laden;
      ansicht();
      dlg.showModal();
      abbr.focus();
      laden();
    });

  const auswahl = (fn) => {
    if (!daten || busy) return;
    wahl.clear();
    sichtbar()
      .filter(fn)
      .forEach((d) => wahl.add(d.key));
    liste.querySelectorAll("input[data-key]").forEach((i) => (i.checked = wahl.has(i.dataset.key)));
    zaehlen();
  };
  bAlle.addEventListener("click", () => auswahl(() => true));
  bKeine.addEventListener("click", () => auswahl(() => false));
  bVor.addEventListener("click", () => auswahl((d) => d.vorausgewaehlt));
  fremdIn.addEventListener("change", () => {
    try {
      localStorage.setItem("dm-fremd", fremdIn.checked ? "1" : "0");
    } catch {
      /* ohne Speicher gilt die Wahl nur fuer diesen Dialog */
    }
    fremdNeu = true; // Deckliste und Namen lesen den Schalter nur beim Laden / list reads the switch only on load
    if (!fremdIn.checked) daten.forEach((d) => d.fremd && wahl.delete(d.key)); // ausgeblendete nie mitholen
    zeichnen();
    zaehlen();
  });
  optIn.addEventListener("change", () => {
    zeichnen(); // Hinweis "Gibt es schon" ändert sich mit der Option
    ansicht();
    zaehlen();
  });
  abbr.addEventListener("click", () => dlg.close());
  zu.addEventListener("click", () => dlg.close());
  dlg.addEventListener("cancel", (e) => {
    if (busy) e.preventDefault(); // während des Holens nicht schließen
  });
  dlg.addEventListener("close", () => {
    if (ergebnis || fremdNeu) {
      location.reload(); // neue Decks kommen aus der neu gebauten Seite
      return;
    }
    const f = fertig;
    fertig = null;
    if (f) f({ de: TX.de.nichts, en: TX.en.nichts });
  });

  los.addEventListener("click", async () => {
    if (ergebnis) return dlg.close(); // "Seite neu laden"
    if (busy || !wahl.size) return;
    const t = T(),
      keys = daten.filter((d) => wahl.has(d.key)).map((d) => d.key);
    sperren(true);
    stat.textContent = t.busy(keys.length);
    let j;
    try {
      j = await DM.api.post("/api/arena/decks/import", { keys: keys, alte_in_papierkorb: optIn.checked });
    } catch {
      stat.textContent = t.netz;
      sperren(false);
      return;
    }
    if (!j || !j.ok) {
      stat.textContent = t.fehler + meldung(j);
      sperren(false);
      return;
    }
    ergebnis = j;
    stat.textContent = "";
    sperren(false);
    ergebnisZeigen();
    ansicht();
    zaehlen();
    los.focus();
  });

  DM.on("lang", () => {
    if (dlg.open) beschriften();
  });

  DM.syncItem("arena-decks", {
    icon: "plus",
    nur: "arena",
    order: 50,
    label: { de: TX.de.menu, en: TX.en.menu },
    hint: { de: TX.de.menuHint, en: TX.en.menuHint },
    run: oeffnen,
  });

  window.DMArenaDecks = Object.freeze({ version: "1.0.0" });
})();
