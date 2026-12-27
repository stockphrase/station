"use strict";
/* Search: words, "phrases", #tags and @mentions, with a minus to leave
   something out. Results are entries (with highlighted snippets) and todos;
   an empty search lists every tag and mention. Uses h(), api() from app.js. */

const srch = { q: "", data: null, show: "all" };

// Search for something: go to the Search page with it filled in.
function goSearch(q) {
  q = (q || "").trim();
  location.hash = "#/search" + (q ? "?q=" + encodeURIComponent(q) : "");
}

// Ask the server for the results of a search and show them.
async function showSearch(q) {
  srch.q = q;
  const root = document.getElementById("search-page");
  if (!srch.data) root.replaceChildren(h("p", { class: "dash-loading muted" }, "Searching…"));
  try {
    const { data } = await api("GET", "search?q=" + encodeURIComponent(q));
    if (srch.q !== q) return;
    srch.data = data;
    renderSearch();
  } catch (e) {
    root.replaceChildren(h("p", { class: "dash-loading" }, "Search didn’t work: " + e.message));
  }
}

// Text with some ranges highlighted.
function marked(text, marks) {
  const out = [];
  let at = 0;
  for (const [a, b] of marks || []) {
    if (a < at) continue;
    if (a > at) out.push(text.slice(at, a));
    out.push(h("mark", {}, text.slice(a, b)));
    at = b;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}

// Draw the Search page: the box, the tabs, and the entries and todos found (or every tag and
// mention).
function renderSearch() {
  const d = srch.data;
  const root = document.getElementById("search-page");
  const box = h("input", { type: "search", class: "search-big", value: srch.q, placeholder: "Search your journal and todos",
    "aria-label": "Search", spellcheck: "false",
    onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); goSearch(e.target.value); } } });
  const help = h("p", { class: "muted small search-help" },
    "Words, ", h("code", {}, "\"exact phrases\""), ", ", h("code", {}, "#tags"), " and ", h("code", {}, "@mentions"),
    "; put a minus in front to leave something out, like ", h("code", {}, "-#work"), ".");
  let body;
  if (d.empty) {
    const chips = (list, prefix) => list.length
      ? h("div", { class: "chips" }, ...list.map((x) => h("button", { class: "chip", onclick: () => goSearch(prefix + x.name),
          title: `On ${x.days} day${x.days === 1 ? "" : "s"}, most recently ${dayLabel(x.last)}` },
          prefix + x.name, h("span", { class: "muted" }, " " + x.days))))
      : h("p", { class: "muted small" }, prefix === "#" ? "No tags yet." : "No mentions yet. Write @Sam or @Lisbon in an entry to mention someone or somewhere.");
    body = [h("section", { class: "card" }, h("h2", { class: "card-title" }, "Tags"), chips(d.tags, "#")),
            h("section", { class: "card" }, h("h2", { class: "card-title" }, "Mentions"), chips(d.mentions, "@"))];
  } else {
    const c = d.counts;
    const tabs = h("div", { class: "range-kinds search-tabs", role: "group", "aria-label": "Show" },
      ...[["all", `All ${c.entries + c.todos}`], ["entries", `Entries ${c.entries}`], ["todos", `Todos ${c.todos}`]]
        .map(([k, label]) => h("button", { class: "range-kind", "aria-pressed": String(srch.show === k),
          onclick: () => { srch.show = k; renderSearch(); } }, label)));
    const entries = srch.show !== "todos" ? h("section", { class: "card" },
      h("h2", { class: "card-title" }, c.entries === 1 ? "1 entry" : `${c.entries} entries`),
      d.entries.length ? h("ul", { class: "results" }, ...d.entries.map((e) => h("li", {},
        h("a", { class: "result", href: "#/day/" + e.date },
          h("span", { class: "result-date" }, dayLabel(e.date, { weekday: "short", month: "short", day: "numeric", year: "numeric" })),
          ...e.snippets.map((s) => h("span", { class: "result-snippet" },
            s.field ? h("span", { class: "result-field" }, s.field + ": ") : null,
            s.before ? "… " : "", ...marked(s.text, s.marks), s.after ? " …" : ""))))))
        : h("p", { class: "muted small" }, "No entries match.")) : null;
    const todos = srch.show !== "entries" ? h("section", { class: "card" },
      h("h2", { class: "card-title" }, c.todos === 1 ? "1 todo" : `${c.todos} todos`),
      d.todos.length ? h("ul", { class: "todo-list" }, ...d.todos.map((t) => todoItem(t, {
          done: t.done, marks: t.marks,
          when: t.done && t.done_on ? `done ${dayLabel(t.done_on, { month: "short", day: "numeric" })}` : null,
          onToggle: async (checked, box) => {
            box.disabled = true;
            try { await api("PUT", "todo", { id: t.id, done: checked }); dash.data = null; showSearch(srch.q); }
            catch (err) { box.checked = !checked; box.disabled = false; setStatus("Couldn’t change that todo: " + err.message, true); }
          } })))
        : h("p", { class: "muted small" }, "No todos match.")) : null;
    body = [tabs, h("div", { class: "search-cols" + (srch.show === "all" ? "" : " one") }, entries, todos)];
  }
  root.replaceChildren(h("div", { class: "dash-inner search-inner" },
    h("header", { class: "dash-head" }, h("div", {}, h("h1", {}, "Search"))),
    box, help, ...body));
  box.focus();
  box.setSelectionRange(box.value.length, box.value.length);
}

