"use strict";
/* The Todos page: for the chosen range, how many todos you completed in each
   tag, a chart of completions over the range, and every open and finished
   todo. Shares the dashboard's range bar. Uses h(), api() from app.js. */

const tdp = { data: null, showAll: new Set() };

// Load the Todos page for the chosen range from the server and draw it.
async function showTodoPage() {
  const root = document.getElementById("todo-page");
  if (!tdp.data) root.replaceChildren(h("p", { class: "dash-loading muted" }, "Loading…"));
  try {
    const { data } = await api("GET", "todos?" + rangeQuery());
    tdp.data = data;
    renderTodoPage();
  } catch (e) {
    root.replaceChildren(h("p", { class: "dash-loading" }, "The todos couldn’t load: " + e.message));
  }
}

// A tag as it's shown: "#home", or "No tag".
const tagName = (t) => (t === "untagged" ? "No tag" : "#" + t);

// A colour for each tag, from the theme, for the cards and chart.
function tagColors(tags) {
  const out = {};
  tags.forEach((g, i) => { out[g.tag] = g.tag === "untagged" ? "var(--muted)" : `var(--tracker-${(i % 5) + 1})`; });
  return out;
}

// Draw the Todos page: a card per tag, the chart, and the lists of open and finished todos.
function renderTodoPage() {
  const d = tdp.data;
  const colors = tagColors(d.tags);
  const root = document.getElementById("todo-page");
  const t = d.totals;
  const pr = d.priorities || { names: [], open: {} };
  const prioText = [3, 2, 1].filter((lv) => pr.open[lv]).map((lv) => `${pr.open[lv]} ${pr.names[3 - lv]}`).join(" · ");
  root.replaceChildren(h("div", { class: "dash-inner" },
    h("header", { class: "dash-head" },
      h("div", {}, h("h1", {}, "Todos"),
        h("p", { class: "muted" }, `${t.open} open` + (prioText ? ` (${prioText})` : "") + ` · ${t.done} done and ${t.added} added in this range`))),
    renderRangeBar(),
    d.tags.length ? h("div", { class: "tag-cards" }, ...d.tags.map((g) => h("section", { class: "card tag-card" },
      h("span", { class: "tag-dot", style: `background: ${colors[g.tag]}` }),
      h("span", { class: "tag-big" }, String(g.done)),
      h("span", { class: "tag-name" }, g.tag === "untagged" ? tagName(g.tag)
        : h("span", { "data-tag": "#" + g.tag, class: "tag-link", title: `Everything tagged #${g.tag}` }, tagName(g.tag)),
        h("span", { class: "muted" }, " done")),
      h("span", { class: "tag-sub" }, `${g.open} open · ${g.added} added`))))
      : h("p", { class: "muted" }, "No todos yet. Add one in any entry with  - [ ] something #home"),
    d.tags.length ? renderTodoChart(d, colors) : null,
    h("section", { class: "card", "aria-label": "Open todos" },
      h("h2", { class: "card-title" }, `Open · ${t.open}`),
      d.open.length ? h("div", { class: "todo-groups single" }, ...d.open.map((g) => todoGroup(g, colors)))
        : h("p", { class: "muted small" }, "Nothing open.")),
    renderAddTodo(),
    // The tiles above already give the counts; this is only for seeing which todos, or unticking one.
    h("details", { class: "card done-fold", "aria-label": "Completed Tasks" },
      h("summary", { class: "card-title" }, `Completed Tasks · ${t.done}`),
      d.done.length ? h("ul", { class: "todo-list" }, ...d.done.map((x) => todoRow(x, colors, true)))
        : h("p", { class: "muted small" }, "Nothing finished in this range."))));
}

// A box to add a todo to today's note: type it (tags and all) and press Enter.
function renderAddTodo() {
  const input = h("input", { type: "text", class: "add-todo-in", placeholder: "Add a todo, like  buy milk #home", "aria-label": "New todo", maxlength: "500" });
  return h("form", { class: "card add-todo", onsubmit: async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.disabled = true;
    try {
      await api("POST", "todo", { text });
      dash.data = null;
      await showTodoPage();
      document.querySelector(".add-todo-in")?.focus();
    } catch (err) {
      input.disabled = false;
      setStatus("Couldn’t add that todo: " + err.message, true);
    }
  } }, h("span", { class: "add-todo-box", "aria-hidden": "true", onclick: () => input.focus() }), input, h("button", { type: "submit", class: "link-btn" }, "Add"));
}

// One tag's open todos (the first twelve, with a button to show the rest).
function todoGroup(g, colors) {
  const LIMIT = 12, all = tdp.showAll.has(g.tag);
  const shown = all ? g.todos : g.todos.slice(0, LIMIT);
  return h("div", { class: "todo-group" },
    h("h3", { class: "todo-tag", style: `color: ${colors[g.tag]}` }, tagName(g.tag), h("span", { class: "muted" }, ` ${g.todos.length}`)),
    h("ul", { class: "todo-list" }, ...shown.map((x) => todoRow(x, colors, false))),
    g.todos.length > LIMIT ? h("button", { class: "link-btn more-btn", onclick: () => {
      all ? tdp.showAll.delete(g.tag) : tdp.showAll.add(g.tag);
      renderTodoPage();
    } }, all ? "Show fewer" : `Show all ${g.todos.length}`) : null);
}

// One todo in the Todos page's lists.
function todoRow(x, colors, done) {
  const when = done
    ? (x.dated ? `done ${dayLabel(x.done_on, { month: "short", day: "numeric" })}` : "ticked on its day")
    : null;
  return todoItem(x, { done, colors, when, onToggle: (checked, box) => setTodoDone(x, checked, box) });
}

// Tick or untick a todo from the Todos page, then show the page again.
async function setTodoDone(x, done, box) {
  box.disabled = true;
  try {
    await api("PUT", "todo", { id: x.id, done });
    dash.data = null;
    setTimeout(showTodoPage, 300);
  } catch (e) {
    box.checked = !done;
    box.disabled = false;
    setStatus("Couldn’t change that todo: " + e.message, true);
  }
}

// Completions over the range, stacked by tag: a bar per day, week or month.
function renderTodoChart(d, colors) {
  const series = d.series;
  const max = Math.max(1, ...series.map((b) => Object.values(b.counts).reduce((p, q) => p + q, 0)));
  const unitLabel = { day: "day", week: "week", month: "month" }[d.unit];
  const label = (b) => d.unit === "month"
    ? parseDate(b.start).toLocaleDateString(undefined, { month: "short" })
    : d.unit === "week" ? dayLabel(b.start, { month: "short", day: "numeric" })
    : String(parseDate(b.start).getDate());
  const every = Math.ceil(series.length / 16);
  const bars = series.map((b, i) => {
    const total = Object.values(b.counts).reduce((p, q) => p + q, 0);
    const parts = d.tags.filter((g) => b.counts[g.tag]).map((g) =>
      h("span", { class: "cbar-part", style: `height: ${(b.counts[g.tag] / max) * 100}%; background: ${colors[g.tag]}` }));
    const what = d.tags.filter((g) => b.counts[g.tag]).map((g) => `${b.counts[g.tag]} ${tagName(g.tag)}`).join(", ");
    const when = d.unit === "day" ? dayLabel(b.start) : d.unit === "week" ? `Week of ${dayLabel(b.start, { month: "short", day: "numeric" })}`
      : parseDate(b.start).toLocaleDateString(undefined, { month: "long", year: "numeric" });
    return h("div", { class: "cbar" + (b.future ? " future" : ""), "data-tip": `${when}: ${total ? what : "nothing done"}` },
      h("div", { class: "cbar-stack" }, ...parts.reverse()),
      h("span", { class: "cbar-label" }, i % every === 0 ? label(b) : ""));
  });
  return h("section", { class: "card todo-chart", "aria-label": `Todos done each ${unitLabel}` },
    h("div", { class: "peek-head" },
      h("h2", { class: "card-title" }, `Done each ${unitLabel}`),
      h("div", { class: "chart-legend" }, ...d.tags.map((g) => h("span", {},
        h("span", { class: "tag-dot", style: `background: ${colors[g.tag]}` }), tagName(g.tag))))),
    h("div", { class: "cbars", role: "img",
      "aria-label": `Todos done each ${unitLabel}: ` + series.map((b) => `${label(b)} ${Object.values(b.counts).reduce((p, q) => p + q, 0)}`).join(", ") },
      ...bars),
    h("div", { class: "cbars-scale muted small" }, `Tallest bar: ${max}`));
}
