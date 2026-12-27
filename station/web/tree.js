"use strict";
/* The Journal's left pane: every day with an entry, by year and month,
   newest first. The year and month of the day being shown start open. */

const tree = { data: null, open: new Set(), shownFor: null, hidden: false };

try { tree.hidden = localStorage.getItem("station-tree-hidden") === "1"; } catch { /* no storage */ }

// Load the list of entries from the server, open the right year and month, and draw it.
async function showTree(date) {
  try {
    tree.data = (await api("GET", "calendar")).data;
  } catch { return; }
  if (tree.shownFor !== date.slice(0, 7)) {
    // Moving to another month opens that month (and its year), so the day
    // shown can be found; within a month, the list stays as you left it.
    tree.open.add(date.slice(0, 4));
    tree.open.add(date.slice(0, 7));
    tree.shownFor = date.slice(0, 7);
  }
  renderTree(date);
}

// Draw the list of entries: years, then months, then days, folded open or closed.
function renderTree(current) {
  const root = document.getElementById("tree");
  document.getElementById("day").classList.toggle("tree-hidden", tree.hidden);
  const toggle = h("button", { class: "ghost-btn tree-toggle", html: tree.hidden ? ICONS.right : ICONS.left,
    "aria-label": tree.hidden ? "Show the list of entries" : "Hide the list of entries",
    title: tree.hidden ? "Show entries" : "Hide entries",
    onclick: () => {
      tree.hidden = !tree.hidden;
      try { localStorage.setItem("station-tree-hidden", tree.hidden ? "1" : "0"); } catch { /* no storage */ }
      renderTree(current);
      if (editor) requestAnimationFrame(() => editor.refresh());
    } });
  if (tree.hidden) return root.replaceChildren(toggle);
  const d = tree.data;
  const monthName = (m) => new Date(2024, m - 1, 1).toLocaleDateString(undefined, { month: "long" });
  const fold = (key, label, count, children) => {
    const det = h("details", { class: "tree-fold", open: tree.open.has(key) },
      h("summary", {}, h("span", { class: "tree-label" }, label), h("span", { class: "tree-count" }, String(count))),
      children);
    det.addEventListener("toggle", () => { det.open ? tree.open.add(key) : tree.open.delete(key); });
    return det;
  };
  const list = (d && d.years.length) ? d.years.map((y) => fold(String(y.year), String(y.year), y.count,
      h("div", { class: "tree-months" }, ...y.months.map((m) => {
        const key = `${y.year}-${String(m.month).padStart(2, "0")}`;
        return fold(key, monthName(m.month), m.count, h("ul", { class: "tree-days" }, ...m.days.map((day) => {
          const dt = parseDate(day.date);
          return h("li", {}, h("a", {
              class: "tree-day" + (day.date === current ? " current" : ""), href: "#/day/" + day.date,
              "aria-current": day.date === current ? "page" : null,
              title: day.excerpt || "No writing, trackers only" },
            h("span", { class: "tree-dot", style: day.mood ? `background: var(--shade-${day.mood})` : "" }),
            h("span", { class: "tree-dow" }, dt.toLocaleDateString(undefined, { weekday: "short" })),
            h("span", { class: "tree-dnum" }, String(dt.getDate())),
            h("span", { class: "tree-words" }, day.words ? day.words.toLocaleString() : "")));
        })));
      }))))
    : [h("p", { class: "muted small tree-empty" }, "Your entries will be listed here by date.")];
  const collapse = h("button", { class: "ghost-btn", html: ICONS.collapse, "aria-label": "Collapse all years and months",
    title: "Collapse all",
    onclick: () => {
      tree.open.clear();
      for (const det of root.querySelectorAll("details[open]")) det.open = false;
    } });
  root.replaceChildren(h("div", { class: "tree-head" }, h("span", { class: "card-title" }, "Entries"),
    h("span", { class: "tree-tools" }, collapse, toggle)), ...list);
  const cur = root.querySelector(".tree-day.current");
  if (cur) cur.scrollIntoView({ block: "nearest" });
}
