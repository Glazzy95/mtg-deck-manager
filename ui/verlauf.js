/* verlauf.js 1.1.0: Unterreiter "Verlauf und Notizen" der Deckansicht / deck sub tab "History and notes".
   DE: (1) Deck-Verlauf 1.0.2: gespeicherte Fassungen, Klick zeigt den Unterschied (Sideboard getrennt).
       (2) Deck-Notizen 1.0.0 (aus notizen.js): Freitext je Deck, nur lokal gespeichert, nie als HTML, nie ins Log.
   EN: (1) saved versions of a deck with diff; (2) free-text note per deck, stored locally only. Each part is its own IIFE.
   Einbindung / include: <script src="ui/verlauf.js"></script> nach dem Template-Skript (braucht window.DM, nur im App-Modus). */

/* ---------- Deck-Verlauf / Deck history ---------- */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || !DM.APP) return; // ohne Programm gibt es keinen Verlauf / no history without the app
  const h = DM.h;
  const TX = {
    de: {
      titel: "Versionen",
      karten: "Karten",
      side: "Sideboard",
      kmd: "Kommandeur",
      gegen: "Vergleichen mit",
      aktuell: "Aktuelles Deck",
      hinweis: "Änderungen von der gewählten Version bis zum Vergleich.",
      gleich: "Kein Unterschied.",
      fmt: "Format",
      fehler: "Verlauf nicht erreichbar.",
    },
    en: {
      titel: "Versions",
      karten: "cards",
      side: "Sideboard",
      kmd: "Commander",
      gegen: "Compare with",
      aktuell: "Current deck",
      hinweis: "Changes from the chosen version to the comparison.",
      gleich: "No difference.",
      fmt: "Format",
      fehler: "History not reachable.",
    },
  };
  const q = encodeURIComponent;
  const zeit = (v) => v.datum.slice(0, 16);

  function zeilen(a, klasse) {
    return a.map(function (x) {
      return h("div", { class: klasse }, x[0] + " " + x[1]);
    });
  }

  DM.deckSlot("verlauf", {
    order: 50,
    render: async function (d, el) {
      const l = TX[DM.lang()],
        modus = d.modus || DM.modus(),
        mq = "&modus=" + q(modus),
        side = d.cmd ? l.kmd : l.side;
      let j;
      try {
        j = await DM.api.get("/api/verlauf?deck=" + q(d.id) + mq);
      } catch {
        return; // offline oder Server weg: Abschnitt bleibt leer
      }
      if (j && j._http >= 400) {
        if (el.isConnected) el.append(h("p", { class: "hint" }, DM.t(j.fehler) || l.fehler));
        return;
      }
      const vs = (j && j.versionen) || [];
      if (!vs.length || DM.deck() !== d || !el.isConnected) return;
      let sel = null,
        gegen = "aktuell";
      const out = h("div", { "aria-live": "polite" });
      const liste = h("div");
      let zaehl = 0; // nur die letzte Anfrage zeichnet
      async function zeigeDiff() {
        const mein = ++zaehl;
        out.replaceChildren();
        if (!sel) return;
        let r;
        try {
          r = await DM.api.get("/api/verlauf/diff?deck=" + q(d.id) + "&v=" + q(sel) + "&gegen=" + q(gegen) + mq);
        } catch {
          if (mein === zaehl) out.append(h("p", { class: "hint" }, l.fehler));
          return;
        }
        if (mein !== zaehl) return;
        if (r._http >= 400 || !r.plus) {
          out.append(h("p", { class: "hint" }, DM.t(r.fehler) || l.fehler));
          return;
        }
        const leer =
          !(r.plus.length + r.minus.length + r.side_plus.length + r.side_minus.length) && r.format_alt === r.format_neu;
        out.append.apply(
          out,
          [
            h("p", { class: "hint" }, l.hinweis),
            r.format_alt !== r.format_neu ? h("p", null, l.fmt + ": " + r.format_alt + " → " + r.format_neu) : null,
            leer ? h("p", { class: "hint" }, l.gleich) : null,
            h("div", null, zeilen(r.plus, "diff-plus"), zeilen(r.minus, "diff-minus")),
            r.side_plus.length + r.side_minus.length
              ? h(
                  "div",
                  null,
                  h("h3", { style: "margin:12px 0 4px" }, side),
                  zeilen(r.side_plus, "diff-plus"),
                  zeilen(r.side_minus, "diff-minus"),
                )
              : null,
          ].filter(Boolean),
        );
      }
      function baue() {
        liste.replaceChildren.apply(
          liste,
          [
            h(
              "ul",
              { class: "keys" },
              vs.map(function (v) {
                return h(
                  "li",
                  null,
                  h(
                    "button",
                    {
                      type: "button",
                      class: "lang",
                      "aria-pressed": sel === v.v ? "true" : "false",
                      style: sel === v.v ? "border-color:var(--accent);color:var(--text)" : null,
                      onclick: function () {
                        sel = sel === v.v ? null : v.v;
                        if (gegen === sel) gegen = "aktuell";
                        baue();
                        zeigeDiff();
                      },
                    },
                    zeit(v),
                  ),
                  h("span", { class: "hint" }, v.karten + " " + l.karten + (v.side ? " + " + v.side + " " + side : "")),
                );
              }),
            ),
            sel
              ? h(
                  "label",
                  { class: "hint" },
                  l.gegen + " ",
                  h(
                    "select",
                    {
                      onchange: function (e) {
                        gegen = e.target.value;
                        zeigeDiff();
                      },
                    },
                    h("option", { value: "aktuell" }, l.aktuell),
                    vs
                      .filter((v) => v.v !== sel)
                      .map(function (v) {
                        return h("option", { value: v.v, selected: gegen === v.v ? true : null }, zeit(v));
                      }),
                  ),
                )
              : null,
          ].filter(Boolean),
        );
      }
      baue();
      el.append(h("div", { class: "card" }, h("h2", null, l.titel), liste, out));
    },
  });
})();

/* ---------- Deck-Notizen / Deck notes ----------
   Speichern 800 ms nach der letzten Eingabe oder per Knopf. Notiztext nur per textContent/value. */
(function () {
  "use strict";
  const DM = window.DM;
  if (!DM || !DM.APP) return;
  const h = DM.h;
  const MAX = 8000;
  const TX = {
    de: {
      titel: "Notizen",
      leer: "Noch keine Notiz.",
      bearb: "Bearbeiten",
      fertig: "Fertig",
      speichern: "Speichern",
      hinweis: "Nur lokal gespeichert. Keine Adressen oder Telefonnummern.",
      ok: "Gespeichert.",
      busy: "Speichert ...",
      fehler: "Nicht gespeichert.",
      laden: "Notiz nicht erreichbar.",
      label: "Notiz zum Deck",
    },
    en: {
      titel: "Notes",
      leer: "No note yet.",
      bearb: "Edit",
      fertig: "Done",
      speichern: "Save",
      hinweis: "Stored locally only. No addresses or phone numbers.",
      ok: "Saved.",
      busy: "Saving ...",
      fehler: "Not saved.",
      laden: "Note not reachable.",
      label: "Deck note",
    },
  };
  const css = document.createElement("style");
  css.textContent =
    ".nz-t{white-space:pre-wrap;overflow-wrap:anywhere;min-height:96px;color:var(--text2);font:400 14px/20px var(--d)}" +
    ".nz-t:empty::before{content:attr(data-leer);color:var(--muted)}" +
    ".nz-a{display:block;width:100%;min-height:96px;margin:0;resize:vertical;font:400 14px/20px var(--d)}" +
    ".nz-f{display:flex;align-items:center;gap:12px;min-height:44px;margin-top:8px;flex-wrap:wrap}" +
    ".nz-f .hint{font-size:13px;font-variant-numeric:tabular-nums}.nz-s{margin-left:auto;min-width:8ch}";
  document.head.append(css);
  const q = encodeURIComponent;

  let offen = null; // {k, t}: offenes Feld, t = ungespeicherter Text oder null; die Seite zeichnet den Abschnitt oft neu

  DM.deckSlot("notiz", {
    order: 60,
    render: async function (d, el) {
      const l = TX[DM.lang()],
        modus = d.modus || DM.modus(),
        k = modus + "/" + d.id;
      let text = "",
        edit = false,
        timer = 0,
        gespeichert = "",
        lauf = 0,
        entwurf = false; // ungespeicherter Text im Feld bleibt beim Bearbeiten / unsaved text stays on re-edit
      const anzeige = h("div", { class: "nz-t", "data-leer": l.leer });
      const area = h("textarea", { class: "fld nz-a", maxlength: MAX, "aria-label": l.label });
      const zaehl = h("span", { class: "hint" });
      const stat = h("span", { class: "hint nz-s", "aria-live": "polite" });
      const bEdit = h("button", { type: "button", class: "lang", onclick: umschalten });
      const bSave = h("button", { type: "button", class: "lang", onclick: () => speichern() }, l.speichern);
      const fuss = h("div", { class: "nz-f" }, bEdit, bSave, zaehl, stat);
      async function speichern() {
        clearTimeout(timer);
        const mein = ++lauf,
          t = area.value;
        stat.textContent = l.busy;
        let r;
        try {
          r = await DM.api.post("/api/notiz", { deck: d.id, modus: modus, text: t });
        } catch {
          if (mein === lauf) stat.textContent = l.fehler;
          return;
        }
        if (mein !== lauf) return;
        if (r._http >= 400 || !r.ok) {
          stat.textContent = (r.fehler && DM.t(r.fehler)) || l.fehler;
          return;
        }
        gespeichert = t;
        text = t;
        if (offen && offen.k === k && offen.t === t) offen.t = null;
        if (area.value === t) entwurf = false;
        anzeige.textContent = t;
        stat.textContent = l.ok;
      }
      function zeichne() {
        anzeige.hidden = edit;
        area.hidden = !edit;
        bSave.hidden = !edit;
        zaehl.hidden = !edit;
        bEdit.textContent = edit ? l.fertig : l.bearb;
        zaehl.textContent = area.value.length + "/" + MAX;
      }
      function umschalten() {
        if (edit && area.value !== gespeichert) speichern();
        edit = !edit;
        if (edit && !entwurf) area.value = text;
        offen = edit ? { k: k, t: entwurf ? area.value : null } : null;
        zeichne();
        if (edit) area.focus();
      }
      area.addEventListener("input", function () {
        entwurf = true;
        offen = { k: k, t: area.value };
        zaehl.textContent = area.value.length + "/" + MAX;
        stat.textContent = "";
        clearTimeout(timer);
        timer = setTimeout(speichern, 800);
      });
      zeichne();
      bEdit.disabled = true; // erst nach dem Laden, sonst ueberschreibt Speichern eine ungelesene Notiz / else saving would overwrite an unread note
      // Geruest sofort, Text danach: kein Layoutsprung beim Neuzeichnen / skeleton first, text later: no layout shift on re-render
      el.append(
        h("div", { class: "card" }, h("h2", null, l.titel), anzeige, area, fuss, h("p", { class: "hint" }, l.hinweis)),
      );
      let j = null;
      try {
        j = await DM.api.get("/api/notiz?deck=" + q(d.id) + "&modus=" + q(modus));
      } catch {
        j = null;
      }
      if (!el.isConnected || DM.deck() !== d) return;
      if (!j || j._http >= 400) {
        stat.textContent = l.laden;
        return;
      }
      text = gespeichert = typeof j.text === "string" ? j.text : "";
      anzeige.textContent = text;
      bEdit.disabled = false;
      if (offen && offen.k === k) {
        entwurf = offen.t !== null && offen.t !== text;
        area.value = entwurf ? offen.t : text;
        edit = true;
        zeichne();
        // Neuzeichnen hat den Fokus verworfen: nur zurückholen, wenn er nirgends sonst liegt
        if (!document.activeElement || document.activeElement === document.body) area.focus({ preventScroll: true });
      }
    },
  });
})();
