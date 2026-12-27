"use strict";
/* Station's own right-click menu. The app's window switches off the usual
   one, so this provides Cut, Copy, Paste and Select all, in the writing area
   and in every text box, plus spelling suggestions and link actions in the
   writing area (those are added by editor.js). */

const menu = { el: null };

// Close the right-click menu, if one is open.
function closeMenu() {
  if (menu.el) { menu.el.remove(); menu.el = null; }
  document.removeEventListener("mousedown", menuAway, true);
}
// Close the menu when the mouse is pressed anywhere outside it.
function menuAway(e) { if (menu.el && !menu.el.contains(e.target)) closeMenu(); }

// items: {label, action, disabled, cls}, "-" for a line between groups, or a
// promise of more items (filled in when it resolves, e.g. spelling suggestions).
function showMenu(x, y, items, { focusBack } = {}) {
  closeMenu();
  const el = document.createElement("div");
  el.className = "spell-menu ctx-menu";
  el.setAttribute("role", "menu");
  const build = (list) => {
    const frag = document.createDocumentFragment();
    for (const it of list) {
      if (it === "-") { const hr = document.createElement("div"); hr.className = "ctx-line"; frag.append(hr); continue; }
      if (it && typeof it.then === "function") {
        const holder = document.createElement("div");
        holder.className = "ctx-pending";
        holder.textContent = "Looking…";
        frag.append(holder);
        it.then((more) => { holder.replaceWith(build(more || [])); }).catch(() => holder.remove());
        continue;
      }
      if (it.note) {
        const n = document.createElement("span");
        n.className = "spell-none";
        n.textContent = it.note;
        frag.append(n);
        continue;
      }
      const b = document.createElement("button");
      b.className = "spell-item " + (it.cls || "");
      b.setAttribute("role", "menuitem");
      b.textContent = it.label;
      if (it.key) { const k = document.createElement("span"); k.className = "ctx-key"; k.textContent = it.key; b.append(k); }
      b.disabled = !!it.disabled;
      b.addEventListener("mousedown", (e) => e.preventDefault());   // keep the text's selection
      b.addEventListener("click", async () => { closeMenu(); await it.action(); if (focusBack) focusBack(); });
      frag.append(b);
    }
    return frag;
  };
  el.append(build(items));
  el.addEventListener("keydown", (e) => {
    const buttons = [...el.querySelectorAll("button:not(:disabled)")];
    const i = buttons.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); closeMenu(); if (focusBack) focusBack(); }
    if (e.key === "ArrowDown") { e.preventDefault(); buttons[(i + 1) % buttons.length]?.focus(); }
    if (e.key === "ArrowUp") { e.preventDefault(); buttons[(i - 1 + buttons.length) % buttons.length]?.focus(); }
  });
  document.body.append(el);
  const r = el.getBoundingClientRect();
  el.style.left = Math.max(4, Math.min(x, window.innerWidth - r.width - 8)) + "px";
  el.style.top = Math.max(4, Math.min(y + 2, window.innerHeight - r.height - 8)) + "px";
  menu.el = el;
  document.addEventListener("mousedown", menuAway, true);
  return el;
}

// ---- the clipboard ------------------------------------------------------------

async function copyText(text) {
  let done = false;
  try { await navigator.clipboard.writeText(text); done = true; } catch { /* the window may refuse */ }
  if (!done) { try { done = document.execCommand("copy"); } catch { /* try the desktop */ } }
  // Also hand it to the desktop's clipboard directly, in case the window kept it to itself.
  try { const { data } = await api("PUT", "clipboard", { text }); done = done || data.ok; } catch { /* fine */ }
  if (!done) setStatus("Press Ctrl+C to copy. (Station couldn’t reach the clipboard; installing wl-clipboard lets it.)", true);
  return done;
}

// The clipboard's text: from the window if it allows that, else from the desktop, else ask for
// Ctrl+V.
async function readClipboard() {
  try { return await navigator.clipboard.readText(); } catch { /* the window may refuse */ }
  try {
    const { data } = await api("GET", "clipboard");
    if (data.available) return data.text;
  } catch { /* nothing else to try */ }
  setStatus("Press Ctrl+V to paste. (Station couldn’t read the clipboard; installing wl-clipboard lets it.)", true);
  return null;
}

// ---- text boxes outside the writing area ----------------------------------------

document.addEventListener("contextmenu", (e) => {
  const box = e.target.closest("input, textarea");
  if (!box || e.target.closest(".CodeMirror")) return;
  if (box.type && !["text", "search", "number", "url", "email", "textarea"].includes(box.type) && box.tagName !== "TEXTAREA") return;
  e.preventDefault();
  box.focus();
  const sel = () => box.value.slice(box.selectionStart ?? 0, box.selectionEnd ?? 0);
  const has = sel().length > 0;
  const put = (text) => {
    box.setRangeText(text, box.selectionStart ?? box.value.length, box.selectionEnd ?? box.value.length, "end");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  };
  showMenu(e.clientX, e.clientY, [
    { label: "Cut", key: "Ctrl+X", disabled: !has || box.readOnly, action: async () => { if (await copyText(sel())) put(""); } },
    { label: "Copy", key: "Ctrl+C", disabled: !has, action: () => copyText(sel()) },
    { label: "Paste", key: "Ctrl+V", disabled: box.readOnly, action: async () => { const t = await readClipboard(); if (t != null) put(t); } },
    "-",
    { label: "Select all", key: "Ctrl+A", action: () => box.select() },
  ], { focusBack: () => box.focus() });
});
