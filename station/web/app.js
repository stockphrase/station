"use strict";
/* The main script of Station's page: the Journal (writing area and tracker
   panel), saving, Settings, and the helpers every other script uses.

   How the page's scripts fit together: index.html loads them one after
   another (menu.js, editor.js, dashboard.js, trackers.js, todos.js, search.js,
   tree.js, then this one). They aren't modules: each one's top-level
   functions and variables are shared by all of them. So dashboard.js can call
   h() and api(), which are defined here, and this file can call showDashboard(),
   which is defined there. start(), at the very bottom, runs when the page opens.

   The page never touches files itself. It asks Station's server for what it
   needs with api("GET", "day/2026-12-25") and sends changes back with
   api("PUT", …); the server reads and writes the notes. "use strict" (above)
   makes JavaScript report some common mistakes instead of ignoring them. */

// The secret that proves requests come from this page (see server.py's _token_ok).
const TOKEN = document.querySelector('meta[name="station-token"]').content;
// Shorthand for finding one element on the page by its CSS selector, like $("#status").
const $ = (sel) => document.querySelector(sel);

const ICONS = {
  left: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 3 5 8l5 5"/></svg>',
  right: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m6 3 5 5-5 5"/></svg>',
  x: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>',
  collapse: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 2.5 8 6l3.5-3.5"/><path d="M4.5 13.5 8 10l3.5 3.5"/></svg>',
  link: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M6.5 9.5l3-3"/><path d="M7 4.5l1.2-1.2a2.6 2.6 0 0 1 3.7 3.7L10.7 8.2"/><path d="M9 11.5l-1.2 1.2a2.6 2.6 0 0 1-3.7-3.7L5.3 7.8"/></svg>',
  plus: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>',
  minus: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M3 8h10"/></svg>',
  settings: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M2.5 4.5h6M12 4.5h1.5M2.5 11.5h1.5M7.5 11.5h6"/><circle cx="10.2" cy="4.5" r="1.7"/><circle cx="5.8" cy="11.5" r="1.7"/></svg>',
};

// Everything about the day being edited, kept in one place.
const state = {
  trackers: [],
  settings: {},
  themes: {},
  today: null,
  date: null,       // "YYYY-MM-DD" being shown
  values: {},       // tracker id -> value, as edited here
  body: "",
  mtime: null,      // file version we last read or wrote
  version: 0,       // bumps on every local edit
  savedVersion: 0,
  saving: null,     // promise of the save in flight
  timer: null,
  errors: {},
  openSession: null, // {tracker, index|null}
  editItem: null,    // {tracker, index} of a list item being edited
};

// ---- helpers ------------------------------------------------------------------

// Make a page element. h("a", { href: "#/", class: "x" }, "text") makes
// <a href="#/" class="x">text</a>. Attributes starting with "on" become event
// handlers (onclick: …), "html" sets raw HTML (only ever used for fixed icons,
// never for anything from a note), and children can be text or other elements.
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// Ask Station's server something: send a request to /api/… with the secret token, and read the
// JSON answer.
async function api(method, path, body, opts = {}) {
  const res = await fetch("/api/" + path, {
    method,
    headers: { "X-Station-Token": TOKEN, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    keepalive: !!opts.keepalive,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty */ }
  if (!res.ok && res.status !== 409) {
    throw new Error((data && data.error) || `the app answered ${res.status}`);
  }
  return { status: res.status, data };
}

// Turn "2026-12-25" into a JavaScript date (at midnight, local time).
function parseDate(s) {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}
// Turn a JavaScript date into "2026-12-25".
function isoDate(dt) {
  const p = (n) => String(n).padStart(2, "0");
  return `${dt.getFullYear()}-${p(dt.getMonth() + 1)}-${p(dt.getDate())}`;
}
// The date some number of days before or after another, both as "2026-12-25".
function shift(s, days) {
  const dt = parseDate(s);
  dt.setDate(dt.getDate() + days);
  return isoDate(dt);
}
// A number for display: 7 rather than 7.0, and at most two decimals.
function fmtNum(v) {
  return typeof v === "number" ? (Number.isInteger(v) ? String(v) : String(+v.toFixed(2))) : String(v);
}

// Show a short message at the top right (in red if it's a problem).
function setStatus(text, isError = false) {
  const el = $("#status");
  el.textContent = text;
  el.classList.toggle("error", isError);
}


let editor = null;  // the writing area, from editor.js

// ---- loading a day ------------------------------------------------------------

// #/ is the dashboard; #/today and #/day/2026-12-25 are the journal.
function currentRoute() {
  const m = location.hash.match(/^#\/day\/(\d{4}-\d{2}-\d{2})$/);
  if (m) return { view: "journal", date: m[1] };
  if (location.hash === "#/today") return { view: "journal", date: state.today };
  if (location.hash === "#/trackers") return { view: "trackers" };
  if (location.hash === "#/todos") return { view: "todos" };
  const sq = location.hash.match(/^#\/search(?:\?q=(.*))?$/);
  if (sq) return { view: "search", q: decodeURIComponent((sq[1] || "").replace(/\+/g, " ")) };
  return { view: "dash" };  // #/ and #/tracker/<id>
}

// Show whichever page the address (#/…) asks for: dashboard, a day, todos, trackers or search.
async function route() {
  const r = currentRoute();
  if (r.view === "journal") {
    setView("journal");
    await showDay(r.date);
  } else if (r.view === "trackers") {
    await flush();
    setView("trackers");
    await showTrackers();
  } else if (r.view === "todos") {
    await flush();
    setView("todos");
    await showTodoPage();
  } else if (r.view === "search") {
    await flush();
    setView("search");
    await showSearch(r.q);
  } else {
    await flush();
    setView("dash");
    await showDashboard();
  }
}

// Show one of the main pages and hide the others, and mark its tab.
function setView(view) {
  state.view = view;
  $("#dash").hidden = view !== "dash";
  $("#trk").hidden = view !== "trackers";
  $("#todo-page").hidden = view !== "todos";
  $("#search-page").hidden = view !== "search";
  $("#tab-search").toggleAttribute("aria-current", view === "search");
  $("#tab-todos").toggleAttribute("aria-current", view === "todos");
  $("#day").hidden = view !== "journal";
  document.querySelector(".daynav").hidden = view !== "journal";
  $("#tab-dash").toggleAttribute("aria-current", view === "dash");
  $("#tab-journal").toggleAttribute("aria-current", view === "journal");
  if (view !== "journal") {
    $("#conflict").hidden = true;
    setStatus("");
    document.title = { trackers: "Trackers · Station", todos: "Todos · Station", search: "Search · Station" }[view] || "Station";
  } else if (editor) {
    requestAnimationFrame(() => editor.refresh());  // it can't measure itself while hidden
  }
}

// Load a day from the server and fill in the journal page: the writing, the panel and the list
// of entries.
async function showDay(date) {
  await flush();
  const { data } = await api("GET", "day/" + date);
  if (data.future && !data.exists) {
    // A day that hasn't happened yet can't have an entry: go to today instead.
    location.replace("#/day/" + state.today);
    setTimeout(() => setStatus(`${parseDate(date).toLocaleDateString(undefined, { month: "long", day: "numeric" })} hasn’t happened yet`), 50);
    return;
  }
  if (data.trackers) state.trackers = data.trackers;   // follow any edits to trackers.yaml
  state.date = date;
  state.values = data.values || {};
  state.body = data.body || "";
  state.todos = (data.day_todos || []).map((t) => ({ ...t }));
  state.editTodo = null;
  state.mtime = data.mtime;
  state.errors = {};
  state.openSession = null;
  state.editItem = null;
  state.version = state.savedVersion = 0;
  editor.setValue(state.body);
  renderTitle();
  renderPanel();
  renderFooter(data);
  showTree(date);
  $("#conflict").hidden = true;
  setStatus(data.exists ? "" : "Nothing written yet");
  if (!data.exists && state.body) {
    // Start where the template's {{cursor}} is, or else at the end.
    if (data.cursor !== null && data.cursor !== undefined) editor.cursorAt(data.cursor);
    else editor.cursorToEnd();
  }
  if (date === state.today || !data.exists) editor.focus();
}

// Show the day's date in the top bar, with the arrows and Today link as they should be.
function renderTitle() {
  const dt = parseDate(state.date);
  $("#dow").textContent = dt.toLocaleDateString(undefined, { weekday: "long" });
  const sameYear = state.date.slice(0, 4) === state.today.slice(0, 4);
  $("#md").textContent = dt.toLocaleDateString(undefined,
    sameYear ? { month: "long", day: "numeric" } : { month: "long", day: "numeric", year: "numeric" });
  const title = $("#date-title");
  title.querySelector(".today-mark")?.remove();
  if (state.date === state.today) title.append(h("span", { class: "today-mark", title: "Today" }));
  $("#jump").value = state.date;
  $("#jump").max = state.today;
  $("#today-btn").hidden = state.date === state.today;
  // No going forward past today.
  $("#next").hidden = state.date >= state.today;
  document.title = `${$("#md").textContent} · Station`;
  title.setAttribute("aria-label", `${$("#dow").textContent} ${$("#md").textContent}${state.date === state.today ? ", today" : ""}. Pick a date`);
}

// Show the word count and open-todo count under the writing.
function renderFooter(data) {
  const w = data.words || 0;
  $("#words").textContent = w === 1 ? "1 word" : `${w.toLocaleString()} words`;
  const open = (data.todos || []).filter((t) => !t.done).length;  // every todo in the note
  $("#todo-count").textContent = open ? (open === 1 ? "1 open todo" : `${open} open todos`) : "";
}

// ---- saving -------------------------------------------------------------------

function edited() {
  state.version++;
  setStatus("Unsaved changes");
  clearTimeout(state.timer);
  state.timer = setTimeout(save, 400);
}

// Everything about the day being edited that's sent to the server when saving.
function payload(force = false) {
  const values = {};
  for (const t of state.trackers) if (t.input) values[t.id] = state.values[t.id] ?? null;
  return { body: editor.getValue(), values, mtime: state.mtime, force,
           todos: (state.todos || []).map((t) => ({ text: t.text, done: t.done, done_on: t.done_on })) };
}

// Send the day to the server to be saved, then show whether that worked (or that the file
// changed elsewhere).
async function save(force = false, keepalive = false) {
  clearTimeout(state.timer);
  if (state.saving) await state.saving;
  if (!force && state.version === state.savedVersion) return;
  const version = state.version;
  const date = state.date;
  setStatus("Saving…");
  state.saving = (async () => {
    try {
      const { status, data } = await api("PUT", "day/" + date, payload(force), { keepalive });
      if (date !== state.date) return;
      if (status === 409) {
        $("#conflict").hidden = false;
        setStatus("Not saved", true);
        return;
      }
      const created = !state.mtime && data.exists;
      state.mtime = data.mtime;
      state.savedVersion = version;
      if (created) showTree(date);
      state.errors = data.errors || {};
      renderErrors();
      renderFooter(data);
      if (state.version === version) {
        setStatus(Object.keys(state.errors).length ? "Saved, with a value to fix" : "Saved",
                  Object.keys(state.errors).length > 0);
      }
    } catch (e) {
      setStatus("Couldn’t save: " + e.message, true);
      state.timer = setTimeout(save, 5000);
    } finally {
      state.saving = null;
    }
  })();
  return state.saving;
}

// Save straight away if there are unsaved changes (used before leaving a day).
async function flush() {
  if (state.date && state.version !== state.savedVersion) await save();
  else if (state.saving) await state.saving;
}

// ---- the trackers panel ---------------------------------------------------------

function setValue(t, value, { rerender = true } = {}) {
  if (value === "" || (Array.isArray(value) && value.length === 0)) value = null;
  if (value === null) delete state.values[t.id];
  else state.values[t.id] = value;
  delete state.errors[t.id];
  edited();
  if (rerender) renderTracker(t);
}

// Build the tracker panel: a section for each tracker, then the day's todos.
function renderPanel() {
  const panel = $("#panel");
  panel.replaceChildren();
  for (const t of state.trackers) {
    if (!t.input) continue;
    panel.append(h("section", { class: "tr", id: "tr-" + t.id, "data-type": t.type }));
    renderTracker(t);
  }
  // The day's todos come last, after the trackers.
  panel.append(h("section", { class: "tr day-todos", id: "tr-todos" }));
  renderDayTodos();
  panel.append(h("a", { class: "panel-edit", href: "#/trackers" }, "Edit trackers"));
}

// The top line of a tracker's section: its name, its value, and a button to clear it.
function head(t, valueText, { forId, clear = true } = {}) {
  const set = state.values[t.id] !== undefined;
  return h("div", { class: "tr-head" },
    forId ? h("label", { class: "tr-name", for: forId }, t.name) : h("span", { class: "tr-name" }, t.name),
    valueText !== undefined ? h("span", { class: "tr-value" + (set ? "" : " unset") }, set ? valueText : "—") : null,
    clear && set ? h("button", {
      class: "clear-btn", html: ICONS.x, "aria-label": `Clear ${t.name}`, title: "Clear",
      onclick: () => setValue(t, null),
    }) : null);
}

// Show (or hide) the message under any tracker whose value couldn't be saved.
function renderErrors() {
  for (const t of state.trackers) {
    const sec = document.getElementById("tr-" + t.id);
    if (!sec) continue;
    let p = sec.querySelector(".tr-error");
    const msg = state.errors[t.id];
    if (msg && !p) sec.append(p = h("p", { class: "tr-error" }));
    if (p) { p.textContent = msg || ""; p.hidden = !msg; }
  }
}

// Redraw one tracker's section of the panel.
function renderTracker(t) {
  const sec = document.getElementById("tr-" + t.id);
  if (!sec) return;
  const v = state.values[t.id];
  sec.classList.toggle("is-set", v !== undefined);
  sec.classList.remove("unset-scale");
  const id = "in-" + t.id;
  const R = RENDER[t.type];
  sec.replaceChildren(...(R ? R(t, v, id, sec) : [head(t, String(v ?? ""))]));
  renderErrors();
}

const RENDER = {
  checkbox(t, v, id) {
    return [h("div", { class: "tr-head" },
      h("label", { class: "tr-name", for: id }, t.name),
      h("span", { class: "switch" },
        h("input", { type: "checkbox", id, checked: v === true,
          onchange: (e) => setValue(t, e.target.checked ? true : null) }),
        h("span", { "aria-hidden": "true" })))];
  },

  scale(t, v, id, sec) {
    const mid = Math.round((t.min + t.max) / 2);
    if (v === undefined) sec.classList.add("unset-scale");
    const out = head(t, fmtNum(v ?? mid), { forId: id });
    const range = h("input", {
      type: "range", id, min: t.min, max: t.max, step: 1, value: v ?? mid,
      "aria-valuetext": v === undefined ? "not set" : String(v),
      oninput: (e) => {
        const n = Number(e.target.value);
        setValue(t, n, { rerender: false });
        sec.classList.remove("unset-scale");
        sec.classList.add("is-set");
        const out = sec.querySelector(".tr-value");
        out.textContent = fmtNum(n);
        out.classList.remove("unset");
        e.target.setAttribute("aria-valuetext", String(n));
      },
      // Once the slider is let go, redraw so the clear button appears.
      onchange: () => {
        if (!sec.querySelector(".clear-btn")) { renderTracker(t); document.getElementById(id)?.focus(); }
      },
    });
    const labels = (t.low_label || t.high_label)
      ? h("div", { class: "scale-labels", "aria-hidden": "true" }, h("span", {}, t.low_label || ""), h("span", {}, t.high_label || ""))
      : null;
    return [out, h("div", { class: "tr-body" }, range, labels)];
  },

  number(t, v, id) {
    const input = h("input", {
      class: "text-in", type: "number", id, step: "any", inputmode: "decimal",
      value: v ?? "", placeholder: "Not logged",
      oninput: (e) => {
        const s = e.target.value.trim();
        setValue(t, s === "" ? null : Number(s), { rerender: false });
        e.target.closest(".tr").classList.toggle("is-set", s !== "");
      },
    });
    return [head(t, undefined, { forId: id, clear: false }),
      h("div", { class: "tr-body with-unit" }, input, t.unit ? h("span", { class: "unit" }, t.unit) : null)];
  },

  counter(t, v, id) {
    const n = v ?? null;
    const out = h("output", { id, class: n === null ? "unset" : "", "aria-live": "polite" }, n === null ? "—" : n);
    return [h("div", { class: "tr-head" },
      h("span", { class: "tr-name", id: id + "-l" }, t.name),
      v !== undefined ? h("button", { class: "clear-btn", html: ICONS.x, "aria-label": `Clear ${t.name}`, title: "Clear",
        onclick: () => setValue(t, null) }) : null,
      h("span", { class: "counter", role: "group", "aria-labelledby": id + "-l" },
        h("button", { class: "icon-btn", html: ICONS.minus, "aria-label": `One fewer ${t.name.toLowerCase()}`,
          onclick: () => setValue(t, Math.max(0, (n ?? 1) - 1)) }),
        out,
        h("button", { class: "icon-btn", html: ICONS.plus, "aria-label": `One more ${t.name.toLowerCase()}`,
          onclick: () => setValue(t, (n ?? 0) + 1) })))];
  },

  // One line of text. Typing changes the value straight away (without
  // redrawing the box, so the cursor stays put); the day saves as usual.
  text(t, v, id) {
    const box = h("input", { class: "text-in", type: "text", id, value: v || "", placeholder: `Add ${t.name.toLowerCase()}`,
      "aria-label": t.name,
      oninput: (e) => {
        const val = e.target.value.replace(/\s+/g, " ").trim();
        if (val) state.values[t.id] = val; else delete state.values[t.id];
        document.getElementById("tr-" + t.id)?.classList.toggle("is-set", !!val);
        edited();
      },
      onkeydown: (e) => { if (e.key === "Enter") e.target.blur(); } });
    return [head(t, undefined, { forId: id, clear: false }), h("div", { class: "tr-body" }, box)];
  },

  choice(t, v, id) {
    const sel = h("select", { class: "select-in", id, onchange: (e) => setValue(t, e.target.value || null) },
      h("option", { value: "" }, "Not chosen"),
      ...t.options.map((o) => h("option", { value: o, selected: o === v }, o)));
    return [head(t, undefined, { forId: id, clear: false }), h("div", { class: "tr-body" }, sel)];
  },

  list(t, v, id, sec) {
    const items = Array.isArray(v) ? v : [];
    const editing = state.editItem && state.editItem.tracker === t.id ? state.editItem.index : null;
    const finish = (next) => { state.editItem = null; setValue(t, next); };
    const rows = items.map((it, i) => {
      if (i === editing) {
        return h("li", {}, itemBox(t, it, `Edit ${t.name.toLowerCase()} item`, (text) => {
          const next = items.slice();
          if (text) next[i] = text; else next.splice(i, 1);
          finish(next);
        }, () => { state.editItem = null; renderTracker(t); }));
      }
      return h("li", { class: "item" },
        h("span", { class: "item-text", title: "Click to edit",
          onclick: (e) => {
            if (e.target.closest("a")) return;
            state.editItem = { tracker: t.id, index: i };
            renderTracker(t);
          } }, ...linkify(it)),
        h("button", { class: "clear-btn", html: ICONS.x, "aria-label": `Remove ${it}`,
          onclick: () => setValue(t, items.filter((_, j) => j !== i)) }));
    });
    const add = itemBox(t, "", `Add to ${t.name.toLowerCase()}`, (text, many) => {
      if (!text && !many) return;
      setValue(t, [...items, ...(many || [text])]);
      document.getElementById(id)?.focus();
    }, null, id);
    return [head(t, undefined, { forId: id, clear: false }),
      h("div", { class: "tr-body" }, rows.length ? h("ul", { class: "items" }, ...rows) : null, add,
        h("p", { class: "hint" }, "Enter adds · Shift+Enter for a new line · paste several lines to add each")) ];
  },

  files(t, v, id, sec) {
    const refs = Array.isArray(v) ? v : [];
    const missing = refs.filter((r) => !(r in fileInfo));
    if (missing.length) loadFileInfo(missing).then(() => renderTracker(t));
    const cards = refs.map((ref, i) => {
      const info = fileInfo[ref] || { name: ref.replace(/^!?\[\[|\]\]$/g, "").split("/").pop() };
      const thumb = info.image && info.exists
        ? h("img", { class: "file-thumb", alt: "", loading: "lazy", src: `/files?t=${encodeURIComponent(TOKEN)}&ref=${encodeURIComponent(ref)}` })
        : h("span", { class: "file-icon", "aria-hidden": "true" }, (info.name.split(".").pop() || "file").slice(0, 4).toUpperCase());
      return h("li", { class: "file-card" + (info.exists === false ? " missing" : "") },
        h("button", { class: "file-open", title: info.exists === false ? "This file can’t be found" : `Open ${info.name}`,
          onclick: () => openLink(ref) }, thumb, h("span", { class: "file-name" }, info.name)),
        h("span", { class: "file-actions" },
          h("button", { class: "clear-btn", html: ICONS.link, "aria-label": `Link ${info.name} in the writing`, title: "Link it in the writing",
            onclick: () => { const text = fileLinks[ref]; if (text && editor) { editor.insert(text); } } }),
          h("button", { class: "clear-btn", html: ICONS.x, "aria-label": `Remove ${info.name} from this day`, title: "Remove from this day (the file is kept)",
            onclick: () => setValue(t, refs.filter((_, j) => j !== i)) })));
    });
    const picker = h("input", { type: "file", multiple: true, hidden: true, id: id + "-pick",
      onchange: (e) => attachFiles(t, [...e.target.files]) });
    const zone = h("div", { class: "dropzone", tabindex: "-1",
        ondragover: (e) => { e.preventDefault(); e.currentTarget.classList.add("over"); },
        ondragleave: (e) => e.currentTarget.classList.remove("over"),
        ondrop: (e) => {
          e.preventDefault();
          e.currentTarget.classList.remove("over");
          const uris = (e.dataTransfer.getData("text/uri-list") || "").split(/\r?\n/)
            .map((u) => u.trim()).filter((u) => /^file:\/\//i.test(u));
          if (uris.length) attachPaths(t, uris);
          else attachFiles(t, [...e.dataTransfer.files]);
        } },
      h("span", { class: "muted small" }, "Drop photos or documents here"),
      h("button", { class: "text-btn", onclick: () => document.getElementById(id + "-pick").click() }, "Add files…"),
      picker);
    return [head(t, undefined, { clear: false }),
      h("div", { class: "tr-body" }, cards.length ? h("ul", { class: "files" }, ...cards) : null, zone)];
  },

  composite(t, v) {
    const sessions = Array.isArray(v) ? v : [];
    const open = state.openSession && state.openSession.tracker === t.id ? state.openSession : null;
    const list = sessions.map((s, i) => (open && open.index === i)
      ? sessionForm(t, sessions, i)
      : h("button", { class: "item", onclick: () => { state.openSession = { tracker: t.id, index: i }; renderTracker(t); } },
          sessionSummary(t, s)));
    return [head(t, undefined, { clear: false }),
      h("div", { class: "tr-body" },
        h("div", { class: "items" }, ...list),
        open && open.index === null ? sessionForm(t, sessions, null) : null,
        !open ? h("button", { class: "text-btn add-btn", html: ICONS.plus + "<span>Add session</span>",
          onclick: () => { state.openSession = { tracker: t.id, index: null }; renderTracker(t); } }) : null)];
  },
};

// A growing text box for one list item. Enter saves; Shift+Enter adds a line;
// pasting several lines into an empty box adds each line as its own item.
function itemBox(t, value, label, onDone, onCancel, id) {
  const box = h("textarea", { class: "text-in item-in", rows: 1, id: id || null, "aria-label": label,
    placeholder: label });
  box.value = value;
  const grow = () => { box.style.height = "auto"; box.style.height = box.scrollHeight + 2 + "px"; };
  box.addEventListener("input", grow);
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onDone(box.value.trim()); }
    if (e.key === "Escape" && onCancel) { e.preventDefault(); onCancel(); }
  });
  box.addEventListener("paste", (e) => {
    const text = e.clipboardData.getData("text/plain");
    if (box.value.trim() || !text.includes("\n")) return;
    const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    if (lines.length < 2) return;
    e.preventDefault();
    onDone("", lines);
  });
  if (onCancel) queueMicrotask(() => { box.focus(); box.setSelectionRange(box.value.length, box.value.length); });
  queueMicrotask(grow);
  return box;
}

// Text with markdown links and web addresses turned into clickable links.
function linkify(text) {
  const out = [];
  const re = /\[([^\]\n]+)\]\((?:<([^>\n]+)>|([a-zA-Z][\w+.-]*:[^)\s]+|~?\/[^)\s]*))\)|((?:https?|zotero|obsidian|file):\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const href = m[2] || m[3] || m[4];
    out.push(h("a", { href, target: "_blank", rel: "noopener noreferrer", title: href, "data-link": href }, m[1] || m[4]));
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

// ---- the day's todos, at the top of the panel ------------------------------------
//
// They're kept in the note under its "Todo" heading; the writing area leaves
// that section out, and Station puts it back together when it saves.

const TAG_PATTERN = /(?<![\w&\/])#([A-Za-z][\w-]*)/g;

// Split a todo's text into its title, its tags and its priority.
// This is the page's copy of parse_todo_text in station/entries.py (the page needs it to
// redraw a todo instantly while you edit). If one changes, change the other.
function todoParts(text) {
  const tags = [...text.matchAll(TAG_PATTERN)].map((m) => m[1]);
  // The "u" flag matters: without it, these emoji are matched as halves, and
  // unrelated emoji (😀, 🎉) would be mistaken for priority symbols and broken.
  const title = text.replace(TAG_PATTERN, "").replace(/[🔺⏫🔼🔽⏬]\uFE0F?/gu, "").replace(/\s{2,}/g, " ").trim();
  const names = state.priorityTags || ["high", "medium", "low"];
  let priority = 0;
  names.forEach((n, i) => { if (!priority && tags.map((t) => t.toLowerCase()).includes(n)) priority = 3 - i; });
  if (!priority) { if (/[🔺⏫]/u.test(text)) priority = 3; else if (/🔼/u.test(text)) priority = 2; else if (/[🔽⏬]/u.test(text)) priority = 1; }
  const names_ = names.map((n) => n.toLowerCase());
  return { title, tags: tags.filter((t) => !names_.includes(t.toLowerCase())), priority };
}

// A todo's text with its priority tag changed (3 high, 2 medium, 1 low, 0 none).
function withPriority(text, level) {
  const names = state.priorityTags || ["high", "medium", "low"];
  let out = text.replace(/[🔺⏫🔼🔽⏬]\uFE0F?/gu, "");
  for (const n of names) out = out.replace(new RegExp(`(?<![\\w&/])#${n}(?![\\w-])`, "gi"), "");
  out = out.replace(/\s{2,}/g, " ").trim();
  return level ? `${out} #${names[3 - level]}` : out;
}

// Change the day's todos, mark the day as needing saving, and redraw them.
function changeTodos(fn) {
  fn(state.todos);
  edited();
  renderDayTodos();
}

// Draw the Todos section of the panel: each todo, and the box for adding one.
function renderDayTodos() {
  const sec = document.getElementById("tr-todos");
  if (!sec) return;
  const items = state.todos || [];
  const open = items.filter((t) => !t.done).length;
  const rows = items.map((t, i) => {
    if (state.editTodo === i) {
      const box = h("input", { class: "text-in", type: "text", value: t.text, "aria-label": "Edit this todo",
        onkeydown: (e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            const v = e.target.value.trim();
            state.editTodo = null;
            changeTodos((list) => { if (v) list[i].text = v; else list.splice(i, 1); });
          }
          if (e.key === "Escape") { e.preventDefault(); state.editTodo = null; renderDayTodos(); }
        },
        onblur: (e) => {
          if (state.editTodo !== i) return;
          const v = e.target.value.trim();
          state.editTodo = null;
          changeTodos((list) => { if (v) list[i].text = v; else list.splice(i, 1); });
        } });
      queueMicrotask(() => { box.focus(); box.setSelectionRange(box.value.length, box.value.length); });
      return h("li", { class: "todo editing" }, box);
    }
    const p = todoParts(t.text);
    const level = p.priority, names = state.priorityTags || ["high", "medium", "low"];
    return h("li", { class: "todo one-line" + (t.done ? " was-done" : "") },
      t.done ? h("span", { class: "prio-space" }) : h("button", {
        class: `prio prio-${level}`, title: level ? `Priority: ${names[3 - level]} (click to change)` : "Set a priority",
        "aria-label": level ? `Priority ${names[3 - level]}; change it` : `Set a priority for “${p.title}”`,
        onclick: () => changeTodos((list) => { list[i].text = withPriority(list[i].text, level === 0 ? 3 : level - 1); }) }),
      h("input", { type: "checkbox", class: "todo-box", checked: t.done,
        "aria-label": t.done ? `Mark “${p.title}” not done` : `Mark “${p.title}” done`,
        onchange: (e) => changeTodos((list) => {
          list[i].done = e.target.checked;
          list[i].done_on = null;   // Station fills in today's date when it saves
        }) }),
      h("span", { class: "todo-text editable", title: `${t.text}\nClick to edit`,
          onclick: (e) => { if (e.target.closest("[data-tag]")) return; state.editTodo = i; renderDayTodos(); } },
        p.title, ...p.tags.map((tag) => h("span", { class: "todo-chip", "data-tag": "#" + tag, title: `Everything tagged #${tag}` }, " #" + tag))),
      h("button", { class: "clear-btn", html: ICONS.x, "aria-label": `Delete “${p.title}”`, title: "Delete",
        onclick: () => changeTodos((list) => list.splice(i, 1)) }));
  });
  const add = h("input", { class: "text-in", type: "text", id: "in-new-todo", placeholder: "Add a todo",
    "aria-label": "Add a todo", enterkeyhint: "done",
    onkeydown: (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      const v = e.target.value.trim();
      if (!v) return;
      changeTodos((list) => list.push({ text: v, done: false, done_on: null }));
      document.getElementById("in-new-todo")?.focus();
    } });
  sec.classList.toggle("is-set", items.length > 0);
  sec.replaceChildren(
    h("div", { class: "tr-head" }, h("label", { class: "tr-name", for: "in-new-todo" }, "Todos"),
      open ? h("span", { class: "tr-value" }, String(open)) : null),
    h("div", { class: "tr-body" },
      rows.length ? h("ul", { class: "todo-list panel-todos" }, ...rows) : null,
      add,
      h("p", { class: "hint" }, "Enter adds · add #tags, and #high, #medium or #low for priority")));
}

// ---- attachments --------------------------------------------------------------

const fileInfo = {};   // reference -> {name, image, exists, uri}
const fileLinks = {};  // reference -> how to link it in the writing

async function loadFileInfo(refs) {
  try {
    const { data } = await api("POST", "attachments/info", { refs });
    for (const it of data.items) fileInfo[it.ref] = it;
    Object.assign(fileLinks, data.links);
  } catch { /* the list still shows names */ }
}

// Send files chosen with Add files… (or dropped from another program) to be copied into the
// attachments.
async function attachFiles(t, files) {
  for (const f of files) {
    setStatus(`Adding ${f.name}…`);
    try {
      const res = await fetch("/api/attach/" + state.date, {
        method: "POST", body: f,
        headers: { "X-Station-Token": TOKEN, "X-Filename": encodeURIComponent(f.name) },
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || res.status);
      addAttachment(t, data);
    } catch (e) { setStatus(`Couldn’t add ${f.name}: ${e.message}`, true); }
  }
}

// Ask the server to copy files dropped from the Files app, by their file:// addresses.
async function attachPaths(t, uris) {
  for (const uri of uris) {
    try {
      const { data } = await api("POST", "attach-path", { date: state.date, path: uri });
      addAttachment(t, data);
    } catch (e) { setStatus("Couldn’t add that file: " + e.message, true); }
  }
}

// Add a newly copied file to the day's attachments list.
function addAttachment(t, data) {
  fileInfo[data.ref] = data.info;
  fileLinks[data.ref] = data.link;
  const refs = Array.isArray(state.values[t.id]) ? state.values[t.id] : [];
  setValue(t, [...refs, data.ref]);
}

// One session of a session tracker as a line, like "Run · 30 min · 3 mi".
function sessionSummary(t, s) {
  const bits = [];
  for (const f of t.fields) {
    if (s[f.id] === undefined || s[f.id] === "") continue;
    const v = s[f.id];
    if (f.type === "choice" && bits.length === 0) bits.push(h("b", {}, cap(v)));
    else if (f.unit) bits.push(`${fmtNum(v)} ${f.unit}`);
    else if (f.type === "number") bits.push(`${fmtNum(v)} ${f.id}`);
    else bits.push(String(v));
  }
  const out = h("span", {});
  bits.forEach((b, i) => { if (i) out.append(" · "); out.append(b); });
  return out;
}
// Text with its first letter in capitals.
const cap = (s) => String(s).charAt(0).toUpperCase() + String(s).slice(1);

// The little form for adding or editing a session (its fields, and Add / Save / Cancel /
// Delete).
function sessionForm(t, sessions, index) {
  const current = index === null ? {} : sessions[index];
  const inputs = {};
  const fields = t.fields.map((f, i) => {
    const fid = `sf-${t.id}-${f.id}`;
    let input;
    if (f.type === "choice") {
      input = h("select", { class: "select-in", id: fid },
        h("option", { value: "" }, "—"),
        ...f.options.map((o) => h("option", { value: o, selected: o === current[f.id] }, o)));
    } else {
      input = h("input", { class: "text-in", id: fid, type: f.type === "number" ? "number" : "text",
        step: f.type === "number" ? "any" : null, value: current[f.id] ?? "" });
    }
    inputs[f.id] = input;
    const label = f.unit ? `${cap(f.id)} (${f.unit})` : cap(f.id);
    return h("label", { class: f.type === "text" ? "wide" : "" }, label, input);
  });
  const done = (session) => {
    const next = sessions.slice();
    if (session === null) next.splice(index, 1);
    else if (index === null) next.push(session);
    else next[index] = session;
    state.openSession = null;
    setValue(t, next);
  };
  const collect = () => {
    // Start from the session as it was, so values for fields this tracker no
    // longer shows (like sets or reps logged earlier) are kept.
    const listed = new Set(t.fields.map((f) => f.id));
    const s = {};
    for (const f of t.fields) {
      const raw = inputs[f.id].value.trim();
      if (raw !== "") s[f.id] = f.type === "number" ? Number(raw) : raw;
    }
    for (const [k, v] of Object.entries(current)) if (!listed.has(k)) s[k] = v;
    return s;
  };
  const form = h("div", { class: "session-form", role: "group", "aria-label": index === null ? `New ${t.name.toLowerCase()} session` : `Edit session` },
    ...fields,
    h("div", { class: "actions" },
      index !== null ? h("button", { class: "text-btn", onclick: () => done(null) }, "Delete") : null,
      h("button", { class: "text-btn", onclick: () => { state.openSession = null; renderTracker(t); } }, "Cancel"),
      h("button", { class: "primary-btn", onclick: () => {
        const s = collect();
        if (Object.keys(s).length) done(s);
        else { state.openSession = null; renderTracker(t); }
      } }, index === null ? "Add" : "Save")));
  form.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); form.querySelector(".primary-btn").click(); }
    if (e.key === "Escape") { e.preventDefault(); state.openSession = null; renderTracker(t); }
  });
  queueMicrotask(() => form.querySelector("select, input")?.focus());
  return form;
}

// Ask the server to open a link (web, Zotero, Obsidian, a file …) with the desktop's usual
// program.
async function openLink(url) {
  try {
    const { data } = await api("POST", "open", { url });
    if (data && data.opened === "containing-folder") {
      setStatus(`${data.name} is a program, so its folder was opened instead of running it.`);
    }
  } catch (e) { setStatus("Couldn’t open the link: " + e.message, true); }
}

// ---- settings -----------------------------------------------------------------

// Station checks spelling itself, from the computer's dictionaries.
async function loadSpelling() {
  if (!editor) return;
  if (!state.settings.spellcheck) return editor.setSpelling(null);
  try {
    const { data } = await api("GET", "spell");
    editor.setSpelling(data.language ? new Set(data.words.split("\n")) : null, new Set(data.personal));
  } catch { editor.setSpelling(null); }
}

// Apply settings that change the page itself, such as the writing font.
function applySettings() {
  document.body.dataset.font = state.settings.writing_font || "mono";
  if (editor) setTimeout(() => editor.refresh(), 50);  // fonts change line heights
}

// Load the colour theme again (after it's changed in Settings).
function reloadTheme() {
  const link = $("#theme-css");
  link.addEventListener("load", () => editor && editor.refresh(), { once: true });
  link.href = "/theme.css?v=" + Date.now();
}

// Fill in the Settings dialog with the current settings and open it.
function openSettings() {
  const s = state.settings;
  const opts = (sel, value) => {
    sel.replaceChildren(...Object.entries(state.themes).map(([k, th]) =>
      h("option", { value: k, selected: k === value }, `${th.name} (${th.mode})`)));
  };
  $("#set-spell").replaceChildren(h("option", { value: "", selected: !s.spellcheck }, "Off"),
    ...(state.dictionaries || []).map((d) => h("option", { value: d, selected: d === s.spellcheck }, d.replace("_", " "))));
  opts($("#set-theme"), s.theme);
  opts($("#set-light"), s.light_theme);
  opts($("#set-dark"), s.dark_theme);
  $("#set-follow").checked = !!s.follow_system;
  $("#set-dtodos").value = s.dashboard_todos ?? 5;
  $("#set-done").value = s.done_style || "plain";
  $("#set-drecent").value = s.dashboard_recent ?? 6;
  $("#follow-pair").hidden = !s.follow_system;
  $("#set-theme").closest("label").hidden = !!s.follow_system;
  for (const r of document.querySelectorAll('#set-font input')) r.checked = r.value === (s.writing_font || "mono");
  $("#settings").showModal();
}

// Save one setting on the server, then apply it to the page.
async function changeSetting(key, value) {
  try {
    const { data } = await api("PUT", "settings", { [key]: value });
    state.settings = data.settings;
    applySettings();
    reloadTheme();
    if (key === "spellcheck") loadSpelling();
    $("#follow-pair").hidden = !state.settings.follow_system;
    $("#set-theme").closest("label").hidden = !!state.settings.follow_system;
  } catch (e) {
    setStatus("Couldn’t change the setting: " + e.message, true);
  }
}

// ---- wiring -------------------------------------------------------------------

function go(date) {
  location.hash = "#/day/" + date;
}

// Set everything up when the page first opens: read the setup from the server, connect the
// buttons, show the first page.
async function start() {
  $("#prev").innerHTML = ICONS.left;
  $("#next").innerHTML = ICONS.right;
  $("#settings-btn").innerHTML = ICONS.settings;

  const { data } = await api("GET", "bootstrap");
  state.trackers = data.trackers;
  state.settings = data.settings;
  state.themes = data.themes;
  state.today = data.today;
  state.dictionaries = data.dictionaries;
  state.priorityTags = data.priority_tags;
  window.PRIORITY_TAGS = data.priority_tags;
  $("#set-path").textContent = data.journal;
  $("#set-trackers").addEventListener("click", () => $("#settings").close());
  applySettings();

  editor = createEditor($("#body"), {
    onOpenLink: openLink,
    onSearch: (q) => goSearch(q),
    onNotes: async (text) => (await api("GET", "notes?q=" + encodeURIComponent(text))).data.notes,
    onStatus: (msg) => setStatus(msg),
    onSuggest: async (word) => {
      try { return (await api("GET", "spell/suggest?w=" + encodeURIComponent(word))).data.suggestions; }
      catch { return []; }
    },
    onAddWord: (word) => api("POST", "spell/add", { word }),
    onChange: edited,
    onSaveKey: () => save(),
    onPrevDay: () => go(shift(state.date, -1)),
    onNextDay: () => { if (state.date < state.today) go(shift(state.date, 1)); },
  });
  $("#prev").addEventListener("click", () => go(shift(state.date, -1)));
  $("#next").addEventListener("click", () => { if (state.date < state.today) go(shift(state.date, 1)); });
  $("#today-btn").addEventListener("click", () => go(state.today));
  $("#jump").addEventListener("change", (e) => { if (e.target.value) go(e.target.value > state.today ? state.today : e.target.value); });
  $("#date-title").addEventListener("click", () => {
    const j = $("#jump");
    try { j.showPicker(); } catch { j.style.pointerEvents = "auto"; j.focus(); j.click(); j.style.pointerEvents = ""; }
  });
  $("#settings-btn").addEventListener("click", openSettings);
  $("#set-theme").addEventListener("change", (e) => changeSetting("theme", e.target.value));
  $("#set-light").addEventListener("change", (e) => changeSetting("light_theme", e.target.value));
  $("#set-dark").addEventListener("change", (e) => changeSetting("dark_theme", e.target.value));
  $("#set-follow").addEventListener("change", (e) => changeSetting("follow_system", e.target.checked));
  $("#set-font").addEventListener("change", (e) => changeSetting("writing_font", e.target.value));
  $("#set-spell").addEventListener("change", (e) => changeSetting("spellcheck", e.target.value));
  $("#set-done").addEventListener("change", (e) => changeSetting("done_style", e.target.value));
  for (const [id, key] of [["#set-dtodos", "dashboard_todos"], ["#set-drecent", "dashboard_recent"]]) {
    $(id).addEventListener("change", (e) => {
      const n = Math.max(0, Math.min(50, Math.round(Number(e.target.value) || 0)));
      e.target.value = n;
      dash.data = null;
      changeSetting(key, n);
    });
  }
  $("#conflict-load").addEventListener("click", () => { state.version = state.savedVersion; showDay(state.date); });
  $("#conflict-keep").addEventListener("click", () => { $("#conflict").hidden = true; save(true); });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (state.view === "search") { const box = document.querySelector(".search-big"); box?.focus(); box?.select(); }
      else location.hash = "#/search" + (srch.q ? "?q=" + encodeURIComponent(srch.q) : "");
      return;
    }
    if (e.defaultPrevented) return;  // the editor already handled it
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
    if (state.view !== "journal") return;
    if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); go(shift(state.date, -1)); }
    if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); if (state.date < state.today) go(shift(state.date, 1)); }
  });
  window.addEventListener("hashchange", route);
  // Links open in the desktop's browser, through Station, rather than
  // relying on the window to pass them on.
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[href]");
    if (!a) return;
    const link = a.getAttribute("data-link") || a.getAttribute("href");
    if (!/^([a-z][a-z0-9+.-]*:|~?\/)/i.test(link) || link.startsWith("/static/")) return;
    e.preventDefault();
    openLink(link);
  });
  window.addEventListener("beforeunload", () => {
    if (state.version !== state.savedVersion) save(false, true);
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) flush(); });
  window.addEventListener("blur", () => flush());
  window.addEventListener("focus", () => refreshIfChangedElsewhere());

  // A new day may begin while the app is open.
  setInterval(async () => {
    const today = isoDate(new Date());
    if (today !== state.today) {
      const wasToday = state.date === state.today;
      state.today = today;
      if (state.view === "dash") showDashboard();
      else if (wasToday && state.version === state.savedVersion) go(today);
      else renderTitle();
    }
  }, 60_000);

  loadSpelling();
  await route();
}

// When the window comes back into focus, show the day again if its note was changed by
// another program (Obsidian, or a "station" command in the terminal) while you were away.
// Nothing is reloaded while you have unsaved changes or a todo open for editing, so
// what you're typing is never replaced.
let checkingElsewhere = false;
async function refreshIfChangedElsewhere() {
  if (checkingElsewhere || state.view !== "journal" || !state.date) return;
  if (state.version !== state.savedVersion || state.saving || state.editTodo !== null) return;
  checkingElsewhere = true;
  try {
    const { data } = await api("GET", "day/" + state.date);
    const clean = state.version === state.savedVersion && !state.saving && state.editTodo === null;
    if (clean && data.mtime !== state.mtime && (data.mtime || state.mtime)) await showDay(state.date);
  } catch { /* the next focus tries again */ }
  finally { checkingElsewhere = false; }
}

// The window calls this just before it closes, so nothing typed is lost.
window.stationFlush = () => flush().then(() => true);

start().catch((e) => setStatus("Station couldn’t start: " + e.message, true));
