"use strict";
/* Station's writing area: CodeMirror 5 with a live preview.

   Every line is read by parseLine(), which says how to style each part of the
   line and which markdown symbols can be hidden. CodeMirror uses the styles to
   colour the text; the preview hides the symbols on every line except the ones
   the cursor is on, so you see formatted text everywhere and plain markdown
   only where you're editing. */

// ---- reading a line of markdown ------------------------------------------------

const INLINE_SRC = [
  /(`+)([^`]|[^`][^]*?[^`])\1(?!`)/.source,               // 1,2   `code`
  /(\*\*)(?=\S)([^]*?\S)\*\*/.source,                      // 3,4   **strong**
  /(?<![\w])(__)(?=\S)([^]*?\S)__(?![\w])/.source,         // 5,6   __strong__
  /(\*)(?=[^\s*])([^]*?[^\s*])\*(?!\*)/.source,           // 7,8   *em*
  /(?<![\w])(_)(?=[^\s_])([^]*?[^\s_])_(?![\w])/.source,  // 9,10  _em_
  /(~~)(?=\S)([^]*?\S)~~/.source,                          // 11,12 ~~struck~~
  /(\[)([^\]\n]*)(\]\()(<[^>\n]+>|[^)\s]*)(\))/.source,  // 13-17 [text](url) or [text](<path with spaces>)
  /(<[a-zA-Z][\w+.-]*:[^>\s]+>|(?:https?|zotero|obsidian|file):\/\/[^\s<>()]+)/.source,  // 18    bare links
  /(?<![\w&\/])(#[A-Za-z][\w-]*)/.source,                  // 19    #tag
  /(!?\[\[)([^\]\n|]+)(?:\|([^\]\n]*))?(\]\])/.source,       // 20-23 [[Obsidian link|shown as]]
  /(\(done\s+\d{4}-\d{2}-\d{2}\)|✅\s*\d{4}-\d{2}-\d{2}|\[completion::\s*\d{4}-\d{2}-\d{2}\])/.source,  // 24 when a todo was done
  /(?<![\w@.\/])(@[A-Za-z][\w-]*)/.source,                           // 25    @mention
].join("|");

// Adds {from, to, cls} spans and {from, to, kind} hideable marks for the
// inline markdown in text, which starts at offset in its line.
function parseInline(text, offset, spans, marks) {
  const re = new RegExp(INLINE_SRC, "g");
  let m;
  while ((m = re.exec(text))) {
    const a = offset + m.index, b = a + m[0].length;
    if (m[1]) {
      const n = m[1].length;
      spans.push({ from: a, to: b, cls: "md-code" });
      marks.push({ from: a, to: a + n, kind: "hide" }, { from: b - n, to: b, kind: "hide" });
    } else if (m[3] || m[5] || m[7] || m[9]) {
      const mark = m[3] || m[5] || m[7] || m[9];
      const inner = m[4] ?? m[6] ?? m[8] ?? m[10];
      const n = mark.length, cls = n === 2 ? "md-strong" : "md-em";
      spans.push({ from: a, to: b, cls }, { from: a, to: a + n, cls: "md-hm" }, { from: b - n, to: b, cls: "md-hm" });
      marks.push({ from: a, to: a + n, kind: "hide" }, { from: b - n, to: b, kind: "hide" });
      parseInline(inner, a + n, spans, marks);
    } else if (m[11]) {
      spans.push({ from: a, to: b, cls: "md-del" }, { from: a, to: a + 2, cls: "md-hm" }, { from: b - 2, to: b, cls: "md-hm" });
      marks.push({ from: a, to: a + 2, kind: "hide" }, { from: b - 2, to: b, kind: "hide" });
    } else if (m[13]) {
      const t0 = a + 1, t1 = t0 + m[14].length;
      spans.push({ from: a, to: t0, cls: "md-ls" }, { from: t0, to: t1, cls: "md-link" },
                 { from: t1, to: t1 + 2, cls: "md-ls" }, { from: t1 + 2, to: b - 1, cls: "md-url" },
                 { from: b - 1, to: b, cls: "md-ls" });
      marks.push({ from: a, to: t0, kind: "hide" }, { from: t1, to: b, kind: "hide" });
    } else if (m[18]) {
      spans.push({ from: a, to: b, cls: "md-url" });
    } else if (m[19]) {
      const p = (window.PRIORITY_TAGS || []).indexOf(m[19].slice(1).toLowerCase());
      spans.push({ from: a, to: b, cls: p >= 0 ? `md-tag md-prio-${3 - p}` : "md-tag" });
    } else if (m[25]) {
      spans.push({ from: a, to: b, cls: "md-mention" });
    } else if (m[24]) {
      spans.push({ from: a, to: b, cls: "md-donedate" });
    } else if (m[20]) {
      // [[path/photo.jpg]] shows as "photo.jpg"; [[x|shown]] shows as "shown".
      const open = m[20].length, inner0 = a + open;
      const shown = m[22] !== undefined ? m[22] : m[21].split("/").pop();
      const shownStart = m[22] !== undefined ? inner0 + m[21].length + 1 : inner0 + m[21].length - shown.length;
      spans.push({ from: a, to: b, cls: "md-ls" }, { from: shownStart, to: shownStart + shown.length, cls: "md-link" });
      marks.push({ from: a, to: shownStart, kind: "hide" }, { from: shownStart + shown.length, to: b, kind: "hide" });
    }
    if (m[0].length === 0) re.lastIndex++;
  }
}

// state.fence carries an open ``` block from one line to the next.
function parseLine(line, state) {
  const spans = [], marks = [];
  let lineCls = null, m;
  const fence = line.match(/^\s{0,3}(`{3,}|~{3,})/);
  if (state.fence) {
    if (fence && fence[1][0] === state.fence[0] && fence[1].length >= state.fence.length) state.fence = null;
    return { lineCls: "md-pre-line", spans: [{ from: 0, to: line.length, cls: "md-pre" }], marks };
  }
  if (fence) {
    state.fence = fence[1];
    return { lineCls: "md-pre-line", spans: [{ from: 0, to: line.length, cls: "md-pre" }], marks };
  }
  if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) {
    return { lineCls: "md-hr-line", spans: [{ from: 0, to: line.length, cls: "md-hr" }],
             marks: [{ from: 0, to: line.length, kind: "hide" }] };
  }
  if ((m = line.match(/^(\s{0,3})(#{1,6})(\s+|$)(.*)$/))) {
    const start = m[1].length, end = start + m[2].length + m[3].length;
    lineCls = "md-h" + m[2].length;
    spans.push({ from: 0, to: line.length, cls: "md-h" }, { from: start, to: end, cls: "md-hm" });
    marks.push({ from: 0, to: end, kind: "hide" });
    parseInline(m[4], end, spans, marks);
  } else if ((m = line.match(/^(\s*>+\s?)(.*)$/))) {
    lineCls = "md-q-line";
    spans.push({ from: 0, to: line.length, cls: "md-q" }, { from: 0, to: m[1].length, cls: "md-hm" });
    marks.push({ from: 0, to: m[1].length, kind: "hide" });
    parseInline(m[2], m[1].length, spans, marks);
  } else if ((m = line.match(/^(\s*)([-*+]|\d{1,9}[.)])(\s+)(\[[ xX]\])?(\s*)(.*)$/))) {
    const i0 = m[1].length, i1 = i0 + m[2].length, i2 = i1 + m[3].length;
    const ordered = /\d/.test(m[2]);
    spans.push({ from: i0, to: i1, cls: "md-li" });
    let restStart = i2;
    if (m[4]) {
      const done = /x/i.test(m[4]);
      const c0 = i2, c1 = c0 + 3;
      spans.push({ from: c0, to: c1, cls: "md-li" });
      // "- [ ]" shows as a checkbox; the space after it stays as the gap.
      marks.push({ from: i0, to: c1, kind: done ? "checked" : "check", box: c0 });
      restStart = c1 + m[5].length;
      if (done) spans.push({ from: restStart, to: line.length, cls: "md-done" });
      lineCls = "md-task-line";
    } else if (!ordered) {
      marks.push({ from: i0, to: i1, kind: "bullet" });
    }
    parseInline(m[6], restStart, spans, marks);
  } else {
    parseInline(line, 0, spans, marks);
  }
  return { lineCls, spans, marks };
}

// Turns overlapping spans into back-to-back pieces with combined classes.
function flatten(spans, length) {
  const cls = Array.from({ length }, () => []);
  for (const s of spans) for (let i = s.from; i < s.to && i < length; i++) cls[i].push(s.cls);
  const out = [];
  for (let i = 0; i < length; i++) {
    const c = [...new Set(cls[i])].join(" ") || null;
    const last = out[out.length - 1];
    if (last && last.cls === c) last.to = i + 1;
    else out.push({ to: i + 1, cls: c });
  }
  return out;
}

CodeMirror.defineMode("station-md", () => ({
  startState: () => ({ fence: null, pieces: [], i: 0, lineCls: null }),
  copyState: (s) => ({ fence: s.fence, pieces: s.pieces, i: s.i, lineCls: s.lineCls }),
  blankLine: (s) => (s.fence ? "line-md-pre-line" : null),
  token(stream, state) {
    if (stream.sol()) {
      const r = parseLine(stream.string, state);
      state.pieces = flatten(r.spans, stream.string.length);
      state.i = 0;
      state.lineCls = r.lineCls;
    }
    const piece = state.pieces[state.i++];
    if (!piece) { stream.skipToEnd(); return null; }
    stream.pos = piece.to;
    let style = piece.cls;
    if (state.lineCls) {
      style = (style ? style + " " : "") + "line-" + state.lineCls;
      state.lineCls = null;
    }
    return style;
  },
}));

// ---- the editor -----------------------------------------------------------------

function createEditor(textarea, { onChange, onSaveKey, onPrevDay, onNextDay, onOpenLink, onStatus, onSuggest, onAddWord, onSearch, onNotes }) {
  const cm = CodeMirror.fromTextArea(textarea, {
    mode: "station-md",
    lineWrapping: true,
    inputStyle: "contenteditable",
    spellcheck: true,
    autocorrect: true,
    autocapitalize: true,
    viewportMargin: Infinity,
    indentUnit: 2,
    tabSize: 4,
    cursorBlinkRate: 600,
    extraKeys: {
      "Ctrl-S": () => onSaveKey(),
      "Shift-Ctrl-L": (cm) => pickFileLink(cm, onStatus),
      "Alt-Left": () => onPrevDay(),
      "Alt-Right": () => onNextDay(),
      "Enter": continueList,
      "Tab": (cm) => cm.execCommand(cm.somethingSelected() ? "indentMore" : "insertSoftTab"),
      "Shift-Tab": "indentLess",
    },
  });
  const ed = { cm, marks: [], revealed: "", loading: false, curLine: null };

  cm.on("change", (_cm, change) => {
    updateEmpty(ed);
    schedulePreview(ed, true);
    if (!ed.loading) onChange();
  });
  cm.on("cursorActivity", () => schedulePreview(ed, false));
  // Typing [[ offers the vault's notes to link to.
  if (onNotes) attachNotePicker(cm, onNotes);
  // A #tag or @mention works like a link: click it to see every entry with it.
  // On the line being edited it's ordinary text, so it can be changed.
  cm.on("mousedown", (_cm, e) => {
    if (e.button !== 0 || !onSearch) return;
    const el = e.target.closest && e.target.closest(".cm-md-tag, .cm-md-mention");
    if (!el || e.target.closest(".md-active")) return;
    const pos = cm.coordsChar({ left: e.clientX, top: e.clientY }, "window");
    const tag = tagAt(cm.getLine(pos.line), pos.ch) || el.textContent.trim();
    if (/^[#@][A-Za-z]/.test(tag)) { e.preventDefault(); onSearch(tag); }
  });
  // Ctrl+click a link to open it; a plain click places the cursor as usual.
  cm.on("mousedown", (_cm, e) => {
    if (!(e.ctrlKey || e.metaKey) || e.button !== 0) return;
    const pos = cm.coordsChar({ left: e.clientX, top: e.clientY }, "window");
    const url = linkAt(cm.getLine(pos.line), pos.ch);
    if (url) { e.preventDefault(); onOpenLink(url); return; }
    // Ctrl+click a #tag or @mention to search for it.
    const tag = tagAt(cm.getLine(pos.line), pos.ch);
    if (tag && onSearch) { e.preventDefault(); onSearch(tag); }
  });
  // Files dragged in from the Files app become links named after the file.
  cm.on("drop", (_cm, e) => {
    const uris = (e.dataTransfer.getData("text/uri-list") || "").split(/\r?\n/)
      .map((u) => u.trim()).filter((u) => u && !u.startsWith("#") && /^file:\/\//i.test(u));
    if (!uris.length) return;
    e.preventDefault();
    const pos = cm.coordsChar({ left: e.clientX, top: e.clientY }, "window");
    cm.replaceRange(uris.map(fileLink).join("\n"), pos);
  });
  cm.getWrapperElement().addEventListener("mousemove", (e) => {
    cm.getWrapperElement().classList.toggle("ctrl-held", e.ctrlKey || e.metaKey);
  });
  cm.on("focus", () => schedulePreview(ed, true));
  cm.on("blur", () => schedulePreview(ed, true));

  ed.setValue = (text) => {
    ed.loading = true;
    cm.setValue(text);
    cm.clearHistory();
    cm.setCursor(0, 0);
    cm.scrollTo(0, 0);
    ed.loading = false;
    updateEmpty(ed);
    refreshPreview(ed, true);
  };
  ed.getValue = () => cm.getValue();
  ed.spell = { words: null, personal: new Set(), ignored: new Set(), marks: [], timer: 0 };
  ed.setSpelling = (words, personal) => {
    ed.spell.words = words;
    ed.spell.personal = personal || new Set();
    markSpelling(ed);
    // Station's own checking replaces the browser's, so words aren't underlined twice.
    cm.getInputField().setAttribute("spellcheck", words ? "false" : "true");
  };
  const respell = () => { clearTimeout(ed.spell.timer); ed.spell.timer = setTimeout(() => markSpelling(ed), 350); };
  cm.on("change", respell);
  cm.on("blur", respell);
  cm.getWrapperElement().addEventListener("contextmenu", (e) => editorMenu(ed, e, { onSuggest, onAddWord, onOpenLink, onSearch }));
  ed.cursorToEnd = () => cm.setCursor(cm.lineCount(), 0);
  ed.cursorAt = (index) => cm.setCursor(cm.posFromIndex(index));
  ed.insert = (text) => {
    const pos = cm.getCursor();
    const before = cm.getLine(pos.line).slice(0, pos.ch);
    cm.replaceSelection((before && !/\s$/.test(before) ? " " : "") + text);
    cm.focus();
  };
  ed.focus = () => cm.focus();
  ed.refresh = () => { cm.refresh(); refreshPreview(ed, true); };
  return ed;
}

// ---- [[ links to other notes ------------------------------------------------------------

// Typing [[ (or ![[) opens a list of the vault's notes under the cursor, narrowed as you type.
// Up and Down choose, Enter or Tab links the note, Esc closes. The list is fetched with
// onNotes(text) and each note has a "link": what goes between the brackets.
function attachNotePicker(cm, onNotes) {
  let box = null, items = [], active = 0, start = null, asked = 0;
  const OPEN = /\[\[([^\]\n|#]*)$/;

  const keys = {
    Up: () => move(-1), Down: () => move(1),
    Enter: () => choose(active), Tab: () => choose(active),
    Esc: () => close(),
  };

  function close() {
    if (!box) return;
    box.remove();
    box = null;
    start = null;
    cm.removeKeyMap(keys);
  }

  function move(step) {
    if (!items.length) return CodeMirror.Pass;
    active = (active + step + items.length) % items.length;
    draw();
  }

  // Replace what was typed after [[ with the chosen note's link, and finish the brackets.
  function choose(i) {
    const note = items[i];
    if (!note) return CodeMirror.Pass;
    const cur = cm.getCursor();
    let end = cur;
    if (cm.getRange(cur, { line: cur.line, ch: cur.ch + 2 }) === "]]") end = { line: cur.line, ch: cur.ch + 2 };
    cm.replaceRange(note.link + "]]", start, end);
    close();
    cm.focus();
  }

  function draw() {
    if (!box) {
      box = h("div", { class: "spell-menu note-picker", role: "listbox", "aria-label": "Notes to link to" });
      box.addEventListener("mousedown", (e) => e.preventDefault());   // keep the cursor in the text
      document.body.append(box);
      cm.addKeyMap(keys);
      const at = cm.cursorCoords(cm.getCursor(), "window");
      box.style.left = Math.min(at.left, window.innerWidth - 300) + "px";
      box.style.top = (at.bottom + 4) + "px";
    }
    box.replaceChildren(...(items.length ? items.map((n, i) => h("button", {
      class: "spell-item" + (i === active ? " active" : ""), type: "button", role: "option",
      "aria-selected": String(i === active), title: n.path,
      onclick: () => choose(i),
    }, h("span", {}, n.name), n.link !== n.name ? h("span", { class: "ctx-key" }, n.path) : null))
      : [h("div", { class: "spell-none" }, "No notes match")]));
    box.querySelector(".active")?.scrollIntoView({ block: "nearest" });
  }

  // Look at the text before the cursor: still inside an unfinished [[ ? Then show the matches.
  async function update(opening) {
    const cur = cm.getCursor();
    const before = cm.getLine(cur.line).slice(0, cur.ch);
    const m = OPEN.exec(before);
    if (!m || (!box && !opening)) return close();
    start = { line: cur.line, ch: cur.ch - m[1].length };
    const mine = ++asked;
    let found = [];
    try { found = await onNotes(m[1]); } catch { found = []; }
    if (mine !== asked || (!box && !opening)) return;        // a newer keystroke has taken over
    items = found;
    if (!box || active >= items.length) active = 0;
    draw();
  }

  cm.on("inputRead", (_cm, change) => { if (change.origin === "+input") update(true); });
  cm.on("cursorActivity", () => { if (box) update(false); });
  cm.on("blur", () => close());
  cm.on("change", (_cm, change) => { if (box && change.origin === "+delete") update(false); });
}

// The #tag or @mention at a position in a line, if there is one.
function tagAt(line, ch) {
  const re = /(?<![\w&\/])#[A-Za-z][\w-]*|(?<![\w@.\/])@[A-Za-z][\w-]*/g;
  let m;
  while ((m = re.exec(line))) if (ch >= m.index && ch <= m.index + m[0].length) return m[0];
  return null;
}

// The web address of the link at position ch in a line, if there is one.
function linkAt(line, ch) {
  const re = /\[([^\]\n]*)\]\((?:<([^>\n]+)>|([a-zA-Z][\w+.-]*:[^)\s]+|~?\/[^)\s]*))\)|<([a-zA-Z][\w+.-]*:[^>\s]+)>|((?:https?|zotero|obsidian|file):\/\/[^\s<>()]+[^\s<>().,;:!?'"])|(!?\[\[[^\]\n]+\]\])/g;
  let m;
  while ((m = re.exec(line))) {
    if (ch >= m.index && ch <= m.index + m[0].length) return m[2] || m[3] || m[4] || m[5] || m[6];
  }
  return null;
}

// Done dates, in any of the three ways Station reads them (see entries.py's DONE_RE).
const DONE_PATTERN = /\s*(?:\(done\s+\d{4}-\d{2}-\d{2}\)|✅\s*\d{4}-\d{2}-\d{2}|\[completion::\s*\d{4}-\d{2}-\d{2}\])\s*/gu;

// How a done date is written, in the style chosen in Settings.
function doneMarker(day) {
  const style = (window.state && state.settings && state.settings.done_style) || "plain";
  if (style === "tasks") return "✅ " + day;
  if (style === "dataview") return `[completion:: ${day}]`;
  return `(done ${day})`;
}

// ---- spellchecking --------------------------------------------------------------

// Parts of a line that aren't prose: links and their addresses, code, tags,
// file paths, e-mail addresses.
function notProse(line) {
  const out = [];
  const re = /[a-zA-Z][\w+.-]*:\/\/\S+|\]\([^)]*\)|<[^>]*>|`[^`]*`|!?\[\[[^\]]*\]\]|(?<![\w&])#[A-Za-z][\w-]*|(?<![\w@.])@[A-Za-z][\w-]*|\S+@\S+\.\S+|~?\/[\w.~\/-]+|\b[A-Z0-9]{8}\b/g;
  let m;
  while ((m = re.exec(line))) out.push([m.index, m.index + m[0].length]);
  return out;
}

// True if a word is spelled right, using the dictionary, your own words and words you've
// ignored.
function spelledRight(ed, word) {
  const { words, personal, ignored } = ed.spell;
  let w = word.replace(/’/g, "'").replace(/^'+|'+$/g, "");
  if (w.length < 2 || /\d/.test(w) || ignored.has(w)) return true;
  if (w.includes("-")) return w.split("-").every((p) => !p || spelledRight(ed, p));
  const cap = w[0].toUpperCase() + w.slice(1).toLowerCase();
  for (const form of [w, w.toLowerCase(), cap]) {
    if (words.has(form) || personal.has(form)) {
      if (form === w || w[0] === w[0].toUpperCase()) return true;
    }
  }
  if (w.endsWith("'s")) return spelledRight(ed, w.slice(0, -2));
  return false;
}

// Underline misspelled words: every line is read again after a pause in
// typing. Code blocks and the word being typed are left alone.
function markSpelling(ed) {
  const cm = ed.cm;
  cm.operation(() => {
    for (const m of ed.spell.marks) m.clear();
    ed.spell.marks = [];
    if (!ed.spell.words) return;
    const cur = cm.hasFocus() ? cm.getCursor() : null;
    let fence = false;
    const re = /[A-Za-z\u00C0-\u024F’']+(?:-[A-Za-z\u00C0-\u024F’']+)*/g;
    for (let i = 0, n = cm.lineCount(); i < n; i++) {
      const line = cm.getLine(i);
      if (/^\s{0,3}(```|~~~)/.test(line)) { fence = !fence; continue; }
      if (fence) continue;
      const skip = notProse(line);
      let m;
      re.lastIndex = 0;
      while ((m = re.exec(line))) {
        const a = m.index, b = a + m[0].length;
        if (cur && cur.line === i && cur.ch >= a && cur.ch <= b) continue;   // still being typed
        if (skip.some(([x, y]) => a < y && b > x) || spelledRight(ed, m[0])) continue;
        ed.spell.marks.push(cm.markText({ line: i, ch: a }, { line: i, ch: b }, { className: "cm-spell-error" }));
      }
    }
  });
}

// The word at a position in a line, with where it starts and ends.
function wordAt(line, ch) {
  const re = /[A-Za-z\u00C0-\u024F’']+(?:-[A-Za-z\u00C0-\u024F’']+)*/g;
  let m;
  while ((m = re.exec(line))) {
    if (ch >= m.index && ch <= m.index + m[0].length) return { word: m[0], from: m.index, to: m.index + m[0].length };
  }
  return null;
}

// The right-click menu in the writing area: spelling suggestions for a
// misspelled word, opening a link or a tag, and Cut, Copy, Paste, Select all.
function editorMenu(ed, e, { onSuggest, onAddWord, onOpenLink, onSearch }) {
  const cm = ed.cm;
  e.preventDefault();
  const pos = cm.coordsChar({ left: e.clientX, top: e.clientY }, "window");
  // A right-click outside the selection moves the cursor there, as in other editors.
  const inSelection = cm.listSelections().some((r) => {
    const a = cm.indexFromPos(r.anchor), b = cm.indexFromPos(r.head), p = cm.indexFromPos(pos);
    return a !== b && p >= Math.min(a, b) && p <= Math.max(a, b);
  });
  if (!inSelection) cm.setCursor(pos);
  const line = cm.getLine(pos.line);
  const items = [];

  const hit = ed.spell.words ? wordAt(line, pos.ch) : null;
  if (!inSelection && hit && !notProse(line).some(([a, b]) => hit.from < b && hit.to > a) && !spelledRight(ed, hit.word)) {
    const from = { line: pos.line, ch: hit.from }, to = { line: pos.line, ch: hit.to };
    items.push(onSuggest(hit.word).then((list) => list.length
      ? list.map((sug) => ({ label: sug, cls: "spell-sugg", action: () => cm.replaceRange(sug, from, to, "+spell") }))
      : [{ note: "No suggestions" }]));
    items.push({ label: `Add “${hit.word}” to dictionary`, cls: "spell-extra", action: async () => {
      await onAddWord(hit.word);
      ed.spell.personal.add(hit.word.replace(/’/g, "'"));
      ed.setSpelling(ed.spell.words, ed.spell.personal);
    } });
    items.push({ label: "Ignore for now", cls: "spell-extra", action: () => {
      ed.spell.ignored.add(hit.word.replace(/’/g, "'"));
      ed.setSpelling(ed.spell.words, ed.spell.personal);
    } });
    items.push("-");
  }
  const url = linkAt(line, pos.ch);
  const tag = tagAt(line, pos.ch);
  if (url) items.push({ label: "Open link", action: () => onOpenLink(url) }, "-");
  else if (tag && onSearch) items.push({ label: `Show entries with ${tag}`, action: () => onSearch(tag) }, "-");

  const has = cm.somethingSelected();
  items.push(
    { label: "Cut", key: "Ctrl+X", disabled: !has, action: async () => { if (await copyText(cm.getSelection())) cm.replaceSelection(""); } },
    { label: "Copy", key: "Ctrl+C", disabled: !has, action: () => copyText(cm.getSelection()) },
    { label: "Paste", key: "Ctrl+V", action: async () => { const t = await readClipboard(); if (t != null) cm.replaceSelection(t); } },
    "-",
    { label: "Select all", key: "Ctrl+A", action: () => cm.execCommand("selectAll") });
  showMenu(e.clientX, e.clientY, items, { focusBack: () => cm.focus() });
}

// A markdown link to a file:// address, named after the file.
function fileLink(uri, name) {
  if (!name) {
    const last = decodeURIComponent(uri.replace(/\/+$/, "").split("/").pop() || "file");
    name = last.replace(/\.[^.]+$/, "") || last;
  }
  return `[${name.replace(/[\[\]]/g, "")}](${uri})`;
}

// Ctrl+Shift+L: choose a file in the system's file dialog and link to it.
async function pickFileLink(cm, onStatus) {
  const api = window.pywebview && window.pywebview.api;
  if (!api || !api.pick_file) {
    onStatus("The file picker works in Station’s own window. Here, drag a file in or type its link.");
    return;
  }
  const chosen = await api.pick_file();
  if (chosen) cm.replaceSelection(fileLink(chosen.uri, chosen.name));
  cm.focus();
}

// Mark the editor as empty or not (an empty one shows its hint text).
function updateEmpty(ed) {
  ed.cm.getWrapperElement().classList.toggle("is-empty", ed.cm.getValue() === "");
}

// Pressing Enter on a list item starts the next one; on an empty item, ends the list.
function continueList(cm) {
  if (cm.somethingSelected()) return CodeMirror.Pass;
  const pos = cm.getCursor(), line = cm.getLine(pos.line);
  const m = line.match(/^(\s*)([-*+]|(\d{1,9})([.)]))(\s+)(\[[ xX]\]\s+)?/);
  if (!m || pos.ch < m[0].length) return CodeMirror.Pass;
  if (line.slice(m[0].length).trim() === "") {
    cm.replaceRange("", { line: pos.line, ch: 0 }, { line: pos.line, ch: line.length });
    return;
  }
  const marker = m[3] ? `${Number(m[3]) + 1}${m[4]}` : m[2];
  cm.replaceSelection("\n" + m[1] + marker + m[5] + (m[6] ? "[ ] " : ""));
}

// Update the formatted look soon, once the browser is ready to draw (several requests become
// one).
function schedulePreview(ed, force) {
  if (ed.frame) cancelAnimationFrame(ed.frame);
  ed.frame = requestAnimationFrame(() => { ed.frame = 0; refreshPreview(ed, force); });
}

// Lines with the cursor (or a selection) on them show their markdown.
function activeLines(cm) {
  if (!cm.hasFocus()) return new Set();
  const out = new Set();
  for (const r of cm.listSelections()) {
    const a = Math.min(r.anchor.line, r.head.line), b = Math.max(r.anchor.line, r.head.line);
    for (let i = a; i <= b; i++) out.add(i);
  }
  return out;
}

// Hide the markdown symbols on every line except those being edited, and mark the current
// line.
function refreshPreview(ed, force) {
  const cm = ed.cm;
  const active = activeLines(cm);
  const key = [...active].join(",");
  if (!force && key === ed.revealed) return;
  ed.revealed = key;
  cm.operation(() => {
    for (const mk of ed.marks) mk.clear();
    ed.marks = [];
    if (ed.curLine !== null) cm.removeLineClass(ed.curLine, "background", "md-cur");
    ed.curLine = null;
    for (const h of ed.activeHandles || []) cm.removeLineClass(h, "wrap", "md-active");
    ed.activeHandles = [...active].map((i) => cm.addLineClass(i, "wrap", "md-active"));
    const head = cm.getCursor("head");
    if (cm.hasFocus() && !cm.somethingSelected()) {
      ed.curLine = cm.getLineHandle(head.line);
      cm.addLineClass(ed.curLine, "background", "md-cur");
    }
    const state = { fence: null };
    const n = cm.lineCount();
    for (let i = 0; i < n; i++) {
      const r = parseLine(cm.getLine(i), state);
      if (active.has(i)) continue;
      for (const mk of r.marks) {
        const from = { line: i, ch: mk.from }, to = { line: i, ch: mk.to };
        const opts = { replacedWith: widget(ed, mk), atomic: true, clearWhenEmpty: false };
        if (mk.kind === "check" || mk.kind === "checked") opts.handleMouseEvents = true;
        ed.marks.push(cm.markText(from, to, opts));
      }
    }
  });
}

// What replaces a hidden piece of markdown on screen: a checkbox, a bullet, or nothing.
function widget(ed, mk) {
  if (mk.kind === "bullet") {
    const s = document.createElement("span");
    s.className = "md-bullet";
    s.textContent = "•";
    return s;
  }
  if (mk.kind === "check" || mk.kind === "checked") {
    const box = document.createElement("input");
    box.type = "checkbox";
    box.className = "md-check";
    box.checked = mk.kind === "checked";
    box.setAttribute("aria-label", box.checked ? "Done; mark as not done" : "Mark as done");
    box.addEventListener("mousedown", (e) => e.preventDefault());
    box.addEventListener("click", (e) => {
      e.preventDefault();
      const mark = ed.marks.find((x) => x.replacedWith === box);
      const found = mark && mark.find();
      if (!found) return;
      const line = found.from.line;
      const text = ed.cm.getLine(line);
      const at = text.indexOf("[", found.from.ch);
      if (at < 0) return;
      // Ticking adds the day it was done, in the style chosen in Settings
      // ("(done 2026-12-26)" unless changed); unticking takes it away.
      const done = mk.kind !== "checked";
      let next = text.slice(0, at) + (done ? "[x]" : "[ ]") + text.slice(at + 3);
      next = next.replace(DONE_PATTERN, " ").replace(/\s+$/, "");
      if (done) next += " " + doneMarker(isoDate(new Date()));
      ed.cm.replaceRange(next, { line, ch: 0 }, { line, ch: text.length }, "+toggle");
    });
    return box;
  }
  const s = document.createElement("span");
  s.className = "md-hidden";
  return s;
}
