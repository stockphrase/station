"use strict";
/* The tracker editor: every tracker in a list you can reorder by dragging,
   and a form for the selected one that changes with its type. Saving writes
   trackers.yaml; renaming a tracker or a field also renames it in every
   entry. Uses h(), api() and friends from app.js. */

const ted = { list: [], colors: [], error: null, sel: null, draft: null, orig: null,
              fieldOrig: [], dirty: false, idTouched: false, note: "", problem: "" };

const TYPE_INFO = {
  checkbox: ["Checkbox", "Yes or no each day, like meditation."],
  number: ["Number", "A measurement with a unit, like weight or hours of sleep."],
  scale: ["Scale", "A rating between two numbers, like mood from 1 to 10."],
  counter: ["Counter", "A tally you add to through the day, like cups of coffee."],
  choice: ["Choice", "One option from a list you set, like where you worked."],
  text: ["Text", "One line of text each day, like a subject, a place or a word for the day."],
  list: ["List", "Any number of items each day, like books, articles or links."],
  files: ["Files", "Photos and documents attached to the day, copied into an attachments folder."],
  composite: ["Sessions", "Entries with several fields each, like exercise with its type and duration."],
  computed: ["Counted", "Worked out from your writing; there's nothing to log by hand."],
};

// Load the trackers from the server and draw the tracker editor.
async function showTrackers() {
  const { data } = await api("GET", "trackers");
  ted.list = data.trackers;
  ted.colors = data.tracker_colors;
  ted.error = data.trackers_error;
  if (!ted.sel || (ted.sel !== "__new__" && !ted.list.find((t) => t.id === ted.sel))) {
    selectTracker(ted.list[0] ? ted.list[0].id : "__new__", true);
  }
  renderTrackers();
}

// Start editing a tracker (or a new one); refused, returning "kept", if there are unsaved
// changes.
function selectTracker(id, force = false) {
  if (ted.dirty && !force && id !== ted.sel) {
    ted.problem = "Save or discard your changes first.";
    renderActions();
    return "kept";
  }
  ted.sel = id;
  ted.problem = "";
  ted.dirty = false;
  ted.merges = {};
  if (id === "__new__") {
    ted.orig = null;
    ted.draft = { id: "", name: "", type: "checkbox" };
    ted.idTouched = false;
    ted.fieldOrig = [];
  } else {
    const t = ted.list.find((x) => x.id === id);
    ted.orig = id;
    ted.draft = JSON.parse(JSON.stringify(t));
    ted.fieldOrig = (ted.draft.fields || []).map((f) => f.id);
    ted.idTouched = true;
  }
}

// Make a name usable in notes: "Sleep hours" → "sleep_hours".
function slug(name) {
  let s = name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  if (s && !/^[a-z]/.test(s)) s = "t_" + s;
  return s.slice(0, 40);
}

// Apply an edit to the tracker being edited. Typing redraws only what depends
// on it (the title, the preview, the Save area); choices that change the form's
// shape redraw the form. The list on the left is never redrawn by an edit, so a
// click can't land on the wrong tracker.
function change(fn, { redraw = "form" } = {}) {
  if (ted.typing) { redraw = "none"; ted.typing = false; }
  fn(ted.draft);
  ted.dirty = true;
  ted.note = "";
  ted.problem = "";
  if (redraw === "form") renderTrackerFormInPlace();
  else refreshFormBits();
}

// After typing, update only what depends on it: the title, the preview, the Save area and the
// colours.
function refreshFormBits() {
  const d = ted.draft;
  const title = document.getElementById("trk-title");
  if (title) title.textContent = ted.orig === null ? "New tracker" : d.name || "Untitled";
  const pre = document.getElementById("trk-preview");
  if (pre) pre.textContent = preview(d);
  const newRow = document.querySelector(".trk-row.new .trk-row-name");
  if (newRow) newRow.textContent = d.name || "New tracker";
  renderActions();
  renderSwatches();
}

// ---- the page -----------------------------------------------------------------

function renderTrackers() {
  const root = document.getElementById("trk");
  const focusId = document.activeElement && document.activeElement.id;
  const caret = document.activeElement && "selectionStart" in document.activeElement
    ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
  root.replaceChildren(h("div", { class: "trk-inner" },
    h("header", { class: "dash-head" },
      h("div", {},
        h("h1", {}, "Trackers"),
        h("p", { class: "muted" }, "Saved in trackers.yaml in your journal folder. Drag to change the order.")),
      h("button", { class: "primary-btn", onclick: () => { if (selectTracker("__new__") !== "kept") renderTrackers(); } }, "New tracker")),
    ted.error ? h("div", { class: "banner", role: "alert" }, h("p", {}, ted.error)) : null,
    h("div", { class: "trk-grid" }, h("div", { id: "trk-list-wrap" }, renderTrackerList()),
      h("div", { id: "trk-form-wrap" }, renderTrackerForm()))));
  if (focusId) {
    const el = document.getElementById(focusId);
    if (el) {
      el.focus();
      if (caret && "setSelectionRange" in el) try { el.setSelectionRange(caret[0], caret[1]); } catch { /* not a text box */ }
    }
  }
}

// Redraw the form on the right (but not the list), keeping the cursor where it was.
function renderTrackerFormInPlace() {
  const wrap = document.getElementById("trk-form-wrap");
  if (!wrap) return renderTrackers();
  const focusId = document.activeElement && document.activeElement.id;
  const caret = document.activeElement && "selectionStart" in document.activeElement
    ? [document.activeElement.selectionStart, document.activeElement.selectionEnd] : null;
  wrap.replaceChildren(renderTrackerForm());
  const newRow = document.querySelector(".trk-row.new .trk-row-name");
  if (newRow) newRow.textContent = ted.draft.name || "New tracker";
  if (focusId) {
    const el = document.getElementById(focusId);
    if (el) {
      el.focus();
      if (caret && "setSelectionRange" in el) try { el.setSelectionRange(caret[0], caret[1]); } catch { /* not a text box */ }
    }
  }
}

// The list of trackers on the left, with retired ones below.
function renderTrackerList() {
  const active = ted.list.filter((t) => !t.retired), retired = ted.list.filter((t) => t.retired);
  const row = (t) => h("li", {
      class: "trk-row" + (t.id === ted.sel ? " sel" : ""), tabindex: "0", "data-id": t.id,
      role: "option", "aria-selected": String(t.id === ted.sel),
      title: "Drag by ⠿ to reorder, or press Alt+↑ / Alt+↓",
      onclick: () => { if (ted.saving || t.id === ted.sel) return; if (selectTracker(t.id) !== "kept") renderTrackers(); },
      ondragend: (e) => { e.currentTarget.draggable = false; },
      onkeydown: (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); if (selectTracker(t.id) !== "kept") renderTrackers(); }
        if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); moveTracker(t.id, e.key === "ArrowUp" ? -1 : 1); }
      },
      ondragstart: (e) => { e.dataTransfer.setData("text/plain", t.id); e.dataTransfer.effectAllowed = "move"; },
      ondragover: (e) => { e.preventDefault(); e.currentTarget.classList.add("drop"); },
      ondragleave: (e) => e.currentTarget.classList.remove("drop"),
      ondrop: (e) => { e.preventDefault(); e.currentTarget.classList.remove("drop"); dropTracker(e.dataTransfer.getData("text/plain"), t.id); },
    },
    h("span", { class: "trk-grip", "aria-hidden": "true", title: "Drag to reorder",
      onmousedown: (e) => { e.currentTarget.closest(".trk-row").draggable = true; },
      onmouseup: (e) => { e.currentTarget.closest(".trk-row").draggable = false; } }, "⠿"),
    h("span", { class: "trk-row-name" },
      h("span", { class: "trk-dot", style: t.color ? `background: ${t.color}` : "" }), t.name),
    h("span", { class: "trk-row-type" }, TYPE_INFO[t.type][0]),
    h("span", { class: "trk-row-days" }, t.days ? `${t.days} days` : ""));
  return h("section", { class: "card trk-list", "aria-label": "Your trackers" },
    h("ul", { role: "listbox", "aria-label": "Trackers" }, ...active.map(row),
      ted.sel === "__new__" ? h("li", { class: "trk-row sel new" }, h("span", { class: "trk-grip" }), h("span", { class: "trk-row-name" }, ted.draft.name || "New tracker")) : null),
    retired.length ? h("p", { class: "card-title trk-retired" }, "Retired") : null,
    retired.length ? h("ul", { role: "listbox", "aria-label": "Retired trackers" }, ...retired.map(row)) : null);
}

// Move a tracker one place up (-1) or down (+1) in the list.
async function moveTracker(id, dir) {
  const ids = ted.list.map((t) => t.id), i = ids.indexOf(id), j = i + dir;
  if (j < 0 || j >= ids.length) return;
  [ids[i], ids[j]] = [ids[j], ids[i]];
  await saveOrder(ids);
  document.querySelector(`.trk-row[data-id="${id}"]`)?.focus();
}

// Put a dragged tracker where it was dropped.
async function dropTracker(id, onto) {
  if (!id || id === onto) return;
  const ids = ted.list.map((t) => t.id).filter((x) => x !== id);
  ids.splice(ids.indexOf(onto), 0, id);
  await saveOrder(ids);
}

// Save the trackers' new order.
async function saveOrder(ids) {
  try {
    const { data } = await api("PUT", "trackers/order", { ids });
    ted.list = data.trackers;
    await refreshAppTrackers();
    renderTrackers();
  } catch (e) { ted.problem = e.message; renderTrackers(); }
}

// ---- the form -------------------------------------------------------------------

function field(label, control, hint) {
  return h("label", { class: "trk-field" }, h("span", { class: "trk-label" }, label), control,
    hint ? h("span", { class: "trk-hint" }, hint) : null);
}

// A text box for the form, calling onChange with what's typed.
function textIn(id, value, onChange, attrs = {}) {
  return h("input", { class: "text-in", id, type: "text", value: value ?? "", ...attrs,
    oninput: (e) => onChange(e.target.value) });
}

// A number box for the form, calling onChange with the number (or nothing, if it's emptied).
function numIn(id, value, onChange, attrs = {}) {
  return h("input", { class: "text-in", id, type: "number", step: "any", value: value ?? "", ...attrs,
    oninput: (e) => onChange(e.target.value === "" ? undefined : Number(e.target.value)) });
}

// Edits made by typing in a text or number box don't redraw the form.
document.addEventListener("input", (e) => {
  if (e.target.closest && e.target.closest("#trk-form-wrap")
      && e.target.matches("input[type=text], input[type=number], textarea")) ted.typing = true;
}, true);
document.addEventListener("input", () => { ted.typing = false; });   // after the box's own handler

function renderTrackerForm() {
  const d = ted.draft, isNew = ted.orig === null;
  const orig = ted.list.find((t) => t.id === ted.orig);
  const parts = [];

  parts.push(h("div", { class: "trk-pair" },
    field("Name", textIn("te-name", d.name, (v) => change((x) => {
      x.name = v;
      if (!ted.idTouched) x.id = slug(v);
    }), { placeholder: "Sleep" })),
    field("Tile label", textIn("te-label", d.label, (v) => change((x) => { x.label = v || undefined; }),
      { placeholder: d.name || "One word" }), "The word under its number on the dashboard.")));

  parts.push(h("div", { class: "trk-pair" },
    field("Name in your notes", textIn("te-id", d.id, (v) => change((x) => { x.id = v.trim(); ted.idTouched = true; }),
      { class: "text-in mono", spellcheck: "false", placeholder: "sleep" }),
      isNew ? "Lowercase letters, numbers and underscores."
        : `Changing it renames it in ${orig && orig.days ? `all ${orig.days} entries that use it` : "every entry"}.`),
    isNew
      ? field("Type", h("select", { class: "select-in", id: "te-type", onchange: (e) => change((x) => {
          const keep = { id: x.id, name: x.name, label: x.label, color: x.color };
          Object.keys(x).forEach((k) => delete x[k]);
          Object.assign(x, keep, { type: e.target.value }, defaultsFor(e.target.value));
          ted.fieldOrig = (x.fields || []).map(() => null);
        }) }, ...Object.entries(TYPE_INFO).filter(([k]) => k !== "computed")
            .map(([k, [label]]) => h("option", { value: k, selected: k === d.type }, label))), TYPE_INFO[d.type][1])
      : field("Type", h("div", { class: "trk-static" }, TYPE_INFO[d.type][0]),
          "A tracker’s type can’t change. To change it, retire this one and make a new one.")));

  parts.push(...typeFields(d));
  const goal = goalField(d);
  if (goal) parts.push(goal);
  parts.push(colorPicker(d));
  parts.push(h("label", { class: "check trk-check" },
    h("input", { type: "checkbox", id: "te-dash", checked: d.dashboard !== false,
      onchange: (e) => change((x) => { if (e.target.checked) delete x.dashboard; else x.dashboard = false; }) }),
    "Show on the dashboard"));
  parts.push(h("div", { class: "trk-preview" },
    h("span", { class: "trk-label" }, "Saved in your notes as"),
    h("pre", { class: "mono", id: "trk-preview" }, preview(d))));
  parts.push(h("div", { class: "trk-actions", id: "trk-actions" }, ...actionButtons()));

  return h("section", { class: "card trk-form", "aria-label": isNew ? "New tracker" : `Edit ${d.name}` },
    h("h2", { class: "detail-name", id: "trk-title" }, isNew ? "New tracker" : d.name || "Untitled"), ...parts);
}

// The buttons along the bottom of the form: Retire, Discard, Save, and a message.
function actionButtons() {
  const d = ted.draft, isNew = ted.orig === null;
  const msg = ted.saving ? "Saving…" : ted.problem || ted.note;
  return [
    !isNew ? h("button", { class: "text-btn", disabled: ted.saving, onclick: () => retireToggle() }, d.retired ? "Restore" : "Retire") : null,
    h("span", { class: "trk-msg" + (ted.problem ? " bad" : ""), role: "status", "aria-live": "polite" }, msg),
    ted.dirty && !ted.saving ? h("button", { class: "text-btn", onclick: () => { selectTracker(ted.orig ?? "__new__", true); renderTrackers(); } }, "Discard") : null,
    h("button", { class: "primary-btn", disabled: ted.saving, onclick: saveTracker }, isNew ? "Add tracker" : "Save")];
}

// Redraw just the buttons along the bottom of the form.
function renderActions() {
  const bar = document.getElementById("trk-actions");
  if (bar) bar.replaceChildren(...actionButtons().filter(Boolean));
}

// Starting settings for a new tracker of a type (a range for a scale, fields for sessions …).
function defaultsFor(type) {
  if (type === "scale") return { min: 1, max: 10 };
  if (type === "choice") return { options: [] };
  if (type === "composite") return { fields: [{ id: "type", type: "choice", options: [] }, { id: "duration", type: "number", unit: "min" }],
                                     square: { field: "duration" } };
  return {};
}

// The part of the form that depends on the tracker's type.
function typeFields(d) {
  const out = [];
  if (d.type === "number") {
    out.push(h("div", { class: "trk-pair" },
      field("Unit", textIn("te-unit", d.unit, (v) => change((x) => { x.unit = v || undefined; }), { placeholder: "lb, hours, km" })),
      field("Decimal places", numIn("te-dec", d.decimals, (v) => change((x) => { x.decimals = v === undefined ? undefined : Math.max(0, Math.min(4, Math.round(v))); }),
        { min: 0, max: 4, step: 1, placeholder: "as typed" }))));
  } else if (d.type === "scale") {
    out.push(h("div", { class: "trk-pair" },
      field("Lowest", numIn("te-min", d.min, (v) => change((x) => { x.min = v; }))),
      field("Highest", numIn("te-max", d.max, (v) => change((x) => { x.max = v; })))));
    out.push(h("div", { class: "trk-pair" },
      field("Label for the lowest", textIn("te-low", d.low_label, (v) => change((x) => { x.low_label = v || undefined; }), { placeholder: "Rough" })),
      field("Label for the highest", textIn("te-high", d.high_label, (v) => change((x) => { x.high_label = v || undefined; }), { placeholder: "Great" }))));
  } else if (d.type === "counter") {
    const sq = d.square || {}, style = sq.style || "more";
    out.push(h("div", { class: "trk-pair" },
      field("Squares", h("select", { class: "select-in", id: "te-style", onchange: (e) => change((x) => {
          x.square = { ...(x.square || {}), style: e.target.value };
          if (e.target.value !== "limit") delete x.square.limit;
          else x.square.limit = x.square.limit ?? 2;
        }) },
        h("option", { value: "more", selected: style === "more" }, "Brighter for more"),
        h("option", { value: "zero", selected: style === "zero" }, "Highlight days with none"),
        h("option", { value: "limit", selected: style === "limit" }, "Within a limit, or over it"))),
      style === "limit" ? field("Limit", numIn("te-limit", sq.limit, (v) => change((x) => { x.square.limit = v; }), { min: 0, step: 1 })) : h("span")));
  } else if (d.type === "choice") {
    out.push(field("Options, one per line",
      h("textarea", { class: "text-in trk-area", id: "te-options", rows: Math.max(3, (d.options || []).length + 1),
        oninput: (e) => change((x) => { x.options = e.target.value.split("\n").map((o) => o.trim()).filter(Boolean); }) },
        (d.options || []).join("\n"))));
  } else if (d.type === "composite") {
    out.push(fieldsEditor(d));
  } else {
    out.push(h("p", { class: "trk-hint" }, TYPE_INFO[d.type][1]));
  }
  return out;
}

// An optional goal for trackers that count something: "at least 4 per week" or "at most 6 per
// month". Sessions and checkboxes count days; counters and words add up.
const GOAL_TYPES = ["checkbox", "counter", "composite", "computed"];
function goalField(d) {
  if (!GOAL_TYPES.includes(d.type)) return null;
  const g = d.goal || {};
  const kind = g.at_least !== undefined ? "at_least" : g.at_most !== undefined ? "at_most" : "";
  const counts = d.type === "checkbox" || d.type === "composite" ? "Counts the days with something logged." : "Adds up what’s logged.";
  const setGoal = (fn) => change((x) => {
    const cur = x.goal || {};
    const k = cur.at_least !== undefined ? "at_least" : cur.at_most !== undefined ? "at_most" : "";
    const next = fn(k, cur);
    if (next) x.goal = next; else delete x.goal;
  });
  return field("Goal", h("div", { class: "trk-goal" },
    h("select", { class: "select-in", id: "te-goal-kind", "aria-label": "Kind of goal", onchange: (e) => setGoal((k, cur) =>
        e.target.value ? { [e.target.value]: cur[k] ?? 1, per: cur.per || "week" } : null) },
      h("option", { value: "", selected: !kind }, "No goal"),
      h("option", { value: "at_least", selected: kind === "at_least" }, "At least"),
      h("option", { value: "at_most", selected: kind === "at_most" }, "At most")),
    kind ? numIn("te-goal-n", g[kind], (v) => setGoal((k, cur) => ({ ...cur, [k]: v })), { min: 0, "aria-label": "Goal" }) : null,
    kind ? h("select", { class: "select-in", id: "te-goal-per", "aria-label": "Per week or month",
        onchange: (e) => setGoal((k, cur) => ({ ...cur, per: e.target.value })) },
      h("option", { value: "day", selected: g.per === "day" }, "per day"),
      h("option", { value: "week", selected: g.per !== "month" && g.per !== "day" }, "per week"),
      h("option", { value: "month", selected: g.per === "month" }, "per month")) : null),
    kind ? counts + " Shown on the tile for " + (g.per === "day" ? "today" : "the current " + (g.per === "month" ? "month" : "week")) + "." : "");
}

// The table of a session tracker's fields, with fields found only in the notes below it.
function fieldsEditor(d) {
  const fs = d.fields || [];
  const numeric = fs.filter((f) => f.type === "number");
  const move = (i, dir) => change((x) => {
    const j = i + dir;
    if (j < 0 || j >= x.fields.length) return;
    [x.fields[i], x.fields[j]] = [x.fields[j], x.fields[i]];
    [ted.fieldOrig[i], ted.fieldOrig[j]] = [ted.fieldOrig[j], ted.fieldOrig[i]];
  });
  const rows = fs.map((f, i) => h("div", { class: "fld-row" },
    h("input", { class: "text-in mono", id: `te-f${i}-id`, value: f.id, "aria-label": `Field ${i + 1} name`, spellcheck: "false",
      oninput: (e) => change((x) => {
        const was = x.fields[i].id, now = e.target.value.trim();
        x.fields[i].id = now;
        if (x.square && x.square.field === was) x.square.field = now;
      }) }),
    h("select", { class: "select-in", id: `te-f${i}-type`, "aria-label": `Field ${i + 1} kind`,
      onchange: (e) => change((x) => {
        x.fields[i].type = e.target.value;
        if (e.target.value !== "number") delete x.fields[i].unit;
        if (e.target.value === "choice") x.fields[i].options = x.fields[i].options || []; else delete x.fields[i].options;
        if (x.square && x.square.field === x.fields[i].id && e.target.value !== "number") delete x.square.field;
      }) },
      ...[["text", "Text"], ["number", "Number"], ["choice", "Choice"]].map(([k, l]) => h("option", { value: k, selected: f.type === k }, l))),
    f.type === "number"
      ? h("input", { class: "text-in", id: `te-f${i}-unit`, value: f.unit || "", placeholder: "unit", "aria-label": `Field ${i + 1} unit`,
          oninput: (e) => change((x) => { x.fields[i].unit = e.target.value || undefined; }) })
      : f.type === "choice"
        ? h("input", { class: "text-in", id: `te-f${i}-opts`, value: (f.options || []).join(", "), placeholder: "walk, run, bike",
            "aria-label": `Field ${i + 1} options, separated by commas`,
            oninput: (e) => change((x) => { x.fields[i].options = e.target.value.split(",").map((o) => o.trim()).filter(Boolean); }) })
        : h("span", { class: "trk-hint" }, "Free text"),
    h("span", { class: "fld-btns" },
      h("button", { class: "ghost-btn", "aria-label": `Move ${f.id} up`, html: "↑", onclick: () => move(i, -1) }),
      h("button", { class: "ghost-btn", "aria-label": `Move ${f.id} down`, html: "↓", onclick: () => move(i, 1) }),
      h("button", { class: "ghost-btn", "aria-label": `Remove ${f.id}`, html: ICONS.x, onclick: () => change((x) => {
        const gone = x.fields.splice(i, 1)[0];
        ted.fieldOrig.splice(i, 1);
        if (x.square && x.square.field === gone.id) delete x.square.field;
      }) }))));
  // Fields in your notes that this tracker doesn't list, e.g. one taken off earlier.
  const orig = ted.list.find((t) => t.id === ted.orig);
  const pending = new Set(Object.keys(ted.merges || {}));
  const unlisted = Object.entries((orig && orig.unlisted_fields) || {})
    .filter(([k]) => !fs.some((f) => f.id === k) && !ted.fieldOrig.includes(k));
  const extra = unlisted.length ? h("div", { class: "fld-extra" },
    h("span", { class: "trk-label" }, "Also in your notes"),
    ...unlisted.map(([k, n]) => h("div", { class: "fld-extra-row" },
      h("span", {}, h("code", { class: "mono" }, k), h("span", { class: "muted" }, ` in ${n} session${n === 1 ? "" : "s"}`)),
      pending.has(k)
        ? h("span", { class: "trk-hint" }, `merges into ${ted.merges[k]} when you save`,
            h("button", { class: "link-btn", onclick: () => change(() => { delete ted.merges[k]; }) }, "undo"))
        : h("span", { class: "fld-extra-actions" },
            h("button", { class: "text-btn", onclick: () => change((x) => {
              (x.fields = x.fields || []).push({ id: k, type: "text" });
              ted.fieldOrig.push(k);
            }) }, "Add as a field"),
            fs.length ? h("select", { class: "select-in", "aria-label": `Merge ${k} into`, onchange: (e) => {
                if (!e.target.value) return;
                change(() => { ted.merges = { ...(ted.merges || {}), [k]: e.target.value }; });
              } },
              h("option", { value: "" }, "Merge into…"),
              ...fs.filter((f) => f.type === "text").concat(fs.filter((f) => f.type !== "text"))
                .map((f) => h("option", { value: f.id }, f.id))) : null)))) : null;
  return h("div", { class: "trk-field" },
    h("span", { class: "trk-label" }, "Fields of each session"),
    h("div", { class: "fld-list" }, ...rows),
    extra,
    h("button", { class: "text-btn add-btn", html: ICONS.plus + "<span>Add field</span>", onclick: () => change((x) => {
      let n = 1, id = "field";
      while ((x.fields || []).some((f) => f.id === id)) id = `field_${++n}`;
      (x.fields = x.fields || []).push({ id, type: "text" });
      ted.fieldOrig.push(null);
    }) }),
    h("span", { class: "trk-hint" }, "Removing a field hides it; values already logged stay in your notes. Renaming one renames it in every session."),
    h("div", { class: "trk-pair", style: "margin-top: 10px" },
      field("Squares show", h("select", { class: "select-in", id: "te-sqfield", onchange: (e) => change((x) => {
          x.square = { ...(x.square || {}) };
          if (e.target.value) x.square.field = e.target.value; else delete x.square.field;
          delete x.square.thresholds;
        }) },
        h("option", { value: "", selected: !(d.square && d.square.field) }, "How many sessions"),
        ...numeric.map((f) => h("option", { value: f.id, selected: d.square && d.square.field === f.id },
          `Total ${f.id}${f.unit ? ` (${f.unit})` : ""}`))),
        "What makes a day’s square brighter."), h("span")));
}

// The colour section: the swatches and the colour-code box.
function colorPicker(d) {
  const current = (d.color || "").toUpperCase();
  const setColour = (v, fromBox) => {
    const hex = v.trim().toUpperCase();
    if (/^#[0-9A-F]{6}$/.test(hex) || /^#[0-9A-F]{3}$/.test(hex)) {
      change((x) => { x.color = hex; }, { redraw: "none" });
      if (!fromBox) { const box = document.getElementById("te-hex"); if (box) box.value = hex; }
    }
  };
  const code = h("input", { class: "text-in mono hex-in", id: "te-hex", type: "text", value: current, placeholder: "#4FA3D1",
    maxlength: 7, spellcheck: "false", "aria-label": "Colour code",
    oninput: (e) => { ted.typing = false; setColour(e.target.value, true); },
    onkeydown: (e) => { if (e.key === "Enter") e.preventDefault(); } });
  ted.setColour = setColour;
  return h("div", { class: "trk-field" },
    h("span", { class: "trk-label" }, "Colour of its squares"),
    h("div", { class: "swatches" }, h("span", { id: "trk-swatches", class: "swatch-set" }, ...swatchButtons()), code));
}

// The colour swatches: the theme's, the theme's colours, and the rainbow one for any colour.
function swatchButtons() {
  const current = (ted.draft.color || "").toUpperCase();
  const palette = ted.colors.map((c) => c.toUpperCase());
  const swatch = (c, label) => h("button", {
    class: "swatch" + ((current || null) === c ? " on" : ""), "aria-label": label, title: label, "aria-pressed": String((current || null) === c),
    style: c ? `background: ${c}` : "",
    onclick: () => {
      change((x) => { if (c) x.color = c; else delete x.color; }, { redraw: "none" });
      const box = document.getElementById("te-hex"); if (box) box.value = c || "";
    } },
    c ? null : "Aa");
  const custom = current && !palette.includes(current) ? current : "";
  const chooser = h("label", { class: "swatch swatch-custom" + (custom ? " on" : ""), title: "Choose any colour",
      style: custom ? `background: ${custom}` : "" },
    custom ? null : h("span", { "aria-hidden": "true" }, "+"),
    h("input", { type: "color", value: custom || current || "#888888", "aria-label": "Choose any colour",
      onchange: (e) => ted.setColour(e.target.value, false) }));
  return [swatch(null, "The theme’s colours"), ...palette.map((c, i) => swatch(c, `Colour ${i + 1}`)), chooser];
}

// Redraw just the swatches, to show which is chosen.
function renderSwatches() {
  const set = document.getElementById("trk-swatches");
  if (set) set.replaceChildren(...swatchButtons());
}

// An example of how the tracker's values are written in a note.
function preview(d) {
  const id = d.id || "name";
  switch (d.type) {
    case "checkbox": return `${id}: true`;
    case "number": return `${id}: 7.5`;
    case "scale": return `${id}: ${Math.round(((d.min ?? 1) + (d.max ?? 10)) / 2)}`;
    case "counter": return `${id}: 2`;
    case "choice": return `${id}: ${(d.options || [])[0] || "option"}`;
    case "text": return `${id}: Birthday dinner`;
    case "list": return `${id}:\n- First item\n- Second item`;
    case "files": return `${id}:\n- '[[attachments/2026/12/photo.jpg]]'`;
    case "computed": return "(counted from your writing; not saved)";
    case "composite": {
      const fs = d.fields || [];
      if (!fs.length) return `${id}: []`;
      return `${id}:\n` + fs.map((f, i) => `${i ? "  " : "- "}${f.id}: ${f.type === "number" ? 30 : f.type === "choice" ? ((f.options || [])[0] || "option") : "some text"}`).join("\n");
    }
  }
  return "";
}

// ---- saving -----------------------------------------------------------------------

function cleaned(d) {
  const out = {};
  for (const [k, v] of Object.entries(d)) {
    if (v === undefined || v === null || v === "" || ["days", "input", "short"].includes(k)) continue;
    out[k] = v;
  }
  if (out.square && !Object.keys(out.square).length) delete out.square;
  return out;
}

// Check the form, then send the tracker to the server to be saved.
async function saveTracker() {
  const d = ted.draft;
  if (!d.name || !d.name.trim()) { ted.problem = "Give it a name."; return renderActions(); }
  if (!/^[a-z][a-z0-9_]*$/.test(d.id || "")) {
    ted.problem = "The name in your notes must start with a letter and use only lowercase letters, numbers and underscores.";
    return renderActions();
  }
  const renames = { ...(ted.merges || {}) };
  (d.fields || []).forEach((f, i) => { const o = ted.fieldOrig[i]; if (o && o !== f.id) renames[o] = f.id; });
  const ids = (d.fields || []).map((f) => f.id);
  const twice = ids.find((x, i) => ids.indexOf(x) !== i);
  if (twice) { ted.problem = `Two fields are both called “${twice}”. Give each a different name.`; return renderActions(); }
  if (ted.saving) return;
  ted.saving = true;
  renderActions();
  try {
    const { data } = await api("PUT", "trackers/save", { tracker: cleaned(d), original_id: ted.orig, field_renames: renames });
    ted.list = data.trackers;
    ted.dirty = false;
    ted.merges = {};
    selectTracker(data.id, true);
    ted.note = data.changed ? `Saved, and updated ${data.changed} ${data.changed === 1 ? "entry" : "entries"}.` : "Saved.";
    ted.saving = false;
    await refreshAppTrackers();
    renderTrackers();
  } catch (e) {
    ted.saving = false;
    ted.problem = e.message.replace(/^[a-z_]+: /, "");
    renderActions();
  }
}

// Retire the tracker (or bring it back) and save.
async function retireToggle() {
  if (ted.dirty) { ted.problem = "Save or discard your changes first."; return renderActions(); }
  ted.draft.retired = !ted.draft.retired;
  if (!ted.draft.retired) delete ted.draft.retired;
  await saveTracker();
  ted.note = ted.list.find((t) => t.id === ted.sel)?.retired
    ? "Retired. It’s hidden now, and everything logged for it stays in your notes."
    : "Restored.";
  renderTrackers();
}

// The journal's tracker panel and the dashboard follow the new trackers.
async function refreshAppTrackers() {
  const { data } = await api("GET", "bootstrap");
  state.trackers = data.trackers;
  dash.data = null;
}
