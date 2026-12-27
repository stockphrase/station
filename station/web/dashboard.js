"use strict";
/* The dashboard: pick a range (a day, week, month, year or any dates), and
   each tracker shows one large number for it. Hover a tile to see that range
   as a heatmap; click it for the tracker's full view. Recent writing is on
   the left and open todos below. Uses h(), api() and friends from app.js. */

const dash = {
  data: null, detail: null,
  kind: "month", anchor: null,           // the range: its kind, and a day inside it
  custom: null,                          // {start, end} for a custom range
};

const DAY_MS = 86400000;
// The date some number of days from another (both as "2026-12-25").
const addDays = (iso, n) => shift(iso, n);
// How many days from one date to another.
const daysBetween = (a, b) => Math.round((parseDate(b) - parseDate(a)) / DAY_MS);

// Which day weeks start on (0 Sunday, 1 Monday …), from the settings.
function weekStartIndex() {
  const names = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
  const i = names.indexOf(String(state.settings.week_start || "monday").toLowerCase());
  return i < 0 ? 1 : i;
}

// The first and last day of the range chosen at the top (a day, week, month, year or custom).
function rangeDates() {
  const a = dash.anchor || state.today;
  const d = parseDate(a);
  if (dash.kind === "day") return [a, a];
  if (dash.kind === "week") {
    const back = (d.getDay() - weekStartIndex() + 7) % 7;
    const start = addDays(a, -back);
    return [start, addDays(start, 6)];
  }
  if (dash.kind === "month") {
    return [isoDate(new Date(d.getFullYear(), d.getMonth(), 1)), isoDate(new Date(d.getFullYear(), d.getMonth() + 1, 0))];
  }
  if (dash.kind === "year") return [`${d.getFullYear()}-01-01`, `${d.getFullYear()}-12-31`];
  return [dash.custom.start, dash.custom.end];
}

// The chosen range in words, like "December 2026" or "Dec 21 – 27".
function rangeLabel() {
  const [s, e] = rangeDates();
  const ds = parseDate(s), de = parseDate(e);
  const thisYear = s.slice(0, 4) === state.today.slice(0, 4) && e.slice(0, 4) === state.today.slice(0, 4);
  const short = (x) => x.toLocaleDateString(undefined, thisYear ? { month: "short", day: "numeric" }
    : { month: "short", day: "numeric", year: "numeric" });
  if (dash.kind === "day") return ds.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric", ...(thisYear ? {} : { year: "numeric" }) });
  if (dash.kind === "month") return ds.toLocaleDateString(undefined, { month: "long", year: "numeric" });
  if (dash.kind === "year") return String(ds.getFullYear());
  return `${short(ds)} – ${short(de)}`;
}

// Move the range one step earlier (-1) or later (+1), such as to the previous month.
function stepRange(dir) {
  const a = dash.anchor || state.today, d = parseDate(a);
  if (dash.kind === "day") dash.anchor = addDays(a, dir);
  else if (dash.kind === "week") dash.anchor = addDays(a, 7 * dir);
  else if (dash.kind === "month") dash.anchor = isoDate(new Date(d.getFullYear(), d.getMonth() + dir, 1));
  else if (dash.kind === "year") dash.anchor = isoDate(new Date(d.getFullYear() + dir, 0, 1));
  else {
    const n = daysBetween(dash.custom.start, dash.custom.end) + 1;
    dash.custom = { start: addDays(dash.custom.start, n * dir), end: addDays(dash.custom.end, n * dir) };
  }
  rangeChanged();
}

// Show the chosen range again on whichever page is using it (the dashboard or Todos).
function rangeChanged() {
  if (state.view === "todos") showTodoPage(); else showDashboard();
}

// The range as it's sent to the server: start=…&end=….
function rangeQuery() {
  const [s, e] = rangeDates();
  return `start=${s}&end=${e}`;
}

// Load the dashboard (or one tracker's full view) from the server and draw it.
async function showDashboard() {
  const root = document.getElementById("dash");
  const m = location.hash.match(/^#\/tracker\/([a-z][a-z0-9_]*)$/);
  if (!dash.data) root.replaceChildren(h("p", { class: "dash-loading muted" }, "Loading…"));
  try {
    const { data } = await api("GET", "dashboard?" + rangeQuery());
    dash.data = data;
    dash.detail = m ? (await api("GET", `tracker/${m[1]}?` + rangeQuery())).data : null;
    renderDashboard();
  } catch (e) {
    root.replaceChildren(h("p", { class: "dash-loading" }, "The dashboard couldn’t load: " + e.message));
  }
}

// A date in words, like "Sat, Dec 26" (or in any other style passed in).
function dayLabel(iso, opts = { weekday: "short", month: "short", day: "numeric" }) {
  return parseDate(iso).toLocaleDateString(undefined, opts);
}

// Draw the dashboard: the header, the range bar, the todos and recent entries, and the tiles.
function renderDashboard() {
  const d = dash.data;
  const root = document.getElementById("dash");
  const todayLong = dayLabel(d.today, { weekday: "long", month: "long", day: "numeric" });
  const facts = [];
  if (d.streak >= 2) facts.push(`${d.streak}-day writing streak`);
  if (d.open_todos) facts.push(d.open_todos === 1 ? "1 open todo" : `${d.open_todos} open todos`);
  const body = dash.detail
    ? renderDetail(dash.detail)
    : h("div", { class: "dash-grid" },
        h("div", { class: "dash-left" }, renderTodoPeek(d), renderSide(d)),
        h("div", { class: "dash-main" },
          h("div", { class: "squares" }, ...d.tiles.map(renderSquare))));
  root.replaceChildren(h("div", { class: "dash-inner" },
    h("header", { class: "dash-head" },
      h("div", {}, h("h1", {}, todayLong), facts.length ? h("p", { class: "muted" }, facts.join(" · ")) : null),
      h("a", { class: "primary-btn", href: "#/today" }, d.today_written ? "Continue today’s entry" : "Write today")),
    d.problem_count ? renderProblems(d) : null,
    d.trackers_error ? h("div", { class: "banner", role: "alert" }, h("p", {}, d.trackers_error),
      h("a", { class: "text-btn", href: "#/trackers" }, "Open the tracker editor")) : null,
    renderRangeBar(),
    body));
}

// ---- the range bar ------------------------------------------------------------

function renderRangeBar() {
  const kinds = [["day", "Day"], ["week", "Week"], ["month", "Month"], ["year", "Year"], ["custom", "Custom"]];
  const [s, e] = rangeDates();
  const containsToday = s <= state.today && state.today <= e;
  const bar = h("div", { class: "range-bar" },
    h("div", { class: "range-kinds", role: "group", "aria-label": "Range" },
      ...kinds.map(([k, label]) => h("button", { class: "range-kind", "aria-pressed": String(dash.kind === k),
        onclick: () => {
          if (k === "custom" && !dash.custom) {
            const [cs, ce] = rangeDates();
            dash.custom = { start: cs, end: ce };
          }
          dash.kind = k;
          if (k !== "custom") dash.anchor = state.today;
          rangeChanged();
        } }, label))),
    h("div", { class: "range-nav" },
      h("button", { class: "ghost-btn", html: ICONS.left, "aria-label": "Earlier", onclick: () => stepRange(-1) }),
      h("span", { class: "range-label", "aria-live": "polite" }, rangeLabel()),
      h("button", { class: "ghost-btn", html: ICONS.right, "aria-label": "Later", onclick: () => stepRange(1),
        hidden: containsToday || s > state.today }),
      !containsToday && dash.kind !== "custom"
        ? h("button", { class: "link-btn", onclick: () => { dash.anchor = state.today; rangeChanged(); } },
            { day: "Today", week: "This week", month: "This month", year: "This year" }[dash.kind])
        : null));
  if (dash.kind === "custom") {
    const from = h("input", { type: "date", value: dash.custom.start, "aria-label": "From", max: dash.custom.end });
    const to = h("input", { type: "date", value: dash.custom.end, "aria-label": "To", min: dash.custom.start });
    const apply = () => {
      if (!from.value || !to.value) return;
      const [a, b] = from.value <= to.value ? [from.value, to.value] : [to.value, from.value];
      dash.custom = { start: a, end: b };
      rangeChanged();
    };
    from.addEventListener("change", apply);
    to.addEventListener("change", apply);
    bar.append(h("div", { class: "range-custom" }, from, h("span", { class: "muted" }, "to"), to));
  }
  return bar;
}

// ---- heatmaps ---------------------------------------------------------------

function cellColor(color, c) {
  if (c.future) return "transparent";
  if (c.tone) return `var(--tone-${c.tone})`;
  if (!c.level) return "var(--empty)";
  if (color) return `color-mix(in srgb, ${color} ${[0, 30, 55, 80, 100][c.level]}%, var(--empty))`;
  return `var(--shade-${c.level})`;
}

// Lays a range's days out so its shape reads at a glance: a row for a week,
// a calendar for a month, a row per month for longer ranges.
function heatmap(tile, { links = false, big = false, mark = null } = {}) {
  const cs = tile.cells;
  const n = cs.length;
  const wrap = h("div", { class: "map" + (big ? " map-big" : "") });
  const cell = (c) => {
    if (!c) return h("span", { class: "mc blank" });
    const label = `${dayLabel(c.date)}: ${c.future ? "still to come" : c.label}`;
    const attrs = { class: "mc" + (c.future ? " future" : "") + (c.date === mark ? " marked" : ""),
      style: `background: ${cellColor(tile.color, c)}`, "data-tip": label };
    return links && !c.future
      ? h("a", { ...attrs, href: "#/day/" + c.date, "aria-label": label })
      : h("span", attrs);
  };
  if (n <= 7) {
    wrap.classList.add("map-row");
    wrap.style.gridTemplateColumns = `repeat(${n}, minmax(0, 1fr))`;
    cs.forEach((c) => wrap.append(cell(c)));
  } else if (n <= 62) {
    wrap.classList.add("map-cal");
    const lead = (parseDate(cs[0].date).getDay() - weekStartIndex() + 7) % 7;
    if (big) {
      const names = [];
      for (let i = 0; i < 7; i++) names.push(new Date(2024, 0, 7 + ((weekStartIndex() + i) % 7)).toLocaleDateString(undefined, { weekday: "narrow" }));
      names.forEach((x) => wrap.append(h("span", { class: "map-head" }, x)));
    }
    for (let i = 0; i < lead; i++) wrap.append(cell(null));
    cs.forEach((c) => wrap.append(cell(c)));
  } else {
    wrap.classList.add("map-months");
    const byMonth = new Map();
    for (const c of cs) {
      const k = c.date.slice(0, 7);
      if (!byMonth.has(k)) byMonth.set(k, []);
      byMonth.get(k).push(c);
    }
    for (const [k, list] of byMonth) {
      if (big) wrap.append(h("span", { class: "map-head map-month" },
        parseDate(k + "-01").toLocaleDateString(undefined, { month: "short" })));
      const days = new Array(31).fill(null);
      for (const c of list) days[Number(c.date.slice(8, 10)) - 1] = c;
      days.forEach((c) => wrap.append(cell(c)));
    }
  }
  return wrap;
}

// A line chart of a number tracker, like weight, for its tile or its full view.
function lineChart(tile, { big = false } = {}) {
  const pts = tile.series || [];
  if (!pts.length) return h("div", { class: "map-empty muted small" }, "Nothing logged");
  const first = tile.cells[0].date, last = tile.cells[tile.cells.length - 1].date;
  const span = Math.max(1, daysBetween(first, last));
  // Drawn on a 0–100 grid stretched to fill its box. Lines and dots keep their
  // thickness because their strokes don't scale, and each dot is a zero-length
  // line with round ends, so it stays round however the box is stretched.
  const vals = pts.map((p) => p[1]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi - lo < 1) { lo -= 0.5; hi += 0.5; }
  const x = (iso) => (daysBetween(first, iso) / span) * 100;
  const y = (v) => 100 - ((v - lo) / (hi - lo)) * 100;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "-2 -6 104 112");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("class", "line" + (big ? " line-big" : ""));
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `${tile.name}: from ${vals[0]} to ${vals[vals.length - 1]}`);
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(2)},${y(p[1]).toFixed(2)}`).join(" "));
  path.setAttribute("class", "line-path");
  svg.append(path);
  if (big || pts.length <= 40) {
    const labels = Object.fromEntries(tile.cells.map((c) => [c.date, c.label]));
    for (const [iso, v] of pts) {
      const a = document.createElementNS(ns, big ? "a" : "g");
      if (big) a.setAttribute("href", "#/day/" + iso);
      a.setAttribute("data-tip", `${dayLabel(iso)}: ${labels[iso] || v}`);
      const dot = document.createElementNS(ns, "path");
      dot.setAttribute("d", `M${x(iso).toFixed(2)},${y(v).toFixed(2)}h0`);
      dot.setAttribute("class", "line-dot");
      a.append(dot);
      svg.append(a);
    }
  }
  if (!big) return h("div", { class: "line-wrap" }, svg);
  const u = tile.unit ? " " + tile.unit : "";
  return h("div", { class: "line-wrap line-wrap-big" },
    h("div", { class: "line-scale muted small" },
      h("span", {}, fmtNum(+hi.toFixed(1)) + u), h("span", {}, fmtNum(+lo.toFixed(1)) + u)),
    svg);
}

// ---- tiles ------------------------------------------------------------------

function bigSize(text) {
  const n = String(text).length;
  return n <= 2 ? "n2" : n <= 3 ? "n3" : n <= 4 ? "n4" : n <= 5 ? "n5" : "n6";
}

// Each tile is a split-flap, like a train-station departures board. It's cut
// across the middle into four layers: the heatmap's top half waits behind the
// number's top half, and the heatmap's bottom half waits edge-on. On hover the
// number's top half falls forward, then the heatmap's bottom half drops into
// place. Leaving the tile runs it backwards.
function renderSquare(tile) {
  const [s, e] = rangeDates();
  const face = () => h("span", { class: "sq-face" },
    h("span", { class: "sq-big " + bigSize(tile.big) }, tile.big),
    h("span", { class: "sq-label" },
      tile.color ? h("span", { class: "sq-dot", style: `background: ${tile.color}` }) : null, tile.label),
    tile.goal ? h("span", { class: "sq-goal " + tile.goal.state }, tile.goal.text) : null);
  const map = () => h("span", { class: "sq-map" },
    tile.type === "number" ? lineChart(tile) : heatmap(tile, { mark: s === e ? s : null }));
  return h("a", { class: "sq", href: "#/tracker/" + tile.id, "aria-label": `${tile.label}: ${tile.big}${tile.goal ? ". Goal: " + tile.goal.text : ""}. Open its full view` },
    h("span", { class: "flap flap-top flap-still", "aria-hidden": "true" }, map()),
    h("span", { class: "flap flap-bottom flap-still" }, face()),
    h("span", { class: "flap flap-top flap-fall", "aria-hidden": "true" }, face()),
    h("span", { class: "flap flap-bottom flap-drop", "aria-hidden": "true" }, map()));
}

// ---- a tracker's full view ------------------------------------------------------

function renderDetail(t) {
  const rows = t.rows.length
    ? h("ul", { class: "detail-rows" }, ...t.rows.map((r) => h("li", {},
        h("a", { class: "detail-date", href: "#/day/" + r.date }, dayLabel(r.date)),
        r.items && r.items.length
          ? h("div", { class: "detail-items" }, ...r.items.map((it) => h("div", {}, ...linkify(it))))
          : h("span", {}, r.label))))
    : h("p", { class: "muted small" }, "Nothing logged in this range.");
  return h("section", { class: "card detail", "aria-label": t.name },
    h("div", { class: "detail-top" },
      h("a", { class: "text-btn back-btn", href: "#/", html: ICONS.left + "<span>Dashboard</span>" }),
      h("h2", { class: "detail-name" }, t.name)),
    h("div", { class: "detail-head" },
      h("div", { class: "detail-big" }, h("span", { class: "sq-big " + bigSize(t.big) }, t.big),
        h("span", { class: "sq-label" }, t.label),
        t.goal ? h("span", { class: "sq-goal " + t.goal.state }, t.goal.text) : null),
      h("div", { class: "detail-stats" }, ...t.stats.map(([k, v]) =>
        h("div", { class: "stat" }, h("span", { class: "stat-k" }, k), h("span", { class: "stat-v" }, v))))),
    h("div", { class: "detail-map" }, t.type === "number" ? lineChart(t, { big: true }) : heatmap(t, { links: true, big: true })),
    h("h3", { class: "card-title" }, t.type === "list" || t.type === "composite" ? "Logged" : "Days"),
    rows);
}

// ---- left column ------------------------------------------------------------

function renderSide(d) {
  const recent = d.recent.length
    ? h("ul", { class: "recent" }, ...d.recent.map((r) => h("li", {},
        h("a", { class: "recent-row", href: "#/day/" + r.date },
          h("span", { class: "mood-bar", style: `background: ${r.mood_level ? `var(--shade-${r.mood_level})` : "var(--empty)"}`,
            title: r.mood_label && d.mood_name ? `${d.mood_name}: ${r.mood_label}` : null }),
          h("span", { class: "recent-text" },
            h("span", { class: "recent-date" }, r.date === d.today ? "Today" : dayLabel(r.date),
              r.words ? h("span", { class: "muted" }, ` · ${r.words.toLocaleString()} words`) : null),
            h("span", { class: "recent-excerpt" }, r.excerpt || "No writing, trackers only"))))))
    : h("p", { class: "muted small" }, "Your entries will show up here once you start writing.");

  const past = d.on_this_day.map((o) => h("a", { class: "past", href: "#/day/" + o.date },
    h("span", { class: "past-label" }, o.years === 1 ? "A year ago today" : `${o.years} years ago today`),
    h("span", { class: "past-text" }, o.excerpt)));

  return h("aside", { class: "card dash-side", "aria-label": "Recent entries" },
    h("h2", { class: "card-title" }, "Recent entries"),
    recent,
    past.length ? h("div", { class: "on-this-day" }, ...past) : null);
}

// A notice listing notes with tracker values Station couldn't use (like
// "exercise: walk", where exercise expects sessions), each linked to its day.
function renderProblems(d) {
  const n = d.problem_count;
  return h("div", { class: "banner problems", role: "status" },
    h("p", {}, `${n === 1 ? "One value" : `${n} values`} in your notes couldn’t be used, so ${n === 1 ? "it’s" : "they’re"} left out of the dashboard. Open the day to fix or remove ${n === 1 ? "it" : "them"}:`),
    h("ul", {}, ...d.problems.map((p) => h("li", {},
      h("a", { href: "#/day/" + p.date }, dayLabel(p.date, { weekday: "short", month: "short", day: "numeric", year: "numeric" })),
      ` · ${p.tracker}: ${p.message}`))),
    n > d.problems.length ? h("p", { class: "muted small" }, `… and ${n - d.problems.length} more.`) : null);
}

// ---- priorities -------------------------------------------------------------------

// A todo's priority marker: click to go none → high → medium → low → none.
function prioButton(t) {
  const names = state.priorityTags || ["high", "medium", "low"];
  const level = t.priority || 0;
  const name = level ? names[3 - level] : "";
  const next = level === 0 ? 3 : level - 1;
  return h("button", {
    class: `prio prio-${level}`, title: level ? `Priority: ${name} (click to change)` : "Set a priority",
    "aria-label": level ? `Priority ${name}; change it` : `Set a priority for “${t.title}”`,
    onclick: async (e) => {
      e.preventDefault();
      try {
        await api("PUT", "todo/priority", { id: t.id, level: next });
        dash.data = null;
        if (state.view === "search") showSearch(srch.q); else rangeChanged();
      } catch (err) { setStatus("Couldn’t change the priority: " + err.message, true); }
    } });
}

// ---- a todo row, the same wherever todos are listed --------------------------
//
// Only the checkbox ticks a todo. Its text opens the day it was written, and
// each #tag on it searches for that tag.

function todoItem(t, { done = false, marks = null, colors = null, when = null, onToggle }) {
  const tags = t.tags || [];
  const full = t.title + (tags.length ? "  " + tags.map((x) => "#" + x).join(" ") : "");
  return h("li", { class: "todo one-line" + (done ? " was-done" : "") },
    done ? h("span", { class: "prio-space" }) : prioButton(t),
    h("input", { type: "checkbox", class: "todo-box", checked: done,
      "aria-label": done ? `Mark “${t.title}” not done` : `Mark “${t.title}” done`,
      onchange: (e) => onToggle(e.target.checked, e.target) }),
    h("a", { class: "todo-text", href: "#/day/" + t.date, title: `${full}\nOpen the day it was written` },
      ...(marks ? marked(t.title, marks) : [t.title]),
      ...tags.map((tag) => h("span", { class: "todo-chip", "data-tag": "#" + tag, title: `Everything tagged #${tag}`,
        style: colors && colors[tag] ? `color: ${colors[tag]}` : null }, " #" + tag))),
    h("a", { class: "todo-day", href: "#/day/" + t.date }, when || dayLabel(t.date, { month: "short", day: "numeric" })));
}

// Clicking a #tag (or @mention) anywhere in a list searches for it.
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-tag]");
  if (!el) return;
  e.preventDefault();
  e.stopPropagation();
  goSearch(el.getAttribute("data-tag"));
}, true);

// ---- the open todos (highest priority, then longest waiting), above recent entries ------------------------------------

function renderTodoPeek(d) {
  if (!d.todo_peek.length && !d.open_todos) return null;
  const more = d.open_todos - d.todo_peek.length;
  return h("section", { class: "card peek", "aria-label": "Open todos" },
    h("div", { class: "peek-head" },
      h("h2", { class: "card-title" }, "Todos"),
      h("a", { class: "peek-all", href: "#/todos" }, more > 0 ? `${more} more` : "Todos page")),
    d.todo_peek.length ? h("ul", { class: "todo-list" }, ...d.todo_peek.map((t) =>
      todoItem(t, { onToggle: (checked, box) => tickTodo(t, box) })))
      : null);
}

// Tick a todo from the dashboard's list, then show the list again without it.
async function tickTodo(t, box) {
  if (!box.checked) return;
  box.disabled = true;
  box.closest(".todo").classList.add("is-done");
  try {
    await api("PUT", "todo", { id: t.id, done: true });
    setTimeout(rangeChanged, 450);
  } catch (e) {
    box.checked = false;
    box.disabled = false;
    box.closest(".todo").classList.remove("is-done");
    setStatus("Couldn’t tick that todo: " + e.message, true);
  }
}

// ---- tooltip for squares and dots -------------------------------------------

(() => {
  const tip = () => document.getElementById("tip");
  const show = (el) => {
    const t = tip();
    t.textContent = el.getAttribute("data-tip");
    t.hidden = false;
    const r = el.getBoundingClientRect(), w = t.offsetWidth;
    const left = Math.min(window.innerWidth - w - 8, Math.max(8, r.left + r.width / 2 - w / 2));
    t.style.left = left + "px";
    t.style.top = (r.top - t.offsetHeight - 8) + "px";
  };
  const hide = () => { const t = tip(); if (t) t.hidden = true; };
  document.addEventListener("mouseover", (e) => { const el = e.target.closest("[data-tip]"); el ? show(el) : hide(); });
  document.addEventListener("focusin", (e) => { const el = e.target.closest("[data-tip]"); el ? show(el) : hide(); });
  document.addEventListener("scroll", hide, true);
  window.addEventListener("hashchange", hide);
})();
