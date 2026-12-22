/* loeschen.js 1.2.0: Rueckgaengig-Leiste und Deck loeschen / undo bar and delete deck. Zusammengelegt aus rueckgaengig.js 1.0.0 und loeschen.js 1.1.0.
   DE: (1) window.DMUndo: verzoegertes Senden mit Rueckgaengig-Leiste (5 s), genutzt von matches.js, papiermatches.js und unten.
       (2) Deck loeschen: Knopf im Editor und (1.2.0) "Loeschen" in der Aktionsleiste der Deckansicht (DM.aktion), Bestaetigung im
           Seitenstil, das Deck wandert in den Papierkorb (nie geloescht); Abschnitt "Papierkorb (n)" im Reiter Planen.
   EN: (1) window.DMUndo: delayed send with an undo bar. (2) Delete deck from the editor or the deck action bar, page-style
       confirmation, the deck moves to the trash; "Trash (n)" section in the Plan tab with "Restore". Each part is its own IIFE.
   Einbindung / include: <script src="ui/loeschen.js"></script> nach dem Template-Skript (braucht window.DM, window.DMEditor). */

/* ---------- Rückgängig / Undo (window.DMUndo) ----------
   spaeter(label{de,en}, sendeFn(keepalive), rueckFn), flush() -> Promise, post(pfad, body, keepalive) -> Promise<JSON>.
   Gesendet wird nach 5 s, bei Moduswechsel, Reiter-/Sprachwechsel und pagehide (dann mit keepalive). */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || window.DMUndo) return;
  const h = DM.h;
  const SEK = 5;
  const TX = { de: "Rückgängig", en: "Undo" };

  document.head.append(
    h(
      "style",
      null,
      ".dm-undo{position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:50;display:flex;align-items:center;gap:12px;" +
        "max-width:calc(100vw - 32px);box-sizing:border-box;padding:8px 8px 8px 16px;background:var(--surface);color:var(--text);" +
        "border:1px solid var(--line);border-radius:12px}" +
        ".dm-undo[hidden]{display:none}.dm-undo .dm-u-t{overflow-wrap:anywhere}.dm-undo .dm-u-s{color:var(--muted)}" +
        ".dm-undo .lang{font-variant-numeric:tabular-nums;white-space:nowrap}",
    ),
  );

  let cur = null; // { sende, rueck, n, timer }
  let leiste = null;
  const txt = h("span", { class: "dm-u-t", role: "status" });
  const knopf = h("button", { type: "button", class: "lang", "data-aktion": "undo" });

  function bau() {
    if (leiste) return;
    leiste = h(
      "div",
      { class: "dm-undo", hidden: true, "data-undo": "" },
      txt,
      h("span", { class: "dm-u-s", "aria-hidden": "true" }, "·"),
      knopf,
    );
    document.body.append(leiste);
  }

  function zu() {
    if (!cur) return null;
    clearInterval(cur.timer);
    const c = cur;
    cur = null;
    leiste.hidden = true;
    return c;
  }

  // sendet den offenen Vorgang; schlägt das Senden fehl, stellt rueckFn die Anzeige wieder her
  function flush(ka) {
    const c = zu();
    if (!c) return Promise.resolve();
    return Promise.resolve()
      .then(function () {
        return c.sende(!!ka);
      })
      .catch(function () {
        try {
          c.rueck();
        } catch {
          /* Anzeige nicht mehr da */
        }
      });
  }

  knopf.addEventListener("click", function () {
    const c = zu();
    if (c) c.rueck();
  });

  function spaeter(label, sende, rueck) {
    if (typeof sende !== "function" || typeof rueck !== "function") return;
    bau();
    flush(false);
    const c = { sende: sende, rueck: rueck, n: SEK, timer: 0 };
    const zeige = function () {
      knopf.textContent = TX[DM.lang()] + " (" + c.n + ")";
    };
    txt.textContent = DM.t(label);
    zeige();
    cur = c;
    leiste.hidden = false;
    c.timer = setInterval(function () {
      c.n -= 1;
      if (c.n <= 0) flush(false);
      else zeige();
    }, 1000);
  }

  // gleiche Kopfzeilen wie DM.api.post (Same-Origin, Server prüft Origin); keepalive nur beim Verlassen
  function post(pfad, body, ka) {
    if (!ka) return DM.api.post(pfad, body);
    return fetch(pfad, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
      keepalive: true,
    }).then(function (r) {
      return r.json();
    });
  }

  window.addEventListener("pagehide", function () {
    flush(true);
  });
  ["modus", "view", "lang"].forEach(function (ev) {
    if (DM.on) DM.on(ev, flush.bind(null, false));
  });
  window.DMUndo = Object.freeze({ spaeter: spaeter, flush: flush, post: post });
})();

/* ---------- Deck löschen / Delete deck ----------
   Nutzt nur window.DM, window.DMEditor, window.DMUndo (nur erweitern). Server: /api/deck/loeschen, /wiederherstellen, /papierkorb. */
(function () {
  "use strict";
  const DM = window.DM,
    E = window.DMEditor;
  if (!DM || !E || !DM.APP || window.DMLoeschen) return;
  const h = DM.h;
  const KEY = "dmDeckWeg"; // sessionStorage: {modus, eintrag, name} fuer die Rückgängig-Leiste nach dem Neuladen
  const TX = {
    de: {
      knopf: "Deck löschen",
      frageT: "Deck in den Papierkorb legen?",
      frage: (n) =>
        "„" +
        n +
        "“ kommt in den Papierkorb. Ergebnisse, Notizen und Verlauf bleiben erhalten. Du kannst das Deck jederzeit wiederherstellen.",
      abbr: "Abbrechen",
      ok: "In den Papierkorb",
      busy: "Läuft ...",
      netz: "Server nicht erreichbar.",
      fehler: "Fehlgeschlagen: ",
      leiste: (n) => "„" + n + "“ liegt im Papierkorb.",
      titel: "Papierkorb",
      hint: "Gelöschte Decks liegen hier, bis du sie wiederherstellst. Ergebnisse und Notizen bleiben dem Deck erhalten.",
      rest: "Wiederherstellen",
      restOk: "Wiederhergestellt.",
      geloescht: "gelöscht",
    },
    en: {
      knopf: "Delete deck",
      frageT: "Move deck to the trash?",
      frage: (n) =>
        "“" + n + "” goes to the trash. Results, notes and history are kept. You can restore the deck at any time.",
      abbr: "Cancel",
      ok: "Move to trash",
      busy: "Working ...",
      netz: "Server not reachable.",
      fehler: "Failed: ",
      leiste: (n) => "“" + n + "” is in the trash.",
      titel: "Trash",
      hint: "Deleted decks stay here until you restore them. Results and notes stay with the deck.",
      rest: "Restore",
      restOk: "Restored.",
      geloescht: "deleted",
    },
  };
  const T = () => TX[DM.lang()] || TX.en;

  document.head.append(
    h(
      "style",
      null,
      ".dl-row{display:flex;justify-content:flex-end;margin-top:24px;padding-top:16px;border-top:1px solid var(--line)}" +
        ".dl-row[hidden]{display:none}" +
        ".dl-b{min-height:44px;min-width:44px;color:var(--muted)}.dl-b:hover,.dl-b:focus-visible{color:var(--text)}" +
        ".dl-d p{margin:0 0 16px;overflow-wrap:anywhere}.dl-d .tools{margin-top:16px;justify-content:flex-end}" +
        ".dl-d .tools button{min-height:44px}.dl-d .stat{min-height:20px;margin-top:12px}" +
        ".dl-li{display:flex;align-items:center;justify-content:space-between;gap:12px;min-height:44px;flex-wrap:wrap}" +
        ".dl-li+.dl-li{border-top:1px solid var(--line)}.dl-n{font:400 13px/20px var(--m);overflow-wrap:anywhere}" +
        ".dl-li button{min-height:44px;min-width:44px}",
    ),
  );

  const meldung = (j) => (j && j.fehler && DM.t(j.fehler)) || "HTTP " + ((j && j._http) || "?");
  const anzeige = (modus, id) => {
    const d = DM.deckListe(modus).find((x) => x.id === id);
    return (d && DM.t(d.name)) || id;
  };

  // ---------- Knopf im Editor ----------
  const knopf = h("button", { type: "button", class: "lang dl-b", "data-aktion": "deck-loeschen" });
  const zeile = h("div", { class: "dl-row", hidden: true }, knopf);
  const dlg = document.getElementById("edlg");
  const tools = dlg && dlg.querySelector(".tools");
  if (tools) tools.after(zeile);
  else if (dlg) (dlg.querySelector(".dlg-b") || dlg).append(zeile);

  // ---------- Bestätigung ----------
  const frageT = h("h2", { id: "dl-h" });
  const frageP = h("p");
  const stat = h("p", { class: "stat", role: "status" });
  const abbr = h("button", { type: "button", class: "lang", autofocus: true });
  const los = h("button", { type: "button", class: "lang", "data-aktion": "deck-loeschen-ok" });
  const frage = h(
    "dialog",
    { class: "dlg klein dl-d", "aria-labelledby": "dl-h" },
    h("div", { class: "dlg-k" }, frageT),
    h("div", { class: "dlg-b" }, frageP, stat, h("div", { class: "tools" }, abbr, los)),
  );
  document.body.append(frage);
  let ziel = null; // {modus, id}

  const beschriften = () => {
    const t = T();
    knopf.textContent = t.knopf;
    abbr.textContent = t.abbr;
    los.textContent = t.ok;
    frageT.textContent = t.frageT;
    if (ziel) frageP.textContent = t.frage(anzeige(ziel.modus, ziel.id));
  };
  const sichtbar = () => {
    zeile.hidden = !E.offen(); // neues, ungespeichertes Deck: kein Knopf
  };

  const fragen = (modus, id) => {
    ziel = { modus: modus, id: id };
    stat.textContent = "";
    los.disabled = abbr.disabled = false;
    beschriften();
    frage.showModal();
    abbr.focus();
  };
  knopf.addEventListener("click", () => {
    const id = E.offen();
    if (id) fragen(E.modus(), id);
  });
  // Aktionsleiste der Deckansicht (Template 1.16.0): leiser Knopf ganz rechts, nur Icon, Name per aria-label
  if (DM.aktion)
    DM.aktion("loeschen", {
      order: 90,
      render: (d) => {
        const t = T();
        return h(
          "button",
          {
            type: "button",
            class: "btn dact-ende",
            id: "dLoeschen",
            title: t.knopf,
            "aria-label": t.knopf,
            onclick: () => fragen(d.modus, d.id),
          },
          DM.ico("trash"),
          h("span", { class: "bl" }, t.knopf),
        );
      },
    });
  abbr.addEventListener("click", () => frage.close());
  los.addEventListener("click", async () => {
    if (!ziel) return;
    const t = T(),
      z = ziel,
      name = anzeige(z.modus, z.id);
    los.disabled = abbr.disabled = true;
    stat.textContent = t.busy;
    let j;
    try {
      j = await DM.api.post("/api/deck/loeschen", { modus: z.modus, deck: z.id });
    } catch {
      stat.textContent = t.netz;
      los.disabled = abbr.disabled = false;
      return;
    }
    if (!j || !j.ok) {
      stat.textContent = t.fehler + meldung(j);
      los.disabled = abbr.disabled = false;
      return;
    }
    try {
      sessionStorage.setItem(KEY, JSON.stringify({ modus: z.modus, eintrag: j.eintrag, name: name }));
    } catch {
      /* ohne sessionStorage: keine Leiste, der Papierkorb bleibt */
    }
    frage.close();
    if (dlg && dlg.open) dlg.close(); // Editor zu, ohne Rückfrage: das Deck gibt es nicht mehr
    location.hash = "#deck";
    location.reload(); // Deckliste kommt aus der neu gebauten Seite
  });

  E.on("open", sichtbar);
  E.on("close", () => {
    zeile.hidden = true;
  });
  DM.on("lang", beschriften);
  beschriften();

  // ---------- Rückgängig-Leiste nach dem Neuladen ----------
  const wiederher = async (modus, eintrag) => {
    const j = await DM.api.post("/api/deck/wiederherstellen", { modus: modus, eintrag: eintrag });
    if (j && j.ok) location.reload();
    return j;
  };
  let weg = null;
  try {
    weg = JSON.parse(sessionStorage.getItem(KEY) || "null");
    sessionStorage.removeItem(KEY);
  } catch {
    weg = null;
  }
  if (weg && weg.eintrag && window.DMUndo) {
    setTimeout(() => {
      const n = String(weg.name || "");
      window.DMUndo.spaeter(
        { de: TX.de.leiste(n), en: TX.en.leiste(n) },
        () => Promise.resolve(), // gelöscht ist schon (Datei im Papierkorb); nach 5 s verschwindet nur die Leiste
        () => {
          // Fehler sichtbar machen (z. B. 409: gleichnamiges Deck neu angelegt), sonst glaubt man, das Deck sei zurück
          const zeige = (text) => {
            const w = document.getElementById("warn2");
            if (!w) return;
            w.textContent = text;
            w.hidden = false;
          };
          wiederher(weg.modus, weg.eintrag)
            .then((j) => {
              if (!j || !j.ok) zeige(T().fehler + meldung(j));
            })
            .catch(() => zeige(T().netz));
        },
      );
    }, 400); // nach dem Start der Seite: der erste "view"/"modus"-Wechsel würde die Leiste sonst sofort schließen
  }

  // ---------- Papierkorb im Reiter Planen ----------
  let lauf = 0;
  DM.planSlot("papierkorb", {
    order: 950,
    render: async function (el) {
      const mein = ++lauf;
      let j;
      try {
        j = await DM.api.get("/api/deck/papierkorb?modus=" + encodeURIComponent(DM.modus()));
      } catch {
        return; // offline oder Server weg: Abschnitt bleibt leer
      }
      const liste = (j && j.eintraege) || [];
      if (mein !== lauf || !liste.length) return;
      const t = T();
      const info = h("p", { class: "stat", role: "status" });
      el.append(
        h(
          "div",
          { class: "card" },
          h("h2", null, t.titel + " (" + liste.length + ")"),
          h("p", { class: "hint" }, t.hint),
          liste.map((e) => {
            const b = h(
              "button",
              { type: "button", class: "lang", "data-eintrag": e.eintrag, "aria-label": t.rest + ": " + e.id },
              t.rest,
            );
            b.addEventListener("click", async () => {
              b.disabled = true;
              try {
                const r = await DM.api.post("/api/deck/wiederherstellen", { modus: DM.modus(), eintrag: e.eintrag });
                if (r && r.ok) {
                  info.textContent = t.restOk;
                  location.reload();
                  return;
                }
                info.textContent = t.fehler + meldung(r);
              } catch {
                info.textContent = t.netz;
              }
              b.disabled = false;
            });
            const meta = [e.format, e.zeit ? t.geloescht + " " + e.zeit : ""].filter(Boolean).join(", ");
            return h(
              "div",
              { class: "dl-li" },
              h("span", { class: "dl-n" }, e.id + (meta ? " (" + meta + ")" : "")),
              b,
            );
          }),
          info,
        ),
      );
    },
  });

  window.DMLoeschen = Object.freeze({ version: "1.1.0" });
})();
