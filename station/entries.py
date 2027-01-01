"""Daily entry files.

An entry is ``entries/YYYY/MM/YYYY-MM-DD.md``:

    ---
    date: 2026-12-25
    mood: 7
    exercise:
    - type: walk
      duration: 45
    ---

    Free-form writing...

    - [ ] Renew car registration #home

The YAML block holds tracked values. Keys the app doesn't recognise (from a
retired or renamed tracker, or typed by hand) are always kept as they are.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

FENCE = "---"

# Priority symbols the Obsidian Tasks plugin uses: 3 is high, 2 medium, 1 low.
PRIORITY_SYMBOLS = {"🔺": 3, "⏫": 3, "🔼": 2, "🔽": 1, "⏬": 1}
PRIORITY_SYMBOL_RE = re.compile("\\s*[" + "".join(PRIORITY_SYMBOLS) + "]\\uFE0F?")

# When a todo was done. Station reads three ways of writing it, and writes the
# one chosen in settings.yaml (done_style):
#     plain      "(done 2026-12-26)"         the default: plain text
#     tasks      "✅ 2026-12-26"              what the Obsidian Tasks plugin uses
#     dataview   "[completion:: 2026-12-26]"  what the Dataview plugin (and Tasks) can use
DONE_RE = re.compile(r"\s*(?:\(done\s+(\d{4}-\d{2}-\d{2})\)|✅\s*(\d{4}-\d{2}-\d{2})"
                     r"|\[completion::\s*(\d{4}-\d{2}-\d{2})\])\s*")
DONE_STYLES = ("plain", "tasks", "dataview")


def done_date(m: "re.Match") -> str:
    """The date from a match of DONE_RE, whichever way it was written."""
    return m.group(1) or m.group(2) or m.group(3)


def done_marker(day: str, style: str = "plain") -> str:
    """How a done date is written after a todo, in the chosen style."""
    if style == "tasks":
        return f"✅ {day}"
    if style == "dataview":
        return f"[completion:: {day}]"
    return f"(done {day})"
# A checklist line: optional indent, a bullet (- * or +), [ ] or [x], then the
# todo's text. The (?P<name>…) parts give each piece a name to read it by.
TODO_RE = re.compile(r"^(?P<indent>\s*)(?P<bullet>[-*+])\s+\[(?P<mark>[ xX])\]\s+(?P<text>.*?)\s*$")
# A #tag: # then a letter, then letters, digits, _ or -. "(?<![\w&/])" means
# "not straight after a letter, & or /", so "C#", "&#39;" and URLs don't count.
TAG_RE = re.compile(r"(?<![\w&/])#([A-Za-z][\w-]*)")
# A file named like 2026-12-25.md (the original naming, before patterns).
FILENAME_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.md$")


# PyYAML can read YAML with a fast part written in C (libyaml), which most
# systems have. It reads exactly the same way as the plain-Python reader, just
# several times faster, which matters when thousands of notes are read at once.
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_yaml(text: str):
    """Read YAML text safely (no running of code), as fast as this system allows."""
    return yaml.load(text, Loader=_YAML_LOADER)


class EntryError(ValueError):
    """A problem with an entry, such as a properties block that can't be read; its message says
    what's wrong."""
    pass


class _Dumper(yaml.SafeDumper):
    """Writes text with line breaks as an indented block, which reads naturally:

        reading:
        - |-
          The Overstory, ch. 14
          Review: https://example.com/review
    """


def _represent_str(dumper: yaml.SafeDumper, data: str):
    """Write text that has line breaks as an indented block (|), which is easier to read than
    quoted text."""
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _represent_str)


def _represent_none(dumper, data):
    """Write an empty property as "subject:" with nothing after it (as Obsidian
    does), rather than "subject: null"."""
    return dumper.represent_scalar("tag:yaml.org,2002:null", "")


_Dumper.add_representer(type(None), _represent_none)


@dataclass
class Todo:
    """One todo found in a note: its day, its line in the note, its text, whether it's done, and
    its tags."""
    date: dt.date
    line: int           # 0-based line number within the body
    text: str           # without the checkbox, tags kept
    done: bool
    tags: list[str] = field(default_factory=list)
    done_on: dt.date | None = None   # from a done date like "(done 2026-12-26)", if it has one

    @property
    def title(self) -> str:
        """The todo text without its tags or done date."""
        return parse_todo_text(self.text).title


@dataclass
class Entry:
    """One day's note: its date, its properties (the YAML block at the top) and the writing
    below."""
    date: dt.date
    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""
    path: Path | None = None
    # Order of the properties as they were in the file, and whether it had a
    # date property. None for an entry that isn't from a file yet.
    file_keys: list[str] | None = None

    # ---- reading ----------------------------------------------------------

    @classmethod
    def parse(cls, text: str, *, date: dt.date | None = None, path: Path | None = None) -> "Entry":
        """Read a note's text: split off the properties block, read it, and keep the rest as the
        writing."""
        meta: dict[str, Any] = {}
        body = text
        lines = text.split("\n")
        if lines and lines[0].strip() == FENCE:
            end = next((i for i in range(1, len(lines)) if lines[i].strip() == FENCE), None)
            if end is None:
                raise EntryError(f"{path or 'entry'}: the YAML block is missing its closing ---")
            raw = "\n".join(lines[1:end])
            try:
                loaded = load_yaml(raw) if raw.strip() else {}
            except yaml.YAMLError as e:
                raise EntryError(f"{path or 'entry'}: the YAML block can't be read ({e})") from None
            if loaded is None:
                loaded = {}
            if not isinstance(loaded, dict):
                raise EntryError(f"{path or 'entry'}: the YAML block must be a set of key: value lines")
            meta = loaded
            body = "\n".join(lines[end + 1:])
            if body.startswith("\n"):
                body = body[1:]
        file_date = meta.get("date")
        if isinstance(file_date, str):
            try:
                file_date = dt.date.fromisoformat(file_date)
            except ValueError:
                file_date = None
        if isinstance(file_date, dt.datetime):
            file_date = file_date.date()
        d = date or (file_date if isinstance(file_date, dt.date) else None)
        if d is None:
            raise EntryError(f"{path or 'entry'}: no date in the file name or YAML block")
        file_keys = list(meta.keys())
        meta["date"] = d
        return cls(date=d, meta=meta, body=body, path=path, file_keys=file_keys)

    @classmethod
    def read(cls, path: Path, date: dt.date | None = None) -> "Entry":
        """Read a note from its file."""
        d = date or date_from_filename(path.name)
        return cls.parse(path.read_text(encoding="utf-8"), date=d, path=path)

    # ---- writing ----------------------------------------------------------

    def render(self, order: list[str] | None = None) -> str:
        """Serialise to markdown. ``order`` lists tracker ids in display order.

        Properties that aren't trackers (like Obsidian's tags or aliases) stay
        where they were in the file. Tracker values are kept together, in
        tracker order, where the first of them was (or at the end). A file
        that had no date property doesn't get one, since its name already
        says the date, so notes made by other programs, like Obsidian's daily
        notes, stay as they were. A new entry starts with its date."""
        # Empty properties (like "tags:" or a template's "subject:") are kept:
        # they're fields waiting to be filled in. Removing a property is done
        # with set(key, None), which takes the key out altogether.
        meta = dict(self.meta)
        meta.pop("date", None)
        tracker_ids = [k for k in (order or []) if k in meta]
        tracked = set(tracker_ids)
        ordered: dict[str, Any] = {}
        if self.file_keys is None or "date" in self.file_keys:
            ordered["date"] = self.date
        placed = False
        for k in self.file_keys or []:
            if k == "date" or k not in meta:
                continue
            if k in tracked:
                if not placed:
                    for t in tracker_ids:
                        ordered[t] = meta[t]
                    placed = True
                continue
            ordered[k] = meta[k]
        if not placed:
            for t in tracker_ids:
                ordered[t] = meta[t]
        for k, v in meta.items():
            if k not in ordered:
                ordered[k] = v
        if not ordered:
            body = self.body.rstrip("\n")
            return body + "\n" if body else ""
        block = yaml.dump(ordered, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                          default_flow_style=False, width=100).rstrip("\n")
        body = self.body.rstrip("\n")
        return f"{FENCE}\n{block}\n{FENCE}\n\n{body}\n" if body else f"{FENCE}\n{block}\n{FENCE}\n"

    def write(self, path: Path | None = None, order: list[str] | None = None) -> Path:
        """Save the note to its file, safely: written to a temporary file first, then swapped
        into place."""
        target = path or self.path
        if target is None:
            raise EntryError("no path to write the entry to")
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".md.tmp")
        tmp.write_text(self.render(order), encoding="utf-8")
        tmp.replace(target)
        self.path = target
        return target

    # ---- values -------------------------------------------------------------

    def get(self, key: str) -> Any:
        """A property's value, or None if the note doesn't have it."""
        return self.meta.get(key)

    def set(self, key: str, value: Any) -> None:
        """Set a property; setting it to None removes it."""
        if key == "date":
            raise EntryError("the date can't be changed this way")
        if value is None:
            self.meta.pop(key, None)
        else:
            self.meta[key] = value

    # ---- derived ------------------------------------------------------------

    @property
    def word_count(self) -> int:
        """How many words the note's writing has (see count_words for what's left out)."""
        return count_words(self.body)

    @property
    def todos(self) -> list[Todo]:
        """Every todo in the note."""
        return parse_todos(self.body, self.date)

    def excerpt(self, length: int = 140) -> str:
        """First prose of the entry, skipping headings, todos and blank lines."""
        parts = []
        for line in self.body.split("\n"):
            s = line.strip()
            if not s or s.startswith("#") or TODO_RE.match(line) or s.startswith(("```", ">")):
                continue
            parts.append(re.sub(r"^[-*+]\s+", "", s))
            if sum(len(p) for p in parts) >= length:
                break
        text = " ".join(parts)
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"[*_`]", "", text)
        if len(text) > length:
            text = text[:length].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
        return text


# ---- helpers -----------------------------------------------------------------


def date_from_filename(name: str) -> dt.date | None:
    """The date in a file name like 2026-12-25.md, or None if the name isn't a date."""
    m = FILENAME_RE.match(name)
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


# ---- the Todo section ---------------------------------------------------------------
#
# A note's todos live under a "Todo" heading (# Todo, ## Todos, ## To-do …).
# Station shows them in the panel and the rest of the note in the writing area.

TODO_HEADING_RE = re.compile(r"^(#{1,6})\s+to[\s-]?dos?\s*:?\s*$", re.I)
HEADING_RE = re.compile(r"^(#{1,6})\s")


@dataclass
class TodoSection:
    """A note split in two: its writing, and the todos under its Todo heading."""
    writing: str                  # the note without its Todo section
    heading: str | None           # e.g. "# Todo", or None if the note has none
    items: list[dict]             # {"text", "done", "done_on"} for each todo in it
    other: list[str]              # any other lines in the section, kept as they are


def split_todo_section(body: str) -> TodoSection:
    """Separate a note's Todo section (the checklist under '# Todo') from the rest of its
    writing."""
    lines = body.split("\n")
    start = next((i for i, l in enumerate(lines) if TODO_HEADING_RE.match(l.strip())), None)
    if start is None:
        return TodoSection(body, None, [], [])
    level = len(TODO_HEADING_RE.match(lines[start].strip()).group(1))
    end = next((i for i in range(start + 1, len(lines))
                if (m := HEADING_RE.match(lines[i])) and len(m.group(1)) <= level), len(lines))
    items, other = [], []
    for line in lines[start + 1:end]:
        m = TODO_RE.match(line)
        if m:
            text = m.group("text").strip()
            if not text:
                continue                      # an empty "- [ ]" from a template
            when = DONE_RE.search(text)
            done = m.group("mark") in "xX"
            items.append({"text": DONE_RE.sub(" ", text).strip(), "done": done,
                          "done_on": done_date(when) if (done and when) else None})
        elif line.strip():
            other.append(line)
    writing = "\n".join(lines[:start] + lines[end:]).strip("\n")
    return TodoSection(writing, lines[start].strip(), items, other)


def join_todo_section(writing: str, heading: str | None, items: list[dict], other: list[str],
                      today: dt.date | None = None, style: str = "plain") -> str:
    """The note's text again, with its Todo section at the end (none if it's empty)."""
    out = writing.rstrip("\n")
    if not items and not other:
        return out
    lines = []
    for it in items:
        text = re.sub(r"\s+", " ", str(it.get("text", ""))).strip()
        text = DONE_RE.sub(" ", text).strip()
        if not text:
            continue
        if it.get("done"):
            day = it.get("done_on") or (today or dt.date.today()).isoformat()
            lines.append(f"- [x] {text} {done_marker(day, style)}")
        else:
            lines.append(f"- [ ] {text}")
    if not lines and not other:
        return out
    section = (heading or "# Todo") + "\n" + "\n".join(lines + other)
    return (out + "\n\n" if out else "") + section


def todo_priority(text: str, tags: list[str], priority_tags: list[str]) -> int:
    """3 for high, 2 medium, 1 low, 0 none: from a priority tag, or a Tasks symbol."""
    names = [t.lower() for t in priority_tags][:3]
    for i, name in enumerate(names):
        if name in tags:
            return 3 - i
    for sym, level in PRIORITY_SYMBOLS.items():
        if sym in text:
            return level
    return 0


@dataclass
class TodoText:
    """What a todo's text says: its title and tags, its priority and when it was done."""
    title: str            # the text without tags, priority symbols or a done date
    tags: list[str]       # every #tag, lower case, priority tags included
    priority: int         # 3 high, 2 medium, 1 low, 0 none
    done_on: str | None   # "2026-12-26" if the text has a done date, else None


def parse_todo_text(text: str, priority_tags: list[str] | tuple[str, ...] = ()) -> TodoText:
    """The one place a todo's text is taken apart (everything that shows a todo uses this, so
    they always agree)."""
    tags = [t.lower() for t in TAG_RE.findall(text)]
    title = re.sub(r"\s{2,}", " ", TAG_RE.sub("", PRIORITY_SYMBOL_RE.sub(" ", DONE_RE.sub(" ", text)))).strip()
    when = DONE_RE.search(text)
    return TodoText(title, tags, todo_priority(text, tags, list(priority_tags)),
                    done_date(when) if when else None)


def with_priority(text: str, level: int, priority_tags: list[str], style: str = "plain") -> str:
    """A todo's text with its priority changed (3 high, 2 medium, 1 low, 0 none): the old
    priority tag or symbol is taken off and the new tag put at the end, ahead of the done date,
    which is kept."""
    names = [t.lower() for t in priority_tags][:3]
    done = DONE_RE.search(text)
    text = DONE_RE.sub(" ", text)
    for name in names:
        text = re.sub(rf"(?<![\w&/])#{re.escape(name)}(?![\w-])", " ", text, flags=re.I)
    text = PRIORITY_SYMBOL_RE.sub(" ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if level:
        text += f" #{names[3 - level]}"
    if done:
        text += " " + done_marker(done_date(done), style)
    return text


def parse_todos(body: str, d: dt.date) -> list[Todo]:
    """Find every checklist line (- [ ] or - [x]) in a note's writing, skipping code blocks."""
    todos = []
    in_code = False
    for i, line in enumerate(body.split("\n")):
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        m = TODO_RE.match(line)
        if m and m.group("text"):
            text = m.group("text")
            tags = [t.lower() for t in TAG_RE.findall(text)]
            done = m.group("mark") in "xX"
            when = DONE_RE.search(text)
            done_on = None
            if done and when:
                try:
                    done_on = dt.date.fromisoformat(done_date(when))
                except ValueError:
                    pass
            todos.append(Todo(d, i, text, done, tags, done_on))
    return todos


# A word: starts and ends with a letter or digit, and may have ' or - inside (don't, well-being).
_WORD_RE = re.compile(r"[^\W_](?:[\w’'-]*[^\W_])?", re.UNICODE)


# A heading that is only a date, like "# 20261226" or "## 2026-12-26".
_DATE_HEADING = re.compile(r"^\s*#{1,6}\s+[\d\s./-]+\s*$")


def count_words(body: str) -> int:
    """Words of writing, skipping markdown syntax, links' URLs, tags, code
    blocks, and headings that are only a date (a note's date title)."""
    body = "\n".join(l for l in body.split("\n") if not _DATE_HEADING.match(l))
    text = re.sub(r"```.*?(```|\Z)", " ", body, flags=re.S)       # fenced code
    text = re.sub(r"`[^`\n]*`", " ", text)                          # inline code
    text = re.sub(r"!\[\[[^\]\n]*\]\]", " ", text)                       # embedded files: ![[photo.jpg]]
    text = re.sub(r"\[\[[^\]\n|]*\|([^\]\n]*)\]\]", r"\1", text)          # [[note|shown]] counts as "shown"
    text = re.sub(r"\[\[(?:[^\]\n]*/)?([^\]\n/]*?)(?:\.\w+)?\]\]", r"\1", text)  # [[folder/note]] as "note"
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)          # links keep their text
    text = re.sub(r"https?://\S+", " ", text)                       # bare URLs
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)             # comments
    text = re.sub(r"(?m)^\s*[-*+]\s+\[[ xX]\]\s+", " ", text)       # checkboxes
    text = re.sub(r"(?m)^\s*(#{1,6}\s+|[-*+]\s+|\d+[.)]\s+|>\s*)", " ", text)  # headings, bullets, quotes
    text = TAG_RE.sub(" ", text)                                    # #tags
    text = DONE_RE.sub(" ", text)                                   # done dates
    return len(_WORD_RE.findall(text))
