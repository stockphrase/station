"""The journal folder and everything the app does with it.

Layout of a journal folder:

    Journal/
      entries/2026/12/2026-12-25.md one file per day
      trackers.yaml                tracker definitions
      settings.yaml                theme and preferences
      themes/*.yaml                colour themes, editable

The app's own config (which folder is your journal) is in
~/.config/station/config.yaml, and the index cache is in ~/.cache/station.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .entries import Entry, EntryError, load_yaml
from .layout import DEFAULT_FOLDER, DEFAULT_FORMAT, Layout, format_date, render_template
from .entries import count_words
from .index import Index, SyncResult
from .themes import Theme, load_themes, write_builtin_themes
from .trackers import Tracker, TrackerError, TrackerSet, square, ID_RE

CURSOR = "{{cursor}}"

DEFAULT_TEMPLATE = """\
# {{date:YYYYMMDD}}

{{cursor}}

# Todo
- [ ] 
"""

DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "ember",
    "follow_system": False,   # switch between light_theme and dark_theme with the desktop
    "light_theme": "meadow",
    "dark_theme": "ember",
    "week_start": "monday",
    "writing_font": "mono",   # mono, serif or sans
    # How many open todos and recent entries the dashboard lists.
    # How done dates are written after ticked todos: plain "(done 2026-12-26)",
    # tasks "✅ 2026-12-26" (Obsidian Tasks plugin) or dataview "[completion:: 2026-12-26]".
    "done_style": "plain",
    "dashboard_todos": 5,
    # Tags that set a todo's priority, highest first. They aren't categories.
    "priority_tags": ["high", "medium", "low"],
    "dashboard_recent": 6,
    # Spellcheck language, from the system's dictionaries (e.g. en_US, en_GB), or "" for off.
    "spellcheck": "en_US",
    # Where entries are kept and what they're called. The folder can be
    # inside an Obsidian vault; the pattern uses Obsidian's date tokens.
    "entries_folder": DEFAULT_FOLDER,
    "entry_format": DEFAULT_FORMAT,
    # The template for each new day's note: a markdown file, relative to the
    # journal folder or a full path (an Obsidian template works too). Empty
    # for none.
    "entry_template": "templates/daily.md",
    # Older, simpler setting: just a first line, used when there's no template.
    "entry_title": "",
    # Kinds of link Station may open besides web, email, Zotero and Obsidian
    # links, which always open. For example: [onenote, logseq]
    "link_schemes": [],
    # Where attached files are copied: a folder at the top of the Obsidian
    # vault the entries are in, or else of the journal folder.
    "attachments_folder": "attachments",
}


def _xdg(var: str, fallback: str) -> Path:
    """A standard Linux folder (like ~/.config), honouring the XDG_… setting if the system has
    one."""
    return Path(os.environ.get(var) or Path.home() / fallback)


def config_dir() -> Path:
    """Where Station keeps its own setup: ~/.config/station."""
    return _xdg("XDG_CONFIG_HOME", ".config") / "station"


def cache_dir() -> Path:
    """Where Station keeps its index: ~/.cache/station."""
    return _xdg("XDG_CACHE_HOME", ".cache") / "station"


def saved_journal_path() -> Path | None:
    """The journal folder chosen with 'station init', or None if there isn't one yet."""
    cfg = config_dir() / "config.yaml"
    old = _xdg("XDG_CONFIG_HOME", ".config") / "lantern" / "config.yaml"
    if not cfg.exists() and old.exists():
        # This program used to be called Lantern: carry its setup over.
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
    if not cfg.exists():
        return None
    data = load_yaml(cfg.read_text(encoding="utf-8")) or {}
    p = data.get("journal")
    return Path(p).expanduser() if p else None


def save_journal_path(path: Path) -> None:
    """Remember which folder is the journal."""
    cfg = config_dir() / "config.yaml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(yaml.safe_dump({"journal": str(path)}), encoding="utf-8")


def check_not_future(d: dt.date) -> None:
    """Station doesn't make notes for days that haven't happened yet."""
    if d > dt.date.today():
        raise EntryError(f"{d:%A, %B} {d.day} hasn't happened yet, so it can't have an entry")


@dataclass
class Cell:
    """One day's square for one tracker."""
    date: dt.date
    level: int
    tone: str | None
    value: Any
    summary: float | None


class Journal:
    """A journal folder and everything Station does with it: notes, trackers, settings, themes,
    todos."""
    def __init__(self, root: Path, *, cache: Path | None = None):
        """Open an existing journal folder: read its trackers and settings, and open its index."""
        self.root = Path(root).expanduser().resolve()
        if not self.root.is_dir():
            raise FileNotFoundError(f"no journal folder at {self.root}")
        self.trackers_file = self.root / "trackers.yaml"
        self.settings_file = self.root / "settings.yaml"
        self.themes_dir = self.root / "themes"
        self.trackers = TrackerSet.load(self.trackers_file)
        if self.themes_dir.is_dir():
            write_builtin_themes(self.themes_dir)  # adds theme files new in this version; never overwrites
            self._ensure_template()
        key = hashlib.sha1(str(self.root).encode()).hexdigest()[:12]
        self.layout = self._layout(self.settings)
        self.index = Index((cache or cache_dir()) / f"index-{key}.sqlite",
                           self.layout, self.trackers, self.trackers_file)
        self.index.count_words = self.words

    # ---- setup -----------------------------------------------------------

    @classmethod
    def create(cls, root: Path, *, starter_trackers: bool = True, **kw) -> "Journal":
        """Make a new journal folder (or fill in what an existing one is missing) and open it."""
        root = Path(root).expanduser()
        root.mkdir(parents=True, exist_ok=True)
        if not (root / "trackers.yaml").exists():
            ts = TrackerSet.defaults() if starter_trackers else TrackerSet([])
            ts.save(root / "trackers.yaml")
        if not (root / "settings.yaml").exists():
            (root / "settings.yaml").write_text(
                "# Station settings\n" + yaml.safe_dump(DEFAULT_SETTINGS, sort_keys=False),
                encoding="utf-8")
        write_builtin_themes(root / "themes")
        j = cls(root, **kw)
        j._ensure_template()
        j.entries_dir.mkdir(parents=True, exist_ok=True)
        return j

    def close(self) -> None:
        """Close the journal's index."""
        self.index.close()

    def sync(self, full: bool = False) -> SyncResult:
        """Bring the index up to date with the notes on disk."""
        return self.index.sync(full=full)

    def reload_trackers(self) -> None:
        """Re-read trackers.yaml after it changed, and rebuild the index."""
        self.trackers = TrackerSet.load(self.trackers_file)
        self.index.trackers = self.trackers
        self.index.sync(full=True)
        try:
            self._trackers_mtime = self.trackers_file.stat().st_mtime_ns
        except OSError:
            pass
        self.trackers_error = None

    # ---- settings and themes ---------------------------------------------

    @property
    def settings(self) -> dict[str, Any]:
        """The journal's settings: settings.yaml, with defaults for anything it leaves out.

        The file is read again only when it has changed on disk (for example
        when you edit it by hand), not every time a setting is needed.
        """
        try:
            stamp = self.settings_file.stat().st_mtime_ns
        except OSError:
            stamp = None
        cached = getattr(self, "_settings_cache", None)
        if cached is None or cached[0] != stamp:
            data = {}
            if stamp is not None:
                data = load_yaml(self.settings_file.read_text(encoding="utf-8")) or {}
            cached = (stamp, {**DEFAULT_SETTINGS, **data})
            self._settings_cache = cached
        return dict(cached[1])      # a copy, so a caller changing it can't change the cache

    def set_setting(self, key: str, value: Any) -> None:
        """Change one setting and save settings.yaml."""
        s = self.settings
        s[key] = value
        self.settings_file.write_text("# Station settings\n" + yaml.safe_dump(s, sort_keys=False),
                                      encoding="utf-8")
        self._settings_cache = None

    def themes(self) -> dict[str, Theme]:
        """Every colour theme: the built-in ones and any files in the themes folder."""
        return load_themes(self.themes_dir)

    def theme(self, system_dark: bool | None = None) -> Theme:
        """The theme in use (following the desktop's light or dark mode, if that's switched on)."""
        s, themes = self.settings, self.themes()
        slug = s["theme"]
        if s.get("follow_system") and system_dark is not None:
            slug = s["dark_theme"] if system_dark else s["light_theme"]
        return themes.get(str(slug).lower()) or themes["ember"]

    # ---- entries ---------------------------------------------------------

    @property
    def entries_dir(self) -> Path:
        """The folder the notes are kept in."""
        return self.layout.folder

    def _layout(self, settings: dict[str, Any]) -> Layout:
        """Where entries go and how they're named, from the settings."""
        folder = Path(str(settings.get("entries_folder") or DEFAULT_FOLDER)).expanduser()
        if not folder.is_absolute():
            folder = self.root / folder
        return Layout(folder, str(settings.get("entry_format") or DEFAULT_FORMAT))

    def path_for(self, d: dt.date) -> Path:
        """The file a day's note is (or would be) kept in."""
        return self.layout.path_for(d)

    def set_layout(self, folder: str, fmt: str, *, move: bool = False) -> dict[str, Any]:
        """Keep entries somewhere else, or name them differently.

        With move, entries already in the old place are moved to the new one;
        a day that already has a file there is left where it was and listed.
        """
        new = self._layout({"entries_folder": folder, "entry_format": fmt})
        report: dict[str, Any] = {"moved": 0, "kept": [], "found": 0}
        if move and new.signature != self.layout.signature:
            for d, path in list(self.layout.files()):
                target = new.path_for(d)
                if target.exists():
                    report["kept"].append(str(path))
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                path.replace(target)
                report["moved"] += 1
        new.folder.mkdir(parents=True, exist_ok=True)
        self.set_setting("entries_folder", folder)
        self.set_setting("entry_format", new.format)
        self.layout = new
        self.index.layout = new
        self.index.sync(full=True)
        report["found"] = len(self.index.dates())
        report["others"] = new.other_files()
        return report

    def entry(self, d: dt.date, *, create: bool = False) -> Entry | None:
        """A day's note, or None if it has none; with create=True a new one is made (never for a
        future day)."""
        p = self.path_for(d)
        if p.exists():
            return Entry.read(p, date=d)
        if not create:
            return None
        check_not_future(d)
        e = self.new_entry(d)
        self.save(e)
        return e

    # ---- new notes and their template ----------------------------------------

    @property
    def template_path(self) -> Path | None:
        """The template file for new notes, or None if templates are switched off."""
        name = str(self.settings.get("entry_template") or "").strip()
        if not name:
            return None
        p = Path(name).expanduser()
        return p if p.is_absolute() else self.root / p

    def _ensure_template(self) -> None:
        """Give a journal the default template the first time, if it uses the default path."""
        p = self.template_path
        if p is not None and self.settings.get("entry_template") == DEFAULT_SETTINGS["entry_template"] and not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(DEFAULT_TEMPLATE, encoding="utf-8")

    def _template_text(self) -> str:
        """The template file's text, read again only when the file changes."""
        p = self.template_path
        try:
            stamp = (str(p), p.stat().st_mtime_ns) if p is not None else None
        except OSError:
            stamp = None
        cached = getattr(self, "_template_cache", None)
        if cached is None or cached[0] != stamp:
            text = p.read_text(encoding="utf-8") if stamp else ""
            cached = (stamp, text)
            self._template_cache = cached
        return cached[1]

    def _template(self, d: dt.date) -> tuple[dict[str, Any], str, int | None]:
        """A new day's properties, text, and where the cursor starts in the text."""
        text = self._template_text()
        if not text.strip():
            pattern = str(self.settings.get("entry_title") or "").strip()
            text = format_date(pattern, d) + "\n\n" if pattern else ""
        text = render_template(text, d, self.path_for(d).stem)
        meta: dict[str, Any] = {}
        if text.startswith("---"):
            try:
                t = Entry.parse(text, date=d)
                meta = {k: v for k, v in t.meta.items() if k != "date"}
                text = t.body
            except EntryError:
                pass
        # No line break after the last line, so the end of the note is the end
        # of its last line (a blank todo, say), ready to type into.
        text = text.rstrip("\n")
        cursor = text.find(CURSOR)
        if cursor >= 0:
            text = text[:cursor] + text[cursor + len(CURSOR):]
        return meta, text, (cursor if cursor >= 0 else None)

    def new_body(self, d: dt.date) -> str:
        """What a new day's note starts with, from the template."""
        return self._template(d)[1]

    def new_cursor(self, d: dt.date) -> int | None:
        """Where the cursor starts in a new note (the template's {{cursor}}), or None."""
        return self._template(d)[2]

    def new_entry(self, d: dt.date) -> Entry:
        """A new, unsaved note for a day, filled in from the template."""
        meta, body, _ = self._template(d)
        return Entry(date=d, meta={"date": d, **meta}, body=body, path=self.path_for(d))

    def words(self, entry: Entry) -> int:
        """Words you wrote in an entry, leaving out its Todo section and text that
        came from the template."""
        from .entries import split_todo_section
        writing = split_todo_section(entry.body).writing
        total = count_words(writing)
        if not total:
            return 0
        template_lines = [l.strip() for l in split_todo_section(self.new_body(entry.date)).writing.split("\n") if l.strip()]
        if not template_lines:
            return total
        body_lines = [l.strip() for l in writing.split("\n")]
        unused = list(template_lines)
        for l in body_lines:
            if l in unused:
                unused.remove(l)
                total -= count_words(l)
        return max(0, total)

    def save(self, entry: Entry) -> Path:
        """Save a note to its file and update the index straight away."""
        if entry.path is None:
            entry.path = self.path_for(entry.date)
        entry.write(order=self.trackers.ids)
        self.index.index_entry(entry)
        return entry.path

    # ---- logging values --------------------------------------------------

    def tracker(self, tid: str) -> Tracker:
        """The tracker with this id; an error if there isn't one."""
        t = self.trackers.get(tid)
        if t is None:
            raise TrackerError(f"no tracker called {tid!r}")
        return t

    def log(self, tid: str, raw: Any, d: dt.date | None = None) -> Any:
        """Set or add to a tracker's value for a day, and save.

        Counters accept "+1" / "-1" to adjust; lists and composites append a
        new item or session. Returns the stored value.
        """
        d = d or dt.date.today()
        t = self.tracker(tid)
        entry = self.entry(d, create=True)
        current = entry.get(tid)
        if t.type == "counter" and isinstance(raw, str) and raw.strip()[:1] in "+-" and raw.strip()[1:].isdigit():
            raw = max(0, int(current or 0) + int(raw.strip()))
        elif t.type in ("list", "files") and raw is not None:
            new = t.normalize(raw) or []
            raw = list(current or []) + new
        elif t.type == "composite" and raw is not None:
            new = t.normalize(raw) or []
            raw = list(current or []) + new
        value = t.normalize(raw)
        entry.set(tid, t.compact(value))
        self.save(entry)
        return value

    def unset(self, tid: str, d: dt.date | None = None) -> None:
        """Remove a tracker's value from a day."""
        entry = self.entry(d or dt.date.today())
        if entry and tid in entry.meta:
            entry.set(tid, None)
            self.save(entry)

    # ---- todos -----------------------------------------------------------

    @property
    def done_style(self) -> str:
        """How done dates are written: "plain", "tasks" or "dataview" (see entries.DONE_RE)."""
        from .entries import DONE_STYLES
        style = str(self.settings.get("done_style") or "plain").lower()
        return style if style in DONE_STYLES else "plain"

    def convert_done_dates(self, dry_run: bool = False) -> dict[str, int]:
        """Rewrite every done date in every note in the chosen style, such as
        ✅ 2026-12-26 → (done 2026-12-26). Only the todo lines change; nothing
        else in a note is touched. Returns how many todos and notes changed."""
        from .entries import DONE_RE, TODO_RE, done_date, done_marker
        style = self.done_style
        todos = notes = 0
        for d, path in self.index.iter_files():
            text = path.read_text(encoding="utf-8")
            lines = text.split("\n")
            changed = False
            for i, line in enumerate(lines):
                m = TODO_RE.match(line)
                when = DONE_RE.search(line) if m else None
                if not when:
                    continue
                new = done_marker(done_date(when), style)
                rest = DONE_RE.sub(" ", m.group("text")).strip()
                rebuilt = f"{m.group('indent')}{m.group('bullet')} [{m.group('mark')}] {rest} {new}"
                if rebuilt != line:
                    lines[i] = rebuilt
                    todos += 1
                    changed = True
            if changed:
                notes += 1
                if not dry_run:
                    tmp = path.with_suffix(".md.tmp")
                    tmp.write_text("\n".join(lines), encoding="utf-8")
                    tmp.replace(path)
        if not dry_run and notes:
            self.sync()
        return {"todos": todos, "notes": notes, "style": style}

    @property
    def priority_tags(self) -> list[str]:
        """The tags that mean high, medium and low priority (highest first)."""
        p = self.settings.get("priority_tags") or []
        return [str(x).lower().lstrip("#") for x in p][:3] if isinstance(p, list) else []

    def todos(self, *, tag: str | None = None, done: bool | None = False) -> list[dict[str, Any]]:
        """Todos from every note, with their title, tags, done date and priority worked out."""
        from .entries import parse_todo_text
        out = []
        ptags = self.priority_tags
        for r in self.index.todos(done=done, tag=tag):
            p = parse_todo_text(r["text"], ptags)
            written = dt.date.fromisoformat(r["date"])
            done_on = dt.date.fromisoformat(r["done_on"]) if r["done_on"] else (written if r["done"] else None)
            out.append({"id": f"{r['date']}:{r['line']}", "date": written,
                        "line": r["line"], "text": r["text"], "title": p.title, "done": bool(r["done"]),
                        "tags": [t for t in p.tags if t not in ptags],   # categories only
                        "done_on": done_on, "dated": bool(r["done_on"]), "priority": p.priority})
        return out

    def todos_by_tag(self) -> dict[str, list[dict[str, Any]]]:
        """Open todos grouped by tag ('untagged' last)."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for t in self.todos():
            for tag in t["tags"] or ["untagged"]:
                groups.setdefault(tag, []).append(t)
        return dict(sorted(groups.items(), key=lambda kv: (kv[0] == "untagged", kv[0])))

    def edit_todo(self, todo_id: str, change, expect_text: str | None = None) -> None:
        """Change one todo wherever it is, safely. Every todo change goes through here.

        ``change(text, done)`` gets the todo's text (without its checkbox) and whether it's
        ticked, and returns the new text and ticked state. Station first checks that the line
        is still the todo the caller saw (``expect_text``, or else what the index last read),
        so a note edited elsewhere in the meantime is never changed on the wrong line.
        """
        from .entries import TODO_RE
        try:
            day, line = todo_id.rsplit(":", 1)
            d, ln = dt.date.fromisoformat(day), int(line)
        except ValueError:
            raise EntryError(f"{todo_id!r} isn't a todo id like 2026-12-25:7") from None
        entry = self.entry(d)
        if entry is None:
            raise EntryError(f"no entry for {d}")
        lines = entry.body.split("\n")
        m = TODO_RE.match(lines[ln]) if 0 <= ln < len(lines) else None
        if not m:
            raise EntryError(f"there's no todo at {todo_id}; reload and try again")
        if expect_text is None:
            row = self.index.todo_at(d, ln)
            expect_text = row["text"] if row else None
        if expect_text is not None and m.group("text") != expect_text:
            raise EntryError(f"{d}: the todo on line {ln} has changed; reload and try again")
        text, done = change(m.group("text"), m.group("mark") in "xX")
        lines[ln] = f"{m.group('indent')}{m.group('bullet')} [{'x' if done else ' '}] {text}"
        entry.body = "\n".join(lines)
        self.save(entry)

    def add_todo(self, text: str) -> str:
        """Add an open todo to today's note, under its Todo heading (made if the note has none).
        Returns the text as written."""
        from .entries import split_todo_section, join_todo_section
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            raise EntryError("a todo needs some text")
        d = dt.date.today()
        entry = self.entry(d, create=True)
        sec = split_todo_section(entry.body)
        heading = sec.heading or split_todo_section(self.new_body(d)).heading
        entry.body = join_todo_section(sec.writing, heading, sec.items + [{"text": text, "done": False}],
                                       sec.other, style=self.done_style)
        self.save(entry)
        return text

    def set_todo_priority(self, todo_id: str, level: int, expect_text: str | None = None) -> None:
        """Give a todo a priority (3 high, 2 medium, 1 low, 0 none) by rewriting its tag."""
        from .entries import with_priority
        ptags = self.priority_tags
        if not 0 <= level <= len(ptags):
            raise EntryError("that priority isn't one of the priority tags")
        self.edit_todo(todo_id, lambda text, done: (with_priority(text, level, ptags, self.done_style), done),
                       expect_text)

    def set_todo(self, todo_id: str, done: bool, expect_text: str | None = None) -> None:
        """Tick or untick a todo from anywhere; the change goes back to its own day. Ticking adds
        the day it was done, like "(done 2026-12-26)"; unticking takes it away."""
        from .entries import DONE_RE, done_marker

        def change(text: str, _was_done: bool) -> tuple[str, bool]:
            text = DONE_RE.sub(" ", text).rstrip()
            if done:
                text += " " + done_marker(dt.date.today().isoformat(), self.done_style)
            return text, done
        self.edit_todo(todo_id, change, expect_text)

    # ---- squares, streaks and stats ----------------------------------------

    def heatmap(self, tid: str, start: dt.date, end: dt.date) -> list[Cell]:
        """One square per day between two dates for a tracker: its shade, colour tone and value."""
        t = self.tracker(tid)
        values = self.index.values(tid, start, end)
        history = None
        if t.type == "computed":
            history = list(self.index.numbers(tid, end - dt.timedelta(days=365), end).values())
        cells = []
        d = start
        while d <= end:
            v = values.get(d)
            level, tone = square(t, v, history=history)
            cells.append(Cell(d, level, tone, v, t.summary(v)))
            d += dt.timedelta(days=1)
        return cells

    def active_days(self, tid: str, start: dt.date | None = None, end: dt.date | None = None) -> set[dt.date]:
        """Days where the tracker shows activity (ticked, more than zero, or logged)."""
        t = self.tracker(tid)
        nums = self.index.numbers(tid, start, end)
        if t.type in ("number", "scale", "choice", "text"):
            return set(nums)
        return {d for d, x in nums.items() if x > 0}

    def streak(self, tid: str, today: dt.date | None = None) -> int:
        """Consecutive active days up to today. Today counts if logged, but an
        unlogged today doesn't break a streak that ran through yesterday."""
        today = today or dt.date.today()
        days = self.active_days(tid, today - dt.timedelta(days=3660), today)
        d = today if today in days else today - dt.timedelta(days=1)
        n = 0
        while d in days:
            n += 1
            d -= dt.timedelta(days=1)
        return n

    def stats(self, tid: str, start: dt.date, end: dt.date) -> dict[str, Any]:
        """Totals, averages, highest, lowest and more for a tracker over a range of days."""
        t = self.tracker(tid)
        nums = self.index.numbers(tid, start, end)
        series = [nums[d] for d in sorted(nums)]
        span = (end - start).days + 1
        out: dict[str, Any] = {
            "tracker": tid, "start": start, "end": end, "days": span,
            "logged": len(series), "active": len(self.active_days(tid, start, end)),
        }
        if series:
            out.update(total=sum(series), mean=statistics.fmean(series),
                       min=min(series), max=max(series), first=series[0], last=series[-1],
                       change=series[-1] - series[0])
        if t.type == "composite":
            sessions = self.index.sessions(tid, start, end)
            out["sessions"] = len(sessions)
            kinds: dict[str, int] = {}
            choice = next((f.id for f in t.fields if f.type == "choice"), None)
            if choice:
                for _, s in sessions:
                    k = str(s.get(choice) or "other")
                    kinds[k] = kinds.get(k, 0) + 1
                out["by_" + choice] = dict(sorted(kinds.items(), key=lambda kv: -kv[1]))
        if t.type in ("list", "files"):
            vals = self.index.values(tid, start, end)
            out["items"] = [i for d in sorted(vals) for i in (vals[d] or [])]
        return out

    # ---- managing trackers -------------------------------------------------

    def rename_tracker(self, old: str, new: str) -> int:
        """Rename a tracker's id everywhere, including every past entry.

        Returns how many entry files were updated.
        """
        data = self.tracker(old).to_dict()
        data["id"] = new
        return self.save_tracker(data, original_id=old)["changed"]

    def save_tracker(self, data: dict[str, Any], original_id: str | None = None,
                     field_renames: dict[str, str] | None = None) -> dict[str, Any]:
        """Add a tracker, or change one, as the tracker editor does.

        A changed id, and renamed fields of a composite tracker, are renamed in
        every entry too. Every entry is checked first, so either all of them
        change or none do. A tracker's type can't change.
        """
        new = Tracker.from_dict(data)
        if original_id is None:
            if self.trackers.get(new.id):
                raise TrackerError(f"there's already a tracker called {new.id!r}")
            self.trackers.trackers.append(new)
            self.trackers.save(self.trackers_file)
            self.reload_trackers()
            return {"tracker": new, "changed": 0}

        old = self.tracker(original_id)
        if new.type != old.type:
            raise TrackerError("a tracker's type can't be changed; retire it and make a new one instead")
        if new.id != old.id and self.trackers.get(new.id):
            raise TrackerError(f"there's already a tracker called {new.id!r}")
        renames = {o: n for o, n in (field_renames or {}).items() if o != n}
        if renames:
            # A field can be renamed, or merged into another: including one
            # found only in your notes, like an old field taken off the tracker.
            new_ids = {f.id for f in new.fields}
            bad = [o for o, n in renames.items() if n not in new_ids or not ID_RE.match(str(o))]
            if bad:
                raise TrackerError(f"can't rename field {', '.join(bad)}")

        # Work out every change first; write only if all of them can be made.
        planned: list[Entry] = []
        for d, path in self.index.iter_files():
            e = Entry.read(path, date=d)
            touched = False
            if new.id != old.id and old.id in e.meta:
                if new.id in e.meta:
                    raise EntryError(f"{path.name} already has a {new.id!r} value; fix it by hand first")
                e.meta = {(new.id if k == old.id else k): v for k, v in e.meta.items()}
                if e.file_keys:
                    e.file_keys = [new.id if k == old.id else k for k in e.file_keys]
                touched = True
            sessions = e.meta.get(new.id)
            if renames and isinstance(sessions, list):
                for sess in sessions:
                    if not isinstance(sess, dict):
                        continue
                    for o, n in renames.items():
                        if o in sess:
                            if n in sess and sess[n] not in (None, ""):
                                # Both have something: keep both, joined.
                                a, b = str(sess[n]), str(sess.pop(o))
                                if b and b != a:
                                    sess[n] = f"{a} · {b}"
                            else:
                                sess.pop(n, None)
                                items = [(n if k == o else k, v) for k, v in sess.items()]
                                sess.clear()
                                sess.update(items)
                            touched = True
            if touched:
                planned.append(e)
        order = [new.id if i == old.id else i for i in self.trackers.ids]
        for e in planned:
            e.write(order=order)
        i = self.trackers.trackers.index(old)
        self.trackers.trackers[i] = new
        self.trackers.save(self.trackers_file)
        self.reload_trackers()
        return {"tracker": new, "changed": len(planned)}

    def reorder_trackers(self, ids: list[str]) -> None:
        """Put the trackers in a new order and save trackers.yaml."""
        if sorted(ids) != sorted(self.trackers.ids):
            raise TrackerError("the new order must list every tracker once")
        by_id = {t.id: t for t in self.trackers}
        self.trackers.trackers = [by_id[i] for i in ids]
        self.trackers.save(self.trackers_file)
        self.reload_trackers()

    def refresh_trackers(self) -> str | None:
        """Re-read trackers.yaml if it was edited by hand since it was read.

        Returns a description of the problem if the file can't be used; the
        trackers read before then stay in use.
        """
        try:
            mtime = self.trackers_file.stat().st_mtime_ns
        except OSError:
            return None
        if mtime == getattr(self, "_trackers_mtime", None):
            return getattr(self, "trackers_error", None)
        self._trackers_mtime = mtime
        try:
            fresh = TrackerSet.load(self.trackers_file)
        except (TrackerError, yaml.YAMLError, AttributeError, TypeError) as e:
            self.trackers_error = f"trackers.yaml couldn't be used, so the last good version is in use: {e}"
            return self.trackers_error
        self.trackers_error = None
        if [t.to_dict() for t in fresh] != [t.to_dict() for t in self.trackers]:
            self.trackers = fresh
            self.index.trackers = fresh
            self.index.sync(full=True)
        return None

    def remove_fields(self, tid: str, field_ids: list[str]) -> list[str]:
        """Stop showing some of a composite tracker's fields.

        Values already logged for them stay in the entry files untouched.
        Returns the fields that were removed.
        """
        t = self.tracker(tid)
        if t.type != "composite":
            raise TrackerError(f"{t.name} has no fields; only composite trackers do")
        known = {f.id for f in t.fields}
        field_ids = [f for f in field_ids if f in known]   # ones already gone are fine
        if not field_ids:
            return []
        if t.square.get("field") in field_ids:
            raise TrackerError(f"{t.square['field']} sets the colour of {t.name}'s squares; "
                               "change square.field in trackers.yaml first")
        if len(set(field_ids)) >= len(t.fields):
            raise TrackerError(f"{t.name} needs at least one field")
        t.fields = [f for f in t.fields if f.id not in field_ids]
        self.trackers.save(self.trackers_file)
        self.reload_trackers()
        return list(dict.fromkeys(field_ids))

    def rename_field(self, tid: str, old: str, new: str) -> int:
        """Rename one of a composite tracker's fields, here and in every logged session.

        If the tracker no longer lists the old field, the new one is added as a
        text field, and sessions logged with the old name are still renamed.
        Returns how many entry files changed.
        """
        from .trackers import Field
        t = self.tracker(tid)
        if t.type != "composite":
            raise TrackerError(f"{t.name} has no fields; only composite trackers do")
        if not ID_RE.match(new):
            raise TrackerError(f"{new!r} isn't a valid field name (lowercase letters, digits, underscores)")
        f = t.get_field(old)
        if t.get_field(new) and f:
            raise TrackerError(f"{t.name} already has a field called {new!r}")
        if f:
            f.id = new
            if t.square.get("field") == old:
                t.square["field"] = new
        elif not t.get_field(new):
            t.fields.append(Field(new, "text"))
        changed = 0
        for d, path in self.index.iter_files():
            e = Entry.read(path, date=d)
            sessions = e.meta.get(tid)
            if not isinstance(sessions, list):
                continue
            touched = False
            for sess in sessions:
                if isinstance(sess, dict) and old in sess and new not in sess:
                    items = [(new if k == old else k, v) for k, v in sess.items()]
                    sess.clear()
                    sess.update(items)
                    touched = True
            if touched:
                e.write(order=self.trackers.ids)
                changed += 1
        self.trackers.save(self.trackers_file)
        self.reload_trackers()
        return changed

    def retire_tracker(self, tid: str, retired: bool = True) -> None:
        """Hide a tracker (or bring it back); everything logged for it stays in the notes."""
        self.tracker(tid).retired = retired
        self.trackers.save(self.trackers_file)
        self.reload_trackers()
